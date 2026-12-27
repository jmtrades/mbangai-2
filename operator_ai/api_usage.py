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
        if t.get("status") != "active":
            out.append({"tenant": t["id"], "name": t.get("name") or t["id"], "kind": t.get("kind"), "status": t.get("status")}); continue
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


# ------------------------------------------------------------------ client workspaces: list, suspend (client removed mid-project), resume
@router.get("/api/owner/workspaces")
def workspaces(u=Depends(R("usage_admin"))):
    _owner_only()
    from . import workspace_kind
    from .buyer import SAMPLE_TID
    return {"workspaces": [{"id": t["id"], "name": t.get("name") or t["id"], "kind": t.get("kind"), "status": t.get("status"), "created": t.get("created"),
                            "programme": tenancy._effective_programme(t), "programme_mark": tenancy.programme_mark(t["id"]),
                            "test": workspace_kind.is_test(t), "test_mark": tenancy.test_mark(t["id"])}
                           for t in tenancy.all_tenants() if t.get("kind") == "client" and t["id"] != SAMPLE_TID]}

@router.post("/api/owner/workspaces/{tid}/programme")
def set_programme(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """Owner only. Body {"on": true | false | null}. true: this member workspace is treated as a programme member (MBang AI voice, programme
    lessons applied and cited by lesson name); false: neutral; null: clear the mark so the sign-up path (community code) decides again."""
    _owner_only()
    if "on" not in p or p["on"] not in (True, False, None): raise HTTPException(400, 'Body: {"on": true | false | null}')
    try: return tenancy.set_programme(tid, p["on"], by=u["username"])
    except tenancy.TenantError: raise HTTPException(404, "no such client workspace")

@router.post("/api/owner/workspaces/{tid}/test")
def set_test_workspace(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """P9 addendum O5, owner only. Body {"on": true | false | null}. true: a test workspace, left out of the owner's queue tiles, support
    SLA counts and member totals (still listed, labelled TEST); false: a real member even if its name looks like a test; null: clear."""
    _owner_only()
    if "on" not in p or p["on"] not in (True, False, None): raise HTTPException(400, 'Body: {"on": true | false | null}')
    try: return tenancy.set_test(tid, p["on"], by=u["username"])
    except tenancy.TenantError: raise HTTPException(404, "no such client workspace")

@router.post("/api/owner/programme-wave")
def programme_wave(p: dict = Body(...), u=Depends(R("usage_admin"))):
    """P9 #5, owner only. Body {"emails": ["a@x.com", ...], "apply": false}. Dry run by default: lists the member workspaces that WOULD
    get programme access; "apply": true turns it on for them (audited). Members get 403."""
    _owner_only()
    em = p.get("emails")
    if not isinstance(em, list) or not em or len(em) > 2000: raise HTTPException(400, 'Body: {"emails": ["..."], "apply": false}')
    return tenancy.programme_wave([str(x) for x in em], apply=p.get("apply") is True, by=u["username"])

@router.post("/api/owner/workspaces/{tid}/suspend")
def suspend_workspace(tid: str, u=Depends(R("usage_admin"))):
    """Client removed / paused mid-project. In that workspace: every pending approval is cancelled (its queue card too), every session is
    signed out; then the workspace is suspended, so its schedules stop and nothing approved later can run. Data is kept (resume restores it)."""
    _owner_only()
    from . import db, exec_hub
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client": raise HTTPException(404, "no such client workspace")
    if t.get("status") != "active": return {"id": tid, "status": t.get("status"), "cancelled_approvals": 0, "already": True}
    with tenancy.use(t):
        n = exec_hub.cancel_awaiting("cancelled")
        try:
            from . import meta_ads; n += meta_ads.cancel_awaiting("cancelled")
        except Exception: pass
        try: db.x("DELETE FROM sessions")
        except Exception: pass
        db.audit(u["username"], "workspace_suspended", f"tenant:{tid}", f"cancelled approvals={n}")
    tenancy.suspend(tid, u["username"]); usage._cache.clear()
    return {"id": tid, "status": "suspended", "cancelled_approvals": n}

@router.get("/api/owner/published")
def published_pages(u=Depends(R("usage_admin"))):
    """FINAL A6: every published page in every workspace (slug, workspace, kind, title, public URL, when, who). Read-only."""
    _owner_only()
    from . import sites
    return {"pages": sites.published_all(), "unpublish": "Sign in to that workspace and use Unpublish on the page card (or POST /api/mbang/sites/{slug}/unpublish there)."}

@router.post("/api/owner/workspaces/{tid}/remove")
def remove_workspace(tid: str, p: dict = Body(...), u=Depends(R("usage_admin"))):
    """P6 item 9: remove a test client workspace. Body {"confirm": "<workspace id>"}. Suspend it first. Sign-in names leave the registry;
    the workspace folder is moved aside on the data disk (tenants/.removed/), not deleted. Stripe is not touched: cancel any subscription
    in the Stripe dashboard yourself."""
    _owner_only()
    if (u or {}).get("demo"): raise HTTPException(403, "Owner account only")
    try: out = tenancy.remove(tid, str((p or {}).get("confirm") or ""), by=u["username"])
    except tenancy.TenantError as e:
        raise HTTPException(404 if "no such" in str(e) else 409, str(e))
    usage._cache.clear()
    return out

@router.post("/api/owner/workspaces/{tid}/resume")
def resume_workspace(tid: str, u=Depends(R("usage_admin"))):
    _owner_only()
    t = tenancy.get(tid)
    if not t or t.get("kind") != "client": raise HTTPException(404, "no such client workspace")
    t = tenancy.resume(tid, u["username"])
    from . import db
    with tenancy.use(t): db.audit(u["username"], "workspace_resumed", f"tenant:{tid}", "cancelled approvals stay cancelled: ask again")
    return {"id": tid, "status": t.get("status")}
