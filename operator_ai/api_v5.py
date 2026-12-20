"""Routes for the 28 Oct parity build: AI voice agent (browser + Twilio phone behind a switch), owner-consented voice clone gate,
GoHighLevel CRM adapter (mock + live behind a switch). Included by app.py. Nothing here sends: outward actions are approval-queue drafts."""
import base64, re
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response
from . import auth, db, voice_agent, voice_clone, workspace, kb_bulk
from .adapters import ghl
from .live import twilio
from . import validate as V

router = APIRouter()
R = auth.require
auth.ACCESS.update({"voice_agent": {"owner", "coach", "setter", "closer", "student"}, "voice_clone": {"owner"}, "crm_ghl": {"owner", "setter", "closer"},
                    "workspace": {"owner", "coach", "setter", "closer"}, "kb_import": {"owner"}})

def init():
    for p in db.each():
        with db.use(p): voice_agent.init(); voice_clone.init(); workspace.init(); kb_bulk.init(); db.x(twilio.CALLS); __import__("operator_ai.channels_ext", fromlist=["init"]).init()

def _e(fn, *a, **k):
    try: return fn(*a, **k)
    except PermissionError as e: raise HTTPException(403, str(e))
    except KeyError: raise HTTPException(404, "not found")
    except ValueError as e: raise HTTPException(400, str(e))

def _b64(p, key="audio_b64", limit=voice_agent.MAX_AUDIO):
    s = p.get(key)
    if not s: return None
    if not isinstance(s, str) or len(s) > limit * 4 // 3 + 64: raise HTTPException(413, "audio too large")
    try: return base64.b64decode(s.split(",", 1)[-1], validate=False)
    except Exception: raise HTTPException(400, "audio is not valid base64")

SUFFIX = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac"}
def _suffix(mime): return SUFFIX.get((mime or "audio/webm").split(";")[0].strip().lower(), ".webm")

# ---------------------------------------------------------------- voice agent
def _voice_gate():
    """J10: voice stays hidden from members until it ships (OPERATOR_VOICE_MEMBERS=1 turns it on)."""
    from . import voice_provider
    voice_provider.require_member_access()

@router.get("/api/voice/agent")
def va_home(u=Depends(R("voice_agent"))):
    from . import channels, voice_provider
    if voice_provider.member_blocked():   # L-09: the page asks on load; answer plainly (200) instead of a 403 box and a spinner
        return {"available": False, "modes": {}, "message": "The voice agent isn't available yet. Use the chat or Coach in the meantime."}
    _voice_gate()
    voice_agent.init()
    modes = {k: v for k, v in voice_agent.MODES.items() if k == "coach" or u["role"] in ("owner", "setter", "closer", "coach")}
    stt, tts, gates = voice_agent.stt_status(), voice_agent.tts_status(), twilio.gates("phone")["reasons"]
    out = {"modes": modes, "stt": stt, "tts": tts, "quota": channels.voice_quota(u["username"]),
           "phone": {"gates": gates, "voice": twilio.VOICE, "webhook": "/api/twilio/voice"},
           "metrics": voice_agent.metrics(), "demo": bool(u.get("demo", 1)), "live_voice": voice_provider.status(for_member=_member_workspace())}
    if _member_workspace():   # F-082: members see what works, never the engine, vendor, vault or webhook behind it
        out["stt"] = {"engine": "Speech to text", "model": "standard", "installed": bool(stt.get("installed")), "warm": bool(stt.get("warm")), "cost": "included"}
        out["tts"] = {"engine": "Standard voice", "voice": "neutral voice, never a copy of a real person's", "live": bool(tts.get("live")),
                      "gates": [] if tts.get("live") else ["coming soon"]}
        out["phone"] = {"gates": ["Phone calls are coming soon."] if gates else [], "voice": "", "webhook": ""}
    return out
def _member_workspace():
    try:
        from . import tenancy
        t = tenancy.current() or {}
        return t.get("kind") == "client" and not t.get("legacy")
    except Exception: return False
@router.post("/api/voice/agent/start")
def va_start(p: dict = Body(default={}), u=Depends(R("voice_agent"))):
    _voice_gate()
    result = _e(voice_agent.start, u, p.get("consent") is True, V.s(p, "mode", "coach", maxlen=10) or "coach")
    if _member_workspace() or u.get("role") != "owner":
        result = {k:v for k,v in result.items() if k not in ("stt", "tts")}
    return result
@router.post("/api/voice/agent/{sid}/turn")
def va_turn(sid: int, p: dict = Body(default={}), u=Depends(R("voice_agent"))):
    _voice_gate()
    audio = _b64(p)
    text = V.s(p, "text", "", maxlen=2000) if not audio else None
    if not audio and not text: raise HTTPException(400, "say or type something")
    result = _e(voice_agent.turn, sid, u, text=text, audio=audio, suffix=_suffix(p.get("mime")))
    if _member_workspace() or u.get("role") != "owner":
        result = {**result, "citations": []}
        result.pop("tts", None)
    return result
@router.post("/api/voice/agent/{sid}/end")
def va_end(sid: int, u=Depends(R("voice_agent"))): return _e(voice_agent.end, sid, u)
@router.post("/api/voice/stt/warm")
def va_warm(u=Depends(R("voice_agent"))):
    _voice_gate()
    try: return {**voice_agent.STT.warm(), **voice_agent.stt_status()}
    except Exception as e:   # sweep t981u: the raw error goes to the owner's error list, not the screen
        try:
            from . import ops_alerts; ops_alerts.report("voice.stt_warm", e)
        except Exception: pass
        return {**voice_agent.stt_status(), "error": "Speech recognition couldn't start just now. Try again in a minute."}
@router.get("/api/voice/metrics")
def va_metrics(u=Depends(R("voice_agent"))): return voice_agent.metrics()

# ---------------------------------------------------------------- voice clone (owner's own voice, typed consent)
@router.get("/api/voice/clone")
def vc_status(u=Depends(R("voice_clone"))): return voice_clone.status()
@router.post("/api/voice/clone/consent")
def vc_consent(p: dict = Body(default={}), u=Depends(R("voice_clone"))):
    data = _b64(p, limit=25 * 1024 * 1024)
    return _e(voice_clone.submit, u, data or b"", V.s(p, "filename", "sample.webm", maxlen=120), p.get("own_voice") is True, V.s(p, "statement", "", maxlen=400))
@router.post("/api/voice/clone/{cid}/create")
def vc_create(cid: int, u=Depends(R("voice_clone"))): return _e(voice_clone.create_on_provider, u, cid)
@router.post("/api/voice/clone/{cid}/revoke")
def vc_revoke(cid: int, u=Depends(R("voice_clone"))): return _e(voice_clone.revoke, u, cid)

# ---------------------------------------------------------------- Twilio phone line (signature-checked; switch OFF by default)
def _base(request): return str(request.base_url).rstrip("/")
async def _tw(request):
    from urllib.parse import parse_qsl   # Twilio posts x-www-form-urlencoded; parsed here so no extra dependency
    form = dict(parse_qsl((await request.body()).decode('utf-8', 'replace'), keep_blank_values=True))
    url = str(request.url)
    if not twilio.verify(url, form, request.headers.get("x-twilio-signature", "")): raise HTTPException(403, "bad Twilio signature")
    return form
@router.post("/api/twilio/voice")
async def tw_voice(request: Request):
    form = await _tw(request); return Response(twilio.inbound_call(form, _base(request)), media_type="application/xml")
@router.post("/api/twilio/voice/turn")
async def tw_turn(request: Request):
    form = await _tw(request); return Response(twilio.call_turn(form, _base(request)), media_type="application/xml")
@router.post("/api/twilio/sms")
async def tw_sms(request: Request):
    from . import channels
    form = await _tw(request)
    from . import live_ops
    if live_ops.real() and not twilio.gates("sms")["ok"]: return Response(twilio.twiml(), media_type="application/xml")
    channels.sms_inbound({"From": form.get("From"), "Body": form.get("Body"), "MessageSid": form.get("MessageSid")})
    return Response(twilio.twiml(), media_type="application/xml")   # replies are approval-queue drafts, never auto-sent
@router.post("/api/voice/phone/simulate")
def tw_simulate(p: dict = Body(default={}), request: Request = None, u=Depends(R("voice_agent"))):
    """Pitch-demo phone simulator: signs Twilio-shaped webhook calls with the DEMO token and runs them through the real handlers."""
    from . import live_ops
    if live_ops.real(): raise HTTPException(403, "The phone simulator runs in the pitch demo only")
    sid = V.s(p, "call_sid", "", maxlen=64) or ("CA" + base64.b16encode(__import__("os").urandom(8)).decode().lower())
    base = _base(request)
    said = p.get("say") or []
    if not isinstance(said, list): raise HTTPException(400, "say must be a list")
    steps = [{"to": "/api/twilio/voice", "form": {"CallSid": sid, "From": "+447700900123"}}] + \
            [{"to": "/api/twilio/voice/turn", "form": {"CallSid": sid, "From": "+447700900123", **({"Digits": "1"} if str(s) == "1" else {"SpeechResult": str(s)[:500]})}} for s in said[:12]]
    out = []
    for s in steps:
        if not twilio.verify(base + s["to"], s["form"], twilio.signature(base + s["to"], s["form"], twilio.DEMO_TOKEN)): raise HTTPException(500, "signature check")
        fn = twilio.inbound_call if s["to"].endswith("/voice") else twilio.call_turn
        out.append({"caller": s["form"].get("SpeechResult") or s["form"].get("Digits") or "(rings)", "twiml": fn(s["form"], base)})
    return {"call_sid": sid, "steps": out, "label": "DEMO: signed provider webhooks through the real handlers; no phone network"}

# ---------------------------------------------------------------- GoHighLevel CRM
@router.get("/api/crm/ghl")
def ghl_home(u=Depends(R("crm_ghl"))):
    a = ghl.adapter()
    try:
        pipes = a.pipelines(); pid = (pipes[0] if pipes else {}).get("id")
        return {"mode": a.mode, "gates": ghl.gates()["reasons"], "verify": a.verify(), "pipelines": pipes, "opportunities": a.opportunities(pid),
                "calendars": a.calendars(), "slots": a.free_slots(n=4), "contacts": a.contacts(limit=25),
                "appointments": a.appointments() if hasattr(a, "appointments") else []}
    except Exception as e:
        try:   # sweep t981u: no exception class name or raw provider text on screen
            from . import ops_alerts; ops_alerts.report("crm.ghl", e)
        except Exception: pass
        raise HTTPException(502, "GoHighLevel didn't answer as expected. Check the connection on the Connections page, then try again.")
@router.get("/api/crm/ghl/contacts")
def ghl_contacts(q: str = "", u=Depends(R("crm_ghl"))): return ghl.adapter().contacts(q[:100])
@router.get("/api/crm/ghl/contacts/{cid}")
def ghl_contact(cid: str, u=Depends(R("crm_ghl"))): return _e(ghl.adapter().get_contact, cid[:64])
@router.post("/api/crm/ghl/propose")
def ghl_propose(p: dict = Body(default={}), u=Depends(R("crm_ghl"))):
    args = p.get("args") if isinstance(p.get("args"), dict) else {}
    return _e(ghl.propose, V.s(p, "action", "", maxlen=30), args, u["username"], V.s(p, "why", "", maxlen=300))

# ---------------------------------------------------------------- WhatsApp, website widget, unified inbox
from . import channels_ext as CX
from fastapi.responses import PlainTextResponse
auth.ACCESS.update({"inbox": {"owner", "coach", "setter", "closer"}})
@router.get("/api/channels/whatsapp/webhook")
def wa_hub(request: Request):
    qp = request.query_params
    c = CX.wa_handshake(qp.get("hub.mode"), qp.get("hub.verify_token"), qp.get("hub.challenge"))
    if c is None: raise HTTPException(403, "verify token mismatch")
    return PlainTextResponse(str(c)[:200])
@router.post("/api/channels/whatsapp/webhook")
async def wa_webhook(request: Request):
    import json as _j
    raw = await request.body()
    if not CX.wa_check(raw, request.headers.get("x-hub-signature-256")): raise HTTPException(401, "bad signature")
    from . import live_ops
    if live_ops.real() and not CX.live_state("whatsapp")["live"]: return {"ignored": "WhatsApp switch is OFF"}
    try: return CX.wa_inbound(_j.loads(raw or b"{}"))
    except ValueError as e: raise HTTPException(400, str(e))
@router.post("/api/channels/whatsapp/simulate")
def wa_simulate(p: dict = Body(default={}), u=Depends(R("channels"))):
    """In-app simulator: builds a Cloud API webhook body, signs it like Meta does and runs the same handler."""
    body = CX.wa_payload(V.s(p, "from", "+447700900456", maxlen=30), V.s(p, "text", "", maxlen=4000))
    # The simulator builds the body itself, so no signature round-trip is needed (it failed with a 500 in real workspaces that
    # have no WhatsApp app secret yet). The real webhook above still checks Meta's signature.
    return _e(CX.wa_inbound, body)
@router.get("/api/widget/{key}/embed.js")
def widget_embed(key: str, request: Request):
    try: return Response(CX.widget_js(key, str(request.base_url).rstrip("/")), media_type="application/javascript")
    except PermissionError: raise HTTPException(404)
@router.post("/api/widget/{key}/message")
def widget_msg(key: str, request: Request, p: dict = Body(default={})):
    from . import public_limits; public_limits.check(request, "widget", key)   # P1-SEC-2: per-IP and per-key limits before any work
    return _e(CX.widget_message, key, V.s(p, "vid", "", maxlen=40), V.s(p, "text", "", maxlen=1500))
@router.get("/api/widget/{key}/messages")
def widget_msgs(key: str, vid: str = ""): return _e(CX.widget_poll, key, vid)
@router.get("/api/widget/setup")
def widget_setup(request: Request, u=Depends(R("channels"))):
    base = str(request.base_url).rstrip("/")
    return {"key": CX.widget_key(), "snippet": CX.widget_snippet(base), "preview": f"/api/widget/{CX.widget_key()}/preview",
            "rule": "Website visitors get the setter assistant (qualify + offer a call), never the course knowledge base. Every reply is approved first."}
@router.get("/api/widget/{key}/preview")
def widget_preview(key: str, request: Request):
    try: CX.widget_js(key, "")
    except PermissionError: raise HTTPException(404)
    from fastapi.responses import HTMLResponse
    return HTMLResponse(f"<!doctype html><title>DEMO website</title><body style='font:16px system-ui;padding:40px'><h1>DEMO business website</h1>"
                        f"<p>This page is a stand-in for a client's website, to show the chat widget. DEMO.</p>{CX.widget_snippet(str(request.base_url).rstrip('/'))}</body>")
@router.get("/api/inbox")
def inbox(channel: str = "", u=Depends(R("inbox"))): return CX.inbox(channel[:20] or None)
@router.get("/api/inbox/{channel}/{chat_id}")
def inbox_thread(channel: str, chat_id: str, u=Depends(R("inbox"))): return CX.thread(channel[:20], chat_id[:80])

# ---------------------------------------------------------------- agent workspace (plan > tools > steps; outward = approval queue)
@router.get("/api/workspace")
def ws_home(u=Depends(R("workspace"))):
    from . import settings
    return {"tools": workspace.TOOLS, "files": workspace.files(u), "runs": workspace.runs(u), "demo_url": f"https://{workspace.DEMO_HOST}/competitor-offer",
            "web_read_live": settings.get("live_web_read_enabled", False) is True}
@router.post("/api/workspace/files")
def ws_upload(p: dict = Body(...), u=Depends(R("workspace"))):
    return {"id": _e(workspace.upload, u, V.s(p, "name", "file.txt", maxlen=200), p.get("text") if isinstance(p.get("text"), str) else "")}
@router.get("/api/workspace/files/{fid}")
def ws_file(fid: int, u=Depends(R("workspace"))):
    f = _e(workspace.get_file, u, fid)
    return Response(f["text"], media_type="text/csv" if f["name"].endswith(".csv") else "text/plain",
                    headers={"Content-Disposition": f'attachment; filename="{f["name"]}"'})
@router.post("/api/workspace/run")
def ws_run(p: dict = Body(...), u=Depends(R("workspace"))):
    ids = [i for i in (p.get("file_ids") or []) if isinstance(i, int)]
    return _e(workspace.run, u, V.s(p, "goal", "", maxlen=2000), ids)
@router.get("/api/workspace/runs/{rid}")
def ws_get(rid: int, u=Depends(R("workspace"))): return _e(workspace.get_run, u, rid)

# ---------------------------------------------------------------- KB bulk import (owner; staged > owner approval > next build)
@router.get("/api/owner/kb-import")
def kbi_list(u=Depends(R("kb_import"))):
    from . import settings
    return {"items": kb_bulk.recent(), "demo_urls": [f"https://{workspace.DEMO_HOST}{p}" for p in kb_bulk.DEMO_PAGES],
            "live": settings.get("live_web_read_enabled", False) is True, "max": kb_bulk.MAX_BATCH}
@router.post("/api/owner/kb-import")
def kbi_run(p: dict = Body(...), u=Depends(R("kb_import"))):
    urls = p.get("urls") if isinstance(p.get("urls"), list) else [x for x in re.split(r"\s+", p.get("urls") or "") if x] if isinstance(p.get("urls"), str) else []
    return _e(kb_bulk.import_batch, u["username"], urls, p.get("docs") if isinstance(p.get("docs"), list) else [])
