"""Routes for member-to-agent voice and video calls (member_call.py). Turns themselves go through /api/voice/audio with the call's session_id."""
from fastapi import APIRouter, Body, Depends, HTTPException

from . import auth, voice_provider, member_call as MC
from .api_audio import _err

router = APIRouter()
P = "/api/voice/calls"
R = auth.require
FEATURE = "voice_agent"


def _do(fn, *a, **kw):
    try: return fn(*a, **kw)
    except MC.CallError as e: raise HTTPException(409, str(e))
    except Exception as e: _err(e)


@router.get(P + "/capabilities")
def caps(u=Depends(R(FEATURE))): return MC.capabilities()

@router.get(P)
def history(u=Depends(R(FEATURE))): return {"calls": _do(MC.history, u)}

@router.post(P)
def create(p: dict = Body(default={}), u=Depends(R(FEATURE))):
    voice_provider.require_member_access()
    try: consent = int(p.get("consent_id"))
    except (TypeError, ValueError): raise HTTPException(400, "consent_id is required: record the call consent first")
    return _do(MC.create, u, kind=str(p.get("kind") or "voice"), mode=str(p.get("mode") or "coach")[:10], consent_id=consent,
               goal_id=p.get("goal_id"), video_statement=p.get("video_statement"))

@router.get(P + "/{cid}")
def get(cid: str, u=Depends(R(FEATURE))): return _do(MC.get, cid, u)

@router.post(P + "/{cid}/answer")
def answer(cid: str, u=Depends(R(FEATURE))):
    voice_provider.require_member_access()
    return _do(MC.answer, cid, u)

@router.post(P + "/{cid}/decline")
def decline(cid: str, u=Depends(R(FEATURE))): return _do(MC.decline, cid, u)

@router.post(P + "/{cid}/fail")
def fail(cid: str, p: dict = Body(default={}), u=Depends(R(FEATURE))): return _do(MC.fail, cid, u, p.get("reason"))

@router.post(P + "/{cid}/leave")
def leave(cid: str, u=Depends(R(FEATURE))): return _do(MC.leave, cid, u)

@router.post(P + "/{cid}/heartbeat")
def heartbeat(cid: str, u=Depends(R(FEATURE))): return _do(MC.heartbeat, cid, u)

@router.post(P + "/{cid}/reconnect")
def reconnect(cid: str, u=Depends(R(FEATURE))):
    voice_provider.require_member_access()
    return _do(MC.reconnect, cid, u)

@router.post(P + "/{cid}/mute")
def mute(cid: str, p: dict = Body(default={}), u=Depends(R(FEATURE))): return _do(MC.set_muted, cid, u, bool(p.get("on")))

@router.post(P + "/{cid}/camera")
def camera(cid: str, p: dict = Body(default={}), u=Depends(R(FEATURE))): return _do(MC.set_camera, cid, u, bool(p.get("on")))

@router.post(P + "/{cid}/pause")
def pause(cid: str, p: dict = Body(default={}), u=Depends(R(FEATURE))): return _do(MC.pause_capture, cid, u, str(p.get("reason") or "sensitive step"))

@router.post(P + "/{cid}/act")
def act(cid: str, p: dict = Body(default={}), u=Depends(R(FEATURE))):
    voice_provider.require_member_access()
    return _do(MC.act, cid, u, str(p.get("text") or "")[:2000])

@router.post(P + "/{cid}/resume")
def resume(cid: str, u=Depends(R(FEATURE))):
    voice_provider.require_member_access()
    return _do(MC.resume_capture, cid, u)
