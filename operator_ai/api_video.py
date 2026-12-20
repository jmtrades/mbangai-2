"""Video ad packages for the chat card: status/variants (polled), the rendered files (owner of the package only), re-render failures."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from . import auth, video_ads as VA

router = APIRouter()
R = auth.require

@router.get("/api/mbang/agent/video_ads/{pid}")
def pkg_get(pid: str, u=Depends(R("mbang"))):
    p = VA.get(u["username"], pid)
    if not p: raise HTTPException(404, "not found")
    return VA.public(p)

@router.get("/api/mbang/agent/video_ads/{pid}/files/{name}")
def pkg_file(pid: str, name: str, u=Depends(R("mbang"))):
    f = VA.file(u["username"], pid, name)
    if not f: raise HTTPException(404, "not found")
    return FileResponse(f, media_type="video/mp4" if name.endswith(".mp4") else "image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})

@router.get("/api/mbang/agent/video_ads/pub/{token}/{name}")
def pkg_public_file(token: str, name: str):
    """No login: the signed, expiring link an approved TikTok launch hands to TikTok so it can fetch one rendered file. Nothing else is reachable."""
    from . import tenancy
    d = VA.check_link(token)
    if not d or d.get("n") != name: raise HTTPException(404, "not found")
    with tenancy.use(d["t"]) if d.get("t") else _null():
        f = VA.file(d["u"], d["p"], name)
    if not f: raise HTTPException(404, "not found")
    return FileResponse(f, media_type="video/mp4" if name.endswith(".mp4") else "image/jpeg", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

class _null:
    def __enter__(self): return self
    def __exit__(self, *a): return False

# ---- Phase 1B (footage_ads): cost shown and confirmed before rendering, finishing options, own library, filming script, link import ----
from fastapi import Body
from . import footage_ads as FA, footage_import as FI

def _fa(fn, *a, **k):
    try: return fn(*a, **k)
    except FA.FootageError as e: raise HTTPException(e.status, {"kind": e.kind, "message": e.msg})

@router.get("/api/mbang/agent/footage/limits")
def footage_limits(u=Depends(R("mbang"))):
    """Fix 13 Nov: the upload path, so a member (or a tester) finds it instead of guessing at 404s. Nothing renders on upload: the chat
    shows the credit cost first and waits for Go ahead (footage_ads)."""
    return {**FA.LIMITS, "upload": {"method": "POST", "path": "/api/assistant/agent/uploads?name=<your-file>.mp4", "body": "the raw video bytes",
                                    "link_import": "POST /api/assistant/agent/uploads/link {\"url\": ...}",
                                    "then": "Attach the uploaded clip in the chat and ask for ads: the cost is shown before anything renders."}}

@router.get("/api/mbang/agent/footage/script")
def footage_script(angle: str = "mistake", u=Depends(R("mbang"))):
    return {**FA.filming_script(FA._profile(u["username"]), angle), "angles": list(FA.ANGLES)}

@router.post("/api/mbang/agent/uploads/link")
def footage_link(p: dict = Body(...), u=Depends(R("mbang"))):
    try: return FI.fetch(u["username"], str(p.get("url") or ""), name=(str(p.get("name"))[:120] if p.get("name") else None))
    except FI.ImportError_ as e: raise HTTPException(e.status, e.msg)

@router.get("/api/mbang/agent/video_ads/{pid}/library")
def pkg_library(pid: str, u=Depends(R("mbang"))):
    p = VA.get(u["username"], pid)
    if not p: raise HTTPException(404, "not found")
    lib = FA.library(u["username"], exclude=p.get("upload"), pkg=p)
    return {k: [{"id": x["id"], "name": x["name"], "secs": x["secs"]} for x in v] for k, v in lib.items()} | {"logo": bool(FA._logo(u["username"], p))}

@router.post("/api/mbang/agent/video_ads/{pid}/render")
def pkg_render(pid: str, p: dict = Body(default={}), u=Depends(R("mbang"))):
    """Go ahead: 409 confirm_cost first for 100+ credits (the web app shows the cost dialog and resends), then hold + render."""
    only = p.get("only")
    if "only" in p and (not isinstance(only, list) or not only or
                        any(not isinstance(k, str) or not k.strip() for k in only)):
        raise HTTPException(422, "Choose at least one cut to edit.")
    return VA.public(_fa(FA.start, u["username"], pid, p.get("options") or {}, only))

@router.post("/api/mbang/agent/video_ads/{pid}/cancel")
def pkg_cancel(pid: str, u=Depends(R("mbang"))): return VA.public(_fa(FA.cancel, u["username"], pid))

@router.post("/api/mbang/agent/video_ads/{pid}/retry")
def pkg_retry(pid: str, u=Depends(R("mbang"))):
    p = VA.get(u["username"], pid)
    if not p: raise HTTPException(404, "not found")
    if p["status"] in ("analysing", "rendering"): return VA.public(p)
    failed = [v for v in p["variants"] if v["status"] == "failed"]
    if not failed: return VA.public(p)
    if p.get("finish") is not None:   # Phase 1B package: a retry is a new (smaller) confirmed, held render
        return VA.public(_fa(FA.start, u["username"], pid, None, [v["key"] for v in failed]))
    for v in failed: v["status"] = "queued"; v.pop("error", None)
    p["status"] = "rendering"; VA._save(p); VA.start_render(u["username"], pid)
    return VA.public(p)
