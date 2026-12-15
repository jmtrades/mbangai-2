"""Scheduled posting: plan N Instagram/Facebook posts over the coming days, approve the WHOLE plan with one tap (gated "post"), then the
scheduler publishes each one when due through the Instagram + Facebook executor (same validation, same connection). Late by >12h = 'missed'
(never posts stale); switching the area off stops the rest. Captions: one AI pass when budget allows, plain templates otherwise; no claims."""
from .. import plurals as _pl
import datetime as dt, json, re, time
from zoneinfo import ZoneInfo
from .. import db, llm, exec_hub as hub
from . import social_meta, booking

Z = ZoneInfo("Europe/London"); LATE = 12 * 3600; MAX_POSTS = 14; MAX_AHEAD = 75 * 86400
NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split())}

def _init():
    db.x("""CREATE TABLE IF NOT EXISTS ex_social_queue(id INTEGER PRIMARY KEY AUTOINCREMENT, xid TEXT, mode TEXT, network TEXT, caption TEXT, image_url TEXT,
            at REAL, status TEXT DEFAULT 'queued', result TEXT, error TEXT, posted_at REAL, conn_gen TEXT)""")
    hub.add_columns("ex_social_queue", ["conn_gen TEXT", "conn_account TEXT"])   # Package 36/46: the connection generation (+ account hash, Package 41x46) the plan was approved against

def _when(ts): return dt.datetime.fromtimestamp(ts, Z).strftime("%a %d %b %H:%M")

def _conn_id(): return hub.AREAS["social_schedule"]["conn"] if "social_schedule" in hub.AREAS else "social_meta"

def _gen():
    """connections.generation(cid): moves on every save/clear of the Instagram + Facebook grant in this workspace (Package 46)."""
    from .. import connections
    try: return str(connections.generation(_conn_id()))
    except Exception: return "unreadable"

def row_stamp(r):
    """The {gen, account} this queued post was approved on (None for rows queued before stamps existed)."""
    g = r.get("conn_gen")
    if g is None and not r.get("conn_account"): return None
    try: g = int(g) if g is not None else None
    except (TypeError, ValueError): g = -1   # unreadable stamp: never matches, so the post is held rather than re-bound
    return {"gen": g, "account": r.get("conn_account")}

def block_reason(r, now):
    """(status, reason) for a due queue row that may NOT fire, or (None, None). Checked in tick() before any provider call."""
    from .. import connections
    if r["status"] != "queued": return r["status"], None
    if now - r["at"] > LATE: return "missed", "Not posted: it was more than 12 hours late."
    if r["mode"] == "live" and hub.mode("social_schedule") != "live": return "stopped", "Not posted: the Instagram + Facebook area was switched off after the plan was approved."
    if r["mode"] == "live" and not connections.has(_conn_id()): return "stopped", "Not posted: the Instagram + Facebook connection was disconnected or revoked after the plan was approved."
    if r.get("conn_gen") is not None and str(r["conn_gen"]) != _gen(): return "stopped", "Not posted: the Instagram + Facebook connection changed after the plan was approved."
    why = hub.conn_block(_conn_id(), row_stamp(r), r["mode"])   # revoked / expired / reconnected / a different account
    if why: return "stopped", f"Not posted: {why}."
    return None, None

def publish_block(r, now):
    """Why a due queue row may NOT fire, or None: cancelled/stopped rows, a revoked, expired or re-connected grant (generation moved),
    a different account than the one approved, the area switched off, and a row that is too stale."""
    return block_reason(r, now)[0]

def run_plan(h, p, ctx):
    posts = p.get("posts") or []; now = time.time()
    if not posts: raise hub.ExError("The plan has no posts.", "Say e.g. 'schedule 5 facebook posts about my webinar, daily at 9am'.", "invalid")
    if len(posts) > MAX_POSTS * 2: raise hub.ExError("That's too many posts for one plan.", f"Plan up to {MAX_POSTS} days at a time.", "invalid")
    errs = []
    for i, x in enumerate(posts, 1):
        e = social_meta.validate_post(x)
        if float(x.get("at") or 0) < now + 60: e.append("its time is in the past.")
        if float(x.get("at") or 0) > now + MAX_AHEAD: e.append("it's more than 75 days out.")
        if e: errs.append(f"Post {i}: " + " ".join(e))
    if errs: raise hub.ExError(" ".join(errs)[:600], "Fix it and ask again; nothing was scheduled.", "invalid")
    _init()
    gen = _gen(); st = ctx.get("conn_stamp") or hub.conn_stamp(_conn_id())
    if st.get("gen") is not None: gen = str(st["gen"])   # the generation the owner approved, not whatever it is by the time this runs
    for x in posts:
        db.x("INSERT INTO ex_social_queue(xid,mode,network,caption,image_url,at,conn_gen,conn_account) VALUES(?,?,?,?,?,?,?,?)",
             (ctx["action"], ctx["mode"], x["network"], x["caption"], x.get("image_url"), float(x["at"]), gen, st.get("account")))
    ats = sorted(float(x["at"]) for x in posts)
    return {"queued": len(posts), "first": _when(ats[0]), "last": _when(ats[-1]), "note": "Each post publishes automatically when due. Say 'cancel my scheduled posts' to stop the rest."}

def run_queue(h, p, ctx):
    _init()
    rows = db.q("SELECT id,network,caption,at,status FROM ex_social_queue WHERE mode=? AND (status='queued' OR at>?) ORDER BY at LIMIT 50", (ctx["mode"], time.time() - 7 * 86400))
    return {"posts": [{"id": r["id"], "network": r["network"], "when": _when(r["at"]), "status": r["status"], "caption": r["caption"][:80]} for r in rows]}

def run_cancel(h, p, ctx):
    _init(); n = db.q("SELECT COUNT(*) n FROM ex_social_queue WHERE mode=? AND status='queued'", (ctx["mode"],), one=True)["n"]
    db.x("UPDATE ex_social_queue SET status='cancelled' WHERE mode=? AND status='queued'", (ctx["mode"],))
    return {"cancelled": n}

def tick(now):
    _init(); n = 0
    for r in db.q("SELECT * FROM ex_social_queue WHERE status='queued' AND at<=? ORDER BY at LIMIT 50", (now,)):
        why, reason = block_reason(r, now)
        if why:
            if why in ("missed", "stopped"):
                db.x("UPDATE ex_social_queue SET status=?, error=? WHERE id=? AND status='queued'", (why, json.dumps({"message": reason}), r["id"]))
            continue
        # sweep t981u: claim first (queued -> posting; exactly one tick or worker wins), as the email sequence does. Two workers, or a tick
        # that overlaps the next one, used to both publish the same post. A row left 'posting' by a crash is never posted again on a timer.
        if db.xn("UPDATE ex_social_queue SET status='posting' WHERE id=? AND status='queued'", (r["id"],)) != 1: continue
        stamp = row_stamp(r)
        try:
            h = hub.Http("social_schedule", r["mode"], bound=stamp); ctx = hub.ctx_for("social_schedule", r["mode"], stamp)
            res = social_meta.run_post(h, {"network": r["network"], "caption": r["caption"], **({"image_url": r["image_url"]} if r["image_url"] else {})}, ctx)
            db.x("UPDATE ex_social_queue SET status='posted', result=?, posted_at=? WHERE id=?", (json.dumps(res), now, r["id"])); n += 1
        except hub.ExError as e:
            db.x("UPDATE ex_social_queue SET status=?, error=? WHERE id=?", ("unknown" if e.kind == "unknown" else "queued" if e.retry else "failed", json.dumps(e.public()), r["id"]))   # unknown may have posted: never requeued
        except Exception as e:   # anything else mid-post: it may have gone out, so it is marked unknown (never requeued) and the rest of the queue still runs
            db.x("UPDATE ex_social_queue SET status='unknown', error=? WHERE id=?", (json.dumps({"message": "We couldn't confirm this post went out. Check the account before posting it again."}), r["id"]))
            try:
                from .. import ops_alerts; ops_alerts.report("social_schedule.tick", e)
            except Exception: pass
    if n: db.audit("exec_hub", "social_posts_published", "social_schedule", f"{n} scheduled posts")
    return n

hub.area("social_schedule", "Scheduled posts", "social_meta", {
    "plan": {"gate": "post", "run": run_plan, "no_verify": "Approving a plan only queues the posts in our own system; nothing is sent to Instagram or Facebook until each one is due.", "describe": lambda p: f"Schedule {_pl.n(len(p.get('posts', [])), 'post')} on {', '.join(sorted({x.get('network', '?').title() for x in p.get('posts', [])}))}"
             + (f", {_when(min(float(x['at']) for x in p['posts']))} → {_when(max(float(x['at']) for x in p['posts']))}" if p.get("posts") else "")},
    "queue": {"gate": None, "run": run_queue,"describe": lambda p: "List scheduled posts"},
    "cancel": {"gate": None, "run": run_cancel,"describe": lambda p: "Cancel all scheduled posts that haven't gone out"},
}, social_meta.practice, live_note="Uses your Instagram + Facebook connection. One approval covers the whole plan; each post goes out on time.", test=social_meta._t)
if tick not in hub.TICKS: hub.TICKS.append(tick)

# ------------------------------------------------------------------ planning helpers
TEMPLATES = ["{T}: here's the one thing most people overlook.", "A quick question for you about {t}: what's your biggest hurdle right now?",
             "Behind the scenes: how we think about {t}.", "3 simple steps to get started with {t}.", "Myth vs reality: {t}.",
             "If you're new to {t}, start here.", "What I'd do differently with {t} if I started again today.", "Common mistakes with {t} (and easy fixes)."]

def captions(topic, n):
    if not llm.budget_zero():
        try:
            out, _ = llm.chat("Write short social media captions for a small business. No income claims, no guarantees, no testimonials, no scarcity, no fake urgency. "
                              "Return JSON {\"captions\": [..]}.", f"Write {n} distinct captions (max 300 chars each, up to 3 hashtags) about: {topic}", json_mode=True, max_tokens=1500)
            cs = [str(c).strip() for c in (out or {}).get("captions", []) if str(c).strip()]
            cs = [c for c in cs if not social_meta.validate_post({"network": "facebook", "caption": c})]
            if len(cs) >= n: return cs[:n], True
        except Exception: pass
    T = topic[:1].upper() + topic[1:]
    return [TEMPLATES[i % len(TEMPLATES)].format(T=T, t=topic) for i in range(n)], False

def plan_from_text(t, now=None):
    now = (now or dt.datetime.now(Z)).astimezone(Z); tl = t.lower()
    m = re.search(r"\b(\d{1,2}|" + "|".join(NUM) + r")\s+(?:\w+\s+){0,3}posts?\b", tl) or re.search(r"\bfor\s+(\d{1,2}|" + "|".join(NUM) + r")\s+days\b", tl)
    n = 7 if re.search(r"\b(?:a|one|next) week\b", tl) and not m else (int(m.group(1)) if m and m.group(1).isdigit() else NUM.get(m.group(1), 0) if m else 0) or 5
    n = max(1, min(n, MAX_POSTS))
    gap = 2 if re.search(r"every other day", tl) else int(re.search(r"every (\d) days", tl).group(1)) if re.search(r"every (\d) days", tl) else 1
    nets = [x for x in ("facebook", "instagram") if re.search({"facebook": r"\b(?:facebook|fb)\b", "instagram": r"\b(?:instagram|ig|insta)\b"}[x], tl)] or ["facebook"]
    start = booking.parse_when(t, Z, now)
    if not start:
        tm = booking.TIME.search(t); base = booking.parse_when(("tomorrow " + tm.group(0)) if tm else "tomorrow 9am", Z, now)
        start = base
    tp = re.search(r"\b(?:about|on the topic of|promoting|for)\s+(?:my |our |the )?(.+?)(?:\s*(?:,|\.|\bdaily\b|\bevery\b|\bstarting\b|\bat \d|\bfrom\b|\bon (?:facebook|instagram)\b|\bwith\b|$))", t, re.I)
    topic = (tp.group(1).strip() if tp else "") or "our offer"
    if re.fullmatch(r"\d+ days|a week|next week", topic, re.I): topic = "our offer"
    imgs = re.findall(r"https://\S+", t)
    return {"n": n, "gap": gap, "networks": nets, "start": start, "topic": topic[:120], "images": imgs}

# ------------------------------------------------------------------ chat
def chat(X):
    NET = r"(?:instagram|insta|ig|facebook|fb|social(?: media)?)"
    R_PLAN = re.compile(r"\b(?:schedule|plan|queue|line up|set up)\b[^?!\n]{0,40}\b" + NET + r"\b[^?!\n]{0,20}\bposts?\b|\b(?:schedule|queue|line up)\b[^?!\n]{0,30}\bposts?\b[^?!\n]{0,40}\b" + NET + r"\b|"
                        r"\bpost (?:on|to) " + NET + r"\b[^?!\n]{0,30}\b(?:every day|daily|every other day|for \w+ days|each day)\b", re.I)
    R_LIST = re.compile(r"\b(?:show|list|what are|see)\b[^?!\n]{0,20}\b(?:my |the )?(?:scheduled|upcoming|queued) (?:social )?posts\b|\bpost (?:queue|scheduler)\b", re.I)
    R_CANCEL = re.compile(r"\b(?:cancel|stop|clear|delete)\b[^?!\n]{0,20}\b(?:my |the |all )*(?:scheduled|upcoming|queued) (?:social )?posts\b", re.I)

    def t_plan(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Scheduling posts"): return {"tool": "social_schedule_plan", "final": True}
        from .. import member_facts as _mf   # audit 596beae5 item 11: "plan two weeks of posts" is a draft plan; planning needs no connected account
        if _mf.plan_only(turn.user_text): return _mf.t_plan_only(turn, sid, c, user)
        pl = plan_from_text(turn.user_text)
        if "instagram" in pl["networks"] and not pl["images"]:
            turn.say("Instagram posts need a photo. Add https links to your images (one per post, or one to reuse), or say 'facebook' to schedule text posts there.")
            return {"tool": "social_schedule_plan", "final": True}
        caps, ai = captions(pl["topic"], pl["n"]); posts = []
        for i in range(pl["n"]):
            at = (pl["start"] + dt.timedelta(days=i * pl["gap"])).timestamp()
            for nw in pl["networks"]:
                posts.append({"network": nw, "caption": caps[i], "at": at, **({"image_url": pl["images"][i % len(pl["images"])]} if pl["images"] else {})})
        X.table_card(turn, "social_schedule", "Post plan", ["When", "Network", "Caption"],
                     [[_when(x["at"]), x["network"].title(), x["caption"][:120]] for x in posts], ("AI-drafted captions." if ai else "Template captions (no AI budget).") + " Approving publishes each one on time.")
        a = X.propose_and_report(turn, sid, user, "social_schedule", "plan", {"posts": posts, "topic": pl["topic"]}, "Scheduled posts",
                                 lambda a: f"Scheduled under your standing permission. {X.mode_line('social_schedule')}")
        return {"tool": "social_schedule_plan", "status": a["status"], "final": True}

    def _simple(op, tool, title):
        def f(turn, sid, c, user):
            if not X._owner_or_coach(turn, sid, user, "Scheduled posts"): return {"tool": tool, "final": True}
            a = hub.propose("social_schedule", op, {"at": int(time.time() // 60)}, user, sid)
            r = a.get("result") or {}
            if op == "queue":
                rows = [[p["when"], p["network"].title(), p["status"], p["caption"]] for p in r.get("posts", [])]
                if rows: X.table_card(turn, "social_schedule", title, ["When", "Network", "Status", "Caption"], rows, X.mode_line("social_schedule"))
                else: turn.say("No scheduled posts yet. Try 'schedule 5 facebook posts about my webinar, daily at 9am'.")
            else: turn.say(f"Cancelled {_pl.n(r.get('cancelled', 0), 'scheduled post')}. Anything already published stays up.")
            return {"tool": tool, "status": a["status"], "final": True}
        return f

    def fast(t, tid, user):
        if R_CANCEL.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "social_schedule_cancel"}]}, "fast"
        if R_LIST.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "social_schedule_queue"}]}, "fast"
        if R_PLAN.search(t) and not re.search(r"\b(?:ads?|campaign|tiktok|linkedin|twitter|x\.com)\b", t, re.I): return {"action": "tools", "say": "", "calls": [{"tool": "social_schedule_plan"}]}, "fast"
    fast.repeat_ok = True
    X.add_area_chat({"social_schedule_plan": t_plan, "social_schedule_queue": _simple("queue", "social_schedule_queue", "Scheduled posts"),
                     "social_schedule_cancel": _simple("cancel", "social_schedule_cancel", "Scheduled posts")}, "Scheduled posts", fast,
                    "- social_schedule_plan: plan N Instagram/Facebook posts over the coming days; one tap approves the plan, each publishes on time. args: none\n"
                    "- social_schedule_queue: list scheduled posts. args: none\n- social_schedule_cancel: cancel scheduled posts not yet published. args: none")
