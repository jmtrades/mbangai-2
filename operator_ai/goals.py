"""Autonomous goal runner + swarm orchestrator (E + G, 31 Oct 2026).

A goal ("get me booked calls from gym owners", "research my market and report back", "review my marketing") becomes a RUN:
a plan of steps, each owned by a ROLE agent (strategist, researcher, prospector, reviewer, copywriter, setter, follow-up,
reporter), with depends_on edges. The orchestrator runs every READY step in parallel (DAG), bounded by a per-workspace
concurrency cap, and every role reads/writes one shared BLACKBOARD. State is checkpointed in the workspace's own database
after every step, so a run survives restarts (stale 'running' steps are re-queued) and can be paused, resumed or cancelled.

Hard rules: outward steps (DMs, follow-ups, booking asks) never send. They become items in the ONE approval queue (db.enqueue,
guardrail-checked) and the step waits in 'waiting_approval' until the owner decides; approved DMs go through the existing
outreach transport (practice/mock unless a live channel is connected). Nothing is spent. Budgets per run: wall time, steps,
browser seconds, AI tokens (rules-only when the workspace AI budget is 0). Everything is audited.

Durability (pkg38): every tool is classified in TOOL_META as pure (safe to retry: nothing outside this run changes) or
side-effecting (it creates records other people see: approval-queue items, leads, funnels, deliverables). A side-effecting
step takes an atomic CLAIM (INSERT OR IGNORE into goal_claims, key = sha256(run, step, plan hash, canonical args)) before it
runs. A later worker or a restarted process that finds the claim already taken never re-executes the tool: it RECONCILES
from the artifacts the first attempt left behind (queue rows carrying run_id/step_id, leads, board entries) and, when there
is neither an artifact nor a completion marker, marks the step 'unknown'. Unknown steps are never auto-replayed; the report
lists them and the owner resolves each one explicitly (control(rid, "resolve_unknown", user, step_id, "done"|"retry")).
Every step checks the run is still live right before its side effect, so cancel/pause stops it; cancelling a run expires its
pending approval items. Runs are bound to actor, tenant and plan hash; a tenant mismatch or an edited payload is refused.

Closed-loop goals (goal_engine.py, addendum 19) reuse this orchestrator: each persisted plan version runs as one run (kind 'engine',
goal_id set, start_planned) with ge_* tools. Those tools may raise Blocked (a genuine dependency / failed acceptance check: the branch
stops, independent steps continue, the run ends 'partial'), register a RECONCILER (read-back after a crash instead of 'unknown' when
the effect is observable) and are superseded (supersede) when a newer plan version takes over. tick() also runs goal_engine.tick()."""
from __future__ import annotations
from . import plurals as _pl
from . import member_context   # P9 #13: the one member-context contract
import contextvars, hashlib, json, re, threading, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from . import db
from .cliptext import preview as _preview

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS goal_runs(id TEXT PRIMARY KEY, username TEXT, goal TEXT, kind TEXT, status TEXT, thread_id INTEGER,
       budget TEXT, used TEXT, report TEXT, error TEXT, created REAL, updated REAL, finished REAL, test INTEGER DEFAULT 0,
       actor TEXT, tenant TEXT, plan_hash TEXT)""",
    """CREATE TABLE IF NOT EXISTS goal_steps(id TEXT PRIMARY KEY, run_id TEXT, idx INTEGER, role TEXT, tool TEXT, label TEXT, args TEXT,
       depends_on TEXT, status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3, not_before REAL DEFAULT 0,
       output TEXT, error TEXT, started REAL, finished REAL, heartbeat REAL, claim_key TEXT, plan_hash TEXT)""",
    """CREATE TABLE IF NOT EXISTS goal_board(id INTEGER PRIMARY KEY, run_id TEXT, role TEXT, key TEXT, value TEXT, ts REAL)""",
    """CREATE TABLE IF NOT EXISTS goal_claims(key TEXT PRIMARY KEY, run_id TEXT, step_id TEXT, tool TEXT, state TEXT, at REAL, updated REAL,
       owner TEXT, artifact TEXT)""",
    "CREATE TABLE IF NOT EXISTS goal_archive(id TEXT PRIMARY KEY, at REAL, by_user TEXT)",   # v6 P1-16: finished goals taken off the list; the record stays
    "CREATE INDEX IF NOT EXISTS goal_steps_run ON goal_steps(run_id, status)",
    "CREATE INDEX IF NOT EXISTS goal_claims_step ON goal_claims(step_id)",
]
# columns added after the first release (ALTER TABLE when an older workspace database lacks them)
MIGRATIONS = [("goal_runs", "actor", "TEXT"), ("goal_runs", "tenant", "TEXT"), ("goal_runs", "plan_hash", "TEXT"), ("goal_runs", "goal_id", "TEXT"),
              ("goal_steps", "claim_key", "TEXT"), ("goal_steps", "plan_hash", "TEXT")]

# pkg38: what each tool does to the world. side_effects=False -> pure computation/reads: any exception retries with backoff.
# side_effects=True -> it creates records (approval items, leads, funnels, deliverables): it runs under a claim and is never
# replayed blindly. idempotent=True -> the tool itself re-checks what it already made (so a re-entry after an exception is safe).
TOOL_META = {"brief": {"side_effects": False, "idempotent": True}, "research": {"side_effects": False, "idempotent": True},
             "review_funnel": {"side_effects": False, "idempotent": True}, "review_ads": {"side_effects": False, "idempotent": True},
             "openers": {"side_effects": False, "idempotent": True}, "draft_job": {"side_effects": False, "idempotent": True},
             "find_candidates": {"side_effects": False, "idempotent": True}, "draft_ads": {"side_effects": False, "idempotent": True},
             "report": {"side_effects": False, "idempotent": True},
             "prospects": {"side_effects": True, "idempotent": True},          # saves leads (checks for its own lead first)
             "build_funnel": {"side_effects": True, "idempotent": True},       # creates/publishes a site (re-uses the board's funnel)
             "queue_openers": {"side_effects": True, "idempotent": False},     # approval items
             "followups": {"side_effects": True, "idempotent": False},
             "queue_listing": {"side_effects": True, "idempotent": False},
             "queue_ads": {"side_effects": True, "idempotent": False},         # a meta_actions proposal
             "booking": {"side_effects": True, "idempotent": False},
             # roles/chat.py swarm members (deliverables / rendered images)
             "role_media_plan": {"side_effects": True, "idempotent": False}, "role_copy": {"side_effects": True, "idempotent": False},
             "role_ideas": {"side_effects": True, "idempotent": False}, "role_design": {"side_effects": True, "idempotent": False},
             "role_edit": {"side_effects": True, "idempotent": False}}
UNKNOWN_TOOL_META = {"side_effects": True, "idempotent": False}   # an unregistered plug-in tool is treated as side-effecting
# where a side-effecting tool leaves its artifact when it is not an approval item: board key -> reconciled as 'done'
ARTIFACT_BOARD = {"build_funnel": "funnel", "role_media_plan": "media_plan", "role_copy": "ad_copy", "role_ideas": "ideas", "role_design": "creatives"}
QUEUE_TOOLS = ("queue_openers", "followups", "queue_listing", "booking")   # artifact = approval-queue rows -> reconciled as waiting_approval
LIVE = ("queued", "running", "waiting_approval")   # run statuses in which a step may still act
# goal engine (operator_ai/goal_engine.py, addendum 19): each plan version runs as one goal run; its tools register here at import time.
# SETTLE_TOOLS run once every dependency has settled (done / skipped / failed / unknown / blocked), like the reporter.
SETTLE_TOOLS = {"report"}
# tool -> fn(run, step) -> output dict | None: how a side-effecting plug-in tool's earlier attempt is found after a crash/restart
# (read-only observation of what it left behind). None means "nothing found": the step becomes 'unknown' and is never replayed.
RECONCILERS: dict = {}

def tool_meta(tool): return TOOL_META.get(tool) or UNKNOWN_TOOL_META
ROLES = {"strategist": "Strategist", "researcher": "Researcher", "prospector": "Prospector", "reviewer": "Reviewer",
         "copywriter": "Copywriter", "setter": "Setter", "followup": "Follow-up", "reporter": "Reporter", "recruiter": "Recruiter", "builder": "Funnel builder", "media_buyer": "Media buyer"}
DEFAULT_BUDGET = {"max_secs": 3600 * 24 * 7, "active_secs": 900, "max_steps": 40, "browser_secs": 300, "ai_tokens": 0, "prospects": 10,
                  "followup_after_h": 48, "approval_ttl_h": 72, "reply_window_h": 120}
ACTIVE = ("queued", "running", "waiting_approval", "paused")
FINAL_RUN = ("done", "failed", "cancelled", "partial", "superseded")   # partial: a genuine dependency blocked a branch; superseded: a newer plan version took over
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="goal")
BACKOFF = lambda tries: min(300, 5 * 2 ** tries)
_INFLIGHT: dict[str, float] = {}

def _ev(rid, kind, summary, key, run=None, **kw):
    """Typed chat progress (operator_ai/task_events): emission only, never part of the run's logic; failures are swallowed."""
    try:
        from . import task_events as te
        r = run or db.q("SELECT id, goal, actor, username, goal_id FROM goal_runs WHERE id=?", (rid,), one=True) or {}
        return te.safe_emit(kind, task_id=f"goal:{r.get('goal_id') or rid}", member=r.get("actor") or r.get("username") or "owner", summary=summary, source="goal",
                            title=(r.get("goal") or "")[:120] or None, dedupe=f"goal:{rid}:{key}", **kw)
    except Exception: return None
_USED = threading.Lock()

def _bump(rid, **inc):
    with _USED:
        u = _j(db.q("SELECT used FROM goal_runs WHERE id=?", (rid,), one=True)["used"])
        for k, v in inc.items(): u[k] = round((u.get(k, 0) or 0) + v, 1)
        db.x("UPDATE goal_runs SET used=?, updated=? WHERE id=?", (json.dumps(u), time.time(), rid))        # step id -> start (this process)

def init():
    # Signup and a worker can initialise the same workspace simultaneously.
    # Reserve this database's writer before the column check, across processes.
    with closing(db.conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for statement in SCHEMA:
            conn.execute(statement)
        for table, col, typ in MIGRATIONS:
            if col not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")

def _ensure():
    try: db.q("SELECT claim_key, plan_hash FROM goal_steps LIMIT 1"); db.q("SELECT tenant, goal_id FROM goal_runs LIMIT 1"); db.q("SELECT 1 FROM goal_claims LIMIT 1")
    except Exception: init()

def _tenant_id():
    try:
        from . import tenancy; t = tenancy.current()
        return (t or {}).get("id") or None
    except Exception: return None

def plan_hash(steps):
    """Stable fingerprint of a plan: [(role, tool, label, deps)]. Stored on the run and on every step; part of every claim key."""
    return hashlib.sha256(json.dumps([[r, t, l, list(d)] for r, t, l, d in steps], sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]

def claim_key(run, step):
    """sha256(run id, step id, plan hash, canonical args). Attempt-independent: a retry of the same step has the same key; an
    edited payload (args) or a changed plan has a different one and is refused once a claim was taken."""
    args = json.dumps(_j(step.get("args")), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{run['id']}|{step['id']}|{step.get('plan_hash') or run.get('plan_hash') or ''}|{args}".encode()).hexdigest()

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

R_BUILD = re.compile(r"\b(?:build|built|make|made|create|set ?up|put together|design)\b[^.?!\n]{0,60}\b(?:funnel|vsl|landing page|sales page|opt-?in page|squeeze page|lead page)s?\b|\b(?:funnel|vsl|landing page|sales page)\b[^.?!\n]{0,40}\b(?:built|made|created|set up|live)\b", re.I)
R_LAUNCH = re.compile(r"\blaunch\b[^.?!\n]{0,40}\b(?:funnel|vsl|landing page)\b[^.?!\n]{0,40}\b(?:and|with|plus)\b[^.?!\n]{0,20}\bads?\b", re.I)

def classify(goal):
    g = goal or ""
    if R_LAUNCH.search(g): return "launch"
    if R_BUILD.search(g) and not R_REVIEW.search(g): return "build"   # build1: "get my funnel built" is a build, not prospecting
    if R_HIRE.search(g): return "hiring"
    if R_CLIENTS.search(g): return "clients"
    if R_REVIEW.search(g): return "review"
    if R_RESEARCH.search(g): return "research"
    return "clients"

def _icp_from(goal, prof):
    m = re.search(r"\b(?:from|among|for|with)\s+((?:[a-z][\w'-]*\s?){1,5}?)(?:\s+(?:in|on|who|that|this|next|by|and)\b|[.,!?]|$)", goal or "", re.I)
    who = (m.group(1).strip() if m else "") or prof.get("niche") or prof.get("audience") or prof.get("avatar") or prof.get("who") or ""   # t984u live: the profile's avatar ("gym owners") was ignored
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
    if kind == "launch":
        return [("strategist", "brief", "Pin down the offer, who it's for and the promise", []),
                ("builder", "build_funnel", "Build the VSL funnel (a draft; you publish it)", [0]),
                ("reviewer", "review_funnel", "Check the funnel against the checklist", [1]),
                ("media_buyer", "draft_ads", "Draft the Meta launch plan from your finished ad creatives", [1]),
                ("setter", "queue_ads", "Put the ad launch on approval (nothing launches or spends without you)", [3]),
                ("reporter", "report", "One report: the funnel, the fixes and the ad plan", [2, 4])]
    if kind == "build":   # build1: ends in real pages + a live preview + the download pack (zip, Word, PDF)
        return [("strategist", "brief", "Pin down the offer, who it's for and the promise", []),
                ("builder", "build_funnel", "Build the funnel and put it live on your link (download pack optional)", [0]),
                ("reviewer", "review_funnel", "Check the funnel against the checklist", [1]),
                ("reporter", "report", "One report: your live funnel, its link and the fixes", [2])]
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
            ("setter", "booking", "When a prospect replies, offer two calendar slots (on approval)", [5]),
            ("reporter", "report", "One consolidated report back to you", [1, 3, 5])]

# ---------------- AI planner (optional; rules planner is the fallback) ----------------
TOOL_DOCS = {"brief": "turn the goal into an ICP/role/offer brief (always first)", "research": "web research with sources",
             "prospects": "find public prospects and save them as leads", "review_funnel": "check the newest funnel", "review_ads": "check the newest ad launch",
             "openers": "write one opener per prospect (needs prospects)", "queue_openers": "put openers on approval (needs openers)",
             "followups": "follow up approved openers later, on approval (needs queue_openers)", "booking": "offer call slots to prospects who replied, on approval (needs queue_openers)",
             "draft_job": "draft a job post + rubric", "find_candidates": "find public candidate profiles (needs draft_job)", "queue_listing": "put the job post on approval (needs draft_job)",
             "build_funnel": "build a VSL funnel draft", "draft_ads": "draft a Meta launch plan from finished creatives", "queue_ads": "put the ad launch on approval (needs draft_ads)",
             "report": "one report (always last)"}
NEEDS = {"openers": "prospects", "queue_openers": "openers", "followups": "queue_openers", "booking": "queue_openers", "find_candidates": "draft_job",
         "queue_listing": "draft_job", "queue_ads": "draft_ads"}
AI_PLAN_SYS = ("You plan a small team of agents for a business owner's goal. Pick steps ONLY from the tool catalog. Each step: role (from the role list), "
               "tool, a short plain-English label, deps (indices of earlier steps). First step is 'brief', last is 'report'. At most 10 steps. "
               "Never add a step that sends, posts or spends: the approval tools only queue things for the owner. Reply as JSON {\"steps\": [...]}")

def _tok(x): return max(1, len(x if isinstance(x, str) else json.dumps(x, default=str)) // 4)

def validate_plan(steps):
    """AI output -> [(role, tool, label, deps)] or None. Unknown tools, forward deps, missing prerequisites: rejected."""
    if not isinstance(steps, list) or not 2 <= len(steps) <= 10: return None
    out, tools = [], []
    for i, st in enumerate(steps):
        if not isinstance(st, dict): return None
        tool, role = st.get("tool"), st.get("role")
        if tool not in TOOLS or tool in tools: return None
        if role not in ROLES: role = {"report": "reporter", "brief": "strategist"}.get(tool, "strategist")
        deps = st.get("deps") or []
        if not isinstance(deps, list) or any(not isinstance(d, int) or not 0 <= d < i for d in deps): return None
        need = NEEDS.get(tool)
        if need and (need not in tools or tools.index(need) not in _closure(out, deps)): return None
        label = re.sub(r"\s+", " ", str(st.get("label") or TOOL_DOCS.get(tool, tool)))[:90]
        out.append((role, tool, label, sorted(set(deps)))); tools.append(tool)
    if tools[0] != "brief" or tools[-1] != "report": return None
    return out

def _closure(plan_, deps):
    seen, todo = set(), list(deps)
    while todo:
        d = todo.pop()
        if d in seen: continue
        seen.add(d); todo += list(plan_[d][3])
    return seen

def plan_ai(goal, kind, budget):
    """Returns (steps|None, tokens_used, why). Only runs with a per-run AI token budget AND the workspace AI budget on."""
    cap_ = int((budget or {}).get("ai_tokens") or 0)
    if cap_ <= 0: return None, 0, "no AI tokens on this run"
    from . import llm
    if llm.budget_zero(): return None, 0, "workspace AI budget is 0"
    if not llm.available(): return None, 0, "AI unavailable"
    usr = json.dumps({"goal": goal, "kind_hint": kind, "roles": sorted(ROLES), "tools": TOOL_DOCS, "example": [{"role": r, "tool": t, "label": l, "deps": d} for r, t, l, d in plan(goal, kind)]})
    est = _tok(AI_PLAN_SYS) + _tok(usr)
    room = cap_ - est
    if room < 200: return None, 0, f"plan needs about {est + 200} tokens, run budget is {cap_}"
    try: res, _ = llm.chat(AI_PLAN_SYS, usr, json_mode=True, temperature=0.1, max_tokens=min(900, room))
    except Exception as e: return None, est, f"AI planner failed ({type(e).__name__})"
    used = est + _tok(res)
    steps = validate_plan((res or {}).get("steps") if isinstance(res, dict) else None)
    return steps, min(used, cap_), ("AI plan" if steps else "AI plan didn't validate")

# ---------------- runs ----------------
_plugged = False
def _plugins():
    """Plug-in members (roles-v1 role_*, growth classify/plan) register when agent is imported. The app always does that,
    but a bare process that only imports goals (a ticker, a QA script) may not have yet, so load them once here."""
    global _plugged
    if _plugged: return
    _plugged = True
    try:
        from . import agent as _agent, roles as _roles  # noqa: F401  (agent's import side effect registers every plug-in tool)
        _roles.register()
        from . import goal_engine as _ge  # noqa: F401  (registers the closed-loop goal engine's step tools)
    except Exception as e: print("goal plug-ins:", type(e).__name__, e)

def start(user, goal, thread_id=None, budget=None, test=False):
    _ensure(); _plugins()
    goal = re.sub(r"\s+", " ", goal or "").strip()[:500]
    if not goal: raise ValueError("Give me the goal in one sentence.")
    if user.get("role") not in ("owner", "coach"): raise PermissionError("Goal runs act for the whole workspace, so they're for the owner (or a coach).")
    act = db.q("SELECT COUNT(*) n FROM goal_runs WHERE status IN ('queued','running','waiting_approval') AND goal_id IS NULL", one=True)["n"]
    if act >= max_active_runs(): raise OverflowError(f"{act} goal runs are already active (cap {max_active_runs()}). Pause or cancel one first.")
    kind = classify(goal)
    b = {**DEFAULT_BUDGET, **{k: v for k, v in (budget or {}).items() if k in DEFAULT_BUDGET}}
    if not (budget or {}).get("ai_tokens"):
        from . import settings
        try: b["ai_tokens"] = max(0, int(settings.get("goal_ai_tokens", 0) or 0))
        except Exception: b["ai_tokens"] = 0
    steps_, ai_used, why = None, 0, "rules"
    try: steps_, ai_used, why = plan_ai(goal, kind, b)
    except Exception as e: why = f"AI planner error ({type(e).__name__})"
    planner = "ai" if steps_ else "rules"
    rid = "g_" + uuid.uuid4().hex[:10]; now = time.time()
    steps_ = steps_ or plan(goal, kind); ph = plan_hash(steps_); actor = user.get("username") or "owner"
    # the run and its steps are written together: the runner used to be able to find the run before its steps, and a run with no steps
    # looks finished, so it was marked done and never ran (PR 61)
    rows = [("INSERT INTO goal_runs(id,username,goal,kind,status,thread_id,budget,used,created,updated,test,actor,tenant,plan_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (rid, actor, goal, kind, "queued", thread_id, json.dumps(b), json.dumps({"steps": 0, "browser_secs": 0, "ai_tokens": ai_used, "active_secs": 0, "planner": planner, "planner_note": why}),
          now, now, int(bool(test)), actor, _tenant_id(), ph))]
    ids = []
    for i, (role, tool, label, deps) in enumerate(steps_):
        sid = f"{rid}_{i}"; ids.append(sid)
        rows.append(("INSERT INTO goal_steps(id,run_id,idx,role,tool,label,args,depends_on,status,plan_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (sid, rid, i, role, tool, label, "{}", json.dumps([ids[d] for d in deps]), "queued", ph)))
    db.xs(rows)
    db.audit(actor, "goal_started", rid, f"{kind} ({planner} plan): {goal[:200]}")
    _ev(rid, "action_started", f"Goal started: \"{_preview(goal, 140)}\" ({len(steps_)} steps planned)", "start", phase="preparing")
    if not test:   # LB-09 (F-12 + N10): the chat goal's measurable parts run as Autopilot jobs (shown on the Autopilot page)
        try:
            from . import operator_brain as _ob
            got = _ob.start_goal(actor, goal, source="chat", goal_id=rid)   # L-06 / L-31: only areas named to run, only jobs that can run now
            jids = [j["id"] for j in got["jobs"]]
            if jids: post(rid, "operator", "autopilot_jobs", jids)
            if got.get("needs"): post(rid, "operator", "autopilot_needs", got["needs"])
        except Exception as e: db.audit(actor, "autopilot_link_error", rid, type(e).__name__)
    return get(rid)

def start_planned(user, title, steps, *, goal_id, plan_hash_=None, budget=None, thread_id=None, args=None):
    """A run whose plan was made by the goal engine (a persisted, versioned plan). steps: [(role, tool, label, deps)] as plan();
    args: one dict per step (engine step id + plan version), part of every claim key. Nothing runs here: the orchestrator
    (step_run / tick) executes it with the same claims, unknown-outcome holds, pause/cancel and budgets as every other run."""
    _ensure(); _plugins()
    if (user or {}).get("role") not in ("owner", "coach"): raise PermissionError("Goal runs are for the owner (or a coach).")
    for _, tool, _, _ in steps:
        if tool not in TOOLS: raise ValueError(f"unknown goal tool {tool!r}")
    b = {**DEFAULT_BUDGET, **{k: v for k, v in (budget or {}).items() if k in DEFAULT_BUDGET}}
    rid = "g_" + uuid.uuid4().hex[:10]; now = time.time(); ph = plan_hash_ or plan_hash(steps); actor = user.get("username") or "owner"
    rows = [("INSERT INTO goal_runs(id,username,goal,kind,status,thread_id,budget,used,created,updated,test,actor,tenant,plan_hash,goal_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (rid, actor, re.sub(r"\s+", " ", title or "")[:500], "engine", "queued", thread_id, json.dumps(b),
          json.dumps({"steps": 0, "browser_secs": 0, "ai_tokens": 0, "active_secs": 0, "planner": "goal_engine", "planner_note": "versioned plan"}),
          now, now, 0, actor, _tenant_id(), ph, goal_id))]
    ids = []
    for i, (role, tool, label, deps) in enumerate(steps):
        sid = f"{rid}_{i}"; ids.append(sid)
        rows.append(("INSERT INTO goal_steps(id,run_id,idx,role,tool,label,args,depends_on,status,plan_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (sid, rid, i, role, tool, label, json.dumps((args or [{}] * len(steps))[i] or {}, sort_keys=True), json.dumps([ids[d] for d in deps]), "queued", ph)))
    db.xs(rows)   # together, as in start()
    db.audit(actor, "goal_started", rid, f"engine plan for goal {goal_id}: {(title or '')[:200]}")
    return get(rid)

def supersede(rid, by="goal_engine", why="a newer plan version replaced this one"):
    """A newer plan version took over: queued/waiting steps stop (never run), approval items this run created expire. Steps that
    already acted keep their results and claims (the goal engine carries their effects into the new version)."""
    _ensure(); now = time.time()
    n = db.xn("UPDATE goal_runs SET status='superseded', updated=?, finished=? WHERE id=? AND status IN ('queued','running','waiting_approval','paused')", (now, now, rid))
    if n:
        db.x("UPDATE goal_steps SET status='skipped', error=? WHERE run_id=? AND status IN ('queued','waiting_approval')", (f"superseded: {why}"[:200], rid))
        db.xn("UPDATE queue SET status='rejected', decided=?, decided_by=?, note='plan superseded' WHERE agent=? AND status IN ('pending','blocked_guardrail')", (now, by, f"goal:{rid}"))
        db.audit(by, "goal_superseded", rid, why[:200])
    return n == 1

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
    out["estimate"] = estimate(out)
    return out


def estimate(run):
    """MASTER_f630 LB-07 part 2 (F-08): what this run can cost, shown to the member before it charges anything. Only an explicit research
    goal opens a metered browser, for at most its browser budget (budget.browser_secs, whole minutes); every other goal uses plain search
    and lead search (0 credits). tool_research caps the browser hold at exactly these minutes, so a hold is never bigger than this."""
    if (run.get("kind") or "") != "research": return {"credits": 0, "browser_minutes": 0, "text": "No credits: plain web search and lead search only."}
    b = run.get("budget") if isinstance(run.get("budget"), dict) else _j(run.get("budget"), {}) or {}
    mins = max(1, int(-(-float(b.get("browser_secs") or DEFAULT_BUDGET["browser_secs"]) // 60)))
    try:
        from . import credits
        cr = float(credits.cost("browser_minute", mins) or 0) if credits._charged() else 0.0
    except Exception: cr = 0.0
    return {"credits": round(cr, 2), "browser_minutes": mins,
            "text": (f"Up to {cr:,.0f} credits: web research for at most {mins} minute{'s' if mins != 1 else ''}. Only the minutes used are "
                     "charged; the rest is given back.") if cr else "No credits for this workspace."}

def team(run):
    t = {}
    for s in run["steps"]:
        r = t.setdefault(s["role"], {"role": s["role"], "label": ROLES.get(s["role"], s["role"]), "steps": 0, "done": 0, "status": "idle", "now": ""})
        r["steps"] += 1; r["done"] += s["status"] in ("done", "skipped")
        if s["status"] in ("running", "waiting_approval", "failed", "unknown") or (s["status"] == "queued" and r["status"] == "idle"):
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
            for r in db.q("SELECT id,goal,kind,status,created,updated,finished,thread_id,username FROM goal_runs WHERE goal_id IS NULL AND id NOT IN (SELECT id FROM goal_archive) ORDER BY created DESC LIMIT ?", (limit,))]

def archive(gid, user):
    """Take a finished goal off the Goals list. Nothing is deleted: its record, drafts and history stay."""
    _ensure()
    db.x("INSERT OR REPLACE INTO goal_archive(id, at, by_user) VALUES(?,?,?)", (gid, time.time(), (user or {}).get("username") or "owner"))
    db.audit((user or {}).get("username") or "owner", "goal_archive", gid, "")

def control(rid, action, user, step_id=None, resolution=None):
    """pause / resume / cancel a run; resolve_unknown(step_id, 'done'|'retry') is the owner's explicit decision about a
    side-effecting step whose outcome the system could not establish (never taken automatically)."""
    _ensure()
    r = db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)
    if not r: raise KeyError(rid)
    if user.get("role") not in ("owner", "coach"): raise PermissionError("Only the owner or a coach can steer a goal run.")
    if action == "archive":
        if r["status"] in ACTIVE: raise ValueError("Cancel this goal first, then archive it.")
        archive(rid, user); return get(rid)
    now = time.time(); actor = user.get("username") or "owner"; detail = ""
    if action == "pause" and r["status"] in LIVE: db.x("UPDATE goal_runs SET status='paused', updated=? WHERE id=?", (now, rid))
    elif action == "resume" and r["status"] == "paused": db.x("UPDATE goal_runs SET status='running', updated=? WHERE id=?", (now, rid))
    elif action == "cancel" and r["status"] in ACTIVE:
        db.x("UPDATE goal_runs SET status='cancelled', updated=?, finished=? WHERE id=?", (now, now, rid))
        db.x("UPDATE goal_steps SET status='skipped', error=COALESCE(error,'run cancelled') WHERE run_id=? AND status IN ('queued','waiting_approval')", (rid,))
        # pkg38: approvals this run put in front of the owner are void now (nothing of a cancelled run may still be approved and sent)
        n = db.xn("UPDATE queue SET status='rejected', decided=?, decided_by=?, note='run cancelled' WHERE agent=? AND status IN ('pending','blocked_guardrail')", (now, actor, f"goal:{rid}"))
        detail = f"{_pl.n(n, 'approval item')} expired"
    elif action == "resolve_unknown":
        st = db.q("SELECT * FROM goal_steps WHERE id=? AND run_id=?", (step_id, rid), one=True)
        if not st or st["status"] != "unknown": raise ValueError("That step isn't waiting for a decision (only 'unknown' steps can be resolved).")
        if resolution == "done":
            out = {**(_j(st["output"], None) or {}), "resolved": "done", "resolved_by": actor, "resolved_at": now, "note": "owner confirmed the effect happened"}
            db.x("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=? AND status='unknown'", (json.dumps(out, default=str), now, step_id))
            db.x("UPDATE goal_claims SET state='done', updated=?, artifact=? WHERE step_id=?", (now, json.dumps(out, default=str), step_id))
        elif resolution == "retry":   # explicit human replay: the old claim is released, the step starts again from scratch
            db.x("DELETE FROM goal_claims WHERE step_id=?", (step_id,))
            db.x("UPDATE goal_steps SET status='queued', claim_key=NULL, error=NULL, not_before=0, output=NULL WHERE id=? AND status='unknown'", (step_id,))
        else: raise ValueError("Resolve an unknown step as 'done' or 'retry'.")
        # the interim report that listed this step is superseded: the reporter runs again once the rest has finished
        db.x("UPDATE goal_steps SET status='queued', output=NULL, finished=NULL, not_before=0 WHERE run_id=? AND tool='report' AND status='done'", (rid,))
        if r["status"] == "waiting_approval": db.x("UPDATE goal_runs SET status='running', updated=? WHERE id=?", (now, rid))
        detail = f"{step_id} -> {resolution}"
    else: raise ValueError(f"Can't {action} a run that is {r['status']}.")
    db.audit(actor, f"goal_{action}", rid, detail)
    if action == "cancel": _ev(rid, "canceled", "Goal run cancelled by " + actor + (f"; {detail}" if detail else "") + ". Nothing more runs.", f"cancel{int(now)}", actor=actor)
    elif action == "pause": _ev(rid, "blocker", f"Paused by {actor}. Nothing more runs until it's resumed.", f"pause{int(now)}", actor=actor)
    elif action == "resume": _ev(rid, "milestone", f"Resumed by {actor}.", f"resume{int(now)}", actor=actor)
    elif action == "resolve_unknown": _ev(rid, "retry_disposition", f"{actor} resolved an unknown step: {detail}.", f"resolve{int(now)}", actor=actor, phase="preparing")
    return get(rid)

STOPPED_BY_YOU = "Stopped by you. Nothing more runs for this goal, its pending steps are cancelled and nothing was charged."

def stop_runs(username, by=None, thread_id=None):
    """A-01 / F-14: STOP (or "stop everything") from the member: every live goal run of theirs (optionally only the one started in
    this chat) becomes 'stopped', pending steps are skipped and its approval cards are rejected, so nothing it queued can still be
    approved and sent. No model call and no charge. Returns the stopped run ids."""
    _ensure(); now = time.time(); by = by or username; out = []
    sql = "SELECT id FROM goal_runs WHERE username=? AND status IN ('queued','running','waiting_approval','paused')"
    args = (username,)
    if thread_id is not None: sql += " AND thread_id=?"; args += (thread_id,)
    for r in db.q(sql, args):
        rid = r["id"]
        if not db.xn("UPDATE goal_runs SET status='stopped', updated=?, finished=? WHERE id=? AND status IN ('queued','running','waiting_approval','paused')", (now, now, rid)): continue
        db.x("UPDATE goal_steps SET status='skipped', error=COALESCE(error,'stopped by you') WHERE run_id=? AND status IN ('queued','waiting_approval','running')", (rid,))
        n = db.xn("UPDATE queue SET status='rejected', decided=?, decided_by=?, note='stopped by you' WHERE agent=? AND status IN ('pending','blocked_guardrail')", (now, by, f"goal:{rid}"))
        db.audit(by, "goal_stop", rid, f"{_pl.n(n, 'approval item')} cancelled")
        _ev(rid, "canceled", STOPPED_BY_YOU, f"stop{int(now)}", actor=by)
        out.append(rid)
    return out

def post(rid, role, key, value):
    db.x("INSERT INTO goal_board(run_id,role,key,value,ts) VALUES(?,?,?,?,?)", (rid, role, key, json.dumps(value, default=str)[:20000], time.time()))
def board(rid, key=None):
    rows = db.q("SELECT key,value FROM goal_board WHERE run_id=? ORDER BY id", (rid,))
    d = {}
    for r in rows: d[r["key"]] = _j(r["value"], r["value"])
    return d.get(key) if key else d

# ---------------- role tools ----------------
DECISION_POLL_S = 180
def wake_after_decision():
    """S11 (sandbox wiring run): the owner just decided a card. A goal step that is only polling for that decision (its Wait asked to
    be looked at again within a couple of minutes) is due NOW, so the next run acts on the approval instead of ~60 s later. A step
    waiting on a real schedule (a reply window, an event time) has a later not_before and is left alone. Returns how many woke.
    A step the runner is looking at right now may have read the card before the decision, so it is marked: see _MISSED."""
    try:
        db.x("UPDATE goal_steps SET not_before=MIN(COALESCE(not_before,0),?) WHERE status='running'", (_MISSED,))
        return db.xn("UPDATE goal_steps SET not_before=0 WHERE status='waiting_approval' AND not_before>0 AND not_before<=?", (time.time() + DECISION_POLL_S,))
    except Exception: return 0

# A waiting step is 'running' for the moment the runner looks at it. A decision made then found no waiting step to wake, and the look, which
# had already read "undecided", put the step back to sleep for a minute. So the wake leaves a mark in not_before of a running step (starting
# a step clears it), and the write that puts the step back to waiting reads it in the same statement: marked means due again at once.
_MISSED, _MISSED_ANY = -1, -2   # a decision: only for a step polling for one / the plan's approval or an event: whatever the step waits for

def wake_run(rid, tool=None):
    """This run's plan was approved, or an event it waits for arrived: its waiting steps (only `tool`'s, when given) are due now."""
    w, a = (" AND tool=?", (tool,)) if tool else ("", ())
    db.x(f"UPDATE goal_steps SET not_before=? WHERE run_id=? AND status='running'{w}", (_MISSED_ANY, rid, *a))
    db.x(f"UPDATE goal_steps SET not_before=0 WHERE run_id=? AND status='waiting_approval'{w}", (rid, *a))

class Wait(Exception):
    def __init__(self, output, not_before=0): super().__init__("wait"); self.output, self.not_before = output, not_before

class Blocked(Exception):
    """A genuine dependency / prerequisite / verification failure: this step cannot meet its acceptance contract now. Raised before
    any side effect (or after a verified no-effect). The step becomes 'blocked' with its findings, steps that need it are skipped,
    independent steps carry on, and the run ends 'partial' (never 'done')."""
    def __init__(self, output, reason): super().__init__(reason); self.output, self.reason = output, reason

class Cancelled(Exception):
    """The run was cancelled/paused while this step was in flight; raised BEFORE any side effect, so nothing happened."""

def run_status(rid):
    r = db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)
    return (r or {}).get("status")

def effect_guard(run):
    """Call right before a side effect (enqueue, lead insert, build, proposal): re-reads the run and refuses when it is no
    longer live. The step then stops without having changed anything outside the run."""
    st = run_status(run["id"])
    if st not in LIVE: raise Cancelled(st or "missing")

def _artifact_meta(run, step):
    """Traceability fields every approval item of a goal step carries (owner sees which plan/step/actor asked for it)."""
    return {"goal_run": run["id"], "step": step["id"], "run_id": run["id"], "step_id": step["id"], "plan_hash": step.get("plan_hash") or run.get("plan_hash"),
            "actor": run.get("actor") or run.get("username"), "tenant": run.get("tenant")}

def _prof(username):
    try:
        return member_context.profile(username) or {}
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
    if (run.get("kind") or "") != "research":   # next-da246 F-08: a clients / booked-calls goal never opens a metered browser (no 420-credit hold); plain search
        return _research_search(run, step)
    try:
        from . import browser_meter
        with browser_meter.hold_cap(estimate(run)["browser_minutes"]):   # LB-07 part 2: the hold is never more than the estimate shown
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

PROSPECT_CONNECT = "Connect lead search (Connections > Lead search). Until then, add leads yourself on Leads > Add leads."   # same form as the other connect targets

def tool_prospects(run, step):
    from . import prospect_scan
    icp = board(run["id"], "icp") or {}
    n = icp.get("count") or _j(run["budget"]).get("prospects", 10)
    rows, gen, demo_rows = [], None, False
    from . import lead_search, tenancy as _tn
    api_on = lead_search.connected()
    if api_on:   # P1-12: the sanctioned search API comes first when it's connected, and then nothing is scraped (no headless Instagram)
        ls = lead_search.find(f"{icp.get('who', '')} {run['goal']}", n=int(n), user=_user(run["username"]), save=False)
        rows = [{"name": r.get("name") or r.get("handle"), "handle": r.get("handle"), "platform": r.get("platform"), "url": r.get("url"), "niche": icp.get("who"),
                 "followers": r.get("followers"), "offer": r.get("offer"), "_raw": r,
                 "fit": "; ".join(r.get("reasons") or []) if isinstance(r.get("reasons"), list) else (r.get("reasons") or "")} for r in ls.get("rows") or []]
        gen = "live search API" if rows else None
    elif _tn.is_client():   # MASTER_f630 LB-07 (F-08 / P2-15): never a metered browser for lead finding; one honest BLOCKED step, 0 credits
        post(run["id"], "prospector", "browser_note", lead_search.NOT_CONNECTED)
        raise Blocked({"found": 0, "blocked": True, "note": lead_search.NOT_CONNECTED, "reason": lead_search.NOT_CONNECTED, "connect": PROSPECT_CONNECT, "credits": 0}, lead_search.NOT_CONNECTED)
    if not rows and not api_on:   # G23: the DEMO snapshot never reaches a member workspace (owner: labelled DEMO rows only)
        if _tn.is_client():
            post(run["id"], "prospector", "browser_note", lead_search.NOT_CONNECTED)
            return {"found": 0, "snapshot": "not connected", "note": lead_search.NOT_CONNECTED}
        else: rows, gen = prospect_scan.match(f"{icp.get('who', '')} {run['goal']}", n); demo_rows = True   # owner only: the snapshot is DEMO, saved as demo rows
    saved, skipped, unchecked = [], 0, 0
    for r in rows:
        name = (r.get("name") or r.get("handle") or "")[:120]
        if not name: continue
        src = f"goal {run['id']} · {r.get('platform') or 'web'} public profile · {r.get('url', '')}"[:300]
        # CORRECTIONS_d108d5db NEW-06 (F-18): the same insert path as lead search: do-not-contact / erasure check first (fail-closed),
        # then the source / found_at / lawful-basis record. An erased or opted-out profile is never inserted, so it is never drafted either.
        raw = {**(r.get("_raw") or {}), **{k: r.get(k) for k in ("name", "handle", "platform", "url", "followers", "offer") if r.get(k) is not None}}
        raw["name"] = name
        if not raw.get("reasons") and r.get("fit"): raw["reasons"] = [r.get("fit")]
        lid, _new = lead_search._save_lead(raw, source=src, demo=bool(run.get("test")) or demo_rows, message=(r.get("fit") or ""),
                                           extra={k: r.get(k) for k in ("platform", "url", "niche", "followers", "offer")},
                                           before_insert=lambda: effect_guard(run))
        if lid is None:
            skipped += 1; unchecked += int(bool(raw.get("skipped")))
            continue
        saved.append({"lead_id": lid, "name": name, "platform": r.get("platform"), "url": r.get("url"), "niche": r.get("niche"),
                      "followers": r.get("followers"), "offer": (r.get("offer") or "")[:140], "observation": (r.get("fit") or "")[:160]})
    post(run["id"], "prospector", "prospects", saved)
    note = "Public business info only. Nobody contacted."
    if skipped - unchecked: note += f" {skipped - unchecked} left out: on your do-not-contact list."
    if unchecked: note += f" {unchecked} not added: I couldn't check the do-not-contact list just now."
    return {"found": len(saved), "snapshot": gen or "verified snapshot", "note": note}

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
    if not sp.get("link") or "example.com" in sp["link"]: fixes.append("The ads have no real page to send people to: publish a funnel first")
    if (sp.get("per_adset") or 0) < 5:
        from . import member_context as _mc
        fixes.append(f"Under {_mc.symbol(sp.get('currency')) or _mc.sym_for(run['username'], run.get('goal') if hasattr(run, 'get') else '')}5/day per ad set can't exit learning")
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
        st = db.q("SELECT status FROM leads WHERE id=?", (p.get("lead_id"),), one=True) if p.get("lead_id") else None
        if st and st["status"] in ("suggested", "do_not_contact"): continue   # JI-04: never an opener for a lead nobody approved yet
        d = outreach_loop.draft_opener(p["name"], p.get("observation", ""))
        from . import lead_search   # CORRECTIONS_d108d5db NEW-06: a goal opener carries the same opt-out line as a lead-search opener
        drafts.append({**p, "body": lead_search.with_opt_out(d["body"]) if d.get("body") else d.get("body"), "blocked": d["guard"]["blocked"]})
    post(run["id"], "copywriter", "openers", drafts)
    return {"drafts": len(drafts), "blocked": sum(d["blocked"] for d in drafts)}

def _queue_wait(run, step, items, kind):
    """Enqueue once (idempotent on the step), then wait until every item is decided or expires."""
    out = _j(step.get("output"), None) or {}
    if not out.get("queue"):
        qids = []
        if items: effect_guard(run)
        for it in items:
            qids.append(db.enqueue(None, f"goal:{run['id']}", kind, it.get("platform") or "instagram", it["name"], kind, it["body"],
                                   meta={**_artifact_meta(run, step), "url": it.get("url"), "lead_id": it.get("lead_id")}, demo=bool(run.get("test"))))
        qids = [q for q in qids if q]   # c87 E-15: a draft left empty by the claim check is not queued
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

def _topic(goal):
    m = re.search(r"\b(?:for|about|selling)\s+(.{3,80}?)(?:[.!?]|$)", goal or "", re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip(" ,") if m else ""

def tool_build_funnel(run, step):
    from . import sites
    prev = board(run["id"], "funnel")
    if prev and prev.get("slug"): return prev
    effect_guard(run)
    u = _user(run["username"]); p = _prof(run["username"]); topic = _topic(run["goal"]) or p.get("offer") or p.get("business_name") or "your offer"
    md = f"# {topic}\n\nGoal: {run['goal']}\n\nOffer: {p.get('offer') or topic}\nAudience: {p.get('audience') or p.get('niche') or ''}"
    from . import vslfunnel, webinarrun, paused_builds
    try: return _build_funnel_billed(run, u, p, topic, md, vslfunnel, webinarrun, sites)
    except paused_builds.BuildPaused as e:   # 0 credits: answers kept; it builds by itself after a top-up (one build, one charge)
        out = {"paused": True, "paused_id": e.row["id"], "need_credits": e.row["need_credits"], "note": e.row["message"]}
        post(run["id"], "builder", "funnel", out); return out

def _build_funnel_billed(run, u, p, topic, md, vslfunnel, webinarrun, sites):
    if re.search(r"\bwebinars?\b", run["goal"] or "", re.I) and not webinarrun.wants_hosting(run["goal"] or ""):   # A5: webinar pages as a private draft, no hosted hold
        s_ = sites.build("webinar", u, md, f"Webinar · {topic}"[:120], thread_id=run.get("thread_id"), ask=run["goal"])
        out = {"slug": s_["slug"], "title": s_["title"], "url": s_.get("url") or f"/s/{s_['slug']}/", "published": False, "kit": s_.get("kit"),
               "note": "Your webinar pages are ready as a private draft. " + webinarrun.HOST_LINE}
        post(run["id"], "builder", "funnel", out); return out
    if re.search(r"\bwebinars?\b", run["goal"] or "", re.I):   # webrun: a goal that asks for a hosted webinar gets the done-for-you webinar
        m = webinarrun.build_for(u, run["goal"], thread_id=run.get("thread_id")); st = webinarrun.state(m, u)
        out = {"slug": m["slug"], "title": st["title"], "url": st["preview"], "published": False, "kind": "webr", "qa": st["qa"]["score"],
               "note": f"Your webinar is built as a private preview for {st['event']['starts_label']}. Tap Approve & go live on its card; I run it from there."}
        post(run["id"], "builder", "funnel", out); return out
    if vslfunnel.INTENT.search(run["goal"] or ""):   # webrun: VSL funnel goals -> the done-for-you VSL funnel
        m = vslfunnel.build_for(u, run["goal"], thread_id=run.get("thread_id"), fallback_offer=p.get("offer") or topic); st = vslfunnel.state(m, u)
        out = {"slug": m["slug"], "title": m["title"], "url": f"/s/{m['slug']}/{m['pages'][0]}", "published": False, "kind": "vslf", "qa": (st.get("qa") or {}).get("score"),
               "note": "Your VSL funnel is built as a private preview. Tap Approve & go live on its card after the quality check."}
        post(run["id"], "builder", "funnel", out); return out
    s_ = sites.build("vsl", u, md, f"VSL funnel · {topic}"[:120], thread_id=run.get("thread_id"), ask=run["goal"])
    s_ = sites.go_live(s_, u, ask=run["goal"])   # S0 (14 Nov incident): a goal build stays a private draft unless the goal itself said "publish it"
    live = (s_.get("published") or {}).get("url")
    out = {"slug": s_["slug"], "title": s_["title"], "url": live or s_.get("url") or f"/s/{s_['slug']}/", "published": bool(live), "kit": s_.get("kit"),
           "note": ("Your funnel is live. Open it, test the form, and say 'change the headline to …' to edit it." if live else "Ready to open from the card. Say 'publish my funnel' to put it live.")}
    post(run["id"], "builder", "funnel", out)
    return out

def tool_draft_ads(run, step):
    from . import meta_ads, agent_meta
    u = _user(run["username"])
    try: crs = agent_meta.creative_inputs(run.get("thread_id"), u)
    except Exception: crs = []
    spec = meta_ads.build_spec(u, run["goal"], crs, _prof(run["username"])); summ = meta_ads.summary(spec)
    plan_ = {"mode": spec["mode"], "name": spec["name"], "summary": summ, "problems": spec["problems"], "creatives": len(spec["creatives"]), "link": spec.get("link")}
    post(run["id"], "media_buyer", "ads_plan", plan_)
    board_spec = {**spec, "creatives": [{k: v for k, v in c.items() if k != "thumb"} for c in spec["creatives"]]}
    post(run["id"], "media_buyer", "ads_spec", board_spec)
    return {k: plan_[k] for k in ("mode", "problems", "creatives")}

def tool_queue_ads(run, step):
    from . import meta_ads
    plan_ = board(run["id"], "ads_plan") or {}
    if plan_.get("problems"): return {"skipped": "Ad launch not queued: " + " ".join(plan_["problems"])[:300]}
    out = _j(step.get("output"), None) or {}
    if not out.get("action"):
        spec = board(run["id"], "ads_spec") or {}
        effect_guard(run)
        pub = meta_ads.propose("launch", spec, meta_ads.summary(spec), _user(run["username"]), run.get("thread_id"))
        out = {"action": pub["id"], "queued_at": time.time(), "mode": spec.get("mode")}
        db.audit("goal", "goal_ads_proposed", run["id"], f"meta action {pub['id']} on approval")
    r = db.q("SELECT status FROM meta_actions WHERE id=?", (out["action"],), one=True)
    st = (r or {}).get("status") or "awaiting"
    ttl = _j(run["budget"]).get("approval_ttl_h", 72) * 3600
    if st == "awaiting" and time.time() - out["queued_at"] < ttl: raise Wait(out, time.time() + 30)
    return {**out, "status": st}

# ---------------- booking after a reply ----------------
def _approved_targets(run):
    prev = db.q("SELECT output FROM goal_steps WHERE run_id=? AND tool='queue_openers'", (run["id"],), one=True)
    appr = (_j(prev and prev["output"]) or {}).get("approved") or []
    out = []
    for q in appr:
        r = db.q("SELECT id,recipient,meta FROM queue WHERE id=?", (q,), one=True)
        if r: out.append({"qid": r["id"], "name": r["recipient"], "lead_id": (_j(r["meta"]) or {}).get("lead_id")})
    return out

def replied(run):
    """Prospects (from approved openers) who replied: their lead marked replied, an inbound channel message from them, or the owner said so."""
    marked = set(board(run["id"], "replied") or [])
    out = []
    for t in _approved_targets(run):
        lead = db.q("SELECT status FROM leads WHERE id=?", (t["lead_id"],), one=True) if t["lead_id"] else None
        inbound = None
        try: inbound = db.q("SELECT id FROM channel_messages WHERE direction='in' AND external_user=? LIMIT 1", (t["name"],), one=True)
        except Exception: pass
        if (lead and (lead["status"] or "").lower() in ("replied", "booking_offered", "booked")) or inbound or t["name"] in marked or (t["lead_id"] and t["lead_id"] in marked):
            out.append(t)
    return out

def mark_replied(rid, who, user):
    """Owner: 'they replied'. who = lead id or name from this run's approved openers."""
    if (user or {}).get("role") not in ("owner", "coach"): raise PermissionError("Only the owner can mark replies.")
    r = db.q("SELECT id FROM goal_runs WHERE id=?", (rid,), one=True)
    if not r: raise KeyError(rid)
    t = next((x for x in _approved_targets({"id": rid}) if str(x["lead_id"]) == str(who) or x["name"] == who), None)
    if not t: raise ValueError("That prospect isn't one of this goal's approved openers.")
    cur = list(board(rid, "replied") or [])
    if t["name"] not in cur: post(rid, "setter", "replied", cur + [t["name"]])
    if t["lead_id"]: db.x("UPDATE leads SET status='replied' WHERE id=?", (t["lead_id"],))
    db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=? AND tool='booking'", (rid,))
    db.audit((user or {}).get("username") or "owner", "goal_reply_marked", rid, t["name"][:80])
    return t

def _slots():
    try:
        from . import calendar_port
        cal = calendar_port.for_tenant(); return [{"label": s.label, "start": s.start} for s in calendar_port.free_slots(n=2)], f"calendar:{cal.kind}"
    except Exception as e: return [], f"calendar unavailable ({type(e).__name__})"

def tool_booking(run, step):
    from . import outreach_loop
    if not _approved_targets(run): return {"skipped": "No openers were approved, so there's nobody to book."}
    out = _j(step.get("output"), None) or {}
    out.setdefault("until", time.time() + _j(run["budget"]).get("reply_window_h", 120) * 3600)
    out.setdefault("offered", {}); out.setdefault("queue", [])
    from . import tenancy
    brand = (_prof(run["username"]).get("business_name") or (tenancy.current() or {}).get("name") or "us")   # P9 #14: never "your programme"
    for t in replied(run):
        if t["name"] in out["offered"]: continue
        slots, src = _slots()
        bk = outreach_loop.draft_booking(brand, [s["label"] for s in slots] or None)
        if bk["guard"]["blocked"]: out["offered"][t["name"]] = {"blocked": True}; continue
        effect_guard(run)
        qid = db.enqueue(None, f"goal:{run['id']}", "Call booking (DM)", "instagram", t["name"], "Call booking (DM)", bk["body"],
                         meta={**_artifact_meta(run, step), "lead_id": t["lead_id"], "slots": slots or bk["slots"], "slots_source": src,
                               "prior_contact": True, "book_via": f"/api/mbang/goals/{run['id']}/book"}, demo=bool(run.get("test")))
        if not qid: out["offered"][t["name"]] = {"blocked": True, "note": db.NOT_QUEUED}; continue   # c87 E-15
        out["offered"][t["name"]] = {"qid": qid, "lead_id": t["lead_id"], "slots": slots or [{"label": x} for x in bk["slots"]], "slots_source": src}
        out["queue"].append(qid)
        if t["lead_id"]: db.x("UPDATE leads SET status='booking_offered' WHERE id=? AND status IN ('replied','new')", (t["lead_id"],))
        post(run["id"], "setter", "booking_offers", out["offered"])
        # the report may already have been written (it doesn't wait for replies): re-run it so it lists this booking offer
        db.x("UPDATE goal_steps SET status='queued', output=NULL, finished=NULL, not_before=0 WHERE run_id=? AND tool='report' AND status='done'", (run["id"],))
    pend = [q for q in out["queue"] if (db.q("SELECT status FROM queue WHERE id=?", (q,), one=True) or {}).get("status") in ("pending", "blocked_guardrail")]
    if time.time() < out["until"] or pend: raise Wait(out, time.time() + 60)
    return {**out, "replies": len(out["offered"])}

def book(rid, lead_or_name, email, start, user, minutes=30):
    """Owner picked the slot the prospect chose: propose the calendar invite. Gated: waits for the owner's one-tap approval (exec_hub)."""
    from . import exec_hub
    if (user or {}).get("role") != "owner": raise PermissionError("Only the owner can book calls.")
    g = get(rid)
    if not g: raise KeyError(rid)
    st = next((s for s in g["steps"] if s["tool"] == "booking"), None)
    offered = ((st or {}).get("output") or {}).get("offered") or {}
    name = next((n for n, o in offered.items() if str(o.get("lead_id")) == str(lead_or_name) or n == lead_or_name), None)
    if not name: raise ValueError("Offer them slots first: this prospect has no booking offer on this goal.")
    from .areas import booking as _BK   # binds the request to the calendar account + generation it is proposed on (refused at run time if either moved)
    exec_hub.load_areas()
    a = _BK.propose_book({"email": email, "start": start, "minutes": int(minutes or 30), "title": f"Call with {name}"[:80]}, user, g.get("thread_id"))
    post(rid, "setter", "booking_invites", (board(rid, "booking_invites") or []) + [{"name": name, "start": start, "action": a.get("id"), "status": a.get("status")}])
    db.audit(user.get("username") or "owner", "goal_book_proposed", rid, f"{name[:60]} {start}")
    return a

def tool_report(run, step):
    b = board(run["id"]); steps = db.q("SELECT role,label,status,output,error FROM goal_steps WHERE run_id=? ORDER BY idx", (run["id"],))
    icp = b.get("icp") or {}
    lines = [f"# Goal report: {run['goal']}", "", f"Who: {icp.get('who', '-')}", ""]
    def _state(s):
        o = _j(s["output"]) or {}
        if s["status"] == "waiting_approval" and o.get("due") and not o.get("queue"):
            return "scheduled for " + time.strftime("%a %d %b %H:%M", time.localtime(o["due"])) + " (they'll land in your approval queue)"
        return {"waiting_approval": "waiting for your approval", "done": "done", "failed": "failed", "skipped": "skipped", "queued": "not started",
                "unknown": "outcome unknown (needs your decision)"}.get(s["status"], s["status"])
    lines += ["## What the team did"] + [f"- {ROLES.get(s['role'], s['role'])}: {s['label']} — {_state(s)}" + (f" ({(s['error'] or '')[:100]})" if s["error"] else "") for s in steps if s["label"] != step["label"]]
    unk = [s for s in steps if s["status"] == "unknown"]
    if unk:
        lines += ["", "## Needs your decision: outcome unknown"] + [f"- {ROLES.get(s['role'], s['role'])}: {s['label']} — it started but never confirmed what it did ({(s['error'] or '')[:120]}). "
                  "Check your approval queue / leads for it, then resolve it as done or retry. It will not be re-run on its own." for s in unk]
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
    fn = b.get("funnel") or {}
    if fn.get("slug"): lines += ["", f"## Funnel (draft): {fn.get('title')}", f"{fn.get('url')} · {fn.get('note') or ''}"]
    ap = b.get("ads_plan") or {}
    if ap:
        sm = ap.get("summary") or {}
        lines += ["", f"## Ad launch plan ({'LIVE Meta account' if ap.get('mode') == 'live' else 'practice, simulated'})",
                  f"{_pl.n(ap.get('creatives'), 'creative')} · {sm.get('daily_txt', '-')} · {sm.get('days', '-')} days · most it can spend {sm.get('max_total_txt', '-')}"]
        lines += [f"- Needs: {x}" for x in ap.get("problems") or []] or ["- On your approval queue. Nothing launches or spends until you tap Approve."]
    bo = b.get("booking_offers") or {}
    if bo: lines += ["", "## Replies and booking offers"] + [f"- {n}: " + ("blocked by guardrails" if o.get("blocked") else "two slots offered, on approval (" + ", ".join(x.get("label", "") for x in o.get("slots") or []) + ")") for n, o in bo.items()]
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
         "draft_job": tool_draft_job, "find_candidates": tool_find_candidates, "queue_listing": tool_queue_listing,
         "build_funnel": tool_build_funnel, "draft_ads": tool_draft_ads, "queue_ads": tool_queue_ads, "booking": tool_booking}

# ---------------- orchestrator ----------------
def _finish_if_done(rid):
    rows = db.q("SELECT status, output FROM goal_steps WHERE run_id=?", (rid,))
    st = {"waiting_approval" if still_waiting(r) else r["status"] for r in rows}; now = time.time()
    if run_status(rid) == "stopped": return "stopped"   # t985u: a run the member stopped is final (it used to be relabelled done / partial / failed)
    if st <= {"done", "skipped", "blocked"} and "blocked" in st:
        db.x("UPDATE goal_runs SET status='partial', updated=?, finished=? WHERE id=? AND status NOT IN ('cancelled','superseded')", (now, now, rid))
        return "partial"
    if st <= {"done", "skipped"}:
        db.x("UPDATE goal_runs SET status='done', updated=?, finished=? WHERE id=? AND status NOT IN ('cancelled','superseded')", (now, now, rid))
        nd = sum(1 for r in rows if r["status"] == "done")
        _ev(rid, "outcome_verified", f"Goal run reached its end: {nd} of {len(rows)} steps produced results. Anything outward stays in your approval queue.",
            "end", evidence={"run": rid, "steps_done": nd, "steps": len(rows)}, final=True)
        return "done"
    if "failed" in st and not (st & {"queued", "running", "waiting_approval", "unknown"}):
        db.x("UPDATE goal_runs SET status='failed', updated=?, finished=? WHERE id=? AND status NOT IN ('cancelled','superseded')", (now, now, rid))
        _ev(rid, "failed", "Goal run stopped: a step failed and nothing else can run. The report lists what happened.", "failed")
        return "failed"
    # an 'unknown' step waits for the owner exactly like an approval does (nothing in the run can finish it on its own)
    wait = bool(st & {"waiting_approval", "unknown"}) and "running" not in st and not [r for r in ready_steps(rid) if r["status"] == "queued"]
    db.x("UPDATE goal_runs SET status=?, updated=? WHERE id=? AND status IN ('queued','running','waiting_approval')", ("waiting_approval" if wait else "running", now, rid))
    return None

def _over_budget(run):
    b, u = _j(run["budget"]), _j(run["used"])
    if time.time() - run["created"] > b["max_secs"]: return "the run's time limit"
    if u.get("steps", 0) >= b["max_steps"]: return "the step limit"
    if u.get("browser_secs", 0) >= b["browser_secs"]: return "the browser-minutes budget"
    if u.get("active_secs", 0) >= b["active_secs"]: return "the working-time budget"
    if b.get("ai_tokens", 0) and u.get("ai_tokens", 0) > b["ai_tokens"]: return "the AI token budget"
    return None

def _refuse(rid, sid, msg, actor="goal"):
    """A binding check failed (tenant, plan, payload): the step fails without running and its dependants are skipped."""
    db.x("UPDATE goal_steps SET status='failed', error=?, finished=? WHERE id=?", (msg, time.time(), sid))
    _skip_dependants(rid, sid)
    db.audit(actor, "goal_step_refused", rid, f"{sid}: {msg[:160]}")

def _claim_state(key, state, artifact=None):
    db.x("UPDATE goal_claims SET state=?, updated=?, artifact=COALESCE(?, artifact) WHERE key=?", (state, time.time(), json.dumps(artifact, default=str) if artifact is not None else None, key))

def _step_claim(sid):
    return db.q("SELECT * FROM goal_claims WHERE step_id=? ORDER BY at DESC LIMIT 1", (sid,), one=True)

def _queue_artifacts(rid, sid):
    """Approval-queue rows this step created (its meta carries run_id/step_id), oldest first."""
    out = []
    for r in db.q("SELECT id, recipient, meta, created, status FROM queue WHERE agent=? ORDER BY id", (f"goal:{rid}",)):
        m = _j(r["meta"])
        if m.get("step_id") == sid or m.get("step") == sid: out.append({**r, "meta": m})
    return out

def _artifacts(run, step):
    """What a side-effecting step left behind, or None when nothing can be found. Read-only."""
    rid, sid, tool = run["id"], step["id"], step["tool"]
    if tool in RECONCILERS:
        out = RECONCILERS[tool](run, step)
        return {"kind": "engine", "output": out} if out else None
    if tool in QUEUE_TOOLS or tool not in TOOL_META:
        rows = _queue_artifacts(rid, sid)
        if rows: return {"kind": "queue", "rows": rows}
    if tool == "prospects":
        leads = db.q("SELECT id, name, message, answers FROM leads WHERE source LIKE ? ORDER BY id", (f"goal {rid}%",))
        if leads: return {"kind": "leads", "rows": leads}
    if tool == "queue_ads":
        out = _j(step.get("output"), None) or {}
        if out.get("action") and db.q("SELECT id FROM meta_actions WHERE id=?", (out["action"],), one=True): return {"kind": "output", "output": out}
    key = ARTIFACT_BOARD.get(tool)
    if key is not None:
        val = board(rid, key)
        if val: return {"kind": "board", "key": key, "value": val}
    return None

def _recover_queue(run, step, out):
    """Continuation of a waiting step: fold in queue rows the previous pass created but died before recording."""
    rows = _queue_artifacts(run["id"], step["id"])
    if not rows: return out
    have = set(out.get("queue") or [])
    extra = [r for r in rows if r["id"] not in have]
    if not extra: return out
    out = dict(out); out["queue"] = list(out.get("queue") or []) + [r["id"] for r in extra]
    out.setdefault("queued_at", min(r["created"] or time.time() for r in rows))
    if "offered" in out:
        for r in extra:
            if r["recipient"] not in out["offered"]:
                out["offered"][r["recipient"]] = {"qid": r["id"], "lead_id": r["meta"].get("lead_id"), "slots": r["meta"].get("slots") or [], "slots_source": r["meta"].get("slots_source") or "recovered"}
    out["recovered"] = len(extra)
    return out

def _reconcile(rid, sid, run, step, claim):
    """A side-effecting step was claimed earlier but this pass did not take the claim (restart, second worker, stale heartbeat).
    Nothing is re-executed: the step is settled from what the first attempt left behind, or marked 'unknown'."""
    now = time.time()
    if claim and claim["state"] == "done":
        out = {**(_j(claim["artifact"], None) or {}), "reconciled": True}
        db.x("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=?", (json.dumps(out, default=str), now, sid))
        db.audit("goal", "goal_step_reconciled", rid, f"{sid}: completion marker found -> done"); return "done"
    art = _artifacts(run, step)
    if art is None:
        msg = "outcome unknown: the step took its claim but never recorded a result and left no artifact; not re-run (resolve it as done or retry)"
        db.x("UPDATE goal_steps SET status='unknown', error=?, not_before=0 WHERE id=?", (msg, sid))
        db.audit("goal", "goal_step_unknown", rid, f"{sid} ({step['tool']})")
        _ev(rid, "outcome_unknown", f"After a restart, step {step['idx'] + 1} ({step['label']}) shows it started but left no result; it is not re-run. Decide in the run.",
            f"{sid}:reconcile_unknown", run=run, action_id=sid, effect="unknown")
        return "unknown"
    prev = _j(step.get("output"), None) or {}
    if art["kind"] == "queue":   # the approval items exist: carry on waiting for the owner's decisions, never enqueue again
        out = _recover_queue(run, step, {**prev, "queue": list(prev.get("queue") or [])}); out["reconciled"] = True
        if step["tool"] == "booking": out.setdefault("offered", {}); out.setdefault("until", now + _j(run["budget"]).get("reply_window_h", 120) * 3600)
        db.x("UPDATE goal_steps SET status='waiting_approval', output=?, error=NULL, not_before=0 WHERE id=?", (json.dumps(out, default=str), sid))
        _claim_state(claim["key"], "waiting", out); st = "waiting_approval"
    elif art["kind"] == "leads":
        saved = [{"lead_id": l["id"], "name": l["name"], "observation": (l["message"] or "")[:160], **{k: (_j(l["answers"]) or {}).get(k) for k in ("platform", "url", "niche", "followers", "offer")}} for l in art["rows"]]
        if not board(rid, "prospects"): post(rid, "prospector", "prospects", saved)
        out = {"found": len(saved), "snapshot": "recovered from saved leads", "note": "Public business info only. Nobody contacted.", "reconciled": True}
        db.x("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=?", (json.dumps(out, default=str), now, sid))
        _claim_state(claim["key"], "done", out); st = "done"
    elif art["kind"] == "engine":   # the plug-in read back what the earlier attempt left; a 'waiting' output keeps waiting
        out = {**art["output"], "reconciled": True}
        st = "waiting_approval" if out.get("waiting") else "done"
        db.x("UPDATE goal_steps SET status=?, output=?, error=NULL, not_before=0, finished=? WHERE id=?", (st, json.dumps(out, default=str), now if st == "done" else None, sid))
        _claim_state(claim["key"], "done" if st == "done" else "waiting", out)
    elif art["kind"] == "output":
        out = {**art["output"], "reconciled": True}
        db.x("UPDATE goal_steps SET status='waiting_approval', output=?, error=NULL, not_before=0 WHERE id=?", (json.dumps(out, default=str), sid))
        _claim_state(claim["key"], "waiting", out); st = "waiting_approval"
    else:   # board
        out = {**(art["value"] if isinstance(art["value"], dict) else {art["key"]: art["value"]}), "reconciled": True}
        db.x("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=?", (json.dumps(out, default=str), now, sid))
        _claim_state(claim["key"], "done", out); st = "done"
    db.audit("goal", "goal_step_reconciled", rid, f"{sid}: {art['kind']} artifact found -> {st}")
    _ev(rid, "observation", f"After a restart, step {step['idx'] + 1} ({step['label']}) was settled from what it already made ({art['kind']}); it was not run again.",
        f"{sid}:reconciled", run=run, action_id=sid)
    return st

def _exec_step(rid, sid):
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    step = db.q("SELECT * FROM goal_steps WHERE id=?", (sid,), one=True)
    t0 = time.time(); meta = tool_meta(step["tool"]); key = None; fresh = False; used = 1
    if step["tool"] not in TOOLS: _plugins()
    try:
        # ---- binding: the run belongs to one tenant and one plan; the payload is the one that was claimed
        tid = _tenant_id()
        if (run.get("tenant") or None) != tid:
            _refuse(rid, sid, f"tenant mismatch: run belongs to {run.get('tenant') or 'the legacy workspace'}, executing as {tid or 'the legacy workspace'}"); return
        if run.get("plan_hash") and step.get("plan_hash") and run["plan_hash"] != step["plan_hash"]:
            _refuse(rid, sid, "plan changed: the step's plan hash differs from the run's"); return
        if meta["side_effects"]:
            key = claim_key(run, step)
            if step.get("claim_key") and step["claim_key"] != key:
                _refuse(rid, sid, "payload changed after claim: the step's arguments differ from the ones it was claimed with"); return
            fresh = db.xn("INSERT OR IGNORE INTO goal_claims(key,run_id,step_id,tool,state,at,updated,owner,artifact) VALUES(?,?,?,?,'claimed',?,?,?,NULL)",
                          (key, rid, sid, step["tool"], t0, t0, f"{run.get('actor') or run['username']}@{threading.get_ident()}")) == 1
            if fresh: db.x("UPDATE goal_steps SET claim_key=? WHERE id=?", (key, sid))
            else:
                claim = db.q("SELECT * FROM goal_claims WHERE key=?", (key,), one=True)
                if not claim or claim["state"] not in ("waiting", "retrying"):   # started elsewhere and never settled: never replay
                    _reconcile(rid, sid, run, step, claim); return
                if claim["state"] == "waiting":   # continuation of a waiting step: make sure nothing it made is forgotten
                    out0 = _recover_queue(run, step, _j(step.get("output"), None) or {})
                    if out0.get("recovered"): step = {**step, "output": json.dumps(out0, default=str)}
        effect_guard(run)   # cancelled or paused meanwhile: stop before doing anything
        out = TOOLS[step["tool"]](run, step)
        if not db.xn("UPDATE goal_steps SET status='done', output=?, error=NULL, finished=? WHERE id=? AND status!='skipped'", (json.dumps(out, default=str), time.time(), sid)):
            # t985u: the run was stopped while this step was working. It stays stopped (it used to flip back to "done"); what it made is kept.
            db.x("UPDATE goal_steps SET output=?, finished=? WHERE id=?", (json.dumps(out, default=str), time.time(), sid))
            if key: _claim_state(key, "done", out)
            _ev(rid, "observation", f"Step {step['idx'] + 1} ({step['label']}) was already working when the run was stopped. What it made is kept; nothing else will run.",
                f"{sid}:after-stop", run=run, action_id=sid)
            return
        if key: _claim_state(key, "done", out)
        _ev(rid, "milestone", (f"Step {step['idx'] + 1} ({step['label']}): drafts are in your approval queue; nothing goes out until you approve."
                               if step["tool"] in QUEUE_TOOLS else f"Step {step['idx'] + 1} ({step['label']}) produced its result."), f"{sid}:ok", run=run, action_id=sid)
    except Cancelled as c:
        if fresh: db.x("DELETE FROM goal_claims WHERE key=?", (key,))   # nothing happened under this claim
        if str(c) == "paused": db.x("UPDATE goal_steps SET status='queued', not_before=0 WHERE id=?", (sid,))
        else: db.x("UPDATE goal_steps SET status='skipped', error='run cancelled' WHERE id=?", (sid,))
    except Blocked as b:
        if fresh: db.x("DELETE FROM goal_claims WHERE key=?", (key,))   # blocked before acting: nothing happened under this claim
        db.x("UPDATE goal_steps SET status='blocked', output=?, error=?, finished=? WHERE id=?", (json.dumps(b.output, default=str), str(b.reason)[:300], time.time(), sid))
        _skip_dependants(rid, sid, f"waiting on a blocked step ({str(b.reason)[:120]})")
    except Wait as w:
        if step.get("output"): used = 0   # it was waiting (nothing else leaves an output on a step that runs again) and still is: a look, not a step
        db.x("UPDATE goal_steps SET status='waiting_approval', output=?, not_before=CASE WHEN not_before<=? OR (not_before<=? AND ?<=?) THEN 0 ELSE ? END WHERE id=?",
             (json.dumps(w.output, default=str), _MISSED_ANY, _MISSED, w.not_before, time.time() + DECISION_POLL_S, w.not_before, sid))
        if key: _claim_state(key, "waiting", w.output)
        _ev(rid, "approval_requested", f"Waiting for your decision on step {step['idx'] + 1} ({step['label']}) in the approval queue.", f"{sid}:wait", run=run, action_id=sid)
    except Exception as e:
        tries = (step["attempts"] or 0) + 1
        msg = f"{type(e).__name__}: {str(e)[:200]}"
        if meta["side_effects"] and not meta["idempotent"]:
            # it may or may not have acted before failing: the honest state is unknown, and only the owner may replay it
            db.x("UPDATE goal_steps SET status='unknown', attempts=?, error=?, not_before=0 WHERE id=?", (tries, f"outcome unknown after an error ({msg}); not re-run (resolve it as done or retry)", sid))
            db.audit("goal", "goal_step_unknown", rid, f"{sid} ({step['tool']}): {msg[:120]}")
            _ev(rid, "outcome_unknown", f"Step {step['idx'] + 1} ({step['label']}) hit an error after it may have acted; whether it went through is unknown. It is not re-run; decide in the run.",
                f"{sid}:unknown{tries}", run=run, action_id=sid, effect="unknown")
        elif tries < step["max_attempts"]:
            if key: _claim_state(key, "retrying")
            db.x("UPDATE goal_steps SET status='queued', attempts=?, error=?, not_before=? WHERE id=?", (tries, msg, time.time() + BACKOFF(tries), sid))
            _ev(rid, "retry_disposition", f"Step {step['idx'] + 1} ({step['label']}) hit an error ({type(e).__name__}); it is safe to repeat, so it retries in {BACKOFF(tries)}s (attempt {tries + 1} of {step['max_attempts']}).",
                f"{sid}:retry{tries}", run=run, action_id=sid)
        else:
            db.x("UPDATE goal_steps SET status='failed', attempts=?, error=?, finished=? WHERE id=?", (tries, msg, time.time(), sid))
            _ev(rid, "blocker", f"Step {step['idx'] + 1} ({step['label']}) failed after {tries} attempts ({type(e).__name__}); the steps that need it are skipped.", f"{sid}:fail", run=run, action_id=sid)
            # dependants can't run; the reporter still runs so the owner gets a report
            _skip_dependants(rid, sid)
    finally:
        # looking again at a waiting step every minute used to count: a goal with 80 steps was stopped by "the step limit" after 25 minutes
        # of waiting for an approval that is allowed 72 hours. How long a goal may wait is limited by its time limit, not by its steps.
        _bump(rid, steps=used, active_secs=time.time() - t0)
        with _LOCK: _INFLIGHT.pop(sid, None)
        with _MOVED: _MOVED.notify_all()

def _skip_dependants(rid, sid, why="an earlier step failed"):
    rows = db.q("SELECT id,tool,depends_on,status FROM goal_steps WHERE run_id=?", (rid,))
    dead = {sid}; changed = True
    while changed:
        changed = False
        for r in rows:
            if r["id"] in dead or r["tool"] in SETTLE_TOOLS or r["status"] not in ("queued",): continue
            if set(_j(r["depends_on"], [])) & dead:
                dead.add(r["id"]); changed = True
                db.x("UPDATE goal_steps SET status='skipped', error=? WHERE id=?", (why, r["id"]))

_MOVED = threading.Condition()   # told whenever a step this process ran has finished

def _live(rows): return [r for r in rows if r["status"] == "running" and time.time() - (r["heartbeat"] or 0) < 600]

def wait_idle(rid, until):
    """Wait until no worker is running a step of this run. False when one still is at `until` (time.monotonic) or the app is stopping.
    A step another thread has just taken (in _INFLIGHT) but not yet written as 'running' counts too: the table alone still says 'queued'."""
    from . import shutdown
    def taken():
        with _LOCK: return any(k.startswith(rid + "_") for k in _INFLIGHT)
    while taken() or _live(db.q("SELECT status, heartbeat FROM goal_steps WHERE run_id=?", (rid,))):
        if time.monotonic() >= until or shutdown.requested(): return False
        with _MOVED: _MOVED.wait(0.05)   # the step may belong to another process, so look again even when nothing was announced
    return True

def moving(rid, now=None):
    """True when a step is running or could start. One read, so a step can't slip between "not ready any more" and "not running yet"."""
    rows = db.q("SELECT * FROM goal_steps WHERE run_id=? ORDER BY idx", (rid,))
    return bool(_live(rows) or ready_steps(rid, now, rows))

def still_waiting(step):
    """The ticker looks at a waiting step again every minute or so, and it is 'running' for that moment. While its card is undecided it is
    still waiting on a person, and is shown that way."""
    if step["status"] != "running": return False
    ids = (_j(step.get("output"), None) or {}).get("queue")
    ids = [i for i in ids if isinstance(i, int)] if isinstance(ids, list) else []
    return bool(ids and db.q(f"SELECT 1 FROM queue WHERE status IN ('pending','blocked_guardrail') AND id IN ({','.join('?' * len(ids))}) LIMIT 1", tuple(ids), one=True))

def ready_steps(rid, now=None, rows=None):
    now = now or time.time()
    if rows is None: rows = db.q("SELECT * FROM goal_steps WHERE run_id=? ORDER BY idx", (rid,))
    st = {r["id"]: r["status"] for r in rows}
    # a queued step whose ancestry holds an 'unknown' step can't move until the owner resolves it: for the report it counts
    # as settled, so the owner gets an interim report that lists what needs their decision (the report re-runs after resolution)
    held = {}
    for r in rows:
        deps = _j(r["depends_on"], [])
        held[r["id"]] = r["status"] == "unknown" or (r["status"] == "queued" and any(held.get(d) for d in deps))
    out = []
    for r in rows:
        if r["status"] not in ("queued", "waiting_approval") or (r["not_before"] or 0) > now: continue
        deps = _j(r["depends_on"], [])
        ok = all(st.get(d) in ("done", "skipped", "failed", "unknown", "blocked") or held.get(d) for d in deps) if r["tool"] in SETTLE_TOOLS else all(st.get(d) == "done" for d in deps)
        if ok: out.append(r)
    return out

def step_run(rid, now=None, wait=True):
    """One orchestrator pass for a run: requeue stale steps, start every ready step up to the workspace cap (in parallel)."""
    _ensure()
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    if not run or run["status"] not in LIVE: return 0
    why = _over_budget(run)
    if why:
        db.x("UPDATE goal_steps SET status='skipped', error=? WHERE run_id=? AND status IN ('queued','waiting_approval') AND tool!='report'", (f"stopped: {why}", rid))
    stale = time.time() - 600
    for r in db.q("SELECT * FROM goal_steps WHERE run_id=? AND status='running' AND COALESCE(heartbeat,0) < ?", (rid, stale)):
        with _LOCK:
            if r["id"] in _INFLIGHT: continue        # genuinely running in this process (just slow)
        if tool_meta(r["tool"])["side_effects"]:
            cl = _step_claim(r["id"])
            if cl and cl["state"] not in ("waiting", "retrying"):   # it had started acting: never a second execution
                _reconcile(rid, r["id"], run, r, cl); continue
            if cl and cl["state"] == "waiting":   # it was continuing a wait (its items exist): back to waiting, not to a fresh start
                db.xn("UPDATE goal_steps SET status='waiting_approval', not_before=0 WHERE id=? AND status='running'", (r["id"],)); continue
        db.xn("UPDATE goal_steps SET status='queued' WHERE id=? AND status='running'", (r["id"],))   # pure, or never got to act: resume after the restart
    with _LOCK: inflight_here = sum(1 for k in _INFLIGHT if k.startswith(rid))
    tenant_busy = db.q("SELECT COUNT(*) n FROM goal_steps WHERE status='running'", one=True)["n"]
    room = max(0, cap() - tenant_busy)
    futs = []
    for r in ready_steps(rid, now)[:room]:
        with _LOCK:
            if r["id"] in _INFLIGHT: continue
            _INFLIGHT[r["id"]] = time.time()
        handed = False
        try:
            # the start transition is atomic: of several workers/threads passing at once, exactly one gets to run this step
            if db.xn("UPDATE goal_steps SET status='running', not_before=0, started=COALESCE(started, ?), heartbeat=? WHERE id=? AND status IN ('queued','waiting_approval')", (time.time(), time.time(), r["id"])) != 1: continue
            ctx = contextvars.copy_context()
            futs.append(_POOL.submit(ctx.run, _exec_step, rid, r["id"])); handed = True
        finally:
            if not handed:   # taken by another worker, or the write failed: let go of it, or this process would never start it again
                with _LOCK: _INFLIGHT.pop(r["id"], None)
                with _MOVED: _MOVED.notify_all()
    if futs or inflight_here:
        try:
            from . import task_events as te
            te.heartbeat(task_id=f"goal:{rid}", member=run.get("actor") or run.get("username") or "owner", source="goal")
        except Exception: pass
    if wait:
        for f in futs: f.result()
    _finish_if_done(rid)
    return len(futs) + inflight_here

def drive(rid, max_passes=50):
    """Run a goal synchronously until it is finished or waiting on the owner / a timer (tests, the chat kick-off)."""
    until = time.monotonic() + 30
    for _ in range(max_passes):
        n = step_run(rid)
        if not wait_idle(rid, until): break
        if run_status(rid) in ("queued", "running"): _finish_if_done(rid)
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
                try:
                    from . import goal_engine
                    goal_engine.tick(now)   # closed-loop goals: expiry, approval expiry, due checks (never replays an effect)
                except Exception: traceback.print_exc()
                try:
                    from . import operator_brain
                    operator_brain.tick_due(now)   # addendum c87a9f85 OB-1: every operator job's own measure -> decide -> act loop
                except Exception: traceback.print_exc()
                try: rows = db.q("SELECT id FROM goal_runs WHERE status IN ('queued','running','waiting_approval')")
                except Exception: continue
                for r in rows:
                    try: n += step_run(r["id"], now, wait=False)
                    except Exception: traceback.print_exc()   # hardening2: one bad run can't stop the others
        except Exception: traceback.print_exc()
    return n

_started = False
def start_ticker(every=5):
    global _started
    if _started and any(t.name == "goal-runner" and t.is_alive() for t in threading.enumerate()): return
    _started = True
    from . import shutdown
    def loop():
        global _started
        try:
            while not shutdown.wait(every):   # ends when the app shuts down (operator_ai/shutdown.py); a later startup starts it again
                try: tick()
                except Exception: traceback.print_exc()
        finally: _started = False
    threading.Thread(target=loop, daemon=True, name="goal-runner").start()

# ---------------- chat: "get me 10 booked calls from gym owners on autopilot" ----------------
R_GOAL = re.compile(r"\b(?:on auto-?pilot|autopilot|swarm|team of agents|agent team|run my agency|goal run|start a goal|goal runner|set (?:me )?(?:up )?(?:a|this as a|it as a) goal|run (?:this|it) as a goal)\b"
                    r"|\b(?:get|book|land|find) me \d{1,3} (?:more )?(?:booked |sales |discovery )?(?:calls|clients|appointments)\b"
                    r"|\b(?:keep (?:going|working)|work on (?:this|it|that)) (?:until|in the background|overnight)\b", re.I)
R_GOAL_STATUS = re.compile(r"\b(?:how(?:'s| is) (?:my|the) (?:goal|swarm|team|autopilot)|(?:goal|swarm|autopilot) (?:status|progress|board)|show (?:me )?(?:the )?team board)\b", re.I)
R_GOAL_CTRL = re.compile(r"\b(pause|resume|cancel|stop)\b[^.?!\n]{0,20}\b(?:goal|swarm|autopilot)\b", re.I)
NOT_ASK = re.compile(r"^\s*(?:how (?:do|to|can|should|would)|should i|what(?:'s| is| are)? (?:a |an |the )?(?:best|good|swarm|autopilot)|why|explain)\b", re.I)

R_CHAT_GOAL = re.compile(
    r"^\s*(?:please\s+|can you\s+|could you\s+|i (?:want|need) you to\s+)?(?:hire|recruit)\s+(?:me\s+)?(?:an?|some|\d{1,2})\s+\w"
    r"|\bhelp me (?:hire|recruit)\b"
    r"|\bfind (?:me )?\d{1,3}\s+(?:[\w'-]+\s+){0,5}?(?:prospects|leads)\b[^.?!\n]{0,80}\b(?:draft|write)\b[^.?!\n]{0,30}\b(?:openers?|dms?|messages|intros?|outreach)\b"
    r"|" + R_LAUNCH.pattern, re.I)

def route_chat(text, tid, user):
    """Plain-chat phrasings that are really multi-agent goals ('hire me a VA', 'find me 10 prospects and draft openers',
    'launch a VSL funnel and ads for X'). Checked before the single-shot web tools."""
    t = (text or "").strip()
    if not t or len(t) > 600 or user.get("role") not in ("owner", "coach") or NOT_ASK.search(t) or NOT_DO.search(t): return None
    if R_CHAT_GOAL.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_start"}]}, "fast"
    return None
NOT_DO = re.compile(r"\b(?:don'?t|do not|never|without)\s+(?:hire|recruit|launch|find|draft)\b", re.I)

def route(text, tid, user):
    rc = route_chat(text, tid, user)
    if rc: return rc
    t = (text or "").strip()
    if not t or len(t) > 600 or user.get("role") not in ("owner", "coach") or NOT_ASK.search(t): return None
    if R_GOAL_CTRL.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_status", "action": R_GOAL_CTRL.search(t).group(1).lower()}]}, "fast"
    if R_GOAL_STATUS.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_status"}]}, "fast"
    if R_GOAL.search(t) and not about_not_do(t): return {"action": "tools", "say": "", "calls": [{"tool": "goal_start"}]}, "fast"
    return None


# live 300 (b03ed11a): "ok is autopilot on right now for me" and "ok wat is autopilot for me" each started a 9-step goal, because the bare
# word "autopilot" was enough. A question ABOUT autopilot / goals is answered; starting a goal needs a clear do-it request.
_ASKING = re.compile(r"^\W*(?:is|are|was|were|am|does|do\s+(?:i|we|you)|did|has|have|what|whats|what's|which|who|why|when|where|how|should|explain|tell\s+me\s+(?:about|what|how|if|whether)|"
                     r"can\s+i|could\s+i|will\s+(?:it|autopilot|the)|would\s+(?:it|autopilot)|(?:can|could)\s+(?:you|u)\s+(?:explain|tell|describe))\b", re.I)
_DO_IT = re.compile(r"\b(?:get|book|land|find|run|start|launch|build|make|create|write|draft|set\s+up|put|do|handle|grow|fill|keep|work\s+on|hire|recruit|send|follow\s+up|chase|prospect)\b", re.I)


def about_not_do(text):
    """True when the message is a question about autopilot / goals, or names autopilot with nothing to do ("autopilot?")."""
    t = (text or "").strip()
    try:
        from . import agent as _ag
        t = _ag.plain_ask(t) or t
    except Exception: pass
    if _ASKING.search(t): return True
    return not _DO_IT.search(t)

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
