"""Routes for the chat-first agent (operator_ai/agent.py). Threads are private to their author. The stream is Server-Sent Events;
GET .../messages is the polling fallback (same events, persisted). Nothing here sends anything anywhere."""
import asyncio, json
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from . import agent, auth, mbang, tenancy, workers
from . import validate as V

router = APIRouter()
R = auth.require

def _t(tid, u):
    try: return agent.get_thread(tid, u)
    except PermissionError: raise HTTPException(404, "not found")

@router.get("/api/mbang/agent/hello")
def hello(u=Depends(R("mbang"))):
    prof = workers.get_profile(u["username"])["data"]
    keep = {k: prof.get(k) for k in ("business_name", "niche", "offer", "price", "tone") if prof.get(k) not in (None, "")}
    return {"brand": agent.brand(), "disclosure": agent.disclosure(), "client": agent.client(), "user": u["username"], "role": u["role"],
            "profile": keep, "owner_tools": u["role"] == "owner" and not agent.client()}

@router.get("/api/mbang/agent/threads")
def threads_list(u=Depends(R("mbang"))):
    return {"items": agent.list_threads(u)}

@router.post("/api/mbang/agent/threads")
def threads_new(p: dict = Body(default={}), u=Depends(R("mbang"))):
    tid = agent.new_thread(u)
    text = (p or {}).get("text")
    mid = agent.post(tid, u, V.s(p, "text", maxlen=20000)) if isinstance(text, str) and text.strip() else None
    return {"id": tid, "message_id": mid}

@router.get("/api/mbang/agent/threads/{tid}")
def thread_get(tid: int, u=Depends(R("mbang"))):
    t = _t(tid, u)
    return {"id": t["id"], "title": t["title"], "messages": agent.thread_messages(tid)}

@router.delete("/api/mbang/agent/threads/{tid}")
def thread_archive(tid: int, u=Depends(R("mbang"))):
    _t(tid, u); agent.db.x("UPDATE threads SET archived=1 WHERE id=?", (tid,)); return {"archived": tid}

@router.post("/api/mbang/agent/threads/{tid}/messages")
def message_post(tid: int, p: dict = Body(...), u=Depends(R("mbang"))):
    _t(tid, u)
    try: mid = agent.post(tid, u, V.s(p, "text", maxlen=20000))
    except ValueError as e: raise HTTPException(409 if "Still working" in str(e) else 400, str(e))
    return {"message_id": mid}

@router.get("/api/mbang/agent/threads/{tid}/messages/{mid}")
def message_get(tid: int, mid: int, u=Depends(R("mbang"))):
    _t(tid, u)
    m = next((m for m in agent.thread_messages(tid) if m["id"] == mid), None)
    if not m: raise HTTPException(404, "not found")
    lv = agent.live(mid)
    if lv and not lv.done: m = {**m, "text": lv.text, "meta": {**m["meta"], "events": [e for e in lv.events if e.get("t") != "delta"], "status": "running"}}
    return m

@router.get("/api/mbang/agent/threads/{tid}/messages/{mid}/stream")
async def message_stream(tid: int, mid: int, request: Request, after: int = 0, u=Depends(R("mbang"))):
    _t(tid, u)
    net = agent.client_net if agent.client() else (lambda x: x)   # buyer tenants: same name safety net the JSON middleware applies
    async def gen():
        i, idle = max(0, after), 0
        yield ": open\n\n"
        while True:
            lv = agent.live(mid)
            if lv is None:   # finished before this server started (or restarted): replay the saved events once
                m = next((m for m in agent.thread_messages(tid) if m["id"] == mid), None)
                if m:
                    for e in (m["meta"].get("events") or [])[i:]: yield f"data: {net(json.dumps(e, default=str))}\n\n"
                    yield f"data: {net(json.dumps({'t': 'final_text', 'text': m['text']}))}\n\n"
                yield f"data: {json.dumps({'t': 'done'})}\n\n"; return
            evs = lv.events[i:]
            for e in evs: yield f"data: {net(json.dumps({**e, 'i': i}, default=str))}\n\n"; i += 1
            if lv.done and i >= len(lv.events): return
            if await request.is_disconnected(): return
            idle = 0 if evs else idle + 1
            if idle and idle % 60 == 0: yield ": ping\n\n"
            await asyncio.sleep(0.08)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
