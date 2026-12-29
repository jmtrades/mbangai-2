"""The member computer beside chat (Package 39, addendum sections 9 and 10): browser + desktop sessions, takeover/hand-back, and the
typed progress feed the chat renders.

Every route is the signed-in member's own: a session is found by (tenant, username) and answers 404 to anyone else, the owner
included (student-control frames are the student's alone). Three layers guard a screen:
  1. the sign-in (cookie or X-Session header) and the member_browser role;
  2. for frames, a SHORT-LIVED viewer token (agentpc.viewer_auth) minted for exactly this tenant + member + session + sign-in +
     session epoch: a guessed URL, another member's token, a token from another sign-in or an expired/old token gets nothing;
  3. for control, the student's lease (X-Browser-Lease header or `lease` in the body), rotated on reconnect.
Every POST (and the token mint) is refused with 403 unless it carries this app's own Origin (or Referer) when cookie-authenticated.
Frames are polled (GET .../frame), rendered in memory and never stored. Progress is polled (GET /api/progress/events?after=<seq>) or
streamed as Server-Sent Events (GET /api/progress/stream); a reconnecting client passes its last seq and gets only newer events.
Nothing here sends anything outside the app."""
import contextvars, hashlib, hmac, json, time
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response, StreamingResponse
from . import auth, task_events as te
from .journey import is_local_url
from .agentpc import browser_session as bsn
from .agentpc import sandbox as sb
from .agentpc import viewer_auth as va

router = APIRouter()
auth.ACCESS.update({"member_browser": {"owner", "coach", "setter", "closer", "student"}, "progress": set(auth.ROLES)})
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


def _origin(request: Request):
    ok, why = va.origin_check(request)
    if not ok:
        raise HTTPException(403, "This request didn't come from this app's own page, so it was refused.", headers={"X-Browser-Error": "origin_denied", "X-Origin-Check": why})


# ------------------------------------------------------------------ several web processes: a request goes to the process holding the session
FORWARD_HEADER = "x-browser-forwarded"
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade", "content-length", "content-encoding"}


class WorkerElsewhere(Exception):
    def __init__(self, row, body=b""): self.row, self.body = row, body


def _forward_mark():
    return hmac.new(va._key(), b"browser-forward", hashlib.sha256).hexdigest()


async def browser_user(request: Request, u=Depends(R("member_browser"))):
    """The signed-in member; a request for a session another running process holds goes there (WorkerElsewhere -> forward_to_owner).
    The request is signed in again at the owner: forwarding grants nothing, and the keyed mark stops a forwarding loop."""
    sid = request.path_params.get("sid"); path = request.url.path
    if sid is None and not (path == P + "/session" or (path == P + "/sessions" and request.method == "POST")): return u
    if hmac.compare_digest(request.headers.get(FORWARD_HEADER, ""), _forward_mark()): return u
    t, name = _who(u)
    row = await run_in_threadpool(bsn.MANAGER.owner_elsewhere, t, name, sid)
    if row: raise WorkerElsewhere(row, await request.body())
    return u


def _not_reachable():
    return JSONResponse({"detail": "This browser session is running on another server process that can't be reached right now. It has not been stopped. Try again in a moment.",
                         "code": "worker_elsewhere"}, status_code=503, headers={**_NOSTORE, "Retry-After": "3", "X-Browser-Error": "worker_elsewhere"})


async def forward_to_owner(request: Request, exc: WorkerElsewhere):
    url = str(exc.row.get("worker_url") or "")
    if not url.startswith(("http://", "https://")) or not is_local_url(url): return _not_reachable()   # only ever an internal address: this carries the member's sign-in
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
    headers[FORWARD_HEADER] = _forward_mark()
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as c:
            r = await c.request(request.method, url + request.url.path + (("?" + request.url.query) if request.url.query else ""), content=exc.body, headers=headers)
    except httpx.HTTPError: return _not_reachable()
    return Response(r.content, r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() not in _HOP})


def start_internal_listener(app):
    """t945u: the live server runs two web processes behind ONE port, so a request for a browser session often lands on the process
    that doesn't hold it, and with no per-process address (OPERATOR_WORKER_URL unset) it got 503 worker_elsewhere: the pane flickered
    and an approval could fail. Each process now also listens on its own loopback-only port (127.0.0.1, random) and records that as its
    WORKER_URL, so forward_to_owner reaches the right process. Loopback only: nothing new is reachable from outside the box, and the
    member browser refuses loopback addresses anyway. OPERATOR_BROWSER_INTERNAL_LISTENER=0 turns it off."""
    import os, socket, threading
    if bsn.WORKER_URL or os.environ.get("OPERATOR_BROWSER_INTERNAL_LISTENER", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST"): return None
    try:
        import uvicorn
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM); sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0)); sock.listen(64); port = sock.getsockname()[1]
        srv = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning", access_log=False, proxy_headers=False))
        def run():
            try: srv.run(sockets=[sock])
            except Exception as e: print("browser internal listener stopped:", type(e).__name__, e)
        threading.Thread(target=run, daemon=True, name="browser-internal-listener").start()
        bsn.WORKER_URL = f"http://127.0.0.1:{port}"
        return bsn.WORKER_URL
    except Exception as e:
        print("browser internal listener not started:", type(e).__name__, e); return None


def install(app):
    app.add_exception_handler(WorkerElsewhere, forward_to_owner)
    app.router.on_event("startup")(lambda: start_internal_listener(app))


def member(request: Request, u=Depends(browser_user)):
    """Signed-in member + same-origin rule (used on every state-changing route)."""
    _origin(request); return u


# ------------------------------------------------------------------ read
@router.get(P + "/capabilities")
def capabilities(u=Depends(R("member_browser"))):
    caps = bsn.capabilities()
    if u.get("role") != "owner":
        caps["native_desktop_apps"] = {"state":caps.get("native_desktop_apps",{}).get("state","unverified"), "why":"Desktop availability depends on your workspace."}
    return {"capabilities": caps, "states": list(bsn.STATES), "transitions": {k: sorted(v) for k, v in bsn.TRANSITIONS.items()},
            "runtimes": ["browser", "desktop"], "viewer_token_ttl_s": va.VIEW_TTL_S, "lease_s": bsn.LEASE_S}


@router.get(P + "/session")
def current(u=Depends(browser_user)):
    """Reconnect after a reload: the member's live (or latest) session, plus the latest durable record (it survives a restart)."""
    t, name = _who(u)
    s = bsn.MANAGER.current(t, name)
    recent = bsn.MANAGER.list_records(t, name, 1)
    return {"session": s.public() if s else (recent[0] if recent else None)}


@router.get(P + "/sessions")
def list_sessions(u=Depends(browser_user)):
    t, name = _who(u)
    return {"items": bsn.MANAGER.list_records(t, name, 20)}


@router.get(P + "/sessions/{sid}")
def status(sid: str, u=Depends(browser_user)):
    t, name = _who(u)
    r = bsn.MANAGER.find(sid, t, name)
    if r is None: _err(bsn.BrowserError("not_found", "No such browser session.", 404))
    return {"session": r.public() if isinstance(r, bsn.Session) else r}


@router.get(P + "/sessions/{sid}/history")
def history(sid: str, after: int = 0, u=Depends(browser_user)):
    t, name = _who(u)
    try: return {"history": bsn.MANAGER.history(sid, t, name, after)}
    except bsn.BrowserError as e: _err(e)


# ------------------------------------------------------------------ t946u: sites the member's browser stays signed in to
def _profile_of(u):
    t, name = _who(u)
    return bsn.profile_dir(bsn.root_dir(), bsn.member_key(t, name)), t, name


@router.get(P + "/sites")
def sites(u=Depends(R("member_browser"))):
    """The sites the member's own browser remembers a sign-in for (names and dates only, never a cookie value)."""
    prof, _, _ = _profile_of(u)
    return {"sites": bsn.remembered_sites(prof),
            "note": "You stay signed in to these sites in your own browser until the site signs you out or you sign out here. "
                    "Your passwords and codes are never saved: only the site's own sign-in cookie, encrypted."}


@router.post(P + "/sites/forget")
def forget(p: dict = Body(...), u=Depends(member)):
    prof, t, name = _profile_of(u)
    cur = bsn.MANAGER.current(t, name)
    if (cur is not None and cur.state not in bsn.TERMINAL) or bsn.MANAGER.owner_elsewhere(t, name):
        _err(bsn.BrowserError("busy", "Your browser is in the middle of a task. Finish or cancel it, then sign out of the site.", 409))
    site = str((p or {}).get("site") or "")[:120]
    n = bsn.forget_site(prof, site)
    return {"site": site, "removed": n, "sites": bsn.remembered_sites(prof)}


# ------------------------------------------------------------------ viewer token + frames
@router.post(P + "/sessions/{sid}/viewer-token")
def viewer_token(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    if s.state in bsn.TERMINAL: _err(bsn.BrowserError("closed", "This session has ended.", 410))
    tok, exp = va.mint("view", s.tenant, s.username, s.id, u.get("session"), s.view_epoch)
    return {"token": tok, "expires_at": exp, "ttl_s": va.VIEW_TTL_S}


@router.get(P + "/sessions/{sid}/frame")
def frame(sid: str, request: Request, vt: str | None = None, u=Depends(browser_user)):
    if request.headers.get("origin") is not None or request.headers.get("referer"):
        _origin(request)   # a cross-site page can't even load the image
    s = _sess(sid, u)
    try:
        p = va.verify(request.headers.get("x-viewer-token") or vt, "view", s.tenant, s.username, s.id, u.get("session"), s.view_epoch)
    except va.ViewerTokenError as e:
        raise HTTPException(401 if e.code in ("missing", "expired") else 403, e.msg, headers={"X-Browser-Error": "viewer_" + e.code})
    try:
        if s.state == "student_control":
            return Response(bsn.MANAGER.student_frame(s, _lease(request, None), viewer=p["n"]), media_type="image/jpeg", headers=_NOSTORE)
        return Response(bsn.MANAGER.view_frame(s, viewer=p["n"]), media_type="image/png", headers={**_NOSTORE, "X-Browser-Masked": "1"})
    except bsn.BrowserError as e: _err(e)


# ------------------------------------------------------------------ start + control (same-origin only)
@router.post(P + "/sessions")
def start(p: dict = Body(...), u=Depends(member)):
    """The member authorises a task (this request is the approval, bound to the exact plan) and the agent starts it."""
    p = p if isinstance(p, dict) else {}
    t, _ = _who(u)
    runtime = str(p.get("runtime") or "browser")
    # t946u: a page the member opens in the pane themselves is free (live: the confirm said "up to 4,200 credits, billed per
    # started minute", but pane sessions were never charged). Chat web tasks still quote and bill through web_agent.
    try:
        if runtime == "desktop":
            s = bsn.MANAGER.start(u, t, runtime="desktop", app=str(p.get("app") or "editor")[:30], plan=p.get("steps") or [],
                                  goal=str(p.get("goal") or "")[:300], task_id=(str(p["task_id"])[:80] if p.get("task_id") else None))
        else:
            s = bsn.MANAGER.start(u, t, start_url=str(p.get("url") or ""), plan=p.get("steps") or [{"do": "goto", "url": str(p.get("url") or "")}],
                                  goal=str(p.get("goal") or "")[:300], task_id=(str(p["task_id"])[:80] if p.get("task_id") else None),
                                  connection_id=(str(p["connection_id"])[:40] if p.get("connection_id") else None),
                                  expect_account=(str(p["expect_account"])[:120] if p.get("expect_account") else None))
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


def _lease_reply(s, tok):
    return {"lease": tok, "lease_expires": s.lease_expires, "lease_s": bsn.LEASE_S, "session": s.public()}


@router.post(P + "/sessions/{sid}/control")
def take_control(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    try: tok = bsn.MANAGER.take_control(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    from . import member_call
    member_call.pause_for_member(u, "computer takeover")   # a login may follow: a live call stops listening first
    return _lease_reply(s, tok)


@router.post(P + "/sessions/{sid}/reconnect")
def reconnect(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    try: tok = bsn.MANAGER.reconnect(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return _lease_reply(s, tok)


@router.post(P + "/sessions/{sid}/heartbeat")
def heartbeat(sid: str, request: Request, p: dict = Body(default={}), u=Depends(member)):
    s = _sess(sid, u)
    try: return {"lease_expires": bsn.MANAGER.heartbeat(s, _lease(request, p))}
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/input")
def student_input(sid: str, request: Request, p: dict = Body(...), u=Depends(member)):
    s = _sess(sid, u)
    try: return bsn.MANAGER.student_input(s, _lease(request, p), p if isinstance(p, dict) else {})
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/handback")
def handback(sid: str, request: Request, p: dict = Body(default={}), u=Depends(member)):
    s = _sess(sid, u)
    try: bsn.MANAGER.handback(s, u["username"], _lease(request, p))
    except bsn.BrowserError as e: _err(e)
    from . import member_call
    member_call.resume_for_member(u, "computer takeover")
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/permit")
def permit(sid: str, p: dict = Body(default={}), u=Depends(member)):
    s = _sess(sid, u)
    try: bsn.MANAGER.permit(s, u["username"], int((p or {}).get("step", -1)))
    except (TypeError, ValueError): _err(bsn.BrowserError("bad_input", "Which step?", 400))
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/cancel")
def cancel(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    try: bsn.MANAGER.cancel(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/approval/revoke")
def revoke(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    try: bsn.MANAGER.revoke_approval(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/approval/renew")
def renew(sid: str, u=Depends(member)):
    s = _sess(sid, u)
    try: bsn.MANAGER.renew_approval(s, u["username"])
    except bsn.BrowserError as e: _err(e)
    return {"session": s.public()}


@router.post(P + "/sessions/{sid}/retain")
def retain(sid: str, p: dict = Body(default={}), u=Depends(member)):
    """Explicit member choice: keep this ended session's masked artifacts for review for N days (max 30); deletable any time."""
    t, name = _who(u)
    try: return {"session": bsn.MANAGER.retain(sid, t, name, (p or {}).get("days") or 7)}
    except bsn.BrowserError as e: _err(e)


@router.post(P + "/sessions/{sid}/artifacts/delete")
def delete_artifacts(sid: str, u=Depends(member)):
    t, name = _who(u)
    try: return {"session": bsn.MANAGER.delete_artifacts(sid, t, name)}
    except bsn.BrowserError as e: _err(e)


# ------------------------------------------------------------------ typed progress for chat (task_events)
PR = "/api/progress"


@router.get(PR + "/events")
def progress_events(after: int = 0, task_id: str | None = None, limit: int = 200, u=Depends(R("progress"))):
    t, name = _who(u)
    return {"events": te.events(t, name, after=after, task_id=task_id, limit=max(1, min(int(limit), 500))), "last_seq": te.last_seq(t, name), "server_time": time.time()}


@router.get(PR + "/tasks")
def progress_tasks(limit: int = 20, thread: str | None = None, u=Depends(R("progress"))):
    """thread= scopes a goal's live progress to the chat that started it. Other chats (and a brand-new chat) do not see it.
    Omit thread to read every task (the Goals page and older clients)."""
    t, name = _who(u)
    tasks = te.tasks(t, name, limit=max(1, min(int(limit), 200)))
    if thread is not None:
        tasks = [x for x in tasks if _in_thread(x, thread)]
    return {"tasks": tasks, "server_time": time.time()}

def _in_thread(task, thread):
    """Every run belongs to the chat that started it. A new chat (thread '') and any other chat do not show it.
    A task with no chat id is not shown in a chat either (the Goals page omits thread and still sees every task)."""
    if thread == "": return False
    tid = task.get("thread_id")
    return tid not in (None, "") and str(tid) == str(thread)


@router.get(PR + "/stream")
def progress_stream(request: Request, after: int = 0, max_s: float = 25.0, u=Depends(R("progress"))):
    """Server-Sent Events: `id:` is the seq, so a browser that reconnects sends Last-Event-ID and receives only newer events.
    The stream ends after max_s (<= 55 s); the client reconnects. A comment line every few seconds keeps proxies from closing it."""
    t, name = _who(u)
    try: start_after = int(request.headers.get("last-event-id") or after or 0)
    except ValueError: start_after = int(after or 0)
    ctx = contextvars.copy_context(); end = time.time() + max(0.5, min(float(max_s), 55.0))
    def gen():
        last, ping = start_after, 0.0
        yield "retry: 2000\n\n"
        while time.time() < end:
            from . import member_face
            evs = ctx.copy().run(te.events, t, name, last, None, 100)
            for e in evs:
                last = e["seq"]
                yield f"id: {e['seq']}\nevent: progress\ndata: {json.dumps(member_face.displayed(e), default=str)}\n\n"
            if time.time() - ping > 5: ping = time.time(); yield ": keep-alive\n\n"
            time.sleep(0.4)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
