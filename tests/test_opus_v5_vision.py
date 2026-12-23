"""v5 P0-1: an image that was read always gets a critique. The gate still rejects fabricated or misleading advice."""
import json

import pytest
from operator_ai import llm, member_method, static_review as sr
from tests.test_chat_media_edits import A, chat, photo, post  # noqa: F401

READING = ("TEXT ON IMAGE\nScale your agency without hiring\nBook more client calls every week\nBook a free call\n"
           "WHAT IT SHOWS\nWhite text on a dark blue background with an orange button at the bottom.\nCLAIMS/CTA\nOne button. No testimonials, no before/after.")
PAGE = ("TEXT ON IMAGE\nGet a full funnel audit\nWe map every step your buyers take\nStart my audit\n"
        "WHAT IT SHOWS\nA landing page with a form under the headline.\nCLAIMS/CTA\nStart my audit")


@pytest.fixture
def vision(chat, monkeypatch):
    state = {"reading": READING, "calls": [], "drafts": []}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a, **k: ())

    def look(*a, **k):
        if isinstance(state["reading"], Exception):
            raise state["reading"]
        return state["reading"]

    def writer(notes, system, data, **kw):
        state["calls"].append((system, data))
        d = state["drafts"][min(len(state["calls"]) - 1, len(state["drafts"]) - 1)]
        if isinstance(d, Exception):
            raise d
        return d, {}

    monkeypatch.setattr(llm, "vision", look)
    monkeypatch.setattr(member_method, "writer_chat", writer)
    return chat, state


def review(detail="Book a free call", verdict="Run it as a test.", change="Make the button bigger."):
    return {"reviews": [dict(image=1, detail=detail, verdict=verdict, change=change)]}


def ask(c, text="Is this ad any good?"):
    r = c.post(A + "/uploads?review=true&name=test_ad_upload.png", content=photo((20, 40, 90)))
    assert r.status_code == 200
    return post(c, text, [r.json()["id"]])[1]


def labels(msg):
    return json.dumps(msg["meta"].get("events") or [])


def test_the_second_line_is_ordinary_wording(vision):
    c, st = vision
    st["drafts"] = [review(verdict="Run a test, but the second line is hard to read.", change="Increase the contrast of the second line.")]
    m = ask(c)
    assert "Increase the contrast of the second line." in m["text"] and len(st["calls"]) == 1
    assert "clearer screenshot" not in m["text"] and "Image review unavailable" not in labels(m) and m["meta"]["status"] == "done"


@pytest.mark.parametrize("detail", ["book a FREE call", "\"Book a free call\"", "Book free call button", "TEXT ON IMAGE", "Completely different words here", None])
def test_a_paraphrased_detail_keeps_the_critique(vision, detail):
    c, st = vision
    st["drafts"] = [review(detail=detail)]
    m = ask(c)
    assert "Make the button bigger." in m["text"] and len(st["calls"]) == 1 and "TEXT ON IMAGE" not in m["text"]


def test_an_unmatched_detail_becomes_the_first_line_on_the_image():
    got, _ = sr._compose(review(detail="Nothing like the picture"), {1: READING}, [])
    assert "**Scale your agency without hiring**" in got[1]


def test_writer_raises_once_then_succeeds(vision):
    c, st = vision
    st["drafts"] = [llm.LLMError("Draft repeated private guidance."), review()]
    m = ask(c)
    assert len(st["calls"]) == 2 and "verbatim" in st["calls"][1][0] and "Make the button bigger." in m["text"]
    assert "private guidance" not in json.dumps(m)


@pytest.mark.parametrize("bad", [llm.LLMError("down"), {"nope": 1}, review(change="Put the hook in the first 3 seconds of the VSL.")])
def test_two_failed_attempts_give_a_critique_from_the_reading(vision, bad):
    c, st = vision
    st["drafts"] = [bad]
    m = ask(c)
    t = m["text"]
    assert len(st["calls"]) == 2
    assert "Scale your agency without hiring" in t and "one clear call to action, \u201cBook a free call\u201d" in t and "Change this first" in t
    for banned in ("clearer screenshot", "couldn\u2019t read", "VSL", "seconds", "/100"):
        assert banned not in t
    assert "Image review unavailable" not in labels(m)


def test_an_unreadable_file_is_reported_honestly(vision):
    c, st = vision
    st["reading"], st["drafts"] = "", [review()]
    m = ask(c)
    assert "couldn\u2019t read this image" in m["text"] and not st["calls"] and "Headline:" not in m["text"]


def test_a_reader_outage_does_not_blame_the_image(vision, monkeypatch):
    c, st = vision
    from operator_ai import upload_photo
    monkeypatch.setattr(upload_photo, "screenshot_text", lambda *a, **k: "")
    st["reading"], st["drafts"] = llm.LLMError("503"), [review()]
    m = ask(c)
    assert "image reader didn\u2019t respond" in m["text"] and "clear copy" not in m["text"] and "503" not in json.dumps(m)


def test_text_free_reading_never_blames_the_image():
    assert sr._grounded("TEXT ON IMAGE\n\nWHAT IT SHOWS\nA mountain.") == ""


@pytest.mark.parametrize("q", ["critique this landing page", "Review this funnel", "what do you think of my sales page?", "feedback on this VSL page please",
                               "Review my opt-in page", "Critique this carousel", "is this website any good?"])
def test_every_kind_of_screenshot_reaches_a_critique(vision, q):
    c, st = vision
    st["reading"], st["drafts"] = PAGE, [review(detail="Start my audit", change="Move the form above the fold.")]
    m = ask(c, q)
    assert "Move the form above the fold." in m["text"], m["text"]


@pytest.mark.parametrize("q", ["Use the review on my landing page", "Build a landing page from this", "Review then create a new landing page", "review the sales call"])
def test_page_wording_does_not_take_other_tasks(q):
    assert not sr.page_intent(q)


@pytest.mark.parametrize("ok", ["This risks a compliance rejection, so soften the claim.", "Avoid guaranteeing results in the headline.",
                                "Check the contrast before running it.", "Increase the contrast of the second line.", "Keep 1 button."])
def test_ordinary_advice_passes(ok):
    assert sr._valid(ok, READING)


@pytest.mark.parametrize("bad", ["Results are guaranteed.", "It is approved for Meta.", "This will pass compliance.", "Put it in the first 3 seconds.", "Hold for 5s.",
                                 "Wait ten seconds.", "Add a voice-over.", "Use a before and after.", "Show a before photo.", "Scored 62/100", "Overall score: 8",
                                 "This will convert.", "I researched their ads.", "Increase sales by 40%.", "See https://example.org", "Open the VSL with it."])
def test_misleading_advice_is_still_rejected(bad):
    assert not sr._valid(bad, READING)
    assert sr._compose(review(change=bad), {1: READING}, []) == ({}, {})
