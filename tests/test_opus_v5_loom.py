"""Opus master fix v5, P1-3: a 30-second Loom opener is judged as an opener; no method or tool names; no invented prospect facts. Offline."""
import json
import re

import pytest
from operator_ai import llm, loom_opener as L, rubrics
from operator_ai.agents import reviewer as R
from tests.test_chat_media_edits import chat  # noqa: F401

OPENER = ("Hey Sarah, it's Tom. I run ads for skin clinics and I had one idea for getting more consultations booked at your clinic. "
          "It takes two minutes to explain. Want me to send it over?")
BANNED = re.compile(r"5\s*[-\u2013]\s*15|5\s*\+|five or more|\bSOPs?\b|fly\s?trap|lucid\s?chart|laser|instagram reel", re.I)


def model(monkeypatch, kind="opener"):
    seen = []
    crit = [{"key": k, "score": 4, "issue": "This ignores the SOP rule for length. It is too short.", "quote": "I had one idea for getting more consultations booked at your clinic.",
             "fix": "Expand to 5+ minutes. Show a simple Fly Trap diagram or Lucidchart. Name one idea in the first line."} for k in
            [c["key"] for c in rubrics.RUBRICS["loom_opener" if kind == "opener" else "loom_transcript"]["criteria"]]]
    score = {"criteria": crit, "summary": "The idea is clear. Expand the video to 5-15 minutes.",
             "top_fixes": ["Expand to 5+ minutes and show a Fly Trap diagram.", 'Open with "I saw your latest Instagram reel on the new laser treatment and loved it."', "Put the clinic's name in the first line."],
             "rewrite": "Hey Sarah, I saw your latest Instagram reel on the new laser treatment. I had one idea for your clinic. Want it?"}
    deep = {"verdict": "Good start. The SOP says 5-15 minutes.", "working": ["One clear ask."], "fixes": [{"title": "Opening line", "before": "Hey Sarah, it's Tom.", "after": "Hey Sarah, I saw your new laser treatment.", "why": "The SOP wants their name first."}],
            "rewrite": "Hey Sarah, I noticed your latest reel on laser treatment. I had one idea for getting more consultations booked. Want me to send it over?", "next_moves": ["Record it as a 5-15 minute Loom.", "Send it today."]}
    def reply(system, user, **k):
        seen.append(system); return json.loads(json.dumps(score if "Audit the student" in system else deep)), 0.1
    monkeypatch.setattr(llm, "available", lambda *a, **k: True); monkeypatch.setattr(llm, "chat", reply)
    return seen


def shown(o):
    keep = {k: o.get(k) for k in ("summary", "top_fixes", "rewrite", "answer", "type_label")}
    keep["criteria"] = [[c["label"], c["issue"], c["fix"], c.get("evidence")] for c in o["criteria"]]; keep["deep"] = {k: v for k, v in (o.get("deep") or {}).items() if k != "sources"}
    keep["lines"] = [[f["issue"], f["fix"]] for f in o.get("line_fixes") or []]
    return json.dumps(keep, ensure_ascii=False)


def test_a_30_second_opener_is_judged_as_an_opener(chat, monkeypatch):
    seen = model(monkeypatch); tok = R.ASK.set("Critique my 30-second Loom opener")
    try: o = R.run(OPENER, "loom_transcript", None)
    finally: R.ASK.reset(tok)
    text = shown(o)
    assert o["type_label"] == L.LABEL and not BANNED.search(text), BANNED.search(text)
    assert "30 to 90 seconds" in text and L.NEUTRAL in text and any("30 to 90 seconds" in s for s in seen)
    assert "one idea" in text.lower() and "Put the clinic's name in the first line." in text


def test_with_no_model_the_opener_is_still_not_told_to_be_longer(chat, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False)
    def down(*a, **k): raise llm.LLMError("offline")
    monkeypatch.setattr(llm, "chat", down); tok = R.ASK.set("review my loom intro")
    try: o = R.run(OPENER, "loom_transcript", None)
    finally: R.ASK.reset(tok)
    assert not BANNED.search(shown(o))


def test_a_full_pitch_keeps_a_longer_range_in_plain_words(chat, monkeypatch):
    model(monkeypatch, "full"); tok = R.ASK.set("Review my full cold video pitch")
    try: o = R.run(OPENER + " " + "Here is how the strategy turns into booked consultations each week. " * 60, "loom_transcript", None)
    finally: R.ASK.reset(tok)
    text = shown(o)
    assert o["type_label"] != L.LABEL and re.search(r"5-15|5\+", text) and not re.search(r"\bSOP|fly\s?trap|lucid", text, re.I)
    assert "a simple visual of the strategy" in text


@pytest.mark.parametrize("text,ask,want", [
    ("word " * 60, "critique this 30-second loom opener", True), ("word " * 60, "review my loom", True), ("word " * 900, "review my loom", False),
    ("word " * 700, "review my first-touch loom", True), ("word " * 60, "review my 10 minute loom pitch", False), ("word " * 60, "review my full video pitch", False), ("word " * 500, "check my 90 sec loom", True)])
def test_purpose_and_length_choose_the_rubric(text, ask, want): assert L.is_opener(text, ask) is want


def test_a_supplied_fact_is_kept_and_an_invented_one_is_not():
    fact = "I saw your reel on laser hair removal."
    assert L.tidy(fact, "They posted a reel about laser hair removal") == fact
    assert L.tidy(fact, OPENER) == L.NEUTRAL
    assert L.tidy("Lead with the result. Cut the last line.", OPENER) == "Lead with the result. Cut the last line."


@pytest.mark.parametrize("a,b", [("Show a simple Fly Trap diagram or Lucidchart.", "Show a simple visual of the strategy."), ("Use a Lucidchart to explain it.", "Use a simple visual of the strategy to explain it."),
                                 ("This ignores the SOP rule.", "This ignores the rule."), ("  - keep this indent", "  - keep this indent")])
def test_plain_wording(a, b): assert L.plain(a) == b
