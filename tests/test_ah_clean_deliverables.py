"""A5: no half-labelled money, no training figures behind a disclaimer, no "&amp;", no scrap left behind by a check."""
import io
import re
import zipfile

import pytest

from operator_ai import agent, clean_text, coach_fix, reply_tidy, uploads
from tests.audit596_kit import model_off

MEMBER = {"role": "student", "username": "student"}


@pytest.mark.parametrize("raw,want", [
    ("$427K", "USD 427K"), ("$427k", "USD 427k"), ("$5M", "USD 5M"), ("$5m", "USD 5m"), ("$1.2bn", "USD 1.2bn"), ("$3B", "USD 3B"), ("$1,250", "USD 1,250"),
    ("$97", "USD 97"), ("$5k–$50k+", "USD 5k–50k+"), ("$25-50", "USD 25-50"), ("$1,000 to $3,000", "USD 1,000 to 3,000"), ("$10K-$20K", "USD 10K-20K"), ("$2 million", "USD 2 million"),
])
def test_a_money_amount_is_labelled_whole(raw, want):
    out = coach_fix.usd_label(f"One firm reached {raw} in a year.", "GBP", "", member=True)
    assert out == f"One firm reached {want} (an illustrative example) in a year."


@pytest.mark.parametrize("raw,typed", [("$427K", "we want £427k"), ("$5M", "£5m"), ("$1,250", "£1250")])
def test_their_own_amount_keeps_their_own_currency(raw, typed):
    assert coach_fix.usd_label(f"Plan for {raw}.", "GBP", typed, member=True) == f"Plan for {raw.replace('$', '£')}."


def test_a_member_never_reads_the_figures_disclaimer():
    from operator_ai import member_face
    shown = member_face.clean(coach_fix.usd_label("Test at $25-50 per ad set, then $100.", "GBP", "", member=True)) if hasattr(member_face, "clean") else \
        coach_fix.usd_label("Test at $25-50 per ad set, then $100.", "GBP", "", member=True)
    assert not re.search(r"approach own|course|not your numbers|converted", shown, re.I) and "USD 25-50 (an illustrative example)" in shown


def test_decode_reads_entities_and_leaves_links_and_code_alone():
    assert clean_text.decode("Terms &amp; Conditions, you&#39;re in, 5 &gt; 3, A&amp;amp;B&nbsp;Ltd") == "Terms & Conditions, you're in, 5 > 3, A&B Ltd"
    link = "https://example.org/?a=1&copy=2&reg=3"
    assert clean_text.decode(link) == link
    assert clean_text.decode_reply("Q&amp;A\n```html\n<p>Q&amp;A</p>\n```") == "Q&A\n```html\n<p>Q&amp;A</p>\n```"


def _docx(text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    return b.getvalue()


def test_a_word_file_is_read_as_characters():
    got = uploads.save("student", "offer.docx", _docx("Sales &amp; marketing for founders who&apos;ve stalled"))
    assert uploads.load("student", got["id"])["text"] == "Sales & marketing for founders who've stalled"


def test_search_results_are_read_as_characters(monkeypatch):
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "provider", lambda: ("brave", "x"))
    monkeypatch.setattr(lead_search, "_get_retry", lambda *a, **k: {"web": {"results": [{"title": "Smith &amp; Co", "url": "https://example.org", "description": "Don&#x27;t <strong>wait</strong>"}]}})
    row = lead_search.search("smith", 3)[0]
    assert (row["title"], row["snippet"]) == ("Smith & Co", "Don't wait")


def test_no_entity_survives_in_deck_text():
    pytest.importorskip("pptx")
    from pptx import Presentation
    from operator_ai import deck_design
    slides = [{"headline": "Sales &amp; marketing", "body": ["What you&#39;ll get", "Q&amp;amp;A"], "notes": "R&amp;D"}, {"headline": "Next step", "body": ["Book a call"]}]
    deck = deck_design.build(slides, "Tom &amp; Co")
    prs = Presentation(io.BytesIO(deck_design.to_pptx(deck)))
    text = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame) + "\n".join(s.notes_slide.notes_text_frame.text for s in prs.slides if s.has_notes_slide)
    assert not re.search(r"&(?:amp|#39|#x27|quot|nbsp);", text) and "What you'll get" in text
    assert "&amp;amp;" not in deck_design.to_html(deck) and "&amp;#39;" not in deck_design.to_html(deck)


@pytest.mark.parametrize("left,want", [
    ("Growth to USD 427 (an illustrative example)K a year.", "Growth to USD 427 (an illustrative example) a year."),
    ("Built for your brand using s.", "Built for your brand."),
    ("Lead with proof. [slot: proof] Then ask.", "Lead with proof.  Then ask."),
    ("Sales [object Object] page", "Sales  page"),
])
def test_scraps_are_taken_out(left, want):
    assert reply_tidy.last(left) == want


@pytest.mark.parametrize("fine", ["Hi [first name],\n\nWorth a chat?", "Use {{first_name}} in the subject.", "Keep it short (under 5K views)", "Plan B is fine. Vitamin K helps.",
                                  "1. Hook\n2. Proof\n3. Ask", "Compare A & B, then pick.", "```\n[slot: x]\n```"])
def test_ordinary_text_is_not_touched_by_the_last_look(fine):
    assert reply_tidy.last(fine, fine) == fine


def test_the_finished_reply_holds_no_entity_or_scrap(monkeypatch):
    model_off(monkeypatch)
    t = agent.Turn(704, -70401, dict(MEMBER)); monkeypatch.setattr(t, "persist", lambda *a: None)
    try:
        t.user_text = "how should I name my offer?"; t.text = "Call it Sales &amp; Systems. It&#39;s clear and easy to say."
        t.finish()
        assert t.text == "Call it Sales & Systems. It's clear and easy to say."
    finally: agent._BUS.pop(t.bk, None)
