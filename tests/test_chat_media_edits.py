"""DEMO chat round trips. Exercise the actual ad files, not just the attachment labels."""

import io
import json
import subprocess
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from operator_ai import (
    agent,
    agent_video,
    attached_creative,
    creative_jobs as jobs,
    footage_import,
    llm,
    uploads,
    video_long,
    video_projects,
)
from tests.test_parity_v3 import client

A = "/api/mbang/agent"


def photo(colour):
    buf = io.BytesIO()
    im = Image.new("RGB", (850, 860), colour)
    for i in range(1, 240):
        im.paste((i, 100, i), (i, 100, i + 1, 750))
    im.save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def chat(monkeypatch, tmp_path):
    c = client()
    monkeypatch.setattr(jobs.C, "FILES", tmp_path / "media")
    monkeypatch.setattr(jobs.C, "ROOT", tmp_path)
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "demo-jobs.json")
    monkeypatch.setattr(video_projects, "root", lambda: tmp_path / "projects")
    monkeypatch.setattr(llm, "real_available", lambda: False)
    monkeypatch.setattr(llm, "vision", lambda *a, **k: pytest.fail("No vision for an edit"))
    monkeypatch.setattr(jobs.M, "submit", lambda *a, **k: pytest.fail("No paid generation"))
    yield c
    c.__exit__(None, None, None)


def upload(c, name="test.png", data=None):
    r = c.post(A + "/uploads?original=true&name=" + name, content=data or photo((34, 168, 90)))
    assert r.status_code == 200
    return r.json()["id"]


def post(c, text, files, tid=None, target=None):
    r = c.post(
        f"{A}/threads/{tid}/messages" if tid else A + "/threads",
        json={"text": text, "attachments": files, "edit_job": target},
    )
    assert r.status_code == 200
    tid = tid or r.json()["id"]
    mid = r.json()["message_id"]
    for _ in range(900):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running":
            return tid, m
        time.sleep(0.1)
    pytest.fail("Chat did not finish")


def saved(c, m):
    cards = [e["job"] for e in m["meta"]["events"] if e.get("kind") == "creative"]
    assert len(cards) == 1, m["text"]
    j = cards[0]
    assert j["status"] == "done" and j["charged"] == 0 and j["settled_credits"] == 0
    assert any(x["id"] == j["id"] for x in c.get(A + "/library").json()["items"])
    assert not any(
        leak in json.dumps(j).lower()
        for leak in ["file://", "/tmp/", "/dev/", "higgsfield", "kling", "programme library"]
    )
    assert jobs.C.path(j["file"]).is_file()
    return j


def test_photo_and_text_brief_replace_real_pixels_without_changing_original(chat):
    fid = upload(chat)
    brief = upload(
        chat,
        "direction.txt",
        b"Headline: Find your favourite glaze\nCTA: View ceramics\nDon't send a message.",
    )
    tid, m = post(chat, "Make me a 4:5 static ad with this photo and file", [fid, brief])
    first = saved(chat, m)
    assert (
        first["copy"]["headline"] == "Find your favourite glaze" and first["copy"]["cta"] == "View ceramics"
    )
    path = jobs.C.path(first["file"])
    before = path.read_bytes()
    assert Image.open(path).size == (1080, 1350)
    second_id = upload(chat, data=photo((170, 20, 77)))
    _, m = post(chat, "Swap my photo into the ad", [second_id], tid, first["id"])
    second = saved(chat, m)
    assert second["copy"] == first["copy"] and first["id"] != second["id"]
    assert path.read_bytes() == before
    with Image.open(jobs.C.path(second["file"])) as im:
        assert sum(c for c, rgb in im.getcolors(2_000_000) if rgb == (170, 20, 77)) > 50_000
    _, m = post(chat, "Use this photo in my ad", [fid], tid, "ad-98989")
    assert "couldn't find" in m["text"] and not any(e.get("kind") == "creative" for e in m["meta"]["events"])
    _, m = post(chat, "Use my photo in this ad", [fid], tid, second["id"])
    assert saved(chat, m)["copy"] == first["copy"]


def test_clip_edit_assembles_actual_saved_ad_with_audio(chat, tmp_path, monkeypatch):
    from operator_ai import footage_ads, video_ads

    monkeypatch.setattr(footage_ads, "renders_enabled", lambda: True)
    monkeypatch.setattr(video_ads, "transcribe", lambda *a: pytest.fail("Do not transcribe for placement"))
    tid, m = post(chat, "Make a static ad 1:1\nHeadline: Test the glaze\nCTA: See samples", [upload(chat)])
    ad = saved(chat, m)
    path = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=15",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=523",
            "-t",
            "5.2",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
    clip = upload(chat, "demo.mp4", path.read_bytes())
    _, m = post(chat, "Edit this into the ad", [clip], tid, ad["id"])
    film = saved(chat, m)
    assert film["aspect"] == "1:1" and film["kind"] == "video"
    video_long.verify(jobs.C.path(film["file"]), 8.2, "1:1", audio=True)
    thumbnail = chat.get(film["poster"])
    assert thumbnail.status_code == 200
    with Image.open(io.BytesIO(thumbnail.content)) as frame:
        assert frame.size == (768,768) and frame.format == "JPEG"
    library = chat.get(A+"/library").json()["items"]
    assert next(x for x in library if x["id"] == film["id"])["poster"] == film["poster"]
    project = video_projects.by_job(film["id"])
    assert [s["source_type"] for s in project["scenes"]] == ["uploaded_clip", "uploaded_image"]
    assert str(tmp_path) not in json.dumps(project)
    _, m = post(chat, "Replace scene 2 with my photo", [upload(chat)], tid, film["id"])
    updated = saved(chat, m)
    video_long.verify(jobs.C.path(updated["file"]), 8.2, "1:1", audio=True)
    assert video_projects.by_job(updated["id"])["id"] != project["id"]
    monkeypatch.setattr(footage_ads, "renders_enabled", lambda: False)
    _, m = post(chat, "Edit this ad with my attachments.", [clip], tid, ad["id"])
    assert "unavailable" in m["text"] and not any(e.get("kind") == "creative" for e in m["meta"]["events"])


def test_public_link_and_oversized_or_login_file(chat, monkeypatch):
    from operator_ai import browse

    monkeypatch.setattr(browse, "check", lambda u: None)
    url = "https://example.org/photo.png?temporary=demo"
    monkeypatch.setattr(
        footage_import, "FETCH", lambda u: (u, [photo((20, 50, 130))], "image/png", "tmp.png")
    )
    r = chat.post(A + "/uploads/link", json={"url": url, "original": True})
    assert r.status_code == 200 and "temporary" not in r.text
    _, m = post(chat, "Make a static ad. Headline: Shop pottery", [r.json()["id"]])
    assert saved(chat, m)["copy"]["headline"] == "Shop pottery"
    assert chat.post(A + "/threads", json={"attachments": [r.json()["id"]] * 7}).status_code == 400
    monkeypatch.setattr(footage_import, "FETCH", lambda u: (u, [b"<html>sign in"], "text/html", "login"))
    denied = chat.post(A + "/uploads/link", json={"url": url})
    assert denied.status_code == 400 and "temporary" not in denied.text
    monkeypatch.setattr(uploads, "MAX_BYTES", 10)
    monkeypatch.setattr(
        footage_import, "FETCH", lambda u: (u, [b"123456", b"78901"], "text/plain", "demo.txt")
    )
    assert chat.post(A + "/uploads/link", json={"url": "https://example.org/brief.txt"}).status_code == 413


def test_new_video_link_never_reuses_previous_clip(monkeypatch):
    monkeypatch.setattr(agent.db, "q", lambda *a, **k: pytest.fail("Do not search older attachments"))
    turn = SimpleNamespace(raw_text="cut this into ads https://example.org/sample.mp4", atts=[], tid=1)
    assert agent_video._video_att(turn, {"username": "example"}) is None


def test_earlier_cards_never_cross_tenants_or_clients(monkeypatch):
    row = dict(user="u", tenant="my-demo", for_client="studio", status="done", file="demo.png", kind="image")
    monkeypatch.setattr(jobs, "_view", lambda: {"ad-111": row})
    monkeypatch.setattr(jobs, "_tenant_id", lambda: "my-demo")
    monkeypatch.setattr(
        attached_creative,
        "_history",
        lambda *args: iter([{"events": [{"t": "card", "kind": "creative", "job": {"id": "ad-111"}}]}]),
    )
    turn = SimpleNamespace(edit_job="ad-111")
    assert attached_creative._target(turn, "u", "studio") is row
    for uname, key in (("u", "other"), ("other", "studio")):
        with pytest.raises(attached_creative.EditHint):
            attached_creative._target(turn, uname, key)
    row["tenant"] = "other"
    with pytest.raises(attached_creative.EditHint):
        attached_creative._target(turn, "u", "studio")


def test_short_insert_with_existing_ad_and_brief_link(chat, tmp_path, monkeypatch):
    from operator_ai import browse

    monkeypatch.setattr(browse, "check", lambda u: None)
    monkeypatch.setattr(
        footage_import,
        "FETCH",
        lambda u: (u, [b"Headline: Late summer glazes\nCTA: Shop the collection"], "text/plain", "brief.txt"),
    )
    r = chat.post(A + "/uploads/link", json={"url": "https://example.org/brief.txt"})
    assert r.status_code == 200 and r.json()["words"] > 3
    tid, m = post(chat, "Make an image ad with this brief", [upload(chat), r.json()["id"]])
    original = saved(chat, m)
    assert original["copy"]["headline"] == "Late summer glazes"
    _, m = post(chat, "Use this photo in my last ad", [upload(chat)], tid)
    assert saved(chat, m)["copy"] == original["copy"]
    path = tmp_path / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=12",
            "-t",
            "1.5",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
    )
    fid = upload(chat, "sample.mp4", path.read_bytes())
    assert chat.get(A + "/uploads/" + fid).content == path.read_bytes()
    assert chat.post(A + "/uploads?name=standalone.mp4", content=path.read_bytes()).status_code == 400


def test_ordinary_reviews_and_unrelated_messages_keep_their_normal_routes():
    for prompt in (
        "Critique this ad and make it better",
        "How do I edit this photo?",
        "Make a webinar from the attached file",
    ):
        turn = SimpleNamespace(raw_text=prompt, atts=[{"kind": "image"}])
        assert attached_creative.handle(turn, {"username": "member"}) is False


@pytest.mark.parametrize("scope", [None, {"id": "demo"}])
def test_stopped_turn_does_not_capture_another_database_card(tmp_path, monkeypatch, scope):
    """Separate stores start their own chat sequences, including the legacy owner and demo stores."""
    from operator_ai import db, threads

    monkeypatch.setattr(agent.tenancy, "current", lambda: scope)
    user = {"username": "studio@example.org", "role": "owner"}

    def create_reply():
        db.init()
        threads.init()
        tid = threads.create(user, "DEMO studio", source=agent.SOURCE)
        return tid, threads.add_message(tid, "assistant", "DEMO")

    original = tmp_path / "original.db"
    with db.use(original):
        tid, mid = create_reply()
        turn = agent.Turn(tid, mid, user)
        assert agent.stop(mid, tid)
    try:
        with db.use(tmp_path / "separate.db"):
            assert create_reply() == (tid, mid)
            assert agent.live_in(tid, mid) is None
            assert not agent.stop(mid, tid)
            event = {"t": "card", "kind": "creative", "job": {"id": "ad-999", "status": "done"}}
            assert agent._late_event(mid, event)
            saved_meta = db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"]
            assert json.loads(saved_meta)["events"][0]["job"]["id"] == "ad-999"
        with db.use(original):
            assert agent.live_in(tid, mid) is turn
            assert turn.halt and not turn.events
            assert "ad-999" not in str(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True))
    finally:
        with agent._BL:
            agent._BUS.pop(turn.bk, None)
