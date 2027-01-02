"""Routes for the chat-first agent (operator_ai/agent.py). Threads are private to their author. The stream is Server-Sent Events;
GET .../messages is the polling fallback (same events, persisted). Nothing here sends anything anywhere."""
import asyncio, time, json
from . import member_context   # P9 #13: the one member-context contract
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from . import agent, agent_memory, auth, browse, uploads, voice
from . import validate as V

router = APIRouter()
R = auth.require

def _t(tid, u):
    try: return agent.get_thread(tid, u)
    except PermissionError: raise HTTPException(404, "not found")

@router.get("/api/mbang/agent/activity-day")
def workspace_day(u=Depends(R("mbang"))):
    if u["role"] != "owner":
        raise HTTPException(403, "Owner access required.")
    since = time.time() - 86400
    return {"turns":agent.db.q("SELECT COUNT(*) AS n FROM messages WHERE role='user' AND created>?", (since,),one=True)["n"],
            "runs":agent.db.q("SELECT COUNT(*) AS n FROM runs WHERE started>?", (since,),one=True)["n"]}


@router.get("/api/mbang/agent/hello")
def hello(u=Depends(R("mbang"))):
    prof = member_context.profile(u["username"])
    keep = {k: prof.get(k) for k in ("business_name", "niche", "offer", "price", "tone") if prof.get(k) not in (None, "")}
    brand_fields = {"programme":agent.programme()} if u.get("role") == "owner" else {}
    return {**brand_fields, "brand": agent.brand(), "disclosure": agent.disclosure_for(u), "client": agent.client(), "user": u["username"], "role": u["role"],
            "profile": keep, "owner_tools": u["role"] == "owner" and not agent.client()}

@router.get("/api/mbang/agent/threads")
def threads_list(client_id: str = "", q: str = "", project: str = "", show_test: int = 0, u=Depends(R("mbang")), offset: int = 0, limit: int = 0):
    # Apply paging only after ownership, hidden samples and client scope.
    rows = agent.list_threads(u, client_id=client_id or None, q=q, project=project or None, show_test=bool(show_test))
    if q and limit > 0:
        start = max(0, offset)
        end = start + min(limit, 200)
        return {"items": rows[start:end], "next_offset": end if end < len(rows) else None}
    return {"items": rows}   # G34: test chats hidden unless asked

@router.post("/api/mbang/agent/threads")
def threads_new(request: Request, p: dict = Body(default={}), u=Depends(R("mbang"))):
    # perfect-v1: validate BEFORE creating the thread, so a bad body never leaves an empty chat behind (was 200 + empty thread)
    if not isinstance(p, dict): raise HTTPException(422, "body must be a JSON object")
    if p.get("text") is not None and not isinstance(p.get("text"), str): raise HTTPException(422, "text must be a string")
    if p.get("attachments") is not None and not isinstance(p.get("attachments"), list): raise HTTPException(422, "attachments must be a list")
    if len(p.get("attachments") or []) > 6: raise HTTPException(400, "Attach up to six files per message.")
    if "text" in p and not str(p.get("text") or "").strip() and not p.get("attachments"):   # AG-16: an empty message is refused, no empty chat
        raise HTTPException(400, "Type a message first.")
    cid = agent.client_id(p.get("client_id"))
    text = (p or {}).get("text"); atts = (p or {}).get("attachments") if isinstance((p or {}).get("attachments"), list) else []
    has = (isinstance(text, str) and text.strip()) or atts
    if has:
        from . import credits as _crq, control_intent as _ci
        if not (_ci.is_control(text if isinstance(text, str) else "") or __import__("operator_ai.identity_q", fromlist=["x"]).is_free_text(text if isinstance(text, str) else "")): _crq.require("chat_quick")   # F-002: 402 at 0, no empty chat left; A-01: pause/stop/resume are free
        if isinstance(text, str) and not atts:   # live-fixes-3 (#2): a live-web question is confirmed (or refused when short) before any chat exists
            from . import chat_quote as _cqw; _cqw.confirm_web(text)
    tid, regen = None, False
    if cid and has:   # hardening3: a retried send (worker restarted mid-request) returns the first one, never a second chat
        if agent.cid_conflict(u, cid, text): raise HTTPException(409, agent.CID_CONFLICT)
        prev = agent.cid_resume(u, cid)
        if prev and prev[1]: return {"id": prev[0], "message_id": prev[1], "replayed": True}
        if prev: tid, regen = prev[0], prev[2]
    if tid is None:
        tid = agent.new_thread(u, test=request.headers.get("x-operator-test") == "1")
        if cid and has and not agent.cid_claim(u, cid, tid, text):
            prev = agent.cid_resume(u, cid) or (tid, None, False)
            agent.db.x("DELETE FROM threads WHERE id=? AND NOT EXISTS (SELECT 1 FROM messages WHERE thread_id=?)", (tid, tid))
            if agent.cid_conflict(u, cid, text): raise HTTPException(409, agent.CID_CONFLICT)
            if prev[1]: return {"id": prev[0], "message_id": prev[1], "replayed": True}
            raise HTTPException(409, "Still sending that one. Give it a moment.")
    if "for_client" in p:   # P9 #15: the "For: me / <client>" picker on the first message of a new chat
        try: agent.set_for(tid, u, p.get("for_client"))
        except ValueError as e: raise HTTPException(400, str(e))
    if isinstance(p.get("reply_language"), str):
        from .audience_locale import NATIVE
        if p["reply_language"] in NATIVE:
            u = {**u, "_reply_language": p["reply_language"]}
    try: mid = agent.post(tid, u, text if isinstance(text, str) else "", [str(a)[:40] for a in atts], regen=regen) if has else None
    except ValueError as e: raise HTTPException(400, str(e))
    if cid and mid: agent.cid_done(u, cid, mid)
    return {"id": tid, "message_id": mid}

@router.get("/api/mbang/agent/threads/{tid}")
def thread_get(tid: int, u=Depends(R("mbang"))):
    t = _t(tid, u)
    client_id = agent._for_read(tid)
    active = agent.for_client(tid, u)
    messages = agent.thread_messages(tid)
    if not active:
        from . import client_memory
        ids = {m.get("meta",{}).get("chat_client") for m in messages}
        removed = any(cid and not client_memory.get(u, cid) for cid in ids | {client_id})
    else:
        removed = False
    return {"id": t["id"], "title": t["title"], "client_removed":removed, "for_client":active, "messages": messages}

@router.post("/api/mbang/agent/threads/archive")
def threads_bulk_archive(p: dict = Body(...), u=Depends(R("mbang"))):
    """Bulk archive (undo = /threads/unarchive with the same ids). Only the caller's own chats are touched."""
    return {"archived": agent.set_archived(u, (p or {}).get("ids"), True)}

@router.post("/api/mbang/agent/threads/unarchive")
def threads_bulk_unarchive(p: dict = Body(...), u=Depends(R("mbang"))):
    return {"restored": agent.set_archived(u, (p or {}).get("ids"), False)}

@router.get("/api/mbang/agent/archived-threads")
def threads_archived(u=Depends(R("mbang"))):
    return {"items": agent.archived_threads(u)}

@router.delete("/api/mbang/agent/threads/{tid}")
def thread_archive(tid: int, u=Depends(R("mbang"))):
    _t(tid, u); agent.db.x("UPDATE threads SET archived=1 WHERE id=?", (tid,)); return {"archived": tid}

@router.post("/api/mbang/agent/threads/{tid}/messages")
def message_post(tid: int, p: dict = Body(...), u=Depends(R("mbang"))):
    _t(tid, u)
    if not isinstance(p, dict) or (p.get("text") is not None and not isinstance(p.get("text"), str)): raise HTTPException(422, "text must be a string")
    if p.get("attachments") is not None and not isinstance(p.get("attachments"), list): raise HTTPException(422, "attachments must be a list")
    if len(p.get("attachments") or []) > 6: raise HTTPException(400, "Attach up to six files per message.")
    atts = p.get("attachments") if isinstance(p.get("attachments"), list) else []
    from . import credits as _crq, control_intent as _ci
    if not (_ci.is_control(p.get("text") if isinstance(p.get("text"), str) else "") or __import__("operator_ai.identity_q", fromlist=["x"]).is_free_text(p.get("text") if isinstance(p.get("text"), str) else "")): _crq.require("chat_quick")   # F-002: 402 at 0; A-01: controls are free
    if isinstance(p.get("text"), str) and not atts:   # live-fixes-3 (#2): confirmed before the message is saved or the client id claimed
        from . import chat_quote as _cqw; _cqw.confirm_web(p["text"])
    if "for_client" in p:   # P9 #15: the "For: me / <client>" picker (None or "" = me)
        try: agent.set_for(tid, u, p.get("for_client"))
        except ValueError as e: raise HTTPException(400, str(e))
    cid = agent.client_id(p.get("client_id"))
    regen = False
    if cid:   # hardening3: same client message id = the same send; a retry after a worker restart never posts it twice
        if agent.cid_conflict(u, cid, p.get("text")): raise HTTPException(409, agent.CID_CONFLICT)
        prev = agent.cid_resume(u, cid)
        if prev and prev[1]: return {"message_id": prev[1], "replayed": True}
        if prev: regen = prev[2]
        elif not agent.cid_claim(u, cid, tid, p.get("text")):
            if agent.cid_conflict(u, cid, p.get("text")): raise HTTPException(409, agent.CID_CONFLICT)
            prev = agent.cid_resume(u, cid)
            if prev and prev[1]: return {"message_id": prev[1], "replayed": True}
            raise HTTPException(409, "Still sending that one. Give it a moment.")
    if isinstance(p.get("reply_language"), str):
        from .audience_locale import NATIVE
        if p["reply_language"] in NATIVE:
            u = {**u, "_reply_language": p["reply_language"]}
    try: mid = agent.post(tid, u, p.get("text") if isinstance(p.get("text"), str) else "", [str(a)[:40] for a in atts],
                          regen=regen, **({"edit_job": str(p["edit_job"])[:60]} if p.get("edit_job") else {}))
    except ValueError as e:
        if str(e) == agent.BUSY_MSG: raise HTTPException(429, str(e), headers={"Retry-After": "5"})   # Launch FINAL A-14
        raise HTTPException(409 if "Still working" in str(e) else 400, str(e))
    if cid: agent.cid_done(u, cid, mid)
    return {"message_id": mid}

@router.get("/api/mbang/agent/threads/{tid}/messages/{mid}")
def message_get(tid: int, mid: int, request: Request, response: Response, u=Depends(R("mbang"))):
    _t(tid, u)
    m = next((m for m in agent.thread_messages(tid) if m["id"] == mid), None)
    if not m: raise HTTPException(404, "not found")
    lv = agent.live_in(tid, mid)
    if lv and not lv.done: m = {**m, "text": lv.text, "meta": {**m["meta"], "events": [e for e in lv.events if e.get("t") != "delta"], "status": "running"}}
    response.headers["Cache-Control"] = "no-store"
    # The response middleware performs the single projection for reads.
    request.scope["member_reader"] = u.get("role") == "student"
    request.scope["staff_message"] = not agent._member_facing(u) and u.get("role") == "owner"
    return m

TAIL_MAX_S = float(__import__("os").environ.get("OPERATOR_STREAM_TAIL_MAX_S", "1500"))   # t936u (A): longest a cross-worker stream tails a turn
async def _tail_saved(tid, mid, request, i, _nl, _nlt, net, member=True):
    """t936u (A): stream a turn running in ANOTHER worker process from its saved row: new step/card events, the reply text as it grows,
    then final_text and done (with the real status and credits) once the row stops running. Closing without done (cap reached, client
    gone) makes the page fall back to polling, never to an empty 'finished' reply."""
    yield ": connected\n\n"
    sent, t0, idle = None if i else "", time.monotonic(), 0
    while True:
        m = next((m for m in await asyncio.to_thread(agent.thread_messages, tid) if m["id"] == mid), None)
        if not m: return
        meta = m.get("meta") or {}
        evs = meta.get("events") or []
        out = []
        for cursor, e in enumerate(evs[i:], i + 1):
            if e.get("t") == "done": continue  # final_text must precede the single terminal event
            e = _nl(e)
            if e is not None: out.append(f"id: {cursor}\ndata: {net(json.dumps(e, default=str))}\n\n")
        i = max(i, len(evs))
        txt = _nlt(m.get("text") or "")
        quoted = {}
        if meta.get("verbatim_spans"):
            from .member_face import quoted_reply
            reply = quoted_reply(m["text"], meta)
            txt, quoted = reply["text"], reply["meta"]
        if meta.get("status") != "running":
            out.append(f"data: {net(json.dumps({'t': 'final_text', 'text': txt, **quoted}))}\n\n")
            done = {"t": "done", "status": meta.get("status") or "done"}
            for k in ("ms", "first_ms", "sources", "credits"):
                if member and k == "sources": continue
                if meta.get(k) is not None: done[k] = meta.get(k)
            out.append(f"data: {net(json.dumps(done, default=str))}\n\n")
            yield "".join(out); return
        if sent is None:
            out.append(f"data: {net(json.dumps({'t': 'final_text', 'text': txt, **quoted}))}\n\n")
            sent = txt
        if txt.startswith(sent) and len(txt) > len(sent):
            out.append(f"data: {net(json.dumps({'t': 'delta', 'text': txt[len(sent):]}))}\n\n"); sent = txt
        if out: yield "".join(out); idle = 0
        else:
            idle += 1
            if idle % 20 == 0: yield "event: heartbeat\ndata: {}\n\n"
        if time.monotonic() - t0 > TAIL_MAX_S or await request.is_disconnected(): return
        await asyncio.sleep(0.5)

@router.get("/api/mbang/agent/threads/{tid}/messages/{mid}/stream")
async def message_stream(tid: int, mid: int, request: Request, after: int = 0, u=Depends(R("mbang"))):
    await asyncio.to_thread(_t, tid, u)   # DB read off the event loop
    _prog = agent.programme()   # resolved here, while the tenant is bound: programme members keep the MBang name, buyers never see it
    from . import attribution as _at
    _mf = agent._member_facing(u)
    from . import member_face
    def _nl(event):
        if _mf and event.get("t")=="done": event = {k:v for k,v in event.items() if k!="sources"}
        return member_face.displayed(_at.no_lessons_event(event))
    _nlt = member_face.presentation
    from . import member_data_guard as _mdg
    _keep = set()   # t961u: what this member typed in the thread, and every executor card so far: their own words, never netted
    try: _keep |= _mdg.spans_from_obj([{"role": m.get("role"), "text": m.get("text"), "meta": m.get("meta")} for m in await asyncio.to_thread(agent.thread_messages, tid)]) if _mf else set()
    except Exception: pass
    def _net(x):
        if _mf and "bang" in x.lower(): _keep.update(_mdg.spans_from_json_text(x))
        return _at.text_net(agent.client_net_shown(x, _prog, _keep))
    net = _net if _mf else (lambda x: x)   # members and students: same name and path safety net the JSON middleware applies
    # Event IDs are exclusive offsets, just like the explicit after cursor.
    try:
        after = max(after, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        pass
    async def gen():
        # Event-driven (ent-v1): the turn wakes this stream when it emits, instead of every open stream polling the event loop
        # every 80ms (300 streams = ~3.7k wake-ups a second on the one loop). Deltas that land together go out in one write.
        i, idle = max(0, after), 0
        loop, wake = asyncio.get_running_loop(), asyncio.Event()
        yield ": open\n\n"
        lv0 = agent.live_in(tid, mid); w = (loop, wake)
        if lv0 is not None: lv0._waiters.add(w)
        try:
            while True:
                lv = agent.live_in(tid, mid)
                if lv is not None and lv0 is None: lv0 = lv; lv._waiters.add(w)   # t936u (A): the turn joined the bus after this stream opened
                if lv is None:   # finished before this server started (or restarted): replay the saved events once
                    m = next((m for m in await asyncio.to_thread(agent.thread_messages, tid) if m["id"] == mid), None)
                    if m and (m.get("meta") or {}).get("status") == "running":
                        # t936u (A): the live server runs two worker processes and the live bus is per process, so about half the streams
                        # opened right after a send landed on the worker NOT running the turn: it saw "no live turn", replayed the empty
                        # saved row and said done, and the reply only showed after a reload. A row still marked running is now tailed from
                        # the saved copy (the turn saves its text and steps every ~1.5s) until it finishes; done goes out only at the real end.
                        async for chunk in _tail_saved(tid, mid, request, i, _nl, _nlt, net, _mf): yield chunk
                        return
                    if m:
                        for e in (m["meta"].get("events") or [])[i:]:
                            if e.get("t") == "done": continue
                            e = _nl(e)
                            if e is not None: yield f"data: {net(json.dumps(e, default=str))}\n\n"
                        event = {"t":"final_text", "text":m["text"], "verbatim_spans":m["meta"].get("verbatim_spans", [])}
                        yield f"data: {net(json.dumps(member_face.displayed(event)))}\n\n"
                    yield f"data: {json.dumps({'t': 'done'})}\n\n"; return
                wake.clear()
                evs = lv.events[i:]
                if evs:
                    out = []
                    for e in evs:
                        e = _nl(e)   # live-fixes-4: a member's stream never carries a lesson card, marker or provenance line (the card is dropped here too)
                        if e is not None: out.append(f"id: {i+1}\ndata: {net(json.dumps({**e, 'i': i}, default=str))}\n\n")
                        i += 1
                    yield "".join(out)
                if lv.done and not getattr(lv, "finishing", False) and i >= len(lv.events): return
                if await request.is_disconnected(): return
                idle = 0 if evs else idle + 1
                if idle and idle % 50 == 0: yield ": ping\n\nevent: heartbeat\ndata: {}\n\n"
                if not evs:
                    try: await asyncio.wait_for(wake.wait(), 0.3)   # safety net: throttled delta wake-ups / a missed wake-up
                    except asyncio.TimeoutError: pass
                else: await asyncio.sleep(0.05)   # let a burst of deltas coalesce
        finally:
            if lv0 is not None: lv0._waiters.discard(w)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------------- voice (neutral stock voice only; never a cloned voice) ----------------
@router.get("/api/mbang/agent/voice")
def voice_status(u=Depends(R("mbang"))):
    return voice.status()

async def _body(request, cap):
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > cap: raise HTTPException(413, "That file is too big.")
    return bytes(data)

@router.post("/api/mbang/agent/stt")
async def voice_stt(request: Request, u=Depends(R("mbang"))):
    data = await _body(request, 12 * 1024 * 1024)
    if len(data) < 200: raise HTTPException(400, "I didn't catch any audio. Hold the mic a little longer.")
    try: return await asyncio.to_thread(voice.stt, data, request.headers.get("content-type", ""))
    except voice.VoiceError as e: raise HTTPException(503, str(e))

@router.post("/api/mbang/agent/tts")
async def voice_tts(p: dict = Body(...), u=Depends(R("mbang"))):
    text = p.get("text") if isinstance(p.get("text"), str) else ""
    if not text.strip(): raise HTTPException(400, "Nothing to read out.")
    try: audio, mime = await asyncio.to_thread(voice.tts, agent.client_net(text) if agent.client() else text)
    except voice.VoiceError as e:
        msg = {"offline": "Voice is off right now. The text reply is above.", "cap": "Today's voice limit is used up. The text reply is above."}.get(str(e))
        raise HTTPException(409 if msg else 503, msg or "Voice hit a snag. Try again in a moment.")
    return Response(audio, media_type=mime, headers={"Cache-Control": "private, max-age=600"})

# ---------------- attachments ----------------
@router.post("/api/mbang/agent/uploads")
async def upload(request: Request, name: str = "file", u=Depends(R("mbang")), original: bool = False, review: bool = False):
    name = uploads.movie_name(name, request.headers.get("content-type", ""))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in uploads.MOVIE_EXT:   # videos stream straight to disk (up to 1 GB), never held in memory
        import secrets
        from . import video_ads
        tmp = uploads._dir(u["username"]) / f".in-{secrets.token_hex(6)}"; n = 0
        try:
            with open(tmp, "wb") as f:
                async for chunk in request.stream():
                    n += len(chunk)
                    if n > video_ads.MAX_BYTES: raise HTTPException(413, "That video is over 1 GB. Export a smaller version (1080p H.264 is plenty).")
                    f.write(chunk)
            return await asyncio.to_thread(uploads.save_video, u["username"], uploads._safe_name(name), tmp, original=original, review=review)
        except uploads.UploadError as e: raise HTTPException(400, str(e))
        finally: tmp.unlink(missing_ok=True)
    data = await _body(request, uploads.MAX_BYTES + 1)
    try: return await asyncio.to_thread(uploads.save, u["username"], uploads._safe_name(name), data, request.headers.get("content-type", ""), original=original)
    except uploads.UploadError as e: raise HTTPException(400, str(e))

@router.get("/api/mbang/agent/uploads/{fid}")
def upload_file(fid: str, u=Depends(R("mbang"))):
    p = uploads.file_path(u["username"], fid)
    if not p: raise HTTPException(404, "not found")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})

@router.get("/api/mbang/agent/shots/{name}")
def shot(name: str, u=Depends(R("mbang"))):
    p = browse.shot_path(name)
    if p and u.get("role") not in ("owner", "coach"):
        import hashlib
        marker = p.with_name(name.split("_")[0] + ".owner")
        if not marker.is_file() or marker.read_text() != hashlib.sha256(u["username"].encode()).hexdigest():
            p = None
    if not p: raise HTTPException(404, "not found")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

# ---------------- memory + library ----------------
@router.get("/api/mbang/agent/memory")
def memory_get(response: Response, u=Depends(R("mbang"))):
    response.headers["Cache-Control"] = "no-store"
    return {"items": agent_memory.items(u["username"])}

@router.get("/api/mbang/agent/memory/style")
def memory_style(u=Depends(R("mbang")), response: Response = None):
    if response is not None: response.headers["Cache-Control"] = "no-store"
    """Upgrade round D: the writing rules worked out from what this member has said, each with the saved memory it came from."""
    from . import member_style
    return member_style.view(u["username"])

@router.post("/api/mbang/agent/memory")
def memory_add(p: dict = Body(...), u=Depends(R("mbang"))):
    try: agent_memory.add(u["username"], V.s(p, "fact", maxlen=300))
    except ValueError as e: raise HTTPException(400, str(e))
    return {"items": agent_memory.items(u["username"])}

@router.delete("/api/mbang/agent/memory")
def memory_clear(what: str = "", u=Depends(R("mbang"))):
    return {"removed": agent_memory.forget(u["username"], what or None), "items": agent_memory.items(u["username"])}

# ---- long-term member memory (member_memory): view / edit / delete every row; private to the signed-in member ----
@router.get("/api/mbang/agent/memory/all")
def memory_all(response: Response, durable: bool = False, kind: str = "", u=Depends(R("mbang")), client_id: str = ""):
    response.headers["Cache-Control"] = "no-store"
    from . import member_memory as MM
    if client_id:
        from . import client_memory, member_face
        client = client_memory.get(u, client_id)
        if not client:
            raise HTTPException(404, "Client not found")
        profile = client.get("profile") or {}
        from . import profile_fields
        facts = [f"{field.replace('_', ' ').capitalize()}: {profile_fields.value(field, value)}"
                 for field in client_memory.BRIEF_FIELDS if (value := client_memory._sec(profile, field))]
        facts.extend(n["text"] for n in profile.get("notes", []) if isinstance(n, dict) and n.get("text"))
        return {"items": [{"id": -i, "kind": "fact", "text": member_face.scrub(text)}
                          for i, text in enumerate(facts, 1)], "kinds": ["fact"]}
    kinds = [k for k in kind.split(",") if k] or None
    items = MM.list_(u["username"], kinds)
    history = {"conversation", "coaching"} if durable else set()
    return {"items": [r for r in items if r["kind"] not in history],
            "kinds": [k for k in MM.KINDS if k not in history]}

@router.post("/api/mbang/agent/memory/item")
def memory_item_add(p: dict = Body(...), u=Depends(R("mbang"))):
    from . import member_memory as MM, memory_facts as MF
    kind = V.s(p, "kind", maxlen=20) or "fact"; text = V.s(p, "text", maxlen=600); key = MF.storage_key(text) if kind in ("fact", "goal") else None
    try:
        mid = MM.save(u["username"], kind if kind in MM.ABOUT else "fact", text, "added", key=key)
        if key and mid: MF._replace(u["username"], key, mid)   # item 14: the new value takes the old one's place
    except ValueError as e: raise HTTPException(400, str(e))
    return {"item": MM.get(u["username"], mid)}

@router.patch("/api/mbang/agent/memory/{mid}")
def memory_edit(mid: int, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import member_memory as MM
    try: it = MM.edit(u["username"], mid, V.s(p, "text", maxlen=600))
    except ValueError as e: raise HTTPException(400, str(e))
    if not it: raise HTTPException(404, "not found")
    return {"item": it}

@router.delete("/api/mbang/agent/memory/{mid}")
def memory_delete(mid: int, u=Depends(R("mbang"))):
    from . import member_memory as MM
    if not MM.delete(u["username"], mid): raise HTTPException(404, "not found")
    return {"deleted": mid}

@router.delete("/api/mbang/agent/memory/all/{kind}")
def memory_delete_kind(kind: str, u=Depends(R("mbang"))):
    from . import member_memory as MM
    return {"removed": MM.delete_all(u["username"], None if kind == "everything" else [kind])}

@router.get("/api/mbang/agent/library")
def library(u=Depends(R("mbang")), client_id: str = ""):
    return {"items": agent.library(u, client_id=client_id) if client_id else agent.library(u)}

# ---------------- ad video cuts (plan is free; render spends one Higgsfield job per shot, owner only) ----------------
@router.get("/api/mbang/agent/cuts/{cid}")
def cut_get(cid: str, u=Depends(R("mbang"))):
    from . import creative_cut
    c = creative_cut.get(cid)
    if not c or c["user"] != u["username"]: raise HTTPException(404, "not found")
    return creative_cut.public(c)

@router.post("/api/mbang/agent/cuts/{cid}/render")
def cut_render(cid: str, u=Depends(R("mbang"))):
    import threading
    from . import creative_cut
    if agent.client() or u["role"] not in ("owner", "coach"): raise HTTPException(403, "Only the workspace owner can approve this render.")
    c = creative_cut.get(cid)
    if not c or c["user"] != u["username"]: raise HTTPException(404, "not found")
    if c["status"] == "rendering": return creative_cut.public(c)
    def go():
        try: creative_cut.render(cid, u["username"])
        except Exception: pass
    import contextvars
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(go,), daemon=True, name=f"cut-{cid}").start()
    return {**creative_cut.public(c), "status": "rendering", "message": "Rendering the shots"}

# ---------------- 90-day scaling plan (deterministic maths; per user, per workspace) ----------------
@router.get("/api/mbang/agent/scaling-plan")
def scaling_get(u=Depends(R("mbang"))):
    from . import scaling_plan as SP
    p = SP.get(u["username"])
    return {"plan": p, "week": SP.current_week(p) if p else None}

@router.put("/api/mbang/agent/scaling-plan/weeks/{week}")
def scaling_week(week: int, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import scaling_plan as SP
    def num(k):
        v = p.get(k)
        if v is None or v == "": return v
        try: return float(v)
        except (TypeError, ValueError): raise HTTPException(400, f"{k} must be a number")
    try: pl = SP.edit_week(u["username"], week, target=num("target"), actual=num("actual"), note=p.get("note") if isinstance(p.get("note"), str) else None)
    except LookupError: raise HTTPException(404, "No plan yet. Ask me for your 90-day scaling plan.")
    except ValueError as e: raise HTTPException(400, str(e))
    return {"plan": pl, "week": SP.current_week(pl)}

# ---------------- schedules (in-app only) + notification bell ----------------
@router.get("/api/mbang/agent/schedules")
def schedules_list(u=Depends(R("mbang"))):
    from . import agent_schedules as AS
    return {"items": [AS.public(s) for s in AS.items(u["username"])][::-1]}

@router.patch("/api/mbang/agent/schedules/{sid}")
def schedules_patch(sid: str, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import agent_schedules as AS
    try: s = AS.update(u["username"], sid, **({"active": bool(p["active"])} if "active" in p else {}))
    except KeyError: raise HTTPException(404, "not found")
    return {"schedule": AS.public(s)}

@router.delete("/api/mbang/agent/schedules/{sid}")
def schedules_delete(sid: str, u=Depends(R("mbang"))):
    from . import agent_schedules as AS
    if not AS.get(u["username"], sid): raise HTTPException(404, "not found")
    AS.delete(u["username"], sid); return {"deleted": sid}

@router.post("/api/mbang/agent/schedules/{sid}/run")
def schedules_run(sid: str, u=Depends(R("mbang"))):
    from . import agent_schedules as AS
    if not AS.get(u["username"], sid): raise HTTPException(404, "not found")
    mid = AS.run(dict(u), sid, manual=True)
    if isinstance(mid, dict):   # addendum c87a9f85 E-08: weekly report / follow-ups finish in the request: a result, not a 409
        return {**mid, "message_id": None, "schedule": AS.public(AS.get(u["username"], sid))}
    if not mid: raise HTTPException(409, "The last run is still working. Give it a moment.")
    return {"message_id": mid, "schedule": AS.public(AS.get(u["username"], sid))}

@router.get("/api/mbang/agent/notifications")
def notes_list(u=Depends(R("mbang"))):
    from . import notifications
    return notifications.listing(u["username"])

@router.post("/api/mbang/agent/notifications/read")
def notes_read(p: dict = Body(default={}), u=Depends(R("mbang"))):
    from . import notifications
    ids = p.get("ids") if isinstance(p.get("ids"), list) else None
    return {"unread": notifications.mark_read(u["username"], [str(i) for i in ids] if ids is not None else None)}


# ---------------- chat controls: rename, folders, share (read-only, this workspace only), stop, regenerate, feedback ----------------
def _clean_name(x, n=60):
    import re as _re
    return _re.sub(r"[^\w \-&.'’]", "", agent.scrub(str(x or ""))).strip()[:n]

@router.patch("/api/mbang/agent/threads/{tid}")
def thread_patch(tid: int, p: dict = Body(...), u=Depends(R("mbang"))):
    _t(tid, u)
    if "title" in p:
        from .display_clip import clip
        title = clip(agent.scrub(str(p["title"] or "")).strip(),120)
        if not title: raise HTTPException(400, "Give the chat a name.")
        agent.db.x("UPDATE threads SET title=? WHERE id=?", (title, tid))
    if "project" in p:
        name = _clean_name(p["project"]) or "general"
        if name != "general": agent.db.x("INSERT OR IGNORE INTO projects(username,name,created) VALUES(?,?,?)", (u["username"], name, __import__("time").time()))
        agent.db.x("UPDATE threads SET project=? WHERE id=?", (name, tid))
    t = _t(tid, u); return {"id": tid, "title": t["title"], "project": t["project"]}

@router.get("/api/mbang/agent/projects")
def projects_list(u=Depends(R("mbang"))):
    agent.threads.init()
    names = [r["name"] for r in agent.db.q("SELECT name FROM projects WHERE username=? ORDER BY id", (u["username"],)) if r["name"] != "general"]
    counts = {r["project"]: r["n"] for r in agent.db.q("SELECT project, COUNT(*) n FROM threads WHERE username=? AND source=? AND archived=0 GROUP BY project", (u["username"], agent.SOURCE))}
    return {"items": [{"name": n, "threads": counts.get(n, 0)} for n in names]}

@router.post("/api/mbang/agent/projects")
def projects_new(p: dict = Body(...), u=Depends(R("mbang"))):
    name = _clean_name(p.get("name"))
    if not name or name.lower() == "general": raise HTTPException(400, "Give the folder a name.")
    agent.threads.init(); agent.db.x("INSERT OR IGNORE INTO projects(username,name,created) VALUES(?,?,?)", (u["username"], name, __import__("time").time()))
    return {"name": name}

@router.delete("/api/mbang/agent/projects/{name}")
def projects_delete(name: str, u=Depends(R("mbang"))):
    """Removing a folder keeps its chats: they move back to All chats."""
    agent.db.x("UPDATE threads SET project='general' WHERE username=? AND project=?", (u["username"], name))
    agent.db.x("DELETE FROM projects WHERE username=? AND name=?", (u["username"], name)); return {"deleted": name}

@router.post("/api/mbang/agent/threads/{tid}/share")
def thread_share(tid: int, u=Depends(R("mbang"))):
    import secrets
    t = _t(tid, u); tok = t["share_token"] or secrets.token_urlsafe(16)
    agent.db.x("UPDATE threads SET share_token=? WHERE id=?", (tok, tid)); agent.db.audit(u["username"], "agent_chat_shared", f"thread:{tid}", "read-only link, this workspace only")
    return {"token": tok, "path": f"#/agent?share={tok}"}

@router.delete("/api/mbang/agent/threads/{tid}/share")
def thread_unshare(tid: int, u=Depends(R("mbang"))):
    _t(tid, u); agent.db.x("UPDATE threads SET share_token=NULL WHERE id=?", (tid,)); return {"shared": False}

@router.get("/api/mbang/agent/shared/{tok}")
def shared_view(tok: str, u=Depends(R("mbang"))):
    """Read-only copy of a shared chat. Tokens resolve only inside the workspace (database) they were made in, and only for signed-in people of that workspace."""
    if len(tok) < 12: raise HTTPException(404, "This link isn't valid in your workspace.")
    t = agent.db.q("SELECT id, title, username, created FROM threads WHERE share_token=? AND source=? AND archived=0", (tok, agent.SOURCE), one=True)
    if not t: raise HTTPException(404, "This link isn't valid in your workspace, or sharing was turned off.")
    out = []
    from .member_face import presentation
    for m in agent.thread_messages(t["id"]):
        meta = m.get("meta") or {}
        if meta.get("superseded") or meta.get("status") == "running": continue
        from .member_face import quoted_reply
        shown = (quoted_reply(m["text"], meta) if m["role"] == "assistant" and meta.get("verbatim_spans")
                 else {"text":presentation(m["text"], reply=m["role"] == "assistant")})
        out.append({"role": m["role"], **shown, "created": m["created"],
                    "deliverables": [{"title": presentation(d.get("title")), "kind": d.get("kind")} for d in (meta.get("deliverables") or []) if isinstance(d, dict)][:8]})
    return {"title": presentation(t["title"]), "created": t["created"], "mine": t["username"] == u["username"], "messages": out, "brand": agent.brand(), "disclosure": presentation(agent.disclosure_for(u))}

@router.post("/api/mbang/agent/threads/{tid}/messages/{mid}/stop")
def message_stop(tid: int, mid: int, u=Depends(R("mbang"))):
    _t(tid, u); return {"stopping": agent.stop(mid, tid)}

@router.post("/api/mbang/agent/threads/{tid}/messages/{mid}/regenerate")
def message_regen(tid: int, mid: int, u=Depends(R("mbang"))):
    _t(tid, u)
    try: return {"message_id": agent.regenerate(tid, u, mid)}
    except ValueError as e: raise HTTPException(409, str(e))

@router.post("/api/mbang/agent/threads/{tid}/messages/{mid}/feedback")
def message_feedback(tid: int, mid: int, p: dict = Body(...), u=Depends(R("mbang"))):
    _t(tid, u)
    try: return {"feedback": agent.feedback(tid, u, mid, int(p.get("rating") or 0), p.get("note") or "", str(p.get("reason") or ""))}
    except KeyError: raise HTTPException(404, "not found")

# ---------------- one-sentence assistants ----------------
@router.get("/api/mbang/agent/assistants")
def assistants_list(u=Depends(R("mbang"))):
    from . import agent_assistants as AA
    return {"items": [AA.public(a) for a in AA.items(u["username"])]}

@router.patch("/api/mbang/agent/assistants/{aid}")
def assistants_patch(aid: str, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import agent_assistants as AA
    try: return AA.public(AA.update(u["username"], aid, name=p.get("name"), instructions=p.get("instructions")))
    except KeyError: raise HTTPException(404, "not found")
    except ValueError as e: raise HTTPException(400, str(e))

@router.delete("/api/mbang/agent/assistants/{aid}")
def assistants_delete(aid: str, u=Depends(R("mbang"))):
    from . import agent_assistants as AA
    AA.delete(u["username"], aid); return {"deleted": aid}

# ---------------- getting-started checklist (agent home) ----------------
@router.get("/api/mbang/agent/checklist")
def checklist(u=Depends(R("mbang"))):
    from . import agent_assistants as AA, agent_schedules as AS, db as _db
    me = u["username"]
    prof = member_context.profile(me)
    def n(sql, *a):
        try: return (_db.q(sql, a, one=True) or {"n": 0})["n"]
        except Exception: return 0
    try:
        from . import connections
        ads = connections.has("meta_ads")
    except Exception: ads = False
    steps = [
        {"id": "profile", "title": "Tell it about your business", "hint": "Niche, offer and price, so every answer fits you.", "done": bool(prof.get("business_name") and prof.get("offer")), "href": "#/settings"},
        {"id": "upload", "title": "Upload one asset", "hint": "A call, a script or your current ad. Drop it in the chat box.", "done": n("SELECT COUNT(*) n FROM uploads WHERE username=?", me) > 0, "prompt": "Review this for me: "},
        {"id": "launch", "title": "Build your first launch piece", "hint": "Webinar, ads or emails, made from your offer.", "done": n("SELECT COUNT(*) n FROM deliverables WHERE owner=?", me) > 0, "prompt": "Build my webinar"},
        {"id": "assistant", "title": "Make your own assistant", "hint": "One sentence: what it should do for you.", "done": bool(AA.items(me)), "prompt": "Make me an assistant that writes my reel hooks, short and punchy"},
        {"id": "schedule", "title": "Set a weekly report", "hint": "Lands here in its own chat. Never emailed.", "done": bool(AS.items(me)), "prompt": "Every Monday at 8am send me my numbers summary"},
        {"id": "ads", "title": "Connect an ad account", "hint": "Read-only. Needs a key in Settings first; until then it uses your uploads.", "done": bool(ads), "href": "#/settings"},
    ]
    if not agent.client():   # owner instance: the coach's direct voice (still the AI assistant talking)
        OWN = {"profile": ("Tell me about your business", "Niche, offer, price. Then every answer fits you."),
               "upload": ("Drop in one asset", "A call, a script or your current ad. I'll tell you what's leaking."),
               "launch": ("Build your first launch piece", "Webinar, ads or emails. From your offer, in minutes."),
               "assistant": ("Make your own assistant", "One sentence: what it does for you. Done."),
               "schedule": ("Get your numbers every week", "Lands here in its own chat every Monday. Never emailed."),
               "ads": ("Connect your ad account", "Read-only. Add the key in Settings; until then I use your uploads.")}
        for s in steps: s["title"], s["hint"] = OWN.get(s["id"], (s["title"], s["hint"]))
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps)}

from .api_films import router as films_router
router.include_router(films_router)

@router.post("/api/mbang/agent/place-photo")
def place_photo(p: dict = Body(...), u=Depends(R("mbang"))):
    """Edit only an owned saved draft. No external calls and no publication."""
    from . import photo_placement as pp
    fid = "" if p.get("remove") is True else p.get("upload")
    if not fid and p.get("remove") is not True:
        raise HTTPException(400,"Choose a photo.")
    try:
        return pp.change(u, p.get("target"), p.get("position"), fid)
    except pp.PlacementError as exc:
        raise HTTPException(409,str(exc)) from None
    except HTTPException:
        raise HTTPException(404,"I couldn't find an editable draft in this workspace.") from None
    except Exception:
        raise HTTPException(409,"The photo change couldn't be verified. Reopen the draft and check it before retrying.") from None


def _eval_user(u):
    """Only a separately provisioned synthetic account may run the eval."""
    import re
    from . import tenancy
    name = u["username"]
    if (not u.get("demo") or not re.fullmatch(r"demo-eval-[a-z0-9]{6,20}@example\.invalid", name)
            or tenancy.is_client() or (agent.db.split() and not agent.db.is_demo_db())):
        raise HTTPException(403, "Dedicated DEMO workspace required")
    return name


@router.get("/api/mbang/agent/eval/status")
def eval_status(mini: str = "", u=Depends(R("mbang"))):
    from . import llm, minis, usage
    name = _eval_user(u)
    usage._init()
    count = agent.db.q("SELECT COUNT(*) AS n FROM usage_events WHERE username=? AND kind='tokens' AND qty>0",
                       (name,), one=True)
    preview = minis.get(mini) if mini else None
    owned = bool(preview and preview["by"] == name and preview["name"] == "DEMO Hooks"
                 and preview["status"] == "preview" and preview["topics"] == ["hooks"])
    return {"demo": True, "model_enabled": llm.real_available(), "token_events": count["n"],
            "own_preview": owned}


@router.delete("/api/mbang/agent/eval/uploads/{fid}")
def eval_upload_remove(fid: str, u=Depends(R("mbang"))):
    """Discard just this user's synthetic attachment, never an arbitrary path."""
    import re
    name = _eval_user(u)
    meta = uploads.load(name, fid)
    if not meta or meta.get("ext") not in ("csv", "png", "pdf") or not re.fullmatch(r"demo_eval_[a-f0-9]{20}\.(?:csv|png|pdf)", meta["name"]):
        raise HTTPException(404, "No eval upload")
    root = uploads._dir(name)
    for suffix in ("." + meta["ext"], ".json"):
        (root / (fid + suffix)).unlink(missing_ok=True)
    return {"removed": True}


@router.post("/api/mbang/agent/eval/provision")
def eval_provision(response: Response, u=Depends(R("mbang"))):
    from . import eval_workspace
    response.headers["Cache-Control"] = "no-store"
    return eval_workspace.provision(u)


@router.post("/api/mbang/agent/eval/session")
def eval_session(response: Response, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import eval_workspace
    token = eval_workspace.exchange(u, p.get("username"), p.get("password"))
    response.set_cookie("opai_session", token, httponly=True, secure=auth.COOKIE_SECURE,
                        samesite="strict", max_age=eval_workspace.TTL)
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.delete("/api/mbang/agent/eval/provision/{username}")
def eval_remove(username: str, u=Depends(R("mbang"))):
    from . import eval_workspace
    return eval_workspace.remove(u, username)


@router.get("/api/mbang/agent/eval/draft")
def eval_latest_draft(response: Response, u=Depends(R("mbang"))):
    """Inspect only the synthetic writer's own saved output, including revisions."""
    name = _eval_user(u)
    response.headers["Cache-Control"] = "no-store"
    row = agent.db.q("SELECT markdown FROM deliverables WHERE owner=? ORDER BY id DESC LIMIT 1",
                     (name,), one=True)
    if not row:
        raise HTTPException(404, "No evaluation draft")
    return {"markdown": row["markdown"]}
