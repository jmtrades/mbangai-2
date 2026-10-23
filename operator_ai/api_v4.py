"""Routes for the 22 Oct overnight build: Studio (7 end-to-end lines of work, draft > review > approval queue), the go-live
scorecard (38 rows + beyond), Drive source sync (row 25, mock in the pitch demo, read-only real adapter behind the vault key).
Included by app.py. Nothing here sends, posts or touches an ad or client account."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, studio, readiness, drive_sync, brief
from .connectors import NeedsLogin

router = APIRouter()
R = auth.require
auth.ACCESS.update({"home": {"student"}, "studio": {"owner", "coach"}, "scorecard": {"owner"}, "drive": {"owner"}, "brief": {"owner"}})

def init():
    for p in db.each():
        with db.use(p): studio.init(); drive_sync.init()

@router.get("/api/studio")
def studio_list(u=Depends(R("studio"))): return studio.catalogue()
@router.get("/api/studio/next")
def studio_next(u=Depends(R("studio"))): return studio.next_action()
@router.post("/api/studio/kit")
def studio_kit(p: dict = Body(default={}), u=Depends(R("studio"))): return studio.launch_kit(p.get("brief") or {}, u["username"])
@router.post("/api/studio/{domain}")
def studio_run(domain: str, p: dict = Body(default={}), u=Depends(R("studio"))):
    if domain not in studio.DOMAINS: raise HTTPException(404, "unknown line of work")
    if (p.get("instruction") or p.get("freeform")):
        return studio.freeform(domain, p.get("brief") or {}, p.get("instruction") or p.get("freeform") or "", u["username"])
    return studio.run(domain, p.get("brief") or {}, u["username"])
@router.post("/api/studio/{domain}/freeform")
def studio_freeform(domain: str, p: dict = Body(default={}), u=Depends(R("studio"))):
    if domain not in studio.DOMAINS: raise HTTPException(404, "unknown line of work")
    return studio.freeform(domain, p.get("brief") or {}, p.get("instruction") or "", u["username"])
@router.get("/api/studio/runs/{rid}")
def studio_get(rid: int, u=Depends(R("studio"))):
    try: return studio.get(rid)
    except KeyError: raise HTTPException(404, "run not found")

@router.get("/api/owner/scorecard")
def scorecard(u=Depends(R("scorecard"))): return readiness.scorecard()

@router.get("/api/owner/drive")
def drive_status(u=Depends(R("drive"))):
    from . import connections, config
    from pathlib import Path
    has = connections.has("drive")
    inbox = str(Path(config.DATA_DIR) / "drive_inbox")
    return {"staged": drive_sync.staged(), "connected": has,
            "adapter": "google-drive" if has else "local_folder",
            "local_inbox": inbox,
            "needs": None if has else None,  # local folder is the working path; Google key optional
            "note": ("Google Drive connected." if has else
                     f"Practice/local path: drop .txt/.md/.csv into {inbox} and Sync. Live Google Drive still needs the vault key later.")}
@router.post("/api/owner/drive/sync")
def drive_run(u=Depends(R("drive"))):
    try: return drive_sync.sync(u["username"])
    except NeedsLogin as e: raise HTTPException(409, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.get("/api/owner/brief")
def owner_brief(u=Depends(R("brief"))): return brief.build()
