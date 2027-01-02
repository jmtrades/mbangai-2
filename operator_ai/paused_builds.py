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
LABEL = {"film_render": "video", "webinar_build": "webinar", "funnel_build": "funnel", "ad_set_render": "ad set"}
# E2 (c0c8e26a): the member read "Your webinar uses about 1,650 credits" next to a webinar SCRIPT that cost 72 and thought the estimate was
# 23x off. These rows are the done-for-you HOSTED build (every page, the room, slides, reminders), a different product: say so.
TITLE = {"webinar_build": "hosted webinar (pages, room, slides and reminders)", "funnel_build": "hosted funnel (pages, emails and follow-ups)",
         "ad_set_render": "ad set"}
CONFIRM_TTL_S = 24 * 3600   # E2: an un-confirmed estimate is not a hold forever; after a day it expires (nothing was ever reserved)
# F-145 (b): paused actions that are NOT one fixed-price build. Each render inside holds and settles its own credits (creative_jobs), so
# they run without usage.billed; a balance short of the confirmed total parks them as paused (nothing started, nothing charged).
DIRECT = {"film_render": ("operator_ai.agent", "run_confirmed_film"), "ad_set_render": ("operator_ai.agent", "run_confirmed_ad_set")}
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
    mod, fn = (BUILDERS.get(action) or DIRECT[action]); return getattr(importlib.import_module(mod), fn)


def billed_build(action, user, answers, thread_id=None, extra=None, job_id=None):
    """Build now under the action's fixed price (worst case held first, AI tokens inside are cost-only), or raise BuildPaused.
    With job_id (a resume) a shortfall raises usage.OutOfCredits instead, so the caller can put the same row back."""
    from . import usage
    if action in DIRECT: return _direct(action, user, answers, thread_id, extra, job_id)
    try:
        with usage.billed(action, job_id=job_id, detail=LABEL[action] + " build"):
            return _build_fn(action)(user, answers, thread_id=thread_id, **(extra or {}))
    except usage.PaymentsFrozen:
        raise
    except usage.OutOfCredits as e:
        if job_id: raise
        raise BuildPaused(pause(action, user, answers, thread_id, extra, need=float(getattr(e, "cost", 0) or 0))) from None


def _direct(action, user, answers, thread_id=None, extra=None, job_id=None):
    """F-145 (b): run a confirmed multi-render action. The whole confirmed total must be covered before anything starts."""
    from . import usage, credits
    need = 0.0
    if job_id:
        r = get(job_id); need = float((r or {}).get("need") or 0)
    try: b = credits.balance() or {}
    except Exception: b = {}
    if b.get("charged") and need and float(b.get("available", b.get("balance")) or 0) < need:
        raise usage.OutOfCredits(action, float(b.get("available", b.get("balance")) or 0), need)
    return _build_fn(action)(user, answers, thread_id=thread_id, **(extra or {}))


def _key(action, user, answers):
    import hashlib
    return hashlib.sha1(json.dumps([action, (user or {}).get("username", ""), answers], sort_keys=True, default=str).encode()).hexdigest()[:20]


def pause(action, user, answers, thread_id=None, extra=None, need=0.0):
    """Keep the answers as a paused build. The same build asked again while paused (a retried goal step, a double tap) reuses the
    open row, so it can only be built and charged once."""
    return _park("paused", action, user, answers, thread_id, extra, need)


def _park(status, action, user, answers, thread_id=None, extra=None, need=0.0):
    _init(); key = _key(action, user, answers)
    with _LOCK:
        open_ = db.q("SELECT * FROM paused_builds WHERE dedupe=? AND status IN ('confirm','paused','resuming')", (key,), one=True)
        if open_: return public(open_)
        if status == "confirm":   # E2: a newer ask for the same build supersedes older ones still waiting for Go ahead (5 stale rows on live)
            db.x("UPDATE paused_builds SET status='superseded', finished=? WHERE status='confirm' AND action=? AND username=?",
                 (time.time(), action, (user or {}).get("username", "")))
        pid = "pb_" + secrets.token_hex(8)
        if not need and action != "ad_set_render":
            try:
                from . import credits; need = credits.cost(action, 1)
            except Exception: need = 0.0
        db.x("INSERT INTO paused_builds(id,action,username,user,answers,extra,thread_id,need,status,created,dedupe) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
             (pid, action, (user or {}).get("username", ""), json.dumps(_user_row(user)), json.dumps(answers, default=str), json.dumps(extra or {}),
              thread_id, need, status, time.time(), key))
    try: db.audit((user or {}).get("username", "credits"), "build_paused_for_credits" if status == "paused" else "build_awaiting_confirm",
                  f"{action}:{pid}", f"{need:g} credits")
    except Exception: pass
    return public(get(pid))


def get(pid):
    _init(); return db.q("SELECT * FROM paused_builds WHERE id=?", (pid,), one=True)


STATUS = {"paused": "paused_for_credits", "confirm": "awaiting_confirm"}


def public(r):
    if not r: return None
    msg = message(r["need"]) if r["status"] == "paused" else confirm_message(r["action"], r["need"]) if r["status"] == "confirm" else None
    info = {}
    if r["action"] in ("ad_set_render", "film_render"):
        try:
            inputs = json.loads(r["answers"])
            if inputs.get("stills"):
                stills = inputs["stills"]
                info["render_summary"] = f'{int(stills["count"])} static ads in {stills["aspect"]}. Only delivered images use credits.'
            elif (inputs.get("options") or {}).get("quality") == "cinema_4k":
                info["render_summary"] = ("15 seconds · 4K widescreen · sound included. Uses your workspace "
                                          "balance only. No card payment or automatic top-up.")
            elif (inputs.get("options") or {}).get("reference_jobs"):
                info["render_summary"] = ("Use the selected media in this chat. By confirming, you agree you have permission "
                                          "to use it for this video.")
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    return {**info, "id": r["id"], "action": r["action"], "kind": LABEL.get(r["action"], r["action"]), "title": TITLE.get(r["action"], LABEL.get(r["action"], r["action"])),
            "status": STATUS.get(r["status"], r["status"]),
            "need_credits": r["need"], "message": msg, "slug": r["slug"], "created": r["created"], "thread_id": r["thread_id"]}


def paused(username=None, limit=20):
    _init()
    rows = db.q("SELECT * FROM paused_builds WHERE status='paused'" + (" AND username=?" if username else "") + " ORDER BY created LIMIT ?",
                ((username, limit) if username else (limit,)))
    return [public(r) for r in rows or []]


# ---------------------------------------------------------------- confirmation for builds started from chat, Start/Ask or a goal
# Phase 2: a tap on a build API goes through cost_confirm (409 + the CostPreview dialog). A build asked for in words has no request to
# answer 409 to, so it is parked as 'confirm' with its answers, and the member sees a cost_confirm card (credits, balance after, Go ahead,
# Cancel) in chat, or the same item on the Credits page. Go ahead runs it once (same exactly-once claim and pause-at-0 as a resume).
class NeedsConfirm(BuildPaused):
    """Raised by build_for() in a charged workspace: .row is the public awaiting_confirm row (with its plain message)."""


WHAT = {"webinar_build": "Builds your webinar: every page, the slides and the run of show, hosted as a private preview.",
        "funnel_build": "Builds your VSL funnel: every page, the emails and the follow-ups, hosted as a private preview.",
        "ad_set_render": "Renders your ad set: the ad images and a 12 s motion ad, each charged only when its file is delivered."}


def confirm_message(action, need):
    return (f"Your {TITLE.get(action, LABEL.get(action, 'build'))} uses about {need:,.0f} credits. Tap Go ahead on the card (or on your Credits page) "
            "to build it. Nothing is used until you do.")


def expire_stale(now=None):
    """E2: estimates nobody confirmed within CONFIRM_TTL_S are expired (they never held credits). Returns how many."""
    _init(); cut = (now or time.time()) - CONFIRM_TTL_S
    rows = db.q("SELECT id, action, username FROM paused_builds WHERE status='confirm' AND COALESCE(created,0)<?", (cut,)) or []
    for r in rows:
        db.x("UPDATE paused_builds SET status='expired', finished=? WHERE id=? AND status='confirm'", (time.time(), r["id"]))
        try: db.audit(r["username"] or "credits", "build_confirm_expired", f"{r['action']}:{r['id']}", "")
        except Exception: pass
    return len(rows)


def needs_confirm(action):
    """Credits this build costs when it must be confirmed first (charged workspace, 100+ credits), else 0."""
    from . import credits, cost_confirm
    try:
        if not credits._charged() or not credits._v2(): return 0.0
        c = float(credits.cost(action, 1))
        return c if c >= cost_confirm.THRESHOLD else 0.0
    except Exception:
        return 0.0


def request_confirm(action, user, answers, thread_id=None, extra=None, need=None):
    """need: the exact total when it isn't one fixed price (F-145 (b): N renders x the render price)."""
    return _park("confirm", action, user, answers, thread_id, extra, needs_confirm(action) if need is None else float(need))


def card(row):
    """The chat card for an awaiting_confirm row: credits, balance now and after, Go ahead / Cancel (web: CostConfirmCard)."""
    from . import credits
    try: bal = float((lambda b: b.get("available", b.get("balance")))(credits.balance() or {}) or 0)   # LB-07: spendable now
    except Exception: bal = 0.0
    need = float(row.get("need_credits") or 0)
    return {"t": "card", "kind": "cost_confirm", "id": row["id"], "action": row["action"], "credits": need, "balance": bal, "title": TITLE.get(row["action"], ""),
            "balance_after": round(bal - need, 2), "short": bal < need, "what": row.get("render_summary") or WHAT.get(row["action"], ""), "status": row["status"],
            "label": LABEL.get(row["action"], "build")}


def awaiting(username=None, limit=20):
    _init()
    try: expire_stale()
    except Exception: pass
    rows = db.q("SELECT * FROM paused_builds WHERE status='confirm'" + (" AND username=?" if username else "") + " ORDER BY created LIMIT ?",
                ((username, limit) if username else (limit,)))
    return [public(r) for r in rows or []]


def _mine(pid, user):
    r = get(pid)
    if not r or (r["username"] != (user or {}).get("username") and (user or {}).get("role") not in ("owner", "client_owner")): return None
    return r


def confirm(pid, user, background=True):
    """The member tapped Go ahead: confirm -> paused -> claimed and built once. Short of credits -> it stays paused (resumes after a
    top-up). Anything not awaiting confirmation is returned as it is (a second tap does nothing)."""
    r = _mine(pid, user)
    if not r: return None
    if r["status"] == "confirm":
        db.x("UPDATE paused_builds SET status='paused' WHERE id=? AND status='confirm'", (pid,))
        try: db.audit((user or {}).get("username", ""), "build_confirmed", f"{r['action']}:{pid}", f"{r['need']:g} credits")
        except Exception: pass
        if _claim(pid):
            if background:
                ctx = contextvars.copy_context()
                threading.Thread(target=lambda: ctx.run(resume_one, pid), daemon=True, name=f"confirm-{pid}").start()
            else:
                resume_one(pid)
    return public(get(pid))


def cancel(pid, user):
    r = _mine(pid, user)
    if not r: return None
    db.x("UPDATE paused_builds SET status='cancelled', finished=? WHERE id=? AND status IN ('confirm','paused')", (time.time(), pid))
    try: db.audit((user or {}).get("username", ""), "build_cancelled", f"{r['action']}:{pid}", "")
    except Exception: pass
    return public(get(pid))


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
        _t = r["thread_id"]; _t = int(_t) if isinstance(_t, str) and _t.strip().isdigit() else _t   # t984u: the chat's id is an int (TEXT column)
        meta = billed_build(r["action"], user, answers, _t, extra, job_id=pid)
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


STALE_S = 1800   # S0: a build claimed this long ago whose worker died (row still 'resuming') is put back and built once more


def _requeue_stale(now=None):
    """A worker restart mid-build leaves the row at 'resuming' with its hold (keyed by the row id) still held. After STALE_S the row
    goes back to 'paused' so the next pass builds it once; the build reuses that same hold, so it is charged once."""
    cut = (now or time.time()) - STALE_S
    for r in db.q("SELECT id, action FROM paused_builds WHERE status='resuming' AND COALESCE(resumed,0)<?", (cut,)) or []:
        db.x("UPDATE paused_builds SET status='paused', claim=NULL WHERE id=? AND status='resuming' AND COALESCE(resumed,0)<?", (r["id"], cut))
        try: db.audit("credits", "build_requeued_after_restart", f"{r['action']}:{r['id']}", "")
        except Exception: pass


def resume_paused(now=None, background=True):
    """Resume this workspace's paused builds that the balance now covers, oldest first. Returns the ids started."""
    from . import credits
    try:
        _init(); _requeue_stale(now); b = credits.balance() or {}
        avail = float(b.get("available", b.get("balance")) or 0) if b.get("charged") else float("inf")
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
            threading.Thread(target=lambda pid=r["id"], ctx=ctx: ctx.run(resume_one, pid), daemon=True, name=f"resume-{r['id']}").start()
        else:
            resume_one(r["id"])
    return out


# ---------------------------------------------------------------- API (the cost_confirm card and the Credits page)
from fastapi import APIRouter, Depends, HTTPException
from . import auth
router = APIRouter()


@router.get("/api/mbang/builds/{pid}")
def api_get(pid: str, u=Depends(auth.require("mbang"))):
    r = _mine(pid, u)
    if not r: raise HTTPException(404, "not found")
    return public(r)


@router.post("/api/mbang/builds/{pid}/confirm")
def api_confirm(pid: str, u=Depends(auth.require("mbang"))):
    out = confirm(pid, u)
    if out is None: raise HTTPException(404, "not found")
    return out


@router.post("/api/mbang/builds/{pid}/cancel")
def api_cancel(pid: str, u=Depends(auth.require("mbang"))):
    out = cancel(pid, u)
    if out is None: raise HTTPException(404, "not found")
    return out
