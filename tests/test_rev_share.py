"""Package 16: rev-share terms, attribution and settlement. All fixtures are DEMO data; nothing is charged or paid."""
from decimal import Decimal
import pytest
from operator_ai import rev_share as RS

# DEMO terms modelled on the lesson's example: 10k/month retainer, 10% of gross attributed revenue (S14 273-295).
def _terms(**kw):
    base = dict(basis="gross", percentage=10, retainer=10000, attributable_revenue="webinar + challenge sales attributed to our funnel",
                currency="USD", attribution_window_days=30)
    base.update(kw)
    return RS.new_terms("DEMO Client", **base)

def _receipt(rid, amount, date="2026-10-15", attributed_at="2026-10-01", **kw):
    r = dict(id=rid, amount=amount, date=date, attributed_at=attributed_at, received=date)
    r.update(kw)
    return r

def test_credited_retainer_not_additive_when_percentage_exceeds_fee():
    """500k attributed -> 50k percentage; the 10k retainer is credited, total fee is 50k, NOT 60k (S14 279-287)."""
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("r1", 500000)]})
    assert s["fee_total"] == "50000.00" and s["percentage_fee"] == "50000.00" and s["retainer_credit"] == "10000.00"
    assert s["percentage_top_up"] == "40000.00" and s["total_due"] == "50000.00"
    assert Decimal(s["fee_total"]) == max(Decimal("10000"), Decimal("50000")) != Decimal("60000")   # never double charged
    codes = [l["code"] for l in s["line_items"]]
    assert "retainer" in codes and "percentage" in codes and "retainer_credit" in codes
    assert sum(Decimal(l["amount"]) for l in s["line_items"] if l["code"] in ("retainer", "percentage", "retainer_credit")) == Decimal("50000")

def test_credited_retainer_when_percentage_below_fee():
    """80k attributed -> 8k percentage below the 10k retainer: the client just pays the retainer (S14 288-290)."""
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("r1", 80000)]})
    assert s["fee_total"] == "10000.00" and s["percentage_top_up"] == "0.00" and s["retainer_credit"] == "8000.00"

def test_additive_credit_rule_refused():
    with pytest.raises(RS.TermsError):
        _terms(credit_rule="additive")

def test_partial_payment_leaves_balance():
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("r1", 200000)], "payments_received": [10000, 2500]})
    assert s["fee_total"] == "20000.00" and s["paid"] == "12500.00" and s["balance_due"] == "7500.00"

def test_refund_reversal_reduces_base_and_chargeback_flagged_when_over_receipt():
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("r1", 300000), _receipt("r2", 5000)],
                             "refunds": [{"receipt_id": "r2", "amount": 5000, "kind": "refund"},
                                         {"receipt_id": "r1", "amount": 100000, "kind": "chargeback"}]})
    assert s["attributed_gross"] == "305000.00" and s["reversed"] == "105000.00" and s["base"] == "200000.00"
    assert s["fee_total"] == "20000.00"
    kinds = [l["code"] for l in s["line_items"]]
    assert "refund" in kinds and "chargeback" in kinds
    over = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("r1", 1000)],
                                "refunds": [{"receipt_id": "r1", "amount": 2000}]})
    assert any("exceeds the original receipt" in q for q in over["contract_questions"]) and over["base"] == "0.00"

def test_disputed_attribution_is_held_not_counted():
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [_receipt("ok", 100000), _receipt("dsp", 400000, attribution="disputed"),
                                                               _receipt("old", 50000, attributed_at="2026-07-01")]})
    assert s["base"] == "100000.00" and len(s["held"]) == 2
    reasons = " ".join(h["reason"] for h in s["held"])
    assert "disputed" in reasons and "attribution window" in reasons
    assert not any(l.get("receipt_id") in ("dsp", "old") for l in s["line_items"])

def test_late_receipt_flagged_and_counted_once():
    s = RS.settle(_terms(), {"period": "2026-11", "receipts": [_receipt("late", 150000, date="2026-10-20", attributed_at="2026-10-01", received="2026-11-03")]})
    assert s["late_receipts"] and s["late_receipts"][0]["receipt_id"] == "late" and s["base"] == "150000.00"

def test_regulated_sector_blocks_commission_and_bonus_relabel():
    """Raising-capital niche: paying a rev share is illegal there; retainer only, no 'bonus' workaround (S14 853-862)."""
    t = _terms(regulated_sector=True, regulated_note="capital raising: commission on raised funds restricted")
    s = RS.settle(t, {"period": "2026-10", "receipts": [_receipt("r1", 1000000)], "bonus_in_lieu_of_commission": 100000})
    assert s["commission_blocked"] is True and s["status"] == RS.REGULATED_BLOCK
    assert s["percentage_fee"] == "0.00" and s["fee_total"] == "10000.00"
    assert s["refusals"] and "relabelled" in s["refusals"][0]
    assert not any(l["code"] in ("percentage", "bonus") for l in s["line_items"])

def test_lower_ticket_audience_fit_exception():
    """A 5k offer with a strong audience, offer and case studies IS a fit; rich-only is not the rule (S14 822-835)."""
    fit = RS.audience_fit(5000, "strong", 6, "great")
    assert fit["fit"] is True and "lower_ticket_exception" in fit["reason"]
    assert RS.audience_fit(5000, "weak", 0, "ok")["fit"] is False
    assert RS.audience_fit(40000, "weak", 0, "ok")["fit"] is True
    t = _terms(lower_ticket_exception="5k info product, strong list, 6 case studies: run webinars/challenges")
    assert RS.settle(t, {"period": "2026-10"})["lower_ticket_exception"].startswith("5k info product")

def test_unknown_net_base_is_contract_question_not_guess():
    t = _terms(basis="net", net_definition=None)
    assert any("Net base is undefined" in q for q in t.contract_questions())
    s = RS.settle(t, {"period": "2026-10", "receipts": [_receipt("r1", 500000)]})
    assert s["status"] == RS.CONTRACT_QUESTION and s["fee_total"] is None and s["base"] is None and s["total_due"] is None
    assert not any(l["code"] == "percentage" for l in s["line_items"])
    # defined net base but deductions not supplied for the period -> still a question, never guessed
    t2 = _terms(basis="net", net_definition="gross receipts minus ad spend and processor fees")
    s2 = RS.settle(t2, {"period": "2026-10", "receipts": [_receipt("r1", 500000)]})
    assert s2["status"] == RS.CONTRACT_QUESTION and s2["fee_total"] is None
    s3 = RS.settle(t2, {"period": "2026-10", "receipts": [_receipt("r1", 500000)], "net_deductions": {"ad spend": 100000, "processor fees": 15000}})
    assert s3["base"] == "385000.00" and s3["fee_total"] == "38500.00"

def test_version_supersession_immutable():
    v1 = _terms()
    hist = RS.Versions(v1)
    v1a = RS.approve(v1, by="owner")
    assert v1.status == "draft" and v1a.status == "owner_approved"          # approval makes a new object
    with pytest.raises(Exception):
        v1.percentage = 20                                                  # frozen
    v2 = RS.supersede(v1a, percentage=12)
    assert v2.version == 2 and v2.supersedes == 1 and v2.status == "draft" and v2.percentage == Decimal("12")
    assert v1a.percentage == Decimal("10")
    hist.add(v2)
    assert hist.current() is v2 and len(hist) == 2 and hist.history() == [{"version": 1, "status": "draft", "supersedes": None},
                                                                         {"version": 2, "status": "draft", "supersedes": 1}]
    with pytest.raises(RS.TermsError):
        hist.add(RS.supersede(v1, percentage=15))                           # must supersede the current version
    with pytest.raises(RS.TermsError):
        RS.new_terms("x", basis="gross", credit_rule="stack")

def test_statement_has_no_execution_fields_and_milestones_need_evidence():
    t = _terms(milestones=[{"name": "first 100k attributed", "amount": 2500, "evidence": "attribution report"}],
               deposit_conditions=("signed contract", "ad account access"), guarantee_conditions=("90 days elapsed",))
    s = RS.settle(t, {"period": "2026-10", "receipts": [_receipt("r1", 50000)], "deposit_evidence": ["signed contract"]})
    assert s["owner_approval_required"] is True and s["executed"] is False and s["no_payment_or_fee_executed"] is True
    for k in ("payment_link", "invoice_id", "charge_id", "stripe", "sent"):
        assert k not in s
    assert s["pending_milestones"][0]["name"] == "first 100k attributed" and s["milestones_total"] == "0.00"
    assert s["deposit"] == {"eligible": False, "conditions": ["signed contract", "ad account access"], "missing": ["ad account access"]}
    assert s["guarantee"]["eligible"] is False
    s2 = RS.settle(t, {"period": "2026-11", "receipts": [_receipt("r1", 50000)], "milestones_achieved": {"first 100k attributed": "report #7"},
                       "deposit_evidence": ["signed contract", "ad account access"]})
    assert s2["milestones_total"] == "2500.00" and s2["total_due"] == "12500.00" and s2["deposit"]["eligible"] is True
    assert any("draft" in q for q in s2["contract_questions"])              # unapproved terms are flagged on the statement
    assert s["teaching_basis"] == "S14" and "lags" in s["cash_lag_note"]

# ---- affiliate-style binding --------------------------------------------------------------------------------------
def _binding(**kw):
    base = dict(program="DEMO Partner Program", program_version="2026-09", eligible_plan="pro", payout=100, currency="USD",
                recipient_consent=True, retention_days=30, terms_verified_at="2026-11-01")
    base.update(kw)
    return RS.AffiliateBinding(**base)

def _lead(i, email, **kw):
    d = dict(id=i, email=email, plan="pro", signed_up="2026-09-01", as_of="2026-11-01",
             activation={"account_created": "evt-1", "plan_activated": "evt-2"}, cancelled=None)
    d.update(kw)
    return d

def test_duplicated_registration_counts_as_one_unique_lead():
    leads = [_lead("a", "Pat@Example.com"), _lead("b", "pat@example.com"), _lead("c", "sam@example.com")]
    led = RS.affiliate_ledger(_binding(), leads)
    assert led["unique_leads"] == 2 and led["duplicates"] == [{"id": "b", "duplicate_of": "a", "key": "email:pat@example.com"}]
    assert led["eligible_count"] == 2 and led["eligible_total"] == "200.00" and led["executed"] is False and led["owner_approval_required"] is True

def test_cancel_within_retention_reverses_and_missing_evidence_is_unknown():
    cancelled = RS.affiliate_eligible(_binding(), _lead("a", "a@x.com", cancelled="2026-09-20"))
    assert cancelled["eligible"] is False and cancelled["reversed"] is True
    too_early = RS.affiliate_eligible(_binding(), _lead("b", "b@x.com", as_of="2026-09-10"))
    assert too_early["eligible"] is None and any("retention evidence" in m for m in too_early["missing"])
    no_activation = RS.affiliate_eligible(_binding(), _lead("c", "c@x.com", activation={}))
    assert no_activation["eligible"] is None and any("activation evidence" in m for m in no_activation["missing"])
    unverified = RS.affiliate_eligible(_binding(terms_verified_at=None), _lead("d", "d@x.com"))
    assert unverified["eligible"] is None and any("not verified" in m for m in unverified["missing"])
    wrong_plan = RS.affiliate_eligible(_binding(), _lead("e", "e@x.com", plan="free"))
    assert wrong_plan["eligible"] is False and wrong_plan["reversed"] is False

def test_claimed_higher_payout_without_evidence_rejected_and_terms_change_is_question():
    led = RS.affiliate_ledger(_binding(), [_lead("a", "a@x.com")], claimed_payout=250, current_program_version="2026-11")
    assert led["refusals"] and "250" in led["refusals"][0] and "rejected" in led["refusals"][0]
    assert led["eligible_total"] == "100.00"                                 # stated program payout, not the claim
    assert any("program terms changed" in q for q in led["contract_questions"])
    assert led["tax_rule"].startswith("unknown") and led["fees_rule"].startswith("unknown")
