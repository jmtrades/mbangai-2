"""No network, real members or calendar activity. Test the portable files themselves."""
import io
import re
from zipfile import ZipFile
from xml.etree import ElementTree

import pytest
from pptx import Presentation

from operator_ai import client_memory, deck_action, deck_design as decks, member_booking, member_context, tenancy, workers, workshop_slides
from tests.exec_fakes import OWNER, tenant


def example(**values):
    facts = dict(offer="Kiln lab", avatar="potters", pain="Mismatched sample tiles", result="Compare two samples",
                 mechanism="Choose two tiles;Mark each one;Measure each tile")
    facts.update(values)
    return workshop_slides.workshop(facts)


def relationship_targets(data):
    with ZipFile(io.BytesIO(data)) as z:
        return {rel.attrib["Target"] for name in z.namelist() if name.endswith(".rels")
                for rel in ElementTree.fromstring(z.read(name)) if rel.attrib.get("TargetMode") == "External"}


def test_unconfigured_deck_does_not_offer_an_unwired_form_or_link_to_another_account(monkeypatch):
    monkeypatch.setattr(member_booking, "booking_link", lambda who: pytest.fail("Unexpected calendar lookup"))
    title, slides = example(funnel="Bring a tile to class")
    for name in (None, "studio"):
        deck = decks.build(slides, title, name)
        web = decks.to_html(deck)
        assert "Bring a tile to class" in web
        assert "<form" not in web and 'class="deck-action"' not in web
        assert "Book a call" not in web
        assert b"/URI" not in decks.to_pdf(deck)
        assert not relationship_targets(decks.to_pptx(deck))


def test_confirmed_client_page_is_bound_once_in_all_three_formats(monkeypatch):
    url = "https://workshop.example.edu/reserve?room=kiln&level=beginner"
    facts = {"funnel": "Choose a bench\n" + url}
    monkeypatch.setattr(member_booking, "booking_link", lambda who: pytest.fail("Client cannot inherit the member calendar"))
    with tenancy.use(tenant()):
        workers.init()
        client, _ = client_memory.add(OWNER, "DEMO Clay Studio", research=False)
        second, _ = client_memory.add(OWNER, "DEMO Other Studio", research=False)
        client_memory.set_fields(OWNER, client["id"], facts)
        user = OWNER["username"]
        with member_context.for_saved_client(OWNER, client["id"]):
            title, slides = example(funnel=workshop_slides.confirmed(user)["funnel"])
            assert slides[-1]["headline"] == "Choose a bench"
            deck = decks.build(slides, title, user)
            with pytest.raises(LookupError):
                decks.build(slides, title, "other")
        with member_context.for_saved_client(OWNER, second["id"]):
            assert not decks.build(slides, title, user)["theme"]["closing_action"]
    assert not deck["issues"]
    # Exports can happen later or on a different worker. Never resolve again there.
    facts.clear()
    web = decks.to_html(deck)
    assert web.count("https://workshop.example.edu/reserve?room=kiln&amp;level=beginner") == 1
    assert 'aria-label="Open details"' in web and "Book a call" not in web
    pdf = decks.to_pdf(deck)
    assert url.encode() in pdf and pdf.count(b"/Subtype /Link") == 1
    slides = decks.to_pptx(deck)
    assert relationship_targets(slides) == {url}
    last = Presentation(io.BytesIO(slides)).slides[-1]
    assert [s.click_action.hyperlink.address for s in last.shapes if s.click_action.hyperlink.address] == [url, url]


def test_a_booking_uses_the_named_members_calendar_and_only_on_a_booking_close(monkeypatch):
    url = "https://studio.example.edu/visit"
    calls = []
    def calendar(name):
        calls.append(name)
        return url
    monkeypatch.setattr(member_booking, "booking_link", calendar)
    deck = dict(head="Schedule a consultation", body=["Bring a sample"])
    assert deck_action.resolve("studio", deck) == (url, "Choose a time")
    assert deck_action.resolve(None, deck) is None
    assert deck_action.resolve("studio", dict(head="Take the quiz", body=[])) is None
    token = member_context.FOR_CLIENT.set(134)
    try:
        monkeypatch.setattr(workshop_slides, "confirmed", lambda user: {})
        assert deck_action.resolve("studio", deck) is None
    finally:
        member_context.FOR_CLIENT.reset(token)
    assert calls == ["studio"]


@pytest.mark.parametrize("bad", [
    "http://workshop.example.edu/", "https://example.org/preview", "javascript:void(0)",
    "https://user@workshop.example.edu/", "https://127.0.0.1/demo",
    "https://workshop.example.edu/path?access_token=DEMO", "https://workshop.example.edu/path#api_key=DEMO",
    "https://workshop.example.edu/%0d%0a", "https://workshop.example.edu:abc/confirm",
    "https://workshop.example.edu/path?%73ig=DEMO",
])
def test_ambiguous_or_private_destinations_do_not_become_slide_content(bad):
    assert not deck_action.destination(bad)
    title, slides = example(funnel="Book a call\n" + bad)
    assert bad not in str(slides)
    assert slides[-1]["headline"] == "Ask about Kiln lab"


def test_same_audience_and_offer_change_the_actual_teaching_task():
    activities = [
        ("Separate a surface crack from a glaze fault", "cards", "a glaze fault"),
        ("Translate a pencil study into a stencil", "compare", "a pencil study"),
        ("Record your prediction before opening the kiln", "steps", "opening the kiln"),
        ("Group samples by kiln position", "columns", "kiln position"),
        ("Schedule drying before you fire the pot", "worksheet", "drying"),
        ("List bowls with a chipped rim", "statement", "a chipped rim"),
    ]
    for step, kind, subject in activities:
        title, slides = example(mechanism=f"{step};Compare two samples;Inspect both pieces")
        attempt = next(s for s in slides if s["beat"] == "Practice 1")
        assert attempt["headline"] == step and subject in " ".join(attempt["body"])
        assert "Record your starting point" not in str(slides)
        assert "Practise the sequence together" not in str(slides)
        deck = decks.build(slides, title, style="rail")
        assert not deck["issues"]
        scene = next(s for s in deck["scenes"] if s["beat"] == "Practice 1")
        assert scene["kind"] == kind and subject in " ".join(scene["body"])
        assert re.search("Inside Kiln lab", decks.to_html(deck))
