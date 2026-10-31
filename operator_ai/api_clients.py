"""Client memory HTTP surface (client_memory.py). Every call is scoped to the signed-in user inside their own workspace database."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, client_memory as CM

router = APIRouter()
R = auth.require
P = "/api/mbang/clients"

def _c(u, cid):
    c = CM.get(u, cid)
    if not c: raise HTTPException(404, "No such client")
    return c

@router.get(P)
def lst(include_removed: bool = False, u=Depends(R("coach"))): return {"clients": CM.list_clients(u, include_removed)}

@router.post(P)
def add(p: dict = Body(...), u=Depends(R("coach"))):
    try: c, created = CM.add(u, p.get("name"), p.get("website"), p.get("notes"), research=p.get("research", True) is not False)
    except ValueError as e: raise HTTPException(400, str(e))
    return {"client": c, "created": created}

@router.get(P + "/{cid}")
def one(cid: str, u=Depends(R("coach"))): return _c(u, cid)

@router.post(P + "/{cid}/note")
def note(cid: str, p: dict = Body(...), u=Depends(R("coach"))):
    _c(u, cid)
    try: return CM.set_field(u, cid, p["field"], p.get("text")) if p.get("field") else CM.add_note(u, cid, p.get("text"))
    except ValueError as e: raise HTTPException(400, str(e))

@router.post(P + "/{cid}/research")
def research(cid: str, u=Depends(R("coach"))): _c(u, cid); CM.start_research(u, cid); return CM.get(u, cid)

@router.delete(P + "/{cid}")
def remove(cid: str, purge: bool = False, u=Depends(R("coach"))):
    try: return CM.remove(u, cid, purge=purge)
    except KeyError: raise HTTPException(404, "No such client")
