"""/api/office: Today, business pulse, plan my day, suggestions, usage breakdown, playbooks, approval rules, pipeline, finance,
finished-file exports and the workspace data page (office.py). Reads are owner/coach; anything that changes rules or data is owner-only."""
import re
from fastapi import APIRouter, Depends, HTTPException, Body
from fastapi.responses import Response
from . import auth, office

auth.ACCESS.update({"office": {"owner", "coach"}, "office_admin": {"owner"}})
router = APIRouter(prefix="/api/office")
R = auth.require

def _err(fn, *a):
    try: return fn(*a)
    except KeyError as e: raise HTTPException(404, str(e).strip("'") or "not found")
    except PermissionError as e: raise HTTPException(403, str(e))
    except ValueError as e: raise HTTPException(400, str(e))

@router.get("/today")
def today(u=Depends(R("office"))): return office.today(u)
@router.post("/plan-day")
def plan_day(u=Depends(R("office"))): return office.plan_day(u)
@router.get("/pulse")
def pulse(u=Depends(R("office"))): return office.pulse(u)
@router.get("/suggestions")
def suggestions(u=Depends(R("office"))): return {"suggestions": office.suggestions(u)}
@router.post("/suggestions/{sid}/dismiss")
def dismiss(sid: str, u=Depends(R("office"))):
    if not re.fullmatch(r"[0-9a-f]{10}", sid): raise HTTPException(400, "bad id")
    return office.dismiss(u, sid)
@router.get("/usage")
def usage(days: int = 30, u=Depends(R("office"))): return office.usage_breakdown(days)

# ---- playbooks + what I remember
@router.get("/playbooks")
def playbooks(u=Depends(R("office"))): return office.playbooks(u)
@router.post("/playbooks")
def add_playbook(body: dict = Body(...), u=Depends(R("office"))): return _err(office.add_playbook, u, body.get("name"), body.get("prompt"), body.get("steps"))
@router.delete("/playbooks/{pid}")
def del_playbook(pid: str, u=Depends(R("office"))): return {"deleted": office.delete_playbook(u, pid)}
@router.post("/playbooks/{pid}/run")
def run_playbook(pid: str, u=Depends(R("office"))):
    p = office.use_playbook(u, pid)
    if not p: raise HTTPException(404, "playbook not found")
    from urllib.parse import quote
    return {"prompt": p["prompt"], "href": "#/agent?ask=" + quote(p["prompt"])}
@router.post("/memory/forget")
def forget(body: dict = Body(...), u=Depends(R("office"))): return {"removed": office.forget_fact(u, str(body.get("fact") or ""))}

# ---- approval rules (owner only, tightening only)
@router.get("/rules")
def rules(u=Depends(R("office_admin"))): return office.rules_view()
@router.put("/rules/{aid}")
def set_rule(aid: str, body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.set_rule, aid, body.get("rule"), u["username"])

# ---- pipeline
@router.get("/deals")
def deals(u=Depends(R("office"))): return {"deals": office.deals(u), "stages": [{"id": s, "label": office.STAGE_LABEL[s]} for s in office.STAGES], "summary": office._pipeline_section(u)}
@router.post("/deals")
def add_deal(body: dict = Body(...), u=Depends(R("office"))): return _err(office.add_deal, u, body)
@router.patch("/deals/{did}")
def upd_deal(did: str, body: dict = Body(...), u=Depends(R("office"))): return _err(office.update_deal, u, did, body)
@router.delete("/deals/{did}")
def del_deal(did: str, u=Depends(R("office"))): return office.delete_deal(u, did)

# ---- finance (Stripe, read-only)
@router.get("/finance")
def finance(refresh: int = 0, u=Depends(R("office_admin"))):
    if refresh: office._fin.clear()
    return office.finance()

# ---- finished files
@router.get("/export/{name}")
def export(name: str, run: str = "", client: str = "", u=Depends(R("office"))):
    m = re.fullmatch(r"(pulse|ads|usage|pipeline|audit|client)\.(pdf|xlsx|csv)", name)
    if not m: raise HTTPException(404, "unknown export")
    what, fmt = m.groups()
    if what == "audit" and u.get("role") != "owner": raise HTTPException(403, "Only the owner can export the audit log.")
    data, fname, mt = _err(office.export, what, fmt, u, run or client or None)
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"})

# ---- workspace data: clean-wipe and account delete (client workspaces only; wipe behind OPERATOR_VIKTOR_WIPE, default OFF)
@router.get("/workspace-data")
def ws_state(u=Depends(R("office_admin"))): return office.workspace_data_state()
@router.post("/workspace-data/wipe")
def ws_wipe(body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.wipe, u, body.get("confirm"))
@router.post("/workspace-data/delete-account")
def ws_delete(body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.request_delete, u, body.get("confirm"))
