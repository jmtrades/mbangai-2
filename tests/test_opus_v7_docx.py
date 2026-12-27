"""Item 10: a Word file's header and footer are read, and list items stay on their own lines."""
import io
import re
import zipfile

import pytest
from operator_ai import docx_text, llm, member_method, threads, uploads
from tests.opus_v8_kit import signed_up, who  # noqa: F401
from tests.test_chat_media_edits import post, upload


def p(*runs): return "<w:p>" + "".join(f"<w:r><w:t>{r}</w:t></w:r>" if not r.startswith("<") else r for r in runs) + "</w:p>"


def docx(body, **parts):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
        for name, x in parts.items(): z.writestr(f"word/{name}.xml", x)
    return b.getvalue()


OFFER = docx(p("DEMO Peak Posture offer") + p("£3,200/month retainer") + p("90-Day 15-New-Patients Guarantee") + p("Audience: clinic owners"),
             header1=p("DEMO Peak Posture, confidential"), header2=p("DEMO Peak Posture, confidential"),
             footer1=p("Version 4, owner DEMO Person", "<w:r><w:instrText> PAGE </w:instrText></w:r>"), footer2=p("12"))


@pytest.mark.parametrize("read", [uploads._docx, threads._docx], ids=["chat", "library"])
def test_the_header_and_footer_are_read_once_and_labelled(read):
    t = read(OFFER)
    assert t.count("Header: DEMO Peak Posture, confidential") == 1 and t.count("Footer: Version 4, owner DEMO Person") == 1
    assert "£3,200/month retainer\n90-Day" in t and "PAGE" not in t and t.count("Footer:") == 1


def test_a_plain_document_reads_as_before(): assert docx_text.read(docx(p("One") + p("Two"))) == ("One\nTwo\n", [])


def test_a_soft_line_break_is_a_line_break():
    assert "retainer\n90-Day" in uploads._docx(docx("<w:p><w:r><w:t>£3,200/month retainer</w:t><w:br/><w:t>90-Day Guarantee</w:t></w:r></w:p>"))


def test_a_long_document_keeps_its_footer():
    t, _ = docx_text.read(docx(p("word " * 5000), footer1=p("Terms apply")), 1000)
    assert len(t) <= 1000 and "Footer: Terms apply" in t


def test_an_unreadable_footer_is_said(monkeypatch):
    monkeypatch.setattr(uploads, "DOCX_MAX_XML", 2000)
    a = uploads.save("demo", "offer.docx", docx(p("Body"), footer1=p("x" * 5000)))
    assert a["missed_parts"] == ["footer"] and "couldn't read the footer of offer.docx" in uploads.read_note(a)


def test_the_live_joined_items_over_http(who, monkeypatch):
    role, c = who
    monkeypatch.setattr(llm, "available", lambda: True)
    seen = []
    def reply(_g, system, question, **k):
        seen.append(system + question); return "Here is the offer:\n\n£3,200/month retainer90-Day 15-New-Patients Guarantee", {}
    monkeypatch.setattr(member_method, "writer_chat", reply)
    _, m = post(c, "What does this document say about the offer and the guarantee?", [upload(c, "offer.docx", OFFER)])
    assert re.search(r"(?m)^- £3,200/month retainer$\n^- 90-Day 15-New-Patients Guarantee", m["text"]), (role, m["text"])
    assert "Footer: Version 4" in seen[-1] and "own line" in seen[-1]


@pytest.mark.parametrize("text", ["We post on LinkedIn: daily, and YouTube: weekly.", "Revenue was £1.5M in 2026.", "iPhone: yes. HubSpot: no.", "Use v2.0 of the 90-Day plan."])
def test_ordinary_words_are_not_split(text): assert docx_text.split_items(text, "Offer\nGuarantee: none\n90-Day plan") == text


def test_a_new_label_starts_a_new_line():
    assert docx_text.split_items("- Price: £3,200 retainerGuarantee: 90 days") == "- Price: £3,200 retainer\n- Guarantee: 90 days"
