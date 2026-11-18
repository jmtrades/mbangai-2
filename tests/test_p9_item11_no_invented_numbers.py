"""P9 #11: no member-visible forecast is built from defaults without an 'assumption' label; with a number missing the forecast asks for
that ONE number; diagnostic confidence can't be high while a stage is unknown."""
from operator_ai.agents import webinar_ops as W
from operator_ai import diagnostic as D


def test_no_numbers_asks_for_one_number():
    out = W.forecast({})
    assert out["needs"] == "registrants" and out["ask"].endswith("?") and "expected" not in out
    out = W.forecast({"registrants": 40, "days_left": 5})
    assert out["needs"] == "daily_registrations" and "expected" not in out


def test_rough_picture_labels_every_assumed_input():
    out = W.forecast({"rough": True, "registrants": 40})
    assert "expected" in out
    for k in ("days_left", "daily_registrations", "show_rate", "stay_to_pitch", "apply_rate"):
        assert "assumption, not your data" in out["assumptions"][k], k
    assert "registrants" not in out["assumptions"]


def test_full_inputs_have_no_assumed_core_numbers():
    out = W.forecast({"registrants": 40, "days_left": 5, "daily_registrations": 8, "show_rate": 30, "stay_to_pitch": .5, "apply_rate": .1})
    assert out["assumptions"] == {} and out["expected"]["registrants"] == 80 and out["expected"]["show_rate"] == 0.3


def test_old_defaults_never_appear_unlabelled():
    out = W.forecast({})
    assert "260" not in str(out) and "295" not in str(out) and "330" not in str(out)


def test_confidence_drops_when_stages_are_unknown():
    inp = {"outbound": {"sent": 500, "opened": 300, "quality_conversation": 60, "link_sent": None, "booked": None, "showed": None, "closed": None}}
    a = D.analyse(inp)
    assert a["confidence"]["level"] != "high"


def test_fulfilment_labels_model_defaults():
    src = open("operator_ai/agents/fulfilment.py", encoding="utf-8").read()
    assert '"model_assumptions": model_assumed' in src and "assumption, not your data" in src
