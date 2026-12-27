"""Local DEMO webinar drafts only. Verify both the saved draft and the member answer."""
from types import SimpleNamespace

import pytest

from operator_ai import attached_creative, photo_placement as placement
from operator_ai import webinarrun
from operator_ai.turn_evidence import Evidence
from tests import test_chat_media_edits as media
from tests import test_zzzzz_placements as drafts

# Reuse the isolated storage and offline application fixtures.
files = drafts.files
chat = media.chat
U = drafts.U
webinar = drafts.webinar


def edit(monkeypatch, slug, message, upload):
    event = {"t": "card", "kind": "webinar_run", "webinar": {"slug": slug}}
    monkeypatch.setattr(attached_creative, "_history", lambda *a: iter([{"events": [event]}]))
    replies = []
    ev = Evidence(15)
    turn = SimpleNamespace(
        tid=15, mid=21, raw_text=message, evidence=ev, say=replies.append,
        emit=lambda event: None, step=lambda *a, **k: None,
        atts=[{"kind": "image", "owner": U["username"], "id": upload}] if upload else [],
    )
    assert placement.handle(turn, U)
    return turn, ev.check(replies[-1])


@pytest.mark.parametrize("message", [
    "Add this photo to the first slide and the third slide.",
    "Add this photo to the first and third slide.",
    "Place this photo on slide 2 and also slide 4.",
    "Add this photo to slide 2 and #4.",
    "Add this photo to slide 2 and my landing page.",
    "Use this image on slide 2 and the opening page.",
    "Put this photo on slide 2–4.",
    "Add this photo to the second slide and slide 4.",
    "Add this photo to slides 2 and 3.",
    "Place this photo on the sixth slide and second slide.",
    "Add this photo to the last and first slide.",
    "Put the photo on slide 2 and also the sales page.",
])
def test_ambiguous_add_never_changes_any_slide(files, monkeypatch, message):
    slug = webinar()["slug"]
    before = webinarrun.load(slug)
    turn, answer = edit(monkeypatch, slug, message, files)
    assert webinarrun.load(slug) == before
    assert turn.clarifying and "single slide" in answer
    assert not turn.evidence.photo_receipts


def test_ambiguous_removal_keeps_both_existing_photos(files, monkeypatch):
    slug = webinar()["slug"]
    for slot in (1, 3):
        placement.change(U, "site:" + slug, slot, files, thread=15, client=None)
    before = webinarrun.load(slug)
    assert all(placement.data(before, i) for i in (1, 3))
    turn, answer = edit(monkeypatch, slug, "Remove the photo from the first and third slide.", None)
    assert webinarrun.load(slug) == before
    assert turn.clarifying and "single slide" in answer


@pytest.mark.parametrize("where,slot", [
    ("slide number 2", 2), ("the second slide", 2), ("the cover slide", 1),
    ("slide 2 of 10", 2), ("slide #3", 3), ("the registration page", 0),
])
def test_unambiguous_edit_reopens_on_requested_surface(files, monkeypatch, where, slot):
    slug = webinar()["slug"]
    turn, answer = edit(monkeypatch, slug, "Add this photo to " + where, files)
    assert placement.data(webinarrun.load(slug), slot)
    assert turn.evidence.photo_receipts == {(slot, False)}
    assert "Photo saved" in answer


@pytest.mark.parametrize("where", [
    "the third slide", "the title slide", "slide number 3", "slide #3",
    "slides 2 and 4", "slide 2 and #4", "the first and second slide", "slide 2–4",
    "the first slide and slide 2", "the landing page",
    "slide 2 and the public page", "the last and second slide",
])
def test_slide_two_cannot_attest_to_other_positions(where):
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position": 2, "removed": False})
    assert "couldn't confirm" in e.check("I added your photo to " + where + ".")


def test_page_is_not_a_deck_and_vice_versa():
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position": 0, "removed": False})
    assert "couldn't confirm" in e.check("I added the photo to your deck.")
    assert "couldn't confirm" in e.check("Photo saved on the third slide.")
    assert e.check("Photo saved on the opening page.") == "Photo saved on the opening page."


@pytest.mark.parametrize("statement", [
    "Photo saved on slide 2.", "Photo saved on the second slide.",
    "I placed your image on slide number 2.", "Put the image on slide 4.",
    "I haven't put your image on the third slide.", "Which slide should use this photo?",
])
def test_real_success_and_nonclaims_survive(statement):
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position": 2, "removed": False})
    assert e.check(statement) == statement


def test_two_destinations_chat_then_clarified_retry(chat, monkeypatch, tmp_path):
    """Send an upload through the local API and inspect the reopened webinar."""
    from operator_ai import agent, sites, threads

    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    identity = chat.get("/api/me").json()
    user = identity.get("user") or identity
    tid = agent.new_thread(user, "DEMO ceramic workshop")
    draft = webinarrun.build(
        user,
        webinarrun.fill_defaults(dict(topic="Glazing a mug", who="ceramic artists"), user),
        thread_id=tid, demo=True,
    )
    slug = draft["slug"]
    event = {"t": "card", "kind": "webinar_run", "webinar": {"slug": slug}}
    threads.add_message(tid, "assistant", "DEMO draft", meta={"status": "done", "events": [event]})
    fid = media.upload(chat)
    before = webinarrun.load(slug)
    _, first = media.post(chat, "Add this photo to the first and third slide.", [fid], tid=tid)
    assert webinarrun.load(slug) == before
    assert "single slide" in first["text"]
    _, retry = media.post(chat, "Add this photo to just the third slide.", [fid], tid=tid)
    saved = webinarrun.load(slug)
    assert "Photo saved on slide 3" in retry["text"]
    assert placement.data(saved, 3) and not placement.data(saved, 1)
    assert not saved.get("published")
