"""Automation flow routes (flows.py): list / create / edit draft / validate / dry-run / review / publish (gated) / activate (gated) /
pause / resume / cancel / rollback / history / enrolments / events, plus the signed webhook ingress.

Roles (auth.require):
  flows        owner + coach   build and run flows. A coach sees and changes only the flows they created; the owner sees the
                               whole workspace. Publishing / switching on a flow that touches an outside account creates an approval
                               card that only the WORKSPACE OWNER's decision makes effective (flows._reconcile_flow).
  flows_admin  owner           webhook sources (secrets), raw events, rollback, manual tick.
Every read and write is scoped to the bound workspace (separate database + tenant column) and, for non-owners, to the member.
Bodies must be JSON objects: a wrong-shaped body is a 400, never a 500. The webhook ingress is unauthenticated by design and is
accepted only with a valid signature, inside the replay window, with an event id, and with the account generation unchanged."""
from __future__ import annotations
import json, logging, math, os, threading
from decimal import InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from . import auth, flows as F

auth.ACCESS.update({"flows": {"owner", "coach"}, "flows_admin": {"owner"}})
router = APIRouter()
R = auth.require
BUILD, ADMIN = R("flows"), R("flows_admin")
P = "/api/flows"

async def J(request: Request) -> dict:
    raw = await request.body()
    if not raw or not raw.strip(): return {}
    if len(raw) > 1_000_000: raise HTTPException(413, "Body too large")
    try: v = json.loads(raw)
    except (ValueError, UnicodeDecodeError): raise HTTPException(400, "Body must be JSON") from None
    if not isinstance(v, dict): raise HTTPException(400, "Body must be a JSON object")
    return v

def run(fn, *a, **k):
    try: return fn(*a, **k)
    except HTTPException: raise
    except F.NotFound: raise HTTPException(404, "Not found") from None
    except PermissionError as e: raise HTTPException(403, str(e) or "Not allowed") from None
    except F.TransitionError as e: raise HTTPException(409, str(e)) from None
    except (F.FlowError, ValueError, InvalidOperation) as e: raise HTTPException(400, str(e)[:500] or "Bad request") from None
    except (TypeError, KeyError) as e:   # sweep t981u: Python's own text for a malformed field or a bug of ours is not shown to the member
        from .api_ops import _plain_bug
        raise HTTPException(400, _plain_bug(e, "flows")) from None

def _int(v, name):
    if isinstance(v, bool): raise HTTPException(400, f"{name} must be a whole number")
    try: return int(v)
    except (TypeError, ValueError): raise HTTPException(400, f"{name} must be a whole number") from None

@router.get(P)
def list_(u=Depends(BUILD)): return {"flows": run(F.list_flows, u), "capabilities": F.trigger_capabilities()}

@router.get(P + "/capabilities")
def caps(u=Depends(BUILD)): return F.trigger_capabilities()

@router.post(P + "/validate")
def validate(b: dict = Depends(J), u=Depends(BUILD)):
    if "definition" not in b: raise HTTPException(400, "definition is required")
    return F.validate(b["definition"])

@router.post(P)
def create(b: dict = Depends(J), u=Depends(BUILD)): return run(F.create_flow, u, b)

@router.get(P + "/events")
def events(u=Depends(ADMIN)): return {"events": run(F.events, u)}

@router.get(P + "/hooks")
def hooks(u=Depends(ADMIN)): return {"hooks": run(F.list_hooks, u)}

@router.post(P + "/hooks")
def hook_create(b: dict = Depends(J), u=Depends(ADMIN)): return run(F.create_hook, u, b.get("provider"), b.get("conn"))

@router.post(P + "/hooks/{hid}/revoke")
def hook_revoke(hid: str, u=Depends(ADMIN)): return run(F.revoke_hook, u, hid)

@router.post(P + "/tick")
def tick(u=Depends(ADMIN)):
    """Run this workspace's flow worker once now (the background worker does this every minute on the leader)."""
    return run(F.tick)

@router.get(P + "/enrollments/{eid}")
def enr(eid: str, u=Depends(BUILD)): return run(F.enrollment, u, eid)

@router.post(P + "/enrollments/{eid}/{action}")
def enr_act(eid: str, action: str, u=Depends(BUILD)):
    if action not in ("pause", "resume", "cancel"): raise HTTPException(404, "Not found")
    return run(F.control_enrollment, u, eid, action)

@router.post(P + "/webhooks/{tenant}/{hook}")
async def webhook(tenant: str, hook: str, request: Request):
    raw = await request.body()
    headers = dict(request.headers)
    def go():
        from . import tenancy
        if tenant == "owner": return F.ingest(hook, raw, headers)
        t = tenancy.get(tenant)
        if not t or t.get("kind") != "client" or t.get("status") != "active": return 404, {"detail": "Not found"}
        with tenancy.use(t): return F.ingest(hook, raw, headers)
    import asyncio
    code, body = await asyncio.to_thread(go)
    return JSONResponse(body, status_code=code)

@router.get(P + "/{fid}")
def one(fid: str, u=Depends(BUILD)): return run(F.get_flow, u, fid)

@router.put(P + "/{fid}/draft")
@router.post(P + "/{fid}/draft")   # same route for clients whose request helper only POSTs
def draft(fid: str, b: dict = Depends(J), u=Depends(BUILD)):
    if "definition" not in b: raise HTTPException(400, "definition is required")
    return run(F.edit_draft, u, fid, b["definition"])

@router.post(P + "/{fid}/versions/{v}/review")
def review(fid: str, v: str, u=Depends(BUILD)): return run(F.review, u, fid, _int(v, "version"))

@router.post(P + "/{fid}/dry-run")
def dry(fid: str, b: dict = Depends(J), u=Depends(BUILD)):
    if "sample" in b and not isinstance(b["sample"], dict): raise HTTPException(400, "sample must be an object")
    if "version" in b: b["version"] = _int(b["version"], "version")
    return run(F.dry_run, u, fid, b)

@router.post(P + "/{fid}/publish")
def publish(fid: str, b: dict = Depends(J), u=Depends(BUILD)): return run(F.request_publish, u, fid, _int(b.get("version"), "version"))

@router.post(P + "/{fid}/activate")
def activate(fid: str, u=Depends(BUILD)): return run(F.request_activate, u, fid)

@router.post(P + "/{fid}/rollback")
def rollback(fid: str, b: dict = Depends(J), u=Depends(ADMIN)):
    if "migrate" in b and not isinstance(b["migrate"], bool): raise HTTPException(400, "migrate must be true or false")
    return run(F.rollback, u, fid, _int(b.get("version"), "version"), bool(b.get("migrate")))

@router.get(P + "/{fid}/history")
def hist(fid: str, u=Depends(BUILD)): return {"history": run(F.history, u, fid)}

@router.get(P + "/{fid}/enrollments")
def enrs(fid: str, u=Depends(BUILD)): return {"enrollments": run(F.enrollments, u, fid)}

@router.post(P + "/{fid}/{action}")
def act(fid: str, action: str, u=Depends(BUILD)):
    fn = {"pause": F.pause, "resume": F.resume, "cancel": F.cancel_flow}.get(action)
    if not fn: raise HTTPException(404, "Not found")
    return run(fn, u, fid)

# ------------------------------------------------------------------ background worker (leader process only)
_LOCK = threading.Lock()
_WORKER = None
_STOP = None


def _loop(every, stop):
    from . import leader, shutdown
    while not stop.wait(every):
        if shutdown.requested() or leader.role() != "leader":
            return
        try:
            F.tick_all()
        except Exception as exc:
            logging.getLogger(__name__).warning("Flow check failed (%s)", type(exc).__name__)


def _stop_worker():
    with _LOCK:
        if _STOP is not None:
            _STOP.set()


def _start_worker():
    """Called by the elected leader, including a web worker promoted after failover."""
    from . import leader, shutdown
    global _WORKER, _STOP
    if os.environ.get("OPERATOR_FLOWS_WORKER", "1") == "0" or leader.role() != "leader":
        return
    try:
        every = float(os.environ.get("OPERATOR_FLOWS_WORKER_S", "60"))
        if not math.isfinite(every) or every <= 0:
            raise ValueError
    except ValueError:
        every = 60.0
    shutdown.on_stop(_stop_worker)
    with _LOCK:
        if shutdown.requested() or (_WORKER is not None and _WORKER.is_alive() and not _STOP.is_set()):
            return
        _STOP = threading.Event()
        _WORKER = threading.Thread(target=_loop, args=(every, _STOP), daemon=True, name="flows-worker")
        _WORKER.start()
