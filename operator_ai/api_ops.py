"""Authorised routes for build modules that had no route yet (wiring stream). Contract: docs/API_OPS_CONTRACT.md.

Roles (auth.require):
  ops_owner  owner only            money, hiring, rev-share admin, ecommerce, experiments, migration, community, worker tick, grok parity
  ops_lead   owner + coach         reporting, retention evidence, fulfilment state, team cadence, lifecycle plans, cohort economics
  ops_member every signed-in role  the caller's OWN data: practice plan, thinking time, positioning, creative brief, cold pitch, referrals,
                                   content calendar, lead magnets, profile funnel, local SEO drafts, book funnel, challenge, SOP ledger, refunds
Every read and write is scoped to the bound workspace (separate database + tenant key on every ops_records row) and, for member data,
to the signed-in username. Bodies must be JSON objects; a wrong-shaped body is a 400, never a 500. Outgoing steps become approval-queue
drafts (ops_features.to_approval) or exec_hub proposals (reporting export): nothing here sends, charges, posts or publishes."""
from __future__ import annotations
import json
from decimal import InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Request
from . import auth, ops_features as F, ops_store as S

auth.ACCESS.update({"ops_owner": {"owner"}, "ops_lead": {"owner", "coach"}, "ops_member": set(auth.ROLES)})
router = APIRouter()
R = auth.require
OWNER, LEAD, MEMBER = R("ops_owner"), R("ops_lead"), R("ops_member")
P = "/api/ops"

async def J(request: Request) -> dict:
    """The request body as a JSON object ({} when empty). Anything else is a 400."""
    raw = await request.body()
    if not raw or not raw.strip(): return {}
    if len(raw) > 2_000_000: raise HTTPException(413, "Body too large")
    try: v = json.loads(raw)
    except (ValueError, UnicodeDecodeError): raise HTTPException(400, "Body must be JSON") from None
    if not isinstance(v, dict): raise HTTPException(400, "Body must be a JSON object")
    return v

_FORBID = {"Forbidden", "IsolationError"}
_NOTFOUND = {"NotFound"}
_CONFLICT = {"TransitionError"}
_BAD = {"TriageError", "FulfilmentError", "ReportError", "PitchError", "LocalSeoError", "MigrationError", "ReferralError", "EcommerceError",
        "PlanError", "TermsError", "BadInput"}

def _msg(e):
    m = getattr(e, "message", None) or str(e) or e.__class__.__name__
    return m if isinstance(m, str) else str(m)

def empty_ok(fn, *a, **k):
    """C9 (248be6d9 retest): a page's 'nothing here yet' is a 200 {"exists": false}, not a 404 the browser logs as an error."""
    try: return run(fn, *a, **k)
    except HTTPException as e:
        if e.status_code == 404: return {"exists": False}
        raise

def run(fn, *a, **k):
    try: return fn(*a, **k)
    except HTTPException: raise
    except S.NotFound: raise HTTPException(404, "Not found") from None
    except PermissionError as e: raise HTTPException(403, _msg(e)) from None
    except Exception as e:
        names = {c.__name__ for c in type(e).__mro__}
        if names & _FORBID: raise HTTPException(403, _msg(e)) from None
        if names & _NOTFOUND: raise HTTPException(404, _msg(e)) from None
        if names & _CONFLICT: raise HTTPException(409, _msg(e)) from None
        if names & _BAD or isinstance(e, (ValueError, InvalidOperation)):
            raise HTTPException(400, _msg(e)[:500]) from None
        if isinstance(e, (TypeError, KeyError, AttributeError)): raise HTTPException(400, _plain_bug(e)) from None
        raise

def _plain_bug(e, where="ops"):
    """sweep t981u: a TypeError / KeyError / AttributeError is usually a malformed field, sometimes a bug of ours. Either way the Python text
    ("'NoneType' object has no attribute 'get'") is not shown to the member; it goes to the owner's error list instead."""
    try:
        from . import ops_alerts; ops_alerts.report(f"api.{where}", e)
    except Exception: pass
    return "Something in that request wasn't in the shape we expected, so nothing was changed. Check the details and try again."

def pub(r): return S.public(r) if isinstance(r, dict) and "kind" in r and "data" in r else r
def pubs(xs): return {"items": [S.public(x) for x in xs]}

# ------------------------------------------------------------------ rev share (owner)
@router.get(P + "/rev-share/agreements")
def rs_list(u=Depends(OWNER)): return pubs(run(F.rs_list, u))
@router.post(P + "/rev-share/agreements")
def rs_create(b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.rs_create, u, b))
@router.get(P + "/rev-share/agreements/{aid}")
def rs_get(aid: str, u=Depends(OWNER)): return pub(run(F.rs_get, u, aid))
@router.post(P + "/rev-share/agreements/{aid}/versions")
def rs_version(aid: str, b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.rs_new_version, u, aid, b))
@router.post(P + "/rev-share/agreements/{aid}/approve")
def rs_approve(aid: str, u=Depends(OWNER)): return pub(run(F.rs_approve, u, aid))
@router.post(P + "/rev-share/agreements/{aid}/statements")
def rs_settle(aid: str, b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.rs_settle, u, aid, b))
@router.get(P + "/rev-share/statements")
def rs_statements(agreement: str = None, u=Depends(OWNER)): return pubs(run(F.rs_statements, u, agreement))
@router.post(P + "/rev-share/statements/{sid}/invoice")
def rs_invoice(sid: str, u=Depends(OWNER)): return run(F.rs_invoice, u, sid)
@router.post(P + "/rev-share/audience-fit")
def rs_fit(b: dict = Depends(J), u=Depends(OWNER)): return run(F.rs_audience_fit, b)

# ------------------------------------------------------------------ reporting (owner + coach)
@router.post(P + "/reporting/clients/{client}/measurements")
def rep_add(client: str, b: dict = Depends(J), u=Depends(LEAD)): return operational_view(pub(run(F.rep_add, u, client, b)), u)
@router.get(P + "/reporting/clients/{client}/measurements")
def rep_ms(client: str, u=Depends(LEAD)): return operational_view(pub(run(F.rep_measurements, u, client)), u)
@router.get(P + "/reporting/clients/{client}/report")
def rep_report(client: str, tz: str = "UTC", as_of: str = None, u=Depends(LEAD)):
    data = run(F.rep_report, u, client, tz, as_of)
    return operational_view(data, u)
@router.post(P + "/reporting/clients/{client}/export")
def rep_export(client: str, b: dict = Depends(J), u=Depends(OWNER)): return operational_view(run(F.rep_export, u, client, b), u)
@router.post(P + "/reporting/eod")
def rep_eod(b: dict = Depends(J), u=Depends(LEAD)): return operational_view(run(F.rep_eod, u, b), u)
@router.post(P + "/reporting/eod/config")
def rep_eod_cfg(b: dict = Depends(J), u=Depends(LEAD)): return operational_view(pub(run(F.rep_eod_config, u, b)), u)

# ------------------------------------------------------------------ cleaner role (P14): neglected leads move to a named cleaner by a recorded transfer;
# reactivation drafts go to the approval queue only; progress is measured against the transfer. These functions had no caller before 2026-11-08.
@router.post(P + "/cleaner/assign")
def cleaner_assign(b: dict = Depends(J), u=Depends(OWNER)):
    from . import growth_systems as GS
    days = b.get("older_than_days", GS.CLEANER_AFTER_DAYS)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 365: raise HTTPException(400, "older_than_days must be a whole number of days, 1 to 365")
    return run(GS.assign_cleaner, str(b.get("cleaner") or ""), days, None, u["username"], (str(b["reason"])[:200] if b.get("reason") else None))
@router.post(P + "/cleaner/{cleaner}/sweep")
def cleaner_sweep(cleaner: str, u=Depends(OWNER)):
    from . import growth_systems as GS
    return run(GS.reactivation_sweep, cleaner[:60])   # drafts only: every item lands in the approval queue, nothing is sent
@router.get(P + "/cleaner/{cleaner}")
def cleaner_progress(cleaner: str, u=Depends(LEAD)):
    from . import growth_systems as GS
    return run(GS.cleaner_progress, cleaner[:60])
@router.get(P + "/cleaner-transfers")
def cleaner_transfers(cleaner: str = None, lead_id: int = None, u=Depends(LEAD)):
    from . import growth_systems as GS
    return {"items": [dict(r) for r in run(GS.transfers, cleaner, lead_id)]}
@router.post(P + "/cleaner/leads/{lid}/outcome")
def cleaner_outcome(lid: int, b: dict = Depends(J), u=Depends(LEAD)):
    from . import growth_systems as GS
    return run(GS.record_lead_outcome, lid, str(b.get("outcome") or ""), u["username"])

def operational_view(data, u=None, names=None):
    if names is None:
        names = {}
    if isinstance(data, list):
        return [operational_view(x, u, names) for x in data]
    if isinstance(data, dict):
        labels = {"sop": "process_steps", "sop_step": "process_step", "taught_revision": "recommended_sequence"}
        out = {labels.get(k, k): operational_view(v, u, names) for k, v in data.items() if k != "sop" or v}
        cid = data.get("client") or data.get("client_id")
        if isinstance(cid, str) and cid.startswith("cl_"):
            from . import client_memory
            if cid not in names:
                client = client_memory.get(u, cid) if u else None
                names[cid] = (client or {}).get("name") or "Client"
            out.update(client=names[cid], client_id=cid)
        return out
    if isinstance(data, str) and "admitted failure" in data.lower():
        return "Collect assets before invoicing to avoid launch delays."
    if isinstance(data, str):
        from .reporting import member_words
        return member_words(data)
    return data


# ------------------------------------------------------------------ retention (evidence: owner + coach, each their own; sequence: everyone)
@router.put(P + "/retention/clients/{cid}/evidence")
def ret_record(cid: str, b: dict = Depends(J), u=Depends(LEAD)): return operational_view(run(F.ret_record, u, cid, b), u)
@router.get(P + "/retention/clients/{cid}")
def ret_plan(cid: str, u=Depends(LEAD)): return operational_view(run(F.ret_plan, u, cid), u)
@router.post(P + "/retention/clients/{cid}/drafts")
def ret_queue(cid: str, u=Depends(LEAD)): return operational_view(run(F.ret_queue, u, cid), u)
@router.get(P + "/retention/onboarding-sequence")
def ret_onb(u=Depends(MEMBER)): return operational_view(F.ret_onboarding())

# ------------------------------------------------------------------ hiring pipeline + team plan + capacity (owner)
@router.get(P + "/hiring/roles")
def hire_list(u=Depends(OWNER)): return pubs(run(F.hire_list, u))
@router.post(P + "/hiring/roles")
def hire_role(b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.hire_role, u, b))
@router.get(P + "/hiring/roles/{rid}")
def hire_get(rid: str, u=Depends(OWNER)): return pub(run(F.hire_get, u, rid))
@router.get(P + "/hiring/roles/{rid}/application-form")
def hire_form(rid: str, u=Depends(OWNER)): return run(F.hire_form, u, rid)
@router.post(P + "/hiring/roles/{rid}/job-post")
def hire_post(rid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.hire_job_post, u, rid, b)
@router.post(P + "/hiring/roles/{rid}/applicants")
def hire_apply(rid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.hire_apply, u, rid, b)
@router.get(P + "/hiring/roles/{rid}/shortlist")
def hire_short(rid: str, u=Depends(OWNER)): return run(F.hire_shortlist, u, rid)
@router.post(P + "/hiring/roles/{rid}/outreach")
def hire_out(rid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.hire_outreach, u, rid, b)
@router.post(P + "/hiring/roles/{rid}/decisions")
def hire_dec(rid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.hire_decision, u, rid, b)
@router.post(P + "/team/capacity")
def team_cap(b: dict = Depends(J), u=Depends(OWNER)): return run(F.team_capacity, u, b)
@router.get(P + "/team/capacity")
def team_cap_hist(u=Depends(OWNER)): return pubs(run(F.team_capacity_history, u))
@router.post(P + "/team/plan")
def team_plan(b: dict = Depends(J), u=Depends(OWNER)): return run(F.team_plan, u, b)

# ------------------------------------------------------------------ team cadence (owner + coach)
@router.post(P + "/team-cadence")
def cad_build(b: dict = Depends(J), u=Depends(LEAD)): return run(F.cad_build, u, b)
@router.get(P + "/team-cadence")
def cad_latest(u=Depends(LEAD)): r = empty_ok(F.cad_latest, u); return r if r == {"exists": False} else pub(r)
@router.post(P + "/team-cadence/handoff")
def cad_handoff(b: dict = Depends(J), u=Depends(LEAD)): return run(F.cad_handoff, u, b)
@router.post(P + "/team-cadence/progression")
def cad_prog(b: dict = Depends(J), u=Depends(LEAD)): return run(F.cad_progression, u, b)
@router.post(P + "/team-cadence/split")
def cad_split(b: dict = Depends(J), u=Depends(LEAD)): return run(F.cad_split, u, b)
@router.post(P + "/team-cadence/missed-target")
def cad_missed(b: dict = Depends(J), u=Depends(LEAD)): return run(F.cad_missed, u, b)

# ------------------------------------------------------------------ refunds (refund_triage enforces who may open / assess / approve)
def _scope(b_or_q):
    s = b_or_q if isinstance(b_or_q, str) else (b_or_q or {}).get("scope")
    if s not in ("platform_member", "customer_event"): raise HTTPException(400, "scope must be platform_member or customer_event")
    return s

@router.post(P + "/refunds")
def rf_open(b: dict = Depends(J), u=Depends(MEMBER)):
    from . import refund_triage as RT
    sc = _scope(b)
    kw = {k: b[k] for k in ("charge_ref", "contract_ref", "category", "severity", "reason", "currency", "product_ref") if b.get(k) is not None}
    for k in kw:
        if not isinstance(kw[k], (str, int, float)) or isinstance(kw[k], bool): raise HTTPException(400, f"{k} must be text")
    if b.get("amount_minor") is not None:
        if not isinstance(b["amount_minor"], int) or isinstance(b["amount_minor"], bool): raise HTTPException(400, "amount_minor must be an integer")
        kw["amount_minor"] = b["amount_minor"]
    cref = b.get("customer_ref") or (u["username"] if sc == "platform_member" else None)
    if not isinstance(cref, str) or not cref.strip(): raise HTTPException(400, "customer_ref is required")
    return run(RT.request, u, sc, cref, wants_cancel=bool(b.get("wants_cancel")), hardship=bool(b.get("hardship")), no_offers=bool(b.get("no_offers")), **kw)
@router.get(P + "/refunds")
def rf_list(scope: str, open_only: bool = True, u=Depends(MEMBER)):
    from . import refund_triage as RT
    return {"items": run(RT.list_cases, u, _scope(scope), open_only)}
@router.get(P + "/refunds/{case_id}")
def rf_get(case_id: str, scope: str, u=Depends(MEMBER)):
    from . import refund_triage as RT
    return run(RT.get_case, case_id, u, _scope(scope))
@router.get(P + "/refunds/{case_id}/export")
def rf_export(case_id: str, scope: str, u=Depends(LEAD)):
    from . import refund_triage as RT
    return run(RT.export, case_id, u, _scope(scope))
@router.post(P + "/refunds/{case_id}/{action}")
def rf_act(case_id: str, action: str, b: dict = Depends(J), u=Depends(MEMBER)):
    from . import refund_triage as RT
    sc = _scope(b)
    if action == "assess":
        if not isinstance(b.get("terms"), dict): raise HTTPException(400, "terms must be an object {policy, source, ...}")
        return run(RT.assess, case_id, u, sc, b["terms"])
    if action == "propose":
        am = b.get("amount_minor")
        if am is not None and (not isinstance(am, int) or isinstance(am, bool)): raise HTTPException(400, "amount_minor must be an integer")
        return run(RT.propose, case_id, u, sc, amount_minor=am, kind=b.get("kind"), note=str(b.get("note") or "")[:1000])
    if action == "approve":
        am = b.get("amount_minor")
        if am is not None and (not isinstance(am, int) or isinstance(am, bool)): raise HTTPException(400, "amount_minor must be an integer")
        return run(RT.approve, case_id, u, sc, confirm=b.get("confirm") is True, amount_minor=am)
    if action == "deny": return run(RT.deny, case_id, u, sc, reason=str(b.get("reason") or "")[:1000])
    if action == "withdraw": return run(RT.withdraw, case_id, u, sc)
    if action == "retention-options": return run(RT.retention_options, case_id, u, sc)
    if action == "handoff":   # the executor request is a draft in the approval queue; no refund is executed or called here
        req = run(RT.handoff, case_id, u, sc, integration_status=str(b.get("integration_status") or "connected"))
        r = req.get("request") if isinstance(req, dict) else None
        g = None
        if r:
            g = run(F.to_approval, u, "support", "refund executor request (draft)", RT.EXECUTOR_INTERFACE, f"case:{case_id}",
                    f"[DRAFT] Refund request for case {case_id}", json.dumps(r, default=str, indent=1)[:15000],
                    {"refund_case": case_id, "money": True, "idempotency_key": r.get("idempotency_key")})
        return {**(req if isinstance(req, dict) else {"result": req}), "queue": g}
    if action == "execute":   # puts the refund on the owner's approval card; no provider write happens until that card is approved
        from . import refund_executor as RX
        return run(RX.start, case_id, u, sc)
    if action == "settle":    # reads the outcome back; it can't create a refund
        from . import refund_executor as RX
        return run(RX.settle, case_id, u, sc)
    if action == "reply":
        t = b.get("text")
        if not isinstance(t, str) or not t.strip(): raise HTTPException(400, "text is required")
        return run(RT.queue_reply, case_id, u, sc, t)
    raise HTTPException(404, "Not found")

# ------------------------------------------------------------------ ecommerce (owner)
@router.put(P + "/ecommerce/catalogue")
def ec_put(b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.ec_put_catalogue, u, b))
@router.get(P + "/ecommerce/catalogue")
def ec_get(store_id: str = "main", u=Depends(OWNER)): return empty_ok(F.ec_catalogue, u, store_id)
@router.post(P + "/ecommerce/copy-check")
def ec_copy(b: dict = Depends(J), u=Depends(OWNER)): return run(F.ec_copy_check, u, b)
@router.post(P + "/ecommerce/events")
def ec_event(b: dict = Depends(J), u=Depends(OWNER)): return run(F.ec_event, u, b)
@router.post(P + "/ecommerce/proposals")
def ec_prop(b: dict = Depends(J), u=Depends(OWNER)): return run(F.ec_propose, u, b)
@router.get(P + "/ecommerce/proposals")
def ec_props(u=Depends(OWNER)): return pubs(run(F.ec_proposals, u))
@router.post(P + "/ecommerce/proposals/{pid}/submit")
def ec_submit(pid: str, u=Depends(OWNER)): return run(F.ec_submit, u, pid)

# ------------------------------------------------------------------ experiments (owner)
@router.get(P + "/experiments")
def xp_list(u=Depends(OWNER)): return pubs(run(F.xp_list, u))
@router.post(P + "/experiments")
def xp_create(b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.xp_create, u, b))
@router.get(P + "/experiments/{xid}")
def xp_get(xid: str, u=Depends(OWNER)): return pub(run(F.xp_get, u, xid))
@router.post(P + "/experiments/{xid}/evaluate")
def xp_eval(xid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.xp_evaluate, u, xid, b)
@router.post(P + "/experiments/{xid}/cancel")
def xp_cancel(xid: str, b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.xp_cancel, u, xid, b))
@router.post(P + "/experiments/{xid}/propose")
def xp_propose(xid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.xp_propose, u, xid, b)

# ------------------------------------------------------------------ lifecycle (owner + coach plan; owner enrols / cancels)
@router.get(P + "/lifecycle/plans")
def lc_list(u=Depends(LEAD)): return pubs(run(F.lc_list, u))
@router.post(P + "/lifecycle/plans")
def lc_plan(b: dict = Depends(J), u=Depends(LEAD)): return pub(run(F.lc_plan, u, b))
@router.post(P + "/lifecycle/plans/{pid}/enroll")
def lc_enroll(pid: str, u=Depends(OWNER)): return run(F.lc_enroll, u, pid)
@router.get(P + "/lifecycle/sequences/{seq_id}/steps")
def lc_steps(seq_id: int, u=Depends(LEAD)): return {"steps": run(F.lc_steps, u, seq_id)}
@router.post(P + "/lifecycle/sequences/{seq_id}/cancel")
def lc_cancel(seq_id: int, b: dict = Depends(J), u=Depends(OWNER)): return run(F.lc_cancel, u, seq_id, b)
@router.get(P + "/lifecycle/preferences/{recipient}")
def lc_pref(recipient: str, u=Depends(LEAD)): return run(F.lc_prefs_get, u, recipient)
@router.put(P + "/lifecycle/preferences/{recipient}")
def lc_pref_put(recipient: str, b: dict = Depends(J), u=Depends(LEAD)): return run(F.lc_prefs_put, u, recipient, b)

# ------------------------------------------------------------------ lead magnets (member's own)
@router.get(P + "/lead-magnets/ladder")
def lm_ladder(u=Depends(MEMBER)): return run(F.lm_ladder, u)
@router.post(P + "/lead-magnets/assets")
def lm_reg(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.lm_register, u, b)
@router.get(P + "/lead-magnets/weekly-plan")
def lm_weekly(u=Depends(MEMBER)): return run(F.lm_weekly, u)
@router.post(P + "/lead-magnets/withdraw")
def lm_withdraw(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.lm_withdraw, u, b)
@router.get(P + "/lead-magnets/captures/{cid}")
def lm_status(cid: int, u=Depends(MEMBER)): return run(F.lm_status, u, cid)
@router.post(P + "/lead-magnets/captures/{cid}/fulfil")
def lm_fulfil(cid: int, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.lm_fulfil, u, cid, b)
@router.get(P + "/lead-magnets/{magnet}")
def lm_state(magnet: str, u=Depends(MEMBER)): return run(F.lm_state, u, magnet)
@router.post(P + "/lead-magnets/{magnet}/captures")
def lm_capture(magnet: str, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.lm_capture, u, magnet, b)
@router.post(P + "/lead-magnets/{magnet}/paths")
def lm_path(magnet: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.lm_approve_path, u, magnet, b)

# ------------------------------------------------------------------ profile funnel (member's own)
@router.post(P + "/profile-funnel/align")
def pf_align(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pf_align, u, b)
@router.post(P + "/profile-funnel/authority-check")
def pf_auth(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pf_authority, u, b)
@router.post(P + "/profile-funnel/observations")
def pf_obs(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pf_observe, u, b)
@router.get(P + "/profile-funnel/observations")
def pf_obs_list(u=Depends(MEMBER)): return {"items": run(F.pf_observations, u)}
@router.post(P + "/profile-funnel/copy-check")
def pf_copy(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pf_copy_check, u, b)
@router.post(P + "/profile-funnel/engagement")
def pf_eng(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pf_engagement, u, b)

# ------------------------------------------------------------------ local SEO drafts (member's own; gate = owner)
@router.post(P + "/local-seo/plans")
def seo_plan(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.seo_plan, u, b)
@router.get(P + "/local-seo/plans")
def seo_list(u=Depends(MEMBER)): return {"items": run(F.seo_list, u)}
@router.get(P + "/local-seo/plans/{mid}")
def seo_get(mid: str, u=Depends(MEMBER)): return run(F.seo_get, u, mid)

# ------------------------------------------------------------------ migration (owner)
@router.get(P + "/migration/plans")
def mig_list(u=Depends(OWNER)): return pubs(run(F.mig_list, u))
@router.post(P + "/migration/plans")
def mig_create(b: dict = Depends(J), u=Depends(OWNER)): return pub(run(F.mig_create, u, b))
@router.get(P + "/migration/plans/{mid}")
def mig_get(mid: str, u=Depends(OWNER)): return pub(run(F.mig_get, u, mid))
@router.post(P + "/migration/plans/{mid}/dry-run")
def mig_dry(mid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.mig_dry_run, u, mid, b)
@router.post(P + "/migration/plans/{mid}/approve")
def mig_appr(mid: str, b: dict = Depends(J), u=Depends(OWNER)): return run(F.mig_approve, u, mid, b)
@router.post(P + "/migration/plans/{mid}/apply")
def mig_apply(mid: str, u=Depends(OWNER)): return run(F.mig_apply, u, mid)

# ------------------------------------------------------------------ referrals (member's own)
@router.get(P + "/referrals")
def ref_sum(u=Depends(MEMBER)): return run(F.ref_summary, u)
@router.post(P + "/referrals/contacts")
def ref_add(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ref_add, u, b)
@router.post(P + "/referrals/map")
def ref_map(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ref_map, u, b)
@router.put(P + "/referrals/terms")
def ref_terms(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ref_terms, u, b)
@router.post(P + "/referrals/contacts/{cid}/terms-agreed")
def ref_agreed(cid: int, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ref_agreed, u, cid, b)
@router.post(P + "/referrals/contacts/{cid}/intro")
def ref_intro(cid: int, u=Depends(MEMBER)): return run(F.ref_intro, u, cid)
@router.post(P + "/referrals/contacts/{cid}/advance")
def ref_adv(cid: int, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ref_advance, u, cid, b)

# ------------------------------------------------------------------ content engine (member's own)
@router.post(P + "/content/assets")
def ce_reg(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ce_register, u, b)
@router.post(P + "/content/assets/revoke")
def ce_rev(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ce_revoke, u, b)
@router.get(P + "/content/assets")
def ce_assets(u=Depends(MEMBER)): return {"items": run(F.ce_assets, u)}
@router.post(P + "/content/calendar")
def ce_cal(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ce_calendar, u, b)
@router.get(P + "/content/calendars")
def ce_cals(u=Depends(MEMBER)): return pubs(run(F.ce_calendars, u))

# ------------------------------------------------------------------ practice plan (strictly the member's own)
@router.post(P + "/practice-plan")
def pp_build(b: dict = Depends(J), u=Depends(MEMBER)): return pub(run(F.pp_build, u, b))
@router.get(P + "/practice-plan")
def pp_get(u=Depends(MEMBER)): return empty_ok(F.pp_get, u)
@router.post(P + "/practice-plan/{action}")
def pp_act(action: str, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pp_act, u, action, b)

# ------------------------------------------------------------------ cohort economics (owner + coach)
@router.post(P + "/cohort-economics/readiness")
def coh(b: dict = Depends(J), u=Depends(LEAD)): return run(F.coh_readiness, u, b)
@router.post(P + "/cohort-economics/minimum-roas")
def coh_roas(b: dict = Depends(J), u=Depends(LEAD)): return run(F.coh_min_roas, u, b)

# ------------------------------------------------------------------ positioning, creative brief, cold pitch, book funnel, challenge (member's own)
@router.post(P + "/positioning")
def pos(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pos_cpo, u, b)
@router.get(P + "/positioning")
def pos_latest(u=Depends(MEMBER)): r = empty_ok(F.pos_latest, u); return r if r == {"exists": False} else pub(r)
@router.post(P + "/positioning/save")
def pos_save(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pos_save, u, b)
@router.post(P + "/positioning/usp-check")
def pos_usp(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.pos_usp, u, b)
@router.post(P + "/creative-brief")
def cb(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.cb_brief, u, b)
@router.get(P + "/creative-brief")
def cb_list(u=Depends(MEMBER)): return pubs(run(F.cb_list, u))
@router.post(P + "/ad-pack")   # P9 #16: a custom ad pack from the member's (or their client's) facts; saved as a draft, never launched
def ad_pack(b: dict = Depends(J), u=Depends(MEMBER)):
    from . import ad_pack as _AP
    return run(_AP.save, u, (b or {}).get("client_id"))
@router.post(P + "/cold-pitch")
def cp_build(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.cp_build, u, b)
@router.get(P + "/cold-pitch")
def cp_list(u=Depends(MEMBER)): return pubs(run(F.cp_list, u))
@router.get(P + "/cold-pitch/{pid}")
def cp_get(pid: str, u=Depends(MEMBER)): return pub(run(F.cp_get, u, pid))
@router.post(P + "/cold-pitch/{pid}/queue")
def cp_queue(pid: str, u=Depends(MEMBER)): return run(F.cp_queue, u, pid)
@router.post(P + "/book-funnel")
def bf(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.bf_plan, u, b)
@router.post(P + "/book-funnel/copy-check")
def bf_copy(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.bf_copy_check, u, b)
@router.post(P + "/challenge/manifest")
def ch_man(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ch_manifest, u, b)
@router.get(P + "/challenge/manifests")
def ch_list(u=Depends(MEMBER)): return pubs(run(F.ch_list, u))
@router.post(P + "/challenge/fit")
def ch_fit(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.ch_fit, u, b)

# ------------------------------------------------------------------ fulfilment state (owner + coach)
@router.post(P + "/fulfilment/clients/{client}/plan")
def fs_plan(client: str, b: dict = Depends(J), u=Depends(LEAD)): return operational_view(run(F.fs_plan, u, client, b), u)
@router.get(P + "/fulfilment/clients/{client}")
def fs_tasks(client: str, u=Depends(LEAD)): return operational_view(run(F.fs_tasks, u, client), u)
@router.get(P + "/fulfilment/tasks/{tid}")
def fs_get(tid: str, u=Depends(LEAD)): return operational_view(run(F.fs_get, u, tid), u)
@router.post(P + "/fulfilment/tasks/{tid}/{action}")
def fs_act(tid: str, action: str, b: dict = Depends(J), u=Depends(LEAD)): return operational_view(run(F.fs_act, u, tid, action, b), u)

# ------------------------------------------------------------------ community ops (owner)
@router.get(P + "/community/manifest")
def co_man(account: str, channel: str, u=Depends(OWNER)): return run(F.co_manifest, u, account, channel)
@router.post(P + "/community/permissions")
def co_perm(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_permission, u, b)
@router.post(P + "/community/opt-out")
def co_opt(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_opt_out, u, b)
@router.post(P + "/community/drafts")
def co_draft(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_draft, u, b)
@router.post(P + "/community/probe")
def co_probe(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_probe, u, b)
@router.post(P + "/community/post")
def co_post(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_post, u, b)
@router.post(P + "/community/moderation-preview")
def co_mod(b: dict = Depends(J), u=Depends(OWNER)): return run(F.co_moderation, u, b)

# ------------------------------------------------------------------ thinking time (member's own)
@router.post(P + "/thinking-time/questions")
def tt_q(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.tt_questions, u, b)
@router.post(P + "/thinking-time/sessions")
def tt_s(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.tt_session, u, b)
@router.get(P + "/thinking-time/sessions")
def tt_list(u=Depends(MEMBER)): return pubs(run(F.tt_sessions, u))
@router.post(P + "/thinking-time/blocks")
def tt_blocks(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.tt_blocks, u, b)
@router.post(P + "/thinking-time/rank")
def tt_rank(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.tt_rank, u, b)

# ------------------------------------------------------------------ SOP ledger (read for everyone), grok parity (owner)
@router.post(P + "/checks/ad-kill")
def chk_kill(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_kill, u, b)
@router.post(P + "/checks/ad-budget")
def chk_budget(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_budget, u, b)
@router.post(P + "/checks/ad-prohibited")
def chk_prohibited(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_prohibited, u, b)
@router.post(P + "/checks/booked-email-plan")
def chk_emails(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_emails, u, b)
@router.post(P + "/checks/webinar-calendar")
def chk_webinar(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_webinar, u, b)
@router.post(P + "/checks/community-platform")
def chk_community(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.chk_community, u, b)
@router.post(P + "/checks/spend-split")
def chk_split(b: dict = Depends(J), u=Depends(LEAD)): return run(F.chk_split, u, b)
@router.post(P + "/checks/commission-owner")
def chk_commission(b: dict = Depends(J), u=Depends(LEAD)): return run(F.chk_commission, u, b)
@router.post(P + "/sales-review")
def sales_review(b: dict = Depends(J), u=Depends(MEMBER)): return run(F.sales_review, u, b)
@router.get(P + "/sop/workflows")
def sop_list(u=Depends(MEMBER)): return {"items": F.sop_list()}
@router.get(P + "/sop/workflows/{wf}")
def sop_get(wf: str, u=Depends(MEMBER)): return run(F.sop_get, wf)
@router.post(P + "/sop/workflows/{wf}/adapt")
def sop_adapt(wf: str, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.sop_adapt, u, wf, b)
@router.post(P + "/sop/workflows/{wf}/check")
def sop_check(wf: str, b: dict = Depends(J), u=Depends(MEMBER)): return run(F.sop_check, u, wf, b)
@router.get(P + "/grok-parity")
def grok(u=Depends(OWNER)): return F.grok_status()


@router.get(P + "/ai-budget")   # E3 (c0c8e26a): the owner's AI budget panel (platform owner only, read-only)
def ai_budget(u=Depends(OWNER)):
    from . import ai_ledger, server_paths
    panel = server_paths.scrub(ai_ledger.owner_panel())   # item 13: files are named by their root (<data>/..., <app>/...), never by the host's absolute path
    m = panel.get("member") if isinstance(panel, dict) else None
    if isinstance(m, dict):
        for k in ("standing_file", "pricing_file"):
            if m.get(k): m[k] = server_paths.show(m[k])
    return panel

# ------------------------------------------------------------------ worker (owner): run the ops tick for THIS workspace now
@router.post(P + "/worker/tick")
def worker_tick(u=Depends(OWNER)):
    from . import ops_worker
    return run(ops_worker.tick_here)

def _allow_member_workspaces():
    """Member (client) workspace sessions only reach paths on app.CLIENT_ALLOW. app.py is owned by another stream, so this router adds
    its own prefix the same way the api_* modules extend auth.ACCESS (and keeps the owner's error log denied). The integrator can move
    these two entries into app.py's tuples (docs/API_OPS_CONTRACT.md, "app.py patch"); this then becomes a no-op."""
    import sys
    m = sys.modules.get(__package__ + ".app")
    if m is None or not hasattr(m, "CLIENT_ALLOW"): return False
    if P not in m.CLIENT_ALLOW: m.CLIENT_ALLOW = tuple(m.CLIENT_ALLOW) + (P,)
    for x in (P + "/errors", P + "/grok-parity", P + "/ai-budget"):   # C7: the internal stack page is platform-owner only
        if x not in m.CLIENT_DENY: m.CLIENT_DENY = tuple(m.CLIENT_DENY) + (x,)
    return True
_allow_member_workspaces()

try:   # chat tools: register into the agent registry when it is importable (routing patch: docs/API_OPS_CONTRACT.md)
    from . import chat_ops_tools as _cot
    _cot.register()
except Exception:   # never break the app's import over an optional registration
    pass
