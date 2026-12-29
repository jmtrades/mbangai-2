"""DEMO draft edits and independent receipt checks for conversational photo requests."""
import pytest

from operator_ai import uploads, webinarrun
from operator_ai.turn_evidence import Evidence
from tests import test_photo_destination_evidence as base

files = base.files


@pytest.mark.parametrize("message", [
    "Replace the photo on slide 2 with this photo",
    "Replace the photo on slide 2 with the attached image",
    "I want to add this photo to slide 2",
    "I'd like to add this photo to slide 2",
    "Add this new photo to slide 2",
    "Add this photo to my slide 2",
    "Add this photo to slide 2 now",
    "Add this photo to slide 2 for me",
    "Here is my photo. Add it to slide 2.",
    "put the photo on slide 2 under the headline",
    "put the photo on slide 2 and centre it",
    "Please remove the current photo from slide 2",
    "Please remove the old picture from my second slide when convenient.",
    "put the photo on slide 2 and two captions below it",
    "put the photo on slide 2 with two words",
    "put the photo on slide 2 and two lines of text",
    "put the photo on slide 2 with 2 captions",
    "put the photo on slide 2 with three words",
    "Can you please put this photo next to the headline on slide 2 of 10?",
    "Add this image with four short labels to my second slide.",
    "I’d love to put the attached photo on slide 2 below the title.",
    "Add my previous photo to slide 2.",
    "Please place this photo below both captions on slide 2.",
    "For tomorrow's rehearsal, please add my photo to slide 2 under the first heading.",
])
def test_only_requested_slot_changes(files, monkeypatch, message):
    slug = base.webinar()["slug"]
    old = uploads.save(base.U["username"], "DEMO-old.png", base.media.photo((190, 32, 20)), original=True)["id"]
    remove = "remove" in message.lower()
    replace = message.startswith("Replace")
    for slot in ((1, 2) if remove or replace else (1,)):
        base.placement.change(base.U, "site:" + slug, slot, old, thread=15, client=None)
    before = webinarrun.load(slug)
    turn, answer = base.edit(monkeypatch, slug, message, None if remove else files)
    after = webinarrun.load(slug)
    assert turn.evidence.photo_receipts == {(2, remove)}
    assert ("Photo removed from slide 2" if remove else "Photo saved on slide 2") in answer
    assert base.placement.data(before, 1) == base.placement.data(after, 1) != ""
    assert base.placement.data(before, 2) != base.placement.data(after, 2)
    assert bool(base.placement.data(after, 2)) is not remove
    assert set(after["member_photos"]) == ({"1"} if remove else {"1", "2"})


@pytest.mark.parametrize("where", [
    "slide 2 and the hero", "slide 2 and a banner", "slide 2 and the cover",
    "slide 2 and my thumbnail", "the email and slide 2", "slide 2 and the funnel",
    "slide 2 with two captions and the next", "slide 2 and two words on slide 3",
    "slide 2 and the third", "slide 2 and #two", "slide 2 and another",
    "slide 2 followed by 4", "slide 2 up to 5", "the first and second slide",
    "slide 2 alongside 3", "slide 2 and IV", "every slide", "both slides",
    "slide 2, plus the last one", "slide 2 and the following one with three labels",
])
@pytest.mark.parametrize("remove", [False, True])
def test_extra_destinations_still_block_edits(files, monkeypatch, where, remove):
    slug = base.webinar()["slug"]
    if remove:
        base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
    before = webinarrun.load(slug)
    request = ("Remove the current photo from " if remove else "I'd like to add this new photo to ") + where
    turn, answer = base.edit(monkeypatch, slug, request, None if remove else files)
    assert turn.clarifying and "single slide" in answer
    assert not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before


@pytest.mark.parametrize("claim", [
    "The photo has been added to slide 2.",
    "I added your new photo to slide 2.",
    "I replaced the photo on slide 2 with your new image.",
    "I added this image to slide 2 of your webinar.",
    "I added the photo to slide 2, as requested.",
    "The second slide now shows your picture.",
    "I added the image to slide 2 beneath the two captions.",
    "I removed the current photo from slide 2, as requested.",
])
def test_confirmation_needs_the_right_slot_and_action(claim):
    removed = "removed" in claim
    for slot, action in ((2, removed), (3, removed), (2, not removed)):
        evidence = Evidence(15)
        evidence.record("photo_placement", "ok", {"position": slot, "removed": action})
        answer = evidence.check(claim)
        if (slot, action) == (2, removed):
            assert answer == claim
        else:
            assert "couldn't confirm" in answer


@pytest.mark.parametrize("claim", [
    "I added your new photo to slide 3.",
    "I replaced the image on slide 2 and the next one.",
    "I added the photo to slide 2 and slide 3.",
    "I added the photo to slide 2 and the thumbnail.",
    "The photo has been added to slide 2 thru 4.",
    "I added and removed your photo on slide 2.",
    "I removed and replaced the photo on slide 2.",
])
def test_no_extra_claims(claim):
    for removed in (False, True):
        evidence = Evidence(15)
        evidence.record("photo_placement", "ok", {"position": 2, "removed": removed})
        assert "couldn't confirm" in evidence.check(claim)

def test_each_explicit_slide_needs_its_own_receipt():
    evidence = Evidence(15)
    claim = "I added the photo to slide 2 and slide 3."
    evidence.record("photo_placement", "ok", {"position": 2, "removed": False})
    assert "couldn't confirm" in evidence.check(claim)
    evidence.record("photo_placement", "ok", {"position": 3, "removed": False})
    assert evidence.check(claim) == claim
