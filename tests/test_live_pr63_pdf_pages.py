"""Live check after PR 63 (t=83): "what is on slide 110 and slide 114?" answered 114 only, because the line about slide 110 held the word
"Guarantee" and was cut out as if we had promised one. The decks here are generated and hold invented text."""
import re
import shutil

import pytest

from operator_ai import agent, db, page_ask, request_scope, uploads
from tests.audit596_kit import client, model, turn
from tests.test_ah_pdf_decks import pdf

needs_pdf = pytest.mark.skipif(not (shutil.which("pdftotext") and shutil.which("pdfinfo")), reason="needs poppler, which the production image installs")
ASK = "How many slides are in this PDF, and what is on slide 110 and slide 114?"
P110 = "Slide 110 of 114 - Pricing Breakdown: 16-Week Coaching Guarantee"
P114 = "Slide 114 of 114 - Final Call To Action: Book Your Mobility Audit"


def pages(n=114):
    out = [[f"Slide {i} of {n} - Topic {i} heading", f"Point about step {i}"] for i in range(1, n + 1)]
    out[109][0], out[113][0] = P110, P114
    out[107][0] = "Slide 108 of 114 - Refund steps for a missed week"
    out[108][0] = "Slide 109 of 114 - The only two drills you need"
    return out


def attach(c):
    r = c.post("/api/mbang/agent/uploads?name=deck.pdf", content=pdf(pages()), headers={"content-type": "application/pdf"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def guards():
    with db.use(db.DB): return [(r["guard"], r["action"]) for r in db.q("SELECT guard, action FROM guard_events ORDER BY id DESC LIMIT 40")]


def ask(monkeypatch, role, text, reply):
    c = client(role); calls = model(monkeypatch, reply); aid = attach(c)
    return turn(c, text, attachments=[aid])[1]["text"], calls


@needs_pdf
@pytest.mark.parametrize("role", ["student", "owner"])
def test_both_slides_are_reported(monkeypatch, role):
    out, calls = ask(monkeypatch, role, ASK, f"The PDF has 114 slides.\n\nSlide 110: {P110[19:]}\n\nSlide 114: {P114[19:]}")
    assert "114 slides" in out and "Slide 110" in out and "16-Week Coaching Guarantee" in out and "Slide 114" in out and "Book Your Mobility Audit" in out
    assert "\n\n\n" not in out
    sent = next(x["user"] for x in calls if "REQUESTED PAGES" in x["user"])
    assert "[Slide 110]" in sent and P110 in sent and "[Slide 1]" in sent and "[114 of 114 pages are here.]" in sent   # the named pages, and the whole deck


@needs_pdf
@pytest.mark.parametrize("role", ["student", "owner"])
def test_a_slide_the_writer_left_out_is_added_from_the_file(monkeypatch, role):
    out, _ = ask(monkeypatch, role, ASK, f"The PDF has 114 slides.\n\nSlide 114: {P114[19:]}")
    assert "Slide 110: Pricing Breakdown: 16-Week Coaching Guarantee" in out and out.count("Slide 114") == 1
    assert ("requested_pages", "rewritten") in guards()


@needs_pdf
def test_a_range_lists_every_slide_even_with_refund_or_the_only_in_it(monkeypatch):
    out, _ = ask(monkeypatch, "student", "what is on slides 108-111?", "Slide 108: Refund steps for a missed week\nSlide 109: The only two drills you need")
    assert all(f"Slide {n}" in out for n in (108, 109, 110, 111)), out
    assert "Refund steps" in out and "The only two drills" in out and "16-Week Coaching Guarantee" in out and "Topic 111 heading" in out


@needs_pdf
def test_a_slide_past_the_end_is_said_and_never_made_up(monkeypatch):
    out, _ = ask(monkeypatch, "student", "what is on slide 200?", "Here is a look at your deck.")
    assert "Slide 200 isn't in the file" in out and "114 slides" in out


@needs_pdf
def test_a_wrong_i_cannot_see_it_is_replaced(monkeypatch):
    out, _ = ask(monkeypatch, "student", "what's on page 110?", "The deck is about mobility coaching. I can't see page 110 in what you sent.")
    assert "can't see" not in out and "Page 110: Pricing Breakdown: 16-Week Coaching Guarantee" in out


@pytest.mark.parametrize("text,want", [
    ("what is on slide 110?", [110]), ("what's on page 110", [110]), ("slides 105-108", [105, 106, 107, 108]), ("read pages 3, 7 and 9", [3, 7, 9]), ("the last slide", [114]), ("what does the first page say", [1]),
    ("the last two slides", [113, 114]), ("vad står på sida 12 och 14?", [12, 14]), ("hva står på side 5 til 7?", [5, 6, 7]), ("hvad står der på side 8 og side 9?", [8, 9]), ("mitä sivulla 4 on?", [4]), ("¿qué hay en la página 6?", [6]),
    ("was steht auf Seite 3 und 4?", [3, 4]), ("sista sidan", [114]), ("letzte Seite", [114]), ("the 3rd slide", [3]), ("slide two", [2]), ("slide 200", [200])])
def test_the_pages_a_message_names(text, want): assert page_ask.asked(text, 114)[1] == want


@pytest.mark.parametrize("text", ["summarise this deck", "get me on page 1 of Google", "give me 5 slides on pricing", "my side hustle made 300", "I have 3 pages of notes", "last year I sold 40"])
def test_a_message_that_names_no_page(text): assert page_ask.asked(text, 114)[1] == []


def test_pages_come_from_form_feeds_or_the_files_own_markers_when_none_were_saved():
    assert page_ask.split({"text": "one\ftwo\fthree"}) == ({1: "one", 2: "two", 3: "three"}, 3)
    got, total = page_ask.split({"text": "Slide 1 of 3\nAlpha\nSlide 2 of 3\nBeta\nSlide 3 of 3\nGamma"})
    assert total == 3 and "Beta" in got[2] and "Gamma" not in got[2]
    assert page_ask.split({"text": "Just a letter."}) == ({}, 0)


@needs_pdf
def test_the_page_count_and_the_small_window_still_hold():
    m = uploads.save("live63", "deck.pdf", pdf(pages()), "application/pdf"); states = []
    seen = agent._att_text({"attachments": [{"owner": "live63", "id": m["id"]}]}, limit=3000, statuses=states)
    got = int(re.search(r"\[(\d+) of 114 pages are here\. The rest was NOT read", seen)[1])
    assert states == ["partial"] and len(seen) <= 3000 and f"[Slide {got}]" in seen and f"[Slide {got + 1}]" not in seen


def test_copy_we_write_still_never_gains_a_promise():
    copy = "Join the 16-week plan.\n\nMoney-back guarantee, no questions asked.\n\nThe only coach you need.\n\nBook a call."
    assert request_scope._no_new_promises(copy, "write an ad") == "Join the 16-week plan.\n\nBook a call."
    assert request_scope._no_new_promises(copy, "write an ad with my guarantee") == copy
    assert "16-Week Coaching Guarantee" in request_scope._no_new_promises("It covers the 16-Week Coaching Guarantee.\nFull refund today.", "write an email", "[Slide 110]\n16-Week Coaching Guarantee")
    assert "refund" not in request_scope._no_new_promises("It covers the 16-Week Coaching Guarantee.\nFull refund today.", "write an email", "[Slide 110]\n16-Week Coaching Guarantee")
