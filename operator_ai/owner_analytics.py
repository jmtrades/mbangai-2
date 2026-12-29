"""Owner analytics (owner-analytics, 2 Dec 2026): who signed up, who is using it, how much, what it costs and what it earns.
One read-only page for the platform owner across every member workspace.

Sources (nothing new is collected except the last_seen / active_day touch in auth.current):
  registry      tenants, signups (via + code hint), pending_signups (email), logins
  tenant.db     users (no passwords are ever selected), threads/messages (timestamps, counts, thread titles; never bodies),
                audit (login, active_day, connection_saved/cleared, oauth_connected/revoked), usage_events, jobs, runs,
                goal_runs, deliverables, calls (call reviews), queue + ex_actions (approvals), credit_wallet/ledger, credit_orders
  platform db   billing_revenue (Stripe money events, written by credits.on_stripe_event)
  ai ledger     per-call AI spend in USD, bound to tenant (ai_ledger.jsonl)
Owner-only: GET routes need the 'usage_admin' feature (owner role), refuse a client (member) workspace, and the request middleware keeps
/api/owner/* off the client allowlist. Test, QA, E2E and demo workspaces are flagged and left out of every number unless include_test=1."""
from __future__ import annotations

import concurrent.futures, csv, datetime as dt, io, json, threading, time
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from . import auth, tenancy, workspace_kind
from . import owner_command as oc

router = APIRouter()
R = auth.require
DAY = 86400
TZ = ZoneInfo("Europe/London")
WINDOW_DAYS = 30            # daily charts
SCAN_DAYS = 60              # activity history read per workspace
MAX_TOOL_ROWS = 2000        # assistant messages whose tool steps are counted, per workspace (newest first)
_CACHE: dict = {}           # tid -> (sig, scan)
_L = threading.Lock()
_AI = {"sig": None, "rows": []}

CONNECT_ON = ("connection_saved", "oauth_connected")
CONNECT_OFF = ("connection_cleared", "oauth_grant_revoked")
NOT_ACTIVITY = ("setting_changed", "tenant_provisioned", "view_as_start", "view_as_end", "credits_renewed", "billing_notice")
GAPS = [
    "Page views and time on page are not recorded (no tracking script is installed), so 'active' means signed in, chatted or did something.",
    "Earlier visits may be missing if the member was already signed in and did not start a chat.",
    "Link reads and Fathom/Loom watches are only visible as tool steps inside chat replies; there is no separate history before that.",
    "Chat contents stay private to each member (existing privacy rule): the owner sees thread titles, counts and timings, never the text.",
    "AI model cost exists only for calls that went through the AI spend ledger; anything before the ledger was switched on is not costed.",
]


# ---------------------------------------------------------------- small helpers (pure, tested)
def day_of(ts) -> str:
    return dt.datetime.fromtimestamp(float(ts), TZ).date().isoformat()


def day_list(now, days=WINDOW_DAYS):
    d0 = dt.datetime.fromtimestamp(now, TZ).date()
    return [(d0 - dt.timedelta(days=days - 1 - i)).isoformat() for i in range(days)]


def period_starts(now):
    """Start (epoch) of today, this week (Monday) and this month, in UK time."""
    d = dt.datetime.fromtimestamp(now, TZ)
    today = d.replace(hour=0, minute=0, second=0, microsecond=0)
    week = today - dt.timedelta(days=today.weekday())
    month = today.replace(day=1)
    return today.timestamp(), week.timestamp(), month.timestamp()


def pct(a, b):
    return round(100.0 * a / b, 1) if b else 0.0


def test_reason(t, users, email=""):
    """Why a workspace counts as test/demo ('' = a real member): the one rule in workspace_kind (B10)."""
    return workspace_kind.reason(t, users, email)


def connectors_from_audit(rows):
    """Final state per connector from the audit trail (names only, never values): {cid: {"on": bool, "at": ts}}."""
    out = {}
    for r in rows:
        tgt = str(r.get("target") or "")
        cid = tgt.split(":", 1)[1] if tgt.startswith("connection:") else tgt
        if not cid: continue
        if r["action"] in CONNECT_ON: out[cid] = {"on": True, "at": r["ts"]}
        elif r["action"] in CONNECT_OFF: out[cid] = {"on": False, "at": r["ts"]}
    return out


def activated(s):
    """Activated = made something: a build/deliverable, a finished agent run or job, a finished goal or a call review."""
    return (s.get("chats") or 0) > 0 and bool(s.get("deliverables") or s.get("runs_done") or s.get("jobs_done") or s.get("goals_done") or s.get("call_reviews"))


# ---------------------------------------------------------------- per-workspace scan (read-only connection)
def _cols(c, table):
    return {r["name"] for r in oc._q(c, f"PRAGMA table_info({table})")}


def _users(c):
    have = _cols(c, "users")
    pick = [k for k in ("id", "username", "role", "display", "last_login", "last_seen") if k in have]   # never 'pw'
    return oc._q(c, f"SELECT {', '.join(pick)} FROM users ORDER BY id") if pick else []


def scan(t, reg, now=None):
    now = now or time.time(); p = oc._path(t); since = now - SCAN_DAYS * DAY
    su = reg["signups"].get(t["id"]) or {}
    base = {"id": t["id"], "workspace": t.get("name") or t["id"], "status": t.get("status"), "kind": t.get("kind"),
            "created": su.get("created") or t.get("created"), "via": su.get("via") or "", "code_hint": su.get("code_hint") or "",
            "email": reg["emails"].get(t["id"]) or ""}
    if not Path(p).exists():
        base.update(users=[], name=base["workspace"], test_why=test_reason(t, [], base["email"]), empty=True)
        base["test"] = bool(base["test_why"]); return base
    with oc._ro(p) as c:
        deadline = time.monotonic() + 3
        c.set_progress_handler(lambda: int(time.monotonic() > deadline), 5000)
        users = _users(c)
        own = next((u for u in users if u.get("role") == "owner"), users[0] if users else {})
        email = base["email"] or (own.get("username") if "@" in (own.get("username") or "") else "")
        msg_ts = [r["created"] for r in oc._q(c, "SELECT created FROM messages WHERE role='user' AND created>? ORDER BY id DESC LIMIT 20000", (since,)) if r["created"]]
        msgs_user = oc._n(c, "SELECT COUNT(*) FROM messages WHERE role='user'")
        msgs_asst = oc._n(c, "SELECT COUNT(*) FROM messages WHERE role='assistant'")
        first_chat = oc._n(c, "SELECT MIN(created) FROM messages WHERE role='user'") or None
        last_msg = oc._n(c, "SELECT MAX(created) FROM messages WHERE role='user'") or 0
        err_ts = [r["created"] for r in oc._q(c, "SELECT created FROM messages WHERE role='assistant' AND created>? AND (meta LIKE '%\"status\": \"error\"%' OR meta LIKE '%\"status\": \"failed\"%')", (since,))]
        rep_ts = [r["created"] for r in oc._q(c, "SELECT created FROM messages WHERE role='assistant' AND created>? ORDER BY id DESC LIMIT 20000", (since,))]
        tools = Counter()
        for r in oc._q(c, "SELECT meta FROM messages WHERE role='assistant' AND meta LIKE '%\"tool\"%' ORDER BY id DESC LIMIT ?", (MAX_TOOL_ROWS,)):
            try: ev = (json.loads(r["meta"] or "{}") or {}).get("events") or []
            except Exception: continue
            for e in ev:
                if isinstance(e, dict) and e.get("t") == "step" and e.get("tool"): tools[str(e["tool"])[:60]] += 1
        threads = oc._n(c, "SELECT COUNT(*) FROM threads")
        audit_act = [r["ts"] for r in oc._q(c,"SELECT ts FROM audit WHERE action='login' AND ts>?",(since,))]
        last_audit = oc._n(c,"SELECT MAX(ts) FROM audit WHERE action='login'") or 0
        logins = oc._n(c, "SELECT COUNT(*) FROM audit WHERE action='login'")
        conns = connectors_from_audit(oc._q(c, f"SELECT ts, action, target FROM audit WHERE action IN ({','.join('?' * 4)}) ORDER BY id", (*CONNECT_ON, *CONNECT_OFF)))
        usage = {r["kind"]: {"events": r["n"], "qty": round(float(r["q"] or 0), 2)} for r in oc._q(c, "SELECT kind, COUNT(*) n, SUM(qty) q FROM usage_events WHERE ts>? GROUP BY kind", (now - WINDOW_DAYS * DAY,))}
        jobs = {r["status"] or "unknown": r["n"] for r in oc._q(c, "SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        job_kinds = {r["kind"] or "job": r["n"] for r in oc._q(c, "SELECT kind, COUNT(*) n FROM jobs GROUP BY kind")}
        runs = {r["status"] or "unknown": r["n"] for r in oc._q(c, "SELECT status, COUNT(*) n FROM runs GROUP BY status")}
        run_agents = {r["agent"] or "agent": r["n"] for r in oc._q(c, "SELECT agent, COUNT(*) n FROM runs GROUP BY agent")}
        goals = {r["status"] or "unknown": r["n"] for r in oc._q(c, "SELECT status, COUNT(*) n FROM goal_runs GROUP BY status")}
        dlv = {r["skill"] or "build": r["n"] for r in oc._q(c, "SELECT skill, COUNT(*) n FROM deliverables WHERE COALESCE(demo,0)=0 GROUP BY skill")}
        calls = oc._n(c, "SELECT COUNT(*) FROM calls WHERE COALESCE(demo,0)=0") if oc._has(c, "calls") else 0
        first_made = oc._n(c, "SELECT MIN(created) FROM deliverables WHERE COALESCE(demo,0)=0") or None   # upgrade round F: time from sign-up to the first build
        queue = {r["status"] or "unknown": r["n"] for r in oc._q(c, "SELECT status, COUNT(*) n FROM queue WHERE COALESCE(demo,0)=0 GROUP BY status")}
        ex = {r["status"] or "unknown": r["n"] for r in oc._q(c, "SELECT status, COUNT(*) n FROM ex_actions GROUP BY status")} if oc._has(c, "ex_actions") else {}
        wallet = oc.wallet_view(c, t.get("kind"), now)
        orders = oc._q(c, "SELECT credits, price_minor, currency, mode, paid FROM credit_orders WHERE status='paid'") if oc._has(c, "credit_orders") else []
    seen = [u.get("last_login") or 0 for u in users]
    last_active = max([x for x in (last_msg, last_audit, *seen) if x] or [0]) or None
    days = sorted({day_of(x) for x in msg_ts + audit_act + [x for x in seen if x and x > since]})
    s = {**base, "email": email, "name": own.get("display") or own.get("username") or base["workspace"], "username": own.get("username") or "",
         "users": [{k: u.get(k) for k in ("username", "display", "role", "last_login", "last_seen")} for u in users],
         "plan": (wallet or {}).get("plan") or "", "credits_used": (wallet or {}).get("used_all_time") or 0.0,
         "credits_left": (wallet or {}).get("balance") if wallet else None, "credits_topups": (wallet or {}).get("topups") or 0.0,
         "threads": threads, "chats": msgs_user, "messages": msgs_user + msgs_asst, "replies": msgs_asst, "first_chat": first_chat,
         "last_active": last_active, "logins": logins, "active_days": days,
         "daily_msgs": dict(Counter(day_of(x) for x in msg_ts)), "daily_errors": dict(Counter(day_of(x) for x in err_ts)),
         "daily_replies": dict(Counter(day_of(x) for x in rep_ts)), "tools": dict(tools.most_common(40)), "usage": usage,
         "jobs": jobs, "job_kinds": job_kinds, "jobs_total": sum(jobs.values()), "jobs_done": jobs.get("done", 0) + jobs.get("succeeded", 0),
         "runs": runs, "run_agents": run_agents, "runs_total": sum(runs.values()), "runs_done": runs.get("done", 0) + runs.get("finished", 0) + runs.get("ok", 0),
         "goals": goals, "goals_done": goals.get("done", 0) + goals.get("succeeded", 0), "deliverables": sum(dlv.values()), "deliverable_skills": dlv,
         "call_reviews": calls, "first_made": first_made, "queue": queue, "ex_actions": ex,
         "connectors": sorted(k for k, v in conns.items() if v["on"]), "connectors_detail": conns,
         "orders": [{"credits": o["credits"] or 0, "price_minor": o["price_minor"] or 0, "currency": (o["currency"] or "gbp").lower(), "mode": o["mode"] or "", "paid": o["paid"]} for o in orders]}
    s["test_why"] = test_reason(t, users, email); s["test"] = bool(s["test_why"])
    return s


def _registry():
    out = {"signups": {}, "emails": {}}
    try:
        for r in tenancy.reg_exec("SELECT username, tid, via, code_hint, created FROM signups"): out["signups"][r["tid"]] = r
    except Exception: pass
    try:
        for r in tenancy.reg_exec("SELECT email_lower, tid FROM pending_signups WHERE tid IS NOT NULL AND kind='signup'"): out["emails"][r["tid"]] = r["email_lower"]
    except Exception: pass
    return out


def _scan_one(t, sig, reg, now):
    try: s = scan(t, reg, now)
    except Exception as e:
        s = {"id": t["id"], "workspace": t.get("name") or t["id"], "name": t.get("name") or t["id"],
             "error": type(e).__name__, "test": workspace_kind.is_test(t), "test_why": "", "created": t.get("created")}
    s["_at"] = now
    with _L: _CACHE[t["id"]] = (sig, s)
    return t["id"], s


_SCAN_L = threading.Lock()   # t985u: one scan at a time. The page asks three routes at once; each used to read every stale workspace itself.


def scans(now=None):
    """Every member workspace, re-read only when its tenant.db (or its WAL) changed. Stale workspaces are scanned in parallel.
    Callers that arrive while a scan is running wait for it and then read its results from the cache."""
    with _SCAN_L: return _scans(now)


def _scans(now=None):
    now = now or time.time(); reg = _registry()
    ts = oc._members(); ids = {t["id"] for t in ts}
    with _L:
        for k in [k for k in _CACHE if k not in ids]: _CACHE.pop(k, None)
    hits, miss = {}, []
    for t in ts:
        try: sig = (oc._sig(oc._path(t)), t.get("status"), t.get("name"), json.dumps(reg["signups"].get(t["id"]) or {}, default=str), reg["emails"].get(t["id"]))
        except Exception: sig = None
        cur = _CACHE.get(t["id"])
        if cur and sig is not None and cur[0] == sig and now - cur[1].get("_at", 0) < 3600:
            hits[t["id"]] = cur[1]; continue
        miss.append((t, sig))
    scanned = {}
    if miss:
        workers = min(8, len(miss))
        if workers == 1:
            tid, s = _scan_one(miss[0][0], miss[0][1], reg, now); scanned[tid] = s
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for tid, s in pool.map(lambda item: _scan_one(item[0], item[1], reg, now), miss):
                    scanned[tid] = s
    by = {**hits, **scanned}
    return [by[t["id"]] for t in ts if t["id"] in by]


# ---------------------------------------------------------------- AI spend (ledger) and platform revenue
def _ai_apply(res, e):
    """The ledger's own replay rules (ai_ledger._state), keeping only what the owner page needs."""
    op, rid = e.get("op"), e.get("rid")
    if op == "reserve":
        b = e.get("binding") or {}
        res[rid] = {"tenant": str(b.get("tenant") or ""), "model": b.get("model") or "", "purpose": e.get("purpose") or "", "ts": e.get("ts"),
                    "state": "open", "est": float(e.get("est_usd", 0) or 0), "actual": None}
    elif rid in res:
        r = res[rid]
        if op == "commit": r.update(state="committed", actual=float(e.get("actual_usd", 0) or 0))
        elif op == "release": r.update(state="released", actual=0.0)
        elif op == "unknown": r["state"] = "unknown"
        elif op == "reconcile": r.update(state="reconciled", actual=float(e.get("actual_usd", 0) or 0))


def _ai_usd(r):
    if r["state"] in ("open", "unknown"): return r["est"]
    if r["state"] in ("committed", "reconciled"): return r["actual"] or 0.0
    return 0.0


_AI.update(ino=None, off=0, res={})


def ai_rows():
    """AI spend per call from the ledger file, read incrementally (only the bytes appended since the last read), so a large ledger is
    never re-parsed or held twice on the 2 GB instance."""
    from . import ai_ledger as AL
    path = AL._ledger_path()
    try: st = path.stat()
    except OSError: return []
    with _L:
        if _AI["ino"] != (st.st_ino, st.st_dev) or st.st_size < _AI["off"]:
            _AI.update(ino=(st.st_ino, st.st_dev), off=0, res={}, sig=None)
        if _AI["sig"] != (st.st_mtime_ns, st.st_size):
            try:
                with open(path, "rb") as f:
                    f.seek(_AI["off"]); chunk = f.read()
                end = chunk.rfind(b"\n") + 1          # a half-written last line waits for the next read
                for line in chunk[:end].splitlines():
                    try: _ai_apply(_AI["res"], json.loads(line))
                    except Exception: continue
                _AI["off"] += end
                rows = []
                for r in _AI["res"].values():
                    usd = _ai_usd(r)
                    if not usd: continue
                    try: ts = dt.datetime.fromisoformat(str(r.get("ts"))).timestamp()
                    except Exception: ts = None
                    rows.append({"tenant": r["tenant"], "usd": usd, "ts": ts, "model": r["model"], "purpose": r["purpose"], "smoke": AL._is_smoke(r["purpose"])})
                _AI.update(sig=(st.st_mtime_ns, st.st_size), rows=rows)
            except OSError: return _AI.get("rows") or []
        return _AI["rows"]


def revenue_rows():
    from . import db
    try:
        with db.use(db.DB):
            return db.q("SELECT tenant, kind, net_minor, gross_minor, currency, ts FROM billing_revenue ORDER BY ts")
    except Exception: return []


def stripe_mode():
    try:
        from . import credits
        return credits.stripe_mode()
    except Exception: return "setup"


# ---------------------------------------------------------------- the numbers (pure over scans, tested)
def member_row(s, ai_by_tid, rev_by_tid):
    rev = rev_by_tid.get(s["id"]) or {}
    return {"id": s["id"], "name": s.get("name") or s.get("workspace"), "email": s.get("email") or "", "username": s.get("username") or "",
            "workspace": s.get("workspace"), "plan": s.get("plan") or "", "source": s.get("via") or "", "code_hint": s.get("code_hint") or "",
            "signed_up": s.get("created"), "last_active": s.get("last_active"), "chats": s.get("threads") or 0, "messages": s.get("messages") or 0,
            "jobs": (s.get("jobs_total") or 0) + (s.get("runs_total") or 0), "builds": s.get("deliverables") or 0,
            "credits_used": s.get("credits_used") or 0, "credits_left": s.get("credits_left"),
            "ai_cost_usd": round(ai_by_tid.get(s["id"], 0.0), 4), "revenue": {k: v for k, v in rev.items()},
            "actions": actions_count(s),
            "connectors": s.get("connectors") or [], "test": bool(s.get("test")), "test_why": s.get("test_why") or "", "status": s.get("status"),
            "activated": activated(s), "error": s.get("error")}


def actions_count(s):
    """Everything the member did that is on record: their chat messages, agent runs + background jobs, builds, approval-queue items and
    executed actions (ex_actions)."""
    return int((s.get("chats") or 0) + (s.get("jobs_total") or 0) + (s.get("runs_total") or 0) + (s.get("deliverables") or 0)
               + sum(int(v or 0) for v in (s.get("queue") or {}).values()) + sum(int(v or 0) for v in (s.get("ex_actions") or {}).values()))


def revenue_by_source(rev):
    """{currency: {'stripe': minor, 'whop': minor}} for one member's revenue rows."""
    d = defaultdict(lambda: defaultdict(int))
    for cur, v in (rev or {}).items():
        if isinstance(v, dict):
            for src, m in v.items(): d[cur][src] += int(m or 0)
    return {k: dict(v) for k, v in d.items()}


def _ai_by_tid(rows):
    d = defaultdict(float)
    for r in rows: d[r["tenant"]] += r["usd"]
    return d


def _rev_by_tid(rows):
    d = defaultdict(lambda: defaultdict(int))
    for r in rows: d[r.get("tenant") or ""][(r.get("currency") or "usd").lower()] += int(r.get("net_minor") or 0)
    return {k: dict(v) for k, v in d.items()}


def _rev_src_by_tid(rows):
    d = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in rows:
        src = r.get("source") or "stripe"
        d[r.get("tenant") or ""][(r.get("currency") or "usd").lower()][src] += int(r.get("net_minor") or 0)
    return d


def _retention(keep, now):
    """Upgrade round F: day-1/7/30 return, time to the first build and members per feature. Left out (the dashboard is as before) if it fails or is off."""
    try:
        from . import member_momentum
        return {"retention": member_momentum.owner(keep, now)} if member_momentum.enabled() else {}
    except Exception:
        return {}


def summary(all_scans, ai, rev, now=None, include_test=False, mode="setup"):
    now = now or time.time()
    keep = [s for s in all_scans if include_test or not s.get("test")]
    ids = {s["id"] for s in keep}
    t0, w0, m0 = period_starts(now); days = day_list(now)
    signed = [s.get("created") or 0 for s in keep]
    su_daily = Counter(day_of(x) for x in signed if x)
    act = lambda n: sum(1 for s in keep if (s.get("last_active") or 0) >= now - n * DAY)   # noqa: E731
    dau = Counter(d for s in keep for d in (s.get("active_days") or []))
    chatted = [s for s in keep if (s.get("chats") or 0) > 0]
    act_n = sum(1 for s in keep if activated(s))
    msgs = Counter(); errs = Counter(); reps = Counter(); tools = Counter(); feats = Counter(); conn = Counter(); jobsk = Counter()
    q = Counter(); ex = Counter()
    for s in keep:
        msgs.update(s.get("daily_msgs") or {}); errs.update(s.get("daily_errors") or {}); reps.update(s.get("daily_replies") or {})
        tools.update(s.get("tools") or {}); conn.update(s.get("connectors") or [])
        for k, v in (s.get("usage") or {}).items(): feats[k] += v.get("events") or 0
        for k, v in (s.get("run_agents") or {}).items(): jobsk[f"agent: {k}"] += v
        for k, v in (s.get("job_kinds") or {}).items(): jobsk[f"job: {k}"] += v
        for k, v in (s.get("deliverable_skills") or {}).items(): jobsk[f"build: {k}"] += v
        if s.get("call_reviews"): jobsk["call review"] += s["call_reviews"]
        q.update(s.get("queue") or {}); ex.update(s.get("ex_actions") or {})
    member_ai = [r for r in ai if r["tenant"] in ids]
    other_ai = [r for r in ai if r["tenant"] not in ids and r["tenant"] not in {s["id"] for s in all_scans}]
    ai_day, by_model = defaultdict(float), defaultdict(float)
    for r in member_ai:
        if r.get("ts"): ai_day[day_of(r["ts"])] += r["usd"]
        by_model[r["model"] or "unknown"] += r["usd"]
    allrev = rev
    rev = [r for r in allrev if (r.get("source") or "stripe") == "stripe"]   # the Stripe block stays Stripe-only; Whop is reported beside it
    mrev = [r for r in rev if (r.get("tenant") or "") in ids]
    whop_tot = defaultdict(lambda: defaultdict(int)); whop_notes = Counter()
    for r in allrev:
        if r.get("source") != "whop": continue
        if (r.get("tenant") or "") not in ids and r.get("tenant"): continue
        whop_tot[r.get("kind") or "whop"][(r.get("currency") or "usd").lower()] += int(r.get("net_minor") or 0)
        if r.get("note"): whop_notes[r["note"]] += 1
    rev_tot = defaultdict(lambda: defaultdict(int)); mrr = defaultdict(int)
    for r in mrev:
        cur = (r.get("currency") or "usd").lower(); rev_tot[r.get("kind") or "other"][cur] += int(r.get("net_minor") or 0)
        if r.get("kind") == "subscription" and (r.get("ts") or 0) >= now - 30 * DAY: mrr[cur] += int(r.get("net_minor") or 0)
    total_by_cur = defaultdict(int)
    for k, v in rev_tot.items():
        for cur, m in v.items(): total_by_cur[cur] += m
    for k, v in whop_tot.items():
        for cur, m in v.items(): total_by_cur[cur] += m
    sold_credits = sum(o.get("credits") or 0 for s in keep for o in s.get("orders") or [])
    sold_money = defaultdict(int)
    for s in keep:
        for o in s.get("orders") or []: sold_money[o.get("currency") or "gbp"] += int(o.get("price_minor") or 0)
    approvals = {"pending": q.get("pending", 0) + ex.get("awaiting", 0), "approved": q.get("approved", 0) + q.get("sent", 0) + ex.get("done", 0) + ex.get("succeeded", 0),
                 "rejected": q.get("rejected", 0) + ex.get("rejected", 0) + ex.get("cancelled", 0), "held_by_guardrail": q.get("blocked_guardrail", 0),
                 "failed": q.get("failed", 0) + ex.get("failed", 0), "raw_queue": dict(q), "raw_actions": dict(ex)}
    rep_n, err_n = sum(reps[d] for d in days), sum(errs[d] for d in days)
    return {
        "generated": now, "include_test": include_test, "members_counted": len(keep), "test_hidden": 0 if include_test else sum(1 for s in all_scans if s.get("test")),
        "test_total": sum(1 for s in all_scans if s.get("test")), "all_total": len(all_scans),
        "headline": {"signups_total": len(keep), "signups_today": sum(1 for x in signed if x >= t0), "signups_week": sum(1 for x in signed if x >= w0),
                     "signups_month": sum(1 for x in signed if x >= m0), "active_1d": act(1), "active_7d": act(7), "active_30d": act(30)},
        "funnel": {"signed_up": len(keep), "first_chat": len(chatted), "activated": act_n,
                   "first_chat_pct": pct(len(chatted), len(keep)), "activated_pct": pct(act_n, len(keep)),
                   "activated_means": "started a chat and completed work such as a build, a finished agent run or job, a finished goal or a call review"},
        "days": days, "signups_daily": [su_daily.get(d, 0) for d in days], "active_daily": [dau.get(d, 0) for d in days],
        "messages_daily": [msgs.get(d, 0) for d in days], "errors_daily": [errs.get(d, 0) for d in days],
        "ai_cost_daily_usd": [round(ai_day.get(d, 0.0), 4) for d in days],
        "usage": {"messages_30d": sum(msgs[d] for d in days), "replies_30d": rep_n, "error_replies_30d": err_n, "error_rate_pct": pct(err_n, rep_n),
                  "top_features": [{"name": k, "count": v} for k, v in feats.most_common(15)],
                  "top_jobs": [{"name": k, "count": v} for k, v in jobsk.most_common(15)],
                  "top_tools": [{"name": k, "count": v} for k, v in tools.most_common(15)],
                  "connectors": [{"name": k, "members": v} for k, v in conn.most_common()]},
        "ai_cost": {"total_usd": round(sum(r["usd"] for r in member_ai), 4), "last_30d_usd": round(sum(ai_day.get(d, 0.0) for d in days), 4),
                    "platform_and_owner_usd": round(sum(r["usd"] for r in other_ai), 4),
                    "by_model": [{"name": k, "usd": round(v, 4)} for k, v in sorted(by_model.items(), key=lambda kv: -kv[1])[:10]],
                    "note": "From the AI spend ledger (USD). Owner, platform and smoke-test calls are shown separately and are not in the member totals."},
        "approvals": approvals,
        "revenue": {"stripe_mode": mode, "test_mode": mode == "test", "label": "TEST MODE: no real money" if mode == "test" else ("NOT SET UP" if mode in ("setup", "blocked") else "LIVE"),
                    "collected_by_kind": {k: dict(v) for k, v in rev_tot.items()}, "mrr": dict(mrr),
                    "mrr_means": "subscription payments collected in the last 30 days (net of tax)",
                    "credits_sold": sold_credits, "credit_pack_sales": dict(sold_money), "currency_minor_units": True},
        "revenue_by_source": {"stripe": {k: dict(v) for k, v in rev_tot.items()}, "whop_estimated": {k: dict(v) for k, v in whop_tot.items()},
                              "total": dict(total_by_cur), "whop_notes": dict(whop_notes),
                              "whop_note": _whop_note()},
        "gaps": GAPS,
        **_retention(keep, now),
    }


SORTS = {"name", "email", "plan", "source", "signed_up", "last_active", "chats", "messages", "jobs", "builds", "credits_used", "credits_left", "ai_cost_usd", "actions"}


def filter_sort(rows, q="", sort="signed_up", desc=True):
    q = (q or "").strip().lower()
    if q: rows = [r for r in rows if any(q in str(r.get(k) or "").lower() for k in ("name", "email", "username", "workspace", "plan", "source", "id"))]
    key = sort if sort in SORTS else "signed_up"
    num = key not in ("name", "email", "plan", "source")
    return sorted(rows, key=lambda r: (r.get(key) or 0) if num else str(r.get(key) or "").lower(), reverse=desc)


def _iso(t):
    return dt.datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d %H:%M") if t else ""


def _csv_safe(v):
    """Spreadsheet formula injection guard: a cell starting with = + - @ is written as text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


CSV_COLS = ["name", "email", "workspace", "plan", "source", "signed_up_uk", "last_active_uk", "chats", "messages", "jobs", "builds",
            "credits_used", "credits_left", "ai_cost_usd", "revenue_minor", "connectors", "activated", "test", "test_why",
            "actions", "revenue_stripe_minor", "revenue_whop_estimated_minor", "workspace_id"]


def to_csv(rows):
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(CSV_COLS)
    for r in rows:
        src = r.get("revenue_by_source") or {}
        vals = (r["name"], r["email"], r["workspace"], r["plan"], r["source"], _iso(r["signed_up"]), _iso(r["last_active"]),
                r["chats"], r["messages"], r["jobs"], r["builds"], r["credits_used"], "" if r["credits_left"] is None else r["credits_left"],
                r["ai_cost_usd"], " ".join(f"{k}:{v}" for k, v in (r["revenue"] or {}).items()), " ".join(r["connectors"]),
                "yes" if r["activated"] else "", "yes" if r["test"] else "", r["test_why"],
                r.get("actions") or 0,
                " ".join(f"{c}:{v.get('stripe', 0)}" for c, v in src.items()),
                " ".join(f"{c}:{v.get('whop', 0)}" for c, v in src.items()), r["id"])
        w.writerow([_csv_safe(x) for x in vals])
    return buf.getvalue()


# ---------------------------------------------------------------- routes (owner only)
ADMIN_EMAILS_ENV = "OPERATOR_ADMIN_EMAILS"   # OAB-57 P4: extra admins for the all-members view. Empty until Junior names more.


def admin_emails():
    import os
    return {e.strip().lower() for e in (os.environ.get(ADMIN_EMAILS_ENV) or "").replace(";", ",").split(",") if "@" in e}


def is_admin(u):
    """The platform owner (owner role in the owner workspace), or a user in the owner workspace whose login is on OPERATOR_ADMIN_EMAILS."""
    if tenancy.is_client() or not u: return False
    if u.get("role") == "owner": return True
    allow = admin_emails()
    if not allow: return False
    return any(str(u.get(k) or "").strip().lower() in allow for k in ("username", "email"))


def signed_in(request: Request):
    """Signed in (401 otherwise). Whether this user may see the all-members view is decided by _gate (owner role, or admin allowlist)."""
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    return u


def _gate(u):
    oc._owner_only()
    if not is_admin(u): raise HTTPException(403, "Owner and admin view only")


def _whop_note():
    try:
        from . import owner_revenue_whop as W
        return W.WHOP_NOTE
    except Exception: return ""


def whop_rows():
    try:
        from . import owner_revenue_whop as W
        return W.whop_rows()
    except Exception:
        return []


def _collect(_include_test=0):
    now = time.time(); sc = scans(now); ai = ai_rows(); rev = revenue_rows() + whop_rows()   # OAB-57 P4: Stripe + Whop (estimated)
    return now, sc, ai, rev


@router.get("/api/owner/insights")
def analytics(include_test: int = 0, u=Depends(signed_in)):
    _gate(u); t0 = time.time()
    now, sc, ai, rev = _collect(include_test)
    out = summary(sc, ai, rev, now, bool(include_test), stripe_mode())
    out["privacy"] = "Counts, titles and timings only. Member chat text, passwords, tokens and keys are never shown here."
    out["ms"] = round((time.time() - t0) * 1000, 1); return out


def _rows(include_test):
    now, sc, ai, rev = _collect(include_test)
    a, r, rs = _ai_by_tid(ai), _rev_by_tid(rev), _rev_src_by_tid(rev)
    out = []
    for s in sc:
        if not (include_test or not s.get("test")): continue
        row = member_row(s, a, r)
        row["revenue_by_source"] = revenue_by_source(rs.get(s["id"]) or {})
        out.append(row)
    return out


@router.get("/api/owner/insights/members")
def members(include_test: int = 0, q: str = "", sort: str = "signed_up", desc: int = 1, page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=500),
            u=Depends(signed_in)):
    _gate(u)
    rows = filter_sort(_rows(include_test), q, sort, bool(desc))
    return {"rows": rows[(page - 1) * per: page * per], "total": len(rows), "page": page, "per": per, "sort": sort if sort in SORTS else "signed_up", "desc": bool(desc)}


@router.get("/api/owner/insights/members.csv")
def members_csv(include_test: int = 0, q: str = "", sort: str = "signed_up", desc: int = 1, u=Depends(signed_in)):
    _gate(u)
    return Response(to_csv(filter_sort(_rows(include_test), q, sort, bool(desc))), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="mbang_members.csv"', "Cache-Control": "no-store"})


@router.get("/api/owner/insights/guards")
def guard_counts(include_test: int = 0, u=Depends(signed_in)):
    """What the reply checks did in the last 24 hours and 7 days: counts per check, never a word of any chat."""
    _gate(u)
    from . import guard_events
    now = time.time()
    keep = None if include_test else {s["id"] for s in scans(now) if not s.get("test")}
    return {"generated": now, "include_test": bool(include_test), "day": guard_events.counts(now, 24, keep), "week": guard_events.counts(now, 168, keep)}


@router.get("/api/owner/insights/reports")
def reply_reports_list(u=Depends(signed_in)):
    """C3: replies members marked as wrong: counts by reason, and the newest ones to review. Ids and codes only."""
    _gate(u)
    from . import reply_reports as RR
    return {"counts": RR.counts(), "rows": [{k: r[k] for k in ("id", "ts", "reason", "build_sha", "state")} | {"label": RR.REASONS.get(r["reason"], r["reason"])} for r in RR.rows(limit=50)]}


@router.get("/api/owner/insights/reports/export.json")
def reply_reports_export(u=Depends(signed_in)):
    """Only the ones the owner read and kept, with private details taken out."""
    _gate(u)
    from . import reply_reports as RR
    return Response(RR.export(), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="mbang_reported_replies.json"', "Cache-Control": "no-store"})


@router.get("/api/owner/insights/reports/{rid}")
def reply_report(rid: int, u=Depends(signed_in)):
    _gate(u)
    from . import reply_reports as RR
    row = next((r for r in RR.rows(limit=1000) if r["id"] == rid), None); c = RR.candidate(row) if row else None
    if not c: raise HTTPException(404, "That reply is no longer there")
    return c


@router.post("/api/owner/insights/reports/{rid}")
def reply_report_review(rid: int, p: dict = Body(...), u=Depends(signed_in)):
    _gate(u)
    from . import reply_reports as RR
    try: return RR.review(rid, str(p.get("state") or ""))
    except ValueError: raise HTTPException(400, "Choose keep or dismiss")
    except KeyError: raise HTTPException(404, "not found")


TIMELINE_SKIP = ("setting_changed",)


@router.get("/api/owner/insights/members/{tid}")
def member_detail(tid: str, u=Depends(signed_in)):
    _gate(u)
    t = next((x for x in oc._members() if x["id"] == tid), None)
    if not t: raise HTTPException(404, "No such member workspace")
    now = time.time(); s = next((x for x in scans(now) if x["id"] == tid), None) or {}
    ai = [r for r in ai_rows() if r["tenant"] == tid]; rev_all = [r for r in revenue_rows() + whop_rows() if (r.get("tenant") or "") == tid]
    rev = [r for r in rev_all if (r.get("source") or "stripe") == "stripe"]
    row = member_row(s, _ai_by_tid(ai), _rev_by_tid(rev))
    row["revenue_by_source"] = revenue_by_source(_rev_src_by_tid(rev_all).get(tid) or {})
    tl = []
    if s.get("created"): tl.append({"ts": s["created"], "kind": "signup", "what": f"Signed up via {s.get('via') or 'invite'}" + (f" (code …{s['code_hint']})" if s.get("code_hint") else "")})
    threads = []
    p = oc._path(t)
    if Path(p).exists():
        with oc._ro(p) as c:
            for r in oc._q(c, f"SELECT ts, actor, action, target FROM audit WHERE action NOT IN ({','.join('?' * len(TIMELINE_SKIP))}) ORDER BY id DESC LIMIT 300", TIMELINE_SKIP):
                tgt = str(r["target"] or "")
                tgt = "" if tgt.startswith(("user:", "queue:", "run:")) else tgt[:80]
                tl.append({"ts": r["ts"], "kind": r["action"], "who": r["actor"], "what": (r["action"] or "").replace("_", " ") + (f": {tgt}" if tgt else "")})
            threads = oc._q(c, """SELECT t.id, t.title, t.created, t.updated, (SELECT COUNT(*) FROM messages m WHERE m.thread_id=t.id) AS messages,
                                  (SELECT MAX(created) FROM messages m WHERE m.thread_id=t.id) AS last FROM threads t ORDER BY COALESCE(t.updated, t.created) DESC LIMIT 100""")
            for r in oc._q(c, "SELECT m.created, t.title FROM messages m LEFT JOIN threads t ON t.id=m.thread_id WHERE m.role='user' ORDER BY m.id DESC LIMIT 200"):
                tl.append({"ts": r["created"], "kind": "chat", "what": "Asked in chat: " + ((r["title"] or "").strip() or "untitled thread")[:90]})
            for r in oc._q(c, "SELECT created, title, skill FROM deliverables ORDER BY id DESC LIMIT 50"):
                tl.append({"ts": r["created"], "kind": "build", "what": "Built: " + (r["title"] or r["skill"] or "")[:90]})
    for o in s.get("orders") or []:
        tl.append({"ts": o.get("paid"), "kind": "purchase", "what": f"Bought {o.get('credits')} credits ({o.get('mode') or 'mode unknown'})"})
    tl = sorted([e for e in tl if e.get("ts")], key=lambda e: -e["ts"])[:400]
    return {"member": row, "users": s.get("users") or [], "timeline": tl,
            "threads": [{"id": r["id"], "title": (r["title"] or "untitled thread")[:120], "created": r["created"], "last": r["last"], "messages": r["messages"]} for r in threads],
            "usage": {"features": s.get("usage") or {}, "tools": s.get("tools") or {}, "jobs": s.get("jobs") or {}, "runs": s.get("runs") or {}, "goals": s.get("goals") or {},
                      "builds": s.get("deliverable_skills") or {}, "call_reviews": s.get("call_reviews") or 0, "approvals": s.get("queue") or {}, "actions": s.get("ex_actions") or {}},
            "active_days": s.get("active_days") or [], "connectors": s.get("connectors_detail") or {},
            "ai_cost_usd": round(sum(r["usd"] for r in ai), 4), "revenue": rev, "orders": s.get("orders") or [], "stripe_mode": stripe_mode(),
            "privacy": "Chat contents stay private to the member: you see thread titles, counts and times, not the messages."}
