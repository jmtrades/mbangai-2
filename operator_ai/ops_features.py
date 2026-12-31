"""Service layer behind api_ops.py and chat_ops_tools.py: connects the standalone build modules to persistence (ops_store) and to the
approval queue. Pure orchestration: the modules keep their own rules; nothing here sends, charges, posts or publishes.

Every outgoing step (an invoice for a rev-share statement, a job post, outreach, a recovery email, an experiment launch, a migration run,
a pitch, a referral intro) becomes ONE item in the approval queue (db.enqueue -> status 'pending' or 'blocked_guardrail'), the same queue
the executor hub (exec_hub) gates its own actions through. Approving a queue item is a person's decision; delivery is a separate,
gated executor action. Reporting exports go through exec_hub.propose (Sheets op) and wait for the owner's tap.

Errors: ValueError (wrong input) -> 400, PermissionError (wrong role / not yours) -> 403, ops_store.NotFound -> 404 in the routes."""
from __future__ import annotations
import datetime as dt, json, re, time
from decimal import Decimal
from . import db, ops_store as S

# ================================================================ shared helpers
def who(u): return S.who(u)
def role(u): return (u or {}).get("role") or ""
def is_owner(u): return role(u) == "owner"

def need_dict(v, name):
    if not isinstance(v, dict): raise ValueError(f"{name} must be an object")
    return v

def need_list(v, name, item=None):
    if not isinstance(v, list): raise ValueError(f"{name} must be a list")
    if item is dict and any(not isinstance(x, dict) for x in v): raise ValueError(f"every item in {name} must be an object")
    return v

def need_str(v, name, maxlen=4000, required=True):
    if v is None or v == "":
        if required: raise ValueError(f"{name} is required")
        return ""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool): raise ValueError(f"{name} must be text")
    s = str(v).strip()
    if required and not s: raise ValueError(f"{name} is required")
    return s[:maxlen]

def opt_num(v, name):
    if v is None or v == "": return None
    if isinstance(v, bool): raise ValueError(f"{name} must be a number")
    try: return float(v)
    except (TypeError, ValueError): raise ValueError(f"{name} must be a number") from None

def profile(u):
    try:
        from . import member_context as _mc
        return _mc.profile(who(u))   # P9 #13: the one profile read
    except Exception:
        return {}

def member_ctx(u, extra=None):
    """The member's saved profile with what they typed for this run on top. Nothing invented: absent stays absent."""
    m = profile(u)
    if extra is not None: m.update(need_dict(extra, "member"))
    m["id"] = who(u)
    return m

def to_approval(u, agent, kind, channel, recipient, subject, body, meta=None):
    """The one outgoing path: an approval-queue draft. Returns the queue status; never delivered here."""
    qid = db.enqueue(None, agent, kind, channel, str(recipient or "")[:200], str(subject or "")[:200], str(body or "")[:20000],
                     {"prospect_facing": False, "ops_route": True, "requested_by": who(u), **(meta or {})}, False)
    if not qid: return {"queue_id": None, "status": "not_queued", "executed": False, "delivered": False, "note": db.NOT_QUEUED}   # c87 E-15
    row = db.q("SELECT id, status FROM queue WHERE id=?", (qid,), one=True) or {}
    db.audit(who(u), "ops_queued_for_approval", f"queue:{qid}", f"{agent}: {kind}")
    return {"queue_id": qid, "status": row.get("status"), "executed": False, "delivered": False,
            "note": "Waiting in the approval queue. Nothing is sent, charged, posted or published until a person approves it; approval is not delivery."}

def _jsonable(o):
    return json.loads(json.dumps(o, default=str))

# ================================================================ Package 16: rev share (owner)
def _terms_kw(b):
    kw = {}
    for k in ("basis", "net_definition", "attributable_revenue", "refund_rule", "regulated_note", "lower_ticket_exception", "currency", "credit_rule"):
        if k in b and b[k] is not None:
            v = need_str(b[k], k, 2000, required=False)
            kw[k] = (v or None) if k in ("net_definition", "lower_ticket_exception") else v
    for k in ("percentage", "retainer"):
        if k in b and b[k] is not None:
            if opt_num(b[k], k) is None: raise ValueError(f"{k} must be a number")
            kw[k] = Decimal(str(b[k]))
    if "attribution_window_days" in b and b["attribution_window_days"] is not None:
        n = opt_num(b["attribution_window_days"], "attribution_window_days"); kw["attribution_window_days"] = int(n)
    if "regulated_sector" in b: kw["regulated_sector"] = bool(b["regulated_sector"])
    for k in ("milestones", "deposit_conditions", "guarantee_conditions", "notes"):
        if k in b and b[k] is not None:
            need_list(b[k], k)
            kw[k] = tuple(b[k])
    if "milestones" in kw and any(not isinstance(m, dict) for m in kw["milestones"]): raise ValueError("every milestone must be an object")
    return kw

def _terms_from(d):
    from . import rev_share as RS
    d = dict(d); d.pop("contract_questions", None); d.pop("teaching_basis", None)
    for k in ("milestones", "deposit_conditions", "guarantee_conditions", "notes"): d[k] = tuple(d.get(k) or ())
    return RS.Terms(**d)

def rs_create(u, b):
    from . import rev_share as RS
    client = need_str(b.get("client"), "client", 200)
    t = RS.new_terms(client, **_terms_kw(b))
    return S.put("rev_share_agreement", u, {"client": client, "versions": [t.to_dict()]}, status=t.status, ref=client)

def rs_list(u): return S.list_("rev_share_agreement", u, scope="team")
def rs_get(u, aid): return S.get(aid, "rev_share_agreement", u, scope="team")

def _rs_current(rec): return _terms_from(rec["data"]["versions"][-1])

def rs_new_version(u, aid, b):
    from . import rev_share as RS
    rec = rs_get(u, aid); cur = _rs_current(rec)
    changes = _terms_kw(need_dict(b.get("changes", b), "changes"))
    if not changes: raise ValueError("send the terms that change (e.g. percentage, retainer, basis, net_definition)")
    new = RS.supersede(cur, **changes)
    v = RS.Versions(cur); v.add(new)
    data = {**rec["data"], "versions": rec["data"]["versions"] + [new.to_dict()]}
    return S.update(rec["id"], "rev_share_agreement", u, data=data, status=new.status, scope="team", event="version_added", detail={"version": new.version})

def rs_approve(u, aid):
    from . import rev_share as RS
    rec = rs_get(u, aid); cur = _rs_current(rec)
    if cur.status == "owner_approved": raise ValueError(f"version {cur.version} is already approved")
    ok = RS.approve(cur, who(u))
    vs = rec["data"]["versions"][:-1] + [ok.to_dict()]
    return S.update(rec["id"], "rev_share_agreement", u, data={**rec["data"], "versions": vs}, status=ok.status, scope="team",
                    event="approved", detail={"version": ok.version, "by": who(u)})

def rs_settle(u, aid, b):
    from . import rev_share as RS
    rec = rs_get(u, aid); cur = _rs_current(rec)
    pd = need_dict(b.get("period_data", b), "period_data")
    for k in ("receipts", "refunds", "payments_received", "deposit_evidence", "guarantee_evidence"):
        if k in pd and pd[k] is not None: need_list(pd[k], k)
    for k in ("receipts", "refunds"):
        if pd.get(k): need_list(pd[k], k, dict)
    for k in ("net_deductions", "milestones_achieved"):
        if k in pd and pd[k] is not None: need_dict(pd[k], k)
    st = RS.settle(cur, pd)
    st["terms_version"] = cur.version; st["terms_status"] = cur.status
    if cur.status != "owner_approved":
        st["warning"] = "These terms are still a draft: this statement is for review only until the owner approves the terms."
    return S.put("rev_share_statement", u, _jsonable(st), status="draft", ref=rec["id"])

def rs_statements(u, aid=None): return S.list_("rev_share_statement", u, scope="team", ref=aid)

def rs_invoice(u, sid):
    """An invoice for an approved-terms statement goes to the approval queue as a draft. Nothing is charged."""
    st = S.get(sid, "rev_share_statement", u, scope="team"); d = st["data"]
    if d.get("terms_status") != "owner_approved": raise ValueError("approve the agreement's current terms before proposing an invoice")
    if d.get("total_due") in (None, "", "None"):
        raise ValueError("the statement has no total due yet (open contract questions or held items): resolve them first")
    if Decimal(str(d["balance_due"] if d.get("balance_due") not in (None, "") else d["total_due"])) <= 0:
        raise ValueError("nothing is due on this statement")
    if st["status"] == "invoice_queued": raise ValueError("an invoice for this statement is already waiting for approval")
    body = (f"Rev-share statement {d.get('period') or ''} for {d.get('client') or ''}: fee {d.get('fee_total')} {d.get('currency')}, "
            f"milestones {d.get('milestones_total')}, paid {d.get('paid')}, balance due {d.get('balance_due')} {d.get('currency')}.\n"
            "Draft invoice for the owner to check. Nothing is charged until a person approves it and sends it through the payments connection.")
    g = to_approval(u, "rev_share", "rev-share invoice (draft)", "invoice (not sent)", d.get("client") or "client",
                    f"[DRAFT] Invoice: {d.get('client')} {d.get('period') or ''}", body, {"statement": st["id"], "money": True})
    S.update(st["id"], "rev_share_statement", u, status="invoice_queued", scope="team", event="invoice_queued", detail=g)
    return g

def rs_audience_fit(b):
    from . import rev_share as RS
    return RS.audience_fit(opt_num(b.get("ticket"), "ticket") or 0, need_str(b.get("audience_relationship"), "audience_relationship", 40),
                           int(opt_num(b.get("case_studies"), "case_studies") or 0), need_str(b.get("offer_quality"), "offer_quality", 40))

# ================================================================ Package 31: reporting (owner/coach)
def _report_client(u, client):
    from . import client_memory
    key = need_str(client, "client", 120)
    if key.startswith("cl_") and (client_memory.get(u, key) or {}).get("id") != key:
        raise S.NotFound("client")
    return key


def rep_add(u, client, b):
    from . import reporting as R
    client = _report_client(u, client)
    ms = need_list(b.get("measurements"), "measurements", dict)
    if not ms: raise ValueError("send at least one measurement")
    out = []
    for m in ms[:500]:
        name = need_str(m.get("name"), "measurement name", 60)
        dims = {k: need_str(m[k], k, 80, required=False) for k in ("person",) if m.get(k) is not None}
        out.append(R.measure(name, m.get("value"), "member_entry", name, m.get("as_of"), entered_by=who(u), **dims))
    rec = S.find("report_measurements", u, client, scope="team")
    if rec:
        data = {"client": client, "measurements": rec["data"]["measurements"] + out}
        return S.update(rec["id"], "report_measurements", u, data=data, scope="team", event="measurements_added", detail={"n": len(out)})
    return S.put("report_measurements", u, {"client": client, "measurements": out}, status="active", ref=client)

def rep_measurements(u, client):
    client = _report_client(u, client)
    rec = S.find("report_measurements", u, client, scope="team")
    if not rec and client.startswith("cl_"):
        return {"data": {"client": client, "measurements": []}, "exists": False}
    if not rec: raise S.NotFound("report_measurements")
    return rec

def rep_report(u, client, tz="UTC", as_of=None, targets=None, expected=None):
    from . import reporting as R
    rec = rep_measurements(u, client)
    if targets is not None: need_dict(targets, "targets")
    if expected is not None: need_list(expected, "expected_people")
    return R.build_report(rec["data"]["client"], rec["data"]["measurements"], as_of or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          tz or "UTC", targets=targets, expected_people=expected, by=who(u))

def rep_export(u, client, b):
    from . import reporting as R
    rep = rep_report(u, client, b.get("tz") or "UTC", b.get("as_of"))
    period = b.get("period") or "month_to_date"
    if period not in rep["periods"]: raise ValueError(f"period must be one of {sorted(rep['periods'])}")
    return R.export(rep, u, period=period)

def rep_eod(u, b):
    from . import reporting as R
    client = need_str(b.get("client"), "client", 120)
    expected = [need_str(p, "expected person", 80) for p in need_list(b.get("expected"), "expected")]
    day = need_str(b.get("day"), "day", 10)
    rec = S.find("report_measurements", u, client, scope="team")
    out = R.eod_completeness(expected, (rec or {}).get("data", {}).get("measurements", []), day, b.get("tz") or "UTC")
    return out

def rep_eod_config(u, b):
    """Owner/coach: who is expected to log an EOD record for a client, checked by the ops worker each day."""
    client = need_str(b.get("client"), "client", 120)
    expected = [need_str(p, "expected person", 80) for p in need_list(b.get("expected"), "expected")]
    tz = need_str(b.get("tz") or "UTC", "tz", 60)
    from . import reporting as R
    R.zone(tz)
    rec = S.find("eod_config", u, client, scope="team")
    data = {"client": client, "expected": expected, "tz": tz}
    if rec: return S.update(rec["id"], "eod_config", u, data=data, status="active", scope="team")
    return S.put("eod_config", u, data, status="active", ref=client)

# ================================================================ Package 32: retention (owner/coach evidence; members read the onboarding sequence)
def ret_record(u, cid, b):
    from . import retention as RT
    ev = need_dict(b.get("evidence", b), "evidence")
    return {"client_id": cid, "stored": RT.record(u, need_str(cid, "client_id", 120), ev, merge=bool(b.get("merge", True)))}

def ret_plan(u, cid):
    from . import retention as RT
    try: return RT.plan(u, need_str(cid, "client_id", 120))
    except ValueError as e:
        if "no such client" in str(e):
            from . import client_memory
            client = client_memory.get(u, cid)
            if client and client["id"] == cid:
                return {"client_id": cid, "has_evidence": False, "empty": True, "message": "No retention information recorded yet."}
            raise S.NotFound("client") from None
        raise

def ret_queue(u, cid):
    from . import retention as RT
    ret_plan(u, cid)
    return RT.queue_drafts(u, cid)

def ret_onboarding():
    from . import retention as RT
    return RT.onboarding_sequence()

# ================================================================ Packages 33/49: hiring pipeline, team plan, capacity (owner)
def hire_role(u, b):
    from . import hiring as H
    role_ = need_str(b.get("role"), "role", 120)
    for k in ("outcomes", "competencies", "non_negotiables"):
        if b.get(k) is not None: need_list(b[k], k)
    sc = H.build_scorecard(role_, mission=b.get("mission"), outcomes=b.get("outcomes"), competencies=b.get("competencies"),
                           non_negotiables=b.get("non_negotiables"), company=need_str(b.get("company") or "[your business]", "company", 120),
                           pay=need_str(b.get("pay"), "pay", 200, required=False) or None)
    return S.put("hiring_role", u, {"scorecard": sc, "applicants": [], "decisions": [], "drafts": []}, status="open", ref=role_)

def hire_list(u): return S.list_("hiring_role", u, scope="team")
def hire_get(u, rid): return S.get(rid, "hiring_role", u, scope="team")

def hire_form(u, rid):
    from . import hiring as H
    sc = hire_get(u, rid)["data"]["scorecard"]
    return {"form": H.application_form(sc), "video_plan": H.hiring_video_plan(sc)}

def hire_job_post(u, rid, b):
    from . import team_ops as TO
    rec = hire_get(u, rid); sc = rec["data"]["scorecard"]
    ch = need_str(b.get("channel"), "channel", 80, required=False) or None
    out = TO.draft_job_post(sc, channel=ch, queue=False)
    if out.get("blocked"): return {**out, "queue": None}
    g = to_approval(u, "hiring", "job post (you post it)", f"{out['channel']['name']} (draft, not posted)", out["channel"]["name"], out["title"], out["text"],
                    {"label": "DRAFT, not posted", "rubric": sc["rubric"], "scorecard": sc["role"], "hiring_role": rec["id"]})
    data = rec["data"]; data["drafts"] = data.get("drafts", []) + [{"kind": "job_post", "queue_id": g["queue_id"], "at": time.time()}]
    S.update(rec["id"], "hiring_role", u, data=data, scope="team", event="job_post_queued", detail=g)
    return {**out, "queue": g}

def hire_apply(u, rid, b):
    from . import hiring as H
    rec = hire_get(u, rid); app = need_dict(b.get("application", b), "application")
    if not (app.get("text") or app.get("application") or any(isinstance(v, str) and v.strip() for k, v in app.items() if k != "name")):
        raise ValueError("the application has no text to assess")
    scored = H.score_applicant(app, rec["data"]["scorecard"])
    scored["id"] = f"ap{len(rec['data']['applicants']) + 1}"
    data = rec["data"]; data["applicants"] = data["applicants"] + [_jsonable(scored)]
    S.update(rec["id"], "hiring_role", u, data=data, scope="team", event="applicant_scored", detail={"applicant": scored["id"], "score": scored.get("score")})
    return scored

def hire_shortlist(u, rid):
    from . import hiring as H
    rec = hire_get(u, rid)
    return H.batch_shortlist(rec["data"]["applicants"], rec["data"]["scorecard"])

def hire_outreach(u, rid, b):
    from . import team_ops as TO
    rec = hire_get(u, rid); cand = need_dict(b.get("candidate"), "candidate")
    need_str(cand.get("name"), "candidate.name", 120)
    d = TO.draft_outreach(cand, rec["data"]["scorecard"], channel=need_str(b.get("channel"), "channel", 80, required=False) or None)
    g = to_approval(u, "hiring", "candidate outreach (you send it)", str(d.get("channel"))[:80], d.get("to"), f"[DRAFT] {rec['data']['scorecard']['title']} role",
                    d["text"], {"hiring_role": rec["id"], "opener": True})
    return {**d, "queue": g}

def hire_decision(u, rid, b):
    from . import team_ops as TO
    rec = hire_get(u, rid)
    ev = b.get("evidence") or []
    need_list(ev, "evidence")
    d = TO.employment_decision(need_str(b.get("person"), "person", 80), need_str(b.get("kind"), "kind", 40), evidence=ev,
                               review=need_dict(b["review"], "review") if b.get("review") is not None else None, scorecard=rec["data"]["scorecard"])
    data = rec["data"]; data["decisions"] = data.get("decisions", []) + [_jsonable(d)]
    S.update(rec["id"], "hiring_role", u, data=data, scope="team", event="decision_drafted", detail={"kind": d.get("decision_kind"), "person": d.get("person")})
    return d

def team_capacity(u, b):
    from . import capacity_model as CM, team_ops as TO
    nums = need_dict(b.get("numbers", b), "numbers")
    if nums.get("team") is not None: need_list(nums["team"], "numbers.team", dict)
    model = CM.build(nums)
    out = {"model": model, "summary": CM.summary(model), "need": TO.hiring_need(nums)}
    S.put("capacity_model", u, _jsonable({"numbers": nums, "summary": out["summary"], "need": out["need"]}), status="proposal")
    return out

def team_plan(u, b):
    from . import team_ops as TO
    nums = need_dict(b.get("numbers", b), "numbers")
    if nums.get("team") is not None: need_list(nums["team"], "numbers.team", dict)
    return TO.team_plan(nums, role=need_str(b.get("role"), "role", 80, required=False) or None)

def team_capacity_history(u): return S.list_("capacity_model", u, scope="team", limit=20)

# ================================================================ Package 53: team cadence (owner/coach)
def cad_build(u, b):
    from . import team_cadence as TC
    m = need_dict(b.get("member", b), "member")
    if m.get("team") is not None: need_list(m["team"], "member.team", dict)
    m = {**m, "member_id": m.get("member_id") or S.tenant_key()}
    out = TC.build(m)
    S.put("team_cadence", u, _jsonable({"input": m, "cadence": out}), status="proposal")
    return out

def cad_latest(u):
    xs = S.list_("team_cadence", u, scope="team", limit=1)
    if not xs: raise S.NotFound("team_cadence")
    return xs[0]

def cad_handoff(u, b):
    from . import team_cadence as TC
    return TC.handoff(need_dict(b.get("task", b), "task"))

def cad_progression(u, b):
    from . import team_cadence as TC
    return TC.progression(need_str(b.get("person"), "person", 80), need_list(b.get("records"), "records", dict), member_id=b.get("member_id"),
                          thresholds=need_dict(b["thresholds"], "thresholds") if b.get("thresholds") is not None else None)

def cad_split(u, b):
    from . import team_cadence as TC
    return TC.split_proposal(need_dict(b.get("workload", b), "workload"))

def cad_missed(u, b):
    from . import team_cadence as TC
    return TC.missed_target_review(need_str(b.get("person"), "person", 80), opt_num(b.get("target"), "target"), opt_num(b.get("actual"), "actual"),
                                   opt_num(b.get("days_observed"), "days_observed"), opt_num(b.get("sales_cycle_days"), "sales_cycle_days"),
                                   provided=need_dict(b["provided"], "provided") if b.get("provided") is not None else None, member_id=b.get("member_id"),
                                   notes=need_str(b.get("notes"), "notes", 2000, required=False) or None)

# ================================================================ Package 58: ecommerce (owner)
def _dec(v, name):
    if v is None or isinstance(v, bool): raise ValueError(f"{name} must be a number")
    try: return Decimal(str(v))
    except Exception: raise ValueError(f"{name} must be a number") from None

def _dtv(v, name):
    if isinstance(v, (int, float)) and not isinstance(v, bool): return dt.datetime.fromtimestamp(float(v), dt.timezone.utc)
    s = need_str(v, name, 40)
    try: d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError: raise ValueError(f"{name} must be an ISO date-time") from None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)

def manifest_from_dict(d, tenant):
    """A catalogue manifest from JSON. Scope ids come from the workspace, never from the body's tenant_id."""
    from . import ecommerce as E
    d = need_dict(d, "manifest")
    prods = []
    for p in need_list(d.get("products"), "products", dict):
        vs = tuple(E.Variant(variant_id=need_str(v.get("variant_id"), "variant_id", 120), price=_dec(v.get("price"), "price"),
                             currency=need_str(v.get("currency"), "currency", 8), availability=v.get("availability") or "unknown",
                             stock_qty=None if v.get("stock_qty") is None else int(opt_num(v.get("stock_qty"), "stock_qty")),
                             sku=need_str(v.get("sku"), "sku", 80, required=False), title=need_str(v.get("title"), "title", 120, required=False))
                   for v in need_list(p.get("variants"), "variants", dict))
        imgs = tuple(E.ImageRef(url=need_str(i.get("url"), "image url", 500), license=need_str(i.get("license"), "image license", 200),
                                alt=need_str(i.get("alt"), "alt", 200, required=False), source=i.get("source") or "store")
                     for i in need_list(p.get("images") or [], "images", dict))
        unbox = p.get("unboxing_video")
        prods.append(E.Product(product_id=need_str(p.get("product_id"), "product_id", 120), title=need_str(p.get("title"), "title", 200), variants=vs,
                               images=imgs, category=need_str(p.get("category"), "category", 80, required=False), url=need_str(p.get("url"), "url", 500, required=False),
                               complements=tuple(str(x) for x in need_list(p.get("complements") or [], "complements")),
                               unboxing_video=E.ImageRef(url=need_str(unbox.get("url"), "unboxing url", 500), license=need_str(unbox.get("license"), "unboxing license", 200))
                               if isinstance(unbox, dict) else None))
    t = need_dict(d.get("terms") or {}, "terms")
    sd = t.get("shipping_days")
    terms = E.Terms(shipping=need_str(t.get("shipping"), "shipping", 300, required=False),
                    shipping_days=tuple(int(opt_num(x, "shipping_days")) for x in need_list(sd, "shipping_days")) if sd is not None else None,
                    free_shipping_threshold=_dec(t["free_shipping_threshold"], "free_shipping_threshold") if t.get("free_shipping_threshold") is not None else None,
                    tax=need_str(t.get("tax"), "tax", 300, required=False), returns=need_str(t.get("returns"), "returns", 300, required=False),
                    extra_charges=tuple(str(x) for x in need_list(t.get("extra_charges") or [], "extra_charges")),
                    support_email=need_str(t.get("support_email"), "support_email", 200, required=False),
                    support_phone=need_str(t.get("support_phone"), "support_phone", 60, required=False),
                    address=need_str(t.get("address"), "address", 300, required=False),
                    faq=tuple((str(q[0]), str(q[1])) for q in need_list(t.get("faq") or [], "faq") if isinstance(q, (list, tuple)) and len(q) == 2))
    offers = tuple(E.Offer(code=need_str(o.get("code"), "offer code", 60), percent_off=int(o["percent_off"]) if o.get("percent_off") is not None else None,
                           amount_off=_dec(o["amount_off"], "amount_off") if o.get("amount_off") is not None else None, currency=str(o.get("currency") or ""),
                           expires_at=_dtv(o["expires_at"], "expires_at") if o.get("expires_at") else None)
                   for o in need_list(d.get("offers") or [], "offers", dict))
    rv = d.get("reviews")
    reviews = E.ReviewSource(provider=need_str(rv.get("provider"), "reviews.provider", 80), average=_dec(rv.get("average"), "reviews.average"),
                             count=int(opt_num(rv.get("count"), "reviews.count") or 0)) if isinstance(rv, dict) else None
    acc = need_dict(d.get("acceptance") or {}, "acceptance")
    acceptance = E.AcceptanceData(**{k: (None if acc.get(k) is None else bool(acc[k])) for k in E.AcceptanceData.__dataclass_fields__ if k in acc})
    return E.CatalogManifest(tenant_id=tenant, account_id=need_str(d.get("account_id") or "default", "account_id", 80),
                             store_id=need_str(d.get("store_id") or "main", "store_id", 80), catalog_id=need_str(d.get("catalog_id"), "catalog_id", 120),
                             provider=need_str(d.get("provider"), "provider", 40), products=tuple(prods), terms=terms, offers=offers, reviews=reviews,
                             acceptance=acceptance, version=int(opt_num(d.get("version"), "version") or 1), demo=bool(d.get("demo")), label=str(d.get("label") or ""))

def _ec_key(u):
    """The workspace's event-signing key (internal; never returned by a route). Created once per workspace."""
    import secrets
    rec = S.find("ecommerce_key", u, "signing", scope="team")
    if rec: return rec["data"]["key"]
    return S.put("ecommerce_key", u, {"key": secrets.token_hex(24)}, status="internal", ref="signing")["data"]["key"]

def ec_put_catalogue(u, b):
    from . import ecommerce as E
    raw = {"demo": True} if b.get("demo") else need_dict(b.get("manifest"), "manifest")
    m = E.demo_manifest(tenant_id=S.tenant_key(), store_id="main") if raw.get("demo") and not raw.get("products") else manifest_from_dict(raw, S.tenant_key())
    store = m.store_id
    rec = S.find("ecommerce_catalogue", u, store, scope="team")
    data = {"manifest": _jsonable(raw if not (raw.get("demo") and not raw.get("products")) else {"demo": True}), "summary": _jsonable(m.summary()),
            "events": (rec or {}).get("data", {}).get("events", []) if rec and rec["data"].get("summary", {}).get("catalog_hash") == m.catalog_hash() else []}
    if rec: return S.update(rec["id"], "ecommerce_catalogue", u, data=data, status=m.provider_status, scope="team", event="catalogue_replaced")
    return S.put("ecommerce_catalogue", u, data, status=m.provider_status, ref=store)

def _ec_load(u, store="main"):
    from . import ecommerce as E
    rec = S.find("ecommerce_catalogue", u, store, scope="team")
    if not rec: raise S.NotFound("ecommerce_catalogue")
    raw = rec["data"]["manifest"]
    m = E.demo_manifest(tenant_id=S.tenant_key(), store_id="main") if raw.get("demo") and not raw.get("products") else manifest_from_dict(raw, S.tenant_key())
    key = _ec_key(u); led = E.EventLedger(m, key)
    for e in rec["data"].get("events", []):
        led.ingest(E.bind_event(m, key, **{**e, "price": Decimal(e["price"]), "at": _dtv(e["at"], "at")}))
    return rec, m, led, key

def ec_catalogue(u, store="main"):
    from . import ecommerce as E
    rec, m, led, _ = _ec_load(u, store)
    return {"id": rec["id"], "summary": m.summary(), "checkout_clarity": E.checkout_clarity(m), "events": len(led.events)}

def ec_copy_check(u, b):
    from . import ecommerce as E
    _, m, _, _ = _ec_load(u, b.get("store_id") or "main")
    pid = b.get("product_id"); p = m.product(str(pid)) if pid else None
    if pid and not p: raise ValueError("no such product in the catalogue")
    return E.validate_copy(need_str(b.get("text"), "text", 20000), m, p)

def ec_event(u, b):
    from . import ecommerce as E
    rec, m, led, key = _ec_load(u, b.get("store_id") or "main")
    e = {"event_id": need_str(b.get("event_id"), "event_id", 120), "kind": need_str(b.get("kind"), "kind", 20), "member_id": need_str(b.get("member_id"), "member_id", 120),
         "product_id": need_str(b.get("product_id"), "product_id", 120), "variant_id": need_str(b.get("variant_id"), "variant_id", 120),
         "price": str(_dec(b.get("price"), "price")), "currency": need_str(b.get("currency"), "currency", 8), "at": _dtv(b.get("at"), "at").isoformat(),
         "payment_state": b.get("payment_state") or "not_applicable", "payment_ref": str(b.get("payment_ref") or ""), "order_ref": str(b.get("order_ref") or "")}
    ev = E.bind_event(m, key, **{**e, "price": Decimal(e["price"]), "at": _dtv(e["at"], "at")})
    res = led.ingest(ev)
    if res["accepted"]:
        data = rec["data"]; data["events"] = data.get("events", []) + [e]
        S.update(rec["id"], "ecommerce_catalogue", u, data=data, scope="team", event="store_event", detail={"event_id": e["event_id"], "kind": e["kind"]})
    return res

def ec_propose(u, b):
    from . import ecommerce as E
    rec, m, led, key = _ec_load(u, b.get("store_id") or "main")
    kind = need_str(b.get("kind"), "kind", 20)
    consent = need_dict(b.get("consent") or {}, "consent")
    ms = E.MemberState(member_id=need_str(b.get("member_id"), "member_id", 120), consent={k: bool(v) for k, v in consent.items()},
                       cancelled=bool(b.get("cancelled")), exclusions=tuple(str(x) for x in need_list(b.get("exclusions") or [], "exclusions")))
    ch = need_str(b.get("channel"), "channel", 20)
    now = _dtv(b["now"], "now") if b.get("now") else None
    if kind == "complementary": out = E.complementary_proposal(m, led, ms, ch, key, now=now)
    elif kind in ("recovery", "product_ad"): out = E.recovery_proposal(m, led, ms, ch, key, now=now, kind=kind)
    else: raise ValueError("kind must be recovery, product_ad or complementary")
    if not out.get("proposal"): return out
    p = _jsonable(out["proposal"])
    dup = next((r for r in S.list_("ecommerce_proposal", u, scope="team", ref=p["idempotency_key"], limit=1)), None)
    if dup: return {**out, "proposal": dup["data"], "id": dup["id"], "duplicate": True}
    r = S.put("ecommerce_proposal", u, p, status="draft", ref=p["idempotency_key"])
    return {**out, "proposal": p, "id": r["id"], "duplicate": False}

def ec_proposals(u): return S.list_("ecommerce_proposal", u, scope="team")

def ec_submit(u, pid):
    rec = S.get(pid, "ecommerce_proposal", u, scope="team"); p = rec["data"]
    if rec["status"] != "draft": raise ValueError(f"proposal is {rec['status']}")
    steps = p.get("steps") or []
    body = "\n\n".join(f"Step {i + 1} ({s.get('channel') or p.get('channel')}): {s.get('intent') or json.dumps(s, default=str)[:600]} (after: {s.get('after')})" for i, s in enumerate(steps))
    g = to_approval(u, "ecommerce", f"ecommerce {p.get('kind')} (draft)", p.get("channel"), f"customer:{p.get('member_id')}",
                    f"[DRAFT] {p.get('kind')} for {p['product']['title']}", body or json.dumps(p["product"]), {"ecommerce_proposal": rec["id"], "idempotency_key": p["idempotency_key"]})
    S.update(rec["id"], "ecommerce_proposal", u, status="queued_for_approval", scope="team", event="queued", detail=g)
    return g

# ================================================================ Package 57: experiments (owner)
def xp_create(u, b):
    from . import experiments as EX
    for k in ("control", "audience", "allocation", "metric", "limits"): need_dict(b.get(k), k)
    need_list(b.get("variants"), "variants", dict)
    lim = dict(b["limits"])
    if lim.get("approved"): lim["approved_by"] = who(u)        # the approver is the signed-in owner, never a typed name
    p = EX.plan(tenant=S.tenant_key(), account=need_str(b.get("account") or "default", "account", 80), member=who(u),
                hypothesis=need_str(b.get("hypothesis"), "hypothesis", 500), factor=need_str(b.get("factor"), "factor", 40), control=b["control"],
                variants=b["variants"], audience=b["audience"], allocation=b["allocation"], metric=b["metric"], limits=lim,
                design=b.get("design") or "separate_ad_sets", provider_evidence=b.get("provider_evidence"), multivariate=bool(b.get("multivariate")))
    return S.put("experiment", u, p, status=p["status"], ref=p["id"])

def xp_list(u): return S.list_("experiment", u, scope="team")
def xp_get(u, xid): return S.get(xid, "experiment", u, scope="team")

def xp_evaluate(u, xid, b):
    from . import experiments as EX
    rec = xp_get(u, xid); obs = need_dict(b.get("observations", b), "observations")
    need_dict(obs.get("arms"), "observations.arms")
    obs = {**obs, "tenant": rec["data"]["tenant"], "account": obs.get("account") or rec["data"]["account"]}
    r = EX.evaluate(rec["data"], obs, now=opt_num(b.get("now"), "now"))
    data = {**rec["data"], "evaluations": rec["data"].get("evaluations", []) + [{"at": time.time(), "verdict": r.get("verdict")}]}
    S.update(rec["id"], "experiment", u, data=data, scope="team", event="evaluated", detail={"verdict": r.get("verdict")})
    return r

def xp_cancel(u, xid, b):
    from . import experiments as EX
    rec = xp_get(u, xid)
    p = EX.cancel(rec["data"], who(u), need_str(b.get("reason"), "reason", 200, required=False))
    return S.update(rec["id"], "experiment", u, data=p, status="cancelled", scope="team", event="cancelled")

def xp_propose(u, xid, b):
    from . import experiments as EX
    rec = xp_get(u, xid)
    adapter = need_str(b.get("adapter") or "meta_ads", "adapter", 40)
    if adapter not in ("meta_ads", "tiktok_ads", "google_ads"): raise ValueError("adapter must be meta_ads, tiktok_ads or google_ads")
    prop = EX.publish_proposal(rec["data"], adapter, payload=need_dict(b.get("payload") or {}, "payload"), now=opt_num(b.get("now"), "now"))
    g = to_approval(u, "experiments", "experiment launch (draft)", adapter, rec["data"]["account"], f"[DRAFT] Experiment {rec['data']['id']}: {rec['data']['factor']}",
                    json.dumps(prop, default=str, indent=1)[:15000], {"experiment": rec["id"], "money": True, "max_spend": prop["limits"].get("max_spend")})
    S.update(rec["id"], "experiment", u, scope="team", event="launch_queued", detail=g)
    return {"proposal": prop, "queue": g}

# ================================================================ Package 15: lifecycle (owner/coach plans; owner enrols)
def lc_plan(u, b):
    from . import lifecycle as LC
    contact = need_dict(b.get("contact"), "contact")
    if not (contact.get("email") or contact.get("phone")): raise ValueError("contact needs an email or phone")
    member = member_ctx(u, b.get("member"))
    planned = LC.plan(member, contact, kind=b.get("kind"), channel=b.get("channel") or "email")
    return S.put("lifecycle_plan", u, _jsonable({"contact": contact, "member": member, "planned": planned}), status="draft",
                 ref=str(contact.get("email") or contact.get("phone")).lower())

def lc_list(u): return S.list_("lifecycle_plan", u, scope="team")

def lc_enroll(u, pid):
    from . import lifecycle as LC
    rec = S.get(pid, "lifecycle_plan", u, scope="team")
    if rec["status"] != "draft": raise ValueError(f"plan is {rec['status']}")
    d = rec["data"]
    e = LC.enroll(d["member"], d["contact"], d["planned"], who(u), member_id=S.tenant_key())
    S.update(rec["id"], "lifecycle_plan", u, data={**d, "enrolment": e}, status="enrolled", scope="team", event="enrolled", detail={"seq_id": e["seq_id"]})
    return {**e, "note": "Steps are scheduled. Each one becomes an approval-queue draft when it falls due (ops worker / lifecycle tick); nothing is sent here."}

def _lc_seq_owned(u, seq_id, statuses=("enrolled",)):
    """A sequence id is only addressable through this workspace's plans in these states."""
    for st in statuses:
        for r in S.list_("lifecycle_plan", u, scope="team", status=st, limit=500):
            if str((r["data"].get("enrolment") or {}).get("seq_id")) == str(seq_id): return r
    raise S.NotFound("lifecycle_sequence")

def lc_cancel(u, seq_id, b):
    from . import lifecycle as LC
    rec = _lc_seq_owned(u, seq_id)
    n = LC.cancel(int(seq_id), why=need_str(b.get("why") or "cancelled by owner", "why", 200), by=who(u))
    S.update(rec["id"], "lifecycle_plan", u, status="cancelled", scope="team", event="cancelled", detail={"steps_cancelled": n})
    return {"cancelled_steps": n}

def lc_steps(u, seq_id):
    from . import lifecycle as LC
    _lc_seq_owned(u, seq_id, ("enrolled", "cancelled"))   # what was stopped, and why, stays readable after a cancel
    return LC.steps(int(seq_id))

def lc_prefs_get(u, recipient):
    from . import lifecycle as LC
    return LC.preferences(need_str(recipient, "recipient", 200).lower())

def lc_prefs_put(u, recipient, b):
    from . import lifecycle as LC
    ch = b.get("channels"); tp = b.get("topics")
    if ch is not None: need_list(ch, "channels")
    if tp is not None: need_list(tp, "topics")
    return LC.update_preferences(need_str(recipient, "recipient", 200).lower(), frequency=b.get("frequency"), channels=ch, topics=tp,
                                 timezone=b.get("timezone"), source=f"owner on behalf of recipient ({who(u)})")

# ================================================================ Package 52: lead magnets (each member's own)
def lm_ladder(u, b=None):
    from . import lead_magnet as LM
    return LM.ladder(member_ctx(u, (b or {}).get("member")))

def lm_register(u, b):
    from . import lead_magnet as LM
    return LM.register_asset(who(u), need_str(b.get("magnet"), "magnet", 80), need_str(b.get("title"), "title", 200), need_str(b.get("tier"), "tier", 40),
                             need_str(b.get("location"), "location", 500), keyword=need_str(b.get("keyword"), "keyword", 40, required=False) or None,
                             kind=need_str(b.get("kind") or "file", "kind", 20))

def lm_state(u, magnet):
    from . import lead_magnet as LM
    return {"asset": LM.asset(who(u), magnet), "state": LM.magnet_state(who(u), magnet)}

def lm_capture(u, magnet, b):
    from . import lead_magnet as LM
    consent = b.get("consent")
    if consent is not None: need_dict(consent, "consent")
    return LM.capture(who(u), need_str(magnet, "magnet", 80), need_str(b.get("recipient"), "recipient", 200), need_str(b.get("source"), "source", 80),
                      channel=b.get("channel") or "email", consent=consent, event_id=b.get("event_id"), comment=b.get("comment"), commenter=b.get("commenter"))

def _lm_cap_owned(u, cid):
    from . import lead_magnet as LM
    LM._init()
    c = db.q("SELECT * FROM lm_captures WHERE id=?", (int(cid),), one=True)
    if not c or c["member"] != LM._rl(who(u)): raise S.NotFound("capture")
    return c

def lm_approve_path(u, magnet, b):
    from . import lead_magnet as LM
    return LM.approve_path(who(u), need_str(magnet, "magnet", 80), need_str(b.get("channel") or "email", "channel", 20), who(u))

def lm_fulfil(u, cid, b):
    from . import lead_magnet as LM
    _lm_cap_owned(u, cid)
    # the delivery capability is read from the workspace's own channel readback (lifecycle.capability), never from the request body
    return LM.fulfil(int(cid), member=member_ctx(u))

def lm_status(u, cid):
    from . import lead_magnet as LM
    _lm_cap_owned(u, cid)
    return LM.status(int(cid))

def lm_withdraw(u, b):
    from . import lead_magnet as LM
    return LM.withdraw(who(u), need_str(b.get("recipient"), "recipient", 200), channel=b.get("channel") or "all", by=who(u))

def lm_weekly(u, b=None):
    from . import lead_magnet as LM
    return LM.weekly_plan(member_ctx(u, (b or {}).get("member")), emails_per_week=int(opt_num((b or {}).get("emails_per_week"), "emails_per_week") or 5))

# ================================================================ Package 50: profile funnel (each member's own)
def pf_align(u, b=None):
    from . import profile_funnel as PF
    m = member_ctx(u, (b or {}).get("member"))
    return {"align": PF.align(m), "positioning": PF.positioning_statement(m), "content_plan": PF.content_plan(m)}

def pf_authority(u, b):
    from . import profile_funnel as PF
    return PF.authority_check(member_ctx(u, b.get("member")), need_str(b.get("text"), "text", 20000))

def pf_observe(u, b):
    from . import profile_funnel as PF
    return PF.record_observation(who(u), need_str(b.get("competitor"), "competitor", 120), need_str(b.get("change"), "change", 500), need_str(b.get("url"), "url", 500),
                                 need_str(b.get("observed_at"), "observed_at", 40), need_str(b.get("source_text"), "source_text", 5000), need_str(b.get("quote"), "quote", 1000),
                                 supplied_by="member")

def pf_observations(u):
    from . import profile_funnel as PF
    return PF.observations(who(u))

def pf_copy_check(u, b):
    from . import profile_funnel as PF
    return PF.copy_check(who(u), need_str(b.get("draft"), "draft", 20000))

def pf_engagement(u, b):
    from . import profile_funnel as PF
    m = member_ctx(u, b.get("member")); eng = need_dict(b.get("engagement"), "engagement")
    out = {"next_step": PF.engagement_next_step(m, eng)}
    out["qualification"] = PF.qualification_gate(m, eng, permission=b.get("permission"), approved_by=who(u) if b.get("approve") else None)
    return out

# ================================================================ Package 55: local SEO (each member's own drafts)
def seo_plan(u, b):
    from . import local_seo as L
    facts = need_dict(b.get("facts"), "facts")
    pairs = need_list(b.get("pairs"), "pairs")
    if not pairs or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in pairs): raise ValueError("pairs must be [[location, service], ...]")
    gate = bool(b.get("gate"))
    if gate and not is_owner(u): raise PermissionError("Only the workspace owner can record the publishing approval (gate)")
    ex = b.get("existing_pages")
    if ex is not None: need_dict(ex, "existing_pages")
    return L.plan(u, facts, [tuple(p) for p in pairs], existing_pages=ex, domain=need_str(b.get("domain"), "domain", 200, required=False), gate=gate, save=True)

def seo_list(u):
    from . import local_seo as L
    return L.mine(u)

def seo_get(u, mid):
    from . import local_seo as L
    try: return L.get(need_str(mid, "id", 40), u)
    except L.LocalSeoError: raise S.NotFound("local_seo") from None   # another member's or another workspace's plan: not found

# ================================================================ migration (owner)
def mig_create(u, b):
    from . import migration as M
    if b.get("demo"): p = M.demo_plan(tenant_id=S.tenant_key())
    else:
        kw = {k: b[k] for k in ("field_map", "stage_map", "tag_map", "asset_map", "form_rules", "calendar", "tracking", "links", "privacy", "currency", "secret_refs", "reviews")
              if b.get(k) is not None}
        p = M.new_plan(S.tenant_key(), need_str(b.get("source_platform"), "source_platform", 40), need_str(b.get("source_account_id"), "source_account_id", 120),
                       need_str(b.get("dest_location_id"), "dest_location_id", 120), dest_platform=b.get("dest_platform") or "ghl",
                       licence_ref=need_str(b.get("licence_ref"), "licence_ref", 120, required=False), **kw)
    probs = M.validate_plan(p)
    return S.put("migration_plan", u, {"plan": p, "problems": probs, "dry_runs": [], "approval": None}, status="draft" if not probs else "invalid", ref=p.get("plan_id"))

def mig_list(u): return S.list_("migration_plan", u, scope="team")
def mig_get(u, mid): return S.get(mid, "migration_plan", u, scope="team")

def _mig_snap(b, key="snapshot"):
    from . import migration as M
    if b.get("demo_snapshot"): return M.demo_snapshot(tenant_id=S.tenant_key(), source_account_id=b.get("source_account_id") or "hs_DEMO_account")
    return need_dict(b.get(key), key)

def mig_dry_run(u, mid, b):
    from . import migration as M
    rec = mig_get(u, mid)
    if b.get("source") == "hubspot_live":   # a GET-only read of the connected account the plan names; refused while the owner's box switch is off
        from .adapters import hubspot_live
        bind = rec["data"]["plan"]["binding"]
        snap = hubspot_live.export(bind["tenant_id"], bind["source_account_id"])
    else: snap = _mig_snap(b)
    tgt = need_dict(b["target_snapshot"], "target_snapshot") if b.get("target_snapshot") is not None else None
    rep = M.dry_run(rec["data"]["plan"], snap, target_snapshot=tgt)
    data = {**rec["data"], "dry_runs": rec["data"]["dry_runs"][-4:] + [_jsonable(rep)], "snapshot": snap}
    S.update(rec["id"], "migration_plan", u, data=data, status="dry_run_ok" if rep.get("ok") else "dry_run_failed", scope="team", event="dry_run",
             detail={"ok": rep.get("ok"), "counts": rep.get("counts")})
    return rep

def mig_approve(u, mid, b):
    from . import migration as M
    rec = mig_get(u, mid)
    if not rec["data"]["dry_runs"]: raise ValueError("run a dry run first")
    a = M.approval_record(rec["data"]["plan"], rec["data"]["dry_runs"][-1], approved_by=who(u), role=role(u),
                          builder_clearance=bool(b.get("builder_clearance")), authority=need_str(b.get("authority"), "authority", 200),
                          backup_verified=bool(b.get("backup_verified")), rollback_acknowledged=bool(b.get("rollback_acknowledged")))
    S.update(rec["id"], "migration_plan", u, data={**rec["data"], "approval": a}, status="approved", scope="team", event="approved", detail={"approval": a["approval_id"]})
    return a

def mig_apply(u, mid):
    """The ordered action list for the Builder's executor goes to the approval queue. Nothing touches the destination here."""
    from . import migration as M
    rec = mig_get(u, mid); d = rec["data"]
    if not d.get("snapshot"): raise ValueError("run a dry run first")
    out = M.apply(d["plan"], d["snapshot"], d.get("approval"))
    if out.get("refused") or not out.get("actions"):
        return {**out, "queue": None}
    g = to_approval(u, "migration", "migration action list (Builder executes)", d["plan"]["binding"].get("dest_platform") or "ghl",
                    d["plan"]["binding"]["dest_location_id"], f"[DRAFT] Migration {d['plan'].get('plan_id')}: {len(out['actions'])} actions",
                    json.dumps(out["actions"][:200], default=str, indent=1)[:15000], {"migration_plan": rec["id"], "builder_owned": True})
    S.update(rec["id"], "migration_plan", u, status="queued_for_builder", scope="team", event="apply_queued", detail=g)
    return {**{k: v for k, v in out.items() if k != "actions"}, "actions": len(out["actions"]), "queue": g}

# ================================================================ Package 09: referrals (each member's own)
def ref_summary(u):
    from . import referrals as RF
    return {"summary": RF.summary(u), "contacts": RF.contacts(u), "terms": RF.terms(u)}

def ref_add(u, b):
    from . import referrals as RF
    if b.get("via_id") is not None:
        return RF.add_second_degree(u, need_str(b.get("name"), "name", 120), int(opt_num(b.get("via_id"), "via_id")), need_str(b.get("link_evidence"), "link_evidence", 500),
                                    company=need_str(b.get("company"), "company", 120, required=False))
    return RF.add_contact(u, need_str(b.get("name"), "name", 120), need_str(b.get("how_known"), "how_known", 300),
                          company=need_str(b.get("company"), "company", 120, required=False), channel=need_str(b.get("channel"), "channel", 40, required=False))

def ref_map(u, b):
    from . import referrals as RF
    return RF.map_from_text(u, need_str(b.get("text"), "text", 20000))

def ref_terms(u, b):
    from . import referrals as RF
    kw = {}
    if b.get("pct") is not None: kw["pct"] = opt_num(b["pct"], "pct")
    for k in ("earned_on", "pay_timing"):
        if b.get(k) is not None: kw[k] = need_str(b[k], k, 200)
    return RF.set_terms(u, **kw)

def _ref_owned(u, cid):
    from . import referrals as RF
    c = RF.get(int(cid))
    if not c or c["owner"] != RF._owner(u): raise S.NotFound("referral_contact")
    return c

def ref_agreed(u, cid, b):
    from . import referrals as RF
    _ref_owned(u, cid)
    return RF.agree_terms(u, int(cid), need_str(b.get("written_record"), "written_record", 500))

def ref_intro(u, cid):
    from . import referrals as RF
    _ref_owned(u, cid)
    row = RF.draft_intro(u, int(cid))   # the module itself puts the draft in the approval queue (db.enqueue); nothing is sent
    return {"queue": {"queue_id": row["id"], "status": row["status"], "executed": False, "delivered": False},
            "draft": {"recipient": row["recipient"], "channel": row["channel"], "subject": row["subject"], "body": row["body"], "kind": row["kind"]}}

def ref_advance(u, cid, b):
    from . import referrals as RF
    _ref_owned(u, cid)
    return RF.advance(u, int(cid), need_str(b.get("to"), "to", 40), need_str(b.get("evidence"), "evidence", 500),
                      amount=opt_num(b.get("amount"), "amount"))

# ================================================================ Package 36: content engine (each member's own)
def ce_register(u, b):
    from . import content_engine as CE
    return CE.register_asset(u, need_str(b.get("kind"), "kind", 40), need_str(b.get("title"), "title", 200), need_str(b.get("ref"), "ref", 500),
                             rights=b.get("rights") or "owned", rights_evidence=need_str(b.get("rights_evidence"), "rights_evidence", 500, required=False),
                             duration_s=opt_num(b.get("duration_s"), "duration_s"))

def ce_revoke(u, b):
    from . import content_engine as CE
    return CE.revoke_asset(u, need_str(b.get("id"), "id", 60), need_str(b.get("reason"), "reason", 200))

def ce_assets(u):
    from . import content_engine as CE
    return CE.owned_assets(u)

def ce_calendar(u, b):
    from . import content_engine as CE
    nets = b.get("networks") or ["instagram"]
    need_list(nets, "networks")
    res = b.get("resources")
    if res is not None and not isinstance(res, (dict, str)): raise ValueError("resources must be an object or text")
    if isinstance(res, str): res = CE.resources_from_text(res, profile(u))
    cal = CE.build_calendar(u, member_ctx(u, b.get("member")), days=int(opt_num(b.get("days"), "days") or 14), networks=tuple(str(n) for n in nets),
                            resources=res, queue=bool(b.get("queue", True)))
    S.put("content_calendar", u, _jsonable({"calendar": cal["calendar"], "items": len(cal["items"]), "blocked": len(cal["blocked"]), "queued": cal["queued"],
                                            "rows": cal["rows"]}), status="drafted", ref=cal["calendar"])
    cal["markdown"] = CE.calendar_markdown(cal)
    return cal

def ce_calendars(u): return S.list_("content_calendar", u)

# ================================================================ Package 60: practice plan (strictly the member's own)
def pp_build(u, b):
    from . import practice_plan as PP
    for k in ("goals",):
        if b.get(k) is not None: need_list(b[k], k)
    for k in ("consent", "accessibility", "profile"):
        if b.get(k) is not None: need_dict(b[k], k)
    plan = PP.build(who(u), profile=b.get("profile") or profile(u), goals=b.get("goals"), consent=b.get("consent"), chosen=b.get("chosen"),
                    accessibility=b.get("accessibility"), minutes=int(opt_num(b.get("minutes"), "minutes") or 20),
                    sessions_week=int(opt_num(b.get("sessions_week"), "sessions_week") or 2))
    prev = S.find("practice_plan", u, who(u))
    if prev: return S.update(prev["id"], "practice_plan", u, data=_jsonable(plan), status=plan["status"], event="rebuilt")
    return S.put("practice_plan", u, _jsonable(plan), status=plan["status"], ref=who(u))

def _pp(u):
    rec = S.find("practice_plan", u, who(u))
    if not rec: raise S.NotFound("practice_plan")
    return rec

def pp_get(u):
    from . import practice_plan as PP
    rec = _pp(u)
    return {**S.public(rec), "view": PP.member_view(rec["data"]), "summary": PP.summary(rec["data"])}

def pp_act(u, action, b):
    from . import practice_plan as PP
    rec = _pp(u); plan = rec["data"]; me = who(u)
    if action == "check-in":
        rep = b.get("report"); r = PP.check_in(plan, me, report=need_dict(rep, "report") if rep is not None else None)
    elif action == "pause": r = PP.pause(plan, me, until=b.get("until"))
    elif action == "resume": r = PP.resume(plan, me)
    elif action == "opt-out": r = PP.opt_out(plan, me, reason=b.get("reason"))
    elif action == "evidence": r = PP.add_evidence(plan, me, need_dict(b.get("item"), "item"))
    else: raise S.NotFound("action")
    S.update(rec["id"], "practice_plan", u, data=_jsonable(plan), status=plan["status"], event=action, detail={"accepted": r.get("accepted")})
    return {**r, "summary": PP.summary(plan)}

# ================================================================ Package 54: cohort economics (owner/coach)
def coh_readiness(u, b):
    from . import cohort_economics as CE
    if b.get("cohort") is not None:
        c = need_dict(b["cohort"], "cohort")
        try: m = CE.CohortModel(**c)
        except TypeError as e: raise ValueError(f"cohort has an unknown or missing field: {e}") from None
    else:
        m = CE.from_ads_input(need_dict(b.get("ads"), "ads"), need_dict(b["econ"], "econ") if b.get("econ") is not None else None)
    return {"metrics": CE.cohort_metrics(m), "readiness": CE.scale_readiness(m, ratio=opt_num(b.get("ratio"), "ratio"))}

def coh_min_roas(u, b):
    from . import cohort_economics as CE
    return CE.minimum_roas(opt_num(b.get("expenses"), "expenses"), opt_num(b.get("ad_spend"), "ad_spend"), opt_num(b.get("target_margin"), "target_margin"))

# ================================================================ Packages 04/05: positioning (member's own)
def pos_cpo(u, b):
    from . import positioning as PO
    facts = PO.member_facts(who(u), extra=need_dict(b.get("member") or {}, "member"))
    res = b.get("research")
    if res is not None: need_list(res, "research")
    cpo = PO.cpo_profile(facts, research=res)
    out = {"cpo": cpo, "offer": PO.offer_draft(facts, cpo), "hooks": PO.hooks(cpo)}
    S.put("positioning", u, _jsonable(out), status="draft")
    return out

def pos_usp(u, b):
    from . import positioning as PO
    pk = b.get("price_known")
    return PO.validate_vsl_usp(need_str(b.get("text"), "text", 20000), price_known=None if pk is None else bool(pk))

def pos_save(u, b):
    """P9 #9: the member accepts a positioning output -> 'Save to my profile' writes niche, mechanism and messaging, with provenance,
    so the builders (ads, webinars, outreach) use it. Only known facts are written; unknowns stay unknown."""
    from . import positioning as PO, workers
    rid = str((b or {}).get("id") or "")
    rec = S.get(rid, "positioning", u) if rid else (S.list_("positioning", u, limit=1) or [None])[0]
    if not rec: raise S.NotFound("positioning")
    d = rec.get("data") or {}; cpo = d.get("cpo") or {}; off = d.get("offer") or {}
    vals = {"niche": cpo.get("niche"), "mechanism": off.get("mechanism"), "messaging": off.get("one_line")}
    out = {k: PO.val(v) for k, v in vals.items() if isinstance(v, dict) and not PO.is_unknown(v) and str(PO.val(v) or "").strip()}
    out = {k: v for k, v in out.items() if "[" not in str(v)}   # a one-liner with a bracketed gap is not saved as the member's message
    if not out: return {"saved": {}, "note": "Nothing known to save yet. Fill the gaps first."}
    src = f"positioning:{rec.get('id')}"
    workers.put_profile(who(u), {**out, "_provenance": {k: src for k in out}}, who(u))
    return {"saved": out, "provenance": src, "note": "Saved to your profile. Edit it any time on Profile."}

def pos_latest(u):
    xs = S.list_("positioning", u, limit=1)
    if not xs: raise S.NotFound("positioning")
    return xs[0]

# ================================================================ Package 21: creative brief (member's own)
def cb_brief(u, b):
    from . import creative_brief as CB
    for k in ("testimonials", "buying_reasons", "competitors"):
        if b.get(k) is not None: need_list(b[k], k)
    from . import member_context as _mc   # P9 #13: built from the member-context contract (optionally for one of their clients)
    cx = _mc.get(who(u), "creative_brief", client_id=b.get("client_id"))
    over = need_dict(b.get("profile") or {}, "profile")
    if cx["missing"] and not all(over.get(f) for f in cx["missing"]): return {"question": cx["question"], "missing": cx["missing"]}   # P9 #14
    base = _mc.as_member(cx)
    member = {"profile": {**base["profile"], **over}, "testimonials": b.get("testimonials") or base["testimonials"],
              "buying_reasons": b.get("buying_reasons") or [], "demo": False}
    br = CB.brief(member, awareness=b.get("awareness") or "problem_aware", action=b.get("action") or "book_call", competitors=b.get("competitors"),
                  presenter=need_str(b.get("presenter"), "presenter", 80, required=False), background=need_str(b.get("background"), "background", 200, required=False))
    md = _mc.stamp(CB.brief_markdown(br), cx)
    rec = S.put("creative_brief", u, _jsonable({"brief": br, "markdown": md, "built_from": cx["built_from"], "client_id": (cx.get("client") or {}).get("id")}), status="draft")
    return {"id": rec["id"], "brief": br, "markdown": md, "built_from": cx["built_from"], "client": cx.get("client")}

def cb_list(u): return S.list_("creative_brief", u, limit=20)

# ================================================================ Package 10: cold pitch (member's own)
def cp_build(u, b):
    from . import cold_pitch as CP
    prospect = need_dict(b.get("prospect"), "prospect")
    if prospect.get("facts") is not None: need_list(prospect["facts"], "prospect.facts", dict)
    process = b.get("process")
    if not isinstance(process, (list, str)): raise ValueError("process must be a list of steps")
    art = CP.build(prospect, member_ctx(u, b.get("member")), b.get("strategy") or "", process, need_dict(b.get("cta"), "cta") if isinstance(b.get("cta"), dict) else b.get("cta"),
                   video=b.get("video"), save=False)
    rec = S.put("cold_pitch", u, _jsonable(art), status=art.get("status") or "draft", ref=(art.get("prospect") or {}).get("name"))
    return {"id": rec["id"], **art}

def cp_list(u): return S.list_("cold_pitch", u)
def cp_get(u, pid): return S.get(pid, "cold_pitch", u)

def cp_queue(u, pid):
    rec = cp_get(u, pid); a = rec["data"]
    if a.get("status") != "ready" or not a.get("script"): raise ValueError(f"the pitch is {a.get('status')}: only a ready pitch can go to the approval queue")
    g = to_approval(u, "cold_pitch", "cold video pitch (you record and send it)", (a.get("prospect") or {}).get("platform") or "video",
                    (a.get("prospect") or {}).get("url") or (a.get("prospect") or {}).get("name"), f"[DRAFT] Pitch for {(a.get('prospect') or {}).get('name')}",
                    a["script"], {"cold_pitch": rec["id"], "opener": True})
    S.update(rec["id"], "cold_pitch", u, status="queued_for_approval", event="queued", detail=g)
    return g

# ================================================================ Package 29: book funnel + challenge (member's own)
def bf_plan(u, b):
    from . import book_funnel as BF
    m = member_ctx(u, b.get("member"))
    out = {"applicability": BF.applicability(m), "headlines": BF.headlines(m), "creative_brief": BF.creative_brief(m)}
    S.put("book_funnel", u, _jsonable(out), status="draft")
    return out

def bf_copy_check(u, b):
    from . import book_funnel as BF
    return {"problems": BF.check_copy(need_str(b.get("text"), "text", 20000), need_str(b.get("book_format"), "book_format", 20))}

def ch_manifest(u, b):
    from . import challenge as C
    m = member_ctx(u, b.get("member")); plan = need_dict(b.get("plan"), "plan")
    man = C.build_manifest(m, plan)
    rec = S.put("challenge_manifest", u, _jsonable(man), status=str(man.get("overall") or "draft"))
    return {"id": rec["id"], **_jsonable(man)}

def ch_fit(u, b):
    from . import challenge as C
    return C.fit_gate(member_ctx(u, b.get("member")), need_dict(b.get("plan"), "plan"))

def ch_list(u): return S.list_("challenge_manifest", u)

# ================================================================ Package 30: fulfilment state (owner/coach)
def fs_plan(u, client, b):
    from . import fulfilment_state as FS
    tasks = b.get("tasks")
    if tasks is not None: need_list(tasks, "tasks", dict)
    cons = b.get("constraints")
    if cons is not None: need_dict(cons, "constraints")
    sop = b.get("sop")
    if sop is not None: need_list(sop, "sop")
    return FS.plan_client(need_str(client, "client", 120), u, tasks=tasks, constraints=cons, sop=sop)

def fs_tasks(u, client):
    from . import fulfilment_state as FS
    return {"tasks": FS.tasks_for(need_str(client, "client", 120), u), "order": FS.execution_order(client, u), "summary": FS.summary(client, u)}

def fs_act(u, tid, action, b):
    from . import fulfilment_state as FS
    if action == "assign": return FS.assign(tid, need_str(b.get("owner"), "owner", 80), u)
    if action == "start": return FS.start(tid, u)
    if action == "block": return FS.block(tid, need_str(b.get("reason"), "reason", 500), u)
    if action == "artifact": return FS.record_artifact(tid, need_str(b.get("kind"), "kind", 60), need_str(b.get("ref"), "ref", 500), u, ok=bool(b.get("ok", True)),
                                                       detail=need_str(b.get("detail"), "detail", 500, required=False))
    if action == "readback": return FS.record_readback(tid, need_str(b.get("source"), "source", 120), bool(b.get("ok")), u, detail=need_str(b.get("detail"), "detail", 500, required=False))
    if action == "quality": return FS.record_quality(tid, need_str(b.get("check"), "check", 120), bool(b.get("passed")), u, note=need_str(b.get("note"), "note", 500, required=False))
    if action == "complete": return FS.complete(tid, u)
    raise S.NotFound("action")

def fs_get(u, tid):
    from . import fulfilment_state as FS
    return FS.get(tid, u)

# ================================================================ Package 59: community ops (owner)
def co_manifest(u, account, channel):
    from . import community_ops as C
    return C.manifest(S.tenant_key(), need_str(account, "account", 80), need_str(channel, "channel", 80))

def co_permission(u, b):
    from . import community_ops as C
    return C.set_permission(S.tenant_key(), need_str(b.get("account"), "account", 80), need_str(b.get("channel"), "channel", 80), need_str(b.get("actor"), "actor", 80),
                            need_str(b.get("capability"), "capability", 60), bool(b.get("granted")), by=who(u))

def co_opt_out(u, b):
    from . import community_ops as C
    return C.opt_out(S.tenant_key(), need_str(b.get("account"), "account", 80), need_str(b.get("channel"), "channel", 80), need_str(b.get("member_ref"), "member_ref", 120), by=who(u))

def co_draft(u, b):
    from . import community_ops as C
    conf = b.get("confirmed")
    if conf is not None: need_list(conf, "confirmed")
    return C.draft_post(S.tenant_key(), need_str(b.get("account"), "account", 80), need_str(b.get("channel"), "channel", 80), need_str(b.get("text"), "text", 8000),
                        kind=need_str(b.get("kind") or "community post", "kind", 60), by=who(u), confirmed=conf, queue=True)

def co_probe(u, b):
    from . import community_ops as C
    return C.probe(S.tenant_key(), need_str(b.get("account"), "account", 120), need_str(b.get("channel"), "channel", 120), u)

def co_post(u, b):
    from . import community_ops as C
    return C.propose_post(S.tenant_key(), need_str(b.get("account"), "account", 120), need_str(b.get("channel"), "channel", 120), need_str(b.get("text"), "text", 3000), u,
                          confirmed=b.get("confirmed") if isinstance(b.get("confirmed"), dict) else None)

def co_moderation(u, b):
    from . import community_ops as C
    return C.moderation_preview(S.tenant_key(), need_str(b.get("account"), "account", 80), need_str(b.get("channel"), "channel", 80),
                                need_dict(b.get("report"), "report"), need_list(b.get("rules"), "rules", dict), by=who(u))

# ================================================================ Package 51: thinking time (member's own)
def tt_questions(u, b):
    from . import thinking_time as TT
    com = b.get("commitments")
    if com is not None: need_list(com, "commitments", dict)
    diag = b.get("diagnostics")
    if diag is not None: need_dict(diag, "diagnostics")
    p = {**profile(u), **need_dict(b.get("profile") or {}, "profile")}
    return {"questions": TT.questions(p, diag, com), "bottleneck": TT.bottleneck(p, diag, com), "constraints": TT.constraints(p, diag, com)}

def tt_session(u, b):
    from . import thinking_time as TT
    ans = b.get("answers")
    if ans is not None: need_list(ans, "answers")
    per = b.get("perspectives")
    if per is not None: need_list(per, "perspectives")
    q = b.get("question")
    if not isinstance(q, (str, dict)) or not q: raise ValueError("question is required")
    s = TT.session(q, answers=ans, perspectives=per, member_confirms_done=bool(b.get("done")))
    rec = S.put("thinking_session", u, _jsonable(s), status=str(s.get("status") or "open"))
    return {"id": rec["id"], **_jsonable(s)}

def tt_sessions(u): return S.list_("thinking_session", u, limit=50)

def tt_blocks(u, b):
    from . import thinking_time as TT
    items = need_list(b.get("items"), "items")
    com = b.get("commitments") or []
    need_list(com, "commitments", dict)
    wh = b.get("working_hours") or ["09:00", "17:00"]
    need_list(wh, "working_hours")
    if len(wh) != 2: raise ValueError("working_hours must be [start, end]")
    return TT.time_blocks(items, commitments=com, working_hours=tuple(wh), thinking_minutes=int(opt_num(b.get("thinking_minutes"), "thinking_minutes") or 0),
                          deep_work_minutes=int(opt_num(b.get("deep_work_minutes"), "deep_work_minutes") or 0))

def tt_rank(u, b):
    from . import thinking_time as TT
    a = b.get("assumptions")
    if a is not None: need_list(a, "assumptions")
    return TT.rank_solutions(need_list(b.get("candidates"), "candidates"), assumptions=a)

# ================================================================ Package 02: SOP ledger (read for every member)
# Advice-only checks, on numbers the member gives. None of them writes or sends anything.
def chk_kill(u, b):
    from . import ad_strategies as A
    return A.kill_check(need_dict(b.get("row"), "row"))

def chk_budget(u, b):
    from . import ad_strategies as A
    keys = ("approved_daily_cap", "current_days", "proposed_days", "approved_days", "profitable", "learning_window_days", "days_running", "cash_available_total")
    return A.budget_change(b.get("current_daily"), b.get("proposed_daily"), **{k: b.get(k) for k in keys if k in b})

def chk_prohibited(u, b):
    from . import ad_strategies as A
    return {"refusal": A.refuse_prohibited(need_str(b.get("text"), "text", 20000))}

def chk_emails(u, b):
    from . import ad_strategies as A
    return A.hammer_email_plan(need_str(b.get("booking_at"), "booking_at", 40), need_str(b.get("now"), "now", 40), existing_reminders=int(b.get("existing_reminders") or 0),
                               state=str(b.get("state") or "booked"), tz_offset_hours=int(b.get("tz_offset_hours") or 0))

def chk_webinar(u, b):
    from . import webinar_system as W
    return _jsonable(W.recurring_manifest(need_dict(b.get("spec"), "spec"), b.get("year"), b.get("month")))

def chk_community(u, b):
    from . import community_ops as C
    return C.choose_platform(need_dict(b.get("context"), "context"))

def chk_split(u, b):
    from . import cohort_economics as CE
    return CE.portfolio_allocation(need_dict(b.get("allocations"), "allocations"))

def chk_commission(u, b):
    from . import team_cadence as TC
    return TC.commission_owner(need_str(str(b.get("lead_id") or ""), "lead_id", 60), b.get("original_owner"), b.get("transfers"), b.get("outcomes") or ())

def sales_review(u, b):
    from . import convo_audit as CA
    rep = b.get("rep"); rep = str(rep)[:60] if isinstance(rep, (str, int)) and str(rep).strip() else None
    a = CA.audit(need_str(b.get("text"), "text", 60000), rep, member_ctx(u, b.get("member"))); a["markdown"] = CA.markdown(a)
    return a

def sop_list():
    from . import sop_ledger as SL
    return [{"workflow": k, "title": _plain_flow(w.title), "purpose": _plain_flow(w.purpose)} for k, w in sorted(SL.WORKFLOWS.items())]

# v5 leak audit: a workflow is listed by what it does, never by the programme's own name for it
_FLOW_NAMES = ((re.compile(r"\bCuban Link(?: Method)?(?:\s*\(relationship-leveraged deal flow\))?", re.I), "Warm introductions from people you know"),
               (re.compile(r"\b(?:Venus )?Fly Trap(?: ad strategy)?", re.I), "Cold-to-warm ad sequence"),
               (re.compile(r"\bHammer Them(?: content)?(?: retargeting)?", re.I), "Follow-up content for people who already know you"),
               (re.compile(r"\bThunder\s?dome\b", re.I), "the creative testing round"), (re.compile(r"\bVenus\b"), "The cold-to-warm sequence"))
def _plain_flow(s):
    for rx, new in _FLOW_NAMES: s = rx.sub(new, str(s or ""))
    return s

def _plain_flows(d):
    """Text only: ids and keys (a workflow key is typed back into the form) stay as they are."""
    if isinstance(d, dict): return {k: v if k in ("key", "workflow") else _plain_flows(v) for k, v in d.items() if k != "source"}   # source: the internal file name
    if isinstance(d, (list, tuple)): return [_plain_flows(x) for x in d]
    return _plain_flow(d) if isinstance(d, str) else d

def _sop_key(wf):
    from . import sop_ledger as SL
    if wf not in SL.WORKFLOWS: raise S.NotFound("workflow")
    return wf

def sop_get(wf):
    from . import sop_ledger as SL
    return _plain_flows(SL.member_safe(SL.get(_sop_key(wf), internal=False)))

def sop_adapt(u, wf, b):
    from . import sop_ledger as SL
    m = member_ctx(u, b.get("member"))
    ok, why = SL.applies(_sop_key(wf), m)
    return {"applies": ok, "why": _plain_flow(why), "adapted": _plain_flows(SL.member_safe(SL.adapt(wf, m)))}

def sop_check(u, wf, b):
    from . import sop_ledger as SL
    out = b.get("output")
    if not isinstance(out, (str, dict, list)) or not out: raise ValueError("output is required")
    return _plain_flows(SL.member_safe(SL.check(_sop_key(wf), out, member_ctx(u, b.get("member")))))

# ================================================================ Package 44: grok parity (owner, read only)
def grok_status():
    from . import grok_parity as G
    return G.status()
