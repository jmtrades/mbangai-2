"""agentpc-v1: the member's own computer. Files, tasks, quotas and wipe are the caller's own only (keyed by tenant + username);
settings are the course owner's (real owner, not a buyer workspace). Nothing here sends anything."""
import base64, mimetypes, re
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from . import agent, auth, tenancy
from .agentpc import sandbox as sb

router = APIRouter()
auth.ACCESS.update({"computer": {"owner", "coach", "setter", "closer", "student"}})
R = auth.require
P = "/api/agentpc"

def _key(u): return sb.member_key(sb.who(), u["username"])

def _owner(u):
    if u["role"] != "owner" or tenancy.is_client(): raise HTTPException(403, "Only the owner can change the member computer settings")

def _caps(u):
    """Full diagnosis (server paths, install hints) for the platform owner only; everyone else gets the same states in plain words."""
    c = sb.capabilities()
    if u["role"] == "owner" and not tenancy.is_client():
        from . import server_paths
        return server_paths.scrub(c)   # item 13: the full diagnosis, with each folder named by its root (<member-computers>, <data>), not the host's absolute path
    return sb.member_view(c)

@router.get(P + "/status")
def status(u=Depends(R("mbang"))):
    cfg = sb.settings(); k = _key(u)
    out = {"enabled": bool(cfg["agentpc_enabled"]), "available": sb.available(), "brand": agent.brand(), "today": sb.today(k),
           "limits": {"daily_tasks": cfg["agentpc_daily_tasks"], "daily_compute_min": cfg["agentpc_daily_compute_min"], "disk_mb": cfg["agentpc_disk_mb"],
                      "mem_mb": cfg["agentpc_mem_mb"], "cpu": cfg["agentpc_cpu"], "task_steps": cfg["agentpc_task_steps"], "task_minutes": cfg["agentpc_task_minutes"],
                      "max_concurrent": cfg["agentpc_max_concurrent"]},
           "disk_used_mb": round(sb.usage_bytes(k) / 1048576, 2), "running_now": sb.running(), "capabilities": _caps(u)}
    if u["role"] == "owner" and not tenancy.is_client(): out["box"] = sb.box_stats()
    return out

@router.get("/api/owner/browser/slots")
def browser_slots(u=Depends(R("mbang"))):
    """t997u: the platform owner's view of the web-task browsers: slots in use, who holds each and for how long, and who is waiting."""
    _owner(u)
    from .agentpc import web_agent
    return web_agent.slots()

@router.get(P + "/capabilities")
def capabilities(u=Depends(R("mbang"))):
    """Package 39: honest per-host flags (available / unsupported / access_blocked / unverified) for the caller's own computer.
    Native desktop is always unsupported: a read-only headless browser is never dressed up as one."""
    return {"capabilities": _caps(u), "states": list(sb.STATES), "available": sb.available(), "platform": sb.platform_name()}

@router.post(P + "/tasks/cancel")
def cancel(u=Depends(R("mbang"))):
    """Stop the caller's own running task (the next step is refused and a sandbox job in flight is killed). Only their own key."""
    k = _key(u); sb.request_cancel(k)
    return {"ok": True, "cancel_requested": True}

@router.get(P + "/files")
def files(u=Depends(R("mbang"))): return {"items": sb.list_files(_key(u))}

@router.get(P + "/files/download")
def download(path: str, u=Depends(R("mbang"))):
    try: p = sb.safe_path(_key(u), path)
    except (ValueError, sb.ComputerError): raise HTTPException(400, "Bad path")
    if not p.is_file() or p.is_symlink(): raise HTTPException(404, "Not found")
    mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    inline = mt.startswith(("image/", "video/", "audio/")) or mt in ("text/plain", "text/csv", "text/markdown")   # gp2: clips play in the chat
    return FileResponse(p, media_type="text/plain" if mt.startswith("text/") else mt, filename=p.name,
                        content_disposition_type="inline" if inline else "attachment", headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})

_P_SEC = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
_P_STATIC_CSP = "sandbox allow-scripts allow-forms allow-modals allow-popups; default-src 'self' 'unsafe-inline' data: blob:; connect-src 'none'; form-action 'none'; frame-ancestors 'self'"
_P_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate", "content-length",
          "set-cookie", "content-security-policy", "x-frame-options", "strict-transport-security", "access-control-allow-origin",
          "access-control-allow-credentials", "server", "date", "content-encoding"}
_P_REQ_KEEP = {"accept", "accept-language", "content-type", "user-agent", "if-none-match", "if-modified-since", "range", "x-requested-with"}

_ROOTREL = re.compile(r"""(\s(?:action|href|src|formaction|poster)\s*=\s*["'])/(?!/)""", re.I)

def _app_html(data, tok, ctype):
    """gp2: the app thinks it lives at /. Keep its root-relative links, forms and fetch()/XHR calls inside /p/<tok>/ so they reach it."""
    if "text/html" not in (ctype or "").lower() or len(data) > 3_000_000: return data
    try: html = data.decode("utf-8")
    except UnicodeDecodeError: return data
    pre = f"/p/{tok}/"
    html = _ROOTREL.sub(lambda m: m.group(1) + pre, html)
    html = html.replace(pre + "p/" + tok + "/", pre)   # already-prefixed links stay as they were
    shim = ('<script>(function(){var P="/p/' + tok + '";function f(u){return (typeof u==="string"&&u.charAt(0)==="/"&&u.charAt(1)!=="/"&&u.indexOf(P+"/")!==0)?P+u:u}'
            'var F=window.fetch;if(F)window.fetch=function(u,o){return F.call(this,f(u),o)};var O=XMLHttpRequest.prototype.open;'
            'XMLHttpRequest.prototype.open=function(m,u){arguments[1]=f(u);return O.apply(this,arguments)}})();</script>')
    m = re.search(r"<head[^>]*>", html, re.I)
    html = (html[:m.end()] + shim + html[m.end():]) if m else shim + html
    return html.encode("utf-8")

def _app_csp(request):
    # x-mbang-public-host is set only by public_proxy (from the visitor's Host) on /p/ requests; the worker's own Host is the proxy's upstream.
    host = re.sub(r"[^\w.:-]", "", request.headers.get("x-mbang-public-host") or request.headers.get("host", ""))[:120]
    me = f"https://{host} http://{host}" if host else ""
    # grokparity2-v1: a running member app. Opaque origin (sandbox without allow-same-origin): it can't read MBang AI's cookies or storage
    # or call its API as the visitor; it may call ITS OWN routes (CORS * without credentials, see below) and post its own forms.
    return (f"sandbox allow-scripts allow-forms allow-modals allow-popups allow-downloads; default-src 'self' {me} 'unsafe-inline' data: blob:; "
            f"connect-src 'self' {me}; form-action 'self' {me}; frame-ancestors 'self'; base-uri 'none'")

@router.api_route("/p/{tok}", methods=["GET", "HEAD"], include_in_schema=False)
def preview_slash(tok: str):
    from fastapi.responses import RedirectResponse
    if not re.fullmatch(r"[A-Za-z0-9]{12,24}", tok or ""): raise HTTPException(404, "Not found")
    return RedirectResponse(f"/p/{tok}/", status_code=307)

def _brand_name():
    try:
        from . import config; return config.brand()
    except Exception: return "the assistant"

@router.api_route("/p/{tok}/", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], include_in_schema=False)
@router.api_route("/p/{tok}/{rel:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], include_in_schema=False)

async def preview(tok: str, request: Request, rel: str = ""):
    """grokparity-v1 static builds + grokparity2-v1 running apps, public (shareable) and sandboxed.
    Static: the published copy only, read-only, no network calls. App: proxied to the member's sandboxed app over its unix socket."""
    import asyncio
    from fastapi.responses import Response, HTMLResponse
    from .agentpc import tools as T, apps as A
    from . import build_kit
    if build_kit.is_tok(tok): return await build_kit.serve(tok, rel, request)   # build1: a built funnel / tool's download pack, live
    if request.method in ("GET", "HEAD") and rel == "_download.zip":   # build1: every static preview is also a downloadable zip of exactly what's served
        z = T.preview_zip(tok)
        if z is None: raise HTTPException(404, "Not found")
        return Response(z, media_type="application/zip", headers={**_P_SEC, "Content-Disposition": f'attachment; filename="site-{tok[:8]}.zip"'})
    if request.method in ("GET", "HEAD"):
        p = T.preview_file(tok, rel)
        if p:
            mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if p.suffix.lower() == ".md": mt = "text/plain"
            return FileResponse(p, media_type=mt, headers={**_P_SEC, "Content-Security-Policy": _P_STATIC_CSP})
    if not A.find(tok): raise HTTPException(404, "Not found")
    cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE", "Access-Control-Allow-Headers": "Content-Type, Accept, X-Requested-With",
            "Access-Control-Max-Age": "600"}
    if request.method == "OPTIONS": return Response(status_code=204, headers={**cors, **_P_SEC})
    if "\x00" in rel or any(x == ".." for x in rel.split("/")): raise HTTPException(404, "Not found")
    body = await request.body()
    if len(body) > 1_000_000: raise HTTPException(413, "Too large")
    fwd = {k: v for k, v in request.headers.items() if k.lower() in _P_REQ_KEEP}   # NEVER the visitor's cookies, session or auth headers
    fwd.update({"host": "localhost", "x-forwarded-prefix": f"/p/{tok}", "x-script-name": f"/p/{tok}"})
    path = "/" + rel + (("?" + request.url.query) if request.url.query else "")
    def _call():
        return A.request(tok, request.method, path, body=body, headers=fwd, timeout=25)
    try: r = await asyncio.to_thread(_call)
    except A.AppError as e:
        msg = {"busy": "Every app slot on this server is busy right now. Try again in a minute.", "starting": "This app is starting up. This page refreshes in a few seconds.",
               "crashed": "This app couldn't start. Its owner can ask " + _brand_name() + " to fix it."}.get(str(e), "This app isn't available right now.")
        refresh = '<meta http-equiv="refresh" content="4">' if str(e) in ("starting", "busy") else ""
        return HTMLResponse(f"<!doctype html><html><head><meta charset=utf-8>{refresh}<title>App</title></head><body style='font-family:system-ui;padding:40px'><p>{msg}</p></body></html>",
                            status_code=503, headers={**_P_SEC, "Retry-After": "5", "Content-Security-Policy": _P_STATIC_CSP})
    except Exception:
        return HTMLResponse("<!doctype html><p>This app didn't answer in time.</p>", status_code=504, headers={**_P_SEC, "Content-Security-Policy": _P_STATIC_CSP})
    data = r.content
    if len(data) > 15_000_000: raise HTTPException(502, "Response too large")
    hdr = {k: v for k, v in r.headers.items() if k.lower() not in _P_HOP}
    loc = hdr.pop("location", None) or hdr.pop("Location", None)
    if loc:   # the app thinks it lives at /: keep its redirects inside its own /p/<tok>/ prefix
        loc = re.sub(r"^https?://(?:localhost|127\.0\.0\.1|app)(?::\d+)?", "", loc)
        if loc.startswith("/") and not loc.startswith(f"/p/{tok}/") and not loc.startswith("//"): loc = f"/p/{tok}" + loc
        elif re.match(r"^(?:https?:)?//", loc): loc = f"/p/{tok}/"
        hdr["location"] = loc
    data = _app_html(data, tok, r.headers.get("content-type", ""))
    return Response(content=data, status_code=r.status_code, headers={**hdr, **cors, **_P_SEC, "Content-Security-Policy": _app_csp(request)})

@router.post(P + "/files/upload")
def upload(p: dict = Body(...), u=Depends(R("mbang"))):
    name = re.sub(r"[^\w.-]", "_", str((p or {}).get("name") or ""))[:80].lstrip(".")
    if not name: raise HTTPException(400, "name required")
    try: data = base64.b64decode(str(p.get("b64") or ""), validate=True)
    except Exception: raise HTTPException(400, "b64 must be base64")
    if len(data) > 5 * 1048576: raise HTTPException(413, "Max 5 MB per file")
    from . import upload_guard
    if upload_guard.match(data): raise HTTPException(400, upload_guard.MSG)   # a listed malware signature never reaches the member's computer
    k = _key(u); cfg = sb.settings()
    if sb.usage_bytes(k) + len(data) > cfg["agentpc_disk_mb"] * 1048576: raise HTTPException(413, "Your computer's disk is full")
    with sb.member_lock(k):
        dst = sb.safe_path(k, f"uploads/{name}"); dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = dst.with_name(f".{dst.name}.tmp"); tmp.write_bytes(data); tmp.replace(dst)
    return {"ok": True, "path": f"uploads/{name}", "bytes": len(data)}

@router.delete(P + "/files")
def delete_file(path: str, u=Depends(R("mbang"))):
    k = _key(u)
    try: p = sb.safe_path(k, path)
    except (ValueError, sb.ComputerError): raise HTTPException(400, "Bad path")
    if not p.is_file(): raise HTTPException(404, "Not found")
    with sb.member_lock(k): p.unlink()
    return {"ok": True}

@router.post(P + "/wipe")
def wipe(u=Depends(R("mbang"))):
    k = _key(u)
    with sb.member_lock(k): sb.wipe(k)
    return {"ok": True, "files": 0}

@router.get(P + "/tasks")
def tasks(u=Depends(R("mbang"))): return {"items": sb.tasks(_key(u), 30)}

@router.post(P + "/tasks")
def start(request: Request, p: dict = Body(...), u=Depends(R("mbang"))):
    """Start a job from the Computer view: it runs in a normal chat (live steps there), on this member's computer."""
    p = p if isinstance(p, dict) else {}
    text = p.get("text") if isinstance(p.get("text"), str) else ""
    text = text.strip()
    if not text: raise HTTPException(400, "Type what you want done")
    if not sb.settings()["agentpc_enabled"]: raise HTTPException(403, "The member computer is switched off")
    try: tid0 = int(p.get("thread_id") or 0)
    except (TypeError, ValueError, OverflowError): raise HTTPException(400, "Bad thread_id")
    if not 0 <= tid0 < 2**62: raise HTTPException(400, "Bad thread_id")
    tid = tid0 or agent.new_thread(u, test=request.headers.get("x-operator-test") == "1")
    if tid0:
        try: agent.get_thread(tid, u)
        except (PermissionError, KeyError, LookupError, ValueError): raise HTTPException(404, "not found")
    atts = [str(a)[:40] for a in (p.get("attachments") or [])][:6] if isinstance(p.get("attachments"), list) else []
    try: mid = agent.post(tid, u, f"Computer: {text[:8000]}", atts)
    except ValueError as e: raise HTTPException(409 if "Still working" in str(e) else 400, str(e))
    return {"thread_id": tid, "message_id": mid}

@router.get(P + "/settings")
def get_settings(u=Depends(R("mbang"))):
    _owner(u); return {"settings": sb.settings(), "clamp": {k: list(v) for k, v in sb.CLAMP.items()}, "available": sb.available(), "box": sb.box_stats()}

@router.post(P + "/settings")
def put_settings(p: dict = Body(...), u=Depends(R("mbang"))):
    _owner(u)
    try: return {"settings": sb.put_settings(p or {}, by=u["username"])}
    except ValueError as e: raise HTTPException(400, str(e))
