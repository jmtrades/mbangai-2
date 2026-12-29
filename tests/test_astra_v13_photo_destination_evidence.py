"""P0-1. Stop both writes before resolving or mutating a draft."""
import pytest

from tests import test_photo_destination_evidence as base
from operator_ai import photo_destination, webinarrun

files = base.files


@pytest.mark.parametrize("where", [
    "slide 1 and from 2", "slide 1 and to 3", "slide 2 and on 4",
    "slide 1, and 3", "slide 1, then 2", "slide 1; also 3", "slide 1 (and 3)",
    "slide 1 + 2", "slide 1 as well as 3", "slide 1 and the rest",
    "slide 1 and all others", "slide 1 and every other one", "slide 1 and the next one",
    "the cover slide and the closing", "slide 1 and no. 2", "slide 1 and page 2",
])
@pytest.mark.parametrize("remove", [False, True])
def test_reject_multi(files, monkeypatch, where, remove):
    slug = base.webinar()["slug"]
    if remove:
        base.placement.change(base.U, "site:" + slug, 1, files, thread=15, client=None)
    before = webinarrun.load(slug)
    request = ("Remove the photo from " if remove else "Add this photo to ") + where
    turn, answer = base.edit(monkeypatch, slug, request, None if remove else files)
    assert "single slide" in answer and turn.clarifying
    assert not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before


def test_one_destination():
    assert [photo_destination.single_slide(x) for x in ("slide 2 of 10","slide #3","the cover slide")] == [2,3,1]
