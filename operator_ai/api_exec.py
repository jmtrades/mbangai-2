"""Executor hub HTTP surface for the chat cards: area status, connect (vault), test, live switch, standing permission, approve.
Secrets go into the per-workspace vault and are never returned. Only the workspace owner connects, switches live or approves."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, connections, exec_hub as hub, settings

router = APIRouter()
R = auth.require
P = "/api/mbang/exec"

def _area(aid):
    hub.load_areas()
    if aid not in hub.AREAS: raise HTTPException(404, "Unknown area")
    return aid
def _owner(u):
    if u.get("role") != "owner": raise HTTPException(403, "Only the workspace owner can do that.")
def _err(e):
    if isinstance(e, hub.ExError): raise HTTPException(409 if e.kind == "setup" else 429 if e.kind == "limit" else 400, e.public())
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    if isinstance(e, KeyError): raise HTTPException(404, "Not found")
    if isinstance(e, ValueError): raise HTTPException(400, str(e))
    raise e

@router.get(P + "/areas")
def areas(u=Depends(R("ads"))):
    rows = hub.all_status()
    if hub._is_member():   # L-08: a member never sees a connection card that can't be connected
        from .api_oauth import _member_listed
        rows = [a for a in rows if _member_listed(a.get("conn"), "connected" if a.get("connected") else (a.get("connector") or {}).get("status"))]
    return {"areas": rows, "can_edit": u["role"] == "owner"}

@router.get(P + "/areas/{aid}")
def area(aid: str, u=Depends(R("ads"))): return {**hub.area_status(_area(aid)), "can_edit": u["role"] == "owner", "recent": hub.recent(aid, 10)}

@router.post(P + "/areas/{aid}/connect")
def connect(aid: str, p: dict = Body(...), u=Depends(R("ads"))):
    _owner(u); cid = hub.AREAS[_area(aid)]["conn"]
    from .api_oauth import require_install
    require_install(cid)
    connections.save(cid, {k: v for k, v in (p.get("values") or {}).items() if isinstance(v, str) and v.strip()}, u["username"])
    res = connections.test(cid, u["username"]) if connections.has(cid) and p.get("test", True) else {"ran": False}
    return {**hub.area_status(aid), "test": res}

@router.delete(P + "/areas/{aid}/connect")
def disconnect(aid: str, u=Depends(R("ads"))):
    _owner(u); _area(aid)
    try:
        if hub._real(): settings.put(f"ex_live_{aid}", None, u["username"])   # a reconnect goes live again (approvals still apply)
        else: hub.set_live(aid, False, u)
    except Exception: pass
    from . import oauth_connect
    note = oauth_connect.revoke(hub.AREAS[aid]["conn"])
    connections.clear(hub.AREAS[aid]["conn"], u["username"]); return {**hub.area_status(aid), "revoke": note}

@router.post(P + "/areas/{aid}/live")
def live(aid: str, p: dict = Body(...), u=Depends(R("ads"))):
    try: return hub.set_live(_area(aid), bool(p.get("on")), u)
    except Exception as e: _err(e)

@router.post(P + "/areas/{aid}/practice")
def practice(aid: str, p: dict = Body(...), u=Depends(R("ads"))):
    """Owner opts one unconnected area into labelled practice (simulated, nothing sent or spent)."""
    try: return hub.set_practice(_area(aid), bool(p.get("on")), u)
    except Exception as e: _err(e)

@router.post(P + "/areas/{aid}/standing")
def standing(aid: str, p: dict = Body(...), u=Depends(R("ads"))):
    try: return hub.set_standing(_area(aid), bool(p.get("on")), u, p.get("daily_cap"))
    except Exception as e: _err(e)

@router.get(P + "/actions/{xid}")
def action(xid: str, u=Depends(R("ads"))):
    a = hub.public(xid)
    if not a: raise HTTPException(404)
    return {**a, "can_approve": hub.can_approve(u)}

@router.post(P + "/actions/{xid}/reconcile")
def reconcile(xid: str, u=Depends(R("ads"))):
    """Package 41: read-only provider readback for an action whose outcome is unknown; never re-sends."""
    if (u or {}).get("role") != "owner": raise HTTPException(403, "Only the workspace owner can reconcile an action")
    try: return hub.reconcile(xid, u)
    except KeyError: raise HTTPException(404)
    except hub.ExError as e: raise HTTPException(400, str(e))

@router.post(P + "/actions/{xid}/decide")
def decide(xid: str, p: dict = Body(...), u=Depends(R("ads"))):
    d = p.get("decision")
    if d not in ("approved", "rejected"): raise HTTPException(400, "decision must be approved or rejected")
    from . import spend_guard as SG
    try:
        with SG.human_tap(u, "card", f"ex:{xid}"):   # this request IS the person's tap on this one card
            return {**hub.decide(xid, d, u), "can_approve": hub.can_approve(u)}
    except Exception as e: _err(e)

# ---- Phase H (15 Dec): connector health. Names and states only; no values, tokens or raw provider errors.
@router.get(P + "/health")
def health(u=Depends(R("ads"))):
    """Every connected connector with its proven state: Connected and working / Needs reconnecting / Missing permission / Provider
    problem, try later. The owner sees every workspace; a member sees their own."""
    from . import connector_health as ch
    return {"connectors": ch.overview(), "on": ch.on(), "nightly": ch.nightly_overview()}

@router.get(P + "/readback")
def readback(u=Depends(R("ads"))):
    """Phase H, part 2: every action that needs approval and how its result is checked: read back from the provider, or the plain
    reason no read-back exists. Names only."""
    rows = hub.readback_cover()
    return {"actions": rows, "read_back": sum(r["check"] == "verify" for r in rows), "no_read_back": sum(r["check"] == "none" for r in rows)}

@router.post(P + "/areas/{aid}/check")
def check(aid: str, u=Depends(R("ads"))):
    """One read-only call to the provider now; the answer is the connection's health."""
    _owner(u); cid = hub.AREAS[_area(aid)]["conn"]
    if cid is None: return {**hub.area_status(aid), "check": None}
    from . import connector_health as ch
    return {**hub.area_status(aid), "check": ch.check(cid, u["username"])}

@router.get(P + "/capabilities")
def capabilities(area: str = "", u=Depends(R("ads"))):
    """What chat can really do through each connector (from the op table itself): reads and writes."""
    from . import connector_health as ch
    return {"capabilities": ch.capabilities(_area(area) if area else None)}
