"""Launch v2 CP-03: the member's one-time autonomy setup, standing approval and kill switch (per workspace).

The member sets, once: a monthly ad-spend cap, a credits cap, which areas (channels) the operator may act on, and grants standing
approval. Within those limits exec_hub runs gated ops without a tap, but ONLY in PRACTICE mode (labelled simulator: nothing is
sent, posted or spent). Live accounts and ad writes still wait for the owner's tap (AU-20: production stays off until Junior OKs it).
The kill switch pauses every running goal run and stops any further automatic action until the member resumes.

Stored in the workspace's own settings table, so each tenant is isolated (AU-18)."""
import time
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, settings

KEY = "autonomy"
DEFAULT = {"standing": False, "channels": [], "ad_cap_month": 0.0, "credits_cap": 0, "paused": False, "set_at": None, "set_by": None}


def get():
    cfg = settings.get(KEY) or {}
    return {**DEFAULT, **(cfg if isinstance(cfg, dict) else {})}


def paused(): return bool(get().get("paused"))


def allows(aid, money=0.0, spent_today=0.0):
    """True when standing approval covers this area right now (the caller still requires PRACTICE mode)."""
    c = get()
    if not c["standing"] or c["paused"] or aid not in (c["channels"] or []): return False
    if money: return (money + spent_today) <= float(c["ad_cap_month"] or 0) / 30.0
    return True


def save(body, user):
    if (user or {}).get("role") != "owner": raise PermissionError("Only the workspace owner can set up autonomy.")
    c = get()
    try:
        ad = float(body.get("ad_cap_month", c["ad_cap_month"]) or 0); cr = int(body.get("credits_cap", c["credits_cap"]) or 0)
    except (TypeError, ValueError):
        raise ValueError("Caps must be numbers.") from None
    if ad < 0 or cr < 0: raise ValueError("Caps can't be negative.")
    ch = body.get("channels", c["channels"]) or []
    if not isinstance(ch, list) or not all(isinstance(x, str) and len(x) < 60 for x in ch): raise ValueError("channels must be a list of area ids")
    c.update({"standing": bool(body.get("standing", c["standing"])), "channels": sorted(set(ch))[:40], "ad_cap_month": round(ad, 2),
              "credits_cap": cr, "set_at": time.time(), "set_by": user.get("username")})
    settings.put(KEY, c, by=user.get("username") or "owner")
    db.audit(user.get("username") or "owner", "autonomy_setup", "standing" if c["standing"] else "ask_each", f"channels={len(c['channels'])} ad_cap={ad} credits_cap={cr}")
    return c


def kill(user, reason="kill switch"):
    """Stop everything now: no further automatic action, and every running goal run is paused (in-flight steps checkpoint)."""
    c = get(); c["paused"] = True; c["paused_at"] = time.time()
    settings.put(KEY, c, by=(user or {}).get("username") or "owner")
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
    c = get(); c["paused"] = False; c.pop("paused_at", None)
    settings.put(KEY, c, by=user.get("username") or "owner"); db.audit(user.get("username") or "owner", "autonomy_resume", "", "")
    return c


router = APIRouter()
R = auth.require
P = "/api/mbang/autonomy"


def _err(e):
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    raise HTTPException(400, str(e))


@router.get(P)
def api_get(u=Depends(R("settings"))):
    c = get()
    # Fix 13 Nov: never a silent 0/0. Unset caps are the safe defaults, said in words.
    note = ("Not set yet, so the safe defaults apply: every action waits for your approval, there is no standing approval, and nothing "
            "is sent or spent automatically. Set your limits in Settings → Autonomy (#/settings/autonomy).") if not c.get("set_at") else (
            "Standing approval is on for practice actions within your caps." if c["standing"] else "Every action waits for your approval.")
    return {**c, "approval_required": not c["standing"], "defaults": not c.get("set_at"), "note": note,
            "mode": "sandbox / TEST mode: automatic actions run in practice only (nothing sent or spent)"}


@router.post(P)
def api_save(b: dict = Body(...), u=Depends(R("settings"))):
    try: return save(b, u)
    except (PermissionError, ValueError) as e: _err(e)


@router.post(P + "/kill")
def api_kill(u=Depends(R("settings"))):   # any member who can open settings may stop it; only the owner resumes
    return kill(u)


@router.post(P + "/resume")
def api_resume(u=Depends(R("settings"))):
    try: return resume(u)
    except PermissionError as e: _err(e)
