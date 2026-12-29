"""DEMO slide destinations and compound memory questions, PR #72."""
import pytest

from operator_ai import agent_general, chat_capture, webinarrun
from operator_ai.turn_evidence import Evidence
from tests import test_photo_destination_evidence as base
from tests.audit596_kit import turn
from tests.test_astra_v13_p0 import demo  # noqa: F401

files = base.files


@pytest.mark.parametrize("message", [
    "In the editor, add this photo to slide 2",
    "On my deck, add this photo to slide 2",
    "In my deck, add this photo to slide 2",
    "On the deck, add this photo to slide 2",
    "In this deck, put this photo on slide 2",
    "In the preview, add this photo to slide 2",
    "On my webinar, add this photo to slide 2",
    "In the webinar, add this photo to slide 2",
    "From my uploads, add this photo to slide 2",
])
def test_context_is_not_a_placement(files, monkeypatch, message):
    slug = base.webinar()["slug"]
    edit, reply = base.edit(monkeypatch, slug, message, files)
    assert edit.evidence.photo_receipts == {(2, False)}
    assert "Photo saved on slide 2" in reply
    saved = webinarrun.load(slug)
    assert set(saved["member_photos"]) == {"2"}
    assert base.placement.data(saved, 2)


def test_context_before_removal(files, monkeypatch):
    slug = base.webinar()["slug"]
    base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
    edit, _ = base.edit(monkeypatch, slug, "In the preview, please remove the photo from slide 2", None)
    assert edit.evidence.photo_receipts == {(2, True)}
    assert not base.placement.data(webinarrun.load(slug), 2)
    confirmation = "In the preview, I removed the photo from slide 2."
    assert edit.evidence.check(confirmation) == confirmation


BROAD = ["everywhere", "everywhere else", "globally"]


@pytest.mark.parametrize("where", BROAD + ["to the homepage", "across the whole deck", "to saved templates"])
@pytest.mark.parametrize("remove", [False, True])
def test_broad_prefix_never_edits_one_slide(files, monkeypatch, where, remove):
    slug = base.webinar()["slug"]
    if remove:
        base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
        where = where.replace("to ", "from ")
    before = webinarrun.load(slug)
    action = "Remove the photo" if remove else "Add this photo"
    msg = f"{action} {where} and slide 2"
    if where not in BROAD:
        msg = "In the editor, " + msg
    edit, reply = base.edit(monkeypatch, slug, msg, None if remove else files)
    assert edit.clarifying and "single slide" in reply
    assert not edit.evidence.photo_receipts
    assert webinarrun.load(slug) == before


@pytest.mark.parametrize("where", BROAD)
@pytest.mark.parametrize("remove", [False, True])
def test_broad_claim_exceeds_receipt(where, remove):
    receipt = Evidence(15)
    receipt.record("photo_placement", "ok", {"position": 2, "removed": remove})
    action = "removed" if remove else "added"
    assert "couldn't confirm" in receipt.check(f"I {action} the photo {where} and slide 2.")


@pytest.mark.parametrize("joiner", ["along with", "together with"])
def test_recall_requires_both_parts(monkeypatch, joiner):
    memory = {"price": "Price: £2,900", "team": "Team: 3 setters"}
    monkeypatch.setattr(chat_capture, "current", lambda username: memory)
    question = f"What is my price {joiner} my accountant?"
    assert chat_capture.recall(base.U, question, None) is None
    assert chat_capture.compound_recall(question)
    assert chat_capture.recall(base.U, f"What is my price {joiner} my team?", None) == "Price: £2,900\nTeam: 3 setters"


@pytest.mark.parametrize("joiner", ["along with", "together with"])
def test_uncovered_joiner_uses_full_answer(demo, monkeypatch, joiner):
    turn(demo, "My price is £2,900/mo.")

    def answer(t, sid, c, user):
        t.say("DEMO full answer about your accountant.", pace=False)

    monkeypatch.setattr(agent_general, "t_answer", answer)
    _, reply = turn(demo, f"What is my price {joiner} my accountant?")
    assert "full answer about your accountant" in reply["text"]
