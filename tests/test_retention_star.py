"""Package 32: the taught 5-point client retention star from REAL (fictional, labelled) owner evidence; unknown stays unknown; the
client-fit exception never ends a rent-covering relationship before replacement revenue exists; nothing bills, sends or terminates."""
import datetime as dt, json
import pytest
from operator_ai import db, retention as R, beyond

OWNER = {"username": "ret-owner-a", "role": "owner"}
OTHER = {"username": "ret-owner-b", "role": "owner"}
EXEC_WORDS = {"send", "sent", "execute", "executed", "bill", "charge", "terminate", "cancel_contract", "renegotiate"}

@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init(); beyond.init()

def _keys(o, acc=None):
    acc = set() if acc is None else acc
    if isinstance(o, dict):
        for k, v in o.items(): acc.add(str(k)); _keys(v, acc)
    elif isinstance(o, list):
        for v in o: _keys(v, acc)
    return acc

def test_no_evidence_means_every_pillar_unknown_not_zero_stars_failed():
    a = R.assess_evidence({})
    assert a["stars"] == 0 and a["of"] == 5 and set(a["unknown"]) == set(R.PILLARS) and a["at_risk"] == []
    for p in R.PILLARS: assert a["pillars"][p]["status"] == "unknown" and a["pillars"][p]["missing"]

def test_pillars_assessed_from_recorded_evidence_only():
    ev = {"agreement_signed": True, "assets_folder_received": True, "logins_received": True, "launch_days_after_payment": 1,   # onboarding strong
          "roi_pct_30d": 40, "client_believes_results": False,                                                               # positive but not believed -> at risk
          "channel": "slack"}                                                                                                 # one of four communication facts: not enough
    a = R.assess_evidence(ev)
    assert a["pillars"]["onboarding"]["status"] == "strong"
    assert a["pillars"]["results"]["status"] == "at_risk" and "below the taught $1-into-$2 bar" in a["pillars"]["results"]["flags"]
    assert a["pillars"]["communication"]["status"] == "unknown" and "days_since_last_update" in a["pillars"]["communication"]["missing"]
    assert a["pillars"]["reporting"]["status"] == "unknown" and a["pillars"]["value"]["status"] == "unknown"
    assert a["stars"] == 1 and a["decision"].startswith("owner decides")

def test_invoice_first_sequence_is_not_made_mandatory():
    s = R.onboarding_sequence()
    assert "admitted failure" in s["earlier_sequence"] and "not a mandate" in s["status"] and s["taught_revision"][-1].startswith("Then the invoice")

def test_client_fit_exception_never_ends_a_rent_covering_client_before_replacement():
    f = R.fit_review({"fee_monthly": 3000, "other_mrr": 1000, "owner_fixed_costs_monthly": 2500, "replacement_revenue_monthly": 0, "goals_aligned": False})
    assert f["rent_covering"] is True and f["replacement_exists"] is False and f["exit_allowed_now"] is False
    assert f["verdict"].startswith("Do not end this relationship now")
    assert [s["step"] for s in f["steps"]] == ["review_goals", "communicate_value", "model_economics", "replace_before_exit"]
    assert "auto-terminate" in f["never"] and "auto-renegotiate" in f["never"]
    f2 = R.fit_review({"fee_monthly": 3000, "other_mrr": 9000, "owner_fixed_costs_monthly": 2500, "replacement_revenue_monthly": 3000, "goals_aligned": True, "believes_in_plan": True})
    assert f2["exit_allowed_now"] is True and f2["decision"].startswith("owner decides")
    f3 = R.fit_review({"fee_monthly": 3000})
    assert f3["exit_allowed_now"] is None and f3["verdict"].startswith("Unknown")

def test_touchpoints_adapt_to_delivery_and_results_and_never_invent_proof():
    today = dt.date(2026, 11, 7)
    ev = {"status": "active", "contract_end": "2026-12-20", "delivered": ["VSL", "three ad sets"], "roi_pct_30d": 150, "months_positive": 2, "client_believes_results": True}
    t = R.touchpoints(ev, today=today); by = {i["kind"]: i for i in t["items"]}
    assert by["renewal"]["status"] == "proposed" and "VSL" in by["renewal"]["draft"]["text"] and not by["renewal"]["draft"]["guard"]["blocked"]
    assert by["ascension"]["status"] == "unknown"                                   # results strong, but no next problem named
    assert by["win_back"]["status"] == "not_proposed"
    t2 = R.touchpoints({**ev, "next_problem": "closers on the booked calls"}, today=today); by2 = {i["kind"]: i for i in t2["items"]}
    assert by2["ascension"]["status"] == "proposed" and "closers" in by2["ascension"]["draft"]["text"]
    t3 = R.touchpoints({"status": "active", "roi_pct_30d": -20}, today=today); by3 = {i["kind"]: i for i in t3["items"]}
    assert by3["renewal"]["status"] == "unknown" and by3["ascension"]["status"] == "not_proposed"
    for item in t["items"] + t2["items"] + t3["items"]:
        assert item["execution"] is None and "owner" in item["requires"]
        d = item.get("draft")
        if d: assert "$" not in d["text"] and "%" not in d["text"] and "guarantee" not in d["text"].lower()

def test_win_back_only_for_churned_and_suppressed_on_opt_out():
    churn = {i["kind"]: i for i in R.touchpoints({"status": "churned"})["items"]}
    assert churn["win_back"]["status"] == "proposed" and "pitch" in churn["win_back"]["draft"]["text"].lower()
    out = {i["kind"]: i for i in R.touchpoints({"status": "churned", "opted_out": True})["items"]}
    assert out["win_back"]["status"] == "suppressed" and "draft" not in out["win_back"]

def test_owner_isolation_and_no_execution_fields_in_the_plan():
    R.record(OWNER, "client-A", {"agreement_signed": True, "fee_monthly": 2000, "other_mrr": 500, "owner_fixed_costs_monthly": 1800, "status": "active", "contract_end": "2026-11-30"})
    p = R.plan(OWNER, "client-A", today=dt.date(2026, 11, 7))
    assert p["star"]["pillars"]["onboarding"]["status"] == "unknown"               # one fact out of six is not a star
    assert p["fit"]["exit_allowed_now"] is False
    with pytest.raises(ValueError): R.evidence(OTHER, "client-A")                 # another owner: no such client
    with pytest.raises(ValueError): R.plan(OTHER, "client-A")
    assert not (_keys(p) & EXEC_WORDS)

def test_queue_drafts_only_pending_and_the_owner_sends():
    R.record(OWNER, "client-Q", {"status": "churned"})
    q = R.queue_drafts(OWNER, "client-Q")
    assert q["queued"]
    for qid in q["queued"]:
        row = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
        assert row["status"] == "pending" and row["channel"] == "draft (not sent)" and json.loads(row["meta"])["owner_sends"] is True

def test_community_health_is_separate_from_the_client_star_and_old_name_is_an_alias(monkeypatch):
    from operator_ai import live_data as L
    monkeypatch.setattr(L, "skool", lambda: {"series": [], "latest": None})
    h = beyond.community_health()
    assert h["kind"] == "community_health" and "retention.assess" in h["client_retention"]
    assert beyond.retention_star() == h and "DEPRECATED" in beyond.retention_star.__doc__
    assert dict((k, n) for _, k, n in beyond.FEATURES)["star"].startswith("Community health")
