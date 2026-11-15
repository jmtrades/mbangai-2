"""F-155: the ad copy gate. Hooks with a dropped word, AI-sounding words, or copy that never uses the brief's audience or offer/outcome
fail; a failing angle is rewritten once with the problems named, the better draft ships, and what is still wrong is listed for the member."""
from operator_ai import copy_gate as cg, full_build as fb

OFFER, AUD = "Scale to £20k months", "coaches stuck at £5k months"
GOOD = [
    "Coaches stuck at £5k months: here's how you get to £20k without more calls.",
    "Still at £5k months as a coach? Fix the offer, not your hours.",
    "The coach's path from £5k to £20k months, in three moves.",
    "Coaching clients at £5k months usually miss this one step.",
    "If you coach and you're stuck at £5k, read this before you post again.",
]


def test_gate_catches_the_sweep_hooks():
    bad1 = cg.ad_problems({"hook": "Coaches stuck at £5k months, here's the exact system to without burning out.", "headline": "Scale to £20k", "primary_text": "For coaches."}, OFFER, AUD)
    assert any("missing word" in p for p in bad1)
    bad2 = cg.ad_problems({"hook": "Professional momentum for ambitious entrepreneurs ready to grow their income", "headline": "Unlock growth", "primary_text": "Elevate your journey."}, OFFER, AUD)
    assert any("AI-sounding" in p for p in bad2) and any("who it's for" in p for p in bad2) and any("generic" in p for p in bad2)


def test_good_hooks_pass():
    for h in GOOD:
        assert cg.ad_problems({"hook": h, "headline": "Scale to £20k months", "primary_text": "For coaches stuck at £5k months who want £20k months."}, OFFER, AUD) == [], h
    assert cg.ad_problems({"hook": "Anything at all goes here.", "headline": "x", "primary_text": "y"}) == []   # no brief: only grammar and AI words


def test_failing_angle_is_rewritten_once_and_leftovers_listed(monkeypatch):
    spine = {"offer": OFFER, "audience": AUD}
    calls = []
    def fake(i, angle, sp, request, ctx, ev):
        calls.append(request)
        hook = GOOD[0] if "FIX THESE" in request else "Professional momentum for ambitious entrepreneurs"
        return {"ads": [{"name": "Feed", "hook": hook, "headline": "Scale to £20k months" if "FIX THESE" in request else "Grow faster", "primary_text": "For coaches stuck at £5k months."}]}
    monkeypatch.setattr(fb, "_a_angle", fake)
    o = fb._a_angle_checked(1, {}, spine, "ads for my coaching offer", "", [])
    assert len(calls) == 2 and "FIX THESE" in calls[1] and o["ads"][0]["hook"] == GOOD[0] and "_qa" not in o
    monkeypatch.setattr(fb, "_a_angle", lambda *a: {"ads": [{"name": "Feed", "hook": "Unlock your journey", "headline": "Grow", "primary_text": "Elevate."}]})
    o = fb._a_angle_checked(1, {}, spine, "ads", "", [])
    assert o["_qa"] and all(p.startswith("Feed:") for p in o["_qa"])
