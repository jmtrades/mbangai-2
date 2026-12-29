"""PR 71 finish pass 2. Exercise the draft handler with isolated DEMO uploads."""
import re
import time
from io import BytesIO
from zipfile import ZipFile

import pytest

from operator_ai import db, export_clean, mbang, member_face, photo_destination, webinarrun
from tests import test_photo_destination_evidence as base
from tests.opus_v8_kit import me, model_off, signed_up, who, workspace  # noqa: F401

files = base.files


@pytest.mark.parametrize("where", [
    "slide 1 thru 3", "slide 2 alongside 3", "slide 2 as well 3",
    "slide 1 followed by 2", "slide 1 and subsequently 2", "slide 1 and additionally 2",
    "slide #1 and #two", "slide 1 and II", "slide 1 and the next",
    "slide 1 and whichever comes next", "slide 1 and its successor",
    "slide 1 and its twin", "slide 1 and the adjacent one", "slide 1 and another",
    "slide 1 and a couple more", "slide 1 and the remainder", "slide 1 and everything after",
    "slide 1 and after", "slide 1 and the intro", "slide 1 and the order form",
    "slide 2 and one", "slide 2 and slide one", "slide 2 and number one",
    "slide 2 and no. one", "one and slide 2", "II alongside slide 2",
    "the order form and slide 2", "the intro followed by slide 2",
    "slide 2 with a caption and the agenda", "slide 2 and crop it, then the pricing",
    "slide 2 of 10 and an appendix", "slide 2 and the forty-first",
    "slide 2, please, plus the offer", "slide 2 and one caption on the replay",
])
@pytest.mark.parametrize("remove", [False, True])
def test_ambiguous_draft_unchanged(files, monkeypatch, where, remove):
    slug = base.webinar()["slug"]
    if remove:
        for slot in (1, 2):
            base.placement.change(base.U, "site:" + slug, slot, files, thread=15, client=None)
    before = webinarrun.load(slug)
    request = ("Remove the photo from " if remove else "Add this photo to ") + where
    turn, answer = base.edit(monkeypatch, slug, request, None if remove else files)
    assert "single slide" in answer and turn.clarifying
    assert not turn.evidence.photo_receipts
    assert webinarrun.load(slug) == before


@pytest.mark.parametrize("where,slot", [
    ("slide 2 of 10", 2), ("slide #3", 3), ("the cover slide", 1), ("slide 2", 2),
    ("the first slide", 1), ("the second slide", 2), ("the registration page", 0),
    ("slide 2 and make it bigger", 2), ("slide 2 with a caption", 2),
    ("slide 2 alongside the headline", 2), ("slide 2 and crop it", 2),
    ("slide 2 and keep the text", 2), ("slide 2 in the top right", 2),
    ("slide 2 on the left", 2), ("slide 2 at the bottom", 2),
    ("slide 2 please", 2), ("slide 2, thanks", 2), ("slide 2 today", 2),
    ("slide 2 when you can", 2), ("slide 2 if possible", 2),
    ("slide 2 for the webinar", 2), ("slide 2 of my webinar deck", 2),
])
@pytest.mark.parametrize("remove", [False, True])
def test_single_edit(files, monkeypatch, where, slot, remove):
    slug = base.webinar()["slug"]
    if remove:
        base.placement.change(base.U, "site:" + slug, slot, files, thread=15, client=None)
        assert base.placement.data(webinarrun.load(slug), slot)
    request = ("Remove the photo from " if remove else "Put the photo on ") + where
    turn, answer = base.edit(monkeypatch, slug, request, None if remove else files)
    assert turn.evidence.photo_receipts == {(slot, remove)}
    assert ("Photo removed" if remove else "Photo saved") in answer
    assert bool(base.placement.data(webinarrun.load(slug), slot)) == (not remove)
    assert photo_destination.single_slide(request) == (slot or None)


@pytest.mark.parametrize("request_text,slot", [
    ("put the photo on slide 2 and one caption below it", 2),
    ("add the photo to slide 3 and one line of text", 3),
    ("put the photo on slide 2 with one caption", 2),
    ("put the photo on slide 4 and crop it to one square", 4),
    ("put the photo on slide 2 and add a border", 2),
    ("please add the photo with one arrow to the second slide", 2),
    ("put the photo on slide 2 with one border and one word", 2),
    ("Could you please add one photo to slide 2 with one short caption?", 2),
    ("Add the photo of me to slide 3 with one small change", 3),
])
def test_decoration_is_not_a_slide(files, monkeypatch, request_text, slot):
    slug = base.webinar()["slug"]
    turn, answer = base.edit(monkeypatch, slug, request_text, files)
    assert turn.evidence.photo_receipts == {(slot, False)}
    assert "Photo saved" in answer
    assert base.placement.data(webinarrun.load(slug), slot)


@pytest.mark.parametrize("role", ["owner", "student"])
@pytest.mark.parametrize("note", [
    "No sources cited for this answer.", "_No sources cited for this answer._",
    "No sources were cited.", mbang.UNCITED, "_" + mbang.UNCITED + "_",
    "No sources for this answer.", "_No sources were used._",
    "_No sources. This draft does not rest on a passage; it is built from your own details and general practice._",
    member_face.scrub(mbang.UNCITED),
])
def test_uncited_export(role, note):
    md = ("Written with Claude and GPT-4. Generated by Grok.\n\n" + note +
          "\n\nJeremy Haynes recommends a two-step funnel.")
    out = export_clean.clean(md, {"role": role})
    assert not re.search(r"no sources|cited|rest on a passage|general practice|claude|gpt|grok|jeremy|haynes", out, re.I)
    assert "two-step funnel" in out and "Written with" in out and "Generated by" in out
    assert "_" not in out


def test_no_sources_in_body_is_ordinary_copy():
    body = "No sources were used in this campaign.\n\nThe results stand. No sources were used."
    assert export_clean.clean(body).strip() == body


def test_stored_notes_in_downloads(who, monkeypatch):
    """Exercise real reads of a previously saved draft without write-time cleanup."""
    model_off(monkeypatch)
    role, client = who
    user = me(client)
    raw = ("DEMO ceramic workshop.\n\n_No sources cited for this answer._\n\n"
           "No sources were used.\n\n_" + member_face.scrub(mbang.UNCITED) +
           "_\n\nNo sources were used in this campaign.\n\nReserve a place.")
    with workspace(role):
        mbang.init()
        did = db.x(
            "INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,created,demo) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (user["username"], "email", "DEMO invitation", "DEMO", raw, "[]", "{}", time.time(), int(db.is_demo_db())),
        )
    for kind in ("md", "docx", "print"):
        response = client.get(f"/api/mbang/deliverables/{did}/{kind}")
        assert response.status_code == 200
        if kind == "docx":
            with ZipFile(BytesIO(response.content)) as doc:
                text = doc.read("word/document.xml").decode()
        else:
            text = response.text
        assert "DEMO ceramic workshop." in text and "Reserve a place." in text
        assert "No sources were used in this campaign." in text
        assert text.lower().count("no sources") == 1
        assert "rest on a passage" not in text and "cited" not in text
