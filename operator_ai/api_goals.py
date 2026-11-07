"""Goal runs (E) + swarm team board (G): start, list, live progress, pause/resume/cancel. Owner/coach only; nothing here sends."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, goals

router = APIRouter()
R = auth.require
P = "/api/mbang/goals"

def _err(e):
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    if isinstance(e, OverflowError): raise HTTPException(429, str(e))
    if isinstance(e, KeyError): raise HTTPException(404, "Not found")
    if isinstance(e, ValueError): raise HTTPException(400, str(e))
    raise e

@router.get(P)
def list_(u=Depends(R("ads"))): return {"runs": goals.list_runs(), "cap": goals.cap(), "max_active": goals.max_active_runs()}

@router.post(P)
def create(body: dict = Body(...), u=Depends(R("ads"))):
    try: r = goals.start(u, body.get("goal", ""), thread_id=body.get("thread_id"), budget=body.get("budget"))
    except Exception as e: _err(e)
    return r

@router.get(P + "/{rid}")
def one(rid: str, u=Depends(R("ads"))):
    r = goals.get(rid)
    if not r: raise HTTPException(404, "Not found")
    return r

@router.post(P + "/{rid}/replied")
def replied(rid: str, body: dict = Body(...), u=Depends(R("ads"))):
    try: return {"ok": True, "prospect": goals.mark_replied(rid, body.get("lead_id") or body.get("name"), u), "run": goals.get(rid)}
    except Exception as e: _err(e)

@router.post(P + "/{rid}/book")
def book(rid: str, body: dict = Body(...), u=Depends(R("ads"))):
    try: return goals.book(rid, body.get("lead_id") or body.get("name"), body.get("email", ""), body.get("start", ""), u, body.get("minutes") or 30)
    except Exception as e:
        from . import exec_hub
        if isinstance(e, exec_hub.ExError): raise HTTPException(402 if e.kind == "credits" else 400, str(e))
        _err(e)

@router.post(P + "/{rid}/resolve_unknown")
def resolve_unknown(rid: str, p: dict = Body(...), u=Depends(R("ads"))):
    """Package 38: a step whose side effect has an unknown outcome is settled only by an explicit human decision (done | retry)."""
    if (u or {}).get("role") != "owner": raise HTTPException(403, "Only the workspace owner can resolve an unknown step")
    sid, res = str(p.get("step_id") or ""), str(p.get("resolution") or "")
    if not sid or res not in ("done", "retry"): raise HTTPException(400, "step_id and resolution (done|retry) are required")
    try: return goals.control(rid, "resolve_unknown", u, sid, res)
    except Exception as e: _err(e)

@router.post(P + "/{rid}/{action}")
def act(rid: str, action: str, u=Depends(R("ads"))):
    if action not in ("pause", "resume", "cancel"): raise HTTPException(404, "Not found")
    try: return goals.control(rid, action, u)
    except Exception as e: _err(e)
