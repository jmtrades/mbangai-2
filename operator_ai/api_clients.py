"""Client memory HTTP surface (client_memory.py). Every call is scoped to the signed-in user inside their own workspace database."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, client_memory as CM

router = APIRouter()
R = auth.require
P = "/api/mbang/clients"

_KEEP = {"id", "name", "slug", "website", "url", "status", "research_status", "kind", "by", "source", "ad_library"}

def _face(u, v, key=None):
    """Member wording for everything the Clients page shows (research text comes from public pages, which can carry words a member
    never sees). Names, ids, web addresses and states are left exactly as they are. Staff on the platform workspace get it unchanged."""
    from . import member_face as MF, provider_scrub as PS
    if not MF.for_member(u): return v
    def go(x, k=None):
        if isinstance(x, dict): return {kk: go(vv, kk) for kk, vv in x.items()}
        if isinstance(x, list): return [go(i, k) for i in x]
        if isinstance(x, str) and k not in _KEEP: return MF.scrub(PS.scrub(x), own_product=k == "user")   # model names first, then the course words
        return x
    return go(v, key)

def _c(u, cid):
    c = CM.get(u, cid)
    if not c: raise HTTPException(404, "No such client")
    return c

@router.get(P)
def lst(include_removed: bool = False, u=Depends(R("coach"))): return {"clients": _face(u, CM.list_clients(u, include_removed))}

@router.post(P)
def add(p: dict = Body(...), u=Depends(R("coach"))):
    try: c, created = CM.add(u, p.get("name"), p.get("website"), p.get("notes"), research=p.get("research", True) is not False)
    except ValueError as e: raise HTTPException(400, str(e))
    return {"client": _face(u, c), "created": created}

@router.get(P + "/{cid}")
def one(cid: str, u=Depends(R("coach"))): return _face(u, _c(u, cid))

@router.post(P + "/{cid}/note")
def note(cid: str, p: dict = Body(...), u=Depends(R("coach"))):
    _c(u, cid)
    try:
        if "fields" in p: return _face(u, CM.set_fields(u, cid, p["fields"]))
        return _face(u, CM.set_field(u, cid, p["field"], p.get("text")) if p.get("field") else CM.add_note(u, cid, p.get("text")))
    except ValueError as e: raise HTTPException(400, str(e))
    except KeyError: raise HTTPException(404, "No such client")

@router.post(P + "/{cid}/research")
def research(cid: str, u=Depends(R("coach"))): _c(u, cid); CM.start_research(u, cid); return _face(u, CM.get(u, cid))

@router.delete(P + "/{cid}")
def remove(cid: str, purge: bool = False, u=Depends(R("coach"))):
    try: return CM.remove(u, cid, purge=purge)
    except KeyError: raise HTTPException(404, "No such client")
