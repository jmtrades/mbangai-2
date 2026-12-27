"""B1: a long PDF is read to its end, what was not read is said, and a rebuilt deck keeps the member's own slides. The PDFs are generated here."""
import json, shutil

import pytest

from operator_ai import agent, deck_rebuild as DR, llm, turn_evidence as te, uploads
from tests.audit596_kit import client, me, model_off, turn

pytestmark = pytest.mark.skipif(not (shutil.which("pdftotext") and shutil.which("pdfinfo")), reason="needs poppler, which the production image installs")


def pdf(pages):
    """A real PDF with a text layer: one list of lines per page."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[" + " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))) + f"]/Count {len(pages)}>>", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, lines in enumerate(pages):
        s = "BT /F1 18 Tf 50 700 Td 26 TL " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
        objs += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 792 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>", f"<</Length {len(s)}>>stream\n{s}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1): at.append(len(out)); out += f"{i} 0 obj{o}endobj\n".encode()
    x = len(out)
    return out + f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>startxref\n{x}\n%%EOF".encode()


def deck(n): return [[f"Topic {i} heading", f"Point about step {i} costs {i * 10} pounds", "Ask one clear question"] for i in range(1, n + 1)]


def test_every_page_of_a_114_page_deck_is_read_and_reaches_the_model():
    m = uploads.save("ahb1", "deck.pdf", pdf(deck(114)), "application/pdf")
    assert (m["pages_total"], m["pages_read"], m["truncated"]) == (114, 114, False) and "pages" not in m and "114 pages" in m["label"]
    states = []
    seen = agent._att_text({"attachments": [{"owner": "ahb1", "id": m["id"], **m}]}, limit=uploads.PDF_TEXT, statuses=states)
    assert states == ["read"] and "[114 of 114 pages are here.]" in seen and "Topic 114 heading" in seen


def test_what_was_not_read_is_recorded_and_said(monkeypatch):
    monkeypatch.setattr(uploads, "PDF_PAGES", 5)
    m = uploads.save("ahb1", "deck.pdf", pdf(deck(9)), "application/pdf")
    assert (m["pages_total"], m["pages_read"], m["truncated"], m["partial"]) == (9, 5, True, True)
    assert "5 of the 9 pages" in m["note"] and "5 of the 9 pages" in uploads.read_note(m)
    seen = agent._att_text({"attachments": [{"owner": "ahb1", "id": m["id"], **m}]})
    assert "5 of 9 pages are here. The rest was NOT read" in seen


def test_a_small_window_stops_at_a_whole_page_and_says_so():
    m = uploads.save("ahb1", "deck.pdf", pdf(deck(60)), "application/pdf"); states = []
    seen = agent._att_text({"attachments": [{"owner": "ahb1", "id": m["id"]}]}, limit=2000, statuses=states)
    assert states == ["partial"] and "of 60 pages are here. The rest was NOT read" in seen and len(seen) <= 2000


def test_fully_read_is_said_only_when_it_is_true():
    say = "I have fully read, parsed and stored all details. Start with slide one."
    e = te.Evidence(1); e.member_input("improve my deck", current=True)
    e.docs = [{"name": "deck.pdf", "words": 50, "pages_total": 9, "pages_read": 5, "truncated": True}]
    out = e.check(say); assert "fully read" not in out and "5 of the 9 pages" in out and "Start with slide one." in out
    e.docs = [{"name": "deck.pdf", "words": 50, "pages_total": 9, "pages_read": 9, "truncated": False}]
    assert e.check(say) == say
    assert e.check("Read all five emails aloud before you send them.") == "Read all five emails aloud before you send them."


@pytest.mark.parametrize("ask,yes", [("rebuild this deck", True), ("Can you redo my slides so they look professional?", True), ("turn this into a PowerPoint presentation", True), ("make this deck better", True),
                                     ("improve this presentation, keep every slide", True), ("what would you change about this deck?", False), ("review my slides", False), ("how do I improve my deck?", False), ("write 3 emails from this", False)])
def test_when_a_rebuild_is_meant(ask, yes): assert DR.wanted(ask) is yes


def test_a_rebuild_keeps_the_count_the_order_and_the_facts(monkeypatch):
    def chat(system, user, **k):
        pages = json.loads(user)["pages"]
        return {"slides": [{"n": p["n"], "headline": f"Better {p['n']}", "body": [f"Step {p['n']} is {p['n'] * 10 if p['n'] != 7 else 999} pounds, topic {p['n']}"], "notes": ""} for p in pages if p["n"] != 12]}, {}
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "chat", chat)
    pages = ["\n".join(p) for p in deck(114)]
    got, raw = DR.slides(pages, "rebuild this deck")
    assert [s["n"] for s in got] == list(range(1, 115)) and got[0]["headline"] == "Better 1" and raw == 1
    assert got[6]["headline"] == "Topic 7 heading" and "999" not in str(got[6])      # a changed number: the page's own words
    assert got[11]["headline"] == "Topic 12 heading"                                  # a skipped page: the page's own words
    assert len(DR.slides(pages, "rebuild this as 20 slides")[0]) == 20




def test_in_a_real_chat_the_deck_comes_back_whole(monkeypatch):
    model_off(monkeypatch)
    c = client("student"); u = me(c)
    fid = uploads.save(u["username"], "deck.pdf", pdf(deck(30)), "application/pdf")["id"]
    _, m = turn(c, "rebuild this deck", attachments=[fid])
    d = m["meta"]["deliverables"][0]
    assert d["deck"] and d["deck_slides"] == 30 and "30 slides from 30 pages" in m["text"]


def test_powerpoint_is_refused_honestly():
    with pytest.raises(uploads.UploadError) as e: uploads.save("ahb1", "deck.pptx", b"PK\x03\x04 not read", "")
    assert "PowerPoint" in str(e.value) and "PDF" in str(e.value)
