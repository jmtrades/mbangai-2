"""Launch v2 CP-03: the member's one-time autonomy setup, standing approval and kill switch (per workspace).

The member sets, once: a monthly ad-spend cap, a credits cap, which areas (channels) the operator may act on, and grants standing
approval. Within those limits exec_hub runs gated ops without a tap, but ONLY in PRACTICE mode (labelled simulator: nothing is
sent, posted or spent). Live accounts and ad writes still wait for the owner's tap (AU-20: production stays off until Junior OKs it).
The kill switch pauses every running goal run and stops any further automatic action until the member resumes.

Stored in the workspace's own settings table, so each tenant is isolated (AU-18)."""
import json, os, time
from contextlib import closing, contextmanager
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, settings

KEY = "autonomy"
DEFAULT = {"standing": False, "channels": [], "ad_cap_month": 0.0, "credits_cap": 0, "paused": False, "set_at": None, "set_by": None}


def _validated(stored):
    if isinstance(stored, dict):
        cfg = {**DEFAULT, **stored}
        if (type(cfg["standing"]) is bool and type(cfg["paused"]) is bool
                and isinstance(cfg["channels"], list)
                and all(isinstance(area, str) for area in cfg["channels"])):
            return cfg
    raise ValueError("The saved automation settings need review.")


def get():
    try:
        return _validated(settings.get(KEY, {}))
    except (ValueError, TypeError, RecursionError):
        # A damaged legacy setting must never count as standing permission.
        return {**DEFAULT, "paused": True}


def paused(): return bool(get().get("paused"))


AD_CAP_MAX = float(os.environ.get("OPERATOR_AUTONOMY_AD_CAP_MAX", "5000") or 5000)   # £ per month, every plan, until paid tiers set their own (F-041 / NR-94)
COOLDOWN_S = 24 * 3600        # standing approval starts this long after it is confirmed (F-041 / NR-95)
CONFIRM_WORD = "ALLOW"


def limits():
    """The most this workspace may set. Ad cap: one beta-wide maximum. Credits cap: what the workspace could actually spend
    this month (balance plus the monthly allowance), never less than the allowance itself."""
    try:
        from . import credits
        b = credits.limit_balance()
        if b.get("charged"):
            cr = int(max(float(b.get("allowance") or 0), float(b.get("balance") or 0) + float(b.get("allowance") or 0), 1))
            why = "your current balance plus this month's allowance"   # A20: the cap number is explained, never bare
        else: cr = 1_000_000; why = "this workspace isn't charged credits"   # the owner's own workspace isn't charged credits
    except Exception:
        # Never substitute an invented limit. Stopping work must still be possible.
        return None
    return {"ad_cap_month": AD_CAP_MAX, "credits_cap": cr, "credits_cap_why": why}


def standing_active(c=None):
    """Standing approval counts only once its waiting period has passed."""
    c = c or get()
    return c["standing"] is True and time.time() >= float(c.get("standing_from") or 0)


def allows(aid, money=0.0, spent_today=0.0):
    """True when standing approval covers this area right now (the caller still requires PRACTICE mode)."""
    return _allows(get(), aid, money, spent_today)


def _allows(c, aid, money=0.0, spent_today=0.0):
    if not standing_active(c) or c["paused"] or aid not in (c["channels"] or []): return False
    if money: return (money + spent_today) <= float(c["ad_cap_month"] or 0) / 30.0
    return True


class OverLimit(ValueError): pass


class LimitsUnavailable(ValueError):
    def __init__(self):
        super().__init__("We couldn't verify your credit limit. Please try again before changing automatic actions.")


@contextmanager
def _edit(actor, *, stopping=False):
    """Read and update one workspace in order, even across web workers.

    A delayed limits save must never undo a pause or resurrect standing access.
    Do not keep this lock during the balance lookup or while pausing jobs.
    """
    settings._init()
    with closing(db.conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT v FROM settings WHERE k=?", (KEY,)).fetchone()
        try:
            cfg = _validated(json.loads(row["v"]) if row else {})
        except (ValueError, TypeError, RecursionError):
            if not stopping:
                raise ValueError("The saved automation settings need review.") from None
            cfg = {**DEFAULT, "paused": True}
        yield cfg
        conn.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (KEY, json.dumps(cfg)))
        conn.execute("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)",
                     (time.time(), actor, "setting_changed", KEY, settings.audit_detail(KEY, cfg)))


def _num(v, kind):
    if isinstance(v, bool) or (isinstance(v, str) and not v.strip()): raise ValueError("Caps must be numbers.")
    try: n = float(v)
    except (TypeError, ValueError): raise ValueError("Caps must be numbers.") from None
    if n != n or n in (float("inf"), float("-inf")): raise ValueError("Caps must be numbers.")
    if n < 0: raise ValueError("Caps can't be negative.")
    return n if kind is float else int(n)


def verify_owner(user, password):
    """True when `password` is this signed-in owner's own password (re-authentication before standing approval)."""
    try:
        row = db.q("SELECT pw FROM users WHERE username=?", ((user or {}).get("username"),), one=True)
        return bool(row and isinstance(password, str) and password and auth.checkpw(password, row["pw"]))
    except Exception: return False


def save(body, user, verified=False):
    """`verified` is set only by the HTTP route after the owner re-entered their password and typed the confirmation. Without it,
    standing approval can't be turned on and no area can be added to it; caps and switching it OFF never need it."""
    if (user or {}).get("role") != "owner": raise PermissionError("Only the workspace owner can set up autonomy.")
    if not isinstance(body, dict): raise ValueError("Send the settings as fields.")
    lim = limits()
    if lim is None:
        # A member can always withdraw standing permission, including in onboarding.
        if body and not (body.keys() == {"standing"} and body["standing"] is False):
            raise LimitsUnavailable()
        lim = {}  # No cap changes requested.
    with _edit(user.get("username") or "owner") as c:
        _apply_changes(c, body, user, verified, lim)
    db.audit(user.get("username") or "owner", "autonomy_setup", "standing" if c["standing"] else "ask_each",
             f"channels={','.join(c['channels'])[:200]} ad_cap={c['ad_cap_month']} credits_cap={c['credits_cap']} standing_from={int(c.get('standing_from') or 0)} reauth={bool(verified)}")
    return c


def _apply_changes(c, body, user, verified, lim):
    ad = _num(body["ad_cap_month"], float) if body.get("ad_cap_month") is not None else float(c["ad_cap_month"] or 0)
    cr = _num(body["credits_cap"], int) if body.get("credits_cap") is not None else int(c["credits_cap"] or 0)
    if "ad_cap_month" in body and body["ad_cap_month"] is not None and ad > lim["ad_cap_month"]:
        raise OverLimit(f"The most you can set on your plan is £{lim['ad_cap_month']:,.0f} a month.")
    if "credits_cap" in body and body["credits_cap"] is not None and cr > lim["credits_cap"]:
        raise OverLimit(f"The most you can set on your plan is {lim['credits_cap']:,} credits.")
    ch = body.get("channels", c["channels"]) or []
    if not isinstance(ch, list) or not all(isinstance(x, str) and len(x) < 60 for x in ch): raise ValueError("channels must be a list of area ids")
    ch = sorted(set(ch))
    if len(ch) > 40:
        raise ValueError("Select up to 40 practice tools. Your previous selection is unchanged.")
    want = body.get("standing", c["standing"])
    if not isinstance(want, bool): raise ValueError("standing must be true or false")
    turning_on = want and not c["standing"]; widening = want and bool(set(ch) - set(c["channels"] or []))
    if (turning_on or widening) and not verified:
        raise PermissionError("Standing approval lets MBang AI act without asking each time. To turn it on or add an area to it, "
                              f"enter your password and type {CONFIRM_WORD} to confirm.")
    if turning_on or widening: c["standing_from"] = time.time() + COOLDOWN_S
    if not want: c.pop("standing_from", None)
    c.update({"standing": want, "channels": ch, "ad_cap_month": round(ad, 2), "credits_cap": cr, "set_at": time.time(), "set_by": user.get("username")})


def kill(user, reason="kill switch"):
    """Stop everything now: no further automatic action, and every running goal run is paused (in-flight steps checkpoint)."""
    with _edit((user or {}).get("username") or "owner", stopping=True) as c:
        c["paused"] = True
        c["paused_at"] = time.time()
    n = 0
    try:
        from . import goals
        goals._ensure()
        for r in db.q("SELECT id FROM goal_runs WHERE status IN ('queued','running','waiting_approval')"):
            try: goals.control(r["id"], "pause", user or {"username": "autonomy", "role": "owner"}); n += 1
            except Exception: pass
    except Exception:
        pass
    db.audit((user or {}).get("username") or "owner", "autonomy_kill", reason[:80], f"paused_runs={n}")
    return {**c, "paused_runs": n}


def resume(user):
    if (user or {}).get("role") != "owner": raise PermissionError("Only the workspace owner can resume.")
    if limits() is None:
        raise LimitsUnavailable()
    with _edit(user.get("username") or "owner") as c:
        c["paused"] = False
        c.pop("paused_at", None)
    db.audit(user.get("username") or "owner", "autonomy_resume", "", "")
    return c


router = APIRouter()
R = auth.require
P = "/api/mbang/autonomy"


def _err(e):
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    raise HTTPException(400, str(e))


def _view(c):
    act = standing_active(c); wait = bool(c["standing"]) and not act
    # Fix 13 Nov: never a silent 0/0. Unset caps are the safe defaults, said in words.
    note = ("Not set yet, so the safe defaults apply: every action waits for your approval, there is no standing approval, and nothing "
            "is sent or spent automatically. Set your limits in Settings → Autonomy (#/settings/autonomy).") if not c.get("set_at") else (
            "Standing approval is confirmed and starts 24 hours after you turned it on. Until then every action waits for your approval." if wait else
            "Standing approval is on for practice actions within your caps." if act else "Every action waits for your approval.")
    return {**c, "approval_required": not act, "standing_pending": wait, "defaults": not c.get("set_at"), "note": note, "limits": limits(),
            "confirm_word": CONFIRM_WORD, "mode": "sandbox / TEST mode: automatic actions run in practice only (nothing sent or spent)"}


@router.get(P)
def api_get(u=Depends(R("settings"))): return _view(get())


@router.post(P)
def api_save(b: dict = Body(...), u=Depends(R("settings"))):
    b = dict(b) if isinstance(b, dict) else b
    ok = False
    if isinstance(b, dict):
        pw, word = b.pop("password", None), b.pop("confirm", None)
        if pw is not None or word is not None:   # re-authentication offered: both parts must be right
            if not (isinstance(word, str) and word.upper().split(maxsplit=1)[:1] == [CONFIRM_WORD]): raise HTTPException(403, f"Type {CONFIRM_WORD} to confirm standing approval.")
            if not verify_owner(u, pw): raise HTTPException(403, "That password isn't right, so standing approval wasn't changed.")
            ok = True
    try: return _view(save(b, u, verified=ok))
    except LimitsUnavailable as e: raise HTTPException(503, str(e)) from None
    except OverLimit as e: raise HTTPException(422, str(e))
    except (PermissionError, ValueError) as e: _err(e)


@router.post(P + "/kill")
def api_kill(u=Depends(R("settings"))):   # any member who can open settings may stop it; only the owner resumes
    return kill(u)


@router.post(P + "/resume")
def api_resume(u=Depends(R("settings"))):
    try: return resume(u)
    except LimitsUnavailable as e: raise HTTPException(503, str(e)) from None
    except PermissionError as e: _err(e)
    except ValueError as e: raise HTTPException(409, str(e)) from None
