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

@router.post("/api/mbang/agent/video_ads/{pid}/retry")
def pkg_retry(pid: str, u=Depends(R("mbang"))):
    p = VA.get(u["username"], pid)
    if not p: raise HTTPException(404, "not found")
    if p["status"] in ("analysing", "rendering"): return VA.public(p)
    failed = [v for v in p["variants"] if v["status"] == "failed"]
    if not failed: return VA.public(p)
    for v in failed: v["status"] = "queued"; v.pop("error", None)
    p["status"] = "rendering"; VA._save(p); VA.start_render(u["username"], pid)
    return VA.public(p)
