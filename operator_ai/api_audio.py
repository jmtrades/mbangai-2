"""Voice audio sessions over HTTP (Package 40): capabilities, call consent, create session, upload WAV segments, turn status, reply audio,
played / interrupt / cancel / end, delete audio. Everything is scoped to the signed-in member in the current workspace: another member's
or another workspace's session id answers 404. Logic lives in voice_audio.py; see its docstring for states, engines and retention."""
import asyncio
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from . import auth, voice as V, voice_audio as VA

router = APIRouter()
R = auth.require
P = "/api/voice/audio"
FEATURE = "voice_agent"
auth.ACCESS.setdefault(FEATURE, {"owner", "coach", "setter", "closer", "student"})

def _err(e):
    if isinstance(e, HTTPException): raise e
    if isinstance(e, KeyError): raise HTTPException(404, "Not found")
    if isinstance(e, VA.TooLarge): raise HTTPException(413, str(e))
    if isinstance(e, VA.FormatError): raise HTTPException(415, str(e))
    if isinstance(e, VA.Gone): raise HTTPException(410, str(e))
    if isinstance(e, V.QuotaError): raise HTTPException(409, str(e))
    if isinstance(e, V.ConsentError): raise HTTPException(403, str(e))
    if isinstance(e, V.CapabilityError): raise HTTPException(503, str(e))
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    if isinstance(e, (ValueError, V.VoiceError)): raise HTTPException(400, str(e))
    raise e

def _do(fn, *a, **kw):
    try: return fn(*a, **kw)
    except Exception as e: _err(e)

@router.get(P + "/capabilities")
def caps(u=Depends(R(FEATURE))):
    info = VA.capabilities()
    if u.get("role") == "owner": return info
    out = {k: info[k] for k in ("audio_controlled_test","audio_local_engine","audio_real_device","realtime_call")}
    engine = info.get("engine_in_use")
    out["engine_in_use"] = {"controlled": bool(engine.get("controlled"))} if engine else None
    out["voice_embedding"] = info.get("grok_voice_embedding",False)
    out["text"] = {k: "Available" if v else "Unavailable" for k,v in out.items()}
    return out

@router.post(P + "/consent")
def consent(p: dict = Body(default={}), u=Depends(R(FEATURE))):
    return _do(V.record_call_consent, u, str(p.get("statement") or ""))

@router.post(P + "/sessions")
def create(p: dict = Body(default={}), u=Depends(R(FEATURE))):
    try: cid = int(p.get("consent_id"))
    except (TypeError, ValueError): raise HTTPException(400, "consent_id is required: record the call consent first")
    mode = str(p.get("mode") or "coach")[:10]
    return _do(VA.create_session, u, cid, mode=mode, voice=(str(p["voice"])[:80] if p.get("voice") else None))

@router.get(P + "/sessions/{sid}")
def get(sid: str, u=Depends(R(FEATURE))): return _do(VA.status, sid, u)

@router.post(P + "/sessions/{sid}/segments")
async def segment(sid: str, request: Request, final: int = 1, seq: int | None = None, u=Depends(R(FEATURE))):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > VA.MAX_SEGMENT_BYTES: raise HTTPException(413, "Audio segment too large.")
    data = await request.body()
    if len(data) > VA.MAX_SEGMENT_BYTES: raise HTTPException(413, "Audio segment too large.")
    return await asyncio.to_thread(_do, VA.upload_segment, sid, u, data, bool(final), seq)

@router.get(P + "/sessions/{sid}/turns/{tid}")
def turn(sid: str, tid: str, u=Depends(R(FEATURE))):
    st = _do(VA.status, sid, u)
    t = next((t for t in st["turns"] if t["id"] == tid), None)
    if not t: raise HTTPException(404, "Not found")
    return {**t, "session_state": st["state"]}

@router.get(P + "/sessions/{sid}/turns/{tid}/audio")
def audio(sid: str, tid: str, u=Depends(R(FEATURE))):
    f = _do(VA.reply_audio, sid, u, tid)
    return FileResponse(str(f), media_type="audio/wav", headers={"Cache-Control": "no-store, private"})

@router.post(P + "/sessions/{sid}/turns/{tid}/played")
def played(sid: str, tid: str, u=Depends(R(FEATURE))): return _do(VA.played, sid, u, tid)

@router.post(P + "/sessions/{sid}/interrupt")
def interrupt(sid: str, u=Depends(R(FEATURE))): return _do(VA.interrupt, sid, u)

@router.post(P + "/sessions/{sid}/cancel")
def cancel(sid: str, u=Depends(R(FEATURE))): return _do(VA.cancel, sid, u)

@router.post(P + "/sessions/{sid}/end")
def end(sid: str, u=Depends(R(FEATURE))): return _do(VA.end, sid, u)

@router.delete(P + "/sessions/{sid}/audio")
def delete_audio(sid: str, u=Depends(R(FEATURE))): return _do(VA.delete_audio, sid, u)
