"""Package 07: bottleneck diagnosis fidelity. Stage maths, minimum sample and the profitable-low-CTR exception are preserved;
missing metrics are explicit ('unknown', never a default CPL/CPA benchmark); confidence falls with missing data; the same
data yields the same diagnosis; rule-only output is labelled as rules, never as live AI judgment; and the SOP's 'never turn off
something profitable' survives every text transform. All numbers are fictional DEMO inputs. Offline, no AI."""
import copy, json
from operator_ai import diagnostic as D, llm


def _run_twice(inp):
    a = D.analyse(copy.deepcopy(inp)); b = D.analyse(copy.deepcopy(inp))
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    return a


def test_stage_maths_minimum_sample_and_profitable_exception_preserved():
    a = _run_twice(D.DEMO_INPUT)
    st = {s["key"]: s for s in a["stages"]}
    assert st["show_rate"]["rate_pct"] == 50.0 and st["show_rate"]["status"] == "below" and st["show_rate"]["uplift_factor"] == 1.3
    assert a["bottleneck"]["key"] == "show_rate"
    assert st["close_rate"]["status"] == "too_few_to_judge"                 # 12 shows < MIN_SAMPLE
    assert st["ctr"]["status"] == "below_but_profitable" and st["ctr"]["rate_pct"] == 1.7
    # the profitable exception is in the row note itself, so any renderer that shows the note shows the rule
    assert "never turn off something profitable" in st["ctr"]["note"].lower()
    assert st["ctr"]["see"][0]["line"] == 49
    # unprofitable ads under 2% are a plain 'below' and can be the bottleneck
    x = copy.deepcopy(D.DEMO_INPUT); x["ads"]["cash_collected"] = 1000
    y = D.analyse(x); assert {s["key"]: s for s in y["stages"]}["ctr"]["status"] == "below"


def test_profitable_exception_survives_text_transforms():
    from operator_ai import mbang_method
    sentence = "never turn off something profitable"
    for text in (D.PROFITABLE_NOTE, D.FIXES["ctr"]["text"]):
        assert sentence in text.lower()
        assert sentence in mbang_method._neutral(text).lower()               # the buyer-facing neutraliser keeps the negation
        try:
            from operator_ai.runtime import scrub
            assert sentence in scrub(text).lower()
        except ImportError:
            pass
        assert sentence in json.loads(json.dumps(text)).lower()               # survives the API round trip
    p = D.prescribe({"key": "ctr", "label": "Impressions → link clicks (CTR)", "funnel": "ads"})
    assert sentence in p["rules_only_fix"].lower()


def test_missing_metrics_are_unknown_never_a_default_benchmark():
    # ads given without spend: every cost metric is unknown, with the reason, and no CPL/CPA number appears anywhere
    a = D.analyse({"ads": {"leads": 50, "booked_calls": 10, "cash_collected": 20000}})
    assert a["ads"] == {} and a["unknowns"]["ads"]["cpl"] == "unknown: spend not given" and a["unknowns"]["ads"]["cpa"] == "unknown: spend not given"
    assert "spend" in a["unknowns"]["ads"]["cash_per_call_ratio"]
    # spend but no leads / zero purchases: unknown, with the right reason each time
    b = D.analyse({"ads": {"spend": 1000, "purchases": 0, "booked_calls": 10, "cash_collected": 20000}})
    assert b["unknowns"]["ads"]["cpl"] == "unknown: leads not given" and b["unknowns"]["ads"]["cpa"] == "unknown: purchases is zero (no denominator)"
    assert "cpl" not in b["ads"] and "cpa" not in b["ads"] and b["ads"]["cost_per_call"]["value"] == 100.0
    assert b["ads"]["cost_per_call"]["benchmark"] == D.NO_BENCH
    s = json.dumps(b).lower()
    for invented in ("default cpl", "default cpa", "benchmark cpl", "typical cpl", "industry"): assert invented not in s
    # a funnel given with a stage missing: the stage is listed as unknown rather than silently dropped
    c = D.analyse({"outbound": {"booked": 100, "showed": 70}})
    skipped = {x["key"]: x for x in c["unknowns"]["stages"]}
    assert skipped["close_rate"]["missing"] == ["closed"] and skipped["close_rate"]["rate"] == "unknown"
    assert "show_rate" not in skipped and {s["key"] for s in c["stages"]} == {"show_rate"}


def test_confidence_falls_with_missing_data():
    full = {"outbound": {"channel": "cold", "sent": 400, "opened": 260, "quality_conversation": 152, "link_sent": 130, "booked": 100, "showed": 70, "closed": 20},
            "webinar": {"page_visitors": 1200, "registrations": 420, "attendees": 95, "sales": 10}}
    c_full = D.analyse(full)["confidence"]
    assert c_full["level"] == "high" and c_full["score"] == 1.0 and c_full["reasons"] == [] and c_full["basis"] == "rules"
    thin = copy.deepcopy(full); thin["outbound"].update(booked=15, showed=10, closed=3); del thin["webinar"]["sales"]
    c_thin = D.analyse(thin)["confidence"]
    assert c_thin["score"] < c_full["score"] and any("too few to judge" in r for r in c_thin["reasons"]) and any("sales not given" in r for r in c_thin["reasons"])
    thinner = copy.deepcopy(thin); thinner["outbound"] = {"booked": 0, "showed": 0, "closed": 0}; thinner["webinar"] = {"registrations": 10, "attendees": 2}
    c_thinner = D.analyse(thinner)["confidence"]
    assert c_thinner["score"] < c_thin["score"] and c_thinner["level"] in ("medium", "low") and any("denominator is zero" in r for r in c_thinner["reasons"])
    # ratio without prerequisites costs confidence too
    demo = D.analyse(D.DEMO_INPUT)["confidence"]
    assert any("prerequisites" in r for r in demo["reasons"]) and demo["score"] < 1.0
    none = D.analyse({"outbound": {"channel": "cold"}})["confidence"]
    assert none["level"] == "none" and none["score"] == 0.0


def test_same_data_same_diagnosis_twice():
    for inp in (D.DEMO_INPUT, {"ads": {"spend": 1000, "leads": 50, "booked_calls": 10, "cash_collected": 20000, "currency": "USD",
                                         "cash_on_hand": 5000, "cash_cycle_days": 7, "fixed_opex": 2000, "team_capacity_max": 40, "team_capacity_current": 10}}):
        _run_twice(inp)
    calls = []
    orig = llm.chat; llm.chat = lambda *a, **k: calls.append(1)
    try:
        d1 = D.diagnose(copy.deepcopy(D.DEMO_INPUT)); d2 = D.diagnose(copy.deepcopy(D.DEMO_INPUT))
    finally: llm.chat = orig
    assert not calls
    for k in ("stages", "ads", "bottleneck", "confidence", "unknowns"):
        assert d1[k] == d2[k]


def test_rule_only_output_is_labelled_rules_not_ai():
    d = D.diagnose(D.DEMO_INPUT)
    assert d["basis"] == "rules" and d["method"]["basis"] == "rules" and "not live ai judgment" in d["method"]["label"].lower()
    assert d["prescription"]["basis"] == "rules" and d["prescription"]["ai_prescription"]["status"] == "inactive"
    assert d["confidence"]["basis"] == "rules" and d["ads"]["cash_per_call_ratio"]["basis"] == "rules"
    s = json.dumps(d).lower()
    for claim in ("ai judgment:", "ai-verified", "the ai recommends", "model recommends"): assert claim not in s


def test_ratio_reading_needs_prerequisites_and_uses_cohort_economics():
    base = {"spend": 1000, "leads": 50, "booked_calls": 10, "cash_collected": 20000}
    r = D.analyse({"ads": base})["ads"]["cash_per_call_ratio"]
    assert r["value"] == 20.0 and r["sop_band"] == "scale" and r["recommendation"] == "prerequisites_unknown"
    assert set(r["scale_readiness"]["unknown"]) == {"cash", "settlement", "capacity", "margin"} and r["scale_readiness"]["mode"] == "unknown"
    assert "not a scale recommendation" in r["reading"]
    # with the economics present the reading comes from cohort_economics.scale_readiness: met -> scale
    econ = {"currency": "USD", "window_days": 30, "cash_on_hand": 5000, "cash_cycle_days": 7, "fixed_opex": 2000, "cogs": 500, "fees": 100, "refunds": 400,
            "team_capacity_max": 40, "team_capacity_current": 10, "intent": "growth"}
    ok = D.analyse({"ads": {**base, **econ}})["ads"]["cash_per_call_ratio"]
    assert ok["recommendation"] == "scale" and ok["scale_readiness"]["mode"] == "growth" and ok["scale_readiness"]["metrics"]["net_margin"] == 16_000.0
    assert "mode: growth" in ok["reading"]
    # same ratio, negative margin after fixed costs and refunds: hold, never scale
    loss = D.analyse({"ads": {**base, **econ, "fixed_opex": 25000}})["ads"]["cash_per_call_ratio"]
    assert loss["recommendation"] == "hold" and "margin" in loss["scale_readiness"]["unmet"] and loss["sop_band"] == "scale"
    # top-level economics dict is accepted too (API callers), and the team at capacity blocks it
    cap = D.analyse({"ads": base, "economics": {**econ, "team_capacity_current": 39}})["ads"]["cash_per_call_ratio"]
    assert cap["recommendation"] == "hold" and cap["scale_readiness"]["unmet"] == ["capacity"]
    # partial economics: what is missing stays unknown and still blocks
    part = D.analyse({"ads": {**base, "currency": "USD", "cash_on_hand": 5000}})["ads"]["cash_per_call_ratio"]
    assert part["recommendation"] == "prerequisites_unknown" and "settlement" in part["scale_readiness"]["unknown"] and "capacity" in part["scale_readiness"]["unknown"]
    # ratio under 3: the SOP band is 'optimise while scaling', still gated
    low = D.analyse({"ads": {**base, "cash_collected": 2500}})["ads"]["cash_per_call_ratio"]
    assert low["value"] == 2.5 and low["sop_band"].startswith("optimise") and low["recommendation"] == "prerequisites_unknown"
