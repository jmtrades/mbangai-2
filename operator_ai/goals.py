"""Autonomous goal runner + swarm orchestrator (E + G, 31 Oct 2026).

A goal ("get me booked calls from gym owners", "research my market and report back", "review my marketing") becomes a RUN:
a plan of steps, each owned by a ROLE agent (strategist, researcher, prospector, reviewer, copywriter, setter, follow-up,
reporter), with depends_on edges. The orchestrator runs every READY step in parallel (DAG), bounded by a per-workspace
concurrency cap, and every role reads/writes one shared BLACKBOARD. State is checkpointed in the workspace's own database
after every step, so a run survives restarts (stale 'running' steps are re-queued) and can be paused, resumed or cancelled.

Hard rules: outward steps (DMs, follow-ups, booking asks) never send. They become items in the ONE approval queue (db.enqueue,
guardrail-checked) and the step waits in 'waiting_approval' until the owner decides; approved DMs go through the existing
outreach transport (practice/mock unless a live channel is connected). Nothing is spent. Budgets per run: wall time, steps,
browser seconds, AI tokens (rules-only when the workspace AI budget is 0). Everything is audited."""
from __future__ import annotations
import contextvars, json, re, threading, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from . import db

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS goal_runs(id TEXT PRIMARY KEY, username TEXT, goal TEXT, kind TEXT, status TEXT, thread_id INTEGER,
       budget TEXT, used TEXT, report TEXT, error TEXT, created REAL, updated REAL, finished REAL, test INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS goal_steps(id TEXT PRIMARY KEY, run_id TEXT, idx INTEGER, role TEXT, tool TEXT, label TEXT, args TEXT,
       depends_on TEXT, status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3, not_before REAL DEFAULT 0,
       output TEXT, error TEXT, started REAL, finished REAL, heartbeat REAL)""",
    """CREATE TABLE IF NOT EXISTS goal_board(id INTEGER PRIMARY KEY, run_id TEXT, role TEXT, key TEXT, value TEXT, ts REAL)""",
    "CREATE INDEX IF NOT EXISTS goal_steps_run ON goal_steps(run_id, status)",
]
ROLES = {"strategist": "Strategist", "researcher": "Researcher", "prospector": "Prospector", "reviewer": "Reviewer",
         "copywriter": "Copywriter", "setter": "Setter", "followup": "Follow-up", "reporter": "Reporter", "recruiter": "Recruiter"}
DEFAULT_BUDGET = {"max_secs": 3600 * 24 * 7, "active_secs": 900, "max_steps": 40, "browser_secs": 300, "ai_tokens": 0, "prospects": 10,
                  "followup_after_h": 48, "approval_ttl_h": 72}
ACTIVE = ("queued", "running", "waiting_approval", "paused")
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="goal")
BACKOFF = lambda tries: min(300, 5 * 2 ** tries)
_INFLIGHT: dict[str, float] = {}
_USED = threading.Lock()

def _bump(rid, **inc):
    with _USED:
        u = _j(db.q("SELECT used FROM goal_runs WHERE id=?", (rid,), one=True)["used"])
        for k, v in inc.items(): u[k] = round(u.get(k, 0) + v, 1)
        db.x("UPDATE goal_runs SET used=?, updated=? WHERE id=?", (json.dumps(u), time.time(), rid))        # step id -> start (this process)

def init():
    for s in SCHEMA: db.x(s)
def _ensure():
    try: db.q("SELECT 1 FROM goal_runs LIMIT 1")
    except Exception: init()

def _j(s, d=None):
    try: return json.loads(s) if s else (d if d is not None else {})
    except Exception: return d if d is not None else {}
def cap():
    from . import settings
    try: return max(1, min(8, int(settings.get("goal_concurrency", 3) or 3)))
    except Exception: return 3
def max_active_runs():
    from . import settings
    try: return max(1, int(settings.get("goal_max_active_runs", 3) or 3))
    except Exception: return 3

# ---------------- planning ----------------
R_CLIENTS = re.compile(r"\b(?:clients?|customers?|booked calls?|calls? booked|sales calls?|prospects?|leads?|outreach|appointments?)\b", re.I)
R_RESEARCH = re.compile(r"\b(?:research|market|competitors?|landscape|look into|find out)\b", re.I)
R_HIRE = re.compile(r"\b(?:hire|hiring|recruit(?:ing|er)?|applicants?|candidates?|job (?:post|ad|listing|description))\b", re.I)
R_REVIEW = re.compile(r"\b(?:review|audit|critique|check)\b[^.?!]{0,30}\b(?:marketing|funnel|ads?|pages?|vsl|everything)\b", re.I)

def classify(goal):
    g = goal or ""
    if R_HIRE.search(g): return "hiring"
    if R_CLIENTS.search(g): return "clients"
    if R_REVIEW.search(g): return "review"
    if R_RESEARCH.search(g): return "research"
    return "clients"

def _icp_from(goal, prof):
    m = re.search(r"\b(?:from|among|for|with)\s+((?:[a-z][\w'-]*\s?){1,5}?)(?:\s+(?:in|on|who|that|this|next|by|and)\b|[.,!?]|$)", goal or "", re.I)
    who = (m.group(1).strip() if m else "") or prof.get("niche") or prof.get("audience") or ""
    who = re.sub(r"\b(?:me|my|the|some|more)\b", "", who, flags=re.I).strip()
    n = re.search(r"\b(\d{1,3})\b", goal or "")
    return {"who": who[:80] or "established coaches and course creators", "offer": (prof.get("offer") or prof.get("business_name") or "")[:120],
            "count": max(1, min(25, int(n.group(1)))) if n else None}

def plan(goal, kind):
    """Rules planner (works with the AI budget at 0). Returns [(role, tool, label, depends_on_idx[])]."""
    if kind == "research":
        return [("strategist", "brief", "Turn the goal into research questions", []),
                ("researcher", "research", "Search the web from several angles, read and cite", [0]),
                ("reporter", "report", "Write the report with sources", [1])]
    if kind == "hiring":
        return [("strategist", "brief", "Pin down the role and what good looks like", []),
                ("recruiter", "draft_job", "Draft the job description and scoring rubric", [0]),
                ("recruiter", "find_candidates", "Find public freelancer/portfolio profiles that fit (nobody contacted)", [1]),
                ("setter", "queue_listing", "Put the job post on approval (you post it yourself)", [1]),
                ("reporter", "report", "One report: the job post, the rubric and the shortlist", [2, 3])]
    if kind == "review":
        return [("strategist", "brief", "Work out what to review", []),
                ("reviewer", "review_funnel", "Review the newest funnel against the checklist", [0]),
                ("reviewer", "review_ads", "Review the newest ad launch and creatives", [0]),
                ("reporter", "report", "Ranked fixes, one report", [1, 2])]
    return [("strategist", "brief", "Pin down who we're after and the offer", []),
            ("researcher", "research", "Research the market and where these people gather", [0]),
            ("prospector", "prospects", "Find public prospects that fit and save them as leads", [0]),
            ("reviewer", "review_funnel", "Check the funnel the prospects will land on", [0]),
            ("copywriter", "openers", "Write one opener per prospect", [2]),
            ("setter", "queue_openers", "Put the openers on approval (nothing sends without you)", [4]),
            ("followup", "followups", "Follow up approved openers after a gap, on approval", [5]),
            ("reporter", "report", "One consolidated report back to you", [1, 3, 5])]

# ---------------- runs ----------------
def start(user, goal, thread_id=None, budget=None, test=False):
    _ensure()
    goal = re.sub(r"\s+", " ", goal or "").strip()[:500]
    if not goal: raise ValueError("Give me the goal in one sentence.")
    if user.get("role") not in ("owner", "coach"): raise PermissionError("Goal runs act for the whole workspace, so they're for the owner (or a coach).")
    act = db.q("SELECT COUNT(*) n FROM goal_runs WHERE status IN ('queued','running','waiting_approval')", one=True)["n"]
    if act >= max_active_runs(): raise OverflowError(f"{act} goal runs are already active (cap {max_active_runs()}). Pause or cancel one first.")
    kind = classify(goal)
    b = {**DEFAULT_BUDGET, **{k: v for k, v in (budget or {}).items() if k in DEFAULT_BUDGET}}
    rid = "g_" + uuid.uuid4().hex[:10]; now = time.time()
    db.x("INSERT INTO goal_runs(id,username,goal,kind,status,thread_id,budget,used,created,updated,test) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (rid, user.get("username") or "owner", goal, kind, "queued", thread_id, json.dumps(b), json.dumps({"steps": 0, "browser_secs": 0, "ai_tokens": 0, "active_secs": 0}), now, now, int(bool(test))))
    ids = []
    for i, (role, tool, label, deps) in enumerate(plan(goal, kind)):
        sid = f"{rid}_{i}"; ids.append(sid)
        db.x("INSERT INTO goal_steps(id,run_id,idx,role,tool,label,args,depends_on,status) VALUES(?,?,?,?,?,?,?,?,?)",
             (sid, rid, i, role, tool, label, "{}", json.dumps([ids[d] for d in deps]), "queued"))
    db.audit(user.get("username") or "owner", "goal_started", rid, f"{kind}: {goal[:200]}")
    return get(rid)

def get(rid):
    _ensure()
    r = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    if not r: return None
    steps = db.q("SELECT * FROM goal_steps WHERE run_id=? ORDER BY idx", (rid,))
    board = db.q("SELECT role,key,value,ts FROM goal_board WHERE run_id=? ORDER BY id", (rid,))
    out = {**r, "budget": _j(r["budget"]), "used": _j(r["used"]), "report": _j(r["report"], None),
           "steps": [{**s, "args": _j(s["args"]), "depends_on": _j(s["depends_on"], []), "output": _j(s["output"], None)} for s in steps],
           "board": [{**x, "value": _j(x["value"], x["value"])} for x in board]}
    out["team"] = team(out)
    out["approvals"] = approvals(out)
    out["progress"] = {"done": sum(s["status"] in ("done", "skipped") for s in steps), "total": len(steps)}
    return out

def team(run):
    t = {}
    for s in run["steps"]:
        r = t.setdefault(s["role"], {"role": s["role"], "label": ROLES.get(s["role"], s["role"]), "steps": 0, "done": 0, "status": "idle", "now": ""})
        r["steps"] += 1; r["done"] += s["status"] in ("done", "skipped")
        if s["status"] in ("running", "waiting_approval", "failed") or (s["status"] == "queued" and r["status"] == "idle"):
            o = s["output"] if isinstance(s["output"], dict) else {}
            r["status"] = "scheduled" if s["status"] == "waiting_approval" and o.get("due") and not o.get("queue") else s["status"]; r["now"] = s["label"]
            if r["status"] == "scheduled": r["due"] = o["due"]
        if r["done"] == r["steps"]: r["status"] = "done"
    return list(t.values())

def approvals(run):
    q = []
    for s in run["steps"]:
        for qid in ((s["output"] or {}).get("queue") or []) if isinstance(s["output"], dict) else []:
            row = db.q("SELECT id,kind,recipient,status FROM queue WHERE id=?", (qid,), one=True)
            if row: q.append({**row, "step": s["label"]})
    return q

def list_runs(limit=20):
    _ensure()
    return [{**r, "progress": db.q("SELECT SUM(status IN ('done','skipped')) d, COUNT(*) n FROM goal_steps WHERE run_id=?", (r["id"],), one=True)}
            for r in db.q("SELECT id,goal,kind,status,created,updated,finished,thread_id,username FROM goal_runs ORDER BY created DESC LIMIT ?", (limit,))]

def control(rid, action, user):
    r = db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)
    if not r: raise KeyError(rid)
    if user.get("role") not in ("owner", "coach"): raise PermissionError("Only the owner or a coach can steer a goal run.")
    now = time.time()
    if action == "pause" and r["status"] in ("queued", "running", "waiting_approval"): db.x("UPDATE goal_runs SET status='paused', updated=? WHERE id=?", (now, rid))
    elif action == "resume" and r["status"] == "paused": db.x("UPDATE goal_runs SET status='running', updated=? WHERE id=?", (now, rid))
    elif action == "cancel" and r["status"] in ACTIVE:
        db.x("UPDATE goal_runs SET status='cancelled', updated=?, finished=? WHERE id=?", (now, now, rid))
        db.x("UPDATE goal_steps SET status='skipped' WHERE run_id=? AND status IN ('queued','waiting_approval')", (rid,))
    else: raise ValueError(f"Can't {action} a run that is {r['status']}.")
    db.audit(user.get("username") or "owner", f"goal_{action}", rid, "")
    return get(rid)

def post(rid, role, key, value):
    db.x("INSERT INTO goal_board(run_id,role,key,value,ts) VALUES(?,?,?,?,?)", (rid, role, key, json.dumps(value, default=str)[:20000], time.time()))
def board(rid, key=None):
    rows = db.q("SELECT key,value FROM goal_board WHERE run_id=? ORDER BY id", (rid,))
    d = {}
    for r in rows: d[r["key"]] = _j(r["value"], r["value"])
    return d.get(key) if key else d

# ---------------- role tools ----------------
class Wait(Exception):
    def __init__(self, output, not_before=0): super().__init__("wait"); self.output, self.not_before = output, not_before

def _prof(username):
    try:
        from . import workers; return workers.get_profile(username)["data"] or {}
    except Exception: return {}

def _user(username):
    return db.q("SELECT * FROM users WHERE username=?", (username,), one=True) or {"username": username, "role": "owner"}

def tool_brief(run, step):
    p = _prof(run["username"]); icp = _icp_from(run["goal"], p)
    if run.get("kind") == "hiring":
        role = _role_from(run["goal"]); post(run["id"], "strategist", "role", role)
        n = re.search(r"\b(\d{1,2})\b", run["goal"] or ""); post(run["id"], "strategist", "candidate_count", max(1, min(15, int(n.group(1)))) if n else 8)
        return {"role": role, "business": (p.get("business_name") or "")[:80]}
    qs = [f"{icp['who']} biggest problems", f"where do {icp['who']} find help online", f"{icp['who']} coaching programmes"]
    out = {"icp": icp, "questions": qs, "profile_fields": sorted(k for k, v in p.items() if v)[:12]}
    post(run["id"], "strategist", "icp", icp); post(run["id"], "strategist", "questions", qs)
    return out

def _web(name, user, **a):
    """w5 web tools (guarded headless browser, robots.txt, pacing, per-tenant page budget). Read-only on the web."""
    from . import web_tools
    return web_tools.call(name, user, **a)

def _role_from(goal):
    m = re.search(r"\b(?:hire|hiring|recruit(?:ing)?|find)\s+(?:me\s+)?(?:an?\s+|some\s+|\d+\s+)?((?:[a-z][\w/-]*\s?){1,4}?)(?:\s+(?:for|to|who|that|in|on|by)\b|[.,!?]|$)", goal or "", re.I)
    role = re.sub(r"\b(?:candidates?|applicants?|people|someone|person)\b", "", m.group(1) if m else "", flags=re.I).strip()
    return role[:60] or "assistant"

def _search(q, n=5):
    from . import browse
    return browse.search(q, n)

def tool_research(run, step):
    try:
        r = _web("research", _user(run["username"]), goal=run["goal"], max_sources=4, shots=False)
        src = [{"title": (x.get("title") or "")[:160], "url": x["url"], "snippet": (x.get("snippet") or x.get("text") or "")[:300], "query": run["goal"]}
               for x in r.get("sources") or [] if x.get("url")]
        _bump(run["id"], browser_secs=float(r.get("_secs") or 0))
        if src:
            post(run["id"], "researcher", "sources", src[:20])
            if r.get("summary"): post(run["id"], "researcher", "research_summary", str(r["summary"])[:4000])
            return {"sources": len(src), "mode": r.get("mode") or "browser", "summary": bool(r.get("summary"))}
    except Exception as e:
        post(run["id"], "researcher", "browser_note", f"Headless research unavailable ({str(e)[:80]}); used plain web search.")
    return _research_search(run, step)

def _research_search(run, step):
    qs = board(run["id"], "questions") or [run["goal"]]
    seen, sources, errors = set(), [], []
    for q in qs[:4]:
        t0 = time.time()
        try: res = _search(q, 5)
        except Exception as e: errors.append(f"{q}: {str(e)[:80]}"); res = []
        _bump(run["id"], browser_secs=time.time() - t0)
        for r in res:
            key = re.sub(r"^https?://(www\.)?", "", r.get("url", "")).rstrip("/").lower()
            if key and key not in seen:
                seen.add(key); sources.append({"title": r.get("title", "")[:160], "url": r["url"], "snippet": r.get("snippet", "")[:300], "query": q})
    if not sources and errors: raise RuntimeError("Web search didn't answer: " + "; ".join(errors[:2]))
    post(run["id"], "researcher", "sources", sources[:20])
    return {"sources": len(sources), "queries": len(qs[:4]), "errors": errors[:3]}

def tool_prospects(run, step):
    from . import prospect_scan
    icp = board(run["id"], "icp") or {}
    n = icp.get("count") or _j(run["budget"]).get("prospects", 10)
    rows, gen = [], None
    try:
        w = _web("find_prospects", _user(run["username"]), niche=icp.get("who") or run["goal"], limit=int(n), save=False)
        _bump(run["id"], browser_secs=float(w.get("_secs") or 0))
        rows = [{"name": r.get("name") or r.get("handle"), "handle": r.get("handle"), "platform": r.get("platform"), "url": r.get("url"),
                 "niche": icp.get("who"), "followers": r.get("followers"), "offer": r.get("offer"),
                 "fit": "; ".join(r.get("reasons") or []) if isinstance(r.get("reasons"), list) else (r.get("reasons") or "")} for r in w.get("rows") or []]
        gen = "live public search (headless browser)" if rows else None
    except Exception as e:
        post(run["id"], "prospector", "browser_note", f"Live prospect search unavailable ({str(e)[:80]}); used the verified snapshot.")
    if not rows: rows, gen = prospect_scan.match(f"{icp.get('who', '')} {run['goal']}", n)
    saved = []
    for r in rows:
        name = (r.get("name") or r.get("handle") or "")[:120]
        if not name: continue
        src = f"goal {run['id']} · {r.get('platform') or 'web'} public profile · {r.get('url', '')}"[:300]
        ex = db.q("SELECT id FROM leads WHERE name=? AND source LIKE ?", (name, f"goal {run['id']}%"), one=True)
        lid = ex["id"] if ex else db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                        (name, "", src, (r.get("fit") or "")[:500], json.dumps({k: r.get(k) for k in ("platform", "url", "niche", "followers", "offer")}),
                                         None, "prospect", "new", time.time(), int(bool(run.get("test")))))
        saved.append({"lead_id": lid, "name": name, "platform": r.get("platform"), "url": r.get("url"), "niche": r.get("niche"),
                      "followers": r.get("followers"), "offer": (r.get("offer") or "")[:140], "observation": (r.get("fit") or "")[:160]})
    post(run["id"], "prospector", "prospects", saved)
    return {"found": len(saved), "snapshot": gen or "verified snapshot", "note": "Public business info only. Nobody contacted."}

def tool_review_funnel(run, step):
    from . import sites
    u = _user(run["username"])
    s = (sites.mine(u) or [None])[0]
    if not s:
        post(run["id"], "reviewer", "funnel_review", {"none": True})
        return {"skipped": "No funnel built yet. Say 'build me a VSL funnel' and it'll be checked on the next run."}
    m = sites._meta(s["slug"]); c = m.get("copy") or {}
    checks = [("Headline names who it's for", bool(re.search(r"\bfor\b|you\b", c.get("headline", "") or "", re.I))),
              ("Has a single clear call to action", bool(c.get("cta"))),
              ("Video or 'what happens next' explained", bool(c.get("video") or c.get("how"))),
              ("Published at a public link", bool((s.get("published") or {}).get("url"))),
              ("Has an application / registration form", any(p in m.get("pages", []) for p in ("apply", "register"))),
              ("FAQ handles objections", bool(c.get("faq")))]
    fixes = [k for k, ok in checks if not ok]
    out = {"funnel": s["title"], "url": (s.get("published") or {}).get("url") or s["url"], "passed": len(checks) - len(fixes), "of": len(checks), "fixes": fixes}
    post(run["id"], "reviewer", "funnel_review", out)
    return out

def tool_review_ads(run, step):
    try:
        r = db.q("SELECT id,kind,status,spec,mode FROM meta_actions ORDER BY created DESC LIMIT 1", one=True)
    except Exception: r = None
    if not r:
        post(run["id"], "reviewer", "ads_review", {"none": True}); return {"skipped": "No ad launch in this workspace yet."}
    sp = _j(r["spec"]); fixes = []
    if "example.com" in (sp.get("link") or ""): fixes.append("Ads point at a placeholder link: publish a funnel first")
    if (sp.get("per_adset") or 0) < 5: fixes.append("Under £5/day per ad set can't exit learning")
    if len(sp.get("creatives") or []) < 3: fixes.append("Fewer than 3 creatives: test more angles")
    out = {"launch": sp.get("name"), "status": r["status"], "mode": r["mode"], "fixes": fixes}
    post(run["id"], "reviewer", "ads_review", out); return out

def tool_draft_job(run, step):
    p = _prof(run["username"]); role = board(run["id"], "role") or _role_from(run["goal"])
    jd = _web("draft_job", _user(run["username"]), role=role, company=(p.get("business_name") or "[your business]")[:80], queue_listing=False)
    keep = {k: jd.get(k) for k in ("title", "text", "rubric", "family")}
    post(run["id"], "recruiter", "job", keep)
    return {"title": keep["title"], "rubric_items": len(keep.get("rubric") or []), "posted": False}

def tool_find_candidates(run, step):
    job = board(run["id"], "job") or {}; n = board(run["id"], "candidate_count") or 8
    r = _web("find_candidates", _user(run["username"]), role=job.get("title") or board(run["id"], "role") or "assistant", limit=int(n))
    _bump(run["id"], browser_secs=float(r.get("_secs") or 0))
    rows = [{k: x.get(k) for k in ("name", "url", "source", "fit", "why")} for x in r.get("rows") or []]
    post(run["id"], "recruiter", "candidates", rows)
    return {"found": len(rows), "note": "Public profiles only. Nobody contacted."}

def tool_queue_listing(run, step):
    job = board(run["id"], "job") or {}
    items = [{"name": job.get("title") or "Job post", "body": job.get("text") or "", "platform": "job board"}] if job.get("text") else []
    return _queue_wait(run, step, items, "job post (you post it)")

def tool_openers(run, step):
    from . import outreach_loop
    drafts = []
    for p in board(run["id"], "prospects") or []:
        d = outreach_loop.draft_opener(p["name"], p.get("observation", ""))
        drafts.append({**p, "body": d["body"], "blocked": d["guard"]["blocked"]})
    post(run["id"], "copywriter", "openers", drafts)
    return {"drafts": len(drafts), "blocked": sum(d["blocked"] for d in drafts)}

def _queue_wait(run, step, items, kind):
    """Enqueue once (idempotent on the step), then wait until every item is decided or expires."""
    out = _j(step.get("output"), None) or {}
    if not out.get("queue"):
        qids = []
        for it in items:
            qids.append(db.enqueue(None, f"goal:{run['id']}", kind, it.get("platform") or "instagram", it["name"], kind, it["body"],
                                   meta={"goal_run": run["id"], "step": step["id"], "url": it.get("url"), "lead_id": it.get("lead_id")}, demo=bool(run.get("test"))))
        out = {"queue": qids, "queued_at": time.time()}
        if not qids: return {"queue": [], "note": "Nothing to put on approval."}
        db.audit("goal", "goal_queued", run["id"], f"{len(qids)} {kind} on approval")
    rows = [db.q("SELECT id,status,decided FROM queue WHERE id=?", (q,), one=True) for q in out["queue"]]
    pend = [r for r in rows if r and r["status"] in ("pending", "blocked_guardrail")]
    ttl = _j(run["budget"]).get("approval_ttl_h", 72) * 3600
    if pend and time.time() - out["queued_at"] < ttl: raise Wait(out, time.time() + 20)
    out["approved"] = [r["id"] for r in rows if r and r["status"] == "approved"]
    out["rejected"] = [r["id"] for r in rows if r and r["status"] == "rejected"]
    out["expired"] = [r["id"] for r in pend]
    return out

def tool_queue_openers(run, step):
    return _queue_wait(run, step, [d for d in board(run["id"], "openers") or [] if not d.get("blocked")], "Instagram DM (opener)")

def tool_followups(run, step):
    from . import outreach_loop
    prev = db.q("SELECT output FROM goal_steps WHERE run_id=? AND tool='queue_openers'", (run["id"],), one=True)
    appr = set((_j(prev and prev["output"]) or {}).get("approved") or [])
    if not appr: return {"skipped": "No openers were approved, so there's nobody to follow up."}
    out = _j(step.get("output"), None) or {}
    if not out.get("due"):
        out["due"] = time.time() + _j(run["budget"]).get("followup_after_h", 48) * 3600
        raise Wait(out, out["due"])
    if time.time() < out["due"]: raise Wait(out, out["due"])
    names = {r["recipient"] for r in db.q(f"SELECT recipient FROM queue WHERE id IN ({','.join('?' * len(appr))})", tuple(appr))}
    items = [{"name": n, "body": outreach_loop.draft_followup(n, day=3)["body"]} for n in sorted(names)]
    st = {**step, "output": json.dumps({k: v for k, v in out.items() if k in ("queue", "queued_at")})}
    try: res = _queue_wait(run, st, items, "Instagram DM (follow-up)")
    except Wait as w: raise Wait({**w.output, "due": out["due"]}, w.not_before)
    return {**res, "due": out["due"]}

def tool_report(run, step):
    b = board(run["id"]); steps = db.q("SELECT role,label,status,output,error FROM goal_steps WHERE run_id=? ORDER BY idx", (run["id"],))
    icp = b.get("icp") or {}
    lines = [f"# Goal report: {run['goal']}", "", f"Who: {icp.get('who', '-')}", ""]
    def _state(s):
        o = _j(s["output"]) or {}
        if s["status"] == "waiting_approval" and o.get("due") and not o.get("queue"):
            return "scheduled for " + time.strftime("%a %d %b %H:%M", time.localtime(o["due"])) + " (they'll land in your approval queue)"
        return {"waiting_approval": "waiting for your approval", "done": "done", "failed": "failed", "skipped": "skipped", "queued": "not started"}.get(s["status"], s["status"])
    lines += ["## What the team did"] + [f"- {ROLES.get(s['role'], s['role'])}: {s['label']} — {_state(s)}" + (f" ({(s['error'] or '')[:100]})" if s["error"] else "") for s in steps if s["label"] != step["label"]]
    if b.get("research_summary"):
        lines += ["", "## Summary", str(b["research_summary"])]
    if b.get("job"):
        jb = b["job"]; lines += ["", f"## Job post draft: {jb.get('title') or ''}", "(on your approval queue; you post it yourself)"]
        if jb.get("rubric"): lines += ["", "Scoring rubric:"] + [f"- {x if isinstance(x, str) else (x.get('criterion') or x.get('name') or json.dumps(x))}" for x in jb["rubric"][:8]]
    if b.get("candidates") is not None:
        lines += ["", "## Candidates (public profiles, nobody contacted)"] + ([f"- {c.get('name') or '-'} · {c.get('source') or ''} · {c.get('url') or ''}" + (f" — {c['why']}" if c.get("why") else "") for c in b["candidates"][:15]] or ["- None found this run."])
    if b.get("sources"):
        lines += ["", "## Sources"] + [f"- [{x['title'] or x['url']}]({x['url']})" for x in b["sources"][:10]]
    if b.get("prospects"):
        lines += ["", "## Prospects saved as leads (public info only, nobody contacted)"] + [f"- {p['name']} · {p.get('platform') or ''} · {p.get('url') or ''}" for p in b["prospects"]]
    fr = b.get("funnel_review") or {}
    if fr.get("fixes") is not None:
        lines += ["", f"## Funnel check: {fr.get('passed')}/{fr.get('of')}"] + [f"- Fix: {f}" for f in fr["fixes"]]
    ar = b.get("ads_review") or {}
    if ar.get("fixes"): lines += ["", "## Ads"] + [f"- Fix: {f}" for f in ar["fixes"]]
    q = [s for s in steps if s["role"] in ("setter", "followup")]
    for s in q:
        o = _j(s["output"]) or {}
        if o.get("queue"): lines += ["", f"## {s['label']}", f"{len(o['queue'])} on approval · {len(o.get('approved') or [])} approved · {len(o.get('rejected') or [])} declined · {len(o.get('expired') or [])} expired"]
    lines += ["", "_Nothing was sent or spent by the agent. Every outward message waited for your approval._"]
    rep = {"markdown": "\n".join(lines), "at": time.time()}
    db.x("UPDATE goal_runs SET report=? WHERE id=?", (json.dumps(rep), run["id"]))
    if run.get("thread_id"):
        try:
            from . import threads; threads.add_message(run["thread_id"], "assistant", rep["markdown"], meta={"goal_run": run["id"], "kind": "goal_report"})
        except Exception: traceback.print_exc()
    try:
        from . import notifications; notifications.add(run["username"], "Goal report ready", f"#/agent?t={run.get('thread_id') or ''}", kind="goal")
    except Exception: pass
    return {"chars": len(rep["markdown"])}

TOOLS = {"brief": tool_brief, "research": tool_research, "prospects": tool_prospects, "review_funnel": tool_review_funnel,
         "review_ads": tool_review_ads, "openers": tool_openers, "queue_openers": tool_queue_openers, "followups": tool_followups, "report": tool_report,
         "draft_job": tool_draft_job, "find_candidates": tool_find_candidates, "queue_listing": tool_queue_listing}

# ---------------- orchestrator ----------------
def _finish_if_done(rid):
    rows = db.q("SELECT status FROM goal_steps WHERE run_id=?", (rid,))
    st = {r["status"] for r in rows}; now = time.time()
    if st <= {"done", "skipped"}:
        db.x("UPDATE goal_runs SET status='done', updated=?, finished=? WHERE id=? AND status NOT IN ('cancelled')", (now, now, rid)); return "done"
    if "failed" in st and not (st & {"queued", "running", "waiting_approval"}):
        db.x("UPDATE goal_runs SET status='failed', updated=?, finished=? WHERE id=? AND status NOT IN ('cancelled')", (now, now, rid)); return "failed"
    wait = "waiting_approval" in st and "running" not in st and not [r for r in ready_steps(rid) if r["status"] == "queued"]
    db.x("UPDATE goal_runs SET status=?, updated=? WHERE id=? AND status IN ('queued','running','waiting_approval')", ("waiting_approval" if wait else "running", now, rid))
    return None

def _over_budget(run):
    b, u = _j(run["budget"]), _j(run["used"])
    if time.time() - run["created"] > b["max_secs"]: return "the run's time limit"
    if u.get("steps", 0) >= b["max_steps"]: return "the step limit"
    if u.get("browser_secs", 0) >= b["browser_secs"]: return "the browser-minutes budget"
    if u.get("active_secs", 0) >= b["active_secs"]: return "the working-time budget"
    return None

def _exec_step(rid, sid):
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    step = db.q("SELECT * FROM goal_steps WHERE id=?", (sid,), one=True)
    t0 = time.time()
    try:
        out = TOOLS[step["tool"]](run, step)
        db.x("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=?", (json.dumps(out, default=str), time.time(), sid))
    except Wait as w:
        db.x("UPDATE goal_steps SET status='waiting_approval', output=?, not_before=? WHERE id=?", (json.dumps(w.output, default=str), w.not_before, sid))
    except Exception as e:
        tries = (step["attempts"] or 0) + 1
        msg = f"{type(e).__name__}: {str(e)[:200]}"
        if tries < step["max_attempts"]:
            db.x("UPDATE goal_steps SET status='queued', attempts=?, error=?, not_before=? WHERE id=?", (tries, msg, time.time() + BACKOFF(tries), sid))
        else:
            db.x("UPDATE goal_steps SET status='failed', attempts=?, error=?, finished=? WHERE id=?", (tries, msg, time.time(), sid))
            # dependants can't run; the reporter still runs so the owner gets a report
            _skip_dependants(rid, sid)
    finally:
        _bump(rid, steps=1, active_secs=time.time() - t0)
        with _LOCK: _INFLIGHT.pop(sid, None)

def _skip_dependants(rid, sid):
    rows = db.q("SELECT id,tool,depends_on,status FROM goal_steps WHERE run_id=?", (rid,))
    dead = {sid}; changed = True
    while changed:
        changed = False
        for r in rows:
            if r["id"] in dead or r["tool"] == "report" or r["status"] not in ("queued",): continue
            if set(_j(r["depends_on"], [])) & dead:
                dead.add(r["id"]); changed = True
                db.x("UPDATE goal_steps SET status='skipped', error=? WHERE id=?", ("an earlier step failed", r["id"]))

def ready_steps(rid, now=None):
    now = now or time.time()
    rows = db.q("SELECT * FROM goal_steps WHERE run_id=? ORDER BY idx", (rid,))
    st = {r["id"]: r["status"] for r in rows}
    out = []
    for r in rows:
        if r["status"] not in ("queued", "waiting_approval") or (r["not_before"] or 0) > now: continue
        deps = _j(r["depends_on"], [])
        ok = all(st.get(d) in ("done", "skipped", "failed") for d in deps) if r["tool"] == "report" else all(st.get(d) == "done" for d in deps)
        if ok: out.append(r)
    return out

def step_run(rid, now=None, wait=True):
    """One orchestrator pass for a run: requeue stale steps, start every ready step up to the workspace cap (in parallel)."""
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    if not run or run["status"] not in ("queued", "running", "waiting_approval"): return 0
    why = _over_budget(run)
    if why:
        db.x("UPDATE goal_steps SET status='skipped', error=? WHERE run_id=? AND status IN ('queued','waiting_approval') AND tool!='report'", (f"stopped: {why}", rid))
    stale = time.time() - 600
    for r in db.q("SELECT id FROM goal_steps WHERE run_id=? AND status='running' AND COALESCE(heartbeat,0) < ?", (rid, stale)):
        with _LOCK:
            if r["id"] in _INFLIGHT: continue
        db.x("UPDATE goal_steps SET status='queued' WHERE id=?", (r["id"],))        # resumed after a restart
    with _LOCK: inflight_here = sum(1 for k in _INFLIGHT if k.startswith(rid))
    tenant_busy = db.q("SELECT COUNT(*) n FROM goal_steps WHERE status='running'", one=True)["n"]
    room = max(0, cap() - tenant_busy)
    futs = []
    for r in ready_steps(rid, now)[:room]:
        with _LOCK:
            if r["id"] in _INFLIGHT: continue
            _INFLIGHT[r["id"]] = time.time()
        db.x("UPDATE goal_steps SET status='running', started=COALESCE(started, ?), heartbeat=? WHERE id=?", (time.time(), time.time(), r["id"]))
        ctx = contextvars.copy_context()
        futs.append(_POOL.submit(ctx.run, _exec_step, rid, r["id"]))
    if wait:
        for f in futs: f.result()
    _finish_if_done(rid)
    return len(futs) + inflight_here

def drive(rid, max_passes=50):
    """Run a goal synchronously until it is finished or waiting on the owner / a timer (tests, the chat kick-off)."""
    for _ in range(max_passes):
        n = step_run(rid)
        r = db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"]
        if r not in ("queued", "running") or (n == 0 and not ready_steps(rid)): break
    return get(rid)

def tick(now=None):
    from . import agent_schedules
    n = 0
    for kind, c in agent_schedules._contexts():
        try:
            cm = db.use(c) if kind == "db" else __import__("operator_ai.tenancy", fromlist=["use"]).use(c)
            with cm:
                try: rows = db.q("SELECT id FROM goal_runs WHERE status IN ('queued','running','waiting_approval')")
                except Exception: continue
                for r in rows: n += step_run(r["id"], now, wait=False)
        except Exception: traceback.print_exc()
    return n

_started = False
def start_ticker(every=5):
    global _started
    if _started: return
    _started = True
    def loop():
        while True:
            time.sleep(every)
            try: tick()
            except Exception: traceback.print_exc()
    threading.Thread(target=loop, daemon=True, name="goal-runner").start()

# ---------------- chat: "get me 10 booked calls from gym owners on autopilot" ----------------
R_GOAL = re.compile(r"\b(?:on auto-?pilot|autopilot|swarm|team of agents|agent team|run my agency|goal run|start a goal)\b"
                    r"|\b(?:get|book|land|find) me \d{1,3} (?:more )?(?:booked |sales |discovery )?(?:calls|clients|appointments)\b"
                    r"|\b(?:keep (?:going|working)|work on (?:this|it|that)) (?:until|in the background|overnight)\b", re.I)
R_GOAL_STATUS = re.compile(r"\b(?:how(?:'s| is) (?:my|the) (?:goal|swarm|team|autopilot)|(?:goal|swarm|autopilot) (?:status|progress|board)|show (?:me )?(?:the )?team board)\b", re.I)
R_GOAL_CTRL = re.compile(r"\b(pause|resume|cancel|stop)\b[^.?!\n]{0,20}\b(?:goal|swarm|autopilot)\b", re.I)
NOT_ASK = re.compile(r"^\s*(?:how (?:do|to|can|should|would)|should i|what(?:'s| is| are)? (?:a |an |the )?(?:best|good|swarm|autopilot)|why|explain)\b", re.I)

def route(text, tid, user):
    t = (text or "").strip()
    if not t or len(t) > 600 or user.get("role") not in ("owner", "coach") or NOT_ASK.search(t): return None
    if R_GOAL_CTRL.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_status", "action": R_GOAL_CTRL.search(t).group(1).lower()}]}, "fast"
    if R_GOAL_STATUS.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_status"}]}, "fast"
    if R_GOAL.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_start"}]}, "fast"
    return None

def _card(turn, r): turn.emit({"t": "card", "kind": "goal", "run_id": r["id"], "goal": r["goal"], "status": r["status"], "team": r["team"], "progress": r["progress"]})

def kick(rid):
    """First pass right away (in this workspace's context); the ticker carries on from there."""
    ctx = contextvars.copy_context()
    threading.Thread(target=lambda: ctx.run(lambda: [step_run(rid) for _ in range(3)]), daemon=True, name="goal-kick").start()

def t_goal_start(turn, sid, c, user):
    turn.step(sid, label="Planning the goal and assembling the team", status="running", tool="goal_start")
    goal = re.sub(r"\b(?:on auto-?pilot|as a swarm|with a team of agents)\b", "", turn.user_text or "", flags=re.I).strip(" .") or turn.user_text
    try: r = start(user, goal, thread_id=turn.tid)
    except (PermissionError, OverflowError, ValueError) as e:
        turn.step(sid, label="Couldn't start the goal", status="blocked", tool="goal_start"); turn.say(str(e)); return {"tool": "goal_start", "final": True}
    kick(r["id"])
    roles = ", ".join(x["label"] for x in r["team"])
    turn.step(sid, label=f"Goal running with {len(r['team'])} agents", status="done", tool="goal_start", detail=roles)
    _card(turn, r)
    turn.say(f"On it. I've split this into {len(r['steps'])} steps across {len(r['team'])} agents ({roles}); they work in parallel where they can and "
             f"share notes on one board. Anything that would go out (DMs, follow-ups, booking asks) lands in your approval queue first, and nothing is sent or spent "
             f"without you. You'll get one report here when it's done. Say 'goal status' any time, or 'pause the goal'.")
    return {"tool": "goal_start", "run_id": r["id"], "final": True}

def t_goal_status(turn, sid, c, user):
    rows = list_runs(5)
    if not rows:
        turn.step(sid, label="No goal runs yet", status="done", tool="goal_status"); turn.say("No goal is running. Try: 'get me 10 booked calls from gym owners on autopilot'."); return {"tool": "goal_status", "final": True}
    act = c.get("action")
    r = next((x for x in rows if x["status"] in ACTIVE), rows[0])
    if act:
        try: control(r["id"], {"stop": "cancel"}.get(act, act), user)
        except (ValueError, PermissionError) as e: turn.say(str(e)); return {"tool": "goal_status", "final": True}
    g = get(r["id"])
    turn.step(sid, label=f"Goal: {g['status'].replace('_', ' ')}", status="done", tool="goal_status", detail=f"{g['progress']['done']}/{g['progress']['total']} steps")
    _card(turn, g)
    pend = sum(1 for a in g["approvals"] if a["status"] in ("pending", "blocked_guardrail"))
    turn.say(f"\"{g['goal']}\" is {g['status'].replace('_', ' ')}: {g['progress']['done']} of {g['progress']['total']} steps done." +
             (f" {pend} item{'s' if pend != 1 else ''} wait for your approval." if pend else ""))
    return {"tool": "goal_status", "final": True}

TOOLS_CHAT = {"goal_start": t_goal_start, "goal_status": t_goal_status}
