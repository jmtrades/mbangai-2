"""PR 61, section B: one turn's or one build's context never decides the next piece of work on the same thread. Offline."""
import contextvars

import pytest
from operator_ai import (agent, claim_check, connections, ctx_scope, deck_design, grounding, llm, mbang, member_data_guard, output_guard, schema, settings, story_guard, threads,
                         turn_evidence)
from operator_ai import member_context as MC
from operator_ai.agents import reviewer
from tests.test_chat_media_edits import chat, post  # noqa: F401
from tests.test_opus_v5_scenario import LIVE

OWNER = {"username": "owner", "role": "owner"}
VARS = {"thread currency": MC.THREAD_CURRENCY, "thread words": MC.THREAD_SAID, "client": MC.FOR_CLIENT, "message": MC.MESSAGE, "member text": story_guard.MEMBER_TEXT,
        "member names": member_data_guard.KEEP, "price profile": output_guard.PROFILE, "worked sums": claim_check.WORKED, "review ask": reviewer.ASK,
        "deck member": deck_design.MEMBER, "deck slides": deck_design.COUNT, "member build": grounding.MEMBER_BUILD, "evidence": turn_evidence.CURRENT}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(connections, "connection_state", lambda *a, **k: "not_configured")
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def _turn(text, earlier=(), user=OWNER):
    """One real turn on THIS thread, the way a worker runs it (the app copies the request's context; a job or a direct call does not)."""
    schema.init_bound(); threads.init()
    tid = threads.create(user, "money")
    for t in earlier: threads.add_message(tid, "user", t); threads.add_message(tid, "assistant", "Noted.")
    threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
    agent.run_turn(tid, mid, user, text)
    return threads.message(tid, mid) if hasattr(threads, "message") else None


def _state(): return {k: v.get() for k, v in VARS.items()}


def test_a_turn_puts_back_everything_it_set(monkeypatch):
    seen = []; real = agent._run_turn
    def spy(*a):
        out = real(*a); seen.append(_state()); return out
    monkeypatch.setattr(agent, "_run_turn", spy)
    before = _state()
    _turn("thanks", earlier=["Build a page for my client Peak Physio, a \u00a395 injury assessment."])
    assert seen[0]["thread currency"] == "GBP" and "\u00a395" in seen[0]["member text"] and seen[0]["thread words"]   # the turn itself knew all of it
    assert _state() == before
    assert MC.THREAD_CURRENCY.get() == "" and MC.THREAD_SAID.get() == ()


def test_a_turn_that_fails_puts_it_back_too(monkeypatch):
    def boom(*a):
        MC.THREAD_CURRENCY.set("GBP"); story_guard.MEMBER_TEXT.set("x"); output_guard.PROFILE.set({"price": "1"}); raise RuntimeError("stopped")
    monkeypatch.setattr(agent, "_run_turn", boom)
    before = _state()
    with pytest.raises(RuntimeError): _turn("thanks")
    assert _state() == before


def test_a_surrounding_value_is_restored_not_wiped():
    """A turn started inside other work (a resumed or scheduled run) hands that work its own currency back."""
    tok = MC.THREAD_CURRENCY.set("EUR")
    try:
        _turn("thanks", earlier=["my offer is \u00a32,000"])
        assert MC.THREAD_CURRENCY.get() == "EUR"
    finally: MC.THREAD_CURRENCY.reset(tok)


def test_the_next_piece_of_work_keeps_its_own_currency(monkeypatch):
    _turn("thanks", earlier=["Build a page for my client Peak Physio, a \u00a395 injury assessment."])
    t = "The programme is $3,000. Your revenue is $30k a month. You spend $1,500 on tools."
    assert "You spend $1,500 on tools." in MC.one_offer_currency(t, "GBP", "build my deck", "tools: $1,500")
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: {"revenue": "$30k/mo"})
    monkeypatch.setattr(settings, "get", lambda k, d=None: d)
    assert MC.account_currency("owner", "", ads=True) == "USD"


def _owner_build(monkeypatch):
    monkeypatch.setattr(mbang, "write", lambda *a, **k: ({"title": "Ad package", "summary": "Three angles.", "sections": [{"heading": "Angle 1", "body": "**Hook:** Train at home."}],
                                                          "best_practice": "- One idea per ad.", "next_steps": []}, True))
    mbang.run_chat("Make me ads for my home workout offer", {"username": "owner-x", "role": "owner"}, ["ads"])


def test_a_build_puts_back_whose_it_was(chat, monkeypatch):  # noqa: F811
    before = _state(); _owner_build(monkeypatch)
    assert _state() == before


SUM = ("Leads: $6,000 \u00f7 $40 = **150**", "Revenue: 5.25 \u00d7 $5,000 = **$26,250**", "ROAS: $26,250 \u00f7 $6,000 = **about 4.4x**", "$1,143")


def test_the_what_if_keeps_its_revenue_after_an_owner_build(chat, monkeypatch):  # noqa: F811
    _owner_build(monkeypatch)
    text = post(chat, LIVE, [])[1]["text"]
    assert "$26,250" in text and "\u00a3" not in text
    for line in SUM: assert line in text, (line, text)


@pytest.mark.parametrize("prof", [{}, {"price": "\u00a32,000", "currency": "GBP"}])
def test_the_what_if_is_whole_for_a_member_whose_prices_are_checked(chat, monkeypatch, prof):  # noqa: F811
    """A member's own turn always runs the price check (agent sets their profile), so this was the live answer: no Leads, Revenue, ROAS or cost line."""
    real = agent._run_turn
    def member(*a): output_guard.PROFILE.set(prof); return real(*a)
    monkeypatch.setattr(agent, "_run_turn", member)
    text = post(chat, LIVE, [])[1]["text"]
    for line in SUM: assert text.count(line) == 1, (line, text)
    assert "\n- Revenue:" in text and "\n- ROAS:" in text   # one step a line, in order


def test_a_price_nobody_gave_is_still_checked():
    def run():
        output_guard.PROFILE.set({}); claim_check.worked_out("Revenue: 5 \u00d7 $5,000 = **$25,000**")
        return output_guard.guard("Your revenue is $25,000.")[0], output_guard.guard("Members pay $7,777 for this.")[0]
    ok, bad = contextvars.copy_context().run(run)
    assert "$25,000" in ok and "$7,777" not in bad
    assert "$25,000" not in contextvars.copy_context().run(lambda: (output_guard.PROFILE.set({}), output_guard.guard("Your revenue is $25,000.")[0])[1])   # and only in that turn


def test_scoped_survives_a_block_that_ends_in_another_context():
    v = contextvars.ContextVar("t", default=0); cm = ctx_scope.scoped(v)
    contextvars.copy_context().run(cm.__enter__)
    cm.__exit__(None, None, None)
    assert v.get() == 0
