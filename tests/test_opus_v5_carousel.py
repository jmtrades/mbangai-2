"""Opus master fix v5, P1-4: the number of slides asked for is the number delivered, in chat copy, in pictures and in decks. Offline."""
import json

import pytest
from operator_ai import carousel_copy as C, creative_sets as CS, deck_design as DD, inhouse_ad as I, llm, member_method
from tests.test_chat_media_edits import chat, post  # noqa: F401

ASK = "Write a 5-slide Instagram carousel for busy dads who want to lose weight without the gym. Give me the exact slide-by-slide headline + body copy."


@pytest.mark.parametrize("text,n", [(ASK, 5), ("a seven slide carousel", 7), ("a carousel of 6", 6), ("make a carousel with 5 tips", 0), ("a carousel in 3 sizes", 0), ("make a carousel", 0), ("a 6-page Instagram carousel", 6)])
def test_the_count_is_read(text, n): assert C.count(text) == n


@pytest.mark.parametrize("text,want", [
    (ASK, True), ("Draft the slide-by-slide copy for an organic Instagram carousel about sleep", True), ("make me a carousel post", False), ("Make post 2 a carousel", False), ("make me a 5-slide carousel ad", False),
    ("Write 10 slides for my webinar deck", False), ("design images for a 5-slide carousel", False), ("review the copy on my 5-slide carousel", False), ("Rewrite the copy on my 5-slide carousel", False)])
def test_only_written_slides_are_taken(text, want): assert C.wants(text) is want


def writer(monkeypatch, *drafts):
    seen, left = [], list(drafts)
    monkeypatch.setattr(llm, "available", lambda *a, **k: True); monkeypatch.setattr(member_method, "writer_notes", lambda *a, **k: ())
    def chat_(notes, system, user, **k): seen.append(system); return left.pop(0), {}
    monkeypatch.setattr(member_method, "writer_chat", chat_)
    return seen


def slides(n, **over):
    out = [{"headline": f"Point number {i} for dads", "body": f"One plain sentence for slide {i}."} for i in range(1, n + 1)]
    if over: out[-1].update(over)
    return {"slides": out, "caption": "Save this for Monday."}


def test_the_exact_ask_gives_exactly_five_slides_in_the_chat(chat, monkeypatch):
    seen = writer(monkeypatch, slides(6), slides(5, body="Drop your Name / Email below."), slides(5))
    _, m = post(chat, ASK, []); text = m["text"]
    assert text.count("**Headline:**") == text.count("**Body:**") == 5 and "**Slide 5**" in text and "Slide 6" not in text
    assert len(seen) == 3 and "exactly 5 slides" in seen[1] and "Email" not in text
    assert not [e for e in m["meta"]["events"] if e.get("t") == "card"]


def test_nothing_usable_is_said_plainly(chat, monkeypatch):
    writer(monkeypatch, slides(6), slides(4), {})
    _, m = post(chat, ASK, [])
    assert "couldn't write your 5 slides" in m["text"] and "Nothing was made" in m["text"]


COPY = {**I.default_copy(), "headline": "Lose weight without the gym", "bullets": ["Eat the same dinners", "Walk after work", "Sleep at ten", "Plan Sunday"], "hook_lines": ["a", "No gym needed at all"], "cta": "Book a call"}


@pytest.mark.parametrize("n", [2, 3, 4, 5, 6, 7])
def test_a_rendered_carousel_has_the_number_asked_for(n):
    s = I.carousel_slides(COPY, n); assert len(s) == n and s[0]["headline"] == COPY["headline"]
    heads = " ".join(x["headline"] for x in s)
    if n > 2: assert all(b in heads for b in COPY["bullets"])   # a shorter set folds points together, it never drops one
    tok = I.SLIDES.set(n)
    try: assert len(I.carousel_slides(COPY)) == n
    finally: I.SLIDES.reset(tok)


def test_with_no_count_the_carousel_is_as_before(): assert I.carousel_slides(COPY) == I._carousel_slides(COPY)


def test_a_creative_set_reads_the_count():
    assert CS.plan("4 ad creatives with a 6-slide carousel")["slides"] == 6 and CS.plan("4 ads and a carousel")["slides"] == 0
    c = {"steps": [{"t": f"Step {i}", "d": ""} for i in range(3)], "bullets": ["One more", "And another"]}
    assert len(CS._points(c)) == 3 and len(CS._points(c, 4)) == 2 and len(CS._points(c, 6)) == 4


def test_a_deck_with_a_named_count_is_never_split():
    long_ = ["This point is a full sentence that takes up a good deal of room on the slide it sits on, " + w for w in ("one", "two", "three", "four", "five", "six", "seven", "eight")]
    deck = [{"headline": f"Slide {i}", "body": long_ if i == 2 else ["Short point"]} for i in range(5)]
    assert len(DD.build(deck, "T")["scenes"]) > 5
    tok = DD.COUNT.set(5)
    try: got = DD.build(deck, "T")
    finally: DD.COUNT.reset(tok)
    assert len(got["scenes"]) == 5 and not got["issues"], got["issues"]
    drawn = json.dumps(got["slides"][2]["body"]); assert all(w in drawn for w in ("one", "five", "eight"))
