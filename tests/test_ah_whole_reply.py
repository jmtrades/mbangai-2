"""B5: a reply that was cut says so, "here it is:" is never the end of one, and fewer pieces than asked for are counted out loud."""
import json

import pytest

from operator_ai import completeness as C, llm, turn_evidence
from tests.audit596_kit import client, model, turn


class Stream:
    status_code, text = 200, ""
    def __init__(self, pieces, end): self.pieces, self.end = pieces, end
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): pass
    def iter_lines(self):
        for p in self.pieces: yield "data: " + json.dumps({"choices": [{"delta": {"content": p}}]})
        yield "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": self.end}]})
        yield "data: [DONE]"


@pytest.fixture
def provider(monkeypatch):
    """The real stream reader over canned provider answers, in order. No network, no key, no ledger."""
    sent, answers = [], []
    monkeypatch.setattr(llm, "_proxied", lambda: False); monkeypatch.setattr(llm, "_off", lambda: False); monkeypatch.setattr(llm, "_stub_on", lambda: False)
    monkeypatch.setattr(llm, "_load_key", lambda: "x"); monkeypatch.setattr(llm, "_ensure_supplier", lambda: None)
    monkeypatch.setattr(llm, "_ledger_begin", lambda *a, **k: 1); monkeypatch.setattr(llm, "_ledger_end", lambda *a, **k: None); monkeypatch.setattr(llm, "_record", lambda *a, **k: None)
    monkeypatch.setattr("operator_ai.media_providers.guard_model", lambda m: None)
    monkeypatch.setattr(llm.httpx, "stream", lambda *a, **k: (sent.append(k["json"]), Stream(*answers.pop(0)))[1])
    return sent, answers


def test_a_capped_answer_is_continued_once(provider):
    sent, answers = provider
    answers += [(["Start with one clear ", "promise and then"], "length"), ([" prove it with a story."], "stop")]
    assert "".join(llm.stream("s", "u")) == "Start with one clear promise and then prove it with a story."
    assert len(sent) == 2 and "promise and then" in sent[1]["messages"][1]["content"]


def test_still_cut_after_one_more_go_is_said(provider):
    sent, answers = provider
    answers += [(["Start with one clear promise and then"], "length"), ([" prove it with"], "length")]
    out = "".join(llm.stream("s", "u"))
    assert out.endswith(C.UNFINISHED) and C.has_notice(out) and len(sent) == 2


def test_a_finished_answer_is_left_alone(provider):
    sent, answers = provider
    answers += [(["Start with one clear promise."], "stop")]
    assert "".join(llm.stream("s", "u")) == "Start with one clear promise." and len(sent) == 1


def test_a_capped_plain_answer_is_remembered_for_the_reply(monkeypatch):
    text = "Lead with the promise. " * 14 + "Then show how the"
    def one(*a, **k): llm._ended({"finish_reason": "length"}); return text, 0.1
    monkeypatch.setattr(llm, "_chat_one", one)
    ev = turn_evidence.Evidence(1); tok = turn_evidence.CURRENT.set(ev)
    try: out, _ = llm.chat("s", "u")
    finally: turn_evidence.CURRENT.reset(tok)
    assert out.endswith("Lead with the promise.") and ev.cuts
    assert C.whole_reply(out, "", False, ev.cuts) == (out + "\n\n" + C.UNFINISHED, "cut")


FIVE = "Here are your ads:\n\n1. Tired of diets that end by Friday?\n2. Dads over 35, this one is for you.\n3. Your gym bag misses you."


@pytest.mark.parametrize("text,asked,why", [
    ("Here it is:", "write me a headline", "nothing_after"), ("Sure. Here's your headline:\n\nWant another one?", "write me a headline", "nothing_after"),
    ("Here are your five ads:\n\n", "write five ads", "nothing_after"),
    ("Your offer is clear and the price is fair for what people get. The page buries the promise under three paragraphs, so move it to the top. Then ask for the call.\n\nHere's the new opening:", "fix my page", "last_part_empty"),
    (FIVE, "write five ads for my gym", "fewer_than_asked"), (FIVE, "Give me 5 short ads", "fewer_than_asked"),
    ("**Ad 1**\nTired of diets?\n\n**Ad 2**\nDads over 35.", "make 3 ads", "fewer_than_asked")])
def test_what_is_missing_is_said(text, asked, why):
    out, got = C.whole_reply(text, asked)
    assert got == why and out != text
    if why == "fewer_than_asked": assert "You asked for" in out and "write the other" in out
    else: assert C.NOTHING_CAME in out and not out.rstrip().endswith(":")


@pytest.mark.parametrize("text,asked", [
    (FIVE, "write three ads"), (FIVE, "write me some ads"), (FIVE, "I run 5 ads a week, what should I say in the next ones?"), (FIVE + "\n\nI only wrote three, because the other angles repeat.", "write five ads"),
    ("Here's your headline: Lose 10 kg without giving up weekends.", "write me a headline"), ("Here's your headline:\n\nLose 10 kg without giving up weekends.\n\nWant another one?", "write me a headline"),
    ("Here's how to do it:\n\n- Post once a day\n- Reply to every comment", "how do I get leads"), ("Do these in order:\n\n1. Fix the page.\n2. Raise the price.", "I sent 9 emails, what now?"),
    ("Two groups.\n\n1. One\n2. Two\n\nMore:\n\n1. Three\n2. Four", "write 6 hooks"), ("What do you sell?", "write 5 ads"), ("Here are the numbers so far: 40 booked, 22 showed.", "how did I do")])
def test_a_whole_reply_is_left_alone(text, asked): assert C.whole_reply(text, asked) == (text, "")


def test_a_card_on_screen_counts_as_the_piece(): assert C.whole_reply("Here it is:", "make 5 ads", shown=True) == ("Here it is:", "")


@pytest.mark.parametrize("mode,said", [("on", True), ("shadow", False), ("off", False)])
def test_in_chat_an_empty_answer_is_owned_up_to(monkeypatch, mode, said):
    monkeypatch.setenv("OPERATOR_TURN_LEDGER", mode)
    o = client("student"); model(monkeypatch, reply="Here it is:")
    _, m = turn(o, "what is one thing I should fix first in my business?")
    assert (C.NOTHING_CAME in m["text"]) is said
