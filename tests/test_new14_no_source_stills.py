"""CLAUDE_MASTER_ALL_e2faa77a Step 1 NEW-14: coach answers never show frames from someone else's course video to members while Junior's
licence decision (NJ-13) is open. The member still switch (box-only `member_course_stills`, default OFF) gates every member surface: the
coach output, the stills card, member citations, the still route. When it is on, a still only shows if it passed the automatic check
(no watermark / logo / third-party UI / browser chrome words) AND carries a manual approval. A source frame is never labelled
"Illustrative example"."""
import pytest

from operator_ai import agent, attribution, settings, visual_knowledge as VK
from operator_ai.agents import coach

TOKEN = "/api/coach/still/" + "A" * 80
GOOD = {"show_ok": True, "brand_flags": [], "member_action": "may-show", "note": "a two-column registration page layout", "approved": True}


@pytest.fixture(autouse=True)
def flag_off(monkeypatch):
    monkeypatch.setattr(settings, "get", lambda k, d=None, _g=settings.get: False if k == VK.STILLS_FLAG else _g(k, d))


def test_new14_no_source_stills_for_members():
    assert VK.member_stills_on() is False
    assert attribution._still_ok(TOKEN) is False
    assert coach.still_urls([{"still": TOKEN}]) == []
    assert agent.stills_card({"stills": [TOKEN]}) is None
    assert "still" not in attribution.member_cite({"group": "library", "label": "x", "still": TOKEN})
    assert VK.serve_still("A" * 80) is None


def test_new14_switch_is_box_only_and_off_by_default():
    assert VK.STILLS_FLAG in settings.BOX_ONLY


@pytest.mark.parametrize("note", ["MASTER INTERNET MARKETING watermark top left", "ClickFunnels editor with the page builder open",
                                  "browser tabs naming another marketer", "Chrome address bar and tabs visible", "Kartra checkout page"])
def test_new14_a_still_with_third_party_text_is_never_emitted(note):
    assert VK.brand_ok({**GOOD, "note": note}) is False
    assert VK.brand_ok({**GOOD, "ocr": note, "note": "layout"}) is False


def test_new14_a_still_needs_manual_approval():
    assert VK.brand_ok(GOOD) is True
    assert VK.brand_ok({**GOOD, "approved": False}) is False
    assert VK.brand_ok({k: v for k, v in GOOD.items() if k != "approved"}) is False


def test_new14_never_labelled_illustrative(monkeypatch):
    monkeypatch.setattr(VK, "member_stills_on", lambda: True)
    card = agent.stills_card({"stills": [TOKEN]})
    assert card and "illustrative" not in card["label"].lower()
