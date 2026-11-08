"""Embedded member browser (Package 39): the member's own isolated browser beside the chat, human takeover and hand-back.

Every route is the signed-in member's own: a session is found by (tenant, username) and answers 404 to anyone else, the owner
included (student-control frames are the student's alone). Control actions carry the student's lease token (X-Browser-Lease
header or `lease` in the body). The live view is polled: GET .../frame returns one JPEG (student in control, with the lease) or
one masked PNG (agent working or waiting). Nothing here sends anything; frames are rendered in memory and never stored."""
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response
from . import auth
from .agentpc import browser_session as bsn
from .agentpc import sandbox as sb

router = APIRouter()
auth.ACCESS.update({"member_browser": {"owner", "coach", "setter", "closer", "student"}})
R = auth.require
P = "/api/browser"
_NOSTORE = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def _err(e: bsn.BrowserError):
    raise HTTPException(e.status, e.msg, headers={"X-Browser-Error": e.code})


def _who(u): return sb.who(), u["username"]


def _sess(sid, u):
    t, name = _who(u)
    try: return bsn.MANAGER.get(sid, t, name)
    except bsn.BrowserError as e: _err(e)


def _lease(request: Request, p: dict | None):
    return request.headers.get("x-browser-lease") or (p or {}).get("lease")


@router.get(P + "/capabilities")
def capabilities(u=Depends(R("member_browser"))):
    return {"capabilities": bsn.capabilities(), "states": list(bsn.STATES), "transitions": {k: sorted(v) for k, v in bsn.TRANSITIONS.items()}}


@router.get(P + "/session")
def current(u=Depends(R("member_browser"))):
    """Reconnect after a reload: the member's live (or latest) session, if any."""
    t, name = _who(u)
    s = bsn.MANAGER.current(t, name)
    return {"session": s.public() if s else None}


@router.post(P + "/sessions")
def start(p: dict = Body(...), u=Depends(R("member_browser"))):
    """The member authorises a browser task (this request is the approval, bound to the exact plan) and the agent starts it."""
    p = p if isinstance(p, dict) else {}
    t, _ = _who(u)
    try:
        s = bsn.MANAGER.start(u, t, start_url=str(p.get("url") or ""), plan=p.get("steps") or [{"do": "goto", "url": str(p.get("url") or "")}],
                              goal=str(p.get("goal") or "")[:300], task_id=(str(p["task_id"])[:80] if p.get("task_id") else None),
                              connection_id=(str(p["connection_id"])[:40] if p.get("connection_id") else None))
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.get(P + "/sessions/{sid}")
def status(sid: str, u=Depends(R("member_browser"))):
    return {"session": _sess(sid, u).public()}


@router.get(P + "/sessions/{sid}/frame")
def frame(sid: str, request: Request, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try:
        if s.state == "student_control":
            return Response(bsn.MANAGER.student_frame(s, _lease(request, None)), media_type="image/jpeg", headers=_NOSTORE)
        return Response(bsn.MANAGER.view_frame(s), media_type="image/png", headers={**_NOSTORE, "X-Browser-Masked": "1"})
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/control")
def take_control(sid: str, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: tok = bsn.MANAGER.take_control(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"lease": tok, "lease_expires": s.lease_expires, "lease_s": bsn.LEASE_S, "session": s.public()}


@router.post(P + "/sessions/{sid}/reconnect")
def reconnect(sid: str, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: tok = bsn.MANAGER.reconnect(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"lease": tok, "lease_expires": s.lease_expires, "lease_s": bsn.LEASE_S, "session": s.public()}


@router.post(P + "/sessions/{sid}/heartbeat")
def heartbeat(sid: str, request: Request, p: dict = Body(default={}), u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: return {"lease_expires": bsn.MANAGER.heartbeat(s, _lease(request, p))}
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/input")
def student_input(sid: str, request: Request, p: dict = Body(...), u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: return bsn.MANAGER.student_input(s, _lease(request, p), p if isinstance(p, dict) else {})
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/handback")
def handback(sid: str, request: Request, p: dict = Body(default={}), u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: bsn.MANAGER.handback(s, u["username"], _lease(request, p))
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/cancel")
def cancel(sid: str, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: bsn.MANAGER.cancel(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/approval/revoke")
def revoke(sid: str, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: bsn.MANAGER.revoke_approval(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/approval/renew")
def renew(sid: str, u=Depends(R("member_browser"))):
    s = _sess(sid, u)
    try: bsn.MANAGER.renew_approval(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}
