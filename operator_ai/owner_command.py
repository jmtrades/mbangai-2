"""Owner command centre: one live view across every member workspace (platform owner only).

Scale design: each workspace is summarised from its own tenant.db through a read-only sqlite connection (never the
global db lock) and cached keyed on the db/wal mtimes. A request re-reads only workspaces that changed, inside a time
budget; a background thread keeps the rest warm. So the API reads memory, not 5,000 databases.
Demo/sample rows carry demo=True so the page can badge them. Member sessions get 403 (is_client) and the route is not
on the client allowlist."""
import csv, io, json, os, re, sqlite3, threading, time, datetime as dt
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from . import auth, tenancy, config

router = APIRouter()
R = auth.require
DAY = 86400
BUDGET_S = float(os.environ.get("OPERATOR_CC_BUDGET_S", "0.25"))
LOG_PER_TENANT, FEED_PER_TENANT = 20, 15
FEED_ACTIONS = ("login", "profile_saved", "setup_step", "tenant_provisioned", "run_finished", "queued_for_approval",
                "miniapp_access", "deal_added", "goal_started", "topup", "credits_topup", "ex_proposed", "guardrail_blocked")
_CACHE: dict = {}          # tid -> summary
_L = threading.Lock()
_BG = {"t": None, "last": 0.0}
_VER = [0]                 # bumped on every cache write: build() output is memoised per version (and at most MEMO_S old)
_MEMO = {"ver": -1, "at": 0.0, "out": None}
MEMO_S = float(os.environ.get("OPERATOR_CC_MEMO_S", "5"))
BG_FRESH_S = 20            # bg loop scanned this recently -> the request path only picks up brand-new workspaces
# pkg37: a workspace summary older than this is labelled stale (the page must never present cached numbers as fresh)
STALE_S = float(os.environ.get("OPERATOR_CC_STALE_S", "60"))
RECONCILE_BUDGET_S = float(os.environ.get("OPERATOR_CC_RECONCILE_S", "0.15"))
_STALE: set = set()        # workspaces whose db changed but the budgeted refresh did not get to them yet
UNKNOWN = "unknown"        # finance/capacity tiles say this when the source table/row is missing (never 0 by default)
ARTIFACT_KINDS = ("thread", "reply", "run", "deliverable", "queue", "goal", "ex_action", "deal")

def _owner_only():
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")

def _role_ok(u):
    """Owner-only views: the platform owner's own role in the owner workspace. Coach/setter/closer/student get 403 even in the owner db."""
    if (u or {}).get("role") != "owner": raise HTTPException(403, "Owner-only view")

def href(tid, kind, ident):
    """Owner-scoped link to one artifact: resolves via GET /api/owner/command/artifact/{tid}/{kind}/{id} (titles and counts only)."""
    if kind not in ARTIFACT_KINDS or ident in (None, ""): return None
    return f"/api/owner/command/artifact/{tid}/{kind}/{ident}"

_HREF_RX = re.compile(r"^/api/owner/command/artifact/([A-Za-z0-9_-]+)/(" + "|".join(ARTIFACT_KINDS) + r")/([^/]+)$")
def parse_href(h):
    m = _HREF_RX.match(h or ""); return (m.group(1), m.group(2), m.group(3)) if m else None

def _ref_from_audit(action, target):
    """Which artifact an audit row points at, from how the app writes targets (runtime 'run:ID', db.enqueue 'queue:ID', goals rid, exec_hub xid, office did)."""
    t = str(target or "")
    if action == "run_finished" and t.startswith("run:"): return "run", t[4:]
    if action in ("queued_for_approval", "guardrail_blocked") and t.startswith("queue:"): return "queue", t[6:]
    if action == "goal_started" and t: return "goal", t
    if action == "ex_proposed" and t: return "ex_action", t
    if action == "deal_added" and t: return "deal", t
    return None, None

def _has(c, table):
    return bool(_q(c, "SELECT 1 x FROM sqlite_master WHERE type='table' AND name=?", (table,), one=True))

def _stale(as_of, now, tid=None):
    return bool(tid in _STALE) or (as_of is None) or (now - as_of > STALE_S)

def is_demo(t):
    i, n = (t.get("id") or "").lower(), (t.get("name") or "").lower()
    return i.startswith(("demo-", "sample-")) or "(sample)" in n or n.startswith("demo ")

def _ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=2000"); return c

def _sig(p):
    s = []
    for f in (p, Path(str(p) + "-wal")):
        try: st = f.stat(); s.append((st.st_mtime_ns, st.st_size))
        except OSError: s.append(None)
    return tuple(s)

def _q(c, sql, args=(), one=False):
    try:
        cur = c.execute(sql, args); rows = [dict(r) for r in cur.fetchall()]
    except sqlite3.Error: rows = []
    return (rows[0] if rows else None) if one else rows

def _n(c, sql, args=()):
    r = _q(c, sql, args, one=True); return (list(r.values())[0] or 0) if r else 0

def _area(meta):
    try: j = json.loads(meta or "{}")
    except Exception: return "chat", "", None, None
    tools = ""
    for e in j.get("events") or []:
        if e.get("t") == "step" and e.get("tool"): tools = e["tool"]; break
        if e.get("t") == "plan" and e.get("tools"): tools = str(e["tools"][0]); break
        if e.get("t") == "card" and e.get("kind") and not tools: tools = e["kind"]
    return tools or "chat", j.get("status") or "", j.get("ms"), j.get("first_ms")

def _pairs(c, limit, offset=0, where="", args=(), tid=None):
    """User request -> assistant reply pairs, newest first. pkg37 owner scope: thread title, area, timing, sizes and a link;
    never the message bodies (member chat is private content beyond the platform owner's scope)."""
    rows = _q(c, f"""SELECT a.id, a.thread_id, LENGTH(a.text) AS reply_chars, a.meta, a.created, a.run_id,
                     (SELECT LENGTH(u.text) FROM messages u WHERE u.thread_id=a.thread_id AND u.role='user' AND u.id<a.id ORDER BY u.id DESC LIMIT 1) AS req_chars,
                     (SELECT u.created FROM messages u WHERE u.thread_id=a.thread_id AND u.role='user' AND u.id<a.id ORDER BY u.id DESC LIMIT 1) AS req_at,
                     t.username, t.title FROM messages a LEFT JOIN threads t ON t.id=a.thread_id
                     WHERE a.role='assistant' {where} ORDER BY a.id DESC LIMIT ? OFFSET ?""", (*args, limit, offset))
    out = []
    for r in rows:
        area, status, ms, first = _area(r["meta"])
        out.append({"msg_id": r["id"], "thread_id": r["thread_id"], "ts": r["created"], "member": r["username"] or "", "area": area,
                    "status": status or "done", "ms": ms, "first_ms": first, "title": (r["title"] or "")[:120], "run_id": r["run_id"],
                    "request_chars": r["req_chars"] or 0, "response_chars": r["reply_chars"] or 0, "req_at": r["req_at"],
                    "href": href(tid, "reply", r["id"]) if tid else None})
    return out

def _credits_for(c, pairs):
    """Credits each turn used: ledger debits by that member between the request and the reply."""
    for p in pairs:
        if p.get("req_at") and p.get("ts"):
            v = _n(c, "SELECT -SUM(amount) FROM credit_ledger WHERE amount<0 AND ts BETWEEN ? AND ? AND (username=? OR ?='')",
                   (p["req_at"] - 1, p["ts"] + 5, p["member"], p["member"]))
            p["credits"] = round(float(v or 0), 2)
    return pairs

_SITES = {"sig": None, "by": {}}
def _sites_by_tenant():
    root = Path(config.DATA_DIR) / "sites"
    try: sig = root.stat().st_mtime_ns
    except OSError: return {}
    if _SITES["sig"] == sig: return _SITES["by"]
    by = {}
    for f in root.glob("*/site.json"):
        try: m = json.loads(f.read_text())
        except Exception: continue
        d = by.setdefault(m.get("tenant") or "", {"funnels": 0, "tools": 0})
        d["tools" if m.get("kind") == "tool" else "funnels"] += 1
    _SITES.update(sig=sig, by=by); return by

def _webinars():
    try:
        from . import webinar_system
        return webinar_system.by_tenant()
    except Exception: return {}

# D2 (20 Nov): one definition of a member's credits for every owner number (top tile, Credits section, finance tile, CSV).
# Spending rows in the ledger: v1 'debit'; v2 'debit' / 'hold' (negative) with 'release' / 'settle' giving part or all of a hold back.
USED_KINDS = ("debit", "hold", "release", "settle", "charge", "commit", "spend")
TOPUP_KINDS = ("topup", "top_up", "purchase")

def _start_allowance():
    """(plan, credits) a member's wallet opens with on first use: credits.balance() creates it on the default plan's monthly
    allowance, which is what Members and Client credits show for a member who hasn't spent anything yet."""
    try:
        from . import credits
        cfg = credits.config(); plan = cfg.get("default_plan") or "free"
        return plan, float(((cfg.get("plans") or {}).get(plan) or {}).get("monthly_credits") or 0)
    except Exception:
        return None, None

def wallet_view(c, kind, now=None):
    """D2: a member's credits, read-only, the same numbers credits.balance() gives Members / Client credits.
    Credits left = live lots (billing v2; expired lots count 0, as the wallet read does) or the wallet's cached balance (v1);
    a client workspace with no wallet yet shows the allowance it opens with. Used = spent since this cycle started
    (holds net of what was given back). None for workspaces that are never charged (only client workspaces pay)."""
    if kind != "client": return None
    now = now or time.time()
    w = _q(c, "SELECT * FROM credit_wallet WHERE id=1", one=True) if _has(c, "credit_wallet") else None
    if not w:
        plan, start = _start_allowance()
        if start is None: return None
        return {"opened": False, "plan": plan, "allowance": start, "allowance_left": start, "topup_left": 0.0, "balance": start,
                "used": 0.0, "used_all_time": 0.0, "topups": 0.0, "cycle_start": None, "cycle_end": None}
    a, tp = float(w.get("allowance_left") or 0), float(w.get("topup_left") or 0)
    if _has(c, "credit_lots") and _n(c, "SELECT COUNT(*) FROM credit_lots"):
        r = _q(c, "SELECT COALESCE(SUM(CASE WHEN source IN ('rollover','allowance') THEN remaining END),0) a, "
                  "COALESCE(SUM(CASE WHEN source NOT IN ('rollover','allowance') THEN remaining END),0) t FROM credit_lots "
                  "WHERE remaining<0 OR expires_at IS NULL OR expires_at>?", (now,), one=True) or {}
        a, tp = float(r.get("a") or 0), float(r.get("t") or 0)
    used = used_all = topups = 0.0
    if _has(c, "credit_ledger"):
        k = ",".join("?" * len(USED_KINDS))
        used = max(0.0, -float(_n(c, f"SELECT COALESCE(SUM(amount),0) FROM credit_ledger WHERE ts>=? AND kind IN ({k})", (w.get("cycle_start") or 0, *USED_KINDS)) or 0))
        used_all = max(0.0, -float(_n(c, f"SELECT COALESCE(SUM(amount),0) FROM credit_ledger WHERE kind IN ({k})", USED_KINDS) or 0))
        topups = float(_n(c, f"SELECT COALESCE(SUM(amount),0) FROM credit_ledger WHERE kind IN ({','.join('?' * len(TOPUP_KINDS))})", TOPUP_KINDS) or 0)
    return {"opened": True, "plan": w.get("plan"), "allowance": w.get("allowance"), "allowance_left": round(a, 1), "topup_left": round(tp, 1),
            "balance": round(a + tp, 1), "used": round(used, 1), "used_all_time": round(used_all, 1), "topups": round(topups, 1),
            "cycle_start": w.get("cycle_start"), "cycle_end": w.get("cycle_end")}

def summarise(t, now=None):
    now = now or time.time(); p = tenancy.db_path(t)
    base = {"id": t["id"], "name": t.get("name") or t["id"], "kind": t.get("kind"), "status": t.get("status"), "created": t.get("created"),
            "demo": is_demo(t), "test": tenancy.is_test(t), "sig": _sig(p), "at": now}
    if not Path(p).exists(): return {**base, "empty": True}
    with _ro(p) as c:
        users = _q(c, "SELECT username, role FROM users ORDER BY id")
        member = next((u["username"] for u in users if u["role"] == "owner"), users[0]["username"] if users else "")
        wv = wallet_view(c, t.get("kind"), now)
        daily_credits = _q(c, f"SELECT CAST((ts-?)/86400 AS INT) d, -SUM(amount) v FROM credit_ledger WHERE ts>? AND kind IN ({','.join('?' * len(USED_KINDS))}) GROUP BY d",
                           (now - 14 * DAY, now - 14 * DAY, *USED_KINDS))
        chats = _n(c, "SELECT COUNT(*) FROM messages WHERE role='user'")
        chats_24 = _n(c, "SELECT COUNT(*) FROM messages WHERE role='user' AND created>?", (now - DAY,))
        daily_chats = _q(c, "SELECT CAST((created-?)/86400 AS INT) d, COUNT(*) v FROM messages WHERE role='user' AND created>? GROUP BY d", (now - 14 * DAY, now - 14 * DAY))
        replies = _n(c, "SELECT COUNT(*) FROM messages WHERE role='assistant'")
        errors = _n(c, "SELECT COUNT(*) FROM messages WHERE role='assistant' AND (meta LIKE '%\"status\": \"error\"%' OR meta LIKE '%\"status\": \"failed\"%')")
        builds = _n(c, "SELECT COUNT(*) FROM deliverables")
        last = max([x for x in (_n(c, "SELECT MAX(created) FROM messages"), _n(c, "SELECT MAX(ts) FROM audit WHERE action NOT IN ('setting_changed')")) if x] or [t.get("created") or 0])
        feed = []
        for r in _q(c, f"SELECT ts, actor, action, target FROM audit WHERE action IN ({','.join('?' * len(FEED_ACTIONS))}) ORDER BY id DESC LIMIT ?", (*FEED_ACTIONS, FEED_PER_TENANT)):
            k, i = _ref_from_audit(r["action"], r["target"])
            feed.append({"ts": r["ts"], "member": r["actor"], "kind": r["action"], "what": f"{r['action'].replace('_', ' ')} {r['target'] or ''}".strip()[:120],
                         "href": href(t["id"], k, i), "ref": {"kind": k, "id": i} if k else None})
        # chat rows: the thread title only (pkg37: message bodies are private member content; the owner sees counts and titles)
        feed += [{"ts": r["created"], "member": r["username"] or member, "kind": "chat", "what": "chat: " + ((r["title"] or "").strip() or "untitled thread")[:90],
                  "href": href(t["id"], "thread", r["thread_id"]), "ref": {"kind": "thread", "id": r["thread_id"]}}
                 for r in _q(c, "SELECT m.created, m.thread_id, t.title, t.username FROM messages m LEFT JOIN threads t ON t.id=m.thread_id WHERE m.role='user' ORDER BY m.id DESC LIMIT ?", (FEED_PER_TENANT,))]
        feed += [{"ts": r["created"], "member": r["owner"] or member, "kind": "build", "what": "built: " + (r["title"] or r["skill"] or "")[:90],
                  "href": href(t["id"], "deliverable", r["id"]), "ref": {"kind": "deliverable", "id": r["id"]}}
                 for r in _q(c, "SELECT id, created, owner, title, skill FROM deliverables ORDER BY id DESC LIMIT 5")]
        log = _credits_for(c, _pairs(c, LOG_PER_TENANT, tid=t["id"]))
        q = {r["status"]: r["n"] for r in _q(c, "SELECT status, COUNT(*) n FROM queue GROUP BY status")}
        overdue = _n(c, "SELECT COUNT(*) FROM queue WHERE status='pending' AND created<?", (now - 2 * DAY,))
        # pkg37 approvals + blockers straight from the queue / ex_actions tables (reconcile() re-counts them to prove the tile)
        ex = {r["status"]: r["n"] for r in _q(c, "SELECT status, COUNT(*) n FROM ex_actions GROUP BY status")} if _has(c, "ex_actions") else None
        approvals = {"queue_pending": q.get("pending", 0), "queue_blocked": q.get("blocked_guardrail", 0),
                     "ex_awaiting": (ex or {}).get("awaiting", 0), "ex_running": (ex or {}).get("running", 0), "ex_failed": (ex or {}).get("failed", 0),
                     "ex_unknown": (ex or {}).get("unknown", 0), "ex_table": ex is not None, "queue_table": _has(c, "queue")}
        approvals["waiting"] = approvals["queue_pending"] + approvals["ex_awaiting"]
        # finance / capacity: say "unknown" when the source is missing rather than showing a 0 that looks like a fact
        jobs_q = _n(c, "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')") if _has(c, "jobs") else None
        goals_known = _has(c, "goal_runs")
        today = dt.date.today().isoformat()
        due = _n(c, "SELECT COUNT(*) FROM office_deals WHERE due<>'' AND due<=? AND stage NOT IN ('won','lost')", (today,))
        clients = _n(c, "SELECT COUNT(*) FROM client_profiles WHERE removed_at IS NULL")
        clients_known = _has(c, "client_profiles")
        goals = {r["status"]: r["n"] for r in _q(c, "SELECT status, COUNT(*) n FROM goal_runs GROUP BY status")}
        deals = {r["stage"]: r["n"] for r in _q(c, "SELECT stage, COUNT(*) n FROM office_deals GROUP BY stage")}
        agentic = _agentic(c)
        prof = _n(c, "SELECT COUNT(*) FROM audit WHERE action IN ('profile_saved','setup_step')") or _n(c, "SELECT COUNT(*) FROM profiles WHERE data LIKE '%offer%'")
        logins = _n(c, "SELECT COUNT(*) FROM audit WHERE action='login'")
    st = _sites_by_tenant().get(t["id"], {})
    steps = [("Account created", True), ("Business profile", bool(prof)), ("First chat", chats > 0),
             ("First build", builds > 0 or bool(st.get("funnels") or st.get("tools"))), ("First win (asset + funnel)", builds > 0 and bool(st.get("funnels") or st.get("tools")))]
    # D2: the finance tile and the credits block are the same wallet_view numbers (never two definitions of "credits left")
    finance = ({"known": True, "opened": wv["opened"], "plan": wv["plan"], "balance": wv["balance"], "used": wv["used"], "topups": wv["topups"],
                "cycle_end": wv["cycle_end"]} if wv
               else {"known": False, "plan": UNKNOWN, "balance": UNKNOWN, "used": UNKNOWN, "topups": UNKNOWN, "cycle_end": None,
                     "why": "this workspace isn't charged credits"})
    goals_running = (goals.get("running", 0) + goals.get("queued", 0)) if goals_known else UNKNOWN
    capacity = {"known": goals_known and jobs_q is not None, "users": len(users), "goals_running": goals_running,
                "jobs_waiting": jobs_q if jobs_q is not None else UNKNOWN, "clients": clients if clients_known else UNKNOWN}
    blockers = {"held_guardrail": q.get("blocked_guardrail", 0), "overdue_approvals": overdue, "ex_failed": approvals["ex_failed"], "ex_unknown": approvals["ex_unknown"],
                "goals_failed": (goals.get("failed", 0) + goals.get("error", 0)) if goals_known else UNKNOWN, "errors": errors}
    blockers["total"] = sum(v for v in blockers.values() if isinstance(v, int))
    return {**base, "member": member, "users": len(users), "last_active": last, "logins": logins,
            "approvals": approvals, "blockers": blockers, "finance": finance, "capacity": capacity,
            "credits": ({**wv, "daily": {int(r["d"]): round(r["v"] or 0, 2) for r in daily_credits}} if wv else None),
            "chats": chats, "chats_24h": chats_24, "replies": replies, "errors": errors, "builds": builds, "funnels": st.get("funnels", 0), "tools": st.get("tools", 0),
            "daily_chats": {int(r["d"]): r["v"] for r in daily_chats},
            "feed": feed, "log": log,
            "followups": {"awaiting_approval": q.get("pending", 0), "held_guardrail": q.get("blocked_guardrail", 0), "done": q.get("approved", 0) + q.get("sent", 0) + q.get("done", 0),
                          "rejected": q.get("rejected", 0), "overdue": overdue, "due": due},
            "onboarding": {"steps": [{"label": a, "done": b} for a, b in steps], "done": sum(1 for _, b in steps if b), "total": len(steps)},
            "fulfilment": {"clients": clients, "deliverables": builds, "goals_running": goals.get("running", 0) + goals.get("queued", 0),
                           "goals_done": goals.get("done", 0) + goals.get("finished", 0), "goals_failed": goals.get("failed", 0) + goals.get("error", 0)},
            "agentic": agentic, "deals": deals, "webinars": _webinars().get(t["id"], {})}

AGENTIC_KEYS = ("autopilot_running", "autopilot_paused", "autopilot_needs_you", "autopilot_stopped", "engine_active", "engine_done", "ads_waiting", "ads_done",
                "ads_failed", "undone", "actions_failed", "calls_reviewed", "reviews", "reviews_failed")
def _agentic(c):
    """t985u: the agentic work the command centre did not show: Autopilot jobs, goal-engine goals, ad actions, undone actions, call and work
    reviews. Counts only, straight from the workspace's own tables; a table that doesn't exist yet counts 0."""
    def by(table, col="status"):
        return {r["k"]: r["n"] for r in _q(c, f"SELECT {col} k, COUNT(*) n FROM {table} GROUP BY {col}")} if _has(c, table) else {}
    bj, ge, ma, ac = by("brain_jobs"), by("ge_goals"), by("meta_actions"), by("actions")
    rv = {r["k"]: r["n"] for r in _q(c, "SELECT status k, COUNT(*) n FROM runs WHERE agent='reviewer' GROUP BY status")}
    done = ("done", "completed", "finished")
    return {"autopilot_running": bj.get("running", 0), "autopilot_paused": bj.get("paused", 0), "autopilot_needs_you": bj.get("blocked", 0) + bj.get("needs_member", 0),
            "autopilot_stopped": bj.get("stopped", 0),
            "engine_active": sum(n for k, n in ge.items() if k not in done + ("cancelled", "canceled", "failed", "rejected", "expired", "stopped")),
            "engine_done": sum(ge.get(k, 0) for k in done),
            "ads_waiting": ma.get("awaiting", 0) + ma.get("pending", 0), "ads_done": ma.get("done", 0), "ads_failed": ma.get("failed", 0),
            "undone": ac.get("rolled_back", 0), "actions_failed": ac.get("failed", 0),
            "calls_reviewed": _n(c, "SELECT COUNT(*) FROM calls") if _has(c, "calls") else 0,
            "reviews": rv.get("done", 0), "reviews_failed": rv.get("error", 0)}

def _members():
    return [t for t in tenancy.all_tenants() if t.get("kind") != "owner" and not t.get("legacy")]

def _path(t):
    """tenant.db path without tenancy.tenant_dir's mkdir/chmod (two syscalls per workspace per scan at 5k workspaces)."""
    if t.get("legacy"):
        from . import db
        return Path(db.DB)
    if not tenancy.ID_RX.match(t.get("id") or ""): raise tenancy.TenantError("bad tenant id")
    return Path(config.DATA_DIR) / "tenants" / t["id"] / "tenant.db"

def refresh(budget=BUDGET_S, force=False, new_only=False):
    """Re-summarise changed workspaces within the time budget. Returns how many are still stale.
    new_only: just workspaces not yet in the cache (the bg loop is fresh and handles changes)."""
    t0 = time.time(); stale = 0; ts = _members(); ids = {t["id"] for t in ts}; skipped = set()
    with _L:
        gone = [k for k in _CACHE if k not in ids]
        for k in gone: _CACHE.pop(k, None)
        if gone: _VER[0] += 1
    for t in sorted(ts, key=lambda t: (t["id"] in _CACHE, -(t.get("created") or 0))):   # never-seen first, then newest
        cur = _CACHE.get(t["id"])
        if new_only and cur: break                      # sorted: everything after this is already cached
        if t.get("status") != "active":
            if cur and cur.get("inactive") and cur.get("status") == t.get("status"): continue
            with _L: _CACHE[t["id"]] = {"id": t["id"], "name": t.get("name") or t["id"], "status": t.get("status"), "demo": is_demo(t), "inactive": True, "created": t.get("created")}; _VER[0] += 1
            continue
        if cur and not force and cur.get("sig") == _sig(_path(t)) and cur.get("status") == t.get("status"): continue
        if budget is not None and time.time() - t0 > budget: stale += 1; skipped.add(t["id"]); continue
        try: s = summarise(t)
        except Exception as e: s = {"id": t["id"], "name": t.get("name") or t["id"], "error": type(e).__name__, "demo": is_demo(t), "at": time.time()}
        with _L: _CACHE[t["id"]] = s; _VER[0] += 1
    if not new_only:   # a full pass knows exactly which changed workspaces it could not reach: those tiles are labelled stale
        _STALE.clear(); _STALE.update(skipped)
    return stale

def _bg_loop():
    while True:
        try: refresh(budget=None)
        except Exception: pass
        _BG["last"] = time.time(); time.sleep(8)

def _ensure_bg():
    if _BG["t"] is None or not _BG["t"].is_alive():
        _BG["t"] = threading.Thread(target=_bg_loop, daemon=True, name="owner-command-refresh"); _BG["t"].start()

def _owner_db():
    for t in tenancy.all_tenants():
        if t.get("kind") == "owner": return tenancy.db_path(t)
    from . import db
    return Path(db.DB)

def pipeline(cache):
    """Platform sales pipeline: lead -> qualified -> booked -> member -> onboarded, one row per person."""
    people = []
    try:
        with _ro(_owner_db()) as c:
            for r in _q(c, "SELECT id, name, email, tier, status, score, created, demo FROM leads ORDER BY created DESC LIMIT 500"):
                st = (r["status"] or "").lower(); tier = (r["tier"] or "").lower()
                stage = "booked" if st in ("booked", "call_booked") else "qualified" if (st == "qualified" or tier in ("hot", "warm")) else "lead"
                people.append({"name": r["name"] or r["email"] or f"lead {r['id']}", "stage": stage, "source": "lead form", "ts": r["created"], "demo": bool(r["demo"]), "detail": f"score {r['score']}" if r["score"] is not None else ""})
            for r in _q(c, "SELECT name, stage, updated FROM office_deals WHERE stage IN ('call_booked','proposal') ORDER BY updated DESC LIMIT 200"):
                people.append({"name": r["name"], "stage": "booked", "source": "pipeline", "ts": r["updated"], "demo": (r["name"] or "").upper().startswith("DEMO"), "detail": r["stage"].replace("_", " ")})
    except Exception: pass
    try:
        for r in tenancy.reg_exec("SELECT name, email, status, created FROM access_requests ORDER BY created DESC LIMIT 500"):
            st = (r["status"] or "pending").lower()
            if st in ("pending", "new", "approved"):
                people.append({"name": r["name"] or "(no name)", "stage": "qualified" if st == "approved" else "lead", "source": "access request", "ts": r["created"], "demo": False, "detail": st})
    except Exception: pass
    for s in cache.values():
        if s.get("inactive") or s.get("error"): continue
        ob = s.get("onboarding") or {}
        people.append({"name": s.get("member") or s["id"], "workspace": s["name"], "tid": s["id"], "stage": "onboarded" if ob.get("done") == ob.get("total") and ob.get("total") else "member",
                       "source": "signup", "ts": s.get("created"), "demo": s.get("demo"), "detail": f"{ob.get('done', 0)}/{ob.get('total', 0)} onboarding"})
    order = ["lead", "qualified", "booked", "member", "onboarded"]
    counts = {k: sum(1 for p in people if p["stage"] == k) for k in order}
    people.sort(key=lambda p: -(p.get("ts") or 0))
    return {"stages": order, "counts": counts, "people": people[:300], "total_people": len(people)}

def _signups(now):
    try:
        rows = tenancy.reg_exec("SELECT username, tid, via, created FROM signups WHERE created>? ORDER BY created DESC", (now - 14 * DAY,))
    except Exception: rows = []
    return rows

def build(now=None):
    """Memoised: re-aggregates only when the cache changed or the last result is older than MEMO_S."""
    _ensure_bg(); t = time.time()
    stale = refresh(new_only=True) if t - _BG["last"] < BG_FRESH_S else refresh()
    m = _MEMO
    if now is None and m["out"] is not None and m["ver"] == _VER[0] and t - m["at"] < MEMO_S:
        return _label_freshness(dict(m["out"], stale=stale), t, cache_hit=True, memo_at=m["at"])
    ver = _VER[0]; out = _build(now or t, stale)
    if now is None: _MEMO.update(ver=ver, at=t, out=out)
    return _label_freshness(dict(out), now or t, cache_hit=False, memo_at=t)

TILES = ("totals", "followups", "fulfilment", "approvals", "blockers", "finance", "capacity", "pipeline", "webinars", "reporting")

def _label_freshness(out, now, cache_hit, memo_at):
    """pkg37: every tile and member row says when its numbers were read (as_of) and whether that is stale. Cached output is
    labelled source='cache' and cache_hit; it is never presented as a fresh read. Called on every request, memo hit or not."""
    members = []
    for m in out.get("members") or []:
        as_of = m.get("as_of"); members.append(dict(m, stale=_stale(as_of, now, m.get("id")), source="cache"))
    out["members"] = members
    ages = [m["as_of"] for m in members if m.get("as_of")]
    oldest = min(ages) if ages else out.get("generated")
    any_stale = any(m["stale"] for m in members) or bool(out.get("stale"))
    for k in TILES:
        tile = out.get(k)
        if isinstance(tile, dict): out[k] = dict(tile, as_of=oldest, stale=any_stale, source="cache")
    out["freshness"] = {"generated": out.get("generated"), "served_at": now, "cache_hit": cache_hit, "memo_age_s": round(max(0.0, now - memo_at), 2),
                        "oldest_as_of": oldest, "stale_workspaces": int(out.get("stale") or 0) + len([m for m in members if m["stale"] and not m.get("inactive")]),
                        "stale": any_stale, "stale_after_s": STALE_S,
                        "label": ("CACHED" + (" (stale)" if any_stale else "")) if cache_hit else ("LIVE READ" if not any_stale else "PARTLY STALE")}
    return out

def _build(now, stale):
    with _L: cache = dict(_CACHE)
    live = [s for s in cache.values() if not s.get("inactive") and not s.get("error") and not s.get("empty")]
    real = [s for s in live if not s.get("demo")]
    feed = sorted((dict(e, tid=s["id"], workspace=s["name"], demo=s.get("demo")) for s in live for e in s.get("feed") or []), key=lambda e: -(e["ts"] or 0))[:120]
    sig = _signups(now)
    feed = sorted(feed + [{"ts": r["created"], "member": r["username"], "kind": "signup", "what": f"signed up via {r.get('via') or 'invite'}", "tid": r["tid"],
                           "workspace": (cache.get(r["tid"]) or {}).get("name", r["tid"]), "demo": (cache.get(r["tid"]) or {}).get("demo", False)} for r in sig[:50]],
                  key=lambda e: -(e["ts"] or 0))[:120]
    log = sorted((dict(e, tid=s["id"], workspace=s["name"], demo=s.get("demo")) for s in live for e in s.get("log") or []), key=lambda e: -(e["ts"] or 0))[:60]
    members = []
    for s in sorted(cache.values(), key=lambda s: -(s.get("last_active") or s.get("created") or 0)):
        members.append({k: s.get(k) for k in ("id", "name", "member", "demo", "test", "status", "created", "last_active", "chats", "chats_24h", "builds", "funnels", "tools", "errors", "inactive", "error")}
                       | {"credits": s.get("credits"), "onboarding": s.get("onboarding"), "followups": s.get("followups"), "fulfilment": s.get("fulfilment"), "agentic": s.get("agentic"),
                          "approvals": s.get("approvals"), "blockers": s.get("blockers"), "finance": s.get("finance"), "capacity": s.get("capacity"),
                          "as_of": s.get("at"), "stale": _stale(s.get("at"), now, s["id"]), "source": "cache"})
    # P9 addendum O1/O5: every total and tile below counts real member workspaces only; demo and test workspaces are still listed
    # (labelled) in feed / log / members above, but never add to the owner's numbers.
    n_test = sum(1 for s in live if s.get("test") and not s.get("demo"))
    live = [s for s in live if not s.get("demo") and not s.get("test")]; real = live
    def tot(f): return round(sum(f(s) or 0 for s in live), 1)
    days = [(dt.date.fromtimestamp(now) - dt.timedelta(days=13 - i)).isoformat() for i in range(14)]
    def series(key):
        out = [0.0] * 14
        for s in live:
            for d, v in (s.get(key) or {}).items():
                i = int(d)
                if 0 <= i < 14: out[i] += v
        return [round(x, 1) for x in out]
    sday = [0] * 14
    for r in sig:
        i = int((r["created"] - (now - 14 * DAY)) // DAY)
        if 0 <= i < 14: sday[i] += 1
    fu = {k: int(tot(lambda s, k=k: (s.get("followups") or {}).get(k))) for k in ("due", "awaiting_approval", "held_guardrail", "done", "overdue", "rejected")}
    ful = {k: int(tot(lambda s, k=k: (s.get("fulfilment") or {}).get(k))) for k in ("clients", "deliverables", "goals_running", "goals_done", "goals_failed")}
    agentic = {k: int(tot(lambda s, k=k: (s.get("agentic") or {}).get(k))) for k in AGENTIC_KEYS}
    totals = {"members": len([s for s in cache.values() if not s.get("inactive")]), "real_members": len(real),
              "demo_members": sum(1 for s in cache.values() if s.get("demo") and not s.get("inactive")), "test_members": n_test,
              "active_24h": sum(1 for s in live if (s.get("last_active") or 0) > now - DAY), "active_7d": sum(1 for s in live if (s.get("last_active") or 0) > now - 7 * DAY),
              "chats": int(tot(lambda s: s.get("chats"))), "chats_24h": int(tot(lambda s: s.get("chats_24h"))), "replies": int(tot(lambda s: s.get("replies"))),
              "errors": int(tot(lambda s: s.get("errors"))), "builds": int(tot(lambda s: s.get("builds"))), "funnels": int(tot(lambda s: s.get("funnels"))),
              "credits_used": tot(lambda s: (s.get("credits") or {}).get("used")), "credits_balance": tot(lambda s: (s.get("credits") or {}).get("balance")),
              "credits_topups": tot(lambda s: (s.get("credits") or {}).get("topups")), "signups_14d": len(sig),
              # D2: credits_balance = credits left across real members' wallets; credits_used = what they spent this cycle. Same
              # per-member wallet_view numbers as the Credits section and the finance tile; demo and test workspaces excluded.
              "credits_wallets": sum(1 for s in live if s.get("credits")),
              "credits_not_opened": sum(1 for s in live if (s.get("credits") or {}).get("opened") is False)}
    lat = sorted(e["ms"] for e in log if isinstance(e.get("ms"), (int, float)))
    def tile_sum(key, fields):
        """Sum a per-member tile; a field is 'unknown' when no live workspace knows it, and the tile says how many do."""
        out = {}
        for f in fields:
            vals = [(s.get(key) or {}).get(f) for s in live]
            nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
            out[f] = (round(sum(nums), 1) if nums else UNKNOWN)
        out["known_workspaces"] = sum(1 for s in live if (s.get(key) or {}).get("known", True)); out["workspaces"] = len(live)
        return out
    approvals = tile_sum("approvals", ("queue_pending", "queue_blocked", "ex_awaiting", "ex_running", "ex_failed", "ex_unknown", "waiting"))
    blockers = tile_sum("blockers", ("held_guardrail", "overdue_approvals", "ex_failed", "ex_unknown", "goals_failed", "errors", "total"))
    finance = tile_sum("finance", ("balance", "used", "topups")); finance["known"] = finance["known_workspaces"] > 0
    capacity = tile_sum("capacity", ("users", "goals_running", "jobs_waiting", "clients")); capacity["known"] = capacity["known_workspaces"] > 0
    if not finance["known"]: finance["why"] = "no real member workspace pays credits yet"
    if not capacity["known"]: capacity["why"] = "no workspace reports goal runs and a job queue yet"
    return {"generated": now, "stale": stale, "totals": totals, "feed": feed, "log": log, "members": members[:500], "members_total": len(members),
            "pipeline": pipeline(cache), "followups": fu, "fulfilment": ful, "agentic": agentic, "approvals": approvals, "blockers": blockers, "finance": finance, "capacity": capacity,
            "webinars": {k: sum(int((s.get("webinars") or {}).get(k) or 0) for s in live) for k in ("webinars", "registrants", "attended", "offer_clicks", "bought", "demo_registrants")},
            "reporting": {"days": days, "chats": series("daily_chats"), "credits": series("daily_credits_x"), "signups": sday,
                          "p50_ms": lat[len(lat) // 2] if lat else None, "p95_ms": lat[int(len(lat) * .95) - 1] if len(lat) > 1 else (lat[0] if lat else None),
                          "error_rate": round(totals["errors"] / totals["replies"], 4) if totals["replies"] else 0},
            "refresh_secs": 10}

def _fix_credit_series(out):
    """credits per day: summed from each workspace's ledger buckets."""
    with _L: cache = dict(_CACHE)
    arr = [0.0] * 14
    for s in cache.values():
        for d, v in ((s.get("credits") or {}).get("daily") or {}).items():
            if 0 <= int(d) < 14: arr[int(d)] += v
    out["reporting"]["credits"] = [round(x, 1) for x in arr]; return out

def providers():
    """pkg37: connection state per executor area for the platform owner's workspace, from exec_hub.all_status / connections.status.
    States: connected | partial (some fields set, not all required) | setup_required | revoked | refresh_failed. Field NAMES and
    set/unset flags only: no values, no OAuth account identity, so the summary can never leak a secret. Partial never shows green."""
    try:
        from . import exec_hub as hub, connections
        st = hub.all_status()
    except Exception:
        return {"known": False, "why": "connection status could not be read just now", "areas": [], "counts": {}, "all_connected": False, "as_of": time.time()}
    areas = []
    for a in st:
        fields = a.get("fields") or []
        req = [f for f in fields if f.get("required", True)]; have = [f for f in req if f.get("set")]
        try: flag = connections._flag(a["conn"])
        except Exception: flag = None
        if flag in ("revoked", "refresh_failed"): state = flag
        elif a.get("connected"): state = "connected"
        elif have: state = "partial"
        else: state = "setup_required"
        lt = a.get("last_test")
        areas.append({"id": a["id"], "label": a["label"], "conn": a["conn"], "conn_label": a.get("conn_label"), "state": state, "mode": a.get("mode"),
                      "mode_label": a.get("mode_label"), "live_on": bool(a.get("live_on")), "practice_on": bool(a.get("practice_on")), "spend": bool(a.get("spend")),
                      "fields_set": len(have), "fields_required": len(req), "missing": [f.get("label") or f["id"] for f in req if not f.get("set")],
                      "last_test_ok": lt.get("ok") if isinstance(lt, dict) else None, "green": state == "connected"})
    counts = {k: sum(1 for x in areas if x["state"] == k) for k in ("connected", "partial", "setup_required", "revoked", "refresh_failed")}
    all_ok = bool(areas) and all(x["green"] for x in areas)
    return {"known": True, "areas": areas, "counts": counts, "all_connected": all_ok,
            "label": "ALL CONNECTED" if all_ok else f"{counts['connected']}/{len(areas)} connected", "as_of": time.time()}

def _direct_counts(c):
    q = {r["status"]: r["n"] for r in _q(c, "SELECT status, COUNT(*) n FROM queue GROUP BY status")}
    ex = {r["status"]: r["n"] for r in _q(c, "SELECT status, COUNT(*) n FROM ex_actions GROUP BY status")} if _has(c, "ex_actions") else {}
    return {"queue_pending": q.get("pending", 0), "queue_blocked": q.get("blocked_guardrail", 0), "ex_awaiting": ex.get("awaiting", 0),
            "ex_running": ex.get("running", 0), "ex_failed": ex.get("failed", 0), "ex_unknown": ex.get("unknown", 0)}

def reconcile(out, budget=RECONCILE_BUDGET_S, now=None):
    """pkg37 self-check: re-count approvals straight from each workspace's queue / ex_actions tables and compare with the tile.
    Any difference flags reconciled=false (with the exact rows) instead of letting a cached tile pass as the truth. Budgeted:
    workspaces it did not reach are listed as unchecked, and the aggregate is only 'reconciled' when every live workspace matched."""
    now = now or time.time(); t0 = time.time(); mism, checked, unchecked = [], 0, []
    with _L: cache = dict(_CACHE)
    live = [s for s in cache.values() if not s.get("inactive") and not s.get("error") and not s.get("empty")]
    for s in sorted(live, key=lambda s: -(s.get("last_active") or 0)):
        if time.time() - t0 > budget: unchecked.append(s["id"]); continue
        t = tenancy.get(s["id"])
        if not t: unchecked.append(s["id"]); continue
        try:
            with _ro(tenancy.db_path(t)) as c: direct = _direct_counts(c)
        except Exception: unchecked.append(s["id"]); continue
        checked += 1; tile = s.get("approvals") or {}
        for k, v in direct.items():
            if tile.get(k) != v: mism.append({"tid": s["id"], "field": k, "tile": tile.get(k), "direct": v})
    ok = not mism and not unchecked
    res = {"reconciled": ok, "checked": checked, "of": len(live), "unchecked": unchecked[:50], "mismatches": mism[:50], "at": now,
           "budget_s": budget, "label": "RECONCILED" if ok else ("MISMATCH" if mism else f"PARTIAL ({checked}/{len(live)} checked)")}
    for k in ("approvals", "blockers"):
        if isinstance(out.get(k), dict): out[k] = dict(out[k], reconciled=ok, reconciliation=res)
    out["reconciliation"] = res
    return out

def own_queue():
    """P9 addendum O1: the owner's own approval queue counted with exactly the filter #/queue (GET /api/queue) uses, so the command
    centre's "your queue" number always equals what the Queue screen lists. The cross-workspace tiles are members' own queues: each
    member approves their own drafts in their workspace, so those never appear on the owner's #/queue."""
    from . import db, live_ops
    where = ["status!='archived_demo'"]
    if live_ops.real() and not db.is_tenant_db(): where.append("COALESCE(demo,0)=0")
    try: rows = db.q("SELECT status, COUNT(*) n FROM queue WHERE " + " AND ".join(where) + " GROUP BY status")
    except Exception: return None
    q = {r["status"]: r["n"] for r in rows}
    try: over = db.q("SELECT COUNT(*) n FROM queue WHERE status='pending' AND created<? AND " + " AND ".join(where), (time.time() - 2 * DAY,))[0]["n"]
    except Exception: over = 0
    return {"pending": q.get("pending", 0), "held": q.get("blocked_guardrail", 0), "overdue": over, "href": "#/queue"}

@router.get("/api/owner/command")
def command(u=Depends(R("usage_admin"))):
    _owner_only(); _role_ok(u); t0 = time.time()
    out = reconcile(_fix_credit_series(build()))
    out["providers"] = providers()
    out["own_queue"] = own_queue()
    try: from . import media_providers as _mp; out["ai_images"] = _mp.xai_status()
    except Exception: out["ai_images"] = None
    try: from . import media_video as _mv; out["ai_video"] = _mv.status()
    except Exception: out["ai_video"] = None
    out["privacy"] = {"scope": "owner", "message_bodies": False, "private_memory": False, "note": "counts, titles and links only; member chat and memory stay in the member workspace"}
    out["ms"] = round((time.time() - t0) * 1000, 1); return out

_LOGMEMO = {"ver": -1, "rows": [], "areas": []}
def _all_log():
    """Every cached request/response, newest first, plus the area list: rebuilt only when the cache changed."""
    if _LOGMEMO["ver"] != _VER[0]:
        with _L: ver = _VER[0]; cache = dict(_CACHE)
        rows = sorted((dict(e, tid=s["id"], workspace=s["name"], demo=s.get("demo"),
                            _hay=(e.get("title", "") + " " + e.get("area", "") + " " + e.get("member", "") + " " + (s.get("name") or "")).lower())
                       for s in cache.values() for e in s.get("log") or []), key=lambda e: -(e["ts"] or 0))
        _LOGMEMO.update(ver=ver, rows=rows, areas=sorted({e["area"] for e in rows}))
    return _LOGMEMO["rows"], _LOGMEMO["areas"]

@router.get("/api/owner/command/log")
def command_log(q: str = "", area: str = "", status: str = "", tid: str = "", thread_id: int = 0, page: int = Query(1, ge=1), per: int = Query(25, ge=1, le=100), u=Depends(R("usage_admin"))):
    """Agent activity log (owner scope: thread titles, areas, timing, credits and links; never message bodies).
    One workspace: full history from its db (paginated; q matches the thread title or member). All workspaces: the recent window from the cache."""
    _owner_only(); _role_ok(u)
    if tid:
        t = tenancy.get(tid)
        if not t or t.get("kind") == "owner": raise HTTPException(404, "No such member workspace")
        where, args = "", []
        if q: where += " AND (t.title LIKE ? OR t.username LIKE ?)"; args += [f"%{q}%", f"%{q}%"]
        if thread_id: where += " AND a.thread_id=?"; args.append(thread_id)
        with _ro(tenancy.db_path(t)) as c:
            total = _n(c, f"SELECT COUNT(*) FROM messages a LEFT JOIN threads t ON t.id=a.thread_id WHERE a.role='assistant' {where}", tuple(args))
            rows = _credits_for(c, _pairs(c, per, (page - 1) * per, where, tuple(args), tid=t["id"]))
        rows = [dict(r, tid=t["id"], workspace=t.get("name") or t["id"], demo=is_demo(t)) for r in rows]
        if area: rows = [r for r in rows if r["area"] == area]
        if status: rows = [r for r in rows if r["status"] == status]
        return {"rows": rows, "total": total, "page": page, "per": per, "scope": "workspace"}
    build()
    rows, areas = _all_log()
    if thread_id: rows = [r for r in rows if r.get("thread_id") == thread_id]
    ql = q.lower()
    if ql: rows = [r for r in rows if ql in r["_hay"]]
    if area: rows = [r for r in rows if r["area"] == area]
    if status: rows = [r for r in rows if r["status"] == status]
    return {"rows": [{k: v for k, v in r.items() if k != "_hay"} for r in rows[(page - 1) * per: page * per]], "total": len(rows), "page": page, "per": per, "areas": areas, "scope": f"latest {LOG_PER_TENANT} per workspace"}

@router.get("/api/owner/command/log/{tid}/{msg_id}")
def command_log_item(tid: str, msg_id: int, u=Depends(R("usage_admin"))):
    """One agent turn, owner scope: thread title, member, area, timing, credits, tool step labels and sizes. pkg37: the request and
    reply TEXT are the member's private content and are not returned here (they live in the member's own workspace)."""
    _owner_only(); _role_ok(u)
    t = tenancy.get(tid)
    if not t or t.get("kind") == "owner": raise HTTPException(404, "No such member workspace")
    with _ro(tenancy.db_path(t)) as c:
        a = _q(c, "SELECT id, thread_id, LENGTH(text) AS chars, meta, created, run_id FROM messages WHERE id=? AND role='assistant'", (msg_id,), one=True)
        if not a: raise HTTPException(404, "No such reply")
        u_ = _q(c, "SELECT LENGTH(text) AS chars, created FROM messages WHERE thread_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (a["thread_id"], msg_id), one=True) or {}
        th = _q(c, "SELECT username, title FROM threads WHERE id=?", (a["thread_id"],), one=True) or {}
        p = _credits_for(c, [{"req_at": u_.get("created"), "ts": a["created"], "member": th.get("username") or ""}])[0]
    area, status, ms, first = _area(a["meta"])
    try: steps = [e.get("label") for e in json.loads(a["meta"] or "{}").get("events") or [] if e.get("t") == "step" and e.get("label")]
    except Exception: steps = []
    return {"tid": tid, "workspace": t.get("name") or tid, "demo": is_demo(t), "member": th.get("username"), "thread": th.get("title"), "thread_id": a["thread_id"], "msg_id": msg_id,
            "request_chars": u_.get("chars") or 0, "requested_at": u_.get("created"), "response_chars": a["chars"] or 0, "answered_at": a["created"],
            "area": area, "status": status or "done", "ms": ms, "first_ms": first, "credits": p.get("credits"), "steps": list(dict.fromkeys(steps))[:30],
            "run_id": a["run_id"], "href": href(tid, "reply", msg_id), "thread_href": href(tid, "thread", a["thread_id"]),
            "run_href": href(tid, "run", a["run_id"]), "privacy": "owner scope: titles, counts and timing only; no message bodies"}

# pkg37: the one place every activity href resolves. Titles, kinds, statuses and timestamps only: never bodies, payloads or memory.
_ARTIFACT_SQL = {
    "thread": ("SELECT id, title, username AS member, created, archived AS status FROM threads WHERE id=?", int),
    "reply": ("SELECT id, thread_id, created, run_id FROM messages WHERE id=? AND role='assistant'", int),
    "run": ("SELECT id, title, agent, status, started AS created, finished FROM runs WHERE id=?", int),
    "deliverable": ("SELECT id, title, skill, owner AS member, created, run_id FROM deliverables WHERE id=?", int),
    "queue": ("SELECT id, kind, channel, status, created, decided, run_id FROM queue WHERE id=?", int),
    "goal": ("SELECT id, kind, status, created, finished, username AS member FROM goal_runs WHERE id=?", str),
    "ex_action": ("SELECT id, area, op, status, mode, created, qid FROM ex_actions WHERE id=?", str),
    "deal": ("SELECT id, name AS title, stage AS status, updated AS created FROM office_deals WHERE id=?", str),
}
_NEVER = ("text", "body", "payload", "input", "output", "trace", "markdown", "request", "goal", "summary", "result", "fact", "message", "answers")

@router.get("/api/owner/command/artifact/{tid}/{kind}/{ident}")
def command_artifact(tid: str, kind: str, ident: str, u=Depends(R("usage_admin"))):
    _owner_only(); _role_ok(u)
    if kind not in _ARTIFACT_SQL: raise HTTPException(404, "No such artifact kind")
    t = tenancy.get(tid)
    if not t or t.get("kind") == "owner": raise HTTPException(404, "No such member workspace")
    sql, cast = _ARTIFACT_SQL[kind]
    try: key = cast(ident)
    except (TypeError, ValueError): raise HTTPException(404, "No such artifact")
    with _ro(tenancy.db_path(t)) as c:
        r = _q(c, sql, (key,), one=True)
        if not r: raise HTTPException(404, "No such artifact")
        if kind == "thread": r["messages"] = _n(c, "SELECT COUNT(*) FROM messages WHERE thread_id=?", (key,)); r["status"] = "archived" if r.get("status") else "open"
        if kind == "reply":
            th = _q(c, "SELECT title, username FROM threads WHERE id=?", (r["thread_id"],), one=True) or {}
            r["title"] = th.get("title"); r["member"] = th.get("username"); r["thread_href"] = href(tid, "thread", r["thread_id"])
    out = {k: v for k, v in r.items() if k not in _NEVER}
    out["title"] = (out.get("title") or "")[:160] or None
    out.update(kind=kind, tid=tid, workspace=t.get("name") or tid, demo=is_demo(t), exists=True, href=href(tid, kind, ident),
               privacy="owner scope: title, kind, status and timing only")
    if out.get("run_id"): out["run_href"] = href(tid, "run", out["run_id"])
    if out.get("qid"): out["queue_href"] = href(tid, "queue", out["qid"])
    return out

# attribution-v1: owner-only verification view. Members see one honest label per citation; this shows the TRUE source behind each one.
@router.get("/api/owner/attribution/sources")
def attribution_sources(u=Depends(R("usage_admin"))):
    _owner_only()
    from . import attribution
    rows = attribution.sources_table()
    return {"labels": attribution.GROUP_NOTE, "rows": rows,
            "rule": "MBang's own lessons, calls and signed SOPs show as 'MBang programme'. Library and outside material is never labelled as MBang's teaching."}

@router.get("/api/owner/attribution/{tid}")
def attribution_tenant(tid: str, limit: int = 50, u=Depends(R("usage_admin"))):
    _owner_only()
    from . import attribution
    t = tenancy.get(tid)
    if not t or t.get("kind") == "owner": raise HTTPException(404, "No such member workspace")
    out = []
    with _ro(tenancy.db_path(t)) as c:
        try: rows = _q(c, "SELECT id, at, scope, ref_key, member, internal FROM attribution_log ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),))
        except sqlite3.OperationalError: rows = []
    for r in rows:
        mem = json.loads(r["member"] or "[]"); real = json.loads(r["internal"] or "[]")
        out.append({"id": r["id"], "at": r["at"], "scope": r["scope"], "key": r["ref_key"],
                    "pairs": [{"member_sees": m, "true_source": i} for m, i in zip(mem, real)],
                    "member_leaks": attribution.leaks(json.dumps(mem))})
    return {"tid": tid, "workspace": t.get("name") or tid, "demo": is_demo(t), "entries": out}

@router.get("/api/owner/command/export.csv")
def command_export(u=Depends(R("usage_admin"))):
    _owner_only(); _role_ok(u); d = build(); buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["workspace_id", "workspace", "member", "demo", "created_utc", "last_active_utc", "chats", "builds", "funnels", "credits_used_this_cycle", "credits_left",
                "onboarding_done", "onboarding_total", "followups_awaiting", "followups_overdue", "clients"])
    iso = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if x else ""
    for m in d["members"]:
        c, o, f, fl = m.get("credits") or {}, m.get("onboarding") or {}, m.get("followups") or {}, m.get("fulfilment") or {}
        w.writerow([m["id"], m["name"], m.get("member") or "", "yes" if m.get("demo") else "", iso(m.get("created")), iso(m.get("last_active")), m.get("chats") or 0, m.get("builds") or 0,
                    m.get("funnels") or 0, c.get("used", 0), c.get("balance", 0), o.get("done", 0), o.get("total", 0), f.get("awaiting_approval", 0), f.get("overdue", 0), fl.get("clients", 0)])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="owner_command_centre.csv"'})


# ------------------------------------------------------------------ hardening2: ad-spend safety (kill switch + caps)
@router.get("/api/owner/ad-safety")
def ad_safety(u=Depends(R("usage_admin"))):
    _owner_only()
    from . import spend_guard as SG
    c = SG.config_all()
    return {"frozen_all": bool(c.get("frozen")), "caps_all": {**SG.DEFAULT_CAPS, **(c.get("caps") or {})}, "defaults": SG.DEFAULT_CAPS,
            "limits": SG.CAP_LIMITS, "tenants": c.get("tenants") or {}, "audit": SG.global_audit_tail(100)}

@router.post("/api/owner/ad-safety")
def ad_safety_set(p: dict, u=Depends(R("usage_admin"))):
    """Owner kill switch + caps. {"frozen_all": true} stops every ad write on the platform at once (checked again at execution)."""
    _owner_only()
    if (u or {}).get("role") != "owner": raise HTTPException(403, "Only the owner can change ad safety settings")
    from . import spend_guard as SG
    try:
        SG.set_config(u.get("username") or "owner", via="owner_ui", frozen_all=p.get("frozen_all"), caps_all=p.get("caps_all"), tenant=p.get("tenant"),
                      tenant_frozen=p.get("tenant_frozen"), tenant_caps=p.get("tenant_caps"))
    except (ValueError, TypeError) as e: raise HTTPException(400, str(e))
    return ad_safety(u)


@router.get("/api/owner/billing/commas")
def membership_activity(response: Response, u=Depends(R("usage_admin"))):
    """Only an authenticated platform owner can inspect membership progress."""
    from . import commas_activity
    _owner_only()
    _role_ok(u)
    if u.get("demo"):
        raise HTTPException(403, "Unavailable in previews")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return commas_activity.recent()
    except (sqlite3.Error, ValueError, OSError):
        raise HTTPException(503, "Membership activity is unavailable. Try again shortly.") from None
