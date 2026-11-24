"""DFY A2 / AG-31 (J-01 test_J01_numeric_examples_sane, test_J01_no_owner_tone_prefill): a text answer in "How long it takes (days)" or
"Clients you can take on a month" blocked Save with "numbers only, like 1500" (an odd example for days or clients), and Step 3 prefilled a
brand-new member's tone with the platform's stock operator voice. CONTROLLED: no network."""
import pytest

from operator_ai import member_onboard as M, settings, voice_style as vs, workers


def _step(k):
    return next(s for s in M.STEPS if any(f[0] == k for f in s["fields"]))


@pytest.mark.parametrize("k,typed,want", [("timeframe_days", "42 days", "42"), ("capacity", "about 10 a month", "10"), ("price", "£1,500", "1500")])
def test_AG31_a_number_inside_words_is_accepted(k, typed, want):
    out, errs = M._clean(_step(k), {k: typed})
    assert not errs and out[k] == want, (out, errs)


@pytest.mark.parametrize("k,example", [("timeframe_days", "like 30"), ("capacity", "like 10"), ("price", "like 1500")])
def test_AG31_number_error_example_fits_the_field(k, example):
    out, errs = M._clean(_step(k), {k: "lots"})
    assert errs and example in errs[0] and (k == "price" or "1500" not in errs[0]), errs


@pytest.mark.parametrize("stock", [vs.NEUTRAL_SPEAKING_STYLE, vs.SPEAKING_STYLE])
def test_AG31_stock_voice_is_never_a_members_tone(monkeypatch, stock):
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": {}})
    orig = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"speaking_style": stock} if k == "personality" else ({} if k == "business" else orig(k, d)))
    assert M.answers("qa-ag31")["tone"] == ""


def test_AG31_members_own_tone_is_kept(monkeypatch):
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": {}})
    orig = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"speaking_style": "warm, plain, a bit cheeky"} if k == "personality" else ({} if k == "business" else orig(k, d)))
    assert M.answers("qa-ag31")["tone"] == "warm, plain, a bit cheeky"
