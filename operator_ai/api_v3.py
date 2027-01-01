"""Routes for the §12 parity build: channels (Telegram + voice, MOCK), chat threads/projects/uploads, memory + business profile,
skills/workers/triggers, read-only connectors (fixtures), MCP server, owner console. Included by app.py. Nothing here sends."""
from . import plurals as _pl
import json, os, re, threading, time, traceback
from . import member_context   # P9 #13: the one member-context contract
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from . import db, settings, auth, channels, threads, workers, connectors, console, mcp_server
from . import validate as V
from .runtime import launch

router = APIRouter()
R = auth.require
auth.ACCESS.update({"chat": set(auth.ROLES), "voice": set(auth.ROLES), "profile": set(auth.ROLES), "workers": set(auth.ROLES),
                    "channels": {"owner", "coach"}, "connectors": {"owner"}, "console": {"owner"}, "mcp": {"owner"}})

def init():
    workers.init(); channels.init(); threads.init(); mcp_server.init(); call_review.init(); workers.seed_shared(); console.load_priority(); minis.init()
def _budget_off():
    try: from . import llm as _llm; return _llm.budget_zero()   # A1: one gate
    except (TypeError, ValueError): return True
def _pitch():
    """True on the pitch demo database (or the legacy single-file mode the older tests use)."""
    from . import live_ops
    return not live_ops.real()

def _e(fn, *a, **k):
    try: return fn(*a, **k)
    except connectors.NeedsLogin as e: raise HTTPException(409, str(e))
    except PermissionError as e: raise HTTPException(403, str(e))
    except (ValueError, KeyError) as e: raise HTTPException(400, str(e))

_sched = {"started": False}
def start_scheduler(interval=60):
    """Trigger loop: runs due scheduled workers (output = runs + queue drafts only)."""
    if _sched["started"] and any(t.name == "trigger-scheduler" and t.is_alive() for t in threading.enumerate()): return
    _sched["started"] = True
    from . import shutdown
    def loop():
        try:
            while not shutdown.wait(interval):   # ends when the app shuts down; a later startup starts it again
                try: dbs = list(db.each())     # real owner's database and the demo one, each with its own workers
                except Exception: traceback.print_exc(); continue   # hardening2: never let the scheduler thread die
                for p in dbs:
                    if shutdown.requested(): break
                    try:
                        with db.use(p):
                            try: workers.tick()
                            except Exception as e: db.audit("scheduler", "tick_failed", "workers", str(e)[:200])
                    except Exception: traceback.print_exc()
        finally: _sched["started"] = False
    threading.Thread(target=loop, daemon=True, name="trigger-scheduler").start()

@router.get("/api/v3/status")
def status(u=Depends(R("chat"))):
    return {"ai": "off (budget 0): rules + replay, needs AI budget" if _budget_off() else "on",
            "owner_display_name": console.owner_name() if u["role"] == "owner" else console.member_owner_name(),
            "assistant_name": console.personality()["assistant_name"],
            "go_live": {"telegram": channels.GO_LIVE["telegram"], "voice": channels.GO_LIVE["voice"], "connectors": connectors.GO_LIVE, "payments": "needs credentials + approval"}}

# ---------- chat: projects, threads, uploads ----------
@router.get("/api/projects")
def projects(u=Depends(R("chat"))): return threads.projects(u["username"])
@router.post("/api/projects")
def new_project(p: dict = Body(...), u=Depends(R("chat"))): return {"name": _e(threads.create_project, u["username"], V.s(p, "name", maxlen=200))}
@router.get("/api/threads")
def list_threads(project: str = "", q: str = "", u=Depends(R("chat"))): return threads.list_threads(u, project or None, q)
@router.post("/api/threads")
def new_thread(p: dict = Body(default={}), u=Depends(R("chat"))):
    return {"id": threads.create(u, V.s(p, "title", maxlen=500) or "New chat", V.s(p, "project", maxlen=60) or "general")}
@router.get("/api/threads/{tid}")
def get_thread(tid: int, u=Depends(R("chat"))):
    t = _e(threads.get, tid, u); return {**t, "messages": threads.messages(tid),
            "uploads": db.q("SELECT id,name,method,status,words FROM uploads WHERE thread_id=?", (tid,))}
@router.patch("/api/threads/{tid}")
def edit_thread(tid: int, p: dict = Body(...), u=Depends(R("chat"))):
    if "title" in p: _e(threads.rename, tid, u, p["title"])
    if "project" in p: _e(threads.move, tid, u, p["project"])
    if p.get("archived"): _e(threads.archive, tid, u)
    return _e(threads.get, tid, u)   # t972u: a PATCH with none of the keys on someone else's thread was a 500 (PermissionError), now the same 403
@router.post("/api/threads/{tid}/share")
def share_thread(tid: int, u=Depends(R("chat"))): return {"token": _e(threads.share, tid, u), "note": "Read-only link inside this app (signed-in users only). Nothing is published."}
@router.get("/api/shared/{tok}")
def shared(tok: str, u=Depends(R("chat"))):
    t = threads.shared(tok)
    if not t: raise HTTPException(404)
    return t
@router.post("/api/threads/{tid}/messages")
def post_message(tid: int, p: dict = Body(...), u=Depends(R("chat"))):
    t = _e(threads.get, tid, u); text = V.s(p, "text", maxlen=60000).strip(); ups = [x for x in (V.i({"id": v}, "id", label="upload_ids") for v in V.l(p, "upload_ids")) if x is not None][:5]
    if not text and not ups: raise HTTPException(400, "Type a message or attach a file")
    files = [_e(threads.upload_text, i, u) for i in ups]
    for f in files: db.x("UPDATE uploads SET thread_id=? WHERE id=?", (tid, f["id"]))
    threads.add_message(tid, "user", text, meta={"uploads": [{"id": f["id"], "name": f["name"], "method": f["method"], "words": f["words"]} for f in files]})
    threads.auto_title(tid, text or files[0]["name"])
    q = text or "Review this"
    if files:   # rules-only: retrieval keys on the question plus the opening of the file ("what I read" is shown on the message)
        q = (q + "\n\n" + " ".join(" ".join(f["text"].split()[:120]) for f in files))[:2500]
    hist = [{"role": m["role"], "content": m["text"]} for m in threads.messages(tid)[-8:-1] if m["text"]]
    rid = launch(_coach_in_thread, q, hist, u["username"], tid)
    mid = threads.add_message(tid, "assistant", "", run_id=rid, meta={"project": t["project"]})
    return {"run_id": rid, "message_id": mid, "ai": ("DEMO pass on the owner's budget" if __import__("operator_ai.demo_ai", fromlist=["on"]).on() else "off (budget 0): replay or rules-only answer, needs AI budget") if _budget_off() else "on"}
def _coach_in_thread(q, hist, username, tid, _started=None):
    from .agents import coach
    out = coach.run(q, hist, username, _started, no_budget=_budget_off())
    console.no_answer(out)
    if out.get("no_answer_message") and out.get("_run_id"):
        db.x("UPDATE runs SET output=? WHERE id=?", (json.dumps({**out, "answer": (out.get("answer") or "") + "\n\n" + out["no_answer_message"]}, default=str), out["_run_id"]))
    return out
@router.post("/api/uploads")
def upload(p: dict = Body(...), u=Depends(R("chat"))):
    from . import input_types
    input_types.text_fields(p, "name", "data_b64")   # audit 596 item 21: {"name": ["x"]} was a TypeError (500); a wrong type is a 422
    tid = p.get("thread_id")
    if tid is not None and (isinstance(tid, bool) or not isinstance(tid, (int, str))): raise HTTPException(422, "'thread_id' must be a thread id")
    return _e(threads.upload, u, p.get("name"), p.get("data_b64"), tid)
@router.get("/api/uploads/{uid}")
def upload_get(uid: int, u=Depends(R("chat"))):
    f = _e(threads.upload_text, uid, u); return {**threads.read_receipt(uid), "text": f["text"][:20000]}

# ---------- business profile + memory ----------
@router.get("/api/profile")
def profile(subject: str = "", u=Depends(R("profile"))):
    s = subject if subject and u["role"] in ("owner", "coach") else u["username"]
    report = workers.get_profile(s)
    if s == u["username"]:
        from .chat_capture import current
        import re
        remembered = set()
        for key, value in current(s).items():
            field = {"audience":"avatar", "business":"business_name"}.get(key, key)
            if field not in report["missing"]: continue
            value = value.split(": ",1)[-1]
            if field == "price":
                amount = re.search(r"\d[\d,]*(?:\.\d+)?k?",value,re.I)
                if not amount: continue
                number = amount[0].replace(",","").lower()
                value = str(float(number[:-1])*1000) if number.endswith("k") else number
            report["data"][field] = value
            remembered.add(field)
        report["missing"] = [k for k in report["missing"] if k not in remembered]
        report["filled"] = report["total"] - len(report["missing"])
    return {**report, "sections": [{"id": a, "title": b, "fields": [{"id": k, "label": l} for k, l in fs]} for a, b, fs in workers.PROFILE]}
@router.put("/api/profile")
def put_profile(p: dict = Body(...), u=Depends(R("profile"))):
    subj = V.s(p, "subject", maxlen=120)
    s = subj if subj and u["role"] in ("owner", "coach") else u["username"]
    data = V.d(p, "data")
    for k, v in data.items():
        if isinstance(v, (dict, list)): raise HTTPException(422, f"profile field '{k}' must be text or a number")
    return _e(workers.put_profile, s, data, u["username"], bool(p.get("demo")))
@router.post("/api/profile/demo")
def demo_profile(u=Depends(R("profile"))):
    from . import live_ops
    if live_ops.real(): raise HTTPException(403, "Pitch demo only: use 'Fill from my files' instead")
    return workers.put_profile(u["username"], workers.DEMO_PROFILE, u["username"], demo=True)
@router.get("/api/memories")
def memories(project: str = "", subject: str = "", u=Depends(R("profile"))):
    s = subject if subject and u["role"] in ("owner", "coach") else u["username"]; return workers.recall(s, project or None)
@router.post("/api/memories")
def add_memory(p: dict = Body(...), u=Depends(R("profile"))):
    project, fact = V.s(p, "project", maxlen=60) or "general", V.s(p, "fact", maxlen=2000)
    workers.remember(u["username"], project, [fact], "manual"); return workers.recall(u["username"], project)
@router.delete("/api/memories/{mid}")
def del_memory(mid: int, u=Depends(R("profile"))): _e(workers.forget, u["username"], mid); return {"ok": True}

# ---------- skills, workers, triggers ----------
@router.get("/api/skills")
def skills(u=Depends(R("workers"))): return workers.catalogue(u["role"])
@router.get("/api/workers")
def list_workers(u=Depends(R("workers"))): return workers.list_workers(u)
@router.post("/api/workers")
def create_worker(p: dict = Body(...), u=Depends(R("workers"))):
    return {"id": _e(workers.create_worker, u, V.s(p, "name", maxlen=120), V.s(p, "skill", maxlen=60), V.s(p, "instructions", maxlen=8000), [str(c) for c in V.l(p, "corpora")] or None, V.s(p, "trigger", "manual", maxlen=40) or "manual", V.d(p, "input") if isinstance(p.get("input"), dict) else (V.s(p, "input", maxlen=20000) or None), V.s(p, "project", maxlen=60) or None)}
@router.delete("/api/workers/{wid}")
def delete_worker(wid: int, u=Depends(R("workers"))): _e(workers.delete_worker, u, wid); return {"ok": True}
@router.post("/api/workers/{wid}/run")
def run_worker(wid: int, p: dict = Body(default={}), u=Depends(R("workers"))):
    inp = dict(p.get("input") or {})
    if p.get("from_connector"):
        w = db.q("SELECT skill FROM workers WHERE id=?", (wid,), one=True)
        if not w: raise HTTPException(404)
        if u["role"] not in ("owner",): raise HTTPException(403, "Only the owner can read connector data")
        inp = {**_e(connectors.skill_input, w["skill"]), **inp}
    subject = p.get("subject") if u["role"] in ("owner", "coach") else None   # perf1216 s6: like /api/profile, only staff act for another member
    return {"run_id": _e(lambda: launch(workers.run_worker, wid, u, inp, subject))}
@router.post("/api/workers/tick")
def tick(u=Depends(R("console"))): return {"ran": workers.tick()}

# ---------- connectors (read-only fixtures) + MCP tokens ----------
@router.get("/api/connectors")
def conn_status(u=Depends(R("connectors"))): return connectors.status()
@router.get("/api/connectors/{cid}/{what}")
def conn_read(cid: str, what: str, u=Depends(R("connectors"))):
    if cid not in connectors.CONNECTORS: raise HTTPException(404)
    try:
        return _e(connectors.read, cid, what)
    except HTTPException as exc:
        # The owner API documents the exact login separately. The UI displays
        # only detail, including on the admin workspace.
        from . import member_face
        if cid != "ghl" or exc.status_code != 409 or member_face.for_member(u):
            raise
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "Connect your CRM with an administrator login.",
                             "operator_login": "GHL agency or sub-account admin login"}, status_code=409)
@router.get("/api/mcp/tokens")
def mcp_tokens(u=Depends(R("mcp"))): return {"tokens": mcp_server.tokens(), "endpoint": "/mcp", "tools": [t["name"] for t in mcp_server.TOOLS]}
@router.post("/api/mcp/tokens")
def mcp_mint(p: dict = Body(...), u=Depends(R("mcp"))):
    who = V.s(p, "username", maxlen=120) or u["username"]; V.s(p, "label", maxlen=120)
    if not db.q("SELECT id FROM users WHERE username=?", (who,), one=True): raise HTTPException(400, "no such user")
    return {"token": mcp_server.mint(who, p.get("label"), u["username"]), "shown_once": True}
@router.delete("/api/mcp/tokens/{tid}")
def mcp_revoke(tid: int, u=Depends(R("mcp"))): mcp_server.revoke(tid, u["username"]); return {"ok": True}
@router.post("/mcp")
async def mcp(request: Request):
    user = mcp_server.user_for(request.headers.get("authorization"))
    if not user: return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Unauthorized: Bearer token required"}}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
    try: body = await request.json()
    except Exception: return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}, status_code=400)
    if isinstance(body, list):
        out = [r for r in (mcp_server.handle(m, user) for m in body) if r]; return JSONResponse(out) if out else Response(status_code=202)
    r = mcp_server.handle(body, user)
    return JSONResponse(r) if r else Response(status_code=202)
@router.get("/mcp")
def mcp_get(): return Response(status_code=405, headers={"Allow": "POST"})

# ---------- channels: Telegram (MOCK transport) + voice (MOCK provider) ----------
HOW = {"telegram": "Send /start CODE to the bot (valid 24 h).", "slack": "DM the coach app: /start CODE (valid 24 h).",
       "email": "Email the coach address with /start CODE in the body (valid 24 h).", "sms": "Text START CODE to the coach number (valid 24 h). Calls use the same link.",
       "whatsapp": "Send START CODE to the coach's WhatsApp number (valid 24 h)."}
@router.post("/api/channels/{channel}/link")
def ch_link(channel: str, p: dict = Body(default={}), u=Depends(R("chat"))):
    if channel not in HOW: raise HTTPException(404)
    who = p.get("username") if p.get("username") and u["role"] in ("owner", "coach") else u["username"]
    return {"code": channels.link_code(who, u["username"], channel), "how": HOW[channel], "go_live": channels.GO_LIVE[channel]}
@router.post("/api/channels/telegram/simulate")
def tg_simulate(p: dict = Body(...), u=Depends(R("channels"))):
    V.scalars(p, ("text", "chat_id", "chat_type", "chat_title", "from_id", "first_name", "username", "handle"), maxlen=8000)
    """In-app simulator: builds a Telegram Update and runs it through the same handler the webhook uses."""
    upd = {"update_id": int(time.time() * 1000) % 10**9, "message": {"message_id": 1, "date": int(time.time()), "text": p.get("text", ""),
           "chat": {"id": p.get("chat_id", 1001), "type": p.get("chat_type", "private"), "title": p.get("chat_title")},
           "from": {"id": p.get("from_id", 5001), "is_bot": False, "first_name": p.get("first_name", "Member")}}}
    return channels.simulate(channels.handle_update, upd)   # D7: practice check-ins are saved as DEMO
@router.post("/api/channels/telegram/webhook/{secret}")
async def tg_webhook(secret: str, request: Request):
    if not channels.verify_secret(secret): raise HTTPException(404)
    return channels.handle_update(await request.json())
@router.get("/api/channels/telegram/messages")
def tg_messages(chat_id: str = "", u=Depends(R("channels"))): return channels.conversation(chat_id or None, channel="telegram")
@router.get("/api/channels/{channel}/messages")
def ch_messages(channel: str, chat_id: str = "", u=Depends(R("channels"))): return channels.conversation(chat_id or None, channel=channel)
# Simulators (owner/coach) run the SAME handler the provider webhooks would; webhooks verify a local mock secret.
@router.post("/api/channels/slack/simulate")
def slack_simulate(p: dict = Body(...), u=Depends(R("channels"))):
    V.scalars(p, ("text", "user", "channel", "channel_type"), maxlen=8000)
    dm = p.get("channel_type", "im") == "im"
    return channels.simulate(channels.slack_event, {"type": "event_callback", "event": {"type": "app_mention" if p.get("mention") else "message", "user": p.get("user", "U0MEMBER1"),
                                 "text": p.get("text", ""), "channel": p.get("channel", "D0DM1" if dm else "C0GROUP1"), "channel_type": "im" if dm else "channel"}})
@router.post("/api/channels/slack/events")
async def slack_events(request: Request):
    raw = await request.body()
    if not channels.slack_verify(request.headers.get("x-slack-request-timestamp"), raw, request.headers.get("x-slack-signature")): raise HTTPException(401)
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400) from None
    if not isinstance(event, dict): raise HTTPException(400)
    return channels.slack_event(event)
@router.post("/api/mail/events/sendgrid")
async def sendgrid_events(request: Request):
    from . import signup_mail
    raw = await request.body()
    key = os.environ.get("SENDGRID_EVENT_PUBLIC_KEY") or ""
    if not signup_mail.verify_event_signature(key, request.headers.get("x-twilio-email-event-webhook-timestamp"), raw, request.headers.get("x-twilio-email-event-webhook-signature")): raise HTTPException(401)
    try: body = json.loads(raw or b"[]")
    except ValueError: raise HTTPException(400)
    return signup_mail.record_events(body if isinstance(body, list) else [])
@router.post("/api/channels/email/inbound")
async def email_inbound_hook(request: Request):
    raw = await request.body()
    if not channels.email_verify(request.headers.get("x-opai-timestamp"), raw, request.headers.get("x-opai-signature")): raise HTTPException(401)
    try: body = json.loads(raw or b"{}")
    except ValueError: raise HTTPException(400)
    return channels.email_webhook(V.scalars(body, ("from", "subject", "text", "message_id"), maxlen=50000))
@router.post("/api/channels/email/simulate")
def email_simulate(p: dict = Body(...), u=Depends(R("channels"))): return channels.simulate(channels.email_inbound, V.scalars(p, ("from", "subject", "text"), maxlen=50000))
@router.post("/api/channels/sms/simulate")
def sms_simulate(p: dict = Body(...), u=Depends(R("channels"))): return channels.simulate(_e, channels.sms_inbound, {"From": V.s(p, "from", maxlen=200) or None, "Body": V.s(p, "text", maxlen=5000)})
@router.post("/api/channels/phone/simulate")
def phone_simulate(p: dict = Body(...), u=Depends(R("channels"))): return _e(channels.phone_call, p)
_CH_NAME = {"telegram": "Telegram", "slack": "Slack", "email": "Email", "sms": "SMS", "whatsapp": "WhatsApp", "phone": "Phone", "voice": "Voice calls"}
_CH_SOON = ("sms", "phone", "voice")   # no member connect path yet

def _member_channels(out):
    """Launch ONE A-13: members see one plain line per channel (never a switch, vault or provider-API wording)."""
    for c, row in out.items():
        if not isinstance(row, dict): continue
        name = _CH_NAME.get(c, c.title())
        if row.get("transport") == "live" or row.get("provider") == "live": row["go_live"] = ""; continue
        soon = c in _CH_SOON
        row["go_live"] = "Coming soon." if soon else f"Not connected yet. Connect {name} in Connections."
        row["reasons"] = [row["go_live"]]; row["coming_soon"] = soon
    return out

@router.get("/api/channels/status")
def ch_status(u=Depends(R("chat"))):
    out = _ch_status(u)
    if not __import__("operator_ai.tenancy", fromlist=["x"]).is_client(): return out
    return {c: r for c, r in _member_channels(out).items() if not (isinstance(r, dict) and r.get("coming_soon"))}   # L-08: no "coming soon" rows

def _ch_status(u):
    linked = {r["channel"]: r["n"] for r in db.q("SELECT channel, COUNT(*) n FROM channel_links WHERE linked IS NOT NULL GROUP BY channel")}
    from . import live_ops
    if live_ops.real():   # P1: real instance shows the true transport (live, or not connected with the reasons), never "mock"
        from . import channels_ext as CX
        def row(c, n):
            cap = CX.capability(c)
            rs = cap["reasons"]
            if __import__("operator_ai.tenancy", fromlist=["x"]).is_client() and not cap["available"]:   # Launch FINAL A-13: one plain line for members, never gate names
                rs = [f"Not connected yet: connect {({'sms': 'SMS', 'whatsapp': 'WhatsApp'}).get(c, c.title())} in Connections."]
            return {"transport": "live" if cap["available"] else "not_connected", "go_live": channels.GO_LIVE[c], "linked": n, "reasons": rs}
        return {**{c: row(c, linked.get(c, 0)) for c in ("telegram", "slack", "email", "sms", "whatsapp")},   # master II-8: WhatsApp listed too
                "phone": {"transport": "not_connected", "go_live": channels.GO_LIVE["phone"], "linked": linked.get("sms", 0)},
                "voice": {"provider": "not_connected", "go_live": channels.GO_LIVE["voice"], "quota": channels.voice_quota(u["username"])}}
    return {**{c: {"transport": "mock", "go_live": channels.GO_LIVE[c], "linked": linked.get(c, 0)} for c in ("telegram", "slack", "email", "sms", "whatsapp")},
            "phone": {"transport": "mock", "go_live": channels.GO_LIVE["phone"], "linked": linked.get("sms", 0)},
            "voice": {"provider": "mock", "go_live": channels.GO_LIVE["voice"], "quota": channels.voice_quota(u["username"])}}
@router.post("/api/voice/start", summary="Start a voice call (needs consent)")
def v_start(p: dict = Body(..., examples=[{"consent": True}]), u=Depends(R("voice"))):
    """Start a voice session. Body: {"consent": true}. `consent` (boolean, required) is the caller's agreement to the call being
    transcribed and saved to their chats; it must be the JSON value true (a string or a number is not consent). Without it the
    answer is 400 and no session is created. 200: {"session_id": int, "quota": {...}, "provider": "mock"}. See docs/API_VOICE.md."""
    if p.get("consent") is not True:
        raise HTTPException(400, "Voice calls need the caller's consent to record and transcribe first. Send {\"consent\": true} in the request body.")
    return {"session_id": _e(channels.voice_start, u, True), "quota": channels.voice_quota(u["username"]), "provider": "mock"}
@router.post("/api/voice/{sid}/say")
def v_say(sid: int, p: dict = Body(...), u=Depends(R("voice"))):
    text = V.s(p, "text", maxlen=4000).strip()
    if not text: raise HTTPException(400, "say something")
    return _e(channels.voice_say, sid, u, text)
@router.post("/api/voice/{sid}/end")
def v_end(sid: int, u=Depends(R("voice"))): return _e(channels.voice_end, sid, u)

# ---------- owner console ----------
@router.get("/api/owner/personality")
def get_pers(u=Depends(R("chat"))):
    if u.get("role") != "owner":
        from fastapi.responses import JSONResponse
        from . import config
        # Legacy callers still display the public brand on denial. No console settings are read.
        return JSONResponse({"owner_display_name": config.PRODUCT_BRAND, "assistant_name": config.PRODUCT_BRAND}, status_code=403)
    from . import tenancy
    p = console.personality()
    # Final 3 Dec 1.2.4: the full voice instructions are the platform's own. A member workspace's owner gets the short view too:
    # the Console is hidden in member workspaces (auth.TENANT_HIDE), and the server must not rely on the UI hiding it.
    if u["role"] == "owner" and not tenancy.is_client(): return p
    return {"owner_display_name": console.member_owner_name(), "assistant_name": p["assistant_name"]}
@router.put("/api/owner/personality")
def put_pers(p: dict = Body(...), u=Depends(R("console"))): return _e(console.set_personality, p, u["username"])
@router.get("/api/owner/kb")
def kb(u=Depends(R("console"))): return console.kb_overview()
@router.get("/api/owner/kb/{corpus}")
def kb_docs(corpus: str, q: str = "", u=Depends(R("console"))): return _e(console.kb_docs, corpus, q)
@router.post("/api/owner/kb/priority")
def kb_priority(p: dict = Body(...), u=Depends(R("console"))): return _e(console.set_priority, V.s(p, "corpus", maxlen=80), p.get("priority", 1.0) if isinstance(p.get("priority", 1.0), (int, float)) and not isinstance(p.get("priority"), bool) else V.s(p, "priority", "1.0", maxlen=20), u["username"])
@router.post("/api/owner/kb/docs")
def kb_add(p: dict = Body(...), u=Depends(R("console"))): return _e(console.add_owner_doc, V.s(p, "title", maxlen=500), V.s(p, "text", maxlen=200000), u["username"])
@router.get("/api/owner/queries")
def queries(u=Depends(R("console"))): return console.recent_queries()
@router.get("/api/owner/members")
def members(u=Depends(R("console"))): return console.members()
@router.post("/api/owner/members/invite")
def invite(p: dict = Body(...), u=Depends(R("console"))):
    rows = p.get("rows") or []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):   # audit 596 item 21 (found by the wrong-type walk): {"rows": {...}} was a KeyError (500)
        raise HTTPException(422, "'rows' must be a list of {email, name} objects")
    return console.invite(rows, u["username"])
def _no_mock_payments():
    """G12: mock payment routes don't exist on the hosted app. OPERATOR_ENV=production already answers 403 (live_ops guard); on the
    public host without that flag they are a plain 404. Real Stripe events have one path: /api/billing/stripe/webhook."""
    from . import public_edge, live_ops
    if public_edge.public_host() or live_ops.production(): raise HTTPException(404, "Not Found")
@router.post("/api/owner/members/simulate-payment")
def sim_pay(p: dict = Body(...), u=Depends(R("console"))):
    _no_mock_payments()
    return _e(console.simulate_payment, V.s(p, "email", maxlen=200).strip().lower(), V.s(p, "name", maxlen=200) or "New member", V.s(p, "type", "checkout.session.completed", maxlen=80))
@router.post("/api/payments/mock/webhook")
async def pay_webhook(request: Request):
    _no_mock_payments()
    body = await request.body()
    try: return console.payment_webhook(body, request.headers.get("x-mock-signature", ""), request.headers.get("stripe-signature", ""))
    except connectors.NeedsLogin as e: raise HTTPException(409, str(e))
    except PermissionError: raise HTTPException(401, "bad signature")
    except ValueError as e: raise HTTPException(400, str(e))
@router.get("/api/owner/alerts")
def alerts(u=Depends(R("console"))):
    from . import live_ops
    return live_ops.alerts() if live_ops.real() else console.engagement_alerts()
@router.post("/api/owner/alerts/digest")
def digest(u=Depends(R("console"))):
    from . import live_ops
    if live_ops.real():   # approval queue only; internal, never sent
        body, n = live_ops.digest_body()
        qid = db.enqueue(None, "console", "owner digest", "internal (not sent)", "owner", "Weekly owner digest", body, {"report": True, "prospect_facing": False}, False)
        db.audit(u["username"], "digest_drafted", f"queue:{qid}"); return {"queue_id": qid, "count": n}
    return console.draft_digest(u["username"])

# ---------- sales-call review (consent-gated) + voice note -> deck ----------
from . import call_review, voice_deck
auth.ACCESS.update({"calls": {"owner", "coach", "closer", "setter"}, "deck": {"owner", "coach", "student"}})
@router.post("/api/calls/consent")
def call_consent(p: dict = Body(...), u=Depends(R("calls"))):
    return {"consent_id": _e(call_review.record_consent, p.get("call_ref"), p.get("parties"), u["username"], p.get("note", ""))}
def _my_consent(cid, u):
    """sweep t981u: a consent record (who was on a call, and how they agreed) is read or withdrawn by the person who recorded it, a rep on
    a call reviewed under it, or the owner/coach. Anyone else gets 404, the same as an id that doesn't exist."""
    c = call_review.consent(cid)
    if not c: raise HTTPException(404)
    if u.get("role") not in ("owner", "coach") and c.get("recorded_by") != u["username"]:
        if not db.q("SELECT 1 FROM calls WHERE consent_id=? AND (reviewed_by=? OR rep=?) LIMIT 1", (cid, u["username"], u["username"]), one=True): raise HTTPException(404)
    return c
@router.get("/api/calls/consent/{cid}")
def call_consent_get(cid: int, u=Depends(R("calls"))): return _my_consent(cid, u)
@router.post("/api/calls/consent/{cid}/withdraw")
def call_withdraw(cid: int, u=Depends(R("calls"))): _my_consent(cid, u); return _e(call_review.withdraw, cid, u["username"])
@router.post("/api/calls/review")
def call_review_api(p: dict = Body(...), u=Depends(R("calls"))):
    V.scalars(p, ("consent_id", "rep", "transcript", "audio_b64", "audio_name", "file_b64", "file_name"))
    from . import usage as _us
    blob, name = p.get("file_b64") or p.get("audio_b64"), p.get("file_name") or p.get("audio_name") or "call.mp3"
    try:
        # t985u: ONE ledger row for the whole review (speaker labelling + the full AI review); a review that fails charges nothing.
        # The rules-only review costs nothing, so a workspace at 0 credits still gets it.
        with _us.one_charge("agent reviewer", label="Sales-call review", cap=1e12) as box:
            rep = (p.get("rep") if u["role"] in ("owner", "coach") else None) or u["username"]   # perf1216 s6: only staff file a review under another rep's name
            out = call_review.review(p.get("consent_id"), rep, u["username"], transcript=p.get("transcript"),
                                     audio_b64=blob, audio_name=name, demo=_pitch() and bool(p.get("demo", True)),
                                     _transcribe=(lambda data, nm: call_file_text(u["username"], nm, data)) if p.get("file_b64") else None)   # audio_b64: the older local-transcription path, unchanged
        out["cost_credits"] = (box or {}).get("credits") or 0
        return out
    except call_review.ConsentError as e: raise HTTPException(412, str(e))
    except ValueError as e: raise HTTPException(400, str(e))

CALL_FILE_SHORT = ("I couldn't get enough words out of that file to review it (a call needs 80 or more). Nothing was stored or charged. "
                   "Try the transcript as text, or a clearer recording.")
def call_file_text(username, name, data):
    """t985u: the words of an uploaded call (txt, vtt, srt, Word, PDF, audio or video), read the same way chat attachments are. Called only
    after the consent check. The working copy is removed once its words are read: the review keeps the transcript, under the consent record."""
    from . import uploads
    try: m = uploads.save(username, name, data)
    except uploads.UploadError as e: raise ValueError(f"{e} Nothing was reviewed or charged.") from None
    text = ""
    try:
        text = (uploads.load(username, m["id"]) or {}).get("text") or ""
    finally:
        try:
            d = uploads._dir(username)
            for f in d.glob(f"{m['id']}.*"): f.unlink(missing_ok=True)
        except Exception: pass
    if len(text.split()) < 80: raise ValueError((m.get("note") + " " if m.get("note") else "") + CALL_FILE_SHORT)
    return text
@router.get("/api/calls")
def calls(u=Depends(R("calls"))):
    mine = u.get("role") not in ("owner", "coach")   # reps see only the calls they reviewed or were reviewed on
    rows = db.q("SELECT id, call_ref, rep, source, overall, leak, created, consent_id, transcript IS NULL AS transcript_deleted FROM calls"
                + (" WHERE reviewed_by=? OR rep=?" if mine else "") + " ORDER BY id DESC LIMIT 200", (u["username"], u["username"]) if mine else ())
    who = u["username"] if mine else None
    try: trends = call_review.rep_trends(who)
    except Exception: trends = {}
    try: drills = call_review.list_drills(who)
    except Exception: drills = []
    return {"calls": rows, "trends": trends, "drills": drills}
@router.get("/api/calls/{cid}")
def call_get(cid: int, u=Depends(R("calls"))):
    r = db.q("SELECT * FROM calls WHERE id=?", (cid,), one=True)
    if not r or (u.get("role") not in ("owner", "coach") and u["username"] not in (r.get("reviewed_by"), r.get("rep"))): raise HTTPException(404)
    try:
        result = json.loads(r["result"] or "{}")
        if not isinstance(result, dict):
            result = {}
    except Exception:
        result = {}  # corrupt/non-JSON seed rows must not 500
    r["result"] = result
    r["consent"] = call_review.consent(r["consent_id"])
    return r
@router.post("/api/calls/drills/{did}/done")
def drill_done(did: int, u=Depends(R("calls"))):
    d = db.q("SELECT rep FROM drills WHERE id=?", (did,), one=True)   # sweep t981u: your own drill (or any, for the owner/coach)
    if not d or (u.get("role") not in ("owner", "coach") and d.get("rep") != u["username"]): raise HTTPException(404)
    call_review.done_drill(did, u["username"]); return {"ok": True}

def _deck_audit(p, u):
    from . import agent
    return u.get("role") == "owner" and not agent._member_facing(u) and not (p.get("member_view") or p.get("client"))


@router.post("/api/deck/from-voice-note")
def deck(p: dict = Body(...), u=Depends(R("deck"))):
    V.scalars(p, ("transcript", "audio_b64", "audio_name", "title")); text, times = V.s(p, "transcript", maxlen=200000), None
    if p.get("audio_b64"):
        import base64
        text = _e(call_review.transcribe_audio, base64.b64decode(p["audio_b64"]), p.get("audio_name") or "note.m4a")
    from . import member_context, member_facts
    try:
        brand = member_context._client(u, p["client"])["name"] if p.get("client") else member_facts.business_name(u)
    except LookupError:
        raise HTTPException(404, "Client not found")
    o = _e(voice_deck.build, text, p.get("title") or "Voice note", times, internal=_deck_audit(p, u))
    db.audit(u["username"], "deck_outline_built", "voice_deck", f"{len(o['slides'])} slides")
    return {**o, "canva_brief": voice_deck.canva_brief(o, brand or "Your business")}
@router.post("/api/deck/export.pptx")
def deck_pptx(p: dict = Body(...), u=Depends(R("deck"))):
    """Download the cited outline as a .pptx built on this machine (no Canva, no upload)."""
    if not isinstance(V.d(p, "outline").get("slides"), list) or not p["outline"]["slides"]: raise HTTPException(400, "build an outline first")
    data = voice_deck.to_pptx(p["outline"], internal=_deck_audit(p, u)); db.audit(u["username"], "deck_pptx_export", "voice_deck", f"{len(p['outline']['slides'])} slides")
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", p["outline"].get("title") or "deck")[:40] or "deck"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    headers={"Content-Disposition": f'attachment; filename="{name}.pptx"'})
@router.post("/api/deck/to-webinar-chain")
def deck_chain(p: dict = Body(...), u=Depends(R("chain"))):
    from . import webinar_chain
    if not isinstance(V.d(p, "outline").get("slides"), list) or not p["outline"]["slides"]: raise HTTPException(400, "build the outline first")
    return {"run_id": launch(webinar_chain.run, {"voice_outline": p["outline"]}, by=u["username"]), "note": "Webinar chain run (DEMO student) with your voice-note outline in the slide script and the Canva brief. Drafts only."}

# ---------- lead-magnet minis + embed widget (§12 rows 27, 33). Public routes are local preview only; publishing needs approval ----------
from . import minis
from fastapi.responses import HTMLResponse
auth.ACCESS.update({"minis": {"owner", "coach"}})
_MINI_HITS = {}
def _mini_rate(request: Request, per_min=20):
    from .buyer import client_ip
    ip = client_ip(request); now = time.time()
    hits = [t for t in _MINI_HITS.get(ip, []) if now - t < 60]
    if len(hits) >= per_min: raise HTTPException(429, "too many questions, try again in a minute")
    hits.append(now); _MINI_HITS[ip] = hits
_WIDGET_CSP = {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors *",
               "X-Robots-Tag": "noindex", "Cache-Control": "no-cache"}
@router.get("/api/minis")
def mini_list(u=Depends(R("minis"))): return {"minis": minis.list_all(), "go_live": minis.GO_LIVE}
@router.post("/api/minis")
def mini_create(p: dict = Body(...), u=Depends(R("minis"))):
    return _e(minis.create, u["username"], V.s(p, "name", maxlen=200), V.s(p, "intro", maxlen=2000), [V.s({"t": t}, "t", label="topics", maxlen=200) for t in V.l(p, "topics")], V.i(p, "max_questions", 3, lo=1, hi=10), V.s(p, "cta", maxlen=500))
@router.post("/api/minis/{mid}/status")
def mini_status(mid: int, p: dict = Body(...), u=Depends(R("minis"))): return _e(minis.set_status, mid, p.get("status"), u["username"])
def _private_mini(slug, request, *, ask=False):
    # Mini IDs as well as slugs resolve through minis.get().
    m = minis.get(slug)
    if m and m["by"].startswith("demo-eval-") and m["slug"].startswith("demo-hooks-"):
        if db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='eval_identities'", one=True) and db.q(
                "SELECT 1 FROM eval_identities WHERE username=? AND mini=?", (m["by"], m["id"]), one=True):
            if not ask or (auth.current(request) or {}).get("username") != m["by"]:
                raise HTTPException(404, "Unknown preview")


@router.post("/api/mini/{slug}/ask")
def mini_ask(slug: str, request: Request, p: dict = Body(...)):
    _mini_rate(request)
    _private_mini(slug, request, ask=True)
    try: return minis.ask(slug, p.get("visitor"), p.get("question"), net=__import__("operator_ai.buyer", fromlist=["client_ip"]).client_ip(request))
    except LookupError as e: raise HTTPException(404, str(e))
    except ValueError as e: raise HTTPException(400, str(e))
@router.post("/api/mini/{slug}/lead")
def mini_lead(slug: str, request: Request, p: dict = Body(...)):
    _mini_rate(request)
    _private_mini(slug, request)
    try: return minis.capture(slug, p.get("visitor"), p.get("name"), p.get("email"), bool(p.get("consent")))
    except LookupError as e: raise HTTPException(404, str(e))
    except ValueError as e: raise HTTPException(400, str(e))
@router.get("/mini/{slug}", include_in_schema=False)
def mini_page(slug: str, request: Request):
    _private_mini(slug, request)
    h = minis.widget_html(slug)
    if not h: raise HTTPException(404)
    return HTMLResponse(h, headers=_WIDGET_CSP)
@router.get("/mini-widget.js", include_in_schema=False)
def mini_js(): return Response(minis.WIDGET_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})
@router.get("/embed.js", include_in_schema=False)
def embed_js(): return Response(minis.EMBED_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

# ---------- curated integrations list (§12 row 22: a curated catalogue instead of an open marketplace) ----------
INTEGRATIONS = [
    ("telegram", "Telegram bot", "channel", "built (mock transport)", channels.GO_LIVE["telegram"], "channels"),
    ("slack", "Slack app", "channel", "built (mock transport)", channels.GO_LIVE["slack"], "channels"),
    ("email", "Email channel", "channel", "built (mock transport)", channels.GO_LIVE["email"], "channels"),
    ("sms", "SMS", "channel", "built (mock transport)", channels.GO_LIVE["sms"], "channels"),
    ("phone", "Phone calls", "channel", "built (mock provider)", channels.GO_LIVE["phone"], "channels"),
    ("voice", "Web voice calls", "channel", "built (mock provider)", channels.GO_LIVE["voice"], "chat"),
    ("meta_ads", "Meta Ads (read-only)", "data", "built (fixtures)", connectors.GO_LIVE, "console"),
    ("ghl", "CRM (read-only)", "data", "built (fixtures)", connectors.GO_LIVE, "console"),
    ("payments", "Payments webhook (Stripe-shaped)", "members", "built (mock payments)", "needs credentials + approval", "console"),
    ("mcp", "MCP server (read-only)", "developer", "built (local)", "local only: hosting it needs approval", "console"),
    ("canva", "Canva design brief", "creative", "built (text brief)", "making the design in Canva needs approval", "deck"),
    ("embed", "Website embed / lead-magnet mini", "growth", "built (local preview)", minis.GO_LIVE, "console"),
    ("drive", "Google Drive source sync", "knowledge", "not built", "needs Google Drive credentials + approval", ""),
    ("youtube", "YouTube source sync", "knowledge", "blocked", "YouTube bot check (not bypassed)", ""),
]
REAL_MAP = {"telegram": "telegram", "slack": "slack", "email": "mailbox", "sms": "twilio", "phone": "twilio", "voice": "voice",
            "meta_ads": "meta_ads", "ghl": "ghl", "payments": "stripe", "embed": "hosting", "drive": "drive", "mcp": "hosting"}
@router.get("/api/integrations")
def integrations(u=Depends(R("console"))):
    from . import live_ops, connections
    if live_ops.real():
        st = {c["id"]: c for c in connections.status()}; out = []
        for a, b, c, d, e, f in INTEGRATIONS:
            cid = REAL_MAP.get(a)
            if a == "youtube": d, e = "live (Mac caption lane)", "captions pulled on the owner's Mac and ingested here; nothing fetched from this box"
            elif a == "canva": d = "built (text brief)"
            elif cid: d, e = ("connected (read-only test passed)" if (st[cid]["last_test"] or {}).get("ok") else "key saved: run the connection test") if st[cid]["ready"] else st[cid]["needs"], "Connections"
            out.append(dict(id=a, name=b, group=c, status=d, go_live=e, view="settings" if cid else f, connection=cid))
        return {"integrations": out, "note": "Each integration is read-only or approval-gated. Saved keys are encrypted and never shown again."}
    return {"integrations": [dict(id=a, name=b, group=c, status=d, go_live=e, view=f) for a, b, c, d, e, f in INTEGRATIONS],
            "note": "Curated list: each integration is reviewed and read-only or approval-gated; there is no open app marketplace."}

# ---- 'Live (owner)' workspace: REAL data (operator_ai/live_data.py). Owner role AND a non-demo account; read-only; counts-only audit ----
auth.ACCESS["live"] = {"owner"}
def LIVE(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    if u["role"] != "owner" or u.get("demo", 1): raise HTTPException(403, "The Live workspace needs the real owner account (not the demo)")
    return u

@router.get("/api/live/summary")
def live_summary(u=Depends(LIVE)):
    from . import live_data as L
    from . import server_paths
    s = L.summary(); L.audit(u["username"], "summary", s["prospects"])
    # The operator inventory identifies the exact administrator login. The
    # workspace displays the generic service label instead.
    s["logins"] = [{**row, "feature": re.sub(r"^CRM ", "GoHighLevel ", row["feature"])} for row in s["logins"]]
    return {**s, "sources": [{**x, "path": server_paths.show(x.get("path"))} for x in s.get("sources") or []]}   # item 13: the file, not the host's folders
@router.get("/api/live/prospects")
def live_prospects(u=Depends(LIVE)):
    from . import live_data as L
    ps = L.prospects(); L.audit(u["username"], "prospects", len(ps))
    return {"label": L.LABEL, "paused": L.paused(), "prospects": sorted(ps, key=lambda p: (p["last_touch"] or "", p["score"] or 0), reverse=True)}
@router.get("/api/live/diagnostic")
def live_diagnostic(u=Depends(LIVE)):
    from . import live_data as L
    out = L.diagnostic(); L.audit(u["username"], "diagnostic", out["funnel"]["sent"]); return out
@router.get("/api/live/lead-rescue")
def live_lead_rescue(u=Depends(LIVE)):
    from . import live_data as L
    out = L.lead_rescue(profile=member_context.profile(u["username"])); L.audit(u["username"], "lead_rescue", len(out["leads"])); return out
@router.post("/api/live/lead-rescue")
def live_lead_rescue_queue(p: dict = Body(default={}), u=Depends(LIVE)):
    """queue_dms=true puts Instagram DM drafts in the approval queue (never email, never auto-send)."""
    from . import live_data as L
    out = L.lead_rescue(profile=member_context.profile(u["username"]), queue_dms=bool(p.get("queue_dms")), by=u["username"])
    L.audit(u["username"], "lead_rescue", len(out.get("queued") or out["leads"])); return out
@router.get("/api/live/setter-audit")
def live_setter_audit(u=Depends(LIVE)):
    from . import live_data as L
    out = L.setter_audit(); L.audit(u["username"], "setter_audit", len(out.get("setters", []))); return out
@router.get("/api/live/skool")
def live_skool(u=Depends(LIVE)):
    from . import live_data as L
    out = L.skool(); L.audit(u["username"], "skool", len(out["series"])); return out
@router.get("/api/live/logins")
def live_logins(u=Depends(R("settings"))):
    from . import live_data as L
    return {"logins": L.LOGINS}


# ---------- connection vault (real owner only; values are never returned) ----------
def OWNER_REAL(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    if u["role"] != "owner" or u.get("demo", 1): raise HTTPException(403, "Connections are for the real owner account only")
    return u


def _delivery_site(slug, u):
    from . import sites, funnel_delivery, exec_hub
    m = sites._own(slug, u)
    if m.get("archived") or m.get("demo") or (m.get("domain_funnel") or {}).get("sandbox") or not exec_hub._workspace_active():
        raise HTTPException(403, "Use an active workspace and a real funnel to manage CRM delivery.")
    return funnel_delivery


@router.get("/api/mbang/sites/{slug}/research")
def funnel_research(slug: str, u=Depends(OWNER_REAL)):
    from . import sites
    m = sites._own(slug, u)
    report = m.get("market_review") or {"status": "unavailable", "sources": []}
    return {**report, "layout": (m.get("copy") or {}).get("composition")}


@router.get("/api/mbang/sites/{slug}/delivery")
def funnel_destination(slug: str, before: float = 0, u=Depends(OWNER_REAL)):
    return _delivery_site(slug, u).dashboard(slug, before)


@router.post("/api/mbang/sites/{slug}/delivery")
def set_funnel_destination(slug: str, p: dict = Body(...), u=Depends(OWNER_REAL)):
    mod = _delivery_site(slug, u)
    mod.configure(slug, p, u)
    return mod.dashboard(slug)


@router.post("/api/mbang/sites/{slug}/delivery/test")
def test_funnel_destination(slug: str, request: Request, p: dict = Body(...), u=Depends(OWNER_REAL)):
    _mini_rate(request, per_min=8)
    mod = _delivery_site(slug, u)
    mod.test_hook(slug, p, u)
    return mod.dashboard(slug)


@router.post("/api/mbang/sites/{slug}/delivery/{event}/send")
def send_funnel_contact(slug: str, event: str, request: Request, p: dict = Body(...), u=Depends(OWNER_REAL)):
    _mini_rate(request)
    mod = _delivery_site(slug, u)
    mod.send(slug, event, p, u)
    return mod.dashboard(slug)


@router.get("/api/owner/connections")
def conns(u=Depends(OWNER_REAL), request: Request = None):
    from . import connections, tenancy
    cards = connections.status(for_member=None)
    # Owner connector inventory clients use the legacy label as a lookup key.
    # Browser cards, tenant APIs and display titles always use the CRM wording.
    if (request is not None and not tenancy.is_client() and u["role"] == "owner"
            and not any(h in request.headers for h in ("sec-fetch-mode", "origin", "referer"))):
        for card in cards:
            if card["id"] == "ghl":
                card["label"] = "GoHighLevel"
    from . import ghl_oauth
    choice = ghl_oauth.choices(u["username"])
    if choice:
        for card in cards:
            if card["id"] == "ghl": card["pick"] = choice
    return {"connections": cards, "providers": connections.providers(cards), "groups": connections.GROUP_ORDER, "storage": "Saved values are encrypted and never shown again, logged or exported.",
            "tests": "Each test is a single read (who-am-I or account lookup). Nothing is sent, posted or bought."}
@router.post("/api/owner/connections/{cid}")
def conn_save(cid: str, p: dict = Body(...), u=Depends(OWNER_REAL)):
    from . import connections
    cid = connections.canon(cid)   # S9: "ghl_full" is the one GoHighLevel card
    if cid not in connections.CONN: raise HTTPException(404)
    return connections.save(cid, p.get("values") or {}, u["username"])
@router.post("/api/owner/connections/{cid}/verify")
def conn_verify(cid: str, p: dict = Body(...), u=Depends(OWNER_REAL)):
    from . import private_connections as private
    if cid not in private.HELP: raise HTTPException(404)
    return private.connect(cid, p.get("values"), u["username"])

@router.post("/api/owner/connections/{cid}/test")
def conn_test(cid: str, u=Depends(OWNER_REAL)):
    from . import connections
    cid = connections.canon(cid)   # S9: "ghl_full" is the one GoHighLevel card
    if cid not in connections.CONN: raise HTTPException(404)
    return connections.test(cid, u["username"])
@router.delete("/api/owner/connections/{cid}")
def conn_clear(cid: str, u=Depends(OWNER_REAL)):
    from . import connections
    cid = connections.canon(cid)   # S9: "ghl_full" is the one GoHighLevel card
    if cid not in connections.CONN: raise HTTPException(404)
    return connections.clear(cid, u["username"])

# ---------- real-owner rows: profile from files, prefill, onboarding, accountability, weekly ----------
@router.get("/api/prefill/{kind}")
def prefill(kind: str, u=Depends(R("profile")), client: str = ""):
    if client and kind in ("webinar_ops", "ads_brief"):
        from . import client_memory
        info = client_memory.get(u, client)
        if not info:
            raise HTTPException(404, "Client not found")
        if kind == "ads_brief":
            p = info.get("profile") or {}
            offer = client_memory._sec(p, "offer")
            return {"brief": ": ".join(filter(None, (offer, client_memory._sec(p, "funnel")))) if offer else ""}
        return {"label": "Enter registration and attendance figures for " + info["name"] + ".",
                "fields": {"title": info["name"] + " webinar"}}
    from . import live_ops, tenancy
    if tenancy.is_client() or not live_ops.real() or u["role"] != "owner": return {"label": "Start blank.", "demo": False}   # P9 #7: never the owner's files
    return live_ops.prefill(kind)
@router.get("/api/profile/from-sources")
def prof_sources(u=Depends(OWNER_REAL)):
    from . import live_ops
    return live_ops.profile_from_sources()
@router.post("/api/profile/from-sources")
def prof_sources_save(p: dict = Body(default={}), u=Depends(OWNER_REAL)):
    from . import live_ops
    f = live_ops.profile_from_sources()["fields"]; keep = set(p.get("fields") or f)
    return workers.put_profile(u["username"], {k: v for k, v in f.items() if k in keep}, u["username"])
@router.get("/api/live/onboarding")
def live_onb(u=Depends(OWNER_REAL)):
    from . import live_ops
    return live_ops.onboarding()
@router.post("/api/live/onboarding/seen")
def live_onb_seen(u=Depends(OWNER_REAL)):
    from . import live_ops
    return live_ops.mark_onboarded(u["username"])
@router.post("/api/live/onboarding/queue")
def live_onb_queue(u=Depends(OWNER_REAL)):
    """Welcome post as a DRAFT in the approval queue. The owner posts it in Skool himself; nothing is posted from here."""
    from . import live_ops, community_ops
    o = live_ops.onboarding(); body = o["welcome_draft"]
    pr = community_ops.promise_check(body)   # Package 59: a welcome that promises a live event is flagged for the owner to confirm before posting
    qid = db.enqueue(None, "onboarding", "skool post (you post it)", "draft (not posted)", "Skool community", f"[DRAFT] Welcome post for {_pl.n(o['pending_welcome'], 'new member')}", body,
                     {"prospect_facing": False, "client_asset": True, "post_yourself": True, "promises_to_confirm": pr["unconfirmed"]}, False)
    db.audit(u["username"], "welcome_drafted", f"queue:{qid}"); return {"queue_id": qid, "promises_to_confirm": pr["unconfirmed"]}
@router.get("/api/live/accountability")
def live_acc(u=Depends(OWNER_REAL)):
    from . import live_ops
    return live_ops.accountability()
@router.get("/api/live/weekly")
def live_weekly(u=Depends(OWNER_REAL)):
    from . import live_ops
    return {"weeks": live_ops.weekly(12), "targets": live_ops.targets()}
@router.post("/api/live/targets")
def live_targets(p: dict = Body(...), u=Depends(OWNER_REAL)):
    from . import live_ops
    t = live_ops.targets()
    for k in live_ops.TARGETS:
        if k in p:
            try: t[k] = max(0, float(p[k]))
            except (TypeError, ValueError): raise HTTPException(400, f"{k} must be a number")
    settings.put("owner_targets", t, u["username"]); return t


# ---------- Beyond parity (SPEC §14): 13 owner features on real data (operator_ai/beyond.py). Real owner only. ----------
from . import beyond
auth.ACCESS["beyond"] = {"owner"}
def _b(fn, *a, **k):
    try: return fn(*a, **k)
    except ValueError as e: raise HTTPException(400, str(e))
@router.get("/api/beyond")
def beyond_index(u=Depends(OWNER_REAL)): return {"features": [{"rank": r, "key": k, "name": n} for r, k, n in beyond.FEATURES]}
@router.post("/api/beyond/roast")
def b_roast(p: dict = Body(...), u=Depends(OWNER_REAL)):
    from . import input_types
    input_types.text_fields(p, "text", "doc", "title", "kind")   # audit 596 item 21: {"text": 123} was an AttributeError (500); a wrong type is a 422
    try: text = p.get("text") or (beyond.strategy_text(p["doc"]) if p.get("doc") else "")
    except ValueError as e: raise HTTPException(400, str(e))
    return _b(beyond.roast, text, p.get("title") or p.get("doc") or "Untitled", p.get("kind", "auto"), u["username"])
@router.get("/api/beyond/roast/docs")
def b_roast_docs(u=Depends(OWNER_REAL)):
    return {"strategy": beyond.strategy_docs(), "history": db.q("SELECT title, MAX(version) v, MAX(created) t FROM roast_docs GROUP BY title ORDER BY t DESC LIMIT 30")}
@router.get("/api/beyond/openers")
def b_openers(u=Depends(OWNER_REAL)): return beyond.opener_lab()
@router.get("/api/beyond/funnel")
def b_funnel(u=Depends(OWNER_REAL)): return beyond.funnel_weeks()
@router.get("/api/beyond/ladder")
def b_ladder(u=Depends(OWNER_REAL)): return beyond.booking_ladder()
@router.post("/api/beyond/ladder/queue")
def b_ladder_q(u=Depends(OWNER_REAL)): return beyond.booking_ladder(queue=True, by=u["username"])
@router.get("/api/beyond/skool")
def b_skool(u=Depends(OWNER_REAL)): return beyond.skool_engine()
@router.post("/api/beyond/skool/queue")
def b_skool_q(u=Depends(OWNER_REAL)): return beyond.skool_engine(by=u["username"], queue=True)
@router.post("/api/beyond/rehearsal")
def b_rehearsal(p: dict = Body(...), u=Depends(OWNER_REAL)):
    return _b(beyond.rehearsal, p.get("transcript"), p.get("audio_b64"), p.get("audio_name") or "rehearsal.m4a", p.get("title") or "Rehearsal", p.get("minutes"), u["username"])
@router.get("/api/beyond/rehearsal")
def b_rehearsals(u=Depends(OWNER_REAL)): return {"history": db.q("SELECT id, title, minutes, wpm, score, created FROM rehearsals ORDER BY id DESC LIMIT 20")}
@router.post("/api/beyond/goal")
def b_goal(p: dict = Body(...), u=Depends(OWNER_REAL)): return _b(beyond.goal_calc, p.get("monthly_goal"), p.get("deal_value"), int(p.get("working_days") or 20))
@router.get("/api/beyond/drills")
def b_drills(u=Depends(OWNER_REAL)): return beyond.drills_for(u)
@router.post("/api/beyond/drills/{cid}")
def b_drill_grade(cid: int, p: dict = Body(...), u=Depends(OWNER_REAL)): return _b(beyond.grade_for, u, cid, p.get("grade"), p.get("answer") or "")
@router.get("/api/beyond/league")
def b_league(u=Depends(OWNER_REAL)): return beyond.setter_league()
@router.get("/api/beyond/star")
def b_star(u=Depends(OWNER_REAL)): return beyond.retention_star()
@router.get("/api/beyond/digest")
def b_digest_preview(u=Depends(OWNER_REAL)): return beyond.weekly_digest(queue=False)
@router.post("/api/beyond/digest")
def b_digest(u=Depends(OWNER_REAL)): return beyond.weekly_digest(by=u["username"], queue=True)
@router.get("/api/beyond/provenance")
def b_prov(u=Depends(OWNER_REAL)): return beyond.provenance_panel()
@router.get("/api/beyond/captions")
def b_captions(q: str = "", u=Depends(OWNER_REAL)): return _b(beyond.caption_search, q)
@router.get("/api/beyond/links/{run_id}")
def b_links(run_id: int, u=Depends(OWNER_REAL)): return beyond.run_links(run_id)
