"""Routes for Ask MBang AI (operator_ai/mbang.py): capabilities, ask (background run, poll /api/runs/{id}), the Deliverables library and
its exports (markdown download, print-ready HTML for Save-as-PDF). Nothing here sends: outward items land in the approval queue."""
import re
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from . import auth, db, mbang, runtime, tenancy
from . import validate as V

router = APIRouter()
R = auth.require
auth.ACCESS.update({"mbang": {"owner", "coach", "setter", "closer", "student"}})

def init():
    for p in db.each():
        with db.use(p): mbang.init()

def _owner(u): return None if u["role"] in ("owner", "coach") else u["username"]
def _get(did, u):
    try: return mbang.deliverable(did, _owner(u))
    except KeyError: raise HTTPException(404, "not found")
def _fname(t): return (re.sub(r"[^a-z0-9]+", "-", (t or "deliverable").lower()).strip("-") or "deliverable")[:60]

@router.get("/api/mbang/capabilities")
def caps(u=Depends(R("mbang"))):
    return {"brand": "Operator" if tenancy.is_client() else "MBang AI", "capabilities": mbang.capabilities()}

@router.post("/api/mbang/route")
def route(p: dict = Body(...), u=Depends(R("mbang"))):
    ks, how = mbang.route_rules(V.s(p, "text", maxlen=2000))
    return {"skills": [{"key": k, "title": mbang.BY[k]["title"], "stage": mbang.BY[k]["stage"]} for k in ks], "how": how}

@router.post("/api/mbang/ask")
def ask(p: dict = Body(...), u=Depends(R("mbang"))):
    text = V.s(p, "text", maxlen=2000).strip()
    if not text: raise HTTPException(400, "Type what you want MBang AI to do")
    skills = p.get("skills") if isinstance(p.get("skills"), list) else None
    if skills and not all(isinstance(k, str) and k in mbang.BY for k in skills): raise HTTPException(400, "unknown skill")
    return {"run_id": runtime.launch(mbang.run, text, {"username": u["username"], "role": u["role"]}, skills)}

@router.get("/api/mbang/deliverables")
def lib(skill: str = "", u=Depends(R("mbang"))):
    return {"items": mbang.deliverables(_owner(u), skill or None), "stages": [{"key": s["key"], "stage": s["stage"], "title": s["title"]} for s in mbang.capabilities()]}

@router.get("/api/mbang/deliverables/{did}")
def one(did: int, u=Depends(R("mbang"))): return _get(did, u)

@router.delete("/api/mbang/deliverables/{did}")
def rm(did: int, u=Depends(R("mbang"))):
    _get(did, u); return mbang.delete(did)

@router.get("/api/mbang/deliverables/{did}/md")
def md(did: int, u=Depends(R("mbang"))):
    d = _get(did, u)
    return PlainTextResponse(d["markdown"], media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{_fname(d["title"])}.md"'})

@router.get("/api/mbang/deliverables/{did}/print")
def pr(did: int, u=Depends(R("mbang"))):
    d = _get(did, u); return HTMLResponse(mbang.to_html(d["markdown"], d["title"]))


@router.get("/api/mbang/prospects")
def prospects(q: str = "", u=Depends(R("mbang"))):
    """Verified public prospects (DEMO DATA, public sources, not contacted). Owner tenant only."""
    if tenancy.is_client(): raise HTTPException(404, "not found")
    from . import prospect_scan
    rows, gen = prospect_scan.match(q, 50)
    return {"label": prospect_scan.LABEL, "generated": gen, "prospects": rows}

@router.get("/api/mbang/creatives")
def creatives_list(u=Depends(R("mbang"))):
    from . import creatives
    return {"label": "Demo creatives for an example offer; not uploaded to any ad account", "done": creatives.done(), "queued": creatives.pending()}

@router.get("/api/mbang/creatives/{name}")
def creative_file(name: str, u=Depends(R("mbang"))):
    from . import creatives
    p = creatives.path(name)
    if not p: raise HTTPException(404, "not found")
    return FileResponse(p)
