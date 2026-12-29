"""P0-1. Stop both writes before resolving or mutating a draft."""
import re

import pytest

from tests import test_photo_destination_evidence as base
from operator_ai import photo_destination, webinarrun

files = base.files


@pytest.mark.parametrize("where", [
    "slide 1 and two", "slide 1 and three", "slide 2 and four", "slide 1 and number two",
    "slide 1 and no. two", "slide 1 together with 3", "slide 1 along with 3", "slide 1 with 3",
    "slide 1 and its neighbour", "slide 1 plus the one after", "slide 4 and the following",
    "slide 1 and onwards", "slide 2 and the checkout", "slide 1 and the upsell",
    "slide 3 and the order bump", "slide 1 and the confirmation", "slide 1 including twenty",
    "slide 1 & nineteen", "slide 1 and the one before", "slide 1 and the neighboring one",
    "slide 1 and up", "slide 1 and beyond", "slide 1 and the downsell", "slide 1 and the thank-you",
    "slide 1 and registration", "slide 1 and the opt-in", "slide 1 and the sales page",
    "slide 1 and booking page", "two and slide 1", "two and the third slide",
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
        for slot in re.findall(r"slide ([234])\b", where):
            base.placement.change(base.U, "site:" + slug, int(slot), files, thread=15, client=None)
    before = webinarrun.load(slug)
    request = ("Remove the photo from " if remove else "Add this photo to ") + where
    turn, answer = base.edit(monkeypatch, slug, request, None if remove else files)
    assert "single slide" in answer and turn.clarifying
    assert not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before


def test_one_destination():
    assert [photo_destination.single_slide(x) for x in ("slide 2 of 10","slide #3","the cover slide")] == [2,3,1]


def test_direct_single_slide_and_page():
    assert photo_destination.single_slide("put the photo on slide 2") == 2
    assert photo_destination.single_slide("the registration page") is None
