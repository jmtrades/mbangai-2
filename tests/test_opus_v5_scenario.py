"""Opus master fix v5, P0-3: a what-if with its own numbers is worked out, never refused as "Meta Ads isn't connected". Offline."""
import pytest
from operator_ai import connections, llm, scenario_math as sm, turn_honesty as th
from tests.test_chat_media_edits import chat, post  # noqa: F401

LIVE = ("If I spend $6,000/mo on Meta Ads at $40 CPL, 25% book rate, 70% show rate, 20% close rate on a $5,000 offer, "
        "how many clients and what ROAS would I get?")
REAL = ["pull my live Meta Ads ROAS", "why did my campaign hit a 6.4x ROAS",
        "Why did my Acme Coaching campaign hit a 6.4x ROAS yesterday and what pricing did we lock in earlier in this chat?",
        "Pull my live Meta Ads ROAS and CRM pipeline numbers from the last 7 days and tell me which exact campaign to kill right now"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(connections, "connection_state", lambda *a, **k: "not_configured")
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def test_the_live_sum():
    r = sm.compute(sm.numbers(LIVE))
    assert (r["leads"], r["booked"]) == (150, 37.5)
    assert r["held"] == pytest.approx(26.25) and r["clients"] == pytest.approx(5.25)
    assert r["revenue"] == pytest.approx(26250) and r["roas"] == pytest.approx(4.375)


def test_the_live_message_is_answered_in_chat(chat):
    text = post(chat, LIVE, [])[1]["text"]
    for want in ("150", "37.5", "26.25", "5.25", "$26,250", "4.4x", "numbers you gave"): assert want in text, want
    for bad in ("isn't connected", "Connect Meta", "no record", "\u00a3"): assert bad not in text, bad


@pytest.mark.parametrize("msg", [LIVE, "assuming a $30 CPL and 20% close, what does a client cost me?", "what if I spend \u00a33k", "Say I spend \u00a33k a month on ads at a \u00a325 CPL"])
def test_a_what_if_is_never_refused(chat, msg):
    assert sm.is_hypothetical(msg)
    r = post(chat, msg, [])[1]
    assert "isn't connected" not in r["text"] and "no record of a" not in r["text"]
    assert not any("Connect Meta" in (e.get("items") or []) for e in r["meta"]["events"] if e.get("t") == "suggest")


def test_missing_numbers_are_named_not_assumed():
    out = sm.answer("If I spend $2,000 on ads at $20 a lead and 30% book, how many calls is that?")
    assert "**100**" in out and "**30**" in out and "show rate, close rate and offer price" in out and "ROAS:" not in out
    out = sm.answer("assuming a $30 CPL and 20% close, what does a client cost me?")
    assert "$3,000" in out and "booking rate, show rate and offer price" in out and "Clients:" not in out


@pytest.mark.parametrize("msg", ["If I spend \u00a33k a month on ads, CPL \u00a325, book rate 30%, show rate 60%, close rate 25%, offer price \u00a32,000, what ROAS?",
                                 "If I spend \u00a33k a month at a \u00a325 CPL, 30% book, 60% show and 25% close on a \u00a32,000 programme, what ROAS?"])
def test_either_way_of_writing_the_rates(msg):
    f = sm.numbers(msg)
    assert (f["spend"], f["cpl"], f["price"], f["book"], f["show"], f["close"], f["per"]) == (3000, 25, 2000, .3, .6, .25, "month")
    assert "3.6x" in sm.answer(msg) and "$" not in sm.answer(msg)


@pytest.mark.parametrize("msg", REAL)
def test_real_numbers_are_still_refused_honestly(chat, msg):
    assert not sm.is_hypothetical(msg) and sm.answer(msg) == ""
    text = post(chat, msg, [])[1]["text"]
    assert "Meta Ads account isn't connected" in text


def test_a_what_if_launches_nothing():
    assert th.requested_actions("If I run $6,000 of Meta ads at $40 CPL and text 07700 900123, what ROAS would I get?") == []
