"""The office layer (Viktor parity, Nov 2026): Today (greeting, what's waiting, Latest feed, All caught up), the business pulse, Plan my
day, proactive suggestions, usage breakdown + forecast, playbooks, per-tool approval rules, built-in pipeline, Stripe finance view and
finished-file exports. Everything reads this workspace's own data only (tenant DB + per-workspace files). Nothing here sends, posts or
spends: suggestions are cards the user taps, and anything outward still goes through the approval gate. Empty states are honest:
no seeded numbers, unconnected sources say so."""
import csv, hashlib, io, json, re, threading, time, uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from . import db, agent_memory
from .thinking_time import day_label   # portable date label: %-d is glibc-only and raises on Windows

TZ = ZoneInfo("Europe/London")
_L = threading.Lock()
DAY = 86400

from .display_clip import clip

def _real_only(): return "" if db.is_demo_db() else " AND COALESCE(demo,0)=0"
def _safe(fn, default=None):
    try: return fn()
    except Exception: return default
def _n(sql, args=()):
    r = _safe(lambda: db.q(sql, args, one=True)); return int((r or {}).get("n") or 0)
_MISSING = object()
def _n_known(sql, args=()):
    """Count, or None when the source table cannot be read (section 17: unknown is never shown as 0)."""
    r = _safe(lambda: db.q(sql, args, one=True), _MISSING)
    if r is _MISSING: return None
    return int((r or {}).get("n") or 0)
def _tile(label, value, hint, source, status=None):
    """A pulse tile that says where its number comes from, when it was read and whether data is missing."""
    st = status or ("missing" if value is None else "ok")
    return {"label": label, "value": "unknown" if value is None else value, "hint": hint, "source": source, "as_of": time.time(), "data_status": st}
def _store(name, user):
    return agent_memory.scope_dir(name) / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user or "x")[:60] + ".json")
def _load(name, user, default):
    try: return json.loads(_store(name, user).read_text())
    except Exception: return default
def _save(name, user, v):
    with _L: _store(name, user).write_text(json.dumps(v, default=str))
def _ago(ts):
    s = max(0, time.time() - float(ts or 0))
    return "just now" if s < 90 else f"{int(s // 60)} min ago" if s < 3600 else f"{int(s // 3600)} h ago" if s < DAY else f"{int(s // DAY)} d ago"
def _money(v, cur="£"):
    try: return f"{cur}{float(v):,.0f}" if abs(float(v)) >= 100 else f"{cur}{float(v):,.2f}"
    except (TypeError, ValueError): return "n/a"
def _pct(a, b):
    try: return (float(a) - float(b)) / float(b) * 100 if float(b) else None
    except (TypeError, ValueError): return None

# ======================================================================== what's waiting + Latest feed
def _own_workspace_name(console):
    """QA audit 8 Dec: a member is never greeted by the product or programme name ("Hello, MBang." for a member called TEST TEST). In a member
    workspace the fallback is used only when the member saved a name of their own there; the platform owner's workspace is unchanged."""
    nm = str(console.owner_name() or "").strip()
    try:
        from . import tenancy, brand_rule
        if not tenancy.is_client(): return nm
        if nm == str(console._defaults().get("owner_display_name") or "").strip(): return ""
        if not brand_rule.ok(nm) or nm.lower().startswith(brand_rule.BRAND.split()[0].lower()): return ""
    except Exception: return ""
    return nm

def greeting(user, now=None):
    h = datetime.fromtimestamp(now or time.time(), TZ).hour
    part = "Hello" if h < 5 else "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"   # next-da246 F-30: before 05:00 it's "Hello"
    name = given_name(user)
    if name == "there" and (user or {}).get("role") == "owner":   # JI-11: then the workspace owner display name (owner only)
        try:
            from . import console
            name = given_name({"display": _own_workspace_name(console) or ""})
        except Exception: name = "there"
    return f"{part}, {name}" if name != "there" else f"{part}."   # JI-11: no name -> "Good morning." (never "there", "Live", "Owner")

_NOT_NAMES = {"test", "demo", "sample", "owner", "admin", "user", "member", "coach", "student", "workspace", "team", "the", "my", "mr", "mrs", "ms", "dr", "live"}   # c87 P2-5: "Live" is a mode label, not a name

def given_name(user):
    """Fix prompt v2 (B7): a real given name from the display name, else "there". Never a username, a TEST/DEMO marker, an email or
    anything with digits ("Good morning, TEST." / "Good morning, stress12b")."""
    for w in str(user.get("display") or "").replace("(", " ").replace(")", " ").split():
        w = w.strip(".,:;!-'")
        # A22: the FIRST name token ("Test Dad" -> "Test", never the last word). Only an all-caps TEST/DEMO marker is skipped.
        if w and w.isalpha() and w.lower() not in ("mbang", "ai") and (w.lower() not in _NOT_NAMES or (w.lower() in ("test", "demo") and not w.isupper())) and not (w.isupper() and len(w) > 1):
            return w[:1].upper() + w[1:]
    return "there"

def waiting(user):
    out = []
    q = _n("SELECT COUNT(*) n FROM queue WHERE status='pending'" + _real_only())
    if q: out.append({"kind": "approvals", "count": q, "label": f"{q} draft{'s' if q != 1 else ''} waiting for your approval", "href": "#/queue"})
    g = _n("SELECT COUNT(*) n FROM goal_runs WHERE username=? AND status='waiting_approval' AND COALESCE(test,0)=0", (user["username"],))
    if g: out.append({"kind": "goals", "count": g, "label": f"{g} goal run{'s' if g != 1 else ''} paused for your OK", "href": "#/goals"})
    due = [d for d in deals(user) if d["stage"] not in ("won", "lost") and d.get("due") and d["due"] <= datetime.now(TZ).strftime("%Y-%m-%d")]
    if due: out.append({"kind": "deals", "count": len(due), "label": f"{len(due)} pipeline follow-up{'s' if len(due) != 1 else ''} due", "href": "#/pipeline"})
    return out

def _short(t, n):
    from . import member_memory
    return member_memory._clean(t, n)   # cut at a word, with an ellipsis

def feed(user, limit=15):
    from . import notifications
    items = []
    for n in _safe(lambda: notifications.items(user["username"]), []) or []:
        items.append({"at": n.get("at"), "kind": n.get("kind") or "info", "title": n.get("title"), "body": n.get("body") or "", "href": n.get("href") or "", "unread": not n.get("read")})
    for r in _safe(lambda: db.q("SELECT id,title,skill,created FROM deliverables WHERE owner=? AND COALESCE(CASE WHEN json_valid(meta) THEN coalesce(json_extract(meta,'$.built_for_client'),json_extract(meta,'$.client_id'),json_extract(meta,'$.for_client'),json_extract(meta,'$.chat_client')) END,'')='' " + _real_only() + " ORDER BY created DESC LIMIT 8", (user["username"],)), []) or []:
        items.append({"at": r["created"], "kind": "built", "title": f"Built: {r['title']}", "body": "", "href": f"#/deliverables?id={r['id']}", "unread": False})
    for r in _safe(lambda: db.q("SELECT id,goal,status,updated FROM goal_runs WHERE username=? AND COALESCE(test,0)=0 ORDER BY updated DESC LIMIT 5", (user["username"],)), []) or []:
        items.append({"at": r["updated"], "kind": "goal", "title": f"Goal {r['status'].replace('_', ' ')}: {_short(r['goal'], 80)}", "body": "", "href": "#/goals", "unread": False})
    for r in _safe(lambda: db.q("SELECT id,created,platforms,demo FROM ads_analysis_runs" + ("" if db.is_demo_db() else " WHERE COALESCE(demo,0)=0") + " ORDER BY created DESC LIMIT 3"), []) or []:
        items.append({"at": r["created"], "kind": "ads", "title": "Ad analysis ready" + (" (DEMO)" if r["demo"] else ""), "body": "", "href": "#/agent?ask=" + "Show my latest ad analysis", "unread": False})
    items = [x for x in items if x.get("at")]
    items.sort(key=lambda x: -float(x["at"]))
    seen, out = set(), []
    for x in items:
        k = (x["title"], int(float(x["at"]) // 60))
        if k in seen: continue
        seen.add(k); x["ago"] = _ago(x["at"]); out.append(x)
    return out[:limit]

def today(user):
    w = waiting(user)
    sug = suggestions(user)
    return {"greeting": greeting(user), "caught_up": not w, "headline": "All caught up. Nothing waiting on you." if not w else
            f"{sum(x['count'] for x in w)} deliverable{'s' if sum(x['count'] for x in w) != 1 else ''} waiting on you.",
            "waiting": w, "feed": feed(user), "suggestions": sug[:4], "demo": bool(db.is_demo_db()),
            "date": day_label(datetime.now(TZ)), "clock": "Europe/London"}

# ======================================================================== business pulse
def _ads_section():
    from . import ads_analysis
    runs = _safe(lambda: ads_analysis.recent_runs(6), []) or []
    if not db.is_demo_db(): runs = [r for r in runs if not r.get("demo")]
    if not runs: return {"status": "empty", "note": "No ad analysis yet. Say \"audit my ads\" and the pulse starts tracking spend, CPA and hook rate.", "prompt": "Audit my ads"}
    cur = _safe(lambda: ads_analysis.get_run(runs[0]["id"]), {}) or {}
    prev = _safe(lambda: ads_analysis.get_run(runs[1]["id"]), {}) if len(runs) > 1 else {}
    def tot(r):
        t = {"spend": 0.0, "conversions": 0.0, "impressions": 0.0, "hook": []}
        for p in (r or {}).get("platforms") or []:
            x = p.get("totals") or {}
            t["spend"] += float(x.get("spend") or 0); t["conversions"] += float(x.get("conversions") or 0); t["impressions"] += float(x.get("impressions") or 0)
            if x.get("hook_rate") is not None: t["hook"].append(float(x["hook_rate"]))
        t["cpa"] = t["spend"] / t["conversions"] if t["conversions"] else None
        t["hook_rate"] = sum(t["hook"]) / len(t["hook"]) if t["hook"] else None
        return t
    a, b = tot(cur), tot(prev) if prev else None
    high = [f for f in cur.get("findings") or [] if f.get("severity") in ("high", "critical")]
    moved = []
    if b and a["cpa"] and b["cpa"]:
        d = _pct(a["cpa"], b["cpa"])
        if d is not None and abs(d) >= 5: moved.append(f"Cost per result {'down' if d < 0 else 'up'} {abs(d):.0f}% vs the previous analysis ({_money(b['cpa'])} -> {_money(a['cpa'])}).")
    if b and b["spend"]:
        d = _pct(a["spend"], b["spend"])
        if d is not None and abs(d) >= 10: moved.append(f"Ad spend {'up' if d > 0 else 'down'} {abs(d):.0f}% vs the previous analysis.")
    rng = cur.get("range") or {}
    return {"status": "ok", "run_id": runs[0]["id"], "demo": bool(cur.get("demo")), "headline": cur.get("headline") or "",
            "range": f"{rng.get('since', '')} to {rng.get('until', '')}".strip(" to"), "spend": round(a["spend"], 2), "conversions": a["conversions"],
            "cpa": round(a["cpa"], 2) if a["cpa"] else None, "hook_rate": round(a["hook_rate"], 1) if a["hook_rate"] is not None else None,
            "high_findings": [{"title": f.get("title") or f.get("text") or "", "actions": len(f.get("actions") or [])} for f in high[:4]], "moved": moved,
            "at": runs[0]["created"]}

def _work_section(user):
    now = time.time(); u = user["username"]
    from . import member_momentum as momentum
    built, built_prev = momentum.weekly(u, momentum._date(momentum._day(now)))
    leads = _n_known("SELECT COUNT(*) n FROM leads WHERE created>=?" + _real_only(), (now - 7 * DAY,))
    leads_prev = _n_known("SELECT COUNT(*) n FROM leads WHERE created>=? AND created<?" + _real_only(), (now - 14 * DAY, now - 7 * DAY))
    moved = []
    if None in (built, built_prev, leads, leads_prev):
        return {"built": built, "built_prev": built_prev, "leads": leads, "leads_prev": leads_prev, "moved": moved}
    if built != built_prev: moved.append(f"{built} deliverable{'s' if built != 1 else ''} built this week (last week {built_prev}).")
    if leads != leads_prev: moved.append(f"{leads} new lead{'s' if leads != 1 else ''} this week (last week {leads_prev}).")
    return {"built": built, "built_prev": built_prev, "leads": leads, "leads_prev": leads_prev, "moved": moved}

def _pipeline_section(user):
    ds = deals(user)
    if not ds: return {"status": "empty", "note": "No deals in your pipeline yet. Add them on the Pipeline page (or keep using CRM)."}
    now = time.time(); openv = [d for d in ds if d["stage"] not in ("won", "lost")]
    won30 = [d for d in ds if d["stage"] == "won" and (d.get("closed") or 0) >= now - 30 * DAY]
    moved7 = [d for d in ds if (d.get("stage_changed") or 0) >= now - 7 * DAY]
    stale = [d for d in openv if (d.get("updated") or 0) < now - 7 * DAY]
    return {"status": "ok", "open": len(openv), "open_value": round(sum(float(d.get("value") or 0) for d in openv), 2),
            "won_30d": len(won30), "won_value_30d": round(sum(float(d.get("value") or 0) for d in won30), 2), "moved_7d": len(moved7), "stale": len(stale),
            "by_stage": {s: sum(1 for d in ds if d["stage"] == s) for s in STAGES},
            "moved": ([f"{len(moved7)} deal{'s' if len(moved7) != 1 else ''} changed stage this week."] if moved7 else []) +
                     ([f"{len(stale)} open deal{'s have' if len(stale) != 1 else ' has'} had no movement for 7+ days."] if stale else [])}

def _credits_section():
    u = _safe(usage_breakdown, None)
    if not u or not u.get("charged"): return {"status": "not_charged"}
    return {"status": "ok", "balance": u["balance"], "daily_rate": u["forecast"]["daily_rate"], "days_left": u["forecast"]["days_left"],
            "runs_out_before_renewal": u["forecast"]["runs_out_before_renewal"], "low": u["low"]}

def pulse(user, with_finance=True):
    work, ads, pipe, cred = _work_section(user), _ads_section(), _pipeline_section(user), _credits_section()
    fin = finance(cached_only=not with_finance)
    approvals = _n_known("SELECT COUNT(*) n FROM queue WHERE status='pending'" + _real_only())
    moved = work["moved"] + (ads.get("moved") or []) + (pipe.get("moved") or []) + (fin.get("moved") or [])
    prev = "unknown" if work["built_prev"] is None else work["built_prev"]
    tiles = [_tile("Waiting for you", approvals, "approvals", "approval queue (this workspace)"),
             _tile("Deliverables this week", work["built"], f"last week {prev}", "deliverables (this workspace)"),
             _tile("New leads", work["leads"], "last 7 days", "leads table (this workspace; fictional rows excluded)")]
    if ads["status"] == "ok": tiles += [{"label": "Ad spend", "value": _money(ads["spend"]), "hint": ads.get("range") or "latest analysis"},
                                        {"label": "Cost per result", "value": _money(ads["cpa"]) if ads.get("cpa") else "n/a", "hint": "latest analysis"}]
    if pipe["status"] == "ok": tiles.append({"label": "Pipeline", "value": _money(pipe["open_value"]), "hint": f"{pipe['open']} open deal{'' if pipe['open'] == 1 else 's'}"})
    if fin.get("status") == "ok": tiles.append({"label": "Revenue 30d", "value": fin["revenue_30d_label"], "hint": "Stripe" + (" (test mode)" if not fin.get("livemode") else "")})
    if cred["status"] == "ok": tiles.append({"label": "Credits", "value": f"{cred['balance']:,.0f}", "hint": (("You're nearly out" if cred["days_left"] < 1 else f"~{cred['days_left']:.0f} days at this pace") if cred.get("days_left") is not None else "this cycle")})   # C8: never "~0 days"
    why = []
    if ads["status"] == "ok" and ads["high_findings"]: why.append(f"Ads: {ads['high_findings'][0]['title']}")
    if pipe["status"] == "ok" and pipe["stale"]: why.append("Pipeline: deals going cold without a next step.")
    return {"date": day_label(datetime.now(TZ), with_year=True), "clock": "Europe/London", "demo": bool(db.is_demo_db()), "tiles": tiles, "moved": moved, "why": why,
            "work": work, "ads": ads, "pipeline": pipe, "finance": fin, "credits": cred, "approvals": approvals,
            "sources": {"ads": ads["status"], "pipeline": pipe["status"], "finance": fin.get("status"), "credits": cred["status"]}}

def pulse_text(p):
    lines = [("DEMO workspace, fictional data. " if p["demo"] else "") + f"**Business pulse, {p['date']}**"]
    lines.append(" · ".join(f"{t['label']}: {t['value']}" for t in p["tiles"]))
    if p["moved"]: lines.append("**What moved**\n" + "\n".join(f"- {m}" for m in p["moved"]))
    else: lines.append("Nothing moved enough to call out since last week.")
    if p["why"]: lines.append("**Why it matters**\n" + "\n".join(f"- {w}" for w in p["why"]))
    gaps = [k for k, v in p["sources"].items() if v in ("empty", "setup", "not_connected")]
    if gaps: lines.append("Not tracked yet: " + ", ".join(gaps) + ". " + " ".join(x for x in (p["ads"].get("note") if p["ads"]["status"] == "empty" else "",
                         p["finance"].get("note") if p["finance"].get("status") != "ok" else "") if x))
    return "\n\n".join(lines)

# ======================================================================== plan my day + suggestions
def plan_day(user):
    w = waiting(user); items = []
    for x in w:
        mins = {"approvals": 2 * x["count"], "goals": 3 * x["count"], "deals": 5 * x["count"]}.get(x["kind"], 5)
        items.append({"title": x["label"], "why": "Nothing goes out until you approve it." if x["kind"] == "approvals" else "Keeps work moving.", "href": x["href"], "minutes": min(mins, 30)})
    for s in suggestions(user)[:3]:
        items.append({"title": s["title"], "why": s["why"], "href": s.get("href") or ("#/agent?ask=" + s["prompt"] if s.get("prompt") else ""), "prompt": s.get("prompt"), "minutes": s.get("minutes", 10)})
    _safe(lambda: _plan_kpi(user, items))
    if not items:
        items.append({"title": "Build the next growth asset", "why": "You're clear. Use the time on something that brings in leads.", "prompt": "What should I build next to get more booked calls?", "href": "#/agent?ask=What should I build next to get more booked calls?", "minutes": 20})
    total = sum(int(i.get("minutes") or 0) for i in items); items = items[:7]
    # Package 51: each item gets a PROPOSED time block inside working hours (proposal only, never a calendar write). The app keeps no
    # timed calendar of the member's day yet, so commitments=[] here; the plan's returned shape is unchanged.
    from . import thinking_time as TT
    _safe(lambda: TT.plan_items(items, working_hours=("09:00", "17:00"), commitments=[]))
    return {"greeting": greeting(user), "caught_up": not w, "items": items, "minutes": total, "date": day_label(datetime.now(TZ))}

def _plan_kpi(user, items):
    from . import scaling_plan as SP
    plan = SP.get(user["username"])
    if not plan: return
    wk = SP.current_week(plan); w = next((x for x in plan["weeks"] if x["week"] == wk), None)
    if w and w.get("actual") is None:
        items.append({"title": f"Log this week's {w['kpi']} on your scaling plan", "why": f"Week {wk} target: {w['target']:g}. The pulse can't track what isn't logged.", "prompt": "Show my 90-day scaling plan", "href": "#/agent?ask=Show my 90-day scaling plan", "minutes": 2})

def _sid(*parts): return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]

def suggestions(user, include_dismissed=False):
    """Work you didn't ask for: rule-based cards from this workspace's real state. They never act on their own."""
    u = user["username"]; out = []; now = time.time()
    ads = _safe(_ads_section, {"status": "empty"}) or {"status": "empty"}
    if ads.get("status") == "ok":
        for f in ads.get("high_findings") or []:
            if f.get("actions"): out.append({"id": _sid("ads", ads["run_id"], f["title"]), "kind": "ads", "title": f"Fix what's wasting spend: {f['title'][:90]}",
                                             "why": "Your latest ad analysis flagged it as high priority. Each fix waits for your tap.", "prompt": "Show my latest ad analysis", "minutes": 5})
        if now - float(ads.get("at") or 0) > 7 * DAY:
            out.append({"id": _sid("ads-stale", ads["run_id"]), "kind": "ads", "title": "Refresh your ad audit", "why": f"The last analysis is {_ago(ads.get('at'))}. Spend may have drifted.", "prompt": "Audit my ads", "minutes": 3})
    for d in deals(user):
        if d["stage"] in ("won", "lost"): continue
        idle = (now - float(d.get("updated") or now)) / DAY
        if idle >= 7:
            out.append({"id": _sid("deal", d["id"], int(d.get("updated") or 0)), "kind": "pipeline", "title": f"Follow up with {d['name']} ({int(idle)} days quiet)",
                        "why": f"{d['stage'].replace('_', ' ').title()} stage, {_money(d.get('value') or 0)}. A draft goes to your approval queue, nothing is sent.",
                        "prompt": f"Draft a short follow-up message for {d['name']}" + (f" at {d['company']}" if d.get("company") else "") + f". They're at the {d['stage'].replace('_', ' ')} stage. Don't send it.", "minutes": 5})
    try:
        from . import agent_schedules as AS
        has_pulse = any(re.search(r"pulse|numbers", (s.get("prompt") or "") + (s.get("title") or ""), re.I) for s in AS.items(u))
    except Exception: has_pulse = True
    if not has_pulse:
        out.append({"id": _sid("pulse-schedule"), "kind": "schedule", "title": "Get your business pulse every weekday at 8am", "why": "Delivered in the app (bell + its own chat). Never emailed.",
                    "prompt": "Every weekday at 8am send me my business pulse", "minutes": 1})
    if not agent_memory.items(u) and not _safe(lambda: __import__("operator_ai.workers", fromlist=["get_profile"]).get_profile(u)["filled"], 0):
        out.append({"id": _sid("teach"), "kind": "memory", "title": "Teach me your business in one line", "why": "Your offer, price and niche go into everything I build.",
                    "prompt": "Remember my offer is ", "href": "#/profile", "minutes": 2})
    cr = _safe(_credits_section, {}) or {}
    if cr.get("runs_out_before_renewal"):
        out.append({"id": _sid("credits", int(now // DAY)), "kind": "credits", "title": "Credits may run out before your renewal", "why": ("You're nearly out of credits." if (cr.get('days_left') or 0) < 1 else f"At today's pace you have about {cr.get('days_left', 0):.0f} days left."),
                    "href": "#/usage", "minutes": 1})
    try:
        from . import sites
        for s in sites.mine(user)[:5]:
            if not s.get("published") and s.get("kind") != "tool" and now - float(s.get("created") or now) > 2 * DAY and not s.get("submissions"):
                out.append({"id": _sid("site", s["slug"]), "kind": "funnel", "title": f"Your page \"{clip(s['title'],60)}\" has no visitors yet", "why": "Built but not shared. Share the link or put ads behind it.",
                            "href": s["url"], "minutes": 5}); break
    except Exception: pass
    if not include_dismissed:
        gone = set(_load("office_dismissed", u, []))
        out = [s for s in out if s["id"] not in gone]
    return out[:8]

def dismiss(user, sid):
    xs = _load("office_dismissed", user["username"], [])
    if sid not in xs: xs = (xs + [sid])[-300:]
    _save("office_dismissed", user["username"], xs); return {"dismissed": sid}

# ======================================================================== usage: where credits went + forecast
FEATURE = {"tokens": "AI thinking (chat, builds, analysis)", "llm_call": "AI requests", "tool_call": "Agent steps", "browser_page": "Web research (pages read)",
           "media_render": "Video and image renders", "send": "Sends (approved email/SMS)", "api_action": "Connected-app actions", "app_read": "Connected-app reads (free)"}

def feature_label(key):
    if key in FEATURE: return FEATURE[key]
    if key == "action:browser_minute": return "Browser time"
    if re.search("(?i)transcri",key): return "Transcription"
    if re.search("(?i)kling|higgsfield",key): return "Media generation"
    if re.search("(?i)grok|claude|openai|gpt|llm",key): return "AI requests"
    if key.startswith("agent:"): return "Assistant work"
    return key.replace("_"," ").replace(":"," ").strip().capitalize()


def usage_breakdown(days=30):
    from . import credits, usage
    days = max(1, min(int(days or 30), 90)); since = time.time() - days * DAY
    charged = credits._charged()
    by_feature, by_day, by_user = {}, {}, {}
    if charged:
        b = credits.balance()
        rows = db.q("SELECT ts, ref, amount, username FROM credit_ledger WHERE kind='debit' AND ts>=?", (since,))
        for r in rows:
            amt = -float(r["amount"] or 0); k = r["ref"] or "other"; d = time.strftime("%Y-%m-%d", time.gmtime(r["ts"]))
            by_feature[k] = by_feature.get(k, 0) + amt; by_day[d] = by_day.get(d, 0) + amt; by_user[r["username"] or "system"] = by_user.get(r["username"] or "system", 0) + amt
        cyc = db.q("SELECT COALESCE(SUM(-amount),0) s FROM credit_ledger WHERE kind='debit' AND ts>=?", (b["cycle_start"],), one=True)["s"]
        # C8 (248be6d9 retest): the window and the divisor are the same span (last 7 days, or since the cycle began if that's shorter);
        # dividing a full 7-day total by a shorter span gave "302 a day" next to "426 in 30 days"
        # QA audit 8 Dec: the tile says "7-day average", so it is exactly that: credits used in the last 7 days, divided by 7. Cutting the span to a cycle that
        # began today (a plan change) showed the whole 30-day total as the daily figure ("71 per day" beside "71 used, last 30 days").
        span = 7.0
        wk = db.q("SELECT COALESCE(SUM(-amount),0) s FROM credit_ledger WHERE kind='debit' AND ts>=?", (time.time() - span * DAY,), one=True)["s"]
        rate = float(wk) / span
        to_renew = max(0.0, (b["cycle_end"] - time.time()) / DAY)
        days_left = (b["balance"] / rate) if rate > 0 else None
        first = (db.q("SELECT MIN(ts) m FROM credit_ledger WHERE kind='debit'", one=True) or {}).get("m")
        too_early = not first or (time.time() - float(first)) / DAY < 3   # A20: no "run out in 2 days" alarm on a day-old account
        if too_early: days_left = None
        fc = {"daily_rate": round(rate, 1), "spent_this_cycle": round(float(cyc), 1), "projected_cycle": round(float(cyc) + rate * to_renew, 0),
              "days_to_renewal": round(to_renew, 1), "days_left": round(days_left, 1) if days_left is not None else None, "too_early": too_early,
              "runs_out_before_renewal": bool(days_left is not None and days_left < to_renew),
              "basis": "Too early to estimate: needs 3 days of use" if too_early else "average of the last 7 days"}
        rollover = int(credits.config().get("rollover_months") or 0)
        extra = {"balance": b["balance"], "allowance": b["allowance"], "allowance_left": b["allowance_left"], "topup_left": b["topup_left"], "low": b["low"],
                 "cycle_start": b["cycle_start"], "cycle_end": b["cycle_end"], "plan_label": b["plan_label"],
                 "policy": {"topups_expire": False, "allowance_rollover_months": rollover,
                            "text": ("Unused monthly credits roll over for one month (used first). Top-up credits never expire." if rollover else
                                     "Monthly credits refresh each cycle. Top-up credits never expire.")}}
    else:
        usage._init()
        for r in db.q("SELECT day, username, kind, SUM(qty) n FROM usage_events WHERE ts>=? GROUP BY day, username, kind", (since,)):
            c = credits.cost(r["kind"], r["n"] or 0)
            by_feature[r["kind"]] = by_feature.get(r["kind"], 0) + c; by_day[r["day"]] = by_day.get(r["day"], 0) + c
            by_user[r["username"] or "system"] = by_user.get(r["username"] or "system", 0) + c
        fc = {"daily_rate": round(sum(v for d, v in by_day.items() if d >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 7 * DAY))) / 7, 1), "days_left": None,
              "runs_out_before_renewal": False, "basis": "this workspace isn't charged; figures show what the same usage would cost a member"}
        extra = {"balance": None, "low": False, "policy": {"topups_expire": False, "allowance_rollover_months": int(credits.config().get("rollover_months") or 0), "text": "This workspace isn't charged credits."}}
    feats = sorted(({"key": k, "label": feature_label(k), "credits": round(v, 1)} for k, v in by_feature.items() if v), key=lambda x: -x["credits"])
    tot = sum(f["credits"] for f in feats) or 0
    for f in feats: f["share"] = round(f["credits"] / tot * 100, 1) if tot else 0
    return {"charged": charged, "days": days, "total": round(tot, 1), "by_feature": feats,
            "by_day": [{"day": d, "credits": round(v, 1)} for d, v in sorted(by_day.items())], "by_user": [{"user": k, "credits": round(v, 1)} for k, v in sorted(by_user.items(), key=lambda x: -x[1])],
            "forecast": fc, "clock": "UTC days", **extra}

# ======================================================================== playbooks (learned know-how the user can see and delete)
def playbooks(user):
    from . import workers as _wk   # B6: seed text never shows; the live Business profile is shown as the current copy of the business
    pbs = [p for p in _load("playbooks", user["username"], []) if not _wk.is_seed(p.get("name")) and not _wk.is_seed(p.get("prompt"))]
    facts = [{"fact": x["fact"], "at": x.get("at")} for x in agent_memory.items(user["username"]) if not _wk.is_seed(x.get("fact"))]
    try: prof = _wk.get_profile(user["username"])
    except Exception: prof = {"data": {}, "updated": None}
    return {"playbooks": pbs, "facts": facts, "profile": {"data": {k: v for k, v in (prof.get("data") or {}).items() if not k.startswith("_")}, "updated": prof.get("updated")}}

def add_playbook(user, name, prompt, steps=None, source="saved"):
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]; prompt = str(prompt or "").strip()[:1500]
    if len(name) < 2 or len(prompt) < 4: raise ValueError("A playbook needs a name and what to do.")
    if agent_memory.SECRETY.search(prompt + " " + name): raise ValueError("Playbooks can't hold passwords, keys or card numbers.")
    xs = [p for p in _load("playbooks", user["username"], []) if p["name"].lower() != name.lower()]
    p = {"id": uuid.uuid4().hex[:10], "name": name, "prompt": prompt, "steps": [str(s)[:160] for s in (steps or [])][:12], "source": source, "created": time.time(), "uses": 0}
    xs.append(p); _save("playbooks", user["username"], xs[-50:]); return p

def delete_playbook(user, pid):
    xs = _load("playbooks", user["username"], []); keep = [p for p in xs if p["id"] != pid]
    _save("playbooks", user["username"], keep); return len(xs) - len(keep)

def use_playbook(user, name_or_id):
    xs = _load("playbooks", user["username"], []); k = str(name_or_id or "").lower().strip()
    p = next((p for p in xs if p["id"] == k or p["name"].lower() == k), None) or next((p for p in xs if k and k in p["name"].lower()), None)
    if p:
        p["uses"] = int(p.get("uses") or 0) + 1; p["last_used"] = time.time(); _save("playbooks", user["username"], xs)
    return p

def forget_fact(user, fact):
    from . import agent_memory as AM
    with AM._L:
        cur = AM.items(user["username"]); keep = [x for x in cur if x["fact"] != fact]
        AM._p(user["username"]).write_text(json.dumps(keep))
    return len(cur) - len(keep)

# ======================================================================== per-tool approval rules (tightening only)
RULES = ("ask", "always_ask", "block")
def rules():
    from . import settings
    v = _safe(lambda: settings.get("office_tool_rules", {}), {}) or {}
    return {k: v for k, v in v.items() if v in RULES}

def rule(aid): return rules().get(aid, "ask")

def set_rule(aid, value, by):
    from . import settings, exec_hub
    exec_hub.load_areas()
    if aid not in exec_hub.AREAS: raise KeyError(aid)
    if value not in RULES: raise ValueError("Rule must be ask, always_ask or block.")
    cur = rules(); cur[aid] = value
    if value == "ask": cur.pop(aid, None)
    settings.put("office_tool_rules", cur, by=by)
    if value in ("always_ask", "block") and exec_hub.standing(aid):
        _safe(lambda: exec_hub.set_standing(aid, False, by))
    db.audit(by, "tool_rule_set", aid, value)
    return {"area": aid, "rule": value}

def rules_view():
    from . import exec_hub
    exec_hub.load_areas(); r = rules(); out = []
    from . import member_surface
    seen = set()
    for aid, a in sorted(exec_hub.AREAS.items()):
        label = "Checkout payments" if aid == "whop" else a.get("label") or aid
        visible = member_surface.text(label).strip().casefold()
        if visible in seen:
            continue
        seen.add(visible)
        out.append({"id": aid, "label": label, "gated_ops": sorted(k for k, o in (a.get("ops") or {}).items() if o.get("gate") and not exec_hub.setup_op(aid, k, o)), "rule": r.get(aid, "ask"),
                    "standing": bool((_safe(lambda aid=aid: exec_hub.standing(aid), {}) or {}).get("on")), "mode": _safe(lambda aid=aid: exec_hub.mode(aid), "setup")})
    return {"rules": out, "choices": [{"id": "ask", "label": "Ask before sends, spend and posts (default)"},
                                      {"id": "always_ask", "label": "Ask before every action, even reads"},
                                      {"id": "block", "label": "Never use this tool"}]}

# ======================================================================== built-in pipeline (lightweight CRM)
STAGES = ("lead", "contacted", "call_booked", "proposal", "won", "lost")
STAGE_LABEL = {"lead": "Lead", "contacted": "Contacted", "call_booked": "Call booked", "proposal": "Proposal", "won": "Won", "lost": "Lost"}
_ready = set()
def _deals_init():
    p = str(db.path())
    if db.prepared(_ready, "office_deals"): return
    db.x("""CREATE TABLE IF NOT EXISTS office_deals(id TEXT PRIMARY KEY, owner TEXT, name TEXT, company TEXT, email TEXT, stage TEXT, value REAL,
            currency TEXT, next_step TEXT, due TEXT, notes TEXT, source TEXT, created REAL, updated REAL, stage_changed REAL, closed REAL)""")
    _ready.add(p)

def deals(user):
    _deals_init()
    return [dict(r) for r in db.q("SELECT * FROM office_deals ORDER BY updated DESC LIMIT 500")]

def _deal_clean(p, partial=False):
    out = {}
    for k, n in (("name", 120), ("company", 120), ("email", 200), ("next_step", 240), ("notes", 2000), ("source", 60), ("currency", 3)):
        if k in p: out[k] = re.sub(r"[\x00-\x1f]", " ", str(p.get(k) or "")).strip()[:n]
    if "stage" in p:
        if p["stage"] not in STAGES: raise ValueError("Unknown stage.")
        out["stage"] = p["stage"]
    if "value" in p:
        try: v = float(p.get("value") or 0)
        except (TypeError, ValueError): raise ValueError("Value must be a number.")
        if not 0 <= v <= 10_000_000: raise ValueError("Value out of range.")
        out["value"] = v
    if "due" in p:
        d = str(p.get("due") or "").strip()
        if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d): raise ValueError("Due date must be YYYY-MM-DD.")
        out["due"] = d
    if not partial and not out.get("name"): raise ValueError("A deal needs a name.")
    return out

def add_deal(user, p):
    _deals_init(); d = _deal_clean(p); now = time.time(); did = uuid.uuid4().hex[:12]
    d.setdefault("stage", "lead"); d.setdefault("currency", "GBP")
    if _n("SELECT COUNT(*) n FROM office_deals") >= 2000: raise ValueError("Pipeline is full (2,000 deals). Archive won/lost deals first.")
    cols = ["id", "owner", "created", "updated", "stage_changed"] + list(d)
    db.x(f"INSERT INTO office_deals({','.join(cols)}) VALUES({','.join('?' * len(cols))})", (did, user["username"], now, now, now, *d.values()))
    db.audit(user["username"], "deal_added", did, d.get("name", "")[:60]); return get_deal(did)

def get_deal(did):
    _deals_init(); r = db.q("SELECT * FROM office_deals WHERE id=?", (did,), one=True); return dict(r) if r else None

def update_deal(user, did, p):
    cur = get_deal(did)
    if not cur: raise KeyError(did)
    d = _deal_clean(p, partial=True); now = time.time()
    if not d: return cur
    extra = {"updated": now}
    if d.get("stage") and d["stage"] != cur["stage"]:
        extra["stage_changed"] = now
        extra["closed"] = now if d["stage"] in ("won", "lost") else None
    allv = {**d, **extra}
    db.x("UPDATE office_deals SET " + ", ".join(f"{k}=?" for k in allv) + " WHERE id=?", (*allv.values(), did))
    if "stage" in d and d["stage"] != cur["stage"]: db.audit(user["username"], "deal_stage", did, f"{cur['stage']} -> {d['stage']}")
    return get_deal(did)

def delete_deal(user, did):
    _deals_init(); db.x("DELETE FROM office_deals WHERE id=?", (did,)); db.audit(user["username"], "deal_deleted", did, ""); return {"deleted": did}

# ======================================================================== finance (Stripe, read-only)
_fin = {}
def finance(cached_only=False):
    from . import tenancy, exec_hub
    key = (tenancy.current() or {}).get("id") or "owner"
    c = _fin.get(key)
    if c and time.time() - c[0] < 600: return c[1]
    if cached_only: return {"status": "not_loaded", "note": "Open Finance to load Stripe figures."}
    exec_hub.load_areas()
    m = _safe(lambda: exec_hub.mode("stripe_pay"), "setup")
    if m == "practice":
        v = {"status": "practice", "note": "Stripe is in PRACTICE mode, so there are no real figures to show. Connect Stripe (read access on Charges, Subscriptions, Balance) for the finance view."}
    elif m != "live":
        v = {"status": "not_connected", "note": "Stripe isn't connected. Connect it on the Actions page (a restricted key with READ on Charges, Subscriptions and Balance is enough) and this view fills in."}
    else:
        v = _stripe_finance(exec_hub)
    _fin[key] = (time.time(), v); return v

def _stripe_finance(exec_hub):
    from .areas import stripe_pay as S
    h = exec_hub.Http("stripe_pay", "live"); ctx = exec_hub.ctx_for("stripe_pay", "live"); now = int(time.time())
    out = {"status": "ok", "source": "Stripe (read-only)", "missing": []}
    try:
        bal = S.api(h, ctx, "GET", "/balance"); out["livemode"] = bool(bal.get("livemode"))
        out["balance"] = [{"currency": x.get("currency"), "available": S.money(int(x.get("amount") or 0), x.get("currency") or "gbp")} for x in bal.get("available") or []]
    except Exception: out["missing"].append("balance")
    def charges(since, until):
        tot, refunds, n, cur, after = {}, 0, 0, "gbp", None
        for _ in range(10):
            params = {"limit": 100, "created[gte]": since, "created[lt]": until, **({"starting_after": after} if after else {})}
            j = S.api(h, ctx, "GET", "/charges", params=params); rows = j.get("data") or []
            for c in rows:
                if c.get("status") != "succeeded": continue
                cur = c.get("currency") or cur; amt = int(c.get("amount") or 0) - int(c.get("amount_refunded") or 0)
                tot[cur] = tot.get(cur, 0) + amt; refunds += int(c.get("amount_refunded") or 0); n += 1
            if not j.get("has_more") or not rows: break
            after = rows[-1].get("id")
        return tot, refunds, n
    try:
        t30, r30, n30 = charges(now - 30 * DAY, now); tp, _, np_ = charges(now - 60 * DAY, now - 30 * DAY)
        cur = max(t30, key=t30.get) if t30 else (max(tp, key=tp.get) if tp else "gbp")
        out.update(currency=cur, revenue_30d=t30.get(cur, 0), revenue_prev_30d=tp.get(cur, 0), payments_30d=n30, refunds_30d=r30,
                   revenue_30d_label=S.money(t30.get(cur, 0), cur), revenue_prev_label=S.money(tp.get(cur, 0), cur))
        d = _pct(t30.get(cur, 0), tp.get(cur, 0))
        out["moved"] = [f"Revenue {'up' if d > 0 else 'down'} {abs(d):.0f}% vs the previous 30 days ({out['revenue_prev_label']} -> {out['revenue_30d_label']})."] if d is not None and abs(d) >= 5 else []
    except Exception:
        out["missing"].append("charges"); out.setdefault("revenue_30d_label", "n/a"); out["moved"] = []
    try:
        mrr, subs, after = 0, 0, None
        for _ in range(10):
            j = S.api(h, ctx, "GET", "/subscriptions", params={"status": "active", "limit": 100, **({"starting_after": after} if after else {})}); rows = j.get("data") or []
            for s in rows:
                subs += 1
                for it in ((s.get("items") or {}).get("data") or []):
                    pr = it.get("price") or {}; rec = pr.get("recurring") or {}; amt = int(pr.get("unit_amount") or 0) * int(it.get("quantity") or 1)
                    per = {"day": 30, "week": 4.345, "month": 1, "year": 1 / 12}.get(rec.get("interval"), 1) / max(1, int(rec.get("interval_count") or 1))
                    mrr += amt * per
            if not j.get("has_more") or not rows: break
            after = rows[-1].get("id")
        out.update(mrr=int(mrr), mrr_label=S.money(int(mrr), out.get("currency", "gbp")), active_subscriptions=subs)
    except Exception: out["missing"].append("subscriptions")
    if out["missing"]: out["note"] = "Your Stripe key can't read: " + ", ".join(out["missing"]) + ". Add READ access for those in Stripe to fill them in."
    return out

# ======================================================================== finished files: PDF / XLSX / CSV
def _xlsx(sheets):
    import xlsxwriter
    buf = io.BytesIO(); wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False})   # security-audit S-02: AI/web text is never a live formula
    hd = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#121217", "border": 0})
    for name, head, rows in sheets:
        ws = wb.add_worksheet(re.sub(r"[\[\]:*?/\\]", "", name)[:31] or "Sheet")
        ws.write_row(0, 0, head, hd)
        for i, r in enumerate(rows, 1): ws.write_row(i, 0, ["" if v is None else v for v in r])
        for j, h in enumerate(head): ws.set_column(j, j, max(10, min(48, max([len(str(h))] + [len(str(r[j])) for r in rows[:200] if j < len(r)]) + 2)))
        ws.freeze_panes(1, 0)
    wb.close(); return buf.getvalue()

def _csv(head, rows):
    s = io.StringIO(); w = csv.writer(s)
    def cell(v):
        v = "" if v is None else v
        return ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v    # no spreadsheet formula injection
    w.writerow(head); [w.writerow([cell(v) for v in r]) for r in rows]; return s.getvalue().encode("utf-8-sig")

def _brand():
    from . import config
    return config.brand()

def _label():
    from . import tenancy
    t = tenancy.current() or {}
    return (t.get("name") if t.get("kind") == "client" else "") or "Your workspace"

def export(what, fmt, user, ref=None):
    """Returns (bytes, filename, media_type)."""
    from . import pdfout
    fmt = fmt.lower(); stamp = datetime.now(TZ).strftime("%Y-%m-%d")
    if what == "board":   # monthly board pack / investor update (office_chat.board_pack, facts only)
        from . import office_chat
        if fmt == "pdf": return office_chat.board_pdf(user), f"board-pack-{stamp}.pdf", "application/pdf"
        b = office_chat._cached_board(user)
        head = ["Section", "Line"]; rows = []; sec = ""
        for k, s_ in office_chat._md_lines(b["markdown"]):
            if k == "h": sec = s_
            else: rows.append([sec, s_])
        rows = [["Key numbers", f"{t['label']}: {t['value']}"] for t in b["facts"]["tiles"]] + rows
        return (_xlsx([("Board pack", head, rows)]), f"board-pack-{stamp}.xlsx", XLSX) if fmt == "xlsx" else (_csv(head, rows), f"board-pack-{stamp}.csv", "text/csv")
    if what == "pulse":
        p = pulse(user)
        rows = [[t["label"], str(t["value"]), t.get("hint") or ""] for t in p["tiles"]]
        if fmt == "pdf":
            d = pdfout.Doc("Business pulse", f"{p['date']}  ·  {_label()}" + ("  ·  DEMO data" if p["demo"] else ""), _brand())
            d.tiles([(t["label"], t["value"], t.get("hint") or "") for t in p["tiles"]])
            d.h("What moved"); d.bullets(p["moved"] or ["Nothing moved enough to call out since last week."])
            if p["why"]: d.h("Why it matters"); d.bullets(p["why"])
            if p["ads"]["status"] == "ok" and p["ads"]["high_findings"]: d.h("Ads to look at"); d.bullets([f["title"] for f in p["ads"]["high_findings"]])
            gaps = [f"{k}: not tracked yet" for k, v in p["sources"].items() if v not in ("ok", "not_charged")]
            if gaps: d.h("Not tracked yet", 11); d.note(". ".join(gaps) + ". Connect the source and the next pulse includes it.")
            d.note("Figures come only from this workspace's own data and connected tools. Nothing is estimated or invented.")
            return d.bytes(), f"business-pulse-{stamp}.pdf", "application/pdf"
        head = ["Metric", "Value", "Note"]; rows += [["What moved", m, ""] for m in p["moved"]]
        return (_xlsx([("Pulse", head, rows)]), f"business-pulse-{stamp}.xlsx", XLSX) if fmt == "xlsx" else (_csv(head, rows), f"business-pulse-{stamp}.csv", "text/csv")
    if what == "ads":
        from . import ads_analysis
        rid = ref or ((ads_analysis.recent_runs(1) or [{}])[0].get("id"))
        r = ads_analysis.get_run(rid) if rid else None
        if not r: raise KeyError("No ad analysis to export yet.")
        head = ["Platform", "Ad", "Spend", "Impressions", "Clicks", "CTR %", "Conversions", "CPA", "Hook rate %"]
        rows = []
        for p in r.get("platforms") or []:
            for a in p.get("ads") or []:
                m = a.get("m") or a.get("metrics") or {}
                rows.append([p.get("platform"), a.get("name") or a.get("id"), m.get("spend"), m.get("impressions"), m.get("clicks"), m.get("ctr"), m.get("conversions"), m.get("cpa"), m.get("hook_rate")])
        fx = [[f.get("severity"), f.get("title") or f.get("text"), "; ".join(str(x.get("label") or x.get("op") or "") for x in f.get("actions") or [])] for f in r.get("findings") or []]
        if fmt == "pdf":
            rng = r.get("range") or {}
            d = pdfout.Doc("Ad analysis", f"{rng.get('since', '')} to {rng.get('until', '')}  ·  {_label()}" + ("  ·  DEMO data" if r.get("demo") else ""), _brand())
            tl = []
            for p in r.get("platforms") or []:
                t = p.get("totals") or {}
                tl += [(f"{p.get('platform')} spend", _money(t.get("spend") or 0), ""), (f"{p.get('platform')} CPA", _money(t["cpa"]) if t.get("cpa") else "n/a", "")]
            if tl: d.tiles(tl[:8])
            if r.get("headline"): d.p(r["headline"], 11, bold=True)
            if fx: d.h("Findings and fixes"); d.table(["Priority", "Finding", "Suggested fix (waits for your tap)"], fx, [1, 4, 3])
            if rows: d.h("Ads"); d.table(head, [[x if not isinstance(x, float) else round(x, 2) for x in row] for row in rows[:300]], [1.2, 3, 1, 1.2, 1, 0.8, 1, 0.9, 1])
            return d.bytes(), f"ad-analysis-{stamp}.pdf", "application/pdf"
        if fmt == "xlsx": return _xlsx([("Ads", head, rows), ("Findings", ["Priority", "Finding", "Fix"], fx)]), f"ad-analysis-{stamp}.xlsx", XLSX
        return _csv(head, rows), f"ad-analysis-{stamp}.csv", "text/csv"
    if what == "usage":
        u = usage_breakdown(30)
        head = ["Feature", "Credits", "Share %"]; rows = [[f["label"], f["credits"], f["share"]] for f in u["by_feature"]]
        days = [[d["day"], d["credits"]] for d in u["by_day"]]
        if fmt == "pdf":
            d = pdfout.Doc("Usage and credits", f"Last 30 days  ·  {_label()}", _brand())
            fc = u["forecast"]
            d.tiles([("Used (30 days)", f"{u['total']:,.0f}", "credits"), ("Daily pace", f"{fc['daily_rate']:,.0f}", "credits/day"),
                     ("Balance", f"{u['balance']:,.0f}" if u.get("balance") is not None else "n/a", ""), ("Days left", f"{fc['days_left']:.0f}" if fc.get("days_left") is not None else "n/a", "at this pace")])
            d.p(u["policy"]["text"], 9.5)
            d.h("Where credits went"); d.table(head, rows or [["No metered usage yet", "", ""]], [4, 1, 1])
            d.h("By day (UTC)"); d.table(["Day", "Credits"], days or [["-", "0"]], [2, 1])
            return d.bytes(), f"usage-{stamp}.pdf", "application/pdf"
        if fmt == "xlsx": return _xlsx([("By feature", head, rows), ("By day", ["Day", "Credits"], days)]), f"usage-{stamp}.xlsx", XLSX
        return _csv(head, rows), f"usage-{stamp}.csv", "text/csv"
    if what == "pipeline":
        head = ["Name", "Company", "Email", "Stage", "Value", "Currency", "Next step", "Due", "Updated"]
        rows = [[d["name"], d.get("company"), d.get("email"), STAGE_LABEL.get(d["stage"], d["stage"]), d.get("value"), d.get("currency"), d.get("next_step"), d.get("due"),
                 datetime.fromtimestamp(d.get("updated") or 0, TZ).strftime("%Y-%m-%d")] for d in deals(user)]
        if fmt == "pdf":
            d = pdfout.Doc("Pipeline", f"{stamp}  ·  {_label()}", _brand()); ps = _pipeline_section(user)
            if ps["status"] == "ok": d.tiles([("Open deals", ps["open"], ""), ("Open value", _money(ps["open_value"]), ""), ("Won 30d", ps["won_30d"], _money(ps["won_value_30d"])), ("Stale", ps["stale"], "7+ days quiet")])
            d.table(["Name", "Company", "Stage", "Value", "Next step", "Due"], [[r[0], r[1], r[3], r[4], r[6], r[7]] for r in rows] or [["No deals yet", "", "", "", "", ""]], [2, 2, 1.2, 1, 3, 1.2])
            return d.bytes(), f"pipeline-{stamp}.pdf", "application/pdf"
        if fmt == "xlsx": return _xlsx([("Pipeline", head, rows)]), f"pipeline-{stamp}.xlsx", XLSX
        return _csv(head, rows), f"pipeline-{stamp}.csv", "text/csv"
    if what == "audit":
        head = ["When (Europe/London)", "Who", "Action", "Target", "Detail"]
        rows = [[datetime.fromtimestamp(r["ts"] or 0, TZ).strftime("%Y-%m-%d %H:%M"), r["actor"], r["action"], r["target"], r["detail"]]
                for r in db.q("SELECT * FROM audit ORDER BY id DESC LIMIT 5000")]
        if fmt == "xlsx": return _xlsx([("Audit", head, rows)]), f"audit-{stamp}.xlsx", XLSX
        if fmt == "pdf":
            d = pdfout.Doc("Audit log", f"{stamp}  ·  {_label()}", _brand()); d.table(head, rows[:1500] or [["-", "", "", "", ""]], [1.6, 1, 1.4, 1.4, 3]); return d.bytes(), f"audit-{stamp}.pdf", "application/pdf"
        return _csv(head, rows), f"audit-{stamp}.csv", "text/csv"
    if what == "client":
        from . import client_memory as CM
        c = CM.get(user, ref or "")
        if not c: raise KeyError("Client not found.")
        p = c.get("profile") or {}
        def sec(v):
            if isinstance(v, dict): return v.get("summary") or "; ".join(f"{k}: {x}" for k, x in v.items() if isinstance(x, (str, int, float)))
            if isinstance(v, list): return "; ".join(str(x.get("text") if isinstance(x, dict) else x) for x in v[:12])
            return str(v or "")
        fields = [(k.replace("_", " ").title(), sec(v)) for k, v in p.items() if sec(v)]
        hist = [[datetime.fromtimestamp(h.get("at") or 0, TZ).strftime("%Y-%m-%d"), h.get("kind"), str(h.get("text") or "")[:300]] for h in c.get("history") or []]
        if fmt == "pdf":
            d = pdfout.Doc(f"Client report: {c['name']}"[:70], f"{stamp}  ·  {_label()}", _brand())
            if c.get("website"): d.p(f"Website: {c['website']}", 9.5)
            for k, v in fields: d.h(k, 12); d.p(v)
            if hist: d.h("Recent work"); d.table(["Date", "Type", "What"], hist, [1, 1, 5])
            if not fields and not hist: d.p("Nothing recorded for this client yet.")
            return d.bytes(), f"client-{CM.slug(c['name'])}-{stamp}.pdf", "application/pdf"
        head = ["Section", "Detail"]; rows = fields + [[f"History {h[0]}", f"{h[1]}: {h[2]}"] for h in hist]
        if fmt == "xlsx": return _xlsx([("Client", head, rows)]), f"client-{CM.slug(c['name'])}-{stamp}.xlsx", XLSX
        return _csv(head, rows), f"client-{CM.slug(c['name'])}-{stamp}.csv", "text/csv"
    raise KeyError(f"Unknown export: {what}")

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# ======================================================================== clean workspace + account delete (client workspaces only, flag OFF by default)
import os, shutil, sqlite3
KEEP_TABLES = {"users", "sessions", "settings", "connections", "audit", "usage_events", "ex_actions", "sqlite_sequence", "join_codes", "invites",
               "erased_contacts", "erase_receipts"}   # g21: a wipe never drops the suppression hashes or the erase receipts
KEEP_PREFIX = ("credit_", "oauth", "tenant", "billing")
WIPE_PHRASE = "WIPE MY WORKSPACE"
DELETE_PHRASE = "DELETE MY ACCOUNT"
def wipe_enabled(): return os.environ.get("OPERATOR_VIKTOR_WIPE", "") == "1"

def _guard_client():
    from . import tenancy
    t = tenancy.current() or {}
    if t.get("kind") != "client" or t.get("legacy") or not t.get("id"): raise PermissionError("The owner workspace can't be wiped or deleted from the app.")
    return t

# addendum c87a9f85 E-14: the number a member sees is what THEY made, never schema, system defaults or seed rows ("146 items now" on a
# brand-new workspace). The wipe itself still clears every non-kept table; this only decides what is counted and shown.
MEMBER_CONTENT = {"threads": "chats", "deliverables": "builds", "biz_builds": "builds", "leads": "leads", "vsl_leads": "leads", "chain_leads": "leads",
                  "office_deals": "deals", "memories": "memory", "member_memory": "memory", "uploads": "uploads", "clients": "clients"}

def workspace_data_state():
    from . import tenancy
    t = tenancy.current() or {}; client = t.get("kind") == "client" and not t.get("legacy")
    counts = {}
    if client:
        for r in db.q("SELECT name FROM sqlite_master WHERE type='table'"):
            n = r["name"]
            if n in KEEP_TABLES or n.startswith(KEEP_PREFIX): continue
            c = _n(f'SELECT COUNT(*) n FROM "{n}"')
            if c: counts[n] = c
    pend = None
    if client:
        try: pend = pending_delete(t["id"])
        except Exception: pend = None
    items = {}
    for n, label in MEMBER_CONTENT.items():
        if counts.get(n): items[label] = items.get(label, 0) + counts[n]
    return {"enabled": wipe_enabled() and client, "client": client, "pending_delete": pend, "wipe_phrase": WIPE_PHRASE, "delete_phrase": DELETE_PHRASE,
            "rows": sum(items.values()), "items": items, "tables": counts, "keeps": "Your login, team, connected apps, credits, plan and the audit log are kept.",
            "note": ("" if client else "This is the owner workspace. It can't be wiped or deleted from here.") or
                    ("" if wipe_enabled() else "You can't wipe the workspace yourself yet. Ask support for a wipe and it's done for you within 30 days.")}

def wipe(user, phrase):
    t = _guard_client()
    if not wipe_enabled(): raise PermissionError("Workspace wipe isn't switched on yet.")
    if (phrase or "").strip().upper() != WIPE_PHRASE: raise ValueError(f'Type "{WIPE_PHRASE}" to confirm.')
    from . import tenancy
    d = tenancy.tenant_dir(t["id"]); bk = d / "wipe_backups"; bk.mkdir(exist_ok=True)
    for f in bk.glob("*.db"):
        if time.time() - f.stat().st_mtime > 7 * DAY: f.unlink(missing_ok=True)
    snap = bk / f"{int(time.time())}.db"
    src = sqlite3.connect(str(db.path())); dst = sqlite3.connect(str(snap))
    try: src.backup(dst)
    finally: dst.close(); src.close()
    os.chmod(snap, 0o600)
    gone = {}
    for r in db.q("SELECT name FROM sqlite_master WHERE type='table'"):
        n = r["name"]
        if n in KEEP_TABLES or n.startswith(KEEP_PREFIX) or n.startswith("sqlite_"): continue
        c = _n(f'SELECT COUNT(*) n FROM "{n}"')
        if c: db.x(f'DELETE FROM "{n}"'); gone[n] = c
    for name in ("agent_memory", "notifications", "schedules", "playbooks", "office_dismissed"):
        p = agent_memory.scope_dir(name)
        for f in p.glob("*.json"): f.unlink(missing_ok=True)
    try:
        from . import sites
        for f in sites.root().glob("*/site.json"):
            try: m = json.loads(f.read_text())
            except Exception: continue
            if m.get("tenant") == t["id"]: shutil.rmtree(f.parent, ignore_errors=True); gone["sites"] = gone.get("sites", 0) + 1
    except Exception: pass
    db.audit(user["username"], "workspace_wiped", t["id"], f"{sum(gone.values())} rows; snapshot kept 7 days")
    return {"wiped": True, "removed": gone, "backup_days": 7, "message": "Workspace wiped. A private snapshot is kept for 7 days in case you change your mind, then it's deleted."}

CANCEL_DAYS = 7     # F-100: a member can take a deletion request back for 7 days; nothing is erased before that
ERASE_DAYS = 30
_DDR = "CREATE TABLE IF NOT EXISTS data_deletion_requests(code TEXT PRIMARY KEY, source TEXT, subject TEXT, status TEXT, detail TEXT, created REAL, done REAL)"

def _london(ts): return datetime.fromtimestamp(ts, ZoneInfo("Europe/London")).strftime("%d %b %Y, %H:%M")

def pending_delete(tid):
    """The open in-app deletion request for this workspace (or None), with its cancel deadline."""
    with db.use(db.DB):
        db.x(_DDR)
        r = db.q("SELECT * FROM data_deletion_requests WHERE source='workspace_owner' AND subject=? AND status='pending' ORDER BY created DESC LIMIT 1", (tid,), one=True)
    if not r: return None
    until = float(r["created"]) + CANCEL_DAYS * 86400
    return {"code": r["code"], "requested": _london(float(r["created"])), "cancel_until": _london(until), "can_cancel": time.time() < until,
            "erase_from": _london(until), "erase_by": _london(float(r["created"]) + ERASE_DAYS * 86400)}

def request_delete(user, phrase):
    t = _guard_client()
    if (phrase or "").strip().upper() != DELETE_PHRASE: raise ValueError(f'Type "{DELETE_PHRASE}" to confirm.')
    if user.get("role") != "owner": raise PermissionError("Only the workspace owner can delete the account.")
    from . import legal, tenancy
    _safe(lambda: legal._init())
    open_ = pending_delete(t["id"])
    if open_:   # asking twice never files two requests
        return {"requested": True, "code": open_["code"], "suspended": False, "pending": open_,
                "message": f"Deletion is already requested (reference {open_['code']}). You can cancel it until {open_['cancel_until']} (UK time)."}
    code = "WD" + uuid.uuid4().hex[:8].upper()
    with db.use(db.DB):
        db.x(_DDR)
        db.x("INSERT INTO data_deletion_requests VALUES(?,?,?,?,?,?,?)", (code, "workspace_owner", t["id"], "pending", "account delete requested in app", time.time(), None))
        db.audit(user["username"], "account_delete_requested", t["id"], code)
    pend = pending_delete(t["id"])
    if wipe_enabled():
        tenancy.suspend(t["id"], by=user["username"])
        return {"requested": True, "code": code, "suspended": True, "pending": pend,
                "message": f"Your workspace is closed and queued for permanent deletion within {ERASE_DAYS} days. Changed your mind? Contact support before {pend['cancel_until']} (UK time). Reference {code}."}
    return {"requested": True, "code": code, "suspended": False, "pending": pend,
            "message": f"Deletion requested. Nothing is erased for {CANCEL_DAYS} days: you can cancel here until {pend['cancel_until']} (UK time). After that it's completed within {ERASE_DAYS} days. Reference {code}."}

def cancel_delete(user, code=None, by_platform=False):
    """Take a pending deletion request back within the cancel window. The member (workspace owner) cancels their own; the platform
    owner can cancel one from the deletion queue (e.g. a suspended member who asked support)."""
    from . import tenancy
    if by_platform:
        with db.use(db.DB):
            db.x(_DDR); r = db.q("SELECT * FROM data_deletion_requests WHERE code=? AND source='workspace_owner'", ((code or "").strip().upper(),), one=True)
        if not r: raise KeyError("No such deletion request.")
        tid = r["subject"]
    else:
        tid = _guard_client()["id"]
        if user.get("role") != "owner": raise PermissionError("Only the workspace owner can cancel the deletion.")
    p = pending_delete(tid)
    if not p or (code and p["code"] != (code or "").strip().upper()): raise KeyError("There's no open deletion request to cancel.")
    if not p["can_cancel"]: raise ValueError(f"The {CANCEL_DAYS}-day cancel window ended on {p['cancel_until']} (UK time). Contact support.")
    with db.use(db.DB):
        db.x("UPDATE data_deletion_requests SET status='cancelled', done=?, detail=detail || ' | cancelled by ' || ? WHERE code=? AND status='pending'",
             (time.time(), "platform owner" if by_platform else "workspace owner", p["code"]))
        db.audit(user["username"], "account_delete_cancelled", tid, p["code"])
    _safe(lambda: tenancy.resume(tid, by=user["username"]))   # a request that closed the workspace reopens it (no-op if it was never suspended)
    return {"cancelled": True, "code": p["code"], "message": f"Deletion cancelled (reference {p['code']}). Nothing was erased."}

def deletion_queue(limit=200):
    """Platform owner's queue: every in-app and Meta deletion request with its window and due date (erasing stays a deliberate step)."""
    from . import tenancy
    with db.use(db.DB):
        db.x(_DDR); rows = db.q("SELECT * FROM data_deletion_requests ORDER BY created DESC LIMIT ?", (int(limit),))
    out, now = [], time.time()
    for r in rows:
        c = float(r["created"] or 0); name = r["subject"]
        if r["source"] == "workspace_owner":
            try: name = (tenancy.get(r["subject"]) or {}).get("name") or r["subject"]
            except Exception: pass
        out.append({"code": r["code"], "source": r["source"], "workspace": name, "status": r["status"], "requested": _london(c) if c else "",
                    "cancel_until": _london(c + CANCEL_DAYS * 86400) if c else "", "due": _london(c + ERASE_DAYS * 86400) if c else "",
                    "in_cancel_window": r["status"] == "pending" and now < c + CANCEL_DAYS * 86400,
                    "overdue": r["status"] == "pending" and now > c + ERASE_DAYS * 86400})
    return {"requests": out, "pending": sum(1 for x in out if x["status"] == "pending"), "overdue": sum(1 for x in out if x["overdue"]),
            "cancel_days": CANCEL_DAYS, "erase_days": ERASE_DAYS}

# F-100 (UK GDPR Art. 15/20): a member downloads everything their workspace holds as one ZIP of JSON files. Read-only. Login secrets,
# sessions, connected-app tokens and the platform's own tenant/billing rows are never in it; any column whose name looks like a
# credential is dropped from every table.
EXPORT_SKIP = {"sessions", "connections", "join_codes", "invites", "sqlite_sequence", "audit"}   # audit: internal, and it can echo setting values
EXPORT_SKIP_PREFIX = ("oauth", "tenant", "billing", "sqlite_")
# Audit 596 item 34: the users table keeps the password hash in a column called "pw", which none of the words below matched, so the
# ZIP carried every teammate's hash (tests/test_audit_596_ops.py). "pw" as a whole word in a column name is dropped, and any value
# shaped like a stored password hash is masked wherever it turns up.
SECRET_COL = re.compile(r"(?<![a-z])pw(?![a-z])|pass|hash|secret|token|cookie|api_?key|salt|otp|session|refresh|private|signature|webhook", re.I)
PW_HASH_VALUE = re.compile(r"^(?:pbkdf2_[a-z0-9]+\$|\$2[aby]\$|\$argon2|scrypt[:$])", re.I)
SECRET_SETTING = re.compile(r"secret|token|api_?key|password|webhook|oauth|session|private|signature|stripe", re.I)
EXPORT_MAX_ROWS = 50000
def export_bytes(user):
    """-> (filename, zip bytes) for the caller's own client workspace."""
    import zipfile
    t = _guard_client()
    if user.get("role") != "owner": raise PermissionError("Only the workspace owner can download the workspace's data.")
    buf = io.BytesIO(); manifest = {"workspace": t.get("name") or t["id"], "exported_at": datetime.now(ZoneInfo("Europe/London")).isoformat(timespec="seconds"),
                                    "by": user.get("username"), "tables": {}, "files": [],
                                    "not_included": "Passwords, sign-in sessions and connected-app tokens are never exported."}
    hidden = set()   # values of credential-like settings: masked wherever else they turn up
    try:
        for row in db.q("SELECT * FROM settings"):
            d = dict(row); k = str(d.get("key") or d.get("k") or "")
            if SECRET_SETTING.search(k):
                for v in d.values():
                    if v is None or str(v) == k: continue
                    sv = str(v); hidden.add(sv)
                    try:
                        j = json.loads(sv)
                        if isinstance(j, str): hidden.add(j)
                    except Exception: pass
    except Exception: pass
    hidden = sorted((h for h in hidden if len(h) >= 6), key=len, reverse=True)
    def _mask(v):
        if isinstance(v, (bytes, bytearray)): v = v.decode("utf-8", "replace")
        if isinstance(v, str):
            if PW_HASH_VALUE.match(v): return "[hidden]"
            for h in hidden:
                if h in v: v = v.replace(h, "[hidden]")
        return v
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in db.q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            n = r["name"]
            if n in EXPORT_SKIP or n.startswith(EXPORT_SKIP_PREFIX): continue
            try: rows = db.q(f'SELECT * FROM "{n}" LIMIT {EXPORT_MAX_ROWS}')
            except Exception: continue
            if not rows: continue
            out = []
            for row in rows:
                d = {k: v for k, v in dict(row).items() if not SECRET_COL.search(k)}
                if n == "settings" and SECRET_SETTING.search(str(d.get("key") or d.get("k") or "")): continue
                out.append({k: _mask(v) for k, v in d.items()})
            if not out: continue
            z.writestr(f"tables/{n}.json", json.dumps(out, default=str, ensure_ascii=False, indent=1)); manifest["tables"][n] = len(out)
        for name in ("agent_memory", "notifications", "schedules", "playbooks"):
            try:
                for f in sorted(agent_memory.scope_dir(name).glob("*.json"))[:2000]:
                    z.writestr(f"{name}/{f.name}", f.read_bytes()); manifest["files"].append(f"{name}/{f.name}")
            except Exception: pass
        try:
            from . import sites
            for s in sites.mine(user):
                d = sites._dir(s["slug"])
                for fn in ("site.json", "submissions.jsonl"):
                    if (d / fn).exists(): z.writestr(f"sites/{s['slug']}/{fn}", (d / fn).read_bytes()); manifest["files"].append(f"sites/{s['slug']}/{fn}")
        except Exception: pass
        z.writestr("README.txt", f"Your {_brand()} workspace data.\n\ntables/*.json: one file per kind of record (chats, builds, leads, memory, credits...).\n"
                                 "sites/: your pages and the form entries they collected.\nmanifest.json: what is in this file.\n"
                                 "Passwords, sign-in sessions and connected-app tokens are never exported.\n")
        z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
    try: db.audit(user.get("username") or "owner", "workspace_data_exported", t["id"], f"{len(manifest['tables'])} tables")
    except Exception: pass
    return f"mbang-ai-data-{datetime.now(ZoneInfo('Europe/London')).strftime('%Y%m%d-%H%M')}.zip", buf.getvalue()

# ======================================================================== chat: pulse, plan my day, exports, playbooks, build a tool
R_PULSE = re.compile(r"^\s*(?:(?:show|give|get|send|run|what'?s)\s+(?:me\s+)?)?(?:my|the)?\s*(?:daily\s+|morning\s+|weekly\s+)?(?:business\s+pulse|pulse(?:\s+check)?|morning\s+brief(?:ing)?)\s*[.!?]*\s*$", re.I)
R_PLAN = re.compile(r"^\s*(?:(?:can you |please )?plan (?:out )?my day|what should i (?:do|work on|focus on) today|what'?s on (?:for )?today|what needs me today)\s*[.!?]*\s*$", re.I)
R_EXPORT = re.compile(r"\b(?:export|download|give me|send me|get me|make|turn)\b.{0,60}?\b(pdf|xlsx|excel|spreadsheet|csv)\b|\b(pdf|xlsx|excel|csv)\b.{0,10}\b(?:of|for)\b.{0,40}\b(?:ads?|pulse|usage|credits|pipeline|deals|audit|client)", re.I)
R_PB_SAVE = re.compile(r"^\s*(?:save|remember|keep) (?:this|that|it|what you just did) as (?:a |my )?playbook(?:\s+(?:called|named)\s+[\"“']?(.+?)[\"”']?)?\s*[.!]*\s*$", re.I)
R_PB_RUN = re.compile(r"^\s*(?:run|use|do|start) (?:my |the )?[\"“']?(.+?)[\"”']? playbook\s*[.!]*\s*$", re.I)
TOOL_DEL = re.compile(r"\b(?:delete|remove|get rid of|bin|trash|take down|scrap)\s+(?:that|this|the|my)\s+(?:[\w'-]+\s+){0,3}?(?:tracker|tool|app)\b(?!\s*(?:column|field|row))", re.I)
TOOL_BACK = re.compile(r"\b(?:restore|bring back|undelete|recover)\b[^.?!\n]{0,40}\b(?:tracker|tool|app)\b|\bundo (?:the |that )?delet", re.I)
TOOL_CSV = re.compile(r"\b(?:csv|spreadsheet|excel)\b[^.?!\n]{0,60}\b(?:tracker|tool|rows?)\b|\b(?:export|download|back ?up|save)\b[^.?!\n]{0,30}\b(?:tracker|tool)\b[^.?!\n]{0,40}\b(?:csv|load|import)|\b(?:tracker|tool)\b[^.?!\n]{0,30}\bto csv\b", re.I)
TOOL_EDIT = re.compile(r"\b(?:add|remove|delete|drop|rename|colou?r|highlight|flag|shade)\b[^.?!\n]{0,80}\b(?:columns?|fields?|rows?|tracker|tool)\b", re.I)
R_PB_LIST = re.compile(r"^\s*(?:show|list|what are) (?:me )?(?:my )?playbooks\s*\??\s*$", re.I)

def _files(turn, what, label, ref=None):
    from urllib.parse import quote
    q = f"?{'run' if what == 'ads' else 'client'}={quote(ref)}" if ref else ""
    turn.emit({"t": "card", "kind": "files", "title": label, "files": [{"fmt": f.upper(), "url": f"/api/office/export/{what}.{f}{q}"} for f in ("pdf", "xlsx", "csv")]})

def chat_turn(turn, text, user, tid=None, _depth=0):
    """True = answered here; a str = run the turn with this text instead (a playbook); None = not ours."""
    t = (text or "").strip()
    if not t or "[Attached " in t: return None
    if not _depth:
        try:   # S4: a connected CRM (GoHighLevel) answers pipeline / contacts / free-slot / booking asks first; the in-app routes only when none is connected
            from . import crm_chat
            if crm_chat.route(turn, t, user, tid): return True
        except Exception:
            import logging; logging.getLogger(__name__).exception("crm_chat route failed")
        try:   # credits, approvals, pipeline, board pack, team directory, business profile, mini-app sign-in (office_chat.py)
            from . import office_chat
            r = office_chat.route(turn, t, user, tid)
            if r: return r
            if "\n" not in t and len(t) <= 120:   # live 300: "yo hw much is the plan thanks" / "pls hw many credits do i have asap" got a made-up price and balance
                from . import agent as _agp
                tp = _agp.plain_ask(t)
                if tp and tp != t and not office_chat.R_BIZ.search(tp):
                    r = office_chat.route(turn, tp, user, tid)
                    if r: return r
        except Exception:
            import logging; logging.getLogger(__name__).exception("office_chat route failed")
    if len(t) > 600: return None
    try:
        from . import agent_schedules
        if agent_schedules.parse(t): return None   # 'every weekday at 8am send me my business pulse' is a schedule, not a pulse now
    except Exception: pass
    if R_PULSE.match(t):
        turn.step("pulse", label="Reading your numbers, ads, pipeline and credits", status="running")
        p = pulse(user); turn.step("pulse", status="done")
        turn.emit({"t": "card", "kind": "pulse", **{k: p[k] for k in ("date", "tiles", "moved", "why", "sources", "demo")}})
        turn.say(pulse_text(p)); _files(turn, "pulse", "Business pulse as a file")
        turn.emit({"t": "suggest", "items": ["Plan my day", "Audit my ads", "Every weekday at 8am send me my business pulse"]}); return True
    if R_PLAN.match(t):
        pl = plan_day(user)
        turn.emit({"t": "card", "kind": "dayplan", **pl})
        lines = [f"{pl['greeting']}. " + ("Nothing is waiting on you, so here's where the time is best spent." if pl["caught_up"] else "Here's today, most important first.")]
        lines += [f"{i}. **{x['title']}** ({x.get('minutes', 5)} min). {x['why']}" for i, x in enumerate(pl["items"], 1)]
        lines.append(f"About {pl['minutes']} minutes in total. Tap any item to start it.")
        turn.say("\n".join(lines)); return True
    m = R_EXPORT.search(t)
    if m:
        try:   # grokparity: "make me an Excel budget with formulas" is a NEW file for the member computer, not an export of app data
            from .agentpc import chat as _apc
            if _apc.OFFICE.search(t) and not _apc.OFFICE_NOT.search(t): m = None
        except Exception: pass
    if m:
        low = t.lower(); ref = None
        what = ("ads" if re.search(r"\bads?\b|ad analysis|campaign", low) else "usage" if re.search(r"usage|credits", low) else "pipeline" if re.search(r"pipeline|deals", low)
                else "audit" if re.search(r"audit log|audit trail|\baudit\b", low) and user.get("role") == "owner" else "pulse" if re.search(r"pulse|numbers|summary|report", low) else None)
        if re.search(r"client report|report for|for my client", low):
            from . import client_memory as CM
            cs = _safe(lambda: CM.list_clients(user), []) or []
            c = next((c for c in cs if c["name"].lower() in low), None)
            if c: what, ref = "client", c["id"]
        if not what: return None
        if what == "ads":
            from . import ads_analysis
            rs = _safe(lambda: ads_analysis.recent_runs(1), []) or []
            if not rs:
                turn.say("There's no ad analysis to export yet. Say \"audit my ads\" and I'll run one, then you can take it as a PDF, Excel file or CSV."); return True
        label = {"ads": "Your latest ad analysis", "usage": "Usage and credits, last 30 days", "pipeline": "Your pipeline", "audit": "Audit log", "pulse": "Business pulse", "client": "Client report"}[what]
        _files(turn, what, label, ref)
        turn.say(f"Done. {label} is ready as a finished file: PDF for reading or sending yourself, Excel and CSV for working with the numbers. Tap one to download."); return True
    m = R_PB_SAVE.match(t)
    if m:
        prev = _safe(lambda: db.q("SELECT role, text, meta FROM messages WHERE thread_id=? AND id<? ORDER BY id DESC LIMIT 6", (tid, turn.mid)), []) or []
        ask = next((r["text"] for r in prev if r["role"] == "user" and not R_PB_SAVE.match(r["text"] or "")), None)
        if not ask: turn.say("Do the task once in this chat first, then say \"save this as a playbook\" and I'll keep it so you can rerun it any time."); return True
        steps = []
        for r in prev:
            if r["role"] != "user":
                ev = (_safe(lambda r=r: json.loads(r["meta"] or "{}"), {}) or {}).get("events") or []
                steps = [e.get("label") for e in ev if e.get("t") == "step" and e.get("label")]
                if steps: break
        name = (m.group(1) or clip(re.sub(r"\s+", " ", ask),48)).strip()
        try: pb = add_playbook(user, name, ask, list(dict.fromkeys(steps)), "chat")
        except ValueError as e: turn.say(str(e)); return True
        turn.emit({"t": "card", "kind": "playbook", "playbook": pb})
        turn.say(f"Saved as the playbook **{pb['name']}**. Say \"run my {pb['name']} playbook\" any time, or find it on the Playbooks page, where you can also delete it."); return True
    if R_PB_LIST.match(t):
        xs = _load("playbooks", user["username"], [])
        turn.emit({"t": "card", "kind": "playbooks", "items": [{"id": p["id"], "name": p["name"], "uses": p.get("uses", 0)} for p in xs]})
        turn.say(f"You have {len(xs)} playbook{'s' if len(xs) != 1 else ''}." + (" Say \"run my <name> playbook\" to use one." if xs else " Do something once, then say \"save this as a playbook\".")); return True
    m = R_PB_RUN.match(t)
    if m:
        pb = use_playbook(user, m.group(1))
        if not pb: return None
        turn.emit({"t": "status", "text": f"Running your playbook: {pb['name']}"})
        if _depth: return pb["prompt"]
        r = chat_turn(turn, pb["prompt"], user, tid, 1)   # the playbook may itself be an office ask (a pulse, an export)
        return pb["prompt"] if r is None else r
    if (TOOL_DEL.search(t) or TOOL_BACK.search(t) or TOOL_CSV.search(t)) and len(t) < 400:   # fix6 t214: delete / bring back / CSV questions about a built tracker
        try:
            from . import sites as _st
            if TOOL_BACK.search(t):
                gone = _st.archived(user, tid)
                if gone:
                    m0 = _st.archive(gone[0]["slug"], user, on=False); s = _st.public(m0)
                    turn.emit({"t": "card", "kind": "site", "site": s, "label": "Back on the same link, with its columns and settings."})
                    turn.say(f"Brought back **{s['title']}** on the same link. Open it above."); return True
            else:
                s0 = _st.latest(user, tid, kind="tool")
                if s0 and (_st._meta(s0["slug"]).get("thread_id") == tid or re.search(r"\b(?:tracker|tool|app)\b", t, re.I)):
                    if TOOL_DEL.search(t):
                        _st.archive(s0["slug"], user, on=True)
                        turn.step("tool", label=f"Deleted {s0['title']}", status="done")
                        turn.say(f"Deleted **{s0['title']}**: its link is offline now and it's gone from your Sites list. "
                                 "Any rows you copied out as CSV are still yours. Changed your mind? Say \"bring back that tracker\" and it comes back on the same link."); return True
                    if _st._meta(s0["slug"]).get("tool") == "custom":
                        turn.emit({"t": "card", "kind": "site", "site": s0, "label": "Your tracker, with the CSV box at the bottom."})
                        turn.say(f"On **{s0['title']}** (link above), scroll to the box at the bottom: \"Your rows as CSV\".\n\n"
                                 "1. To export: copy everything in that box and paste it into a .csv file, or straight into Google Sheets or Excel.\n"
                                 "2. To load it back later: open the same link, paste your saved CSV into that box and press **Load CSV**. The first line can be the column names; it's skipped if it matches.\n\n"
                                 "On an open link, rows live in that browser while the page is open, so copy the CSV to keep them. "
                                 "Want rows saved to your account instead? Ask me to add sign-in to this tracker."); return True
        except Exception:
            import traceback; traceback.print_exc()
    if TOOL_EDIT.search(t) and len(t) < 600 and not re.search(r"\b(?:funnel|landing page|webinar|headline|button|ad|ads|email|script)\b", t, re.I):   # fix5: "add a column for next action to that tracker"
        try:
            from . import sites as _st, tools_builder as _tb
            s0 = _st.latest(user, tid, kind="tool")
            if s0 and (_st._meta(s0["slug"]).get("thread_id") == tid or re.search(r"\b(?:tracker|tool|app)\b", t, re.I)) and _st._meta(s0["slug"]).get("tool") in ("custom", "kpi"):
                turn.step("tool", label=f"Changing {s0['title']}", status="running")
                try: s, ch = _tb.revise(user, s0["slug"], t)
                except ValueError as e:
                    turn.step("tool", status="blocked"); turn.say(str(e)); return True
                turn.step("tool", status="done", detail="; ".join(ch)[:200])
                turn.emit({"t": "card", "kind": "site", "site": s, "label": "Same link, updated. Rows you've already added stay in your CSV or account."})
                turn.say(f"Updated **{s['title']}** on the same link: " + "; ".join(ch) + ". Open it above to check, and tell me anything else to change.")
                return True
        except Exception: pass
    try:
        from . import tools_builder
        k = tools_builder.detect(t)
    except Exception: k = None
    if k:
        turn.step("tool", label=f"Building your {tools_builder.KINDS[k].lower()}", status="running")
        try: s = tools_builder.build(user, t, tid, k)
        except ValueError as e:
            turn.step("tool", status="blocked"); turn.say(str(e)); return True
        turn.step("tool", status="done")
        turn.emit({"t": "card", "kind": "site", "site": s, "label": "A working mini-app on its own link. It runs sandboxed; any entries are stored in your workspace and nothing is emailed or sent."})
        try:
            from . import growth_systems as _G; _link = _G._abs(s.get("url") or "")
        except Exception: _link = s.get("url") or ""
        turn.say(f"Built: **{s['title']}**. It's live on its own link" + (f": {_link}\n\n" if _link else " above. ") + "It works on mobile, and anyone you share it with can use it. "
                 + ("Change any number and it updates instantly." if k in ("roi", "ads", "calc", "calories") else "")
                 + ((" Inputs: " + ", ".join(i["label"] for i in s["spec"].get("inputs") or []) + ". It works out: " + ", ".join(o["label"] for o in s["spec"].get("outputs") or []) + ".")
                    if k == "calc" and isinstance(s.get("spec"), dict) and s["spec"].get("inputs") else "")
                 + (" Entries land in your workspace (Sites, then Entries)." if k in ("quiz", "intake") else "")
                 + (" Columns: " + ", ".join(c["label"] for c in ((s.get("spec") or {}).get("columns") or [])) + "." if k == "custom" and s.get("spec") else "")
                 + (" Add a row whenever something changes; it's built to your own columns, so tell me any column to add or rule to change and I'll update it on the same link." if k == "custom" else "")
                 + ("" if k == "custom" else " Want a different version? Tell me what to change and I'll rebuild it.")
                 + (" You can also download a copy from the card (optional)." if s.get("kit") else ""))
        return True
    return None
