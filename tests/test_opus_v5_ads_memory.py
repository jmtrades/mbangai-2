"""Opus master fix v5, P1-5: a bare "make ads" is one question and no render; a memory answer never contradicts itself. Offline."""
import re

import pytest
from operator_ai import agent, agent_memory, creative_jobs, member_context, memory_recall as M, vague_ads as V
from tests.test_chat_media_edits import chat, post  # noqa: F401


@pytest.mark.parametrize("text,want", [
    ("make ads", True), ("Make me ads", True), ("can you create some ads please?", True), ("make me some new facebook ads", True), ("generate ads for my business", True),
    ("make ads for my coaching offer", False), ("make me 3 image ads", False), ("make a video ad", False), ("write ad copy", False), ("make ads about sleep", False), ("make my ads better", False), ("review my ads", False)])
def test_only_a_bare_ask_is_questioned(text, want): assert V.bare(text) is want


def test_make_ads_asks_one_question_and_renders_nothing(chat, monkeypatch):
    def never(*a, **k): raise AssertionError("a render started")
    for name in ("start", "create", "submit"):
        if hasattr(creative_jobs, name): monkeypatch.setattr(creative_jobs, name, never)
    monkeypatch.setitem(agent.TOOLS, "build", never); monkeypatch.setitem(agent.TOOLS, "creative", never)
    _, m = post(chat, "make ads", []); ev = m["meta"]["events"]
    q = [e for e in ev if e.get("t") == "question"]
    assert len(q) == 1 and 3 <= len(q[0].get("options") or q[0].get("chips") or []) <= 4, ev
    assert m["text"].count("?") <= 1 and not [e for e in ev if e.get("t") == "card"]


def test_the_saved_offer_is_in_the_question(monkeypatch):
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: {"offer": "12-week sleep reset"})
    q, opts = V.question({"username": "x"})
    assert "12-week sleep reset" in q and all("12-week sleep reset" in o for o in opts) and q.count("?") == 1
    assert not any(V.bare(o) for o in opts)
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: {})
    assert not any(V.bare(o) for o in V.question({"username": "x"})[1])


@pytest.mark.parametrize("text", ["what do you remember about me", "What do you already know about me?", "what do you know about my business?", "what do you have saved about me", "show me your memory", "do you remember what I told you?", "what have you stored about me", "what have I told you?"])
def test_the_question_is_recognised(text): assert agent.RECALL.search(text)


@pytest.mark.parametrize("text", ["what do you know about Acme Fitness?", "what do you know about Facebook ads", "remember my close rate is 22%", "what have I told you to do today"])
def test_other_questions_are_not(text): assert not agent.RECALL.search(text)


def test_stored_facts_are_listed_with_no_contradiction_and_no_maths_question(chat):
    who = chat.me if hasattr(chat, "me") else None
    post(chat, "remember my agency makes \u00a330k a month", []); post(chat, "remember my close rate is 22%", [])
    _, m = post(chat, "what do you remember about me?", [])
    assert "\u00a330k" in m["text"] and "22%" in m["text"] and "$30k" not in m["text"]
    assert not re.search(r"nothing (?:stored|saved|extra)|don't have anything", m["text"], re.I) and "?" not in m["text"] and "math" not in m["text"].lower()


def test_with_nothing_saved_it_says_so_once(monkeypatch):
    monkeypatch.setattr(agent_memory, "items", lambda u: []); monkeypatch.setattr(member_context, "profile", lambda *a, **k: {})
    monkeypatch.setattr("operator_ai.member_memory.recall_answer", lambda *a, **k: None)
    assert M.answer({"username": "x"}) == ([], M.NOTHING)


def test_a_written_contradiction_keeps_only_the_true_half():
    s = "I have nothing stored in memory about your business beyond what you've told me before: you run a \u00a330k/mo agency."
    assert M.consistent(s) == "Here's what you've told me: you run a \u00a330k/mo agency."
    ok = "I don't have anything saved about you yet."; assert M.consistent(ok) == ok
