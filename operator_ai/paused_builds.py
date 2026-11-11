"""Phase 2: priced builds (funnel_build, webinar_build) at 0 credits pause instead of failing, and resume after a top-up.

A build holds its worst-case credits BEFORE any work starts (usage.billed, HOLD_AT), so it can never run dry halfway. When that hold is
refused (usage.OutOfCredits) the member's answers are kept here as a paused build ("Paused, nothing lost. About N credits to finish.").
resume_paused() runs from credits.fulfil (a top-up), the ops worker tick (allowance refresh, grant, auto-refill) and the creative-job
resume hook. Each paused build is claimed exactly once (a claim token written with WHERE status='paused' and read back, safe across
processes), and the build's hold is keyed by the paused id, so a second resume can't charge twice. A dispute (PaymentsFrozen) is never
a pause: it stays a refusal until resolved. Every pause and resume is audited.
"""
import importlib, json, secrets, threading, time, contextvars

from . import db

# action -> (module, function). The function is called as fn(user, answers, thread_id=..., **extra) and returns the site meta.
BUILDERS = {
    "webinar_build": ("operator_ai.webinarrun", "build"),
    "funnel_build": ("operator_ai.vslfunnel", "build"),
}
LABEL = {"webinar_build": "webinar", "funnel_build": "funnel"}
_ready = set()
_LOCK = threading.Lock()


def _init():
    p = str(db.path())
    if p in _ready: return
    db.x("""CREATE TABLE IF NOT EXISTS paused_builds(id TEXT PRIMARY KEY, action TEXT, username TEXT, user TEXT, answers TEXT, extra TEXT,
            thread_id TEXT, need REAL, status TEXT, claim TEXT, created REAL, resumed REAL, finished REAL, slug TEXT, error TEXT, dedupe TEXT)""")
    _ready.add(p)


def _user_row(user):
    """Only plain fields of the member (username, role, ...): never a session token or password hash."""
    return {k: v for k, v in (user or {}).items() if isinstance(v, (str, int, float, bool)) and k not in ("token", "password", "pw_hash", "hash", "salt")}


def message(need):
    return f"Paused, nothing lost. About {need:,.0f} credits to finish. Top up or upgrade and it builds by itself."


class BuildPaused(Exception):
    """Raised by billed_build when the workspace can't cover the build: .row is the public paused row (plain message included)."""
    def __init__(self, row):
        self.row = row; super().__init__(row.get("message") or "Paused: out of credits")


def _build_fn(action):
    mod, fn = BUILDERS[action]; return getattr(importlib.import_module(mod), fn)


def billed_build(action, user, answers, thread_id=None, extra=None, job_id=None):
    """Build now under the action's fixed price (worst case held first, AI tokens inside are cost-only), or raise BuildPaused.
    With job_id (a resume) a shortfall raises usage.OutOfCredits instead, so the caller can put the same row back."""
    from . import usage
    try:
        with usage.billed(action, job_id=job_id, detail=LABEL[action] + " build"):
            return _build_fn(action)(user, answers, thread_id=thread_id, **(extra or {}))
    except usage.PaymentsFrozen:
        raise
    except usage.OutOfCredits as e:
        if job_id: raise
        raise BuildPaused(pause(action, user, answers, thread_id, extra, need=float(getattr(e, "cost", 0) or 0))) from None


def _key(action, user, answers):
    import hashlib
    return hashlib.sha1(json.dumps([action, (user or {}).get("username", ""), answers], sort_keys=True, default=str).encode()).hexdigest()[:20]


def pause(action, user, answers, thread_id=None, extra=None, need=0.0):
    """Keep the answers as a paused build. The same build asked again while paused (a retried goal step, a double tap) reuses the
    open row, so it can only be built and charged once."""
    _init(); key = _key(action, user, answers)
    with _LOCK:
        open_ = db.q("SELECT * FROM paused_builds WHERE dedupe=? AND status IN ('paused','resuming')", (key,), one=True)
        if open_: return public(open_)
        pid = "pb_" + secrets.token_hex(8)
        if not need:
            try:
                from . import credits; need = credits.cost(action, 1)
            except Exception: need = 0.0
        db.x("INSERT INTO paused_builds(id,action,username,user,answers,extra,thread_id,need,status,created,dedupe) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
             (pid, action, (user or {}).get("username", ""), json.dumps(_user_row(user)), json.dumps(answers, default=str), json.dumps(extra or {}),
              thread_id, need, "paused", time.time(), key))
    try: db.audit((user or {}).get("username", "credits"), "build_paused_for_credits", f"{action}:{pid}", f"{need:g} credits")
    except Exception: pass
    return public(get(pid))


def get(pid):
    _init(); return db.q("SELECT * FROM paused_builds WHERE id=?", (pid,), one=True)


def public(r):
    if not r: return None
    return {"id": r["id"], "action": r["action"], "kind": LABEL.get(r["action"], r["action"]), "status": "paused_for_credits" if r["status"] == "paused" else r["status"],
            "need_credits": r["need"], "message": message(r["need"]) if r["status"] == "paused" else None, "slug": r["slug"], "created": r["created"]}


def paused(username=None, limit=20):
    _init()
    rows = db.q("SELECT * FROM paused_builds WHERE status='paused'" + (" AND username=?" if username else "") + " ORDER BY created LIMIT ?",
                ((username, limit) if username else (limit,)))
    return [public(r) for r in rows or []]


def _claim(pid):
    tok = secrets.token_hex(8)
    db.x("UPDATE paused_builds SET status='resuming', claim=?, resumed=? WHERE id=? AND status='paused'", (tok, time.time(), pid))
    r = get(pid)
    return bool(r) and r["claim"] == tok


def resume_one(pid):
    """Run one claimed build. Short again -> back to paused (nothing charged). Any other failure -> 'failed' with the hold released."""
    from . import usage
    r = get(pid)
    user = json.loads(r["user"] or "{}"); answers = json.loads(r["answers"] or "{}"); extra = json.loads(r["extra"] or "{}")
    try:
        meta = billed_build(r["action"], user, answers, r["thread_id"], extra, job_id=pid)
        db.x("UPDATE paused_builds SET status='done', finished=?, slug=? WHERE id=?", (time.time(), (meta or {}).get("slug"), pid))
        db.audit("credits", "build_resumed_done", f"{r['action']}:{pid}", (meta or {}).get("slug") or "")
        return "done"
    except usage.OutOfCredits:
        db.x("UPDATE paused_builds SET status='paused', claim=NULL WHERE id=?", (pid,))
        return "paused"
    except Exception as e:
        db.x("UPDATE paused_builds SET status='failed', finished=?, error=? WHERE id=?", (time.time(), type(e).__name__, pid))
        try: db.audit("credits", "build_resume_failed", f"{r['action']}:{pid}", type(e).__name__)
        except Exception: pass
        return "failed"


def resume_paused(now=None, background=True):
    """Resume this workspace's paused builds that the balance now covers, oldest first. Returns the ids started."""
    from . import credits
    try:
        _init(); b = credits.balance() or {}
        avail = float(b.get("balance") or 0) if b.get("charged") else float("inf")
    except Exception:
        return []
    out = []
    for r in db.q("SELECT * FROM paused_builds WHERE status='paused' ORDER BY created") or []:
        need = float(r["need"] or 0)
        if avail <= 0 or avail < need: continue
        if not _claim(r["id"]): continue
        avail -= need; out.append(r["id"])
        try: db.audit("credits", "build_resumed", f"{r['action']}:{r['id']}", f"{need:g} credits")
        except Exception: pass
        if background:
            ctx = contextvars.copy_context()
            threading.Thread(target=lambda pid=r["id"]: ctx.run(resume_one, pid), daemon=True, name=f"resume-{r['id']}").start()
        else:
            resume_one(r["id"])
    return out
