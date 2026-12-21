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
    except LookupError as e: raise HTTPException(404, str(e) or "not found")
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
def rules(u=Depends(R("office_admin")), choices_only: bool = False):
    try:
        return office.practice_choices() if choices_only else office.rules_view()
    except (ValueError, TypeError, RecursionError):
        raise HTTPException(503, "Your approval rules couldn't be read. Tools are paused until the rules are available.") from None
@router.put("/rules/{aid}")
def set_rule(aid: str, body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.set_rule, aid, body.get("rule"), u["username"])

# ---- per-action automation (internal kinds: ask/auto; outward kinds locked to approval)
@router.get("/automation")
def automation_view(u=Depends(R("office_admin"))):
    from . import automation
    return automation.view()
@router.put("/automation/{kind}")
def automation_set(kind: str, body: dict = Body(...), u=Depends(R("office_admin"))):
    from . import automation
    return _err(automation.set_mode, kind, body.get("mode"), u["username"])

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
    m = re.fullmatch(r"(pulse|ads|usage|pipeline|audit|client|board)\.(pdf|xlsx|csv)", name)
    if not m: raise HTTPException(404, "unknown export")
    what, fmt = m.groups()
    if what == "audit" and u.get("role") != "owner": raise HTTPException(403, "Only the owner can export the audit log.")
    data, fname, mt = _err(office.export, what, fmt, u, run or client or None)
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"})

# ---- board pack (monthly investor update, from this workspace's facts only; never sent anywhere)
def _bp_view(b, price, **extra):
    if not b: return {"empty": True, "price": price, **extra}
    return {"empty": False, "month": b["month"], "subject": b["subject"], "markdown": b["markdown"], "demo": b["facts"]["demo"],
            "generated_at": b.get("generated_at"), "price": price,
            "files": [{"fmt": f.upper(), "url": f"/api/office/export/board.{f}"} for f in ("pdf", "xlsx", "csv")], **extra}

@router.get("/board-pack")
def board_pack(u=Depends(R("office"))):
    """A-02: the last saved pack or an empty state with the priced button. No AI call, no charge, nothing written."""
    from . import office_chat
    return _bp_view(office_chat.saved_board(u), office_chat.board_price())

@router.post("/board-pack/generate")
def board_pack_generate(p: dict = Body(default={}), u=Depends(R("office"))):
    from . import office_chat
    key = str((p or {}).get("idempotency_key") or "")
    b, charged, replayed = office_chat.generate_board(u, key)
    return _bp_view(b, office_chat.board_price(), charged=charged, replayed=replayed)

# ---- team directory (who owns what, who's off); reads for owner/coach, edits owner-only
@router.get("/team-directory")
def team_directory(u=Depends(R("office"))):
    from . import office_chat
    return {"people": office_chat.directory(u)}

@router.post("/team-directory")
def team_directory_save(p: dict = Body(...), u=Depends(R("office_admin"))):
    from . import office_chat, db
    act = p.get("action") or "upsert"
    if act == "upsert": r = _err(office_chat.upsert_person, u["username"], p.get("name"), p.get("title"), p.get("owns"), p.get("email"))
    elif act == "off": r = _err(office_chat.add_off, u["username"], str(p.get("name") or ""), str(p.get("from") or ""), str(p.get("to") or p.get("from") or ""), p.get("note") or "")
    elif act == "clear_off":
        def _clr():
            d = office_chat._dir_load(); x = next((q for q in d.get("people") or [] if q["name"].lower() == str(p.get("name") or "").lower()), None)
            if not x: raise KeyError("Not in the directory.")
            x["off"] = [o for o in x.get("off") or [] if not (o.get("from") == p.get("from") and o.get("to") == p.get("to"))]; office_chat._dir_save(d, u["username"]); return x
        r = _err(_clr)
    elif act == "remove": r = _err(office_chat.remove_person, u["username"], p.get("name"))
    else: raise HTTPException(400, "unknown action")
    db.audit(u["username"], "team_directory", act, str(p.get("name") or "")[:60])
    return {"ok": True, "person": r, "people": office_chat.directory(u)}

# ---- workspace data: clean-wipe and account delete (client workspaces only; wipe behind OPERATOR_VIKTOR_WIPE, default OFF)
@router.get("/workspace-data")
def ws_state(u=Depends(R("office_admin")), privacy_only: bool = False):
    try:
        return office.workspace_privacy() if privacy_only else office.workspace_data_state()
    except Exception:
        raise HTTPException(503, "We couldn't check your data deletion status. Please try again.") from None
@router.post("/workspace-data/wipe")
def ws_wipe(body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.wipe, u, body.get("confirm"))
_EXPORT_AT = {}
@router.get("/workspace-data/export")
def ws_export(u=Depends(R("office_admin"))):   # F-100: Download my data (owner of a client workspace; one per minute)
    from . import tenancy
    tid = (tenancy.current() or {}).get("id") or ""
    import time as _t
    if _t.time() - _EXPORT_AT.get(tid, 0) < 3600: raise HTTPException(429, "You downloaded your data less than an hour ago. Try again later.")   # next-da246 F-28: 1 per hour
    try: name, data = office.export_bytes(u)
    except PermissionError as e: raise HTTPException(403, str(e))
    _EXPORT_AT[tid] = _t.time()
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
@router.post("/workspace-data/delete-account")
def ws_delete(body: dict = Body(...), u=Depends(R("office_admin"))): return _err(office.request_delete, u, body.get("confirm"))
@router.post("/workspace-data/delete-account/cancel")
def ws_delete_cancel(body: dict = Body(default={}), u=Depends(R("office_admin"))): return _err(office.cancel_delete, u, (body or {}).get("code"))

# F-100: the platform owner's deletion queue (owner workspace only, never a demo owner)
def _platform_owner(u):
    from . import tenancy
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")
    if (u or {}).get("role") != "owner" or (u or {}).get("demo"): raise HTTPException(403, "Owner account only")
@router.get("/deletion-requests")
def deletion_requests(u=Depends(R("office_admin"))):
    from . import tenancy
    if tenancy.is_client(): return {"available": False, "requests": [], "message": "Deletion requests are handled by the platform team."}   # L-09
    _platform_owner(u); return office.deletion_queue()
@router.post("/deletion-requests/complete")
def deletion_requests_complete(body: dict = Body(...), u=Depends(R("office_admin"))):   # U-07: erase a member workspace after its cancel window
    _platform_owner(u); from . import erasure
    b = body or {}; return _err(erasure.complete_delete, u, str(b.get("code") or ""), b.get("confirm"))

# g21: erase one contact everywhere in this workspace (owner/admin; typed confirmation; receipt + salted suppression hash)
@router.post("/contacts/erase")
def contact_erase(body: dict = Body(...), u=Depends(R("office_admin"))):
    from . import erasure
    b = body or {}; return _err(erasure.erase_contact, u, b.get("email"), b.get("phone"), b.get("confirm"))
@router.get("/erase-receipts")
def erase_receipts(u=Depends(R("office_admin"))):
    from . import erasure
    return {"receipts": erasure.receipts()}
@router.post("/deletion-requests/cancel")
def deletion_requests_cancel(body: dict = Body(...), u=Depends(R("office_admin"))):
    _platform_owner(u); return _err(office.cancel_delete, u, str((body or {}).get("code") or ""), True)
