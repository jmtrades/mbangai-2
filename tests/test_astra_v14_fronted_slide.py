"""DEMO edits and receipt checks when the slide precedes the placement verb."""
import pytest

from operator_ai import webinarrun
from operator_ai.turn_evidence import Evidence
from tests import test_photo_destination_evidence as base

files = base.files


@pytest.mark.parametrize("context,action,claim,removed", [
    ("In the editor, on slide 2", "add this photo", "I added your photo", False),
    ("On my deck, on slide 2", "put this photo", "I put the photo", False),
    ("In the preview, on the second slide", "please place this image", "we placed the image", False),
    ("In the deck editor, on slide 2", "place the photo", "the photo was placed", False),
    ("In the slide editor, on slide 2", "put this photo from my uploads", "I put your photo", False),
    ("In my webinar, from slide 2", "remove the photo", "I removed the photo", True),
])
def test_fronted_slide(files, monkeypatch, context, action, claim, removed):
    slug = base.webinar()["slug"]
    if removed:
        base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
    turn, _ = base.edit(monkeypatch, slug, f"{context}, {action}", None if removed else files)
    assert turn.evidence.photo_receipts == {(2, removed)}
    saved = webinarrun.load(slug)
    assert bool(base.placement.data(saved, 2)) is not removed
    assert not any(base.placement.data(saved, i) for i in (1, 3))
    confirmation = f"{context}, {claim}."
    assert turn.evidence.check(confirmation) == confirmation
    wrong = confirmation.replace("slide 2", "slide 3").replace("second", "third")
    assert "couldn't confirm" in turn.evidence.check(wrong)


@pytest.mark.parametrize("where", [
    "sitewide and slide 2", "throughout and slide 2", "universally and slide 2",
    "deck-wide and slide 2", "site-wide and slide 2", "deck wide and slide 2",
    "on slide 2 along with the homepage", "on slide 2 together with the newsletter",
    "on the homepage along with slide 2", "on the newsletter together with slide 2",
])
@pytest.mark.parametrize("removed", [False, True])
def test_extra_scope_never_edits_or_confirms_one_slide(files, monkeypatch, where, removed):
    slug = base.webinar()["slug"]
    if removed:
        base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
        where = where.replace("on ", "from ")
    before = webinarrun.load(slug)
    action, claim = ("Remove", "removed") if removed else ("Add", "added")
    turn, reply = base.edit(monkeypatch, slug, f"{action} the photo {where}", None if removed else files)
    assert turn.clarifying and "single slide" in reply
    assert not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before
    receipt = Evidence(15)
    receipt.record("photo_placement", "ok", {"position": 2, "removed": removed})
    assert "couldn't confirm" in receipt.check(f"I {claim} the photo {where}.")


@pytest.mark.parametrize("command", [
    "On the homepage, on slide 2, add the photo",
    "Across the whole deck, on slide 2, put this image",
    "In the editor, on slide 2, put this photo on the homepage",
    "In the editor, on slide 2, remove this photo from the homepage",
    "On my deck, on slide 2, add this photo along with the newsletter",
])
def test_actual_destinations_survive_fronting(files, monkeypatch, command):
    slug = base.webinar()["slug"]
    before = webinarrun.load(slug)
    turn, reply = base.edit(monkeypatch, slug, command, files)
    assert "single slide" in reply and not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before
