"""Addendum section 15 / Packages 06, 16, 31, 33, 49, 54: exact money, explicit currency/period, documented rounding, unknowns, the four
source-arithmetic corrections, dimensional checks, capacity ceilings, terms/settlement and the AI ledger's exact accumulation.
Everything is offline, deterministic and CONTROLLED (fixtures labelled DEMO); nothing is charged, paid or sent."""
import json
from decimal import Decimal

import pytest

from operator_ai import money as MN, cohort_economics as CE, capacity_model as CM, rev_share as RS, funnel_math as FM, reporting as RP
from operator_ai import ad_strategies as AS, ai_ledger as L
from operator_ai.config import brand
from tests import _spend_fixture as F


# ---------------------------------------------------------------- the four corrections
def test_minimum_roas_correction_200k_and_4x_not_133k():
    r = MN.minimum_roas_correction(100_000, 50_000, 0.25, "USD")
    assert r["required_revenue"] == Decimal("200000.00") and r["minimum_roas"] == Decimal("4.00")
    assert r["profit_at_required"] == Decimal("50000.00") and r["profit_pct"] == Decimal("25.0")
    assert r["source_claim"]["required_revenue"] == 133_333 and r["source_claim"]["profit_at_claim"] == Decimal("-16667.00")   # the source figure is a loss
    assert "200,000" in r["explanation"] and "only covers the non-ad costs" in r["explanation"] and r["label"].startswith(brand()) and "not attributed to its author" in r["label"]
    assert CE.minimum_roas(100_000, 50_000, 25)["required_revenue"] == 200_000            # the cohort model agrees, percent input accepted


def test_ten_to_fifteen_percent_is_fifty_percent_relative_not_double_cash():
    r = MN.relative_uplift(10, 15, base_cash=20_000)
    assert r["points"] == 5 and r["relative_pct"] == Decimal("50.00") and r["cash_multiplier_all_else_equal"] == Decimal("1.5000")
    assert r["doubles_cash"] is False and r["cash_after"] == Decimal("30000.00") and r["is_projection"] is True
    assert "not double" in r["explanation"]
    z = MN.relative_uplift(0, 5); assert z["relative_pct"] == MN.UNKNOWN and "undefined" in z["explanation"]


def test_seven_percent_of_a_million_is_70k_a_year_not_7k_a_month():
    r = MN.annual_rate_amount(7, 1_000_000, "USD", source_monthly_claim=7000)
    assert r["annual"] == Decimal("70000.00") and r["monthly_equivalent"] == Decimal("5833.33")
    assert "not 7,000.00 a month" in r["explanation"] and "84,000.00 a year" in r["explanation"]
    assert r["compounding_assumed"] is False and "tax" in r["not_included"] and r["is_projection"] is True


def test_deposit_is_collected_cash_not_settled_contract_value():
    r = MN.deposit_settlement(2000, 10_000, "GBP")
    assert r["collected"] == r["settled"] == Decimal("2000.00") and r["receivable"] == Decimal("8000.00") and r["contract_value"] == Decimal("10000.00")
    assert r["fully_settled"] is False and "not cash" in r["explanation"]
    assert MN.deposit_settlement(2000, 10_000, refunded=500)["collected"] == Decimal("1500.00")
    with pytest.raises(MN.MoneyError): MN.deposit_settlement(12_000, 10_000)


# ---------------------------------------------------------------- representation and rounding
def test_floats_parse_exactly_and_never_accumulate_binary_error():
    assert MN.D(0.1) + MN.D(0.2) == Decimal("0.3")                     # 0.1 + 0.2 != 0.30000000000000004
    assert MN.total([0.1] * 10, "GBP").amount == Decimal("1.0")
    assert MN.D("£1,234.50") == Decimal("1234.50")
    for bad in (float("nan"), float("inf"), True, "abc"):
        with pytest.raises(MN.MoneyError): MN.D(bad)


def test_rounding_is_half_even_once_at_the_edge_and_minor_units_are_integers():
    assert MN.q("2.665", "GBP") == Decimal("2.66") and MN.q("2.675", "GBP") == Decimal("2.68")   # banker's rounding, documented
    assert MN.to_minor("12.345", "GBP") == 1234 and MN.to_minor("12.355", "GBP") == 1236
    assert MN.to_minor("1500", "JPY") == 1500 and MN.to_minor("1.2345", "KWD") == 1234             # currency minor exponents
    assert MN.from_minor(1999, "GBP") == Decimal("19.99")
    assert "ROUND_HALF_EVEN" in MN.ROUNDING_NOTE


def test_allocation_sums_exactly_to_the_total():
    parts = MN.allocate("50", 3, "GBP")
    assert parts == [Decimal("16.67"), Decimal("16.67"), Decimal("16.66")] and sum(parts) == Decimal("50.00")
    w = MN.allocate("100", [50, 30, 20], "USD"); assert w == [Decimal("50.00"), Decimal("30.00"), Decimal("20.00")]
    odd = MN.allocate("0.05", 3, "GBP"); assert sum(odd) == Decimal("0.05") and sorted(odd) == [Decimal("0.01"), Decimal("0.02"), Decimal("0.02")]


def test_ceiling_integer_targets_are_exact():
    assert MN.ceil_int(Decimal(21) * 100 / Decimal(35)) == 60 and MN.ceil_int("9.0001") == 10 and MN.ceil_int(3) == 3
    import math
    assert math.ceil(21 / (35 / 100)) == 61                              # the binary-float bug this replaces (60.00000000000001)
    m = CM.build({"goal_revenue": 21000, "price": 1000, "close_pct": 35, "show_pct": 60, "booking_pct": 100, "qualified_pct": 100})
    assert m["demand"]["sales"] == 21 and m["demand"]["calls_held"] == 60 and m["demand"]["calls_booked"] == 100


# ---------------------------------------------------------------- currency, period, unknowns, dimensions
def test_currency_and_period_mismatch_are_refused_never_converted():
    gbp, usd = MN.M(10, "GBP"), MN.M(10, "USD")
    with pytest.raises(MN.CurrencyMismatch): gbp + usd
    with pytest.raises(MN.CurrencyMismatch): gbp < usd
    with pytest.raises(MN.CurrencyMismatch): MN.total([gbp, usd], "GBP")
    with pytest.raises(MN.PeriodMismatch): MN.M(100, "GBP", "monthly") + MN.M(100, "GBP", "annual")
    assert MN.M(1200, "GBP", "annual").per_period("monthly").amount == 100
    with pytest.raises(MN.PeriodMismatch): MN.M(500, "GBP").per_period("monthly")          # one-time is not recurring
    with pytest.raises(MN.MoneyError): MN.M(5, "")
    a = CE.CohortModel(cohort_id="uk", currency="GBP", window_days=30, ad_cost=1000, settled_cash=4000)
    b = CE.CohortModel(cohort_id="us", currency="USD", window_days=30, ad_cost=1000, settled_cash=4000)
    cmp_ = CE.compare_cohorts(a, b); assert cmp_["totals_comparable"] is False and "not converted" in cmp_["notes"][0]


def test_unknown_stays_unknown():
    assert MN.Du("unknown") == MN.UNKNOWN and MN.Du(None) == MN.UNKNOWN
    assert MN.div(10, 0) == MN.UNKNOWN and MN.div("unknown", 5) == MN.UNKNOWN
    assert MN.total([10, "unknown"], "GBP") == MN.UNKNOWN and MN.q("unknown") == MN.UNKNOWN
    with pytest.raises(MN.MoneyError): MN.to_minor("unknown", "GBP")
    p = MN.projection(MN.D(30000), ["close rate 15% (planning target)"])
    assert p["kind"] == "projection" and p["achieved"] is False and "not a result" in p["note"]


def test_dimensional_consistency():
    cash_per_call = MN.Qty.of(30000, money=1) / MN.Qty.of(20, call=1)
    cost_per_call = MN.Qty.of(5000, money=1) / MN.Qty.of(20, call=1)
    assert MN.ratio_check(cash_per_call, cost_per_call) == 6
    with pytest.raises(MN.DimensionError): MN.Qty.of(1, money=1) + MN.Qty.of(1, call=1)
    with pytest.raises(MN.DimensionError): MN.ratio_check(MN.Qty.of(20, call=1) / MN.Qty.of(30000, money=1), cost_per_call)   # inverted wording
    with pytest.raises(MN.DimensionError): MN.M(5, "GBP") + 5


# ---------------------------------------------------------------- finance modules use exact arithmetic
def test_cohort_metrics_exact_and_json_safe_across_two_businesses():
    agency = CE.CohortModel(cohort_id="DEMO agency", currency="GBP", window_days=30, ad_cost="0.1", settled_cash="0.2", fees="0.1")
    m = CE.cohort_metrics(agency)
    assert m["exact"]["net_margin"] == "0.0" and m["net_margin"] == 0 and "negative net margin" not in " ".join(m["flags"])   # float would say -2.8e-17
    shop = CE.CohortModel(cohort_id="DEMO shop", currency="USD", window_days=7, ad_cost=1500, settled_cash=6000, refunds=600, cogs=1200)
    s = CE.cohort_metrics(shop)
    assert s["net_cash"] == 5400 and s["roas_settled"] == 3.6 and s["refund_rate_pct"] == 10.0
    json.dumps([m, s])                                                   # JSON boundary stays numeric
    assert CE.portfolio_allocation({"a": 33.3, "b": 33.3, "c": 33.4})["accepted"] is True and CE.portfolio_allocation({"a": 33.3, "b": 33.3, "c": 33.4})["total_pct"] == 100


def test_funnel_full_cost_is_exact():
    r = FM.full_cost(100, 997, False, 0, {"refund_pct": 0.1, "fee_pct": 0.03, "cogs": 200, "fixed_month": 1000, "clients_month": 3})
    kept = Decimal("997") * Decimal("0.9") * Decimal("0.97")
    assert r["exact"]["kept_after_refunds_fees"] == str(kept) and r["margin_per_client"] == float(kept - 200 - 100)
    assert r["owner_remainder"] == float((kept - 300) * 3 - 1000) and "NOT net profit" in r["owner_remainder_label"]


def test_reporting_sums_exactly():
    w = {"start_ts": 0, "end_ts": 10, "kind": "day"}
    ms = [RP.measure("collected_cash", 0.1, "payments", "amount", 1), RP.measure("collected_cash", 0.2, "payments", "amount", 2)]
    assert RP.total("collected_cash", ms, w)["value"] == 0.3
    assert RP.total("refunds", ms, w)["value"] is None                    # no record, never 0


def test_budget_change_uses_exact_twenty_percent_rule():
    kw = dict(approved_daily_cap=100, current_days=7, proposed_days=7, approved_days=7, profitable=True, learning_window_days=3, days_running=5)
    assert AS.budget_change("12.00", "14.40", **kw)["status"] == "OK"
    assert AS.budget_change("12.00", "14.41", **kw)["status"] == "BLOCKED"


# ---------------------------------------------------------------- capacity: new offer, cycle length, no automatic decisions
def test_new_offer_does_not_inherit_old_close_rate():
    base = {"goal_revenue": 30000, "price": 3000, "close_pct": 80, "show_pct": 70, "booking_pct": 50, "qualified_pct": 50}
    old = CM.build(base); new = CM.build({**base, "new_offer": True}); other = CM.build({**base, "offer_id": "o2", "close_pct_offer_id": "o1"})
    assert old["demand"]["calls_held"] == 13 and old["offer_close_rate"] is None
    for m in (new, other):
        assert m["demand"]["calls_held"] is None and "close_pct" in m["unknown"] and "does not inherit" in m["offer_close_rate"]["why"]
        assert m["offer_close_rate"]["old_value"] == 80
    assert not any(k in m for k in CM.FORBIDDEN_KEYS)


def test_two_weeks_of_low_closes_is_not_assessable_on_a_longer_cycle():
    m = CM.build({"goal_revenue": 30000, "price": 3000, "close_pct": 30, "show_pct": 70, "sales_cycle_days": 30, "ramp_days": 21,
                  "team": [{"name": "DEMO rep", "role": "closer", "status": "ramping", "days_in_seat": 14, "hours_per_day": 6}]})
    assert "DEMO rep" in m["cohorts"]["not_assessable_yet"]
    rep = next(p for p in m["people"] if p["name"] == "DEMO rep")
    assert rep["assessable"] is False and "30-day sales cycle" in rep["note"]
    assert "nothing here hires, dismisses" in m["note"] and not any(k in m for k in CM.FORBIDDEN_KEYS)


# ---------------------------------------------------------------- terms and settlement
def _terms(**kw):
    t = RS.new_terms("DEMO Client", percentage=Decimal("10"), retainer=Decimal("2000"), currency="GBP", **kw)
    return RS.approve(t, "owner")


def test_same_period_retainer_credit_never_double_charges():
    s = RS.settle(_terms(), {"period": "2026-10", "receipts": [{"id": "r1", "amount": "15000", "date": "2026-10-03"}]})
    assert s["fee_total"] == "2000.00" and s["percentage_fee"] == "1500.00" and s["retainer_credit"] == "1500.00"   # max(2000, 1500), not 3500
    s2 = RS.settle(_terms(), {"period": "2026-10", "receipts": [{"id": "r1", "amount": "30000", "date": "2026-10-03"}]})
    assert s2["fee_total"] == "3000.00" and s2["percentage_top_up"] == "1000.00" and s2["executed"] is False


def test_uncleared_funds_are_held_and_payment_before_terms_is_refused():
    s = RS.settle(_terms(), {"period": "2026-10", "terms_accepted_on": "2026-10-02",
                             "receipts": [{"id": "r1", "amount": "30000", "date": "2026-10-03"}, {"id": "r2", "amount": "9000", "date": "2026-10-05", "cleared": False}],
                             "payments_received": [{"amount": "500", "date": "2026-09-28"}, {"amount": "1000", "date": "2026-10-10"}]})
    assert s["attributed_gross"] == "30000.00" and any(h["receipt_id"] == "r2" and "not cleared" in h["reason"] for h in s["held"])
    assert s["paid"] == "1000.00" and any("predates the accepted terms" in r for r in s["refusals"])


def test_affiliate_settlement_keeps_prohibited_vendor_exclusion():
    for name in ("Base44 partner programme", "base 44 referral"):
        b = RS.AffiliateBinding(program=name, program_version="v1", eligible_plan="pro", payout="250", terms_verified_at="2026-11-01", recipient_consent=True)
        r = RS.affiliate_eligible(b, {"id": "l1", "plan": "pro", "activation": {"account_created": 1, "plan_activated": 1}, "signed_up": "2026-09-01", "as_of": "2026-11-01"})
        assert r["eligible"] is False and r.get("prohibited") is True
    ok = RS.AffiliateBinding(program="DEMO tool", program_version="v1", eligible_plan="pro", payout="20", terms_verified_at="2026-11-01", recipient_consent=True)
    assert RS.affiliate_eligible(ok, {"id": "l1", "plan": "pro", "activation": {"account_created": 1, "plan_activated": 1},
                                      "signed_up": "2026-09-01", "as_of": "2026-11-01"})["eligible"] is True


# ---------------------------------------------------------------- AI ledger: exact sums, unchanged file format, chain verifies
def test_ai_ledger_accumulates_exactly_and_chain_still_verifies(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True); F.verified_supplier(monkeypatch)
    rids = [L.reserve("chat", 0.1, tenant="owner", member="owner") for _ in range(3)]
    for r in rids: L.commit(r, 0.1)
    s = L.summary()
    assert s["committed_usd"] == 0.3 and s["exact"]["used_usd"] == "0.300000" and s["exact"]["remaining_usd"] == "39.700000"
    lines = [json.loads(x) for x in (tmp_path / "data" / "ai_ledger" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(isinstance(e["actual_usd"], float) for e in lines if e["op"] == "commit")          # same JSON-number file format
    assert L.verify()["ok"] is True and L._usd("0.0000005") == 0.0 and L._usd("0.0000015") == 0.000002   # half-even at 6 dp
