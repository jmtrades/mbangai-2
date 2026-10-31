"""Usage views and limits (W6). /api/usage: the signed-in workspace's own usage (any role, clients included, read-only).
/api/owner/usage*: the platform owner's view across every workspace and the only place limits are changed (owner workspace only;
client sessions never reach /api/owner/usage: it is not on the client allowlist)."""
from fastapi import APIRouter, Depends, HTTPException, Body
from . import auth, tenancy, usage

router = APIRouter()
R = auth.require

@router.get("/api/usage")
def my_usage(days: int = 7, u=Depends(R("usage"))):
    return usage.summary(days)

def _owner_only():
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")

@router.get("/api/owner/usage")
def all_usage(days: int = 7, u=Depends(R("usage_admin"))):
    _owner_only()
    out = [{"tenant": "owner", "name": "Owner workspace", "kind": "owner", **usage.summary(days)}]
    for t in tenancy.all_tenants():
        if t.get("legacy"): continue
        try:
            with tenancy.use(t): out.append({"tenant": t["id"], "name": t.get("name") or t["id"], "kind": t.get("kind"), "status": t.get("status"), **usage.summary(days)})
        except Exception as e: out.append({"tenant": t["id"], "error": type(e).__name__})
    return {"workspaces": out, "kinds": usage.KINDS, "labels": usage.LABEL, "clock": "UTC"}

@router.post("/api/owner/usage/limits/{tid}")
def set_limits(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """Body: {kind: per-day max or null to clear}. {"reset": true} goes back to the defaults. Never touches ai_token_budget."""
    _owner_only()
    from . import settings
    bad = [k for k in p if k not in usage.KINDS and k != "reset"]
    if bad: raise HTTPException(400, f"unknown usage kinds: {', '.join(bad)}")
    def apply():
        if p.get("reset"):
            from . import db; settings._init(); db.x("DELETE FROM settings WHERE k='usage_limits'"); return usage.limits()
        cur = usage.limits()
        for k, v in p.items():
            if v is None: cur.pop(k, None)
            else:
                try: v = int(v)
                except (TypeError, ValueError): raise HTTPException(400, f"{k} must be a whole number")
                if v < 0 or v > 10**10: raise HTTPException(400, f"{k} out of range")
                cur[k] = v
        settings.put("usage_limits", cur, by=u["username"]); usage._cache.clear(); return cur
    if tid == "owner": return {"tenant": "owner", "limits": apply()}
    t = tenancy.get(tid)
    if not t: raise HTTPException(404, "no such workspace")
    with tenancy.use(t): return {"tenant": tid, "limits": apply()}
