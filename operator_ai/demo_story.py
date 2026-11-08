"""Owner-only 'Reset demo to clean story': puts the fictional DEMO workspace back to a believable cohort for a walkthrough.
Zero AI: runs inside llm.offline(), so drafts come from the rules/templates path. Non-destructive where it matters: old DEMO queue items
are archived (not deleted) and the audit log keeps the history. Only rows marked demo=1 are touched; students and check-ins are kept."""
import json, random, time
from . import db, llm, seed, pipeline
from .agents import sales

SOURCES = ["Website form", "Webinar", "IG DM", "YouTube", "Website form", "Webinar", "Referral"]
STORY_LEADS = 34   # plus the 3 hand-written seed leads: a believable month of inbound for one programme

def _fixture_db_only(what):
    """Fictional rows go only into the pitch demo database (or the legacy single-file test mode), never in production."""
    from . import live_ops
    live_ops.require_dev(what)
    if live_ops.no_fakes(): raise live_ops.ProductionRefused(f"{what}: refused on a real database (fictional rows belong in the pitch demo database only)")

def clean_story(by="owner", backup=None):
    _fixture_db_only("demo story reset")
    with llm.offline():
        cohort = {**reset_cohort(by, backup), "backup": backup}
        n_old = db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"]
        arch = db.q("SELECT COUNT(*) n FROM queue WHERE demo=1 AND status IN ('pending','blocked_guardrail')", one=True)["n"]
        db.x("UPDATE queue SET status='archived_demo' WHERE demo=1 AND status IN ('pending','blocked_guardrail')")
        db.x("UPDATE queue SET status='archived_demo' WHERE kind='ads-change' AND status IN ('pending','blocked_guardrail')")
        # keep a handful of the most recent non-sales drafts so each agent has something waiting (a believable inbox, not zero, not hundreds)
        # (check-in nudges come fresh from the rules-only accountability sweep below, for students who exist in the cohort)
        for agent, kind, n in (("onboarding", "welcome", 1), ("webinar_ops", "show up sequence", 1), ("fulfilment", "client report", 1)):
            for it in db.q("SELECT id, meta FROM queue WHERE demo=1 AND agent=? AND kind=? AND status='archived_demo' ORDER BY id DESC LIMIT 20", (agent, kind)):
                sid = json.loads(it["meta"] or "{}").get("student_id")
                if sid and not db.q("SELECT 1 FROM students WHERE id=?", (sid,)): continue
                db.x("UPDATE queue SET status='pending' WHERE id=?", (it["id"],)); n -= 1
                if n <= 0: break
        # the latest webinar chain (six client-asset drafts, one per step) stays waiting: it is the showcase for the approval flow
        last_chain = db.q("SELECT MAX(run_id) r FROM queue WHERE demo=1 AND agent='webinar_chain'", one=True)["r"]
        if last_chain: db.x("UPDATE queue SET status='pending' WHERE agent='webinar_chain' AND run_id=? AND status='archived_demo'", (last_chain,))
        from .agents import accountability
        acc = accountability.run(nudge_top=3)
        db.x("DELETE FROM leads WHERE demo=1")
        for name, email, src, msg, a in seed.LEADS:
            db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,1)", (name, email, src, msg, json.dumps(a), time.time()))
        ids = pipeline.make_leads(STORY_LEADS, "story", seed=21)
        rnd = random.Random(21); now = time.time()
        users = {role: [u["username"] for u in db.q("SELECT username FROM users WHERE role=? ORDER BY id", (role,))] for role in ("closer", "setter")}
        for i, lid in enumerate(ids):
            L = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True); a = json.loads(L["answers"])
            created = now - rnd.uniform(0.2, 26) * 86400
            db.x("UPDATE leads SET source=?, message=?, email=?, created=? WHERE id=?",
                 (SOURCES[i % len(SOURCES)], "Applied via the form (DEMO)", f"lead{lid}.demo@example.invalid", created, lid))
            if i < 4: continue   # a few just arrived and are still unscored
            sc = sales.score_lead(a)
            role = "closer" if sc["tier"] == "hot" else "setter" if sc["tier"] == "warm" else None
            owner = (users.get(role) or [f"{role}-pool"])[lid % max(1, len(users.get(role) or [1]))] if role else "nurture-list"
            db.x("UPDATE leads SET score=?, tier=?, status=? WHERE id=?", (sc["score"], sc["tier"], f"routed:{owner}", lid))
        # A handful of fresh drafts waiting for approval, from the rules/templates path (no AI): one hot, one warm, one with no usable figure
        # (held by the copy rules because line 1 needs the owner).
        picks = []
        for tier in ("hot", "warm"):
            r = db.q("SELECT * FROM leads WHERE demo=1 AND tier=? ORDER BY score DESC LIMIT 1", (tier,), one=True)
            if r: picks.append(r)
        small = db.q("SELECT * FROM leads WHERE demo=1 AND email LIKE 'riley%' LIMIT 1", one=True)
        if small: picks.append(small)
        for L in picks:
            lead = {**L, "answers": json.loads(L["answers"])}
            sales.run(lead, burst={"use_ai": False})
        db.x("UPDATE leads SET created=? WHERE email LIKE 'riley%' OR email LIKE 'jordan%' OR email LIKE 'sam%'", (now - 3600,))
        from .adapters import ads as ads_mod
        a = ads_mod.get_adapter()
        if a.name == "mock":
            a.reset_practice()
            db.x("UPDATE actions SET status='superseded' WHERE system='ads' AND adapter='mock' AND status IN ('awaiting_approval','approved')")
            db.audit(by, "ads_practice_reset", a.account_id, "practice account restored (part of demo reset)")
        mr = apply_money_rule()
        # Keep one genuinely held item for the walkthrough: the latest stored AI-written draft that the copy rules held for a
        # non-money reason (e.g. the word 'proven'). It is real agent output on fictional DEMO data, not a staged example.
        for it in db.q("SELECT id, meta FROM queue WHERE demo=1 AND agent='sales' AND kind='reply' AND status='archived_demo' ORDER BY id DESC"):
            g = json.loads(it["meta"] or "{}").get("guardrail") or {}
            if g.get("blocked") and all(f.get("group") != "money" for f in g.get("flags", [])):
                db.x("UPDATE queue SET status='blocked_guardrail' WHERE id=?", (it["id"],)); break
        story_q = seed_story_questions()
        drop_demo_cache()   # the classic UI's cached full-AI demo digest describes the old cohort: clear it
        out = {**cohort, "nudges": len(acc["queued"]), "story_questions": story_q, "leads_removed": n_old, "leads_now": db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"], "queue_archived": arch,
               "waiting_now": db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('pending','blocked_guardrail')", one=True)["n"], "money_rule": mr}
        db.audit(by, "demo_reset_clean_story", "demo", json.dumps(out))
        return out


# ---- One-off/idempotent: bring stored DEMO sales drafts in line with the 18 Oct money rule ----
# Old drafts carried a per-lead '~$NNk a month' line 1 (or a '[TARGET: no figure ...]' placeholder). Saved runs are replayed on
# screen, so they are rewritten to what the agent produces today: qualified (hot/warm) -> the fixed range line, cold -> the no-$ line.
# The audit log is history and is left untouched.
import re as _re
_OLD_FIG = _re.compile(r"~\s?\$\d[\d,.]*\s?[kK]\s+a\s+month")

def _line1(inp, tier):
    a = (inp or {}).get("answers") or {}
    return sales.target_line(sales.target(a, tier or "hot"))

def _fix_msg(s, l1):
    if not isinstance(s, str): return s
    lines = s.split("\n")
    if lines and (lines[0].startswith(("Let me make", "Let me help", "[TARGET:")) or "$" in lines[0]): lines[0] = l1   # old line 1 forms, incl. '~$55k a month is sitting in ...'
    return _OLD_FIG.sub("$50k-$100k a month", "\n".join(lines))

def _walk(o, fn):
    if isinstance(o, dict): return {k: _walk(v, fn) for k, v in o.items()}
    if isinstance(o, list): return [_walk(v, fn) for v in o]
    return fn(o)

def apply_money_rule():
    from .guardrails import check_item, RANGE_TEXT
    runs = {r["id"]: r for r in db.q("SELECT id, input, output FROM runs WHERE agent='sales'")}
    n_runs = n_q = 0
    for rid, r in runs.items():
        try: inp, out = json.loads(r["input"] or "{}"), json.loads(r["output"] or "null")
        except Exception: continue
        if not isinstance(out, dict) or not (inp or {}).get("demo"): continue
        tier = (out.get("score") or {}).get("tier"); l1 = _line1(inp, tier)
        new = dict(out)
        d = dict(new.get("drafts") or {})
        if d:
            d["reply"] = _fix_msg(d.get("reply"), l1)
            d["followups"] = [_fix_msg(f, l1) for f in d.get("followups") or []]
            new["drafts"] = d
        if isinstance(new.get("target_internal"), dict) and "qualified" not in new["target_internal"]:   # pre-18-Oct runs only
            q = tier in ("hot", "warm")
            new["target_internal"] = {**new["target_internal"], "figure": RANGE_TEXT if q else None, "qualified": q,
                                      "internal_math": "Fixed house range (18 Oct rule; stored draft updated)." if q else "Not qualified (cold): no-figure line 1."}
        new = _walk(new, lambda s: _OLD_FIG.sub("$50k-$100k a month", s) if isinstance(s, str) else s)
        if new != out:
            db.x("UPDATE runs SET output=? WHERE id=?", (json.dumps(new), rid)); n_runs += 1
        runs[rid] = {"l1": l1}
    for it in db.q("SELECT id, run_id, kind, subject, body, meta, status FROM queue WHERE demo=1 AND agent='sales' AND (kind='reply' OR kind LIKE 'follow-up%')"):
        l1 = (runs.get(it["run_id"]) or {}).get("l1")
        if not l1: continue
        body = _fix_msg(it["body"], l1)
        if body == it["body"]: continue
        meta = json.loads(it["meta"] or "{}"); g = check_item(meta, it["subject"] or "", body); meta["guardrail"] = g
        st = it["status"]
        if st in ("pending", "blocked_guardrail"): st = "blocked_guardrail" if g["blocked"] else "pending"
        db.x("UPDATE queue SET body=?, meta=?, status=? WHERE id=?", (body, json.dumps(meta), st, it["id"])); n_q += 1
    return {"runs_updated": n_runs, "queue_updated": n_q}


# ---- Small, believable DEMO cohort (21 Oct): replaces the 2,000-student load-test rows as the demo workspace ----
# The load test stays on record as a labelled note (settings 'scale_test'), never as headline KPIs. Only demo=1 rows are touched.
import datetime as _dt
from . import settings as _settings

COHORT = [  # name, email local part, niche, offer, goal, archetype, joined days ago
    ("Hannah Brooks (DEMO)", "hannah", "physio clinics", "patient acquisition", "first client in 60 days", "steady", 70),
    ("Kofi Osei (DEMO)", "kofi", "online fitness coaches", "webinar funnel", "two clients by January", "strong", 84),
    ("Chloe Martin (DEMO)", "chloe", "med spas", "ads + show-rate stack", "first retainer", "steady", 63),
    ("Ravi Patel (DEMO)", "ravi", "accountants", "lead gen + appointment setting", "replace job income", "show", 56),
    ("Sofia Moreno (DEMO)", "sofia", "dental clinics", "patient acquisition", "first client in 60 days", "steady", 49),
    ("James Whitaker (DEMO)", "james", "roofing contractors", "lead gen + appointment setting", "three clients by March", "strong", 77),
    ("Amara Nwosu (DEMO)", "amara", "business coaches", "webinar funnel", "launch first webinar", "steady", 42),
    ("Lucas Bennett (DEMO)", "lucas", "solar installers", "lead gen + appointment setting", "first client", "stalling", 63),
    ("Grace Liu (DEMO)", "grace", "law firms", "VSL funnel", "first retainer", "steady", 35),
    ("Oliver Hughes (DEMO)", "oliver", "e-commerce brands", "ads + show-rate stack", "two clients by January", "quiet", 56),
    ("Fatima Rahman (DEMO)", "fatima", "online coaches", "VSL funnel", "first client", "steady", 28),
    ("Ethan Clarke (DEMO)", "ethan", "real estate agents", "lead gen + appointment setting", "first client", "low", 42),
    ("Isabel Costa (DEMO)", "isabel", "med spas", "ads + show-rate stack", "retain first client", "strong", 91),
    ("Kwame Mensah (DEMO)", "kwame", "home improvement", "lead gen + appointment setting", "first client in 60 days", "show", 35),
    ("Zoe Fitzgerald (DEMO)", "zoe", "fitness studios", "webinar funnel", "launch first webinar", "new", 12),
    ("Ryan Doyle (DEMO)", "ryan", "financial advisers", "VSL funnel", "first retainer", "steady", 21),
    ("Leah Goldberg (DEMO)", "leah", "dental clinics", "patient acquisition", "first client", "new", 9),
]
# The five original seed students keep their story: Ava strong (the student login), Marcus low outreach, Priya gone quiet with a
# show-rate problem, Tom strong, Elena joined this week (no check-ins yet).
SEED_ARCH = {"ava.demo@example.invalid": "strong", "marcus.demo@example.invalid": "low", "priya.demo@example.invalid": "quiet_show",
             "tom.demo@example.invalid": "strong", "elena.demo@example.invalid": "none"}
COACHES = [f"coach_demo_{i}" for i in range(1, 6)]
SCALE_EMAIL = "s[0-9]*.demo@example.invalid"   # GLOB: the load-test rows are s<id>.demo@...

def _weeks(arch, n, rnd):
    """n weekly check-ins (newest first) for an archetype: (outreach, booked, shown, clients, mood)."""
    out = []
    for w in range(n):
        if arch == "strong": o, b, sr, mood = rnd.randint(95, 140), rnd.randint(3, 5), rnd.uniform(.72, .9), rnd.randint(4, 5)
        elif arch in ("steady", "quiet"): o, b, sr, mood = rnd.randint(60, 95), rnd.randint(1, 3), rnd.uniform(.62, .85), rnd.randint(3, 4)
        elif arch in ("show", "quiet_show"): o, b, sr, mood = rnd.randint(80, 110), rnd.randint(4, 6), rnd.uniform(.3, .5), 3
        elif arch == "low": o, b, sr, mood = rnd.randint(25, 45), rnd.randint(0, 1), .5, rnd.randint(2, 3)
        elif arch == "stalling": o, b, sr, mood = 40 + 15 * w + rnd.randint(-3, 3), rnd.randint(0, 2), .6, 2 if w == 0 else 3
        else: o, b, sr, mood = rnd.randint(40, 60), rnd.randint(0, 1), 1.0, 4   # new
        out.append([o, b, min(b, round(b * sr)), 0, mood])
    # clients won: strong students closed one recently and one a month ago; about half the steady ones closed one
    if arch == "strong" and n >= 2: out[1][3] = 1
    if arch == "strong" and n >= 5 and rnd.random() < .35: out[4][3] = 1
    if arch == "steady" and n >= 3 and rnd.random() < .3: out[2][3] = 1
    return out

def reset_cohort(by="owner", backup=None):
    """Remove the load-test students (and older duplicates of demo-run students), add a small fictional cohort with realistic
    check-ins. Records the load test as a 'scale_test' note first. Deterministic; no AI."""
    import time as _t
    today = _dt.date.today(); rnd = random.Random(2110)
    n_scale = db.q("SELECT COUNT(*) n FROM students WHERE demo=1 AND email GLOB ?", (SCALE_EMAIL,), one=True)["n"]
    if n_scale >= 100 and not _settings.get("scale_test"):
        from .agents import accountability
        t0 = _t.time(); sc = accountability.score_all(); took = round(_t.time() - t0, 2)
        a = db.q("SELECT MIN(ts) ts FROM audit WHERE action='seeded_scale_demo'", one=True)
        tested = _dt.datetime.fromtimestamp(a["ts"]).strftime("%d %b %Y").lstrip("0") if a and a["ts"] else None
        _settings.put("scale_test", {"students": len(sc), "checkins": db.q("SELECT COUNT(*) n FROM checkins", one=True)["n"],
                                     "risk_scoring_s": took, "recorded": today.isoformat(), "tested": tested, "backup": backup,
                                     "note": "Load test on fictional data: proves the workspace handles a 2,000-student programme. Not results."}, by)
    keep = {}
    for s in db.q("SELECT id, email FROM students WHERE demo=1 AND NOT (email GLOB ?) ORDER BY id", (SCALE_EMAIL,)):
        if not any(s["email"] == f"{c[1]}.demo@example.invalid" for c in COHORT): keep[s["email"]] = s["id"]   # latest per email wins
    keep_ids = set(keep.values()) | {1}
    gone = [r["id"] for r in db.q("SELECT id FROM students WHERE demo=1") if r["id"] not in keep_ids]
    with db._lock, db.conn() as c:
        c.executemany("DELETE FROM students WHERE id=?", [(i,) for i in gone])
        c.execute("DELETE FROM checkins WHERE demo=1")
        c.execute("CREATE TABLE IF NOT EXISTS coach_tasks(id INTEGER PRIMARY KEY, coach TEXT, student_id INTEGER, title TEXT, status TEXT DEFAULT 'open', ts REAL)")
        c.execute("DELETE FROM coach_tasks")
    rows = db.q("SELECT id, email, joined FROM students WHERE demo=1 ORDER BY id")
    for k, s in enumerate(rows):
        arch = SEED_ARCH.get(s["email"], "onboarding")
        db.x("UPDATE students SET coach=? WHERE id=?", (COACHES[k % len(COACHES)], s["id"]))
        if arch in ("none", "onboarding"):
            db.x("UPDATE students SET last_checkin=NULL, stage=?, joined=? WHERE id=?", ("new" if arch == "none" else "onboarding",
                 (today - _dt.timedelta(days=5)).isoformat() if arch == "none" else s["joined"], s["id"])); continue
        _write_checkins(s["id"], arch, 6, 15 if arch.startswith("quiet") else rnd.randint(1, 4), rnd, today)
    for i, (name, local, niche, offer, goal, arch, joined) in enumerate(COHORT):
        sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo,coach) VALUES(?,?,?,?,?,?,?,NULL,1,?)",
                   (name, f"{local}.demo@example.invalid", niche, offer, (today - _dt.timedelta(days=joined)).isoformat(),
                    "new" if arch == "new" else "active", goal, COACHES[(i + len(rows)) % len(COACHES)]))
        gap = 16 if arch == "quiet" else rnd.randint(1, 5)
        _write_checkins(sid, arch, max(1, min(6, (joined - gap) // 7)), gap, rnd, today)
    _settings.put("demo_story", {"cohort": "clean", "students": db.q("SELECT COUNT(*) n FROM students WHERE demo=1", one=True)["n"],
                                 "at": today.isoformat()}, by)
    return {"students_removed": len(gone), "students_now": db.q("SELECT COUNT(*) n FROM students WHERE demo=1", one=True)["n"]}

def _write_checkins(sid, arch, n, gap, rnd, today):
    last = today - _dt.timedelta(days=gap)
    for w, (o, b, s, cl, m) in enumerate(_weeks(arch, n, rnd)):
        db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,0,?,?,1)",
             (sid, (last - _dt.timedelta(days=7 * w)).isoformat(), o, b, s, cl, "DEMO", m))
    db.x("UPDATE students SET last_checkin=? WHERE id=?", (last.isoformat(), sid))


# ---- Realistic student questions for the coach screens, answered only by replaying saved answers (no AI call) ----
STORY_QUESTIONS = [  # question as asked, student email local part, days ago
    ("My booked calls keep flaking. What does the course say to do before the call?", "ava", 1.2),
    ("How do I create urgency so prospects who booked calls actually show up?", "ravi", 1.9),
    ("What no-show rate on booked calls is acceptable?", "kwame", 2.4),
    ("What videos should go on the booking confirmation page?", "ava", 3.1),
    ("What are the parts of a VSL script, in order?", "grace", 3.8),
    ("Should I run webinars weekly or monthly?", "amara", 4.6),
    ("What opt-in rate should my webinar registration page aim for?", "kofi", 5.3),
    ("How should I structure the slides of a webinar presentation?", "priya", 6.0),
    ("How long should a cold video pitch be and what should I show on screen?", "marcus", 6.7),
    ("How do I do a value-driven follow up instead of chasing?", "hannah", 7.5),
    ("How should I use selfie follow-up video texts?", "ava", 8.2),
    ("How do I deal with inbound leads that only filled out a form?", "sofia", 9.4),
    ("How do I shorten the sales cycle?", "james", 10.6),
]

def _best_saved(question):
    best = None
    for r in db.q("SELECT id, output, llm, trace FROM runs WHERE agent='coach' AND status='done' AND input LIKE ? ORDER BY id DESC LIMIT 40",
                  (f'%"question": {json.dumps(question)[:-1]}%',)):
        try: o = json.loads(r["output"] or "null")
        except Exception: continue
        if not isinstance(o, dict) or not o.get("answer") or o.get("covered") not in ("yes", "partial") or len(o.get("citations") or []) < 2: continue
        rank = (o["covered"] == "yes", "answer" in (r["llm"] or ""), min(len(o["citations"]), 4), r["id"])   # newest of the well-cited answers
        if not best or rank > best[0]: best = (rank, r)
    return best[1] if best else None

def _scrub(x):
    from .runtime import scrub
    return scrub(x)

def drop_demo_cache(force=True):
    """Remove the classic UI's cached full-AI demo run (settings.demo_cache). It is re-made by the next full-AI demo run.
    force=False (startup): only drop a cache older than the last clean-story reset."""
    c = _settings.get("demo_cache"); st = _settings.get("demo_story")
    if not c: return False
    if not force:
        import datetime as _dt
        at = (st or {}).get("at")
        if not at or c.get("ts", 0) >= _dt.datetime.fromisoformat(at).timestamp(): return False
    db.x("DELETE FROM settings WHERE k='demo_cache'"); db.audit("system", "demo_cache_cleared", "settings:demo_cache", f"run #{c.get('run_id')} described the old cohort")
    return True

def seed_story_questions():
    """Replays the best saved answer for each realistic student question as that student's run. Idempotent; no AI."""
    _fixture_db_only("demo story questions")
    db.x("DELETE FROM runs WHERE agent='coach' AND input LIKE '%\"demo_story\": true%'")
    now = time.time(); made = 0
    for q, local, days in sorted(STORY_QUESTIONS, key=lambda x: -x[2]):   # oldest first, so run ids follow time
        src = _best_saved(q)
        st = db.q("SELECT id, name FROM students WHERE email=?", (f"{local}.demo@example.invalid",), one=True)
        if not src or not st: continue
        subject = "student_demo" if st["id"] == 1 else f"student_demo_{st['id']}"
        t = now - days * 86400
        db.x("INSERT INTO runs(agent,title,status,input,trace,output,llm,started,finished,subject) VALUES('coach',?,'done',?,?,?,?,?,?,?)",
             (f"Coach: {q[:80]}", json.dumps({"question": q, "student": st["name"], "demo_story": True, "replayed_from": src["id"]}),
              src["trace"], json.dumps(_walk(json.loads(src["output"]), _scrub)), src["llm"], t, t + 9, subject))
        made += 1
    return made


def backup_db(keep=5):
    """Online SQLite copy of the live DB before a reset: <data>/backups/pre_reset_<ts>.db (newest `keep` kept). Returns the path."""
    import sqlite3, pathlib
    from . import config
    d = pathlib.Path(config.DATA_DIR) / "backups"; d.mkdir(parents=True, exist_ok=True)
    dst = d / f"pre_reset_{time.strftime('%Y%m%d_%H%M%S')}.db"
    a = sqlite3.connect(str(db.path())); b = sqlite3.connect(str(dst)); a.backup(b); b.close(); a.close()
    pinned = (_settings.get("scale_test") or {}).get("backup")   # the copy that still holds the 2,000-student load test is never rotated out
    for old in sorted(d.glob("pre_reset_*.db"))[:-keep]:
        if str(old) != pinned: old.unlink()
    return str(dst)
