"""Private chat edits use selected sources, never unrelated client uploads."""
import pytest

from operator_ai import agent, footage_ads as edits, tenancy, threads, uploads, video_ads
from tests.exec_fakes import OWNER, tenant
from tests.test_phase1b_footage import _fake_upload


def test_chat_extras_must_be_explicit_and_from_this_conversation():
    with tenancy.use(tenant()):
        user = OWNER["username"]
        tid = agent.new_thread(OWNER, "DEMO current")
        other = agent.new_thread(OWNER, "DEMO other")
        def attach(chat, title, ext):
            fid = _fake_upload(user, title, ext)
            threads.add_message(chat, "user", "DEMO", meta={"attachments": [{"id": fid, "owner": user}]})
            return fid
        src = attach(tid, "DEMO source", "mp4")
        current = attach(tid, "DEMO screen", "mp4")
        track = attach(tid, "DEMO backing", "mp3")
        foreign = attach(other, "DEMO other footage", "mp4")
        song = attach(other, "DEMO interview", "mp3")
        pkg = dict(thread_id=tid, user=user, upload=src, chat_media=True, kind="silent")
        lib = edits.library(user, exclude=src, pkg=pkg)
        assert [r["id"] for r in lib["video"]] == [current]
        assert [r["id"] for r in lib["audio"]] == [track]
        opts = edits.defaults(user, pkg)
        assert not opts["logo"] and opts["music"] == opts["broll"] == opts["intro"] == "none"
        assert opts["broll_ids"] == [] and not opts["end_card"]
        for extra in ({"broll": "library", "broll_ids": [foreign]}, {"broll": "library"},
                      {"music": "library", "music_id": song}, {"music": "library"}):
            with pytest.raises(edits.FootageError) as e:
                edits.clean_options(user, pkg, extra)
            assert e.value.status == 422
        opts = edits.clean_options(user, pkg, {"broll": "library", "broll_ids": [current],
                          "music": "library", "music_id": track, "opening": "What was outside the scope?"})
        assert opts["broll_ids"] == [current] and opts["music_id"] == track
        assert opts["opening"] == "What was outside the scope?"
        assert edits.library("someone-else", pkg=pkg) == {"video": [], "audio": []}


def test_visual_copy_uses_the_actual_offer_or_stays_empty():
    silent = dict(music=True, text="", overlay=None)
    assert video_ads.copy_for(silent, {}, 1)["source"] == "needs_brief"
    copy = video_ads.copy_for(silent, {"offer": "Team capacity review"}, 1)
    assert copy["headline"] == "Team capacity review" and "training" not in copy["text"]


def test_edit_guard_rejects_unverified_claims_before_a_render():
    for line in ["Guaranteed profit", "Only 2 seats left", "X" * 61, "<u>First</u>"]:
        with pytest.raises(edits.FootageError) as e:
            edits._member_copy(line, 60)
        assert e.value.status == 422


def test_raw_json_is_never_an_upload_manifest():
    with tenancy.use(tenant()):
        user = OWNER["username"]
        f = uploads.save(user, "DEMO-data.json", b'[{"id":"DEMO","ext":"mp4"}]')
        assert uploads.file_path(user, f["id"]).suffix != ".json"
        assert edits.library(user) == {"video": [], "audio": []}


def test_client_brand_is_saved_with_the_approved_edit_without_url_queries(monkeypatch):
    monkeypatch.setattr(edits, "_profile", lambda _: {
        "business_name": "DEMO Client A", "website": "https://example.org/offer?private=omit"})
    opts = edits.defaults("boss", {"kind": "speech"})
    assert opts["website"] == "example.org" and opts["brand"] == "Client A"
    assert "omit" not in str(opts)
