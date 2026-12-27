"""Goal runs (E) + swarm team board (G): start, list, live progress, pause/resume/cancel. Owner/coach only; nothing here sends.

Closed-loop goal engine (goal_engine.py, addendum 19) under /api/mbang/goals/engine:
  goals  (owner + coach)  intake, list, view (plan version, dependency state, approvals needed, progress, evaluation), plan versions,
                          answer the one open question, pause / resume / cancel, ask for a fresh plan, run safe steps now, summary.
                          A coach sees and steers only the goals they made; the owner sees the whole workspace.
  owner only (checked in goal_engine): approve a plan version, settle an unknown external change.
  events (signed, no session): POST /api/mbang/goals/engine/events/{tenant}/{goal}: HMAC over '<ts>.<body>' with the goal's secret,
                          5-minute replay window, event id deduplicated. Unknown tenant / goal -> 404 (never says which).
Every read and write is scoped to the bound workspace and, for non-owners, to the member who made the goal."""
import json
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from . import auth, goals, goal_engine as GE

auth.ACCESS.setdefault("goals", {"owner", "coach"})
router = APIRouter()
R = auth.require
P = "/api/mbang/goals"
E = P + "/engine"
GOALS = R("goals")

def _err(e):
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    if isinstance(e, OverflowError): raise HTTPException(429, str(e))
    if isinstance(e, KeyError): raise HTTPException(404, "Not found")
    if isinstance(e, ValueError): raise HTTPException(400, str(e))
    raise e

def _ge(fn, *a, **k):
    try: return fn(*a, **k)
    except HTTPException: raise
    except GE.NotFound: raise HTTPException(404, "Not found") from None
    except GE.NotBuilt as e: raise HTTPException(422, str(e)) from None   # a job with no plan in the engine: refused, nothing started
    except PermissionError as e: raise HTTPException(403, str(e) or "Not allowed") from None
    except GE.TransitionError as e: raise HTTPException(409, str(e)) from None
    except OverflowError as e: raise HTTPException(429, str(e)) from None
    except (GE.GoalError, ValueError) as e: raise HTTPException(400, str(e)[:400] or "Bad request") from None
    except (TypeError, KeyError) as e:   # sweep t981u: Python's own text for a malformed field or a bug of ours is not shown to the member
        from .api_ops import _plain_bug
        raise HTTPException(400, _plain_bug(e, "goals")) from None

async def J(request: Request) -> dict:
    raw = await request.body()
    if not raw or not raw.strip(): return {}
    if len(raw) > 200_000: raise HTTPException(413, "Body too large")
    try: v = json.loads(raw)
    except (ValueError, UnicodeDecodeError): raise HTTPException(400, "Body must be JSON") from None
    if not isinstance(v, dict): raise HTTPException(400, "Body must be a JSON object")
    return v

# ---------------------------------------------------------------- closed-loop goal engine (declared first: more specific paths)
@router.post(E + "/events/{tenant}/{gid}")
async def ge_events(tenant: str, gid: str, request: Request):
    raw = await request.body(); headers = dict(request.headers)
    def go():
        from . import tenancy
        if tenant == "owner": return GE.ingest(gid, raw, headers)
        t = tenancy.get(tenant)
        if not t or t.get("kind") != "client" or t.get("status") != "active": return 404, {"detail": "Not found"}
        with tenancy.use(t): return GE.ingest(gid, raw, headers)
    import asyncio
    code, body = await asyncio.to_thread(go)
    return JSONResponse(body, status_code=code)

@router.get(E)
def ge_list(u=Depends(GOALS)): return {"goals": _ge(GE.list_goals, u)}

@router.post(E)
def ge_intake(b: dict = Depends(J), u=Depends(GOALS)): return _ge(GE.intake, u, b)

@router.get(E + "/{gid}")
def ge_view(gid: str, u=Depends(GOALS)): return _ge(GE.view, u, gid)

@router.get(E + "/{gid}/summary")
def ge_summary(gid: str, u=Depends(GOALS)): return _ge(GE.summary, u, gid)

@router.get(E + "/{gid}/evaluation")
def ge_evaluation(gid: str, u=Depends(GOALS)):
    return _ge(GE.evaluation_view, u, gid)   # while it waits on an approval: every criterion, met false, "waiting on approval of <queue id>"

@router.get(E + "/{gid}/plans/{version}")
def ge_plan(gid: str, version: int, u=Depends(GOALS)): return _ge(GE.plan_version, u, gid, version)

@router.post(E + "/{gid}/answer")
def ge_answer(gid: str, b: dict = Depends(J), u=Depends(GOALS)):
    return _ge(GE.answer, u, gid, str(b.get("question") or ""), b.get("choice"), b.get("text"))

@router.post(E + "/{gid}/approve")
def ge_approve(gid: str, b: dict = Depends(J), u=Depends(GOALS)):
    v = b.get("version")
    if isinstance(v, bool) or not isinstance(v, int): raise HTTPException(400, "version must be a whole number")
    return _ge(GE.approve_plan, u, gid, v)

@router.post(E + "/{gid}/replan")
def ge_replan(gid: str, b: dict = Depends(J), u=Depends(GOALS)): return _ge(GE.replan, u, gid, str(b.get("reason") or "owner asked for a fresh plan"))

@router.post(E + "/{gid}/effects/resolve")
def ge_resolve(gid: str, b: dict = Depends(J), u=Depends(GOALS)):
    return _ge(GE.resolve_effect, u, gid, str(b.get("key") or ""), str(b.get("resolution") or ""))

@router.post(E + "/{gid}/run")
def ge_run(gid: str, u=Depends(GOALS)):
    """Run the safe, ready steps now (the background ticker does the same on its own)."""
    _ge(GE.view, u, gid)                      # scoping check first
    GE.drive(gid)
    return _ge(GE.view, u, gid)

@router.post(E + "/{gid}/{action}")
def ge_control(gid: str, action: str, u=Depends(GOALS)):
    if action not in ("pause", "resume", "cancel", "archive"): raise HTTPException(404, "Not found")
    return _ge(GE.control, u, gid, action)

# ---------------------------------------------------------------- goal runs / swarm (Package 38)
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
    if action not in ("pause", "resume", "cancel", "archive"): raise HTTPException(404, "Not found")
    try: return goals.control(rid, action, u)
    except Exception as e: _err(e)
