"""Package 54: cohort economics, minimum ROAS and cash-flow scale readiness. Deterministic, offline, no AI, no corpus writes.
Two contrasting DEMO members (fictional): A sells in USD over a 30-day window with a healthy margin; B sells in GBP over a 7-day
window at a loss with slow settlement. Source examples from the Ad Scaling SOP are context only, never member facts."""
import hashlib, json
from pathlib import Path
import pytest
from operator_ai import cohort_economics as CE, config

# DEMO member A (fictional): USD, 30-day window, profitable, cash and team in place, growth intent
A = dict(cohort_id="DEMO-A", currency="usd", window_days=30, ad_cost=6000, settled_cash=30000, receivables=4000, refunds=1500,
         cogs=3000, fees=900, fixed_opex=8000, cash_cycle_days=14, cash_on_hand=20000, credit_limit=5000,
         team_capacity={"max": 120, "current": 60}, intent="growth")
# DEMO member B (fictional): GBP, 7-day window, negative margin, slow settlement, team at capacity, margin intent
B = dict(cohort_id="DEMO-B", currency="GBP", window_days=7, ad_cost=4000, settled_cash=2500, receivables=6000, refunds=300,
         cogs=400, fees=120, fixed_opex=2000, cash_cycle_days=21, cash_on_hand=1500, credit_limit=None,
         team_capacity={"max": 20, "current": 19}, intent="margin")


def test_minimum_roas_arithmetic_correction():
    r = CE.minimum_roas(100_000, 50_000, 0.25)
    assert r["total_costs"] == 150_000 and r["required_revenue"] == 200_000 and r["minimum_roas"] == 4.0
    assert r["check"]["profit_at_required_revenue"] == 50_000 and r["check"]["profit_pct_of_revenue"] == 25.0
    assert CE.minimum_roas(100_000, 50_000, 25)["minimum_roas"] == 4.0        # percent input accepted
    assert r["basis"] == "rules"
    # zero ad spend: ROAS is undefined, said so, not invented
    z = CE.minimum_roas(100_000, 0, 0.25); assert z["minimum_roas"] == CE.UNKNOWN and "zero denominator" in z["note"] and z["required_revenue"] == pytest.approx(133_333.33)
    for bad in ((-1, 10, 0.2), (10, -1, 0.2), (10, 10, 1.0), (10, 10, -0.1), (10, 10, 150)):
        with pytest.raises(ValueError): CE.minimum_roas(*bad)


def test_source_discrepancy_is_flagged_not_rewritten():
    f = CE.flag_source_inconsistency()
    assert f["source"]["stated"] == {"required_revenue": 133_333, "minimum_roas": 2.67}
    assert f["correction"]["required_revenue"] == 200_000 and f["correction"]["minimum_roas"] == 4.0
    assert "-16,667" in f["why"] and "loss" in f["why"]
    assert f["corpus_modified"] is False and "not attributed to its author" in f["label"]
    # the corpus file is untouched and the stated figures are still on the lines we point at
    p = config.SOPS_DIR / "ad_scaling.txt"
    if not p.exists(): pytest.skip(f"source not on this box: {p}")
    before = hashlib.sha256(p.read_bytes()).hexdigest()
    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    lo, hi = f["source"]["lines"]
    seg = "\n".join(lines[lo - 1:hi])
    assert "133,333" in seg and "2.67x" in seg
    CE.flag_source_inconsistency()
    assert hashlib.sha256(p.read_bytes()).hexdigest() == before


def test_two_contrasting_members_metrics_and_readiness():
    a, b = CE.CohortModel(**A), CE.CohortModel(**B)
    ma, mb = CE.cohort_metrics(a), CE.cohort_metrics(b)
    assert ma["currency"] == "USD" and mb["currency"] == "GBP"
    # A: net cash 28,500; costs 17,900; margin 10,600; settled ROAS 4.75
    assert ma["net_cash"] == 28_500 and ma["total_costs"] == 17_900 and ma["net_margin"] == 10_600 and ma["roas_settled"] == 4.75
    assert ma["receivables"] == 4000 and ma["contracted_value"] == 34_000 and ma["roas_contracted"] == pytest.approx(5.42, abs=0.01)
    # B: net cash 2,200; costs 6,520; margin -4,320
    assert mb["net_margin"] == -4_320 and "negative net margin" in " ".join(mb["flags"]) and "receivables are not cash" in " ".join(mb["flags"])
    ra, rb = CE.scale_readiness(a, ratio=5.0), CE.scale_readiness(b, ratio=5.0)
    assert ra["decision"] == "scale" and ra["ready"] and ra["mode"] == "growth" and not ra["unknown"] and not ra["unmet"]
    assert ra["prerequisites"]["cash"]["status"] == "met" and ra["prerequisites"]["capacity"]["headroom_pct"] == 50.0
    assert rb["decision"] == "hold" and not rb["ready"] and rb["mode"] == "margin"
    assert set(rb["unmet"]) == {"margin", "settlement", "cash", "capacity"}
    assert "no credit application" in ra["implies_no_action"]
    # same ratio band for both: the band never decides on its own
    assert ra["ratio_band"] == rb["ratio_band"] and ra["ratio_band"].startswith("scale")
    cmp = CE.compare_cohorts(a, b)
    assert cmp["totals_comparable"] is False and any("currencies differ" in n for n in cmp["notes"]) and any("windows differ" in n for n in cmp["notes"])
    same = CE.compare_cohorts(a, CE.CohortModel(**{**A, "cohort_id": "DEMO-A2"}))
    assert same["totals_comparable"] is True and same["notes"] == []


def test_prerequisites_unknown_blocks_scale_and_margin_mode_holds():
    bare = CE.CohortModel(cohort_id="x", currency="USD", window_days=30, ad_cost=1000, settled_cash=20000)
    r = CE.scale_readiness(bare, ratio=20.0)
    assert r["decision"] == "prerequisites_unknown" and not r["ready"] and set(r["unknown"]) == {"settlement", "cash", "capacity"}
    assert r["mode"] == CE.UNKNOWN and "pick growth or margin" in r["mode_note"]
    # every prerequisite met but the stated goal is margin: hold, said explicitly
    m = CE.CohortModel(**{**A, "intent": "margin"})
    r2 = CE.scale_readiness(m); assert r2["decision"] == "hold" and r2["mode"] == "margin" and not r2["unmet"]
    # no stated intent with everything met: scale, but the mode is reported unknown and the note asks for it
    r3 = CE.scale_readiness(CE.CohortModel(**{**A, "intent": None})); assert r3["decision"] == "scale" and r3["mode"] == CE.UNKNOWN


def test_delayed_settlement_and_capacity_and_cash_shortfall():
    slow = CE.CohortModel(**{**A, "cash_cycle_days": 45})           # settles after the window closes
    r = CE.scale_readiness(slow); assert r["prerequisites"]["settlement"]["status"] == "unmet" and r["decision"] == "hold"
    # cash must carry 45 days of total costs: 17,900/30*45 = 26,850 > 25,000 available
    assert r["prerequisites"]["cash"]["status"] == "unmet" and r["prerequisites"]["cash"]["need"] == 26_850.0 and r["prerequisites"]["cash"]["available"] == 25_000.0
    full = CE.scale_readiness(CE.CohortModel(**{**A, "team_capacity": {"max": 100, "current": 95}}))
    assert full["prerequisites"]["capacity"]["status"] == "unmet" and full["decision"] == "hold"
    zero_team = CE.scale_readiness(CE.CohortModel(**{**A, "team_capacity": {"max": 0, "current": 0}}))
    assert zero_team["prerequisites"]["capacity"]["status"] == "unmet"
    nocash = CE.scale_readiness(CE.CohortModel(**{**A, "cash_on_hand": None, "credit_limit": None}))
    assert nocash["prerequisites"]["cash"]["status"] == CE.UNKNOWN and nocash["decision"] == "prerequisites_unknown"


def test_refunds_empty_cohort_zero_denominators_negative_inputs():
    heavy = CE.cohort_metrics(CE.CohortModel(cohort_id="r", currency="EUR", window_days=30, ad_cost=1000, settled_cash=5000, refunds=1000))
    assert heavy["net_cash"] == 4000 and heavy["refund_rate_pct"] == 20.0 and heavy["roas_settled"] == 4.0 and any("refund rate" in f for f in heavy["flags"])
    empty = CE.CohortModel(cohort_id="e", currency="EUR", window_days=30)
    me = CE.cohort_metrics(empty)
    assert me["empty_cohort"] and me["roas_settled"] == CE.UNKNOWN and me["net_margin_pct"] == CE.UNKNOWN and me["refund_rate_pct"] == CE.UNKNOWN
    re_ = CE.scale_readiness(empty); assert re_["decision"] == "prerequisites_unknown" and re_["prerequisites"]["margin"]["status"] == CE.UNKNOWN
    noads = CE.cohort_metrics(CE.CohortModel(cohort_id="n", currency="EUR", window_days=30, settled_cash=1000))
    assert noads["roas_settled"] == CE.UNKNOWN and any("zero denominator" in f for f in noads["flags"])
    with pytest.raises(ValueError): CE.CohortModel(cohort_id="neg", currency="EUR", window_days=30, refunds=-5)
    with pytest.raises(ValueError): CE.CohortModel(cohort_id="w", currency="EUR", window_days=0)
    with pytest.raises(ValueError): CE.CohortModel(cohort_id="c", currency="", window_days=7)
    with pytest.raises(ValueError): CE.CohortModel(cohort_id="i", currency="EUR", window_days=7, intent="both")


def test_portfolio_allocation_rejects_over_100():
    bad = CE.portfolio_allocation({"meta": 60, "google": 30, "tiktok": 20})
    assert bad["accepted"] is False and bad["total_pct"] == 110 and "more than 100%" in bad["explanation"] and "10 points" in bad["explanation"]
    ok = CE.portfolio_allocation({"meta": 60, "google": 40}); assert ok["accepted"] and ok["total_pct"] == 100 and "note" not in ok
    under = CE.portfolio_allocation({"meta": 60}); assert under["accepted"] and "40% of the budget is unallocated" in under["note"]
    neg = CE.portfolio_allocation({"meta": -5, "google": 50}); assert neg["accepted"] is False and "non-negative" in neg["explanation"]
    assert CE.portfolio_allocation({})["accepted"] is False
    # floating-point sums that are 100 within tolerance are accepted
    assert CE.portfolio_allocation({"a": 33.3333333, "b": 33.3333333, "c": 33.3333334})["accepted"]


def test_from_ads_input_and_determinism():
    ads = {"spend": 6000, "booked_calls": 24, "cash_collected": 18000}
    assert CE.from_ads_input(ads) is None                                    # no economics given -> caller must say unknown
    m = CE.from_ads_input({**ads, "currency": "usd", "cash_on_hand": 9000, "cash_cycle_days": 10, "fixed_opex": 5000, "team_capacity_max": 50, "team_capacity_current": 20})
    assert m.currency == "USD" and m.ad_cost == 6000 and m.settled_cash == 18000 and m.team_capacity == {"max": 50.0, "current": 20.0}
    nested = CE.from_ads_input(ads, {"currency": "GBP", "window_days": 7, "settled_cash": 12000, "refunds": 500})
    assert nested.currency == "GBP" and nested.window_days == 7 and nested.settled_cash == 12000 and nested.refunds == 500
    r1, r2 = CE.scale_readiness(m, ratio=3.0), CE.scale_readiness(CE.from_ads_input({**ads, "currency": "usd", "cash_on_hand": 9000, "cash_cycle_days": 10, "fixed_opex": 5000, "team_capacity_max": 50, "team_capacity_current": 20}), ratio=3.0)
    assert json.dumps(r1, sort_keys=True) == json.dumps(r2, sort_keys=True)
    assert all(v["basis"] == "rules" for v in (r1, CE.cohort_metrics(m), CE.portfolio_allocation({"a": 1}), CE.flag_source_inconsistency()))
