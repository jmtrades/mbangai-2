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

@router.get(P + "/status")
def status(u=Depends(R("mbang"))):
    cfg = sb.settings(); k = _key(u)
    out = {"enabled": bool(cfg["agentpc_enabled"]), "available": sb.available(), "brand": agent.brand(), "today": sb.today(k),
           "limits": {"daily_tasks": cfg["agentpc_daily_tasks"], "daily_compute_min": cfg["agentpc_daily_compute_min"], "disk_mb": cfg["agentpc_disk_mb"],
                      "mem_mb": cfg["agentpc_mem_mb"], "cpu": cfg["agentpc_cpu"], "task_steps": cfg["agentpc_task_steps"], "task_minutes": cfg["agentpc_task_minutes"],
                      "max_concurrent": cfg["agentpc_max_concurrent"]},
           "disk_used_mb": round(sb.usage_bytes(k) / 1048576, 2), "running_now": sb.running()}
    if u["role"] == "owner" and not tenancy.is_client(): out["box"] = sb.box_stats()
    return out

@router.get(P + "/files")
def files(u=Depends(R("mbang"))): return {"items": sb.list_files(_key(u))}

@router.get(P + "/files/download")
def download(path: str, u=Depends(R("mbang"))):
    try: p = sb.safe_path(_key(u), path)
    except (ValueError, sb.ComputerError): raise HTTPException(400, "Bad path")
    if not p.is_file() or p.is_symlink(): raise HTTPException(404, "Not found")
    mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    inline = mt.startswith("image/") or mt in ("text/plain", "text/csv", "text/markdown")
    return FileResponse(p, media_type="text/plain" if mt.startswith("text/") else mt, filename=p.name,
                        content_disposition_type="inline" if inline else "attachment", headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})

@router.get("/p/{tok}/", include_in_schema=False)
@router.get("/p/{tok}/{rel:path}", include_in_schema=False)
def preview(tok: str, rel: str = ""):
    """grokparity-v1: a member's published static build. Public (shareable), read-only, sandboxed: the page gets an opaque origin
    (CSP sandbox without allow-same-origin) so it can't read the app's storage or call its API, and connect-src is shut."""
    from .agentpc import tools as T
    p = T.preview_file(tok, rel)
    if not p: raise HTTPException(404, "Not found")
    mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    if p.suffix.lower() == ".md": mt = "text/plain"
    return FileResponse(p, media_type=mt, headers={"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
        "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-modals allow-popups; default-src 'self' 'unsafe-inline' data: blob:; connect-src 'none'; form-action 'none'; frame-ancestors 'self'"})

@router.post(P + "/files/upload")
def upload(p: dict = Body(...), u=Depends(R("mbang"))):
    name = re.sub(r"[^\w.-]", "_", str((p or {}).get("name") or ""))[:80].lstrip(".")
    if not name: raise HTTPException(400, "name required")
    try: data = base64.b64decode(str(p.get("b64") or ""), validate=True)
    except Exception: raise HTTPException(400, "b64 must be base64")
    if len(data) > 5 * 1048576: raise HTTPException(413, "Max 5 MB per file")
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
