"""Opus master fix v5, P1-2: revenue, prices and goals keep the symbol they were given; only ad budgets follow a known ad account. Offline."""
import json

import pytest
from operator_ai import agent, mbang, member_context as MC, settings


@pytest.mark.parametrize("text", [
    "You want to scale to $100k/mo in 90 days.", "Your revenue is $30k per month.", "You run a $30k/mo coaching business.", "Scale to $100k a month.", "The programme is $5,000.",
    "Price it at $497 a month.", "At 10 clients you make $1,000 a day.", "Your goal is $100k/mo, so grow the ad budget slowly.", "Mastermind: $49/month."])
def test_revenue_goals_and_prices_are_never_relabelled(text):
    assert MC.ad_budget_currency(text, "GBP") == text


@pytest.mark.parametrize("text,want", [
    ("Start at $20/day per ad set.", "Start at \u00a320/day per ad set."), ("Your ad spend of $3k a month is fine.", "Your ad spend of \u00a33k a month is fine."), ("Keep CPL under $30.", "Keep CPL under \u00a330."),
    ("With an ad budget of $50 a day you can reach $100k/mo.", "With an ad budget of \u00a350 a day you can reach $100k/mo.")])
def test_real_ad_budgets_still_follow_the_account(text, want):
    assert MC.ad_budget_currency(text, "GBP") == want


def _reply(monkeypatch, asked, reply, *, earlier="", profile=None, live=None):
    monkeypatch.setattr(agent.Turn, "persist", lambda self, *a, **k: None, raising=False)
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: dict(profile or {}))
    if live:
        from operator_ai import meta_ads
        monkeypatch.setattr(meta_ads, "mode", lambda: "live"); real = settings.get
        monkeypatch.setattr(settings, "get", lambda k, d=None: live if k == "meta_currency" else real(k, d))
    tok = MC.THREAD_CURRENCY.set(earlier)
    try:
        t = agent.Turn(None, None, {"username": "owner", "role": "owner"}); t.user_text = asked; t.text = reply
        try: agent.Turn.finish(t)
        except Exception: pass
        return t.text
    finally: MC.THREAD_CURRENCY.reset(tok)


def test_the_live_goal_keeps_its_dollars(monkeypatch):
    out = _reply(monkeypatch, "I want to scale to $100k/mo in 90 days", "You want to scale to $100k/mo in 90 days. Start at $50/day per ad set.", profile={"currency": "GBP"}, live="GBP")
    assert "$100k/mo" in out and "$50/day" in out and "\u00a3" not in out


def test_a_symbol_from_earlier_in_the_chat_stands(monkeypatch):
    out = _reply(monkeypatch, "so what should I spend?", "Start at $50/day per ad set.", earlier="USD", profile={"currency": "GBP"}, live="GBP")
    assert "$50/day" in out


def test_a_known_ad_account_shows_budgets_in_its_currency(monkeypatch):
    assert "\u00a350/day" in _reply(monkeypatch, "what should I spend?", "Start at $50/day per ad set.", live="GBP")


def test_an_unknown_ad_account_leaves_the_text_as_written(monkeypatch):
    assert "$50/day" in _reply(monkeypatch, "what should I spend?", "Start at $50/day per ad set.")


def test_a_saved_owner_piece_keeps_revenue_and_price(monkeypatch):
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: {"currency": "GBP"})
    did = mbang.save("owner", "ads", "Plan", "ad plan", "# Plan\n\nYou run a $30k/mo business and want $100k/mo.\n\nThe offer is $5,000.\n\nRun 2 ad sets at $20/day each.\n", [], {}, None, False)
    md = mbang.deliverable(did)["markdown"]
    assert "$30k/mo" in md and "$100k/mo" in md and "$5,000" in md and "\u00a320/day" in md


def test_a_members_piece_keeps_their_revenue_and_their_own_amounts():
    t = "The programme is $3,000. Your revenue is $30k a month. You spend $1,500 on tools."
    assert MC.one_offer_currency(t, "GBP", "build my deck", "tools: $1,500") == "The programme is \u00a33,000. Your revenue is $30k a month. You spend $1,500 on tools."
    assert MC.one_offer_currency("Invest \u00a33,000, or $3000.", "USD", "my $3k offer", "\u00a33,000 offer") == "Invest $3,000, or $3,000."


def test_their_own_numbers_say_the_currency_before_the_practice_account(monkeypatch):
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: {"revenue": "$30k/mo"})
    monkeypatch.setattr(settings, "get", lambda k, d=None: d); monkeypatch.setattr(MC, "current_message", lambda: "")
    assert MC.account_currency("owner", "", ads=True) == "USD"


def test_a_real_chat_remembers_the_symbol_typed_earlier(monkeypatch):
    """Through run_turn: the symbol comes from the member's own earlier messages, and a chat without one stays unset."""
    from operator_ai import question_gate, threads
    from operator_ai import schema
    schema.init_bound(); threads.init()
    user = {"username": "owner", "role": "owner"}; seen = []
    monkeypatch.setattr(question_gate, "strip_fill", lambda t: t)
    class Stop(Exception): pass
    from operator_ai import attached_creative   # noqa: F401  (imported by the turn right after the currency is read)
    real = MC.THREAD_CURRENCY
    class Spy:
        def set(self, v): seen.append(v); return real.set(v)
        def get(self, *a): return real.get(*a)
        def reset(self, t): return real.reset(t)
    monkeypatch.setattr(MC, "THREAD_CURRENCY", Spy())
    def turn(earlier):
        tid = threads.create(user, "money"); seen.clear()
        for t in earlier: threads.add_message(tid, "user", t); threads.add_message(tid, "assistant", "Noted.")
        threads.add_message(tid, "user", "thanks"); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        try: agent.run_turn(tid, mid, user, "thanks")
        except Exception: pass
        return seen[-1]
    assert turn(["my offer is $5,000"]) == "USD" and turn(["my offer is \u00a32,000", "ok"]) == "GBP" and turn(["hello there"]) == ""
