"""Opus master fix v5, P0-10: a named sales objection gets the words to say; internal layer notes never reach a step card. Offline."""
import json
import re

import pytest
from operator_ai import agent, llm, member_method, objection as O, step_notes as S
from operator_ai.agents import coach
from tests.test_chat_media_edits import chat, post  # noqa: F401

SPOUSE = "A prospect on a $5,000 coaching sales call just said 'I need to talk to my spouse first'. Give me the exact word-for-word script to handle it."
LEAK = re.compile(r"Method layer|Enrichment layer|ads_library|ref_sales_line|passages?|\blessons?\b", re.I)


@pytest.fixture
def no_ai(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


@pytest.mark.parametrize("text,k", [
    (SPOUSE, "partner"), ("What do I say when they say 'I need to think about it'?", "think"), ("How do I handle 'it's too expensive' on a sales call?", "price"),
    ("How should I handle a lead who says it's too expensive?", "price"), ("What should my closer say when someone says they don't have time?", "time"),
    ("Give me a script for when a prospect says my wife handles the money", "partner"), ("How do I handle the spouse objection?", "partner"),
    ("What do I say when a client says I've tried a coach before?", "trust")])
def test_objection_questions_are_recognised(text, k):
    assert O.wants(text) and O.kind(text) == k


@pytest.mark.parametrize("text", [
    "How do I handle objections?", "Write my sales call script for a £3k offer", "Write an ad for people who think it's too expensive", "How do I tell my wife I'm quitting my job?",
    "Write me 3 emails for leads who said it's too expensive", "Review my sales call: Rep: hi. Prospect: I need to think about it.", "My partner and I run a gym", "How much should I charge?",
    "I got this DM from a prospect: 'too expensive for me'. Write a reply", "Role-play a prospect who needs to talk to his wife"])
def test_other_requests_are_left_alone(text): assert not O.wants(text)


def test_the_live_spouse_prompt_gets_words_for_a_spouse(chat, no_ai):
    _, m = post(chat, SPOUSE, [])
    text = m["text"]; steps = json.dumps(m)
    assert text.lower().count("spouse") >= 3 and "word for word" in text and "\u201c" in text and "three of us" in text
    assert "How to run the sales call" not in text and "Lead with questions" not in text and not LEAK.search(steps) and "webinar" not in text.lower()


def test_the_lines_use_the_word_they_used():
    t = O.plain("partner", "she said my husband will decide")
    assert "your husband" in t and "spouse" not in t


@pytest.mark.parametrize("k", list(O._PLAIN))
def test_every_fallback_is_clean_and_specific(k):
    from operator_ai import clean_text, guardrails
    t = O.plain(k)
    assert "[" not in t and not clean_text.holes(t) and guardrails.redact_deceptive(t)[0] == t and t.count("\u201c") >= 4 and "sales call" not in t.split("\n")[0]


def test_a_written_answer_must_be_about_the_spouse(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: True)
    drafts = [{"why": "A generic view.", "say": ["Lead with questions about where they are.", "Handle doubts by asking what is behind them."]},
              {"why": "They want to agree it together.", "say": ["\u201cThat makes sense, what will your spouse ask first?\u201d", "\u201cShall the three of us talk tomorrow with your spouse?\u201d"], "push": "\u201cNo problem at all.\u201d", "next": "Invite both next time."}]
    monkeypatch.setattr(member_method, "writer_notes", lambda *a, **k: ()); monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: (drafts.pop(0), {}))
    out = O.answer(SPOUSE)
    assert not drafts and "three of us talk tomorrow" in out and "Lead with questions" not in out


def test_the_coach_card_for_a_named_objection_is_not_the_general_one(no_ai):
    title, steps = coach._method_card("How do I handle the spouse objection on a sales call?")
    assert "spouse" in title.lower() and any("three of us" in x for x in steps)
    assert "spouse" not in json.dumps(coach._method_card("How do I run a sales call?")).lower()


# ---------------------------------------------------------------- notes
@pytest.mark.parametrize("role", ["owner", "client"])
def test_only_listed_notes_reach_a_step(role):
    t = agent.Turn(None, None, {"username": "u", "role": role})
    keep = "Using your business profile for context."
    t.step("s", label="Working", notes=["Method layer: added 2 passages from the matched framework's source lessons.", keep,
                                         "Enrichment layer: 5 reference passages added after the programme's own passages (ads_library, ref_sales_line).",
                                         "Not a listed note.", "Programme method: the answer rests on 3 method notes; marked partial coverage (provenance: method).",
                                         "The pages didn't build this time (TimeoutError); the document is saved."])
    ev = [e for e in t.events if e.get("t") == "step"][-1]
    assert ev["notes"] == [keep, "The pages didn't build this time; the document is saved."] and not LEAK.search(json.dumps(ev))


def test_a_new_kind_of_note_is_private_until_listed():
    assert S.visible(["Reranked 40 rows with dense scores.", None, "Written: Hooks bank (12s)."]) == ["Written: Hooks bank (12s)."]
