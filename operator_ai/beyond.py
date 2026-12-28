"""Beyond parity (SPEC §14): 13 owner features on the real data, ranked strongest first (21 Oct 21:13 order, Part 3).
Rules only at AI budget 0: every number is counted from Junior's own files or the app's real tables, every flag is a stated rule.
Anything that would need a model is marked "needs AI budget". Guardrails run on every text output; prospect-facing drafts keep the
no-price rule; drafts land in the approval queue only (nothing is sent or posted). Prospects appear as anonymous ids only."""
from . import plurals as _pl
import base64, datetime as dt, hashlib, json, math, re, subprocess, tempfile, time
from pathlib import Path
from . import db, guardrails, live_data as L, live_ops
from .runtime import scrub

AI = "needs AI budget"
SCHEMA = """
CREATE TABLE IF NOT EXISTS roast_docs(id INTEGER PRIMARY KEY, title TEXT, version INTEGER, text_sha TEXT, kind TEXT, score INTEGER, issues TEXT, created REAL, by TEXT);
CREATE TABLE IF NOT EXISTS rehearsals(id INTEGER PRIMARY KEY, title TEXT, minutes REAL, wpm REAL, score INTEGER, report TEXT, created REAL, by TEXT);
"""
def init():
    c = db.conn(); c.executescript(SCHEMA); c.commit(); c.close()
    _ensure_drills()

_DRILLS_OK = set()
DRILL_COLS = ("id INTEGER PRIMARY KEY, tenant TEXT NOT NULL DEFAULT 'owner', member TEXT NOT NULL DEFAULT 'owner', objection TEXT, prompt TEXT, answer_rules TEXT, "
              "source TEXT, box INTEGER DEFAULT 0, due REAL, last REAL, reps INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, mastered_at REAL, "
              "UNIQUE(tenant, member, objection, prompt)")
DRILL_BACKUP = "drill_cards_bak_member_key"   # rollback copy kept by the tenant+member migration (docs/RELEASE_RUNBOOK.md, migrations)
def _drill_tenant():
    """The workspace a drill card belongs to: the bound tenant id, or 'owner' for the owner's own (legacy) database."""
    from . import tenancy
    t = tenancy.current()
    return str(t["id"]) if t and not t.get("legacy") else "owner"
def _ensure_drills():
    """Drill state is per TENANT + MEMBER (Package 32/35). Two migrations, each once per database file, both keeping every value:
      1. no member column (one shared deck): cards become the 'owner' sentinel's (Package 35);
      2. no tenant column: a copy of the table is kept as drill_cards_bak_member_key (rollback), the table is rebuilt with
         tenant = this database's workspace and UNIQUE(tenant, member, objection, prompt). Rows keyed to the shared 'owner' sentinel
         stay there until the workspace OWNER next opens their drills, when claim_legacy() moves them onto the owner's own username;
         no other member ever sees or inherits them."""
    p = str(db.path())
    if p in _DRILLS_OK: return
    db.x(f"CREATE TABLE IF NOT EXISTS drill_cards({DRILL_COLS})")
    cols = {r["name"] for r in db.q("PRAGMA table_info(drill_cards)")}
    if "member" not in cols:
        db.x("ALTER TABLE drill_cards RENAME TO drill_cards_legacy")
        db.x("CREATE TABLE drill_cards(id INTEGER PRIMARY KEY, member TEXT NOT NULL DEFAULT 'owner', objection TEXT, prompt TEXT, answer_rules TEXT, source TEXT, "
             "box INTEGER DEFAULT 0, due REAL, last REAL, reps INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, mastered_at REAL, UNIQUE(member, objection, prompt))")
        db.x("INSERT INTO drill_cards(id,member,objection,prompt,answer_rules,source,box,due,last,reps) SELECT id,'owner',objection,prompt,answer_rules,source,box,due,last,reps FROM drill_cards_legacy")
        db.x("DROP TABLE drill_cards_legacy")
        cols = {r["name"] for r in db.q("PRAGMA table_info(drill_cards)")}
    if "tenant" not in cols:
        t = _drill_tenant(); keep = ",".join(c for c in ("id", "member", "objection", "prompt", "answer_rules", "source", "box", "due", "last", "reps", "streak", "mastered_at") if c in cols)
        db.x(f"DROP TABLE IF EXISTS {DRILL_BACKUP}")
        db.x(f"CREATE TABLE {DRILL_BACKUP} AS SELECT * FROM drill_cards")          # rollback copy, untouched by the rebuild
        db.x("ALTER TABLE drill_cards RENAME TO drill_cards_pre_tenant")
        db.x(f"CREATE TABLE drill_cards({DRILL_COLS})")
        db.x(f"INSERT INTO drill_cards(tenant,{keep}) SELECT ?,{keep} FROM drill_cards_pre_tenant", (t,))
        n_old = db.q("SELECT COUNT(*) n FROM drill_cards_pre_tenant", one=True)["n"]; n_new = db.q("SELECT COUNT(*) n FROM drill_cards", one=True)["n"]
        if n_old != n_new: raise RuntimeError(f"drill_cards migration copied {n_new} of {n_old} rows; the original is kept as {DRILL_BACKUP}")
        db.x("DROP TABLE drill_cards_pre_tenant")
        db.audit("migration", "drill_cards_tenant_member", p[-60:], f"{n_new} cards keyed by tenant {t}; backup {DRILL_BACKUP}")
    _DRILLS_OK.add(p)

def member_key(user):
    """The member a drill deck belongs to: the signed-in user's own username (never the shared 'owner' sentinel for a member)."""
    u = user or {}
    return str(u.get("username") or u.get("email") or "").strip()[:120] or "owner"

def claim_legacy(user):
    """Cards from before per-member decks were keyed to the shared 'owner' sentinel. They belong to the workspace OWNER: when the owner
    opens their drills they move onto the owner's own username (progress kept). A coach/member never inherits them. A card the owner
    already has under their username keeps the newer one; the sentinel copy stays (hidden) for rollback."""
    if (user or {}).get("role") != "owner": return 0
    m = member_key(user)
    if m == "owner": return 0
    _ensure_drills()
    return db.xn("UPDATE OR IGNORE drill_cards SET member=? WHERE tenant=? AND member='owner'", (m, _drill_tenant()))

def _guard(text, prospect=False, client_asset=False):
    g = guardrails.check(text or "", prospect=prospect, client_asset=client_asset)
    return {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]}

def _wilson(k, n, z=1.96):
    if not n: return (None, None)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round(100 * (c - m) / d, 1), round(100 * (c + m) / d, 1))

# =============================================================== 1. review-doc roast loop
VAGUE = r"\b(unlock|elevate|cutting[- ]edge|game[- ]changer|leverage|synergy|next level|revolutionary|world[- ]class|skyrocket|explode your)\b"
ROAST_RULES = [
    ("guardrail", "Breaks a copy guardrail (claims, guarantees, pricing, banned names)", 30, None),
    ("vague", "Vague hype words: say the concrete thing instead", 8, VAGUE),
    ("i_help", "'I help...' opener: lead with their problem or the result", 6, r"\bI help\b"),
    ("long_sentence", "Sentences over 30 words: split them", 6, None),
    ("no_cta", "No clear next step (DM a keyword, book, reply, link)", 12, None),
    ("many_ctas", "More than two different calls to action: pick one", 8, None),
    ("proof_claim", "Unverified proof (numbers of clients/revenue): needs written permission or a source", 12, r"\b\d[\d,.]*\s*(?:k\b|clients|students|figures?|x\b)|\b(?:7|seven|six|6)[- ]figure"),
    ("passive", "Passive voice hides who does what", 4, r"\b(?:is|are|was|were|be|been|being)\s+\w+ed\b"),
    ("you_ratio", "Talks about 'I/we' more than 'you'", 6, None),
]
CTA = r"\b(dm|message me|reply|book|apply|link in bio|click|join|comment)\b"
def roast(text, title="Untitled", kind="auto", by="owner"):
    if not isinstance(text, (str, type(None))): raise ValueError("The document must be text")   # audit 596 item 21: 123 / a list used to be an AttributeError
    text = (text or "").strip()
    if len(text) < 40: raise ValueError("Paste the document (40+ characters)")
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    issues = []
    g = _guard(text, client_asset=True)
    for f in g["flags"]: issues.append({"rule": "guardrail", "label": f["rule"], "quote": f["match"], "weight": 30})
    for key, label, w, pat in ROAST_RULES:
        if key == "guardrail": continue
        if pat:
            for m in list(re.finditer(pat, text, re.I))[:3]: issues.append({"rule": key, "label": label, "quote": text[max(0, m.start() - 20):m.end() + 20].strip(), "weight": w})
        elif key == "long_sentence":
            for s in [s for s in sents if len(s.split()) > 30][:3]: issues.append({"rule": key, "label": label, "quote": s[:120], "weight": w})
        elif key == "no_cta" and not re.search(CTA, text, re.I): issues.append({"rule": key, "label": label, "quote": "", "weight": w})
        elif key == "many_ctas" and len({m.group(1).lower() for m in re.finditer(CTA, text, re.I)}) > 2: issues.append({"rule": key, "label": label, "quote": "", "weight": w})
        elif key == "you_ratio":
            me = len(re.findall(r"\b(i|we|me|my|our|us)\b", text, re.I)); you = len(re.findall(r"\b(you|your)\b", text, re.I))
            if me > you: issues.append({"rule": key, "label": f"{label} ({me} vs {you})", "quote": "", "weight": w})
    pen = sum(i["weight"] for i in issues); score = max(0, 100 - pen)
    sha = hashlib.sha256(text.encode()).hexdigest()[:16]
    title = scrub(title)[:120] or "Untitled"
    prev = db.q("SELECT * FROM roast_docs WHERE title=? ORDER BY version DESC LIMIT 1", (title,), one=True)
    ver = (prev["version"] + 1) if prev and prev["text_sha"] != sha else (prev["version"] if prev else 1)
    if not prev or prev["text_sha"] != sha:
        db.x("INSERT INTO roast_docs(title,version,text_sha,kind,score,issues,created,by) VALUES(?,?,?,?,?,?,?,?)", (title, ver, sha, kind, score, json.dumps(issues), time.time(), by))
    delta = None
    if prev and prev["text_sha"] != sha:
        was = {i["rule"] for i in json.loads(prev["issues"])}; now = {i["rule"] for i in issues}
        delta = {"score_change": score - prev["score"], "fixed": sorted(was - now), "new": sorted(now - was), "from_version": prev["version"]}
    order = sorted(issues, key=lambda i: -i["weight"])
    return {"title": title, "version": ver, "score": score, "issues": order, "top_fix": order[0]["label"] if order else None, "delta": delta,
            "history": db.q("SELECT version, score, created FROM roast_docs WHERE title=? ORDER BY version", (title,)),
            "rewrite": {"status": AI, "reason": "Rules find the problems; rewriting the copy needs a model."}, "words": len(text.split())}

STRATEGY_DIR = lambda: Path(__import__("os").environ.get("OPERATOR_LIVE_STRATEGY_DIR", "/workspace/strategy"))
def strategy_docs():
    d = STRATEGY_DIR()
    return [{"name": p.name, "kb": round(p.stat().st_size / 1024, 1)} for p in sorted(d.glob("*")) if p.suffix in (".md", ".txt") and p.is_file()][:80] if d.exists() else []
def strategy_text(name):
    p = STRATEGY_DIR() / Path(name).name
    if p.suffix not in (".md", ".txt") or not p.exists(): raise ValueError("no such strategy doc")
    return p.read_text(encoding="utf-8", errors="ignore")[:60000]

# =============================================================== 2. DM opener lab
OPENER_TYPES = [("reaction_reel", r"reaction to .*(reel|video)|reel"), ("reaction_post", r"reaction to .*(carousel|post)|carousel|post"),
                ("their_words", r"their words|words back|quote"), ("question", r"question|\?"), ("compliment", r"compliment|loved|great"),
                ("value", r"value|tip|teardown|audit|leak")]
def opener_type(s):
    s = (s or "").lower()
    for k, p in OPENER_TYPES:
        if re.search(p, s): return k
    return "other" if s else "unrecorded"
def opener_lab():
    trk = {L.pid(r.get("IG handle") or ""): r for r in L._rows(L.TRACKER())}
    groups = {}
    for p in L.prospects():
        if not p["stages"]["sent"]: continue
        r = trk.get(p["id"], {})
        for dim, val in (("type", opener_type(r.get("Opening move"))), ("version", (r.get("Outreach version") or "unrecorded").strip()[:20] or "unrecorded"),
                         ("length", _len_bucket(r.get("Opener chars") or len(r.get("Preview line (first ~40 chars)") or "")))):
            g = groups.setdefault((dim, val), {"dimension": dim, "value": val, "sent": 0, "replied": 0, "quality": 0, "booked": 0})
            g["sent"] += 1; g["replied"] += p["stages"]["replied"]; g["quality"] += p["stages"]["quality_conversation"]; g["booked"] += p["stages"]["booked"]
    rows = []
    for g in groups.values():
        lo, hi = _wilson(g["replied"], g["sent"])
        rows.append({**g, "reply_rate": round(100 * g["replied"] / g["sent"], 1), "ci95": [lo, hi], "enough_data": g["sent"] >= 10})
    rows.sort(key=lambda r: (r["dimension"], -r["reply_rate"], -r["sent"]))
    best = max((r for r in rows if r["dimension"] == "type" and r["enough_data"] and r["value"] not in ("unrecorded", "other")), key=lambda r: r["ci95"][0] or 0, default=None)
    # Practice path: mock-delivered Instagram openers from the outreach loop (never live Meta).
    try:
        practice_sent = db.q("SELECT COUNT(*) n FROM channel_messages WHERE channel='instagram' AND direction='out' AND status='delivered_mock'", one=True)["n"]
    except Exception:
        practice_sent = 0
    return {"rows": rows, "best": best, "sent": sum(r["sent"] for r in rows if r["dimension"] == "type"),
            "practice_mock_delivered": practice_sent,
            "note": "Reply rate by opener from your lead tracker and send log. Groups under 10 sends are shown but not ranked; the 95% range shows how sure it is. Practice sends are approved Instagram openers from the outreach loop in practice mode: nothing was sent to Instagram.",
            "next_test": _next_test(rows)}
def _len_bucket(v):
    try: n = int(float(v))
    except (TypeError, ValueError): return "unrecorded"
    return "short (<120)" if n < 120 else "medium (120-250)" if n <= 250 else "long (>250)"
def _next_test(rows):
    t = [r for r in rows if r["dimension"] == "type" and r["value"] not in ("unrecorded",)]
    thin = [r for r in t if not r["enough_data"]]
    if thin: return f"Send {10 - thin[0]['sent']} more '{thin[0]['value']}' openers to reach a readable sample."
    return "Every opener type has 10+ sends: keep the best, retire the lowest, test one new angle." if t else "Log the opening move for each send to start the lab."

# =============================================================== 3. weekly funnel tracker
STAGES = [("first_dms", "replied"), ("replied", "quality_conversation"), ("quality_conversation", "link_sent"), ("link_sent", "booked"), ("booked", "showed"), ("showed", "closed")]
def funnel_weeks(weeks=12):
    w = live_ops.weekly(weeks); out = []
    for i, r in enumerate(w):
        conv = {f"{a}->{b}": (round(100 * r[b] / r[a], 1) if r[a] else None) for a, b in STAGES}
        prev = w[i - 1] if i else None
        out.append({**r, "conversion": conv, "wow": {k: r[k] - prev[k] for k in ("first_dms", "replied", "booked")} if prev else None,
                    "leak": min(((k, v) for k, v in conv.items() if v is not None), key=lambda kv: kv[1], default=(None, None))[0]})
    # Outreach-loop practice stages (demo/practice DB) map onto the same ladder for owner visibility.
    try:
        from . import outreach_loop as _ol
        loop_status = _ol.status()
    except Exception:
        loop_status = None
    return {"weeks": out, "outreach_loops": loop_status,
            "note": "Counted from your send log and lead tracker; each prospect is counted in the week of the first DM. outreach_loops stages (opener→followup→booked→showed) feed the same ladder on the practice path."}

# =============================================================== 4. booking-to-show ladder (drafts only)
LADDER = [("on booking", "Booked. Here is what we'll cover on the call: where your funnel leaks and the one fix that matters most. Reply with your main question so I can prep."),
          ("24 hours before", "Tomorrow's call: bring one number you want to move. If the time no longer works, reply and we'll move it."),
          ("2 hours before", "See you in two hours. Same link as before."),
          ("10 minutes before", "Jumping on in 10."),
          ("no-show, same day", "Missed you today. No problem. Want to pick a new time this week?"),
          ("no-show, +2 days", "Last nudge from me on this one: happy to find a slot if it's still useful.")]
def booking_ladder(queue=False, by="owner"):
    trk = {L.pid(r.get("IG handle") or ""): r for r in L._rows(L.TRACKER())}
    booked = [p for p in L.prospects() if p["stages"]["booked"] and not p["stages"]["closed"]]
    out = []
    for p in booked:
        call_at = (trk.get(p["id"], {}).get("Call at") or "").strip()[:16]
        steps = LADDER if not p["stages"]["showed"] else []
        drafts = [{"when": w, "text": t, "guard": _guard(t, prospect=True)} for w, t in steps]
        item = {"id": p["id"], "call_at": call_at or None, "showed": p["stages"]["showed"], "drafts": drafts}
        if queue and drafts:
            item["queued"] = [db.enqueue(None, "booking_ladder", "show-up reminder", "instagram_dm (MOCK transport)", p["id"], f"[DRAFT] Show-up {d['when']} for {p['id']}", d["text"],
                                         {"prospect_facing": True, "when": d["when"], "ladder": True, "outreach_loop": True,
                                          "channel": "instagram", "transport": "mock", "prior_contact": True,
                                          "go_live": "needs a Meta/Instagram Graph API key + approval"}, False)
                              for d in drafts if not d["guard"]["blocked"]]
        out.append(item)
    if queue: db.audit(by, "booking_ladder_drafted", "queue", f"{sum(len(i.get('queued', [])) for i in out)} drafts")
    return {"booked": out, "steps": [w for w, _ in LADDER], "rule": "Drafts only, no price, no link in reminders after the first; approval-gated Instagram MOCK delivery (live Meta key later).",
            "show_rate": round(100 * sum(p["showed"] for p in out) / len(out), 1) if out else None,
            "feeds": "outreach_loop.queue_ladder / practice booking path"}

# =============================================================== 5. Skool engine (Junior posts himself)
# (type, text when the owner CONFIRMED the fact behind the promise, text when not). Package 59: a post never promises the host will reply
# to everyone, hold a live event or has a new lesson unless the owner's availability / the artifact is confirmed (community_ops.promise_check).
POST_TYPES = [("win thread", "Weekly wins thread: share one number you moved this week, however small. I'll reply to every one.",
               "Weekly wins thread: share one number you moved this week, however small."),
              ("teardown", "Live teardown this week: drop your funnel link or a screenshot below and I'll pick three to walk through live.",
               "Teardown thread: drop your funnel link or a screenshot below and I'll pick three to walk through in a post."),
              ("question", "Quick poll: what's the one part of your growth engine you'd fix first? 1) niche 2) AI follow-up 3) webinar/funnel", None),
              ("lesson", "New in the classroom: {topic}. Watch it, then post the one change you'll make.",
               "Classroom prompt: rewatch {topic}, then post the one change you'll make."),
              ("pinned", "Want it built for you instead of DIY? DM me SCALE and I'll ask three quick questions.", None)]
def skool_engine(by="owner", queue=False, confirmed=None):
    """confirmed: {'owner_replies': True, 'live_event': True, 'new_lesson': True} only when the owner has actually confirmed each fact."""
    from . import community_ops
    sk = L.skool(); ser = sk["series"]; last = sk["latest"] or {}
    from . import console
    gaps = [q["question"] for q in console.recent_queries(50)["unanswered"]][:3]
    eng = last.get("engagement_pct"); target = live_ops.targets()["skool_engagement_pct"]
    cadence = 5 if eng is not None and eng < target else 3
    plan = []
    for i, (k, t, safe) in enumerate(POST_TYPES[:cadence]):
        topic = gaps[0][:80] if gaps else "the funnel leak checklist"
        pr = community_ops.promise_check(t.replace("{topic}", topic), confirmed)
        txt = (safe if (pr["unconfirmed"] and safe) else t).replace("{topic}", topic)
        plan.append({"day": ["Mon", "Tue", "Wed", "Thu", "Fri"][i], "type": k, "text": txt, "guard": _guard(txt),
                     "promise": {"removed": pr["unconfirmed"], "kept": [p["kind"] for p in pr["promises"] if p["confirmed"]]}})
    q = []
    if queue:
        q = [db.enqueue(None, "skool_engine", "skool post (you post it)", "draft (not posted)", "Skool community", f"[DRAFT] Skool {p['day']}: {p['type']}", p["text"],
                        {"post_yourself": True, "prospect_facing": False}, False) for p in plan if not p["guard"]["blocked"]]
        db.audit(by, "skool_plan_drafted", "queue", f"{len(q)} drafts")
    trend = [{"at": s["at"], "members": s["members"], "engagement_pct": s["engagement_pct"]} for s in ser[-10:]]
    return {"plan": plan, "queued": q, "cadence": cadence, "why": f"Engagement {eng}% vs your {target}% target: {cadence} posts this week." if eng is not None else "No Skool reading yet.",
            "trend": trend, "gaps_used": len(gaps), "rule": "You post these yourself in Skool; nothing is posted from here. No member is named."}

# =============================================================== 6. webinar rehearsal scorer (local whisper, throttled)
FILLERS = r"\b(um+|uh+|erm|like|you know|basically|literally|kind of|sort of|actually)\b"
def rehearsal(transcript=None, audio_b64=None, audio_name="rehearsal.m4a", title="Rehearsal", minutes=None, by="owner", _transcribe=None):
    from .webinar_chain import SEGMENTS
    lines = None; dur = None
    if audio_b64:
        lines, dur = (_transcribe or _whisper)(base64.b64decode(audio_b64), audio_name)
        text = " ".join(l["text"] for l in lines)
    else:
        text = (transcript or "").strip()
    if len(text.split()) < 60: raise ValueError("Paste the rehearsal transcript or upload the recording (60+ words)")
    words = len(text.split()); mins = (dur / 60) if dur else (float(minutes) if minutes else words / 140)
    wpm = round(words / mins, 1) if mins else None
    fill = len(re.findall(FILLERS, text, re.I)); fill_rate = round(100 * fill / words, 1)
    low = text.lower()
    checks = [("promise", "Says what they'll leave with in the first minutes", bool(re.search(r"by the end|you'll leave|you will leave", low[:1500]))),
              ("who_for", "Says who it's for", "who this is for" in low or "this is for" in low),
              ("story", "Tells a personal story", bool(re.search(r"\bwhen i\b|\bmy story\b|\bi started\b", low))),
              ("framework", "Names the framework / pillars", bool(re.search(r"pillar|step one|step 1|framework|three parts", low))),
              ("permission", "Asks permission before the offer", bool(re.search(r"(mind if|is it ok|can i share|want to hear) .{0,40}(offer|how we|work together)", low))),
              ("offer", "Makes the offer", bool(re.search(r"\boffer\b|work together|apply|book a call", low))),
              ("cta_one", "One clear call to action", len(set(re.findall(r"book a call|apply|dm me|click the link", low))) == 1),
              ("q_and_a", "Handles questions / objections", bool(re.search(r"question|you might be thinking|objection", low)))]
    seg_pos = None
    if lines:
        t_off = next((l["start"] for l in lines if re.search(r"\boffer\b|work together", l["text"], re.I)), None)
        if t_off is not None and dur: seg_pos = round(100 * t_off / dur)
    target_off = round(100 * sum(m for _, m in SEGMENTS[:4]) / sum(m for _, m in SEGMENTS))
    score = round(100 * sum(c[2] for c in checks) / len(checks))
    if wpm and not (120 <= wpm <= 170): score -= 10
    if fill_rate > 3: score -= 10
    g = _guard(text, client_asset=True)
    if g["blocked"]: score -= 20
    rep = {"title": scrub(title)[:80], "words": words, "minutes": round(mins, 1), "wpm": wpm, "pace": "in range (120-170 wpm)" if wpm and 120 <= wpm <= 170 else "outside 120-170 wpm",
           "fillers": fill, "filler_rate_pct": fill_rate, "checks": [{"key": k, "label": l, "pass": bool(v)} for k, l, v in checks],
           "offer_at_pct": seg_pos, "offer_target_pct": target_off, "score": max(0, score), "guard": g,
           "delivery_feedback": {"status": AI, "reason": "Tone, energy and slide sync need a model; pace, fillers and structure are counted here."},
           "transcribed": "local (faster-whisper on this server, nice 15)" if audio_b64 else "pasted"}
    db.x("INSERT INTO rehearsals(title,minutes,wpm,score,report,created,by) VALUES(?,?,?,?,?,?,?)", (rep["title"], rep["minutes"], wpm, rep["score"], json.dumps(rep), time.time(), by))
    rep["history"] = db.q("SELECT id, title, minutes, wpm, score, created FROM rehearsals ORDER BY id DESC LIMIT 10")
    return rep
def _whisper(data, name):
    from .call_review import WHISPER_PY, ROOT
    if not Path(WHISPER_PY).exists(): raise ValueError("local transcription isn't installed on this server; paste the transcript instead")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / Path(name).name; f.write_bytes(data)
        p = subprocess.run(["nice", "-n", "15", "ionice", "-c3", WHISPER_PY, str(ROOT / "scripts" / "transcribe_local.py"), str(f)], capture_output=True, text=True, timeout=3600,
                           env={**__import__("os").environ, "OMP_NUM_THREADS": "2"})
        if p.returncode: raise ValueError("transcription failed")
        j = json.loads(p.stdout.strip().splitlines()[-1]); return j["lines"], j.get("duration")

# =============================================================== 7. revenue-goal activity calculator
PRIORS = {"reply": 0.10, "quality": 0.5, "link": 0.6, "book": 0.5, "show": 0.6, "close": 0.2}   # stated assumptions, used only where your sample is thin
def goal_calc(monthly_goal, deal_value, working_days=20, min_sample=10):
    try: goal = float(monthly_goal); val = float(deal_value)
    except (TypeError, ValueError): raise ValueError("Give the monthly revenue goal and the average deal value as numbers")
    if goal <= 0 or val <= 0: raise ValueError("Goal and deal value must be above 0")
    f = L.funnel(); used = {}
    def rate(key, a, b):
        if f[a] >= min_sample: used[key] = {"rate": round(f[b] / f[a], 3), "source": f"your data ({f[b]}/{f[a]})"}
        else: used[key] = {"rate": PRIORS[key], "source": f"assumption (only {f[a]} in your data)"}
        return used[key]["rate"] or PRIORS[key]
    r = {"reply": rate("reply", "sent", "replied"), "quality": rate("quality", "replied", "quality_conversation"), "link": rate("link", "quality_conversation", "link_sent"),
         "book": rate("book", "link_sent", "booked"), "show": rate("show", "booked", "showed"), "close": rate("close", "showed", "closed")}
    deals = math.ceil(goal / val); need = {"deals": deals}
    need["shows"] = math.ceil(deals / r["close"]); need["booked"] = math.ceil(need["shows"] / r["show"]); need["links"] = math.ceil(need["booked"] / r["book"])
    need["quality"] = math.ceil(need["links"] / r["link"]); need["replies"] = math.ceil(need["quality"] / r["quality"]); need["sends"] = math.ceil(need["replies"] / r["reply"])
    per_day = round(need["sends"] / working_days, 1); cap = 5; senders = max(1, len([s for s in L.setter_audit().get("counts", []) if s["name"] != "unrecorded"]))
    return {"goal": goal, "deal_value": val, "need_per_month": need, "sends_per_day": per_day, "rates": used, "senders": senders,
            "cap_per_sender_per_day": cap, "feasible": per_day <= cap * senders,
            "verdict": (f"{per_day} sends a day fits {_pl.n(senders, 'sender')} at {cap}/day." if per_day <= cap * senders else
                        f"{per_day} sends a day is over {_pl.n(senders, 'sender')} x {cap}/day. Lift a rate (the lowest is '{min(r, key=r.get)}') or add senders, don't break the cap."),
            "note": "A projection from your rates, not a promise. Deal value is yours and stays on this screen; it never goes into outreach."}

# =============================================================== 8. close and objection drill bank
INTERVALS = [0, 1, 3, 7, 14, 30]
MASTERY_RECALLS = 3   # a card is mastered after this many consecutive correct recalls, each made when the card was actually due (spaced), at box 3+
def _model_state():
    """Truthful label for anything that would need a model: never 'available' when no key is configured or the LLM is disabled."""
    try:
        from . import llm
        ok = bool(llm.real_available())
    except Exception: ok = False
    return {"available": ok, "reason": "a model is configured; role-play still needs the owner's opt-in each session" if ok else "no model configured on this server (or LLM disabled): nothing here pretends to answer back"}
def drills_sync(member="owner", now=None):
    _ensure_drills()
    from .workers import OBJECTIONS
    from . import call_review
    n = 0; m = str(member or "owner"); now = now or time.time(); t = _drill_tenant()
    for key, obj in OBJECTIONS:
        for prompt in (f"Prospect: \"{obj}\". Your first line?", f"Prospect says '{obj}' after you've shown the plan. Isolate it."):
            n += db.x("INSERT OR IGNORE INTO drill_cards(tenant,member,objection,prompt,answer_rules,source,due) VALUES(?,?,?,?,?,?,?)",
                      (t, m, obj, prompt, json.dumps(["Acknowledge without agreeing", "Ask one question that isolates it", "No price in writing; no guarantee", "End with a clear next step"]), "objection practice library", now)) or 0
    from . import sales_line   # role-play drills graded on the sales-call method principles (sales_line.py)
    for key, prompt in sales_line.DRILLS:
        n += db.x("INSERT OR IGNORE INTO drill_cards(tenant,member,objection,prompt,answer_rules,source,due) VALUES(?,?,?,?,?,?,?)",
                  (t, m, key, prompt, json.dumps(sales_line.RULES), sales_line.SOURCE, now)) or 0
    try:
        for d in call_review.list_drills(rep=None if m == "owner" else m):   # a member only ever gets drills from their OWN reviewed calls
            db.x("INSERT OR IGNORE INTO drill_cards(tenant,member,objection,prompt,answer_rules,source,due) VALUES(?,?,?,?,?,?,?)",
                 (t, m, d["objection"][:120], (d.get("practice") or d["drill"])[:300], json.dumps([d.get("target") or "Hit the target from the call review"]), "your reviewed calls", now))
    except Exception: pass
    return n
def drills_due(limit=10, member="owner", now=None):
    m = str(member or "owner"); now = now or time.time()
    drills_sync(m, now)
    t = _drill_tenant()
    rows = db.q("SELECT * FROM drill_cards WHERE tenant=? AND member=? AND due<=? ORDER BY due LIMIT ?", (t, m, now, limit))
    for r in rows:
        r["answer_rules"] = json.loads(r["answer_rules"] or "[]")
        if r.get("source") == "objection library (course)": r["source"] = "objection practice library"
    tot = db.q("SELECT COUNT(*) n, SUM(mastered_at IS NOT NULL) mastered FROM drill_cards WHERE tenant=? AND member=?", (t, m), one=True)
    ms = _model_state()
    return {"due": rows, "total": tot["n"], "mastered": tot["mastered"] or 0, "member": m,
            "scoring": "You grade yourself (again / good / easy); spacing 0-1-3-7-14-30 days.",
            "mastery_rule": f"mastered = {MASTERY_RECALLS} correct recalls in a row, each when the card was due, at box 3 or higher; a miss resets it",
            "voice_practice": {"status": "gated" if ms["available"] else AI, **ms, "gate": "typed role-play only, owner opt-in per session; never a voice line, never a prospect"}}
def drill_grade(cid, grade, answer="", by="owner", member=None, now=None):
    """Grade ONE card of ONE member. A card that belongs to another member is 'no such card' (no existence leak). A correct grade only
    counts as a spaced recall when the card was due; grading early is practice and moves nothing (no fake mastery)."""
    _ensure_drills(); m = str(member or "owner"); now = now or time.time()
    t = _drill_tenant()
    c = db.q("SELECT * FROM drill_cards WHERE id=? AND tenant=? AND member=?", (cid, t, m), one=True)
    if not c: raise ValueError("no such card")
    if grade not in ("again", "good", "easy"): raise ValueError("grade must be again, good or easy")
    g = _guard(answer, prospect=True) if answer else None
    from . import sales_line
    rub = sales_line.grade(answer) if answer and c["source"] == sales_line.SOURCE else None   # a typed line under 3/6 comes back today
    correct = not (grade == "again" or (g and g["blocked"]) or (rub and rub["score"] < 3))
    due_ok = (c["due"] or 0) <= now
    if not correct:
        box, streak, mastered, due = 0, 0, None, now
    elif not due_ok:
        box, streak, mastered, due = c["box"], c["streak"] or 0, c["mastered_at"], c["due"]        # early practice: nothing advances
    else:
        box = min(len(INTERVALS) - 1, c["box"] + (2 if grade == "easy" else 1)); streak = (c["streak"] or 0) + 1
        mastered = c["mastered_at"] or (now if (streak >= MASTERY_RECALLS and box >= 3) else None); due = now + INTERVALS[box] * 86400
    db.x("UPDATE drill_cards SET box=?, due=?, last=?, reps=reps+1, streak=?, mastered_at=? WHERE id=? AND tenant=? AND member=?", (box, due, now, streak, mastered, cid, t, m))
    return {"id": cid, "member": m, "box": box, "next_in_days": INTERVALS[box] if (correct and due_ok) or not correct else max(0, round((due - now) / 86400, 1)),
            "streak": streak, "mastered": mastered is not None, "counted_as_recall": bool(correct and due_ok),
            **({} if due_ok else {"note": "graded before the card was due: counts as practice, not as a spaced recall"}),
            "guard": g, **({"rubric": rub} if rub else {})}
def drills_for(user, limit=10, now=None):
    """Route entry: the signed-in user's OWN deck in the bound workspace (the owner first claims pre-migration 'owner' cards)."""
    claim_legacy(user); return drills_due(limit, member=member_key(user), now=now)
def grade_for(user, cid, grade, answer="", now=None):
    return drill_grade(cid, grade, answer, by=member_key(user), member=member_key(user), now=now)
def roleplay_for(user, cid, opt_in=False):
    return drill_roleplay(cid, member=member_key(user), opt_in=opt_in)
def drill_roleplay(cid, member="owner", opt_in=False):
    """Conversational role-play is separately gated: the member must opt in for the session AND a model must really be available.
    Without both it says so; it never invents a prospect's reply."""
    _ensure_drills(); m = str(member or "owner")
    c = db.q("SELECT id, objection, prompt FROM drill_cards WHERE id=? AND tenant=? AND member=?", (cid, _drill_tenant(), m), one=True)
    if not c: raise ValueError("no such card")
    ms = _model_state()
    if not opt_in: return {"id": cid, "member": m, "status": "gated", "reason": "opt in to typed role-play for this session first", "prospect_reply": None, **{k: v for k, v in ms.items() if k == "available"}}
    if not ms["available"]: return {"id": cid, "member": m, "status": "unavailable", "reason": ms["reason"], "prospect_reply": None, "available": False}
    return {"id": cid, "member": m, "status": "ready", "reason": "typed role-play against this card; the model plays the prospect, you type your line", "prospect_reply": None, "available": True,
            "rules": ["typed only", "no voice line is dialled", "no real prospect is contacted", "you grade the card afterwards as usual"]}

# =============================================================== 9. setter league (cap of 5)
def setter_league(cap=5, size=5):
    trk = {L.pid(r.get("IG handle") or ""): r for r in L._rows(L.TRACKER())}
    by = {}
    for p in L.prospects():
        if not p["stages"]["sent"]: continue
        name = re.sub(r"\s*\(.*", "", p["sender"]) or "unrecorded"
        d = (L._date(trk.get(p["id"], {}).get("DM sent at")) or dt.datetime.min).date().isoformat()
        s = by.setdefault(name, {"name": name, "days": {}, "replies": 0, "quality": 0, "links": 0, "booked": 0, "showed": 0})
        s["days"][d] = s["days"].get(d, 0) + 1
        st = p["stages"]; s["replies"] += st["replied"]; s["quality"] += st["quality_conversation"]; s["links"] += st["link_sent"]; s["booked"] += st["booked"]; s["showed"] += st["showed"]
    rows = []
    for s in by.values():
        counted = sum(min(cap, n) for n in s["days"].values()); over = sum(1 for n in s["days"].values() if n > cap)
        pts = counted * 1 + s["replies"] * 5 + s["quality"] * 8 + s["links"] * 10 + s["booked"] * 20 + s["showed"] * 30 - over * 15
        rows.append({"name": s["name"], "points": pts, "sends_counted": counted, "days_over_cap": over, "replies": s["replies"], "quality": s["quality"], "links": s["links"], "booked": s["booked"], "showed": s["showed"]})
    rows.sort(key=lambda r: -r["points"])
    return {"league": rows[:size], "others": max(0, len(rows) - size), "cap": cap,
            "scoring": f"1 point a send (only the first {cap} a day count), 5 a reply, 8 a quality conversation, 10 a link, 20 a booking, 30 a show; -15 for each day over the cap.",
            "note": "Sender names from your tracker's Sender column; owner-only screen."}

# =============================================================== 10. Community health (Skool counts)
def community_health():
    """Skool community health from the level log: growth, engagement, conversion, MRR, no drop. Counts only.
    This is NOT the taught 5-point client retention star (onboarding, communication, results, reporting, value): that lives in
    operator_ai/retention.py and is assessed from the owner's real client evidence."""
    ser = L.skool()["series"]
    if not ser: return {"stars": None, "points": [], "note": "No Skool readings yet.", "kind": "community_health", "client_retention": "see retention.assess"}
    last = ser[-1]; first = next((s for s in ser if (_d(last["at"]) - _d(s["at"])).days <= 30), ser[0]) if _d(last["at"]) else ser[0]
    g = lambda k: last.get(k) or 0
    pts = [("growth", "Members growing over 30 days", (last.get("members") or 0) > (first.get("members") or 0)),
           ("engagement", f"Engagement at or above {live_ops.targets()['skool_engagement_pct']}%", g("engagement_pct") >= live_ops.targets()["skool_engagement_pct"]),
           ("conversion", "About-page conversion at or above 3%", g("conversion_pct") >= 3),
           ("paying", "Paid MRR recorded", bool(last.get("mrr"))),
           ("no_drop", "No member drop between readings", all((b.get("members") or 0) >= (a.get("members") or 0) for a, b in zip(ser[-10:], ser[-9:])))]
    return {"stars": sum(p[2] for p in pts), "of": len(pts), "points": [{"key": k, "label": l, "pass": bool(v)} for k, l, v in pts],
            "latest": {k: last.get(k) for k in ("at", "members", "engagement_pct", "conversion_pct", "mrr")}, "kind": "community_health",
            "client_retention": "the taught client retention star is assessed per client in retention.assess (owner evidence), not from this log",
            "note": "Community health from the Skool level log (counts only). Per-member retention needs the Skool admin export (no member data in the log)."}
def retention_star():
    """DEPRECATED name (Package 32): this measured Skool community counts, not the taught client-retention star. Kept as a thin alias
    for existing callers (api_v3 /api/beyond/star); use community_health() for the community log and retention.assess() for clients."""
    return community_health()
def _d(s): return live_ops._d(s)

# =============================================================== 11. weekly cohort digest (approval queue only)
def weekly_digest(by="owner", queue=True):
    w = funnel_weeks(2)["weeks"]; cur = w[-1] if w else {}
    ol = opener_lab(); star = community_health(); a = live_ops.alerts()
    lines = [f"Weekly digest {live_ops._week(dt.datetime.now())}", "",
             f"Outreach: {cur.get('sends_logged', 0)} sends logged, {cur.get('first_dms', 0)} first DMs, {cur.get('replied', 0)} replies, {cur.get('booked', 0)} booked.",
             f"Biggest leak this week: {cur.get('leak') or 'not enough data'}.",
             f"Best opener so far: {ol['best']['value']} ({ol['best']['reply_rate']}%)." if ol.get("best") else "Opener lab: not enough sends per type yet.",
             f"Community: {star['stars']}/{star.get('of', 5)} health stars." if star.get("stars") is not None else "Community: no Skool reading.", "", "Alerts:"]
    lines += [f"- [{x['severity']}] {x['message']}" for x in a["alerts"][:10]] or ["- none"]
    body = "\n".join(lines); g = _guard(body)
    out = {"body": body, "guard": g}
    if queue:
        out["queue_id"] = db.enqueue(None, "weekly_digest", "owner digest", "internal (not sent)", "owner", "[DRAFT] Weekly digest", body,
                                     {"report": True, "prospect_facing": False,   # c87a9f85 P0-7: every figure here is computed from logged data
                                      "provenance": [{"value": v, "source": "computed from your logged outreach"} for v in
                                                     (cur.get("sends_logged", 0), cur.get("first_dms", 0), cur.get("replied", 0), cur.get("booked", 0),
                                                      (ol.get("best") or {}).get("reply_rate"), star.get("stars")) if v is not None]}, False)
        db.audit(by, "weekly_digest_drafted", f"queue:{out['queue_id']}")
    return out

# =============================================================== 12. provenance and licence panel
def provenance_panel():
    from . import kb_sources
    act = kb_sources.active_ids(); sup = kb_sources.superseded(); rows = []
    for cid, meta in kb_sources.CORPORA.items():
        m = kb_sources.read_manifest(cid); ok = [r for r in m if r.get("status") == "ok"]
        rows.append({"corpus": cid, "label": meta.get("label") or cid, "licence": meta["licence_status"], "third_party": kb_sources.is_third_party(meta["licence_status"]),
                     "docs_ok": len(ok), "live": len(act.get(cid, {})), "words": sum(r.get("words", 0) for r in ok),
                     "skipped": sum(1 for r in m if r.get("status") != "ok"), "superseded": sum(1 for r in ok if r.get("id") in sup)})
    ap = kb_sources.active_path()
    try: json.loads(ap.read_text()); promoted = dt.datetime.fromtimestamp(ap.stat().st_mtime).isoformat(timespec="minutes")
    except (OSError, ValueError): promoted = None
    return {"corpora": rows, "snapshot": {"promoted": promoted, "docs": sum(len(v) for v in act.values())},
            "labels": {"licence_pending": "third-party public material: live in answers since 21 Oct; paid or student-facing use pending clearance",
                       "source_unconfirmed": "owner material not yet confirmed as MBang's own method (SOP library, 'thinking time')"},
            "exclusions": {"superseded_docs": len(sup), "kajabi_exclusions": "kept (see docs/SOURCES.md)", "base44": "blocked"},
            "exclusion_lines": [f"Superseded documents: {len(sup)}", "Course-platform exclusions: kept (see docs/SOURCES.md)", "Base44: blocked"],   # display text is built here, so the web bundle carries no platform names
            "note": "Read-only. Labels travel with every citation; students see the neutral method label only."}

# =============================================================== 13. timestamped caption deep links
def _secs(at):
    parts = [int(x) for x in str(at).split(":") if x.isdigit()]
    s = 0
    for p in parts: s = s * 60 + p
    return s
def deep_link(doc_id, at):
    if ":ytm-" not in (doc_id or "") or not at: return None
    vid = doc_id.split(":ytm-", 1)[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid): return None
    return f"https://www.youtube.com/watch?v={vid}&t={_secs(at)}s"
def caption_search(q, k=8):
    from . import tools, retrieval
    if len((q or "").strip()) < 3: raise ValueError("Type a few words")
    res = retrieval.recall(q, [], pool=k * 3)
    ev = tools.evidence_from(res, prefix="C", query=q)
    out = [{"title": e["title"], "at": e.get("at"), "quote": e["quote"], "licence": e.get("licence", "owner"), "link": deep_link(e["doc_id"], e.get("at"))}
           for e in ev if ":ytm-" in e["doc_id"]][:k]
    return {"results": out, "note": "Owner-only: links open the video at the cited second. Students see the neutral method label and mm:ss only."}
def run_links(run_id):
    r = db.q("SELECT output FROM runs WHERE id=?", (run_id,), one=True)
    if not r or not r["output"]: return {"links": []}
    o = json.loads(r["output"]); found = []
    def walk(x):
        if isinstance(x, dict):
            if "doc_id" in x and x.get("at"):
                l = deep_link(x["doc_id"], x["at"])
                if l: found.append({"ref": x.get("ref"), "title": x.get("title"), "at": x["at"], "link": l})
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(o); return {"links": found}

FEATURES = [  # rank, key, name (SPEC §14)
    (1, "roast", "Review-doc roast loop"), (2, "openers", "DM opener lab"), (3, "funnel", "Weekly funnel tracker"), (4, "ladder", "Booking-to-show ladder"),
    (5, "skool", "Skool engine"), (6, "rehearsal", "Webinar rehearsal scorer"), (7, "goal", "Revenue-goal activity calculator"), (8, "drills", "Close and objection drill bank"),
    (9, "league", "Setter league"), (10, "star", "Community health (Skool counts)"), (11, "digest", "Weekly cohort digest"), (12, "provenance", "Provenance and licence panel"),
    (13, "links", "Timestamped caption deep links")]
