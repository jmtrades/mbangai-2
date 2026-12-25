"""v7 item 10: a Word file's header and footer were never read and nobody said so, and two items of its list came back on one line
("£3,200/month retainer90-Day 15-New-Patients Guarantee")."""
import io
import zipfile

import pytest

from operator_ai import llm, member_method, mend, threads, uploads
from tests.audit596_kit import turn
from tests.opus_v7_kit import ROLES, who
from tests.test_chat_media_edits import upload

BODY = ("DEMO Riverside Physio offer", "£3,200/month retainer", "90-Day 15-New-Patients Guarantee", "Weekly call")


def part(tag, *lines):
    return (f'<?xml version="1.0"?><w:{tag} xmlns:w="x">' + "".join(f"<w:p><w:r><w:t>{x}</w:t></w:r></w:p>" for x in lines) + f"</w:{tag}>").encode()


def word(body=BODY, **parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", part("document", *body))
        for name, data in parts.items(): z.writestr(f"word/{name}.xml", data)
    return buf.getvalue()


FULL = dict(header1=part("hdr", "Prepared for DEMO Clinic", "Valid until 31 March"), header2=part("hdr", "Prepared for DEMO Clinic", "Valid until 31 March"),
            footer1=part("ftr", "Terms: 14 days &amp; no refunds"), footer2=b'<w:ftr><w:p><w:r><w:instrText xml:space="preserve"> PAGE \\* MERGEFORMAT </w:instrText></w:r><w:r><w:t>3</w:t></w:r></w:p></w:ftr>')


def test_header_and_footer_are_read_once_each_with_a_label():
    got = uploads.save("student", "offer.docx", word(**FULL))
    text = uploads.load("student", got["id"])["text"]
    assert text.startswith("Header:\nPrepared for DEMO Clinic\nValid until 31 March\n"), text
    assert text.endswith("Footer:\nTerms: 14 days & no refunds"), text
    assert text.count("Prepared for DEMO Clinic") == 1 and text.count("Header:") == 1 and text.count("Footer:") == 1
    assert "MERGEFORMAT" not in text and not got["note"] and uploads.read_note(got) == ""
    assert all(b in text for b in BODY)


def test_a_file_without_them_reads_as_before():
    got = uploads.save("student", "offer.docx", word())
    assert uploads.load("student", got["id"])["text"] == "\n".join(BODY) and not got["note"]


@pytest.mark.parametrize("bad", (b"\xff\xfe\x00broken", b"no markup at all"))
def test_one_that_cannot_be_read_is_named(bad):
    got = uploads.save("student", "offer.docx", word(header1=bad, footer1=FULL["footer1"]))
    assert "couldn't read its header" in got["note"] and "offer.docx" in got["note"] and "footer" not in got["note"], got["note"]
    text = uploads.load("student", got["id"])["text"]
    assert "Footer:\nTerms: 14 days" in text and "Header:" not in text and uploads.read_note(got) == got["note"]


def test_the_size_limit_covers_them_too(monkeypatch):
    monkeypatch.setattr(uploads, "DOCX_MAX_XML", 4096)
    text, bad = uploads.docx_parts(word(header1=part("hdr", "A" * 200_000), footer1=part("ftr", "Terms: 14 days")))
    assert bad == ["header"] and "AAAA" not in text and "Terms: 14 days" in text
    many = {f"header{i}": part("hdr", f"Head {i} " + "B" * 900) for i in range(1, 12)}
    text, bad = uploads.docx_parts(word(**many))
    assert bad == ["header"] and len(text) < 6000   # the limit is for all of them together


def test_a_long_document_keeps_its_footer():
    got = uploads.save("student", "long.docx", word(body=["DEMO line of text"] * 6000, footer1=part("ftr", "Terms: 14 days")))
    text = uploads.load("student", got["id"])["text"]
    assert len(text) <= uploads.MAX_TEXT and text.endswith("Footer:\nTerms: 14 days")


def test_the_other_upload_path_reads_them_too():
    text, how = threads.parse("offer.docx", word(**FULL))
    assert how == "docx" and "Header:\nPrepared for DEMO Clinic" in text and "Footer:\nTerms: 14 days" in text


ASK = "What does this document say about price, guarantee and calls? List every item."


def ask(monkeypatch, role, reply, data):
    c = who(role)
    monkeypatch.setattr(llm, "available", lambda: True)
    seen = {}
    def writer(notes, system, user, **k): seen["system"] = system; seen["user"] = user; return reply, {}
    monkeypatch.setattr(member_method, "writer_chat", writer)
    f = upload(c, "offer.docx", data)
    return turn(c, ASK, attachments=[f["id"] if isinstance(f, dict) else f])[1]["text"], seen


@pytest.mark.parametrize("role", ROLES)
def test_joined_items_come_back_on_their_own_lines(monkeypatch, role):
    text, seen = ask(monkeypatch, role, "From your document:\n\n- £3,200/month retainer90-Day 15-New-Patients Guarantee\n- Weekly call", word(**FULL))
    lines = [x.strip(" -*") for x in text.splitlines()]
    assert "£3,200/month retainer" in lines and "Weekly call" in lines and any(x.startswith("90-Day 15-New-Patients") for x in lines), text   # the word after it goes in agent.safe, the promise filter every reply passes
    assert "one item on each line" in seen["system"] and "Prepared for DEMO Clinic" in seen["user"]


def test_the_live_single_line(monkeypatch):
    text, _ = ask(monkeypatch, "student", "£3,200/month retainer90-Day 15-New-Patients Guarantee", word())
    lines = [x.strip(" -*") for x in text.splitlines()]
    assert "£3,200/month retainer" in lines and any(x.startswith("90-Day 15-New-Patients") for x in lines), text


def test_the_reply_says_which_part_was_not_read(monkeypatch):
    text, _ = ask(monkeypatch, "student", "- £3,200/month retainer\n- Weekly call", word(footer1=b"\xff\xfe\x00broken"))
    assert "couldn't read its footer" in text, text


SOURCE = "\n".join(BODY) + "\nBonus call\nWelcome pack\n"


@pytest.mark.parametrize("line, want", [
    ("- Price: £3,200Guarantee: 90 days", ["- Price: £3,200", "- Guarantee: 90 days"]), ("- **Price:** £3,200**Guarantee:** 90 days", ["- **Price:** £3,200", "- **Guarantee:** 90 days"]),
    ("- Bonus callWelcome pack", ["- Bonus call", "- Welcome pack"])])
def test_other_joins(line, want): assert mend.list_lines(line, SOURCE).split("\n") == want


@pytest.mark.parametrize("line", ("I use ClickFunnels, YouTube and HubSpot.", "A 90-Day plan. Next: call them.", "See https://example.invalid/planB90-Day", "| Price £3,200Guarantee: x | y |", "Best time: 9am. DEMO Clinic: open",
                                  "- £3,200/month retainer\n- 90-Day 15-New-Patients Guarantee", "iPhone users pay £5.99 on day 3."))
def test_an_ordinary_line_is_left_alone(line): assert mend.list_lines(line, SOURCE) == line
