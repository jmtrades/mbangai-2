"""Package 06: reverse-engineered financial model contracts across scaling_plan, funnel_math and advice_math.
Boundary validation (zero/missing/negative/impossible inputs -> labelled errors or 'unknown', never NaN/inf/negative targets),
integer-ceiling counts, explicit currency/period, projections labelled as projections, full-cost gating of any profitable/scale
wording, collected vs contracted / installments vs new / retained MRR vs new revenue / owner remainder vs net profit kept apart,
percentage points vs relative %, and open correction of source arithmetic. All offline, deterministic, no spend, DEMO numbers."""
import math
import pytest
from operator_ai import scaling_plan as SP, funnel_math as FM, advice_math as AM

VALID = {"revenue": 8000, "price": 1500, "goal": 20000, "calls": 30, "show": 80, "close": 12}
F = {"price": 95.0, "units": 40.0, "unit": "consults", "horizon": 90, "budget_month": None, "margin": None, "close": None, "show": None, "ltv": None, "sources": {}}


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and not (math.isnan(x) or math.isinf(x))


def _walk(o):
    if isinstance(o, dict):
        for v in o.values(): yield from _walk(v)
    elif isinstance(o, (list, tuple)):
        for v in o: yield from _walk(v)
    else: yield o


# ---------------- scaling_plan: boundary validation ----------------
@pytest.mark.parametrize("bad,field", [
    ({"price": 0}, "price"), ({"price": -1500}, "price"), ({"goal": 0}, "goal"), ({"goal": -5}, "goal"), ({"revenue": -1}, "revenue"),
    ({"show": 0}, "show"), ({"show": -10}, "show"), ({"show": 150}, "show"), ({"close": 0}, "close"), ({"close": 101}, "close"),
    ({"calls": -3}, "calls"), ({"price": float("nan")}, "price"), ({"price": float("inf")}, "price"), ({"price": "abc"}, "price"),
])
def test_scaling_invalid_inputs_are_labelled_not_nan(bad, field):
    p = SP.compute({**VALID, **bad})
    assert p["status"] == "invalid" and p["constraint"] is None and p["weeks"] == [] and p["levers"] == []
    assert field in [e["field"] for e in p["errors"]] and all(e["problem"] for e in p["errors"])
    assert p["gap"] == "unknown" and p["calls_needed"] == "unknown" and p["sales_needed"] == "unknown"
    for v in _walk(p):
        if isinstance(v, float): assert _finite(v), v
    assert field in SP.missing({**VALID, **bad})   # the chat questionnaire re-opens on the bad field instead of planning from it


def test_scaling_missing_required_fields_named():
    p = SP.compute({"revenue": 8000})
    assert p["status"] == "invalid" and {e["field"] for e in p["errors"]} >= {"price", "goal"}
    assert "missing" in p["message"] and SP.missing({"revenue": 8000}) == ["price", "goal"]
    assert SP.compute({}) ["status"] == "invalid" and SP.compute(None)["status"] == "invalid"


def test_scaling_impossible_funnel_more_sales_than_calls_held():
    p = SP.compute({"revenue": 30000, "price": 1000, "goal": 40000, "calls": 20, "show": 50})   # 30 sales from 10 calls held
    assert p["status"] == "invalid" and any("impossible funnel" in e["problem"] for e in p["errors"])
    w = SP.warnings({"revenue": 1000, "price": 1000, "goal": 2000, "show": 40, "close": 50})
    assert any(x["field"] == "close" and "higher than show-up" in x["problem"] for x in w)
    ok = SP.compute({"revenue": 1000, "price": 1000, "goal": 2000, "calls": 10, "show": 40, "close": 50})   # unusual but possible: planned, with the warning carried
    assert ok["status"] == "ok" and any(x["field"] == "close" for x in ok["warnings"])


def test_scaling_valid_plan_keeps_existing_maths_and_adds_contracts():
    p = SP.compute(dict(VALID))
    assert p["status"] == "ok" and p["errors"] == [] and p["constraint"]["key"] == "close" and p["gap"] == 12000 and len(p["weeks"]) == 12
    assert p["weeks"][0]["target"] == 12 and p["weeks"][7]["target"] == 25
    for v in _walk(p):
        if isinstance(v, float): assert _finite(v) and v >= 0 or v in (p["cash_view"].get("owner_remainder"), p["cash_view"].get("net_profit")), v
    assert all(w["target"] >= 0 for w in p["weeks"]) and all(l["uplift"] >= 0 for l in p["levers"])


# ---------------- integer ceiling, not round() ----------------
def test_calls_needed_uses_integer_ceiling():
    p = SP.compute(dict(VALID))
    assert p["calls_needed_exact"] == pytest.approx(66.67, abs=0.01) and p["calls_needed"] == 67 and isinstance(p["calls_needed"], int)
    # 13.2 sales needed at 70% show, 25% close -> 75.43 calls: round() would say 75 (short), ceiling says 76
    q = SP.compute({"revenue": 3000, "price": 1000, "goal": 13200, "calls": 10, "show": 70, "close": 25})
    assert q["calls_needed_exact"] == pytest.approx(75.43, abs=0.01) and q["calls_needed"] == 76 and q["sales_needed_int"] == 14 and q["sales_needed"] == 13.2
    assert AM.ceil_count(10.01) == 11 and AM.ceil_count(10.0) == 10 and AM.ceil_count(0) == 0 and AM.ceil_count(-2) == 0
    assert AM.ceil_count(float("inf")) == "unknown" and AM.ceil_count(None) == "unknown"
    calls_lever = next(l for l in p["levers"] if l["key"] == "calls")
    assert calls_lever["to"] == math.ceil(30 * 1.25) and isinstance(calls_lever["to"], int)
    for w in p["weeks"]:
        if w["unit"] != "%": assert isinstance(w["target"], int)


# ---------------- two members, same rules, different plans ----------------
def test_two_members_get_different_plans_under_the_same_rules():
    a = SP.compute({"revenue": 8000, "price": 2000, "goal": 20000, "calls": 40, "show": 55, "close": 15})
    b = SP.compute({"revenue": 45000, "price": 8000, "goal": 90000, "calls": 25, "show": 80, "close": 30})
    assert a["status"] == b["status"] == "ok" and a["constraint"]["key"] != b["constraint"]["key"] and a["gap"] != b["gap"]
    assert [s["revenue_projected"] for s in a["scenarios"]] != [s["revenue_projected"] for s in b["scenarios"]]
    assert a["calls_needed"] != b["calls_needed"] and a["mistake"] != b["mistake"]
    # the same bad input gets the same labelled error for both, whatever their other numbers are
    ea = SP.compute({"revenue": 8000, "price": 0, "goal": 20000}); eb = SP.compute({"revenue": 45000, "price": 0, "goal": 90000})
    assert [e["problem"] for e in ea["errors"]] == [e["problem"] for e in eb["errors"]]


# ---------------- projections labelled, never achieved revenue ----------------
def test_scenarios_are_labelled_projections_not_revenue():
    p = SP.compute(dict(VALID))
    keys = [s["key"] for s in p["scenarios"]]
    assert keys == ["conservative", "base", "ambitious"]
    for s in p["scenarios"]:
        assert s["is_projection"] is True and s["kind"] == "projection" and "projection" in s["label"].lower()
        assert "not achieved revenue" in s["note"] and "not a promise" in s["note"] and s["currency"] == "£" and s["period"] == "month"
        assert "revenue_projected" in s and "revenue" not in {k for k in s if k not in ("revenue_projected",)}
    c, b, a = p["scenarios"]
    assert c["revenue_projected"] == 8000 and b["revenue_projected"] > c["revenue_projected"] and a["revenue_projected"] > b["revenue_projected"]
    assert "not achieved revenue" in p["label"] and "projected" in p["levers"][0]["uplift_label"]
    assert all("not a promise" in w["label"] for w in p["weeks"])


# ---------------- currency and period explicit, never mixed ----------------
def test_currency_and_period_carried_through():
    n = SP.parse("revenue $12k, price $2000, goal $30k, 20 calls a month, 70% show up, 20% close")
    assert n["currency"] == "$"
    p = SP.compute(n)
    assert p["currency"] == "$" and p["currency_source"] == "member" and p["period"] == "month"
    assert next(l for l in p["levers"] if l["key"] == "price")["unit"] == "$" and all(s["currency"] == "$" for s in p["scenarios"]) and p["cash_view"]["currency"] == "$"
    assert "£" not in str(p)
    d = SP.compute(dict(VALID))
    assert d["currency"] == "£" and d["currency_source"] == "default"
    e = SP.compute(dict(VALID), currency="€")
    assert e["currency"] == "€" and e["currency_source"] == "argument" and "£" not in str(e)
    prof = SP.parse("I made 6k last month and want to hit 15k", prof={"price": "$2500"})
    assert prof["currency"] == "$" and prof["price"] == 2500
    assert "currency" not in SP.parse("revenue 8k, price 1500, goal 20k")   # no symbol anywhere: nothing invented, compute() labels the default
    assert AM.money(1234.5, "$") == "$1,234" and AM.money(45.5, "€") == "€45.50" and AM.money(None, "$") == "unknown"


# ---------------- collected vs contracted, installments vs new, MRR/churn vs new, owner remainder vs net profit ----------------
def test_cash_view_separates_money_words_and_leaves_unknowns():
    p = SP.compute(dict(VALID))
    cv = p["cash_view"]
    for k in ("collected_cash", "contracted_value", "contracted_not_yet_collected", "existing_installments_cash", "retained_mrr", "churn_pct",
              "mrr_retained_after_churn", "new_revenue_needed", "owner_remainder", "net_profit"):
        assert cv[k] == "unknown", k
    assert cv["revenue_last_month"] == 8000 and any("not assumed to be all new sales" in n for n in cv["notes"])
    n = SP.parse("revenue £12k, price £2000, goal £30k, collected £9k, contracted £14k, installments £3k, MRR £2k, churn 10%, fixed costs £4k, owner pay £3k, tax 20%")
    assert n["price"] == 2000 and n["costs"] == 4000 and n["collected"] == 9000 and n["contracted"] == 14000
    cv = SP.compute(n)["cash_view"]
    assert cv["collected_cash"] == 9000 and cv["contracted_value"] == 14000 and cv["contracted_not_yet_collected"] == 5000
    assert cv["existing_installments_cash"] == 3000 and cv["retained_mrr"] == 2000 and cv["mrr_retained_after_churn"] == 1800
    assert cv["new_revenue_needed"] == 30000 - 3000 - 1800
    assert cv["owner_remainder"] == 12000 - 4000 and cv["net_profit"] == (12000 - 4000 - 3000) * 0.8
    assert any("NOT net profit" in x for x in cv["notes"])
    half = SP.compute({**VALID, "costs": 3000})["cash_view"]
    assert half["owner_remainder"] == 5000 and half["net_profit"] == "unknown"
    # an unusable optional cash figure never blocks the plan: it reads 'unknown' with a warning (the chat path keeps working)
    bad = SP.compute({**VALID, "collected": 9000, "contracted": 5000})
    assert bad["status"] == "ok" and bad["constraint"] and {w["field"] for w in bad["warnings"]} >= {"collected", "contracted"}
    assert bad["cash_view"]["collected_cash"] == "unknown" and bad["cash_view"]["contracted_value"] == "unknown" and any("collected" in x for x in bad["cash_view"]["notes"])
    neg = SP.compute({**VALID, "costs": -100, "churn": 0})
    assert neg["status"] == "ok" and neg["cash_view"]["owner_remainder"] == "unknown" and neg["cash_view"]["churn_pct"] == 0 and any(w["field"] == "costs" for w in neg["warnings"])


# ---------------- percentage points vs relative % ----------------
def test_points_vs_relative_percent_are_both_explicit():
    ch = AM.pct_change(10, 15)
    assert ch["points"] == 5 and ch["relative_pct"] == 50 and "+5 percentage points" in ch["text"] and "+50% relative" in ch["text"]
    z = AM.pct_change(0, 15); assert z["points"] == 15 and z["relative_pct"] is None and "undefined" in z["text"]
    assert AM.pct_change("x", 1)["text"] == "unknown"
    p = SP.compute(dict(VALID)); close = next(l for l in p["levers"] if l["key"] == "close")
    assert close["change_points"] == 13 and close["change_relative_pct"] == pytest.approx(108.33, abs=0.01)
    assert "percentage points" in close["change"] and "relative" in close["change"]


# ---------------- funnel_math: boundary validation ----------------
@pytest.mark.parametrize("f,field", [
    ({"cpl": 0, "book": .4, "show": .6, "close": .25}, "cpl"), ({"cpl": -18, "book": .4, "show": .6, "close": .25}, "cpl"),
    ({"cpl": 18, "book": 0, "show": .6, "close": .25}, "book"), ({"cpl": 18, "book": .4, "show": 1.5, "close": .25}, "show"),
    ({"cpl": 18, "book": .4, "show": .6, "close": -.25}, "close"), ({"cpl": 18, "book": .4, "show": .6}, "close"),
    ({"cpl": float("nan"), "book": .4, "show": .6, "close": .25}, "cpl"),
])
def test_funnel_invalid_inputs_labelled_not_nan(f, field):
    r = FM.compute(f, 997, False)
    assert r["status"] == "invalid" and r["cac"] is None and r["ok"] is None and field in [e["field"] for e in r["errors"]]
    t = FM.text(r)
    assert "can't work this out" in t and "nothing is assumed" in t and "nan" not in t.lower() and "inf" not in t.lower()
    assert "unknown" in FM.summary(r)


def test_funnel_price_zero_or_negative_is_an_error_and_parse_errors_explain():
    f = {"cpl": 18, "book": .4, "show": .6, "close": .25}
    assert FM.compute(f, 0, False)["status"] == "invalid" and FM.compute(f, -5, True)["status"] == "invalid"
    assert FM.compute(f, 997, False, costs={"refund_pct": 1.2})["status"] == "invalid"
    assert FM.compute(f, 997, False, costs={"cogs": -50})["status"] == "invalid"
    assert FM.parse("cost per lead £18, 140% book, 60% show, close 25%. cost per client?") is None   # routing unchanged
    errs = FM.parse_errors("cost per lead £18, 140% book, 60% show, close 25%. cost per client?")
    assert [e["field"] for e in errs] == ["book"] and "100%" in errs[0]["problem"]
    assert {e["field"] for e in FM.parse_errors("what's my cost per client?")} == {"cpl", "book", "show", "close"}


# ---------------- funnel_math: full-cost gating of profitable/scale wording ----------------
def test_acquisition_only_verdict_says_so_and_never_claims_business_profit():
    f = FM.parse("cost per lead £18, 40% book, 60% show, close 25%. cost per client?")
    r = FM.compute(f, 997, False)
    assert r["ok"] is True and r["profit_view"] == "acquisition_only" and r["full_cost"] == "unknown" and r["period"] == "one_off"
    t = FM.text(r)
    assert "Acquisition-only view" in t and "not business profit" in t and "Delivery cost (COGS), payment fees, refunds and fixed expenses are not in it" in t
    assert "Full-cost view says" not in t
    m = FM.text(FM.compute(f, 500, True))
    assert "profitable from month one on acquisition cost alone" in m and "Acquisition-only view" in m
    assert FM.summary(r).endswith("acquisition-only view).")


def test_full_cost_view_gates_scale_wording():
    f = FM.parse("cost per lead £18, 40% book, 60% show, close 25%. cost per client?")   # cac £300
    costs = {"refund_pct": .2, "fee_pct": .03, "cogs": 500, "fixed_month": 2000, "clients_month": 5}
    r = FM.compute(f, 997, False, costs=costs)
    assert r["ok"] is True   # acquisition-level test unchanged for existing callers
    fc = r["full_cost"]
    assert r["profit_view"] == "full_cost" and fc["ok"] is False and fc["margin_per_client"] == pytest.approx(997 * .8 * .97 - 500 - 300)
    assert fc["owner_remainder"] == pytest.approx(fc["margin_per_client"] * 5 - 2000) and fc["net_profit"] == "unknown" and "NOT net profit" in fc["owner_remainder_label"]
    t = FM.text(r)
    assert "Full-cost view says: don't scale yet" in t and "You can scale" not in t and "Acquisition-only view" not in t
    assert "a loss of" in t and "not net profit" in t and "Owner remainder" in t
    good = FM.compute(f, 997, False, costs={"refund_pct": .05, "fee_pct": .03, "cogs": 100})
    assert good["full_cost"]["ok"] is True and good["full_cost"]["owner_remainder"] == "unknown"
    tg = FM.text(good)
    assert "Full-cost view says: profitable per client, so you can scale" in tg and "Acquisition-only view" not in tg
    # monthly price on the full-cost view: payback uses what is left after delivery, not the headline price
    mo = FM.compute(f, 150, True, costs={"cogs": 100, "fee_pct": .0})
    assert mo["payback_months"] == 2.0 and mo["full_cost"]["payback_months"] == pytest.approx(6.0) and mo["full_cost"]["ok"] is False
    assert "pays back in about 6.0 months on the full-cost view" in FM.text(mo) and "That works if" not in FM.text(mo)


def test_parse_costs_only_what_was_said():
    assert FM.parse_costs("cost per lead £18, 40% book, 60% show, close 25%. cost per client?") == {}
    c = FM.parse_costs("refund rate 20%, fees 3%, cost to deliver £500, fixed costs £2k a month, ad spend £1,200 a month, 5 clients a month")
    assert c == {"refund_pct": .2, "fee_pct": .03, "cogs": 500.0, "fixed_month": 2000.0, "ad_spend_month": 1200.0, "clients_month": 5.0}


def test_funnel_currency_and_period_explicit():
    f = {"cpl": 18, "book": .4, "show": .6, "close": .25}
    r = FM.compute(f, 150, True, currency="$")
    assert r["currency"] == "$" and r["period"] == "month" and "£" not in FM.text(r) and "$300" in FM.text(r) and "$300" in FM.summary(r)
    assert FM.compute(f, 997, False)["currency"] == "£" and FM.compute(f, 997, False)["period"] == "one_off"
    assert FM.split_price("$2,500 one-off plus $99 a month") == (2500.0, False, 99.0)
    assert FM.parse("cost per lead $18, 40% book, 60% show, close 25%. cost per client?") == {"cpl": 18.0, "book": .4, "show": .6, "close": .25}


# ---------------- advice_math: boundary + currency + projection label ----------------
def test_advice_math_invalid_figures_labelled_and_never_saved():
    bad = AM.ad_budget(dict(F, margin=1.5))
    assert bad["status"] == "invalid" and bad["daily"] is None and [e["field"] for e in bad["errors"]] == ["margin"]
    assert "can't work this out" in AM.describe(bad, F)[0] and AM.key_figure(bad) is None and AM.ensure("Start with £30 a day.", bad) == "Start with £30 a day."
    assert AM.ad_check(dict(F, close=-0.2), "My ad spent £40 and got 1 booking")["status"] == "invalid"
    assert AM.validate_figures({"price": -5}) and AM.validate_figures({"price": 95.0, "close": 0.25}) == []
    assert AM.validate_figures({"units": 0}) and AM.validate_figures({"horizon": -1})
    ok = AM.ad_budget(dict(F))
    assert ok["status"] == "ok" and ok["daily"] == 13 and ok["currency"] == "£" and ok["period"] == "day" and "not achieved revenue" in ok["label"]
    assert any("projection" in x and "not achieved results" in x for x in AM.describe(ok, F))
    usd = AM.ad_budget(dict(F, currency="$"))
    assert usd["currency"] == "$" and "$13 a day" in AM.describe(usd, F)[0] and "£" not in " ".join(AM.describe(usd, F))
    wk = AM.weekly_metric(dict(F))
    assert wk["period"] == "week" and wk["target"] == math.ceil(40 / (90 / 7)) and "projection" in wk["label"]


def test_figures_currency_source_is_explicit(monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"price": "$2,000"} if k == "business" else d)
    f = AM.figures(None, "how much should I spend on ads?")
    assert f["currency"] == "$" and f["sources"]["currency"] == "profile" and f["period"] == "month"
    f2 = AM.figures(None, "how much should I spend on ads? I charge £500")
    assert f2["currency"] == "£" and f2["sources"]["currency"] == "message"
    monkeypatch.setattr(settings, "get", lambda k, d=None: {} if k == "business" else d)
    f3 = AM.figures(None, "how much should I spend?")
    assert f3["currency"] == "£" and f3["sources"]["currency"] == "default"


# ---------------- source arithmetic corrected openly ----------------
def test_check_source_arithmetic_corrects_known_source_slips():
    rows = AM.check_source_arithmetic([("720 / 50%", 1040, "weighted pipeline example"), ("7k / 12", 500), ("150000 / (1 - 25%)", 200000), ("1000 * 10%", 10)])
    by = {r["expr"]: r for r in rows}
    assert by["720 / 50%"]["correct"] == 1440 and by["720 / 50%"]["ok"] is False and "not 1,040" in by["720 / 50%"]["note"] and "Correction" in by["720 / 50%"]["note"]
    assert by["7k / 12"]["correct"] == 583.33 and by["7k / 12"]["ok"] is False and "not 500" in by["7k / 12"]["note"]
    assert by["150000 / (1 - 25%)"]["correct"] == 200000 and by["150000 / (1 - 25%)"]["ok"] is True and "as stated" in by["150000 / (1 - 25%)"]["note"]
    assert by["1000 * 10%"]["correct"] == 100 and by["1000 * 10%"]["ok"] is False   # "10 people" from 1,000 x 10% is 100, not 10
    assert rows[0]["label"] == "weighted pipeline example"
    assert SP.check_source_arithmetic is AM.check_source_arithmetic   # exposed where the model surfaces source examples


def test_check_source_arithmetic_is_safe_and_never_raises():
    rows = AM.check_source_arithmetic([("__import__('os')", 1), ("1 / 0", 1), ("abc + 1", 1), ("2 ** 10", 1024), ("12 * 12", "144"), ("1,500 * 2", "3k")])
    assert rows[0]["correct"] == "unknown" and rows[0]["ok"] is None and "only numbers" in rows[0]["note"]
    assert rows[1]["correct"] == "unknown" and "division by zero" in rows[1]["note"]
    assert rows[2]["correct"] == "unknown" and rows[3]["correct"] == "unknown"   # ** is not whitelisted
    assert rows[4]["ok"] is True and rows[5]["ok"] is True
    assert AM.check_source_arithmetic([]) == [] and AM.check_source_arithmetic(None) == []
    assert AM.check_source_arithmetic([{"expr": "720/50%", "claimed": "1040"}])[0]["correct"] == 1440
