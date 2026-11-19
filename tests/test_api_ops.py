"""HTTP surface of api_ops.py (wiring stream): every route family gets an authorised success with a persistence round trip, a wrong-role
403, a cross-tenant and/or cross-member denial, a wrong-shaped body 400, and (where the feature has an outgoing step) proof that the step
landed in the approval queue and was not executed. Offline: temp data dir from conftest, DEMO fixtures, no provider is contacted."""
import json, time
import pytest
from fastapi.testclient import TestClient

PW = "ops-test-password-1"
P = "/api/ops"

@pytest.fixture(scope="module")
def w():
    from pathlib import Path
    from operator_ai import db, buyer
    prev = db.DEMO_DB
    db.DEMO_DB = Path(db.DB).with_name("demo_api_ops.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    out = {"app": app}
    for k, biz in (("a", "Ops Alpha DEMO"), ("b", "Ops Beta DEMO")):
        buyer._RL.clear()
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": buyer.new_invite("ops", 7, "test"), "business": biz, "display": "Boss " + k, "username": f"ops-boss-{k}",
                                        "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        out[k], out["t" + k] = c, r.json()["tenant"]["id"]
    for role, name in (("coach", "ops-coach-a"), ("student", "ops-stu1-a"), ("student", "ops-stu2-a"), ("setter", "ops-setter-a")):
        buyer._RL.clear()
        code = out["a"].post("/api/tenant/team/invite", json={"role": role, "display": name}).json()["code"]
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/join", json={"accept_terms": True, "code": code, "username": name, "password": PW, "display": name})
        assert r.status_code == 200 and r.json()["role"] == role, r.text
        out[name] = c
    out["coach"], out["stu1"], out["stu2"], out["setter"] = out["ops-coach-a"], out["ops-stu1-a"], out["ops-stu2-a"], out["ops-setter-a"]
    yield out
    db.DEMO_DB = prev

def _queue_row(tid, qid):
    from operator_ai import tenancy, db
    with tenancy.use(tid):
        return db.q("SELECT id, status, agent, kind, channel, decided FROM queue WHERE id=?", (qid,), one=True)

def _assert_gated(w, qid, tenant="ta"):
    row = _queue_row(w[tenant], qid)
    assert row is not None, "outgoing step did not reach the approval queue"
    assert row["status"] in ("pending", "blocked_guardrail") and row["decided"] is None, row   # waiting for a person, never executed
    return row

def _bad_shapes(c, method, path):
    """A list body, a scalar body and non-JSON are 400, never 422/500."""
    for raw in (b"[1, 2]", b"\"text\"", b"{not json"):
        r = c.request(method, path, content=raw, headers={"content-type": "application/json"})
        assert r.status_code == 400, (path, raw, r.status_code, r.text)

# ================================================================ rev share
RS = {"client": "DEMO Client Co", "percentage": 10, "retainer": 2000, "basis": "gross", "attributable_revenue": "Meta ads cohort Q4 (DEMO)", "currency": "USD"}
PERIOD = {"period": "2026-10", "receipts": [{"id": "r1", "amount": 30000, "date": "2026-10-10", "attributed_at": "2026-10-01", "attribution": "yes"}]}

def test_rev_share_agreement_statement_invoice_gated(w):
    a = w["a"]
    r = a.post(P + "/rev-share/agreements", json=RS); assert r.status_code == 200, r.text
    ag = r.json(); assert ag["status"] == "draft" and ag["data"]["versions"][0]["percentage"] == "10"
    assert a.get(P + f"/rev-share/agreements/{ag['id']}").json()["data"]["client"] == "DEMO Client Co"            # persisted
    st = a.post(P + f"/rev-share/agreements/{ag['id']}/statements", json={"period_data": PERIOD}).json()
    assert "draft" in st["data"]["warning"] and st["data"]["executed"] is False
    assert a.post(P + f"/rev-share/statements/{st['id']}/invoice").status_code == 400                          # draft terms: no invoice
    v2 = a.post(P + f"/rev-share/agreements/{ag['id']}/versions", json={"changes": {"percentage": 12}}).json()
    assert [v["version"] for v in v2["data"]["versions"]] == [1, 2] and v2["data"]["versions"][1]["supersedes"] == 1
    ap = a.post(P + f"/rev-share/agreements/{ag['id']}/approve").json(); assert ap["status"] == "owner_approved"
    st2 = a.post(P + f"/rev-share/agreements/{ag['id']}/statements", json={"period_data": PERIOD}).json()
    d = st2["data"]; assert d["terms_version"] == 2 and d["fee_total"] == "3600.00" and d["owner_approval_required"] is True   # max(2000, 12% of 30000)
    g = a.post(P + f"/rev-share/statements/{st2['id']}/invoice").json()
    assert g["executed"] is False and g["delivered"] is False
    row = _assert_gated(w, g["queue_id"]); assert row["agent"] == "rev_share"
    assert a.post(P + f"/rev-share/statements/{st2['id']}/invoice").status_code == 400                         # not queued twice
    assert len(a.get(P + "/rev-share/statements", params={"agreement": ag["id"]}).json()["items"]) == 2
    w["rs_id"] = ag["id"]

def test_rev_share_denials(w):
    for who in ("coach", "stu1", "setter"):
        assert w[who].get(P + "/rev-share/agreements").status_code == 403
        assert w[who].post(P + "/rev-share/agreements", json=RS).status_code == 403
    assert w["b"].get(P + f"/rev-share/agreements/{w['rs_id']}").status_code == 404                           # other workspace
    assert w["b"].get(P + "/rev-share/agreements").json()["items"] == []
    _bad_shapes(w["a"], "POST", P + "/rev-share/agreements")
    assert w["a"].post(P + "/rev-share/agreements", json={**RS, "percentage": "lots"}).status_code == 400
    assert w["a"].post(P + "/rev-share/agreements", json={**RS, "credit_rule": "additive"}).status_code == 400    # retainer + full % refused
    assert w["a"].post(P + "/rev-share/agreements", json={"percentage": 5}).status_code == 400                   # client required
    assert w["a"].post(P + f"/rev-share/agreements/{w['rs_id']}/statements", json={"period_data": {"receipts": "x"}}).status_code == 400

# ================================================================ reporting
MS = [{"name": "leads", "value": 40, "as_of": "2026-11-02T14:00:00Z", "person": "ana"}, {"name": "booked_calls", "value": 8, "as_of": "2026-11-03T15:00:00Z", "person": "ana"}]

def test_reporting_round_trip_and_export_waits_for_tap(w):
    c, a = w["coach"], w["a"]
    r = c.post(P + "/reporting/clients/acme/measurements", json={"measurements": MS}); assert r.status_code == 200, r.text
    assert len(a.get(P + "/reporting/clients/acme/measurements").json()["data"]["measurements"]) == 2          # owner sees the coach's entry
    rep = a.get(P + "/reporting/clients/acme/report", params={"tz": "Europe/London", "as_of": "2026-11-07T15:00:00Z"}).json()
    mtd = rep["numbers"]["month_to_date"]
    assert mtd["leads"]["value"] == 40 and mtd["leads"]["provenance"][0]["table"] == "member_entry"
    assert mtd["ad_spend"]["status"] == "no record" and mtd["ad_spend"]["value"] is None                        # missing is not zero
    eod = c.post(P + "/reporting/eod", json={"client": "acme", "expected": ["ana", "bo"], "day": "2026-11-02", "tz": "UTC"}).json()
    assert eod["missing"] == ["bo"] and eod["people"]["bo"]["status"] == "no record"
    assert a.post("/api/mbang/exec/areas/sheets/practice", json={"on": True}).status_code == 200            # labelled PRACTICE: still waits for the tap
    ex = a.post(P + "/reporting/clients/acme/export", json={"tz": "UTC", "as_of": "2026-11-07T15:00:00Z"}).json()
    assert ex["action"]["status"] == "awaiting" and ex["status"] == "awaiting"                                  # exec_hub gate: owner tap needed
    from operator_ai import tenancy, db
    with tenancy.use(w["ta"]):
        act = db.q("SELECT status, qid FROM ex_actions WHERE id=?", (ex["action"]["id"],), one=True)
    assert act["status"] == "awaiting" and act["qid"]
    _assert_gated(w, act["qid"])

def test_reporting_denials(w):
    for who in ("stu1", "setter"):
        assert w[who].get(P + "/reporting/clients/acme/report").status_code == 403
    assert w["coach"].post(P + "/reporting/clients/acme/export", json={}).status_code == 403                  # exports are the owner's
    assert w["b"].get(P + "/reporting/clients/acme/measurements").status_code == 404
    _bad_shapes(w["coach"], "POST", P + "/reporting/clients/acme/measurements")
    assert w["coach"].post(P + "/reporting/clients/acme/measurements", json={"measurements": {"leads": 3}}).status_code == 400
    assert w["coach"].post(P + "/reporting/clients/acme/measurements", json={"measurements": [{"name": "leads", "value": 1}]}).status_code == 400   # no as_of

# ================================================================ retention
EV = {"onboarding_days": 3, "weekly_call": True, "roi_pct_30d": 120, "report_sent_weekly": True, "contract_end": "2026-12-01", "name": "DEMO client"}

def test_retention_evidence_plan_and_drafts(w):
    c = w["coach"]
    r = c.put(P + "/retention/clients/cl1/evidence", json={"evidence": EV}); assert r.status_code == 200, r.text
    p = c.get(P + "/retention/clients/cl1").json()
    assert p["client_id"] == "cl1" and p["star"]["of"] == 5 and "decision" in p["star"]
    q = c.post(P + "/retention/clients/cl1/drafts").json()
    for qid in q["queued"]: _assert_gated(w, qid)
    assert q["status"].startswith("pending approval")
    assert w["stu1"].get(P + "/retention/onboarding-sequence").json()["status"].startswith("option")

def test_retention_denials(w):
    assert w["stu1"].get(P + "/retention/clients/cl1").status_code == 403
    assert w["a"].get(P + "/retention/clients/cl1").status_code == 404        # cross-member: the coach's client evidence is the coach's
    assert w["b"].get(P + "/retention/clients/cl1").status_code == 404
    _bad_shapes(w["coach"], "PUT", P + "/retention/clients/cl1/evidence")
    assert w["coach"].put(P + "/retention/clients/cl1/evidence", json={"evidence": ["x"]}).status_code == 400

# ================================================================ hiring + team
APP = {"name": "DEMO Applicant", "text": "I booked 40 calls a week for a coaching company and kept detailed CRM notes. I followed up every lead within an hour."}

def test_hiring_pipeline(w):
    a = w["a"]
    role = a.post(P + "/hiring/roles", json={"role": "appointment setter", "company": "Ops Alpha DEMO"}).json()
    assert role["status"] == "open" and role["data"]["scorecard"]["family"] == "setter"
    form = a.get(P + f"/hiring/roles/{role['id']}/application-form").json()
    assert "age" in form["form"]["never_asked"]
    jp = a.post(P + f"/hiring/roles/{role['id']}/job-post", json={"channel": "Upwork"}).json()
    assert jp["posted"] is False and jp["queue"]["executed"] is False
    _assert_gated(w, jp["queue"]["queue_id"])
    sc = a.post(P + f"/hiring/roles/{role['id']}/applicants", json={"application": APP}).json()
    assert sc["approval_required"] is True and sc["decision"].startswith("for you to review")
    got = a.get(P + f"/hiring/roles/{role['id']}").json()
    assert len(got["data"]["applicants"]) == 1 and len(got["data"]["drafts"]) == 1                              # persisted pipeline
    sl = a.get(P + f"/hiring/roles/{role['id']}/shortlist").json(); assert sl["batch_size"] == 1 and "wait" in sl
    out = a.post(P + f"/hiring/roles/{role['id']}/outreach", json={"candidate": {"name": "Sam DEMO", "url": "https://contra.com/samdemo"}}).json()
    assert out["sent"] is False; _assert_gated(w, out["queue"]["queue_id"])
    dec = a.post(P + f"/hiring/roles/{role['id']}/decisions", json={"person": "Sam DEMO", "kind": "end_trial", "evidence": []}).json()
    assert dec["ready_for_owner"] is False and dec["fairness_checks"]
    w["role_id"] = role["id"]

def test_team_capacity_and_plan(w):
    a = w["a"]
    nums = {"goal_revenue": 30000, "price": 3000, "show_pct": 70, "close_pct": 25, "booking_pct": 50, "qualified_pct": 40, "sales_cycle_days": 14,
            "horizon_days": 90, "team": [{"name": "Dee DEMO", "role": "owner", "hours_per_day": 3, "workdays_per_week": 4, "call_minutes": 45, "calls_held_last_30": 40}]}
    cap = a.post(P + "/team/capacity", json={"numbers": nums}).json()
    assert cap["need"]["decision"] == "owner" and cap["need"]["finding"] in ("hiring_need", "enablement", "demand", "none", "unknown")
    assert a.get(P + "/team/capacity").json()["items"][0]["data"]["need"]["finding"] == cap["need"]["finding"]
    tp = a.post(P + "/team/plan", json={"numbers": nums}).json(); assert tp["kind"] == "team_plan" and tp["approval_required"] is True

def test_hiring_denials(w):
    for who in ("coach", "stu1"):
        assert w[who].post(P + "/hiring/roles", json={"role": "closer"}).status_code == 403
        assert w[who].post(P + "/team/capacity", json={"numbers": {}}).status_code == 403
    assert w["b"].get(P + f"/hiring/roles/{w['role_id']}").status_code == 404
    _bad_shapes(w["a"], "POST", P + "/hiring/roles")
    assert w["a"].post(P + "/hiring/roles", json={"role": "closer", "outcomes": "close deals"}).status_code == 400
    assert w["a"].post(P + "/team/capacity", json={"numbers": {"team": "Dee"}}).status_code == 400
    assert w["a"].post(P + f"/hiring/roles/{w['role_id']}/decisions", json={"person": "X", "kind": "fire_now"}).status_code == 400

# ================================================================ team cadence
CAD = {"sales_cycle_days": 14, "timezone": "Europe/London", "team": [{"name": "Dee DEMO", "role": "owner", "workdays": ["Tue", "Wed"], "start_hour": 10, "end_hour": 15, "recording_consent": True}]}

def test_team_cadence(w):
    c = w["coach"]
    out = c.post(P + "/team-cadence", json={"member": CAD}).json()
    assert out["kind"] == "team_operating_plan" and out["decision"] == "owner" and out["member_id"] == w["ta"]   # bound to this workspace
    assert w["a"].get(P + "/team-cadence").json()["data"]["input"]["sales_cycle_days"] == 14               # persisted, team-visible
    h = c.post(P + "/team-cadence/handoff", json={"task": {"assignee": "Rep3", "outcome": "re-engage 20 old leads"}}).json()
    assert h["status"] == "returned_for_completion"                                                           # how/deadline/resources missing
    assert w["stu1"].post(P + "/team-cadence", json={"member": CAD}).status_code == 403
    assert w["b"].get(P + "/team-cadence").json() == {"exists": False}   # C9: empty is 200, still nothing visible
    _bad_shapes(c, "POST", P + "/team-cadence")
    assert c.post(P + "/team-cadence", json={"member": {"team": "everyone"}}).status_code == 400

# ================================================================ refunds
def test_refund_case_flow_and_handoff_is_gated(w):
    s1, coach, a = w["stu1"], w["coach"], w["a"]
    case = s1.post(P + "/refunds", json={"scope": "platform_member", "category": "refund", "reason": "DEMO: course not for me", "amount_minor": 4900, "currency": "GBP"}).json()
    assert case["state"] == "requested" and case["customer_ref"] == "ops-stu1-a"
    assert s1.get(P + f"/refunds/{case['id']}", params={"scope": "platform_member"}).json()["id"] == case["id"]
    terms = {"policy": "full", "window_days": 14, "source": "contract:DEMO", "agreed_at": 0}
    assert coach.post(P + f"/refunds/{case['id']}/assess", json={"scope": "platform_member", "terms": terms}).status_code == 200
    assert coach.post(P + f"/refunds/{case['id']}/propose", json={"scope": "platform_member"}).status_code == 200
    ap = a.post(P + f"/refunds/{case['id']}/approve", json={"scope": "platform_member", "confirm": True})
    assert ap.status_code == 200, ap.text
    h = a.post(P + f"/refunds/{case['id']}/handoff", json={"scope": "platform_member"}).json()
    assert h["request"]["executed_here"] is False and h["state"] == "authorized"
    _assert_gated(w, h["queue"]["queue_id"])
    rep = coach.post(P + f"/refunds/{case['id']}/reply", json={"scope": "platform_member", "text": "We've received your request (DEMO)."}).json()
    assert rep["delivered"] is False; _assert_gated(w, rep["queue_id"])
    w["case_id"] = case["id"]

def test_refund_denials(w):
    s1, s2 = w["stu1"], w["stu2"]
    assert s1.post(P + "/refunds", json={"scope": "platform_member", "customer_ref": "ops-stu2-a"}).status_code == 403   # only for themselves
    assert s1.post(P + "/refunds", json={"scope": "customer_event", "customer_ref": "c1"}).status_code == 403          # students can't open customer cases
    assert s2.get(P + f"/refunds/{w['case_id']}", params={"scope": "platform_member"}).status_code in (403, 404)       # another member's case
    assert w["b"].get(P + f"/refunds/{w['case_id']}", params={"scope": "platform_member"}).status_code == 404
    assert s1.post(P + f"/refunds/{w['case_id']}/approve", json={"scope": "platform_member", "confirm": True}).status_code == 403
    _bad_shapes(s1, "POST", P + "/refunds")
    assert s1.post(P + "/refunds", json={"scope": "everything"}).status_code == 400
    assert s1.post(P + "/refunds", json={"scope": "platform_member", "amount_minor": "49.00"}).status_code == 400

# ================================================================ ecommerce
def test_ecommerce_catalogue_events_and_proposal_gated(w):
    a = w["a"]
    cat = a.put(P + "/ecommerce/catalogue", json={"demo": True}).json()
    assert cat["status"] == "unverified" and "DEMO" in cat["data"]["summary"]["label"]
    got = a.get(P + "/ecommerce/catalogue").json(); assert got["summary"]["products"] == 3 and "missing" in got["checkout_clarity"]
    bad = a.post(P + "/ecommerce/copy-check", json={"text": "Only 2 left! Hurry, 4.9 stars", "product_id": "demo_prod_desk"}).json()
    assert not bad["ok"] and {v["rule"] for v in bad["violations"]} >= {"fabricated_urgency", "fabricated_stock_counter"}
    at = "2026-11-01T10:00:00+00:00"
    e = a.post(P + "/ecommerce/events", json={"event_id": "ev1", "kind": "add_to_cart", "member_id": "cust1", "product_id": "demo_prod_desk",
                                              "variant_id": "demo_var_desk_120", "price": "499.00", "currency": "GBP", "at": at}).json()
    assert e["accepted"] is True and e["is_order"] is False
    assert a.get(P + "/ecommerce/catalogue").json()["events"] == 1                                              # persisted event
    pr = a.post(P + "/ecommerce/proposals", json={"kind": "recovery", "member_id": "cust1", "channel": "email", "consent": {"email": True},
                                                  "now": "2026-11-01T14:00:00+00:00"}).json()
    assert pr.get("proposal"), pr
    assert pr["proposal"]["outgoing"] is True and pr["proposal"]["receipt"] is None
    again = a.post(P + "/ecommerce/proposals", json={"kind": "recovery", "member_id": "cust1", "channel": "email", "consent": {"email": True},
                                                     "now": "2026-11-01T14:00:00+00:00"}).json()
    assert again["duplicate"] is True and again["id"] == pr["id"]                                               # idempotent
    g = a.post(P + f"/ecommerce/proposals/{pr['id']}/submit").json(); _assert_gated(w, g["queue_id"])
    assert a.post(P + f"/ecommerce/proposals/{pr['id']}/submit").status_code == 400
    w["ec_prop"] = pr["id"]

def test_ecommerce_denials(w):
    assert w["coach"].get(P + "/ecommerce/catalogue").status_code == 403
    assert w["b"].get(P + "/ecommerce/catalogue").json() == {"exists": False}   # C9: empty is 200, still nothing visible
    assert w["b"].post(P + f"/ecommerce/proposals/{w['ec_prop']}/submit").status_code == 404
    _bad_shapes(w["a"], "PUT", P + "/ecommerce/catalogue")
    assert w["a"].put(P + "/ecommerce/catalogue", json={"manifest": {"catalog_id": "c", "provider": "shopify", "products": "desk"}}).status_code == 400
    assert w["a"].post(P + "/ecommerce/events", json={"event_id": "e", "kind": "add_to_cart", "price": "abc"}).status_code == 400

# ================================================================ experiments
T0 = time.time()
XP = dict(hypothesis="A question hook lifts the click rate (DEMO).", factor="hook", account="act_demo",
          control={"name": "control", "content": {"hook": "Most coaches waste three hours a day.", "cta": "Learn More"}},
          variants=[{"name": "v1", "content": {"hook": "Still writing every post by hand?", "cta": "Learn More"}}],
          audience={"cohort": "GB 25-65 cold (DEMO)"}, allocation={"control": 0.5, "v1": 0.5},
          metric={"name": "link_click_rate", "numerator": "link_clicks", "denominator": "impressions"},
          limits={"max_spend": 140, "currency": "GBP", "start": T0, "end": T0 + 7 * 86400, "approved": True, "approved_by": "someone-else"})

def test_experiments(w):
    a = w["a"]
    r = a.post(P + "/experiments", json=XP); assert r.status_code == 200, r.text
    x = r.json(); assert x["status"] == "planned" and x["data"]["limits"]["approved_by"] == "ops-boss-a"           # approver is the signed-in owner
    assert x["data"]["tenant"] == w["ta"] and x["data"]["member"] == "ops-boss-a"
    obs = {"arms": {"control": {"numerator": 40, "denominator": 2000, "spend": 70, "window": [T0, T0 + 86400], "attribution": "7d_click", "tracking_ok": True},
                    "v1": {"numerator": 60, "denominator": 2000, "spend": 70, "window": [T0, T0 + 86400], "attribution": "7d_click", "tracking_ok": True}}}
    ev = a.post(P + f"/experiments/{x['id']}/evaluate", json={"observations": obs}).json(); assert "verdict" in ev
    assert a.get(P + f"/experiments/{x['id']}").json()["data"]["evaluations"][0]["verdict"] == ev["verdict"]
    pp = a.post(P + f"/experiments/{x['id']}/propose", json={"adapter": "meta_ads"}).json()
    assert pp["proposal"]["requires_approval"] is True; _assert_gated(w, pp["queue"]["queue_id"])
    cx = a.post(P + f"/experiments/{x['id']}/cancel", json={"reason": "DEMO"}).json(); assert cx["status"] == "cancelled"
    assert a.post(P + f"/experiments/{x['id']}/propose", json={}).status_code == 400                           # cancelled: no proposal
    w["xp_id"] = x["id"]

def test_experiment_denials(w):
    assert w["coach"].post(P + "/experiments", json=XP).status_code == 403
    assert w["b"].get(P + f"/experiments/{w['xp_id']}").status_code == 404
    _bad_shapes(w["a"], "POST", P + "/experiments")
    assert w["a"].post(P + "/experiments", json={**XP, "variants": "v1"}).status_code == 400
    assert w["a"].post(P + "/experiments", json={**XP, "factor": "vibe"}).status_code == 400

# ================================================================ lifecycle + worker
CONTACT = {"name": "Sam DEMO", "email": "sam.demo@example.com", "source": "meta_ad", "stage": "new_lead", "origin": {"ad": "DEMO ad", "form": "Apply"},
           "consent": {"email": True}}
MEMBER = {"business": "DEMO Ridgeway Coaching", "offer": "the 12-week Sales Floor programme", "sales_motion": "sales_team"}

def test_lifecycle_plan_enroll_and_worker_releases_drafts_only(w):
    c, a = w["coach"], w["a"]
    pl = c.post(P + "/lifecycle/plans", json={"contact": CONTACT, "member": MEMBER}); assert pl.status_code == 200, pl.text
    pid = pl.json()["id"]
    assert c.post(P + f"/lifecycle/plans/{pid}/enroll").status_code == 403                                    # owner enrols
    e = a.post(P + f"/lifecycle/plans/{pid}/enroll").json(); assert e["steps"]
    steps = a.get(P + f"/lifecycle/sequences/{e['seq_id']}/steps").json()["steps"]
    assert all(s["status"] == "queued" and s["queue_id"] is None for s in steps)
    from operator_ai import tenancy, ops_worker, db
    with tenancy.use(w["ta"]):
        before = db.q("SELECT COUNT(*) n FROM queue WHERE agent='lifecycle'", one=True)["n"]
        res = ops_worker.tick_here(now=time.time() + 40 * 86400)
        rows = db.q("SELECT status, decided FROM queue WHERE agent='lifecycle'")
    assert isinstance(res["lifecycle"], dict)
    assert all(r["status"] in ("pending", "blocked_guardrail") and r["decided"] is None for r in rows) and len(rows) >= before
    assert w["b"].get(P + f"/lifecycle/sequences/{e['seq_id']}/steps").status_code == 404
    assert w["stu1"].get(P + "/lifecycle/plans").status_code == 403
    def _steps(seq): return a.get(P + f"/lifecycle/sequences/{seq}/steps").json()["steps"]
    def _cancel(seq): return a.post(P + f"/lifecycle/sequences/{seq}/cancel", json={"why": "DEMO stop"}).json()["cancelled_steps"]
    assert not [s for s in _steps(e["seq_id"]) if s["status"] == "queued"] and _cancel(e["seq_id"]) == 0   # the tick released every step: nothing left to cancel
    e2 = a.post(P + f"/lifecycle/plans/{c.post(P + '/lifecycle/plans', json={'contact': CONTACT, 'member': MEMBER}).json()['id']}/enroll").json()
    queued = [s["id"] for s in _steps(e2["seq_id"]) if s["status"] == "queued"]
    assert queued and _cancel(e2["seq_id"]) == len(queued)                   # a fresh sequence: every unreleased step is cancelled, and counted
    from operator_ai import lifecycle as LC
    with tenancy.use(w["ta"]):
        assert [s["status"] for s in LC.steps(e2["seq_id"]) if s["id"] in queued] == ["cancelled"] * len(queued)
    over_http = {s["id"]: s for s in _steps(e2["seq_id"])}                    # the owner can still read what was stopped, and why
    assert all(over_http[i]["status"] == "cancelled" and over_http[i]["error"] == "DEMO stop" for i in queued)
    assert w["b"].get(P + f"/lifecycle/sequences/{e2['seq_id']}/steps").status_code == 404     # still this workspace's only
    assert a.post(P + f"/lifecycle/sequences/{e2['seq_id']}/cancel", json={"why": "again"}).status_code == 404   # and it can't be cancelled twice
    _bad_shapes(c, "POST", P + "/lifecycle/plans")
    assert c.post(P + "/lifecycle/plans", json={"contact": {"name": "no address"}}).status_code == 400

def test_worker_tick_route_and_eod(w):
    a = w["a"]
    assert w["coach"].post(P + "/worker/tick").status_code == 403
    assert a.post(P + "/reporting/eod/config", json={"client": "acme", "expected": ["ana", "bo"], "tz": "UTC"}).status_code == 200
    r = a.post(P + "/worker/tick").json()
    assert r["eod_checked"] == 1 and "lifecycle" in r
    assert a.post(P + "/worker/tick").json()["eod_checked"] == 0                                              # once per day
    assert a.post(P + "/reporting/eod/config", json={"client": "acme", "expected": "ana"}).status_code == 400

# ================================================================ member-own data: practice plan, thinking time, positioning, creative brief, cold pitch
PP = {"profile": {"offer": "DEMO 6-week fat loss coaching", "stage": "no clients", "channel": "Instagram DMs", "team": 1, "clients": 0, "hours_week": 10,
                  "goal": "get replies to my outreach messages"}, "consent": {"plan": True, "review": True}, "goals": ["get replies to my outreach messages"]}

def test_practice_plan_is_private_to_the_member(w):
    s1 = w["stu1"]
    r = s1.post(P + "/practice-plan", json=PP); assert r.status_code == 200, r.text
    plan = r.json(); assert plan["member"] == "ops-stu1-a"
    got = s1.get(P + "/practice-plan").json(); assert got["id"] == plan["id"] and "summary" in got
    assert got["data"]["status"] == "needs_clarification" and got["data"]["candidates"]                     # no skill chosen yet: it asks, never assumes
    chosen = got["data"]["candidates"][0]["skill_id"]
    act = s1.post(P + "/practice-plan", json={**PP, "chosen": chosen}).json()
    assert act["id"] == plan["id"] and act["status"] == "active" and act["version"] == 2                       # same record, rebuilt
    ci = s1.post(P + "/practice-plan/check-in", json={"report": {"did_it": True}}).json(); assert ci["accepted"] and ci["summary"]["counts"]["kept"] == 1
    unk = s1.post(P + "/practice-plan/check-in", json={}).json(); assert unk["entry"]["performance"] == "unknown"   # no report is unknown, not a miss
    assert s1.post(P + "/practice-plan/pause", json={}).json()["status"] == "paused"
    assert s1.get(P + "/practice-plan").json()["data"]["status"] == "paused"                                  # persisted
    assert s1.post(P + "/practice-plan/resume", json={}).json()["status"] == "active"
    oo = s1.post(P + "/practice-plan/opt-out", json={"reason": "DEMO"}).json(); assert oo["status"] == "cancelled"
    assert s1.get(P + "/practice-plan").json()["data"]["status"] == "cancelled"                               # persisted
    assert w["stu2"].get(P + "/practice-plan").json() == {"exists": False}   # C9: empty is 200, still nothing visible                                            # another member: not visible
    assert w["a"].get(P + "/practice-plan").json() == {"exists": False}   # C9: empty is 200, still nothing visible                                               # not even to the owner
    assert w["b"].get(P + "/practice-plan").json() == {"exists": False}   # C9: empty is 200, still nothing visible
    _bad_shapes(s1, "POST", P + "/practice-plan")
    assert s1.post(P + "/practice-plan", json={"goals": "lose weight"}).status_code == 400
    assert s1.post(P + "/practice-plan/teleport", json={}).status_code == 404

def test_thinking_time_and_sessions(w):
    s1 = w["stu1"]
    q = s1.post(P + "/thinking-time/questions", json={"profile": {"offer": "DEMO coaching", "hours_week": 30}}).json(); assert "questions" in q
    s = s1.post(P + "/thinking-time/sessions", json={"question": "What would make next week easy?", "answers": []}).json(); assert s["id"]
    assert [x["id"] for x in s1.get(P + "/thinking-time/sessions").json()["items"]] == [s["id"]]
    assert w["stu2"].get(P + "/thinking-time/sessions").json()["items"] == []
    bl = s1.post(P + "/thinking-time/blocks", json={"items": [{"title": "Write offer", "hours": 1}], "working_hours": ["09:00", "17:00"]})
    assert bl.status_code == 200, bl.text
    _bad_shapes(s1, "POST", P + "/thinking-time/sessions")
    assert s1.post(P + "/thinking-time/blocks", json={"items": "write"}).status_code == 400

def test_positioning_creative_brief_book_challenge(w):
    s1 = w["stu1"]
    pos = s1.post(P + "/positioning", json={"member": {"offer": "DEMO 8-week strength plan", "avatar": "office workers 30-45"}}).json()
    assert "cpo" in pos and "offer" in pos
    assert s1.get(P + "/positioning").json()["member"] == "ops-stu1-a"
    assert w["stu2"].get(P + "/positioning").json() == {"exists": False}   # C9: empty is 200, still nothing visible
    cb = s1.post(P + "/creative-brief", json={"profile": {"offer": "DEMO plan", "pain": "no time to train", "avatar": "office workers"}}).json()
    assert cb["markdown"] and s1.get(P + "/creative-brief").json()["items"][0]["id"] == cb["id"]
    bf = s1.post(P + "/book-funnel", json={"member": {"book": {"title": "DEMO Book", "format": "ebook", "delivery": "email link"}}}).json()
    assert "applicability" in bf
    ch = s1.post(P + "/challenge/manifest", json={"member": {"currency": "USD", "offer_price": 1500, "promo_budget": 2000, "cash_reserve": 1500,
                                                             "prep_weeks_available": 3, "team_roles": ["host"], "audience_size": 400, "audience_stage": "beginner"},
                                                  "plan": {"format": "three_day", "pricing": "paid", "ad_budget": 200000, "target_registrations": 5000}}).json()
    assert ch["kind"] == "challenge_manifest" and ch["spend_approved"] is False
    _bad_shapes(s1, "POST", P + "/positioning")
    assert s1.post(P + "/positioning", json={"member": "me"}).status_code == 400
    assert s1.post(P + "/challenge/manifest", json={"plan": []}).status_code == 400

PROSPECT = {"name": "DEMO Fern Studio", "url": "https://fern.example/", "platform": "website",
            "facts": [{"text": "your booking page asks for a phone number before the email", "url": "https://fern.example/book", "fetched_at": 1762400000, "kind": "page", "inspected": True},
                      {"text": "the home page runs a first class free offer with no follow-up email", "url": "https://fern.example/", "fetched_at": 1762400001, "kind": "page", "inspected": True}]}

def test_cold_pitch_member_scoped_and_gated(w):
    s1 = w["stu1"]
    r = s1.post(P + "/cold-pitch", json={"prospect": PROSPECT, "member": {"business": "DEMO Harbour Growth", "offer": "set up the follow-up sequence"},
                                         "strategy": "the Free-Class Follow-Up strategy", "process": ["swap the form order", "send a three-message follow-up", "book the call"],
                                         "cta": {"ask": "Would you be open to a short call this week?"}})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert s1.get(P + f"/cold-pitch/{pid}").json()["id"] == pid
    assert w["stu2"].get(P + f"/cold-pitch/{pid}").status_code == 404                                       # cross-member
    assert w["b"].get(P + f"/cold-pitch/{pid}").status_code == 404
    assert r.json()["status"] == "ready" and r.json()["check"]["passed"]
    assert w["stu2"].post(P + f"/cold-pitch/{pid}/queue").status_code == 404
    q = s1.post(P + f"/cold-pitch/{pid}/queue").json(); _assert_gated(w, q["queue_id"])
    assert s1.get(P + f"/cold-pitch/{pid}").json()["status"] == "queued_for_approval"
    _bad_shapes(s1, "POST", P + "/cold-pitch")
    assert s1.post(P + "/cold-pitch", json={"prospect": "Fern", "process": []}).status_code == 400

# ================================================================ referrals, content, lead magnets, profile funnel, local SEO
def test_referrals_member_scoped_intro_gated(w):
    s1 = w["stu1"]
    c = s1.post(P + "/referrals/contacts", json={"name": "Dana DEMO", "how_known": "we worked together at the gym"}).json()
    assert c["name"] == "Dana DEMO"
    assert any(x["id"] == c["id"] for x in s1.get(P + "/referrals").json()["contacts"])
    it = s1.post(P + f"/referrals/contacts/{c['id']}/intro").json(); _assert_gated(w, it["queue"]["queue_id"])
    assert w["stu2"].post(P + f"/referrals/contacts/{c['id']}/intro").status_code == 404                      # cross-member
    assert w["stu2"].get(P + "/referrals").json()["contacts"] == []
    _bad_shapes(s1, "POST", P + "/referrals/contacts")
    assert s1.post(P + "/referrals/contacts", json={"name": ["Dana"]}).status_code == 400

def test_content_calendar_drafts_only(w):
    s1 = w["stu1"]
    cal = s1.post(P + "/content/calendar", json={"days": 7, "networks": ["instagram"], "member": {"offer": "DEMO plan", "avatar": "busy dads"}}).json()
    assert cal["calendar"].startswith("cal_") and "markdown" in cal
    from operator_ai import tenancy, db
    with tenancy.use(w["ta"]):
        rows = db.q("SELECT status, decided FROM queue WHERE agent='content_calendar'")
    assert len(rows) == cal["queued"] and all(r["status"] in ("pending", "blocked_guardrail") and r["decided"] is None for r in rows)
    assert s1.get(P + "/content/calendars").json()["items"][0]["ref"] == cal["calendar"]
    assert w["stu2"].get(P + "/content/calendars").json()["items"] == []
    assert s1.post(P + "/content/calendar", json={"networks": "instagram"}).status_code == 400

def test_lead_magnets_member_scoped_never_delivered(w):
    s1 = w["stu1"]
    a = s1.post(P + "/lead-magnets/assets", json={"magnet": "checklist", "title": "DEMO checklist", "tier": "quick_resource", "location": "https://demo.invalid/c.pdf"}).json()
    assert a["status"] == "unverified"
    cap = s1.post(P + "/lead-magnets/checklist/captures", json={"recipient": "lead@example.com", "source": "opt_in_form",
                                                               "consent": {"given": True, "text": "Send me the checklist (DEMO)", "pre_ticked": False}}).json()
    assert cap["ok"] and cap["status"] == "captured"
    f = s1.post(P + f"/lead-magnets/captures/{cap['capture_id']}/fulfil", json={"integration": {"available": True, "transport": "live"}}).json()
    assert f["status"] in ("BLOCKED", "saved_to_leads") and not f.get("queue_id")                            # unverified asset: nothing offered or sent
    assert w["stu2"].get(P + f"/lead-magnets/captures/{cap['capture_id']}").status_code == 404
    assert w["stu2"].post(P + f"/lead-magnets/captures/{cap['capture_id']}/fulfil", json={}).status_code == 404
    assert s1.post(P + "/lead-magnets/checklist/paths", json={"channel": "email"}).status_code == 403          # path approval is the owner's
    assert s1.post(P + "/lead-magnets/assets", json={"magnet": "x", "title": "x", "tier": "mega", "location": "x"}).status_code == 400
    _bad_shapes(s1, "POST", P + "/lead-magnets/assets")

def test_profile_funnel_observations_member_scoped(w):
    s1 = w["stu1"]
    o = s1.post(P + "/profile-funnel/observations", json={"competitor": "DEMO Rival", "change": "new free trial offer", "url": "https://rival.example/",
                                                          "observed_at": "2026-11-01", "source_text": "Start your free 7-day trial today", "quote": "free 7-day trial"})
    assert o.status_code == 200, o.text
    assert len(s1.get(P + "/profile-funnel/observations").json()["items"]) == 1
    assert w["stu2"].get(P + "/profile-funnel/observations").json()["items"] == []
    al = s1.post(P + "/profile-funnel/align", json={"member": {"industry": "fitness", "offer": "DEMO plan"}}); assert al.status_code == 200, al.text
    assert s1.post(P + "/profile-funnel/engagement", json={"engagement": "liked"}).status_code == 400

def test_local_seo_member_scoped(w):
    s1 = w["stu1"]
    facts = {"business_name": "Harrow Heat (DEMO)", "services": ["Boiler installation"],
             "coverage": [{"name": "Harrow", "evidence": ["Our two engineers are based in Pinner, ten minutes from Harrow town centre.",
                                                          "We completed boiler installs in HA1 and HA2 flats and terraces throughout 2025."], "demand": "11 enquiries (DEMO)"}],
             "capacity": "2 engineers", "address": {"line": "12 Demo Road, Pinner", "location": "Pinner", "verified": True, "source": "lease"}}
    r = s1.post(P + "/local-seo/plans", json={"facts": facts, "pairs": [["Harrow", "Boiler installation"]]})
    assert r.status_code == 200, r.text
    m = r.json(); assert m["gate_approved"] is False and m["drafts"][0]["indexability"]["gate_approved"] is False
    assert s1.get(P + f"/local-seo/plans/{m['id']}").json()["id"] == m["id"]
    assert w["stu2"].get(P + f"/local-seo/plans/{m['id']}").status_code == 404
    assert s1.post(P + "/local-seo/plans", json={"facts": facts, "pairs": [["Harrow", "Boiler installation"]], "gate": True}).status_code == 403
    assert s1.post(P + "/local-seo/plans", json={"facts": facts, "pairs": "Harrow"}).status_code == 400

# ================================================================ migration, fulfilment, community, cohort, SOP, grok
def test_migration_plan_dry_run_apply_gated(w):
    a = w["a"]
    pl = a.post(P + "/migration/plans", json={"demo": True}).json(); assert pl["kind"] == "migration_plan"
    dr = a.post(P + f"/migration/plans/{pl['id']}/dry-run", json={"demo_snapshot": True}).json(); assert "ok" in dr
    ap = a.post(P + f"/migration/plans/{pl['id']}/approve", json={"authority": "DEMO owner", "builder_clearance": True, "backup_verified": True,
                                                                  "rollback_acknowledged": True}).json()
    assert ap["approved_by"] == "ops-boss-a"
    out = a.post(P + f"/migration/plans/{pl['id']}/apply").json()
    assert dr["ok"] is True and out["status"] == "action_list" and out["actions"] > 0 and out["network"].startswith("none")
    _assert_gated(w, out["queue"]["queue_id"])
    assert a.get(P + f"/migration/plans/{pl['id']}").json()["status"] == "queued_for_builder"
    pl2 = a.post(P + "/migration/plans", json={"demo": True}).json()
    a.post(P + f"/migration/plans/{pl2['id']}/dry-run", json={"demo_snapshot": True})
    a.post(P + f"/migration/plans/{pl2['id']}/approve", json={"authority": "DEMO owner", "builder_clearance": False, "backup_verified": True, "rollback_acknowledged": True})
    ref = a.post(P + f"/migration/plans/{pl2['id']}/apply").json()
    assert ref["status"] == "refused" and ref["queue"] is None and any("Builder clearance" in x for x in ref["reasons"])   # no clearance: nothing queued
    assert w["coach"].get(P + "/migration/plans").status_code == 403
    assert w["b"].get(P + f"/migration/plans/{pl['id']}").status_code == 404
    assert a.post(P + f"/migration/plans/{pl['id']}/dry-run", json={"snapshot": "all"}).status_code == 400
    _bad_shapes(a, "POST", P + "/migration/plans")

def test_fulfilment_state(w):
    c = w["coach"]
    r = c.post(P + "/fulfilment/clients/cl9/plan", json={}); assert r.status_code == 200, r.text
    t = c.get(P + "/fulfilment/clients/cl9").json(); assert t["tasks"]
    tid = t["tasks"][0]["id"]
    done = c.post(P + f"/fulfilment/tasks/{tid}/complete", json={}).json()
    assert done["state"] == "blocked" and done["blocked_reason"]                                                # no artifact + readback: never green
    assert c.get(P + f"/fulfilment/tasks/{tid}").json()["state"] == "blocked"                                  # persisted
    assert w["b"].get(P + f"/fulfilment/tasks/{tid}").status_code == 404
    assert w["stu1"].get(P + "/fulfilment/clients/cl9").status_code == 403
    assert c.post(P + "/fulfilment/clients/cl9/plan", json={"tasks": "all"}).status_code == 400

def test_community_drafts_gated(w):
    a = w["a"]
    d = a.post(P + "/community/drafts", json={"account": "skool-demo", "channel": "general", "text": "DEMO: this week's Q&A thread is open for questions."}).json()
    assert d["status"] == "queued (not posted)"; _assert_gated(w, d["queue_id"])
    live = a.post(P + "/community/drafts", json={"account": "skool-demo", "channel": "general", "text": "DEMO: join me live on Thursday at 7pm for a Q&A call."}).json()
    assert live["queue_id"] is None and live["status"].startswith("needs_confirmation")                     # a promise of a live event waits for the owner
    man = a.get(P + "/community/manifest", params={"account": "skool-demo", "channel": "general"}).json()
    assert json.dumps(man).count(w["ta"]) >= 1
    assert w["tb"] not in json.dumps(man)
    assert w["coach"].post(P + "/community/drafts", json={}).status_code == 403
    assert a.post(P + "/community/moderation-preview", json={"account": "a", "channel": "c", "report": "spam", "rules": []}).status_code == 400

def test_cohort_sop_grok(w):
    c = w["coach"]
    r = c.post(P + "/cohort-economics/readiness", json={"cohort": dict(cohort_id="DEMO-A", currency="usd", window_days=30, ad_cost=6000, settled_cash=30000,
                                                                       receivables=4000, refunds=1500, cogs=3000, fees=900, fixed_opex=8000, cash_cycle_days=14,
                                                                       cash_on_hand=20000, credit_limit=5000, team_capacity={"max": 120, "current": 60}, intent="growth")})
    assert r.status_code == 200, r.text and "readiness" in r.json()
    assert w["stu1"].post(P + "/cohort-economics/readiness", json={}).status_code == 403
    assert c.post(P + "/cohort-economics/readiness", json={"cohort": {"nonsense": 1}}).status_code == 400
    wf = w["stu1"].get(P + "/sop/workflows").json()["items"]; assert wf
    assert w["stu1"].get(P + f"/sop/workflows/{wf[0]['workflow']}").status_code == 200
    assert w["stu1"].get(P + "/sop/workflows/no-such-flow").status_code == 404
    assert w["a"].get(P + "/grok-parity").status_code == 403   # C7 (248be6d9 retest): member workspaces never read the internal stack page
    assert c.get(P + "/grok-parity").status_code == 403
    assert w["a"].get(P + "/ai-budget").status_code == 403 and c.get(P + "/ai-budget").status_code == 403   # E3: owner panel is platform-owner only

def test_member_workspaces_reach_ops_but_never_the_owner_error_log(w):
    from operator_ai import app as A
    assert A.client_path_ok("/api/ops/practice-plan") and A.client_path_ok("/api/ops/rev-share/agreements")
    assert not A.client_path_ok("/api/ops/errors")
    assert not A.client_path_ok("/api/ops/grok-parity")
    assert w["a"].get("/api/ops/errors").status_code == 403

def test_signed_out_is_401(w):
    assert TestClient(w["app"]).get(P + "/rev-share/agreements").status_code == 401
    assert TestClient(w["app"]).get(P + "/practice-plan").status_code == 401

# ================================================================ chat tools
class _Turn:
    def __init__(self, text=""): self.user_text, self.events, self.said = text, [], []
    def step(self, sid, **kw): self.events.append({"t": "step", **kw})
    def emit(self, ev, save=True): self.events.append(ev)
    def say(self, s): self.said.append(s)

def test_chat_tools_registered_routed_and_role_checked(w):
    from operator_ai import agent, chat_ops_tools as CT, tenancy, db
    assert CT.register() is True and "ops_practice_plan" in agent.TOOLS and agent.LABELS["ops_rev_share"] == "Rev-share agreements"
    stu = {"username": "ops-stu1-a", "role": "student"}; boss = {"username": "ops-boss-a", "role": "owner"}
    plan, how = CT.route("show me my practice plan", None, stu); assert how == "ops" and plan["calls"][0]["tool"] == "ops_practice_plan"
    assert CT.route("show our rev-share agreements", None, stu) is None                                      # owner-only view never routed for a student
    assert CT.route("show our rev-share agreements", None, boss)[0]["calls"][0]["tool"] == "ops_rev_share"
    with tenancy.use(w["ta"]):
        t = _Turn(); r = agent.TOOLS["ops_practice_plan"](t, "s1", {}, stu)
        assert r["final"] and "cancelled" in t.said[0]
        t = _Turn(); r = agent.TOOLS["ops_rev_share"](t, "s2", {}, stu)
        assert r.get("refused") and not any("DEMO Client Co" in s for s in t.said)
        t = _Turn(); agent.TOOLS["ops_rev_share"](t, "s3", {}, boss); assert "DEMO Client Co" in t.said[0]
        t = _Turn(); agent.TOOLS["ops_practice_plan"](t, "s4", {}, {"username": "ops-stu2-a", "role": "student"})
        assert "don't have a practice plan" in t.said[0]                                                      # another member's plan is not theirs
    assert "ops_rev_share" in CT.doc(owner=True) and "ops_rev_share" not in CT.doc(owner=False)
