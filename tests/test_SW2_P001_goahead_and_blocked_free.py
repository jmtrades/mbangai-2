"""PART 1 (d15112ae retest) items 4 and 5: SW-2 (-> LT-61) and the P0-01 completion (AG-10b, -> LT-40).

SW-2: "Email isn't connected yet, so nothing ran and nothing was sent, posted or charged." was billed as a -2 "Chat answer". A turn that
ends at a connect state or a pre-flight block costs 0, with the ledger label naming why; the reply and the ledger never disagree.

P0-01: only "Yes, go ahead and build it." was caught. "Great, go ahead." asked in the same chat (after the first 0-credit "already
done" reply) rebuilt and charged 15. Every plain go-ahead phrasing after a finished build returns it at 0, also after an earlier
"already done" reply; and that reply no longer opens with broken markdown ("- Title**: [open it]").
CONTROLLED: no network, no AI."""
from types import SimpleNamespace

import pytest

from operator_ai import agent, paused_builds, threads

U = {"username": "qa-sw2", "role": "client"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    from operator_ai import sites
    monkeypatch.setattr(sites, "mine", lambda user: [])
    monkeypatch.setattr(paused_builds, "awaiting", lambda username=None, limit=20: [])


def _thread():
    threads.init()
    tid = threads.create(U, "QA TEST go-ahead variants")
    threads.add_message(tid, "user", "Write my sales copy for the 12-week programme.")
    threads.add_message(tid, "assistant", "Here it is.", meta={"agent": 1, "status": "done",
                        "deliverables": [{"id": 5101, "skill": "copy", "title": "12-week fat loss programme for dads over 40"}]})
    return tid


@pytest.mark.parametrize("text", ["Great, go ahead.", "ok do it", "yes please", "build it", "Yes, go ahead and build it.", "Sure, go for it!",
                                  "yes", "Okay, make it"])
def test_every_plain_goahead_returns_the_finished_build_at_0(text):
    tid = _thread()
    out = agent._already_built(U, tid, text)
    assert out and "5101" in out and "charged" in out.lower(), (text, out)


def test_second_goahead_after_an_already_done_reply_still_returns_it():
    tid = _thread()
    first = agent._already_built(U, tid, "Yes, go ahead and build it.")
    threads.add_message(tid, "user", "Yes, go ahead and build it.")
    threads.add_message(tid, "assistant", first, meta={"agent": 1, "status": "done"})
    again = agent._already_built(U, tid, "Great, go ahead.")
    assert again and "5101" in again, again


def test_already_done_reply_has_clean_markdown():
    out = agent._already_built(U, _thread(), "Great, go ahead.")
    first_item = [ln for ln in out.splitlines() if "5101" in ln][0]
    assert first_item.count("**") % 2 == 0 and "**:" not in first_item, first_item
    assert "12-week fat loss programme for dads over 40" in first_item


def test_redo_still_rebuilds():
    tid = _thread()
    for text in ("write it again", "make a new version", "do it again with a new angle"):
        assert agent._already_built(U, tid, text) is None, text


@pytest.mark.parametrize("reply", [
    "Email isn't connected yet, so nothing ran and nothing was sent, posted or charged.",
    "Google Ads isn't connected, so I couldn't start the campaign. Nothing ran.",
    "That's blocked: spending on ads needs your approval first, so nothing ran.",
])
def test_SW2_connect_state_or_block_turn_costs_0_with_the_reason(reply):
    turn = SimpleNamespace(text=reply, events=[], deliverables=[], clarifying=False, _step_status={})
    assert agent._nothing_made(turn), reply
    why = agent._no_charge_reason(turn).lower()
    assert "not connected" in why or "blocked" in why, why
    assert "question back" not in why
