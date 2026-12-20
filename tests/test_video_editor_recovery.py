"""Recover finished renders on explicit edit, never regenerate or expose another workspace's files."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import HTTPException

from operator_ai import api_mbang as api
from operator_ai import creative_jobs as jobs, creatives, tenancy, video_projects as vp
from tests.test_video_studio_upgrades import _clip, needs_ffmpeg

JID = "ad-1234567890123456"


@pytest.fixture
def renders(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "root", lambda: tmp_path / "projects")
    monkeypatch.setattr(creatives, "FILES", tmp_path / "files")
    creatives.FILES.mkdir()
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs.json")
    monkeypatch.setattr(jobs, "start", lambda *a, **kw: pytest.fail("Opening a project ordered new work"))
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "DEMO-A", "kind": "client"})
    return {
        "id": JID,
        "kind": "video",
        "file": JID + "_alternate.mp4",
        "status": "done",
        "secs": 2,
        "tenant": "DEMO-A",
        "user": "DEMO operator",
        "charged": 1,
        "source": "pro",
        "aspect": "9:16",
    }


def save(job):
    jobs._save({job["id"]: job})
    return creatives.FILES / job["file"]


@needs_ffmpeg
def test_real_finished_video_can_be_opened_trimmed_exported_and_downloaded(renders, monkeypatch):
    original = _clip(save(renders), "blue")
    before = original.read_bytes()
    p = api.open_video_project(JID, u={})
    assert p["scenes"][0]["clip_ready"] and p["seconds"] == 2
    assert not any(p[k] for k in ["music", "captions", "sfx"])
    assert "DEMO-A" not in str(p) and str(original) not in str(p)
    api.video_project_edit(p["id"], {"action": "trim", "seconds": 1}, u={})
    out = api.video_project_edit(p["id"], {"action": "rerender"}, u={})
    assert out["credits"] == 0 and out["seconds"] == 1 and len(out["versions"]) == 2
    name = out["url"].split("/")[-1]
    export = Path(api.creative_file(name, u={}).path)
    from operator_ai.ad_finish import probe_duration

    assert 0.9 < probe_duration(export) < 1.25
    assert original.read_bytes() == before and jobs._load() == {JID: renders}
    assert api.open_video_project(JID, u={})["url"] == out["url"]
    assert api.video_project_for_job(JID, u={})["id"] == p["id"]
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "DEMO-B", "kind": "client"})
    for read in (
        lambda: api.open_video_project(JID, u={}),
        lambda: api.video_project_for_job(JID, u={}),
        lambda: api.creative_file(name, u={}),
        lambda: api.creative_file(renders["file"], u={}),
    ):
        with pytest.raises(HTTPException) as exc:
            read()
        assert exc.value.status_code == 404


def test_concurrent_open_and_worker_completion_preserve_one_timeline(renders):
    save(renders).write_bytes(b"DEMO")

    def get(i):
        return (vp.create_from_job(renders) if i % 2 else api.open_video_project(JID, u={}))["id"]

    with ThreadPoolExecutor(max_workers=5) as pool:
        ids = list(pool.map(get, range(14)))
    assert len(set(ids)) == 1
    vp.update_post(ids[0], {"hook": "DEMO revised hook"})
    assert vp.create_from_job(renders)["hook"] == "DEMO revised hook"
    assert api.open_video_project(JID, u={})["hook"] == "DEMO revised hook"


def test_legacy_public_alias_uses_same_project(renders):
    old = JID.replace("ad-", "hf")
    renders.update(id=old, file=old + ".mp4")
    save(renders).write_bytes(b"DEMO")
    p = vp.create_from_job(renders)
    assert api.video_project_for_job(JID, u={})["id"] == p["id"]
    assert api.open_video_project(JID, u={})["id"] == p["id"]
    assert vp.get_raw(p["id"])["scenes"][0]["clip_ready"]


@pytest.mark.parametrize(
    "change",
    [
        {"status": "failed"},
        {"status": "generating"},
        {"kind": "image"},
        {"file": "ad-12345678901234561.mp4"},
        {"file": JID + ".txt"},
        {"file": JID + "_missing.mp4"},
        {"tenant": "DEMO-B"},
        {"tenant": None},
    ],
)
def test_open_rejects_incomplete_or_unrelated_render(renders, change):
    renders.update(change)
    path = save(renders)
    if "missing" not in path.name:
        path.write_bytes(b"DEMO")
    with pytest.raises(HTTPException) as exc:
        api.open_video_project(JID, u={})
    assert exc.value.status_code == 404 and vp.latest() is None


def test_export_names_alone_are_not_permissions(renders):
    name = "vp-0123456789ab-v2.mp4"
    (creatives.FILES / name).write_bytes(b"DEMO")
    with pytest.raises(HTTPException) as exc:
        api.creative_file(name, u={})
    assert exc.value.status_code == 404


def test_recovery_keeps_existing_edits_even_when_original_had_no_clip(renders):
    original = save(renders)
    p = vp.create_from_job(renders)
    assert not p["scenes"][0]["clip_ready"]
    vp.update_post(p["id"], {"hook": "Saved by member", "music_volume": 0})
    original.write_bytes(b"DEMO")
    reopened = api.open_video_project(JID, u={})
    assert reopened["hook"] == "Saved by member" and reopened["music_volume"] == 0
    assert reopened["scenes"][0]["clip_ready"] and reopened["id"] == p["id"]


@pytest.mark.parametrize("key", ["upload", "clip", "character_ref", "clip_ready"])
def test_scene_api_requires_project_uploads(renders, key):
    save(renders).write_bytes(b"DEMO")
    pid = vp.create_from_job(renders)["id"]
    with pytest.raises(HTTPException) as exc:
        api.video_project_insert(pid, {"append": True, "scene": {key: "DEMO source"}}, u={})
    assert exc.value.status_code == 400 and len(vp.get(pid)["scenes"]) == 1
    with pytest.raises(HTTPException) as exc:
        api.video_project_scene(pid, 0, {key: "DEMO source"}, u={})
    assert exc.value.status_code == 400


def _send(pid, data, name, content, size=None):
    from starlette.requests import Request
    import asyncio

    parts = iter([data[:20], data[20:]])

    async def receive():
        chunk = next(parts)
        return {"type": "http.request", "body": chunk, "more_body": len(chunk) == 20}

    headers = [(b"content-type", content.encode())]
    if size is not None:
        headers.append((b"content-length", str(size).encode()))
    req = Request({"type": "http", "method": "POST", "headers": headers}, receive)
    return asyncio.run(api.video_project_attach(pid, 0, req, name, "uploaded_clip", u={}))


@needs_ffmpeg
def test_upload_saves_real_short_clip_without_transcribing_or_exposing_paths(renders, tmp_path, monkeypatch):
    from operator_ai import uploads

    monkeypatch.setattr(uploads, "save", lambda *a, **kw: pytest.fail("unnecessary analysis"))
    save(renders).write_bytes(b"DEMO")
    pid = vp.create_from_job(renders)["id"]
    data = _clip(tmp_path / "demo.mp4", "green", 1).read_bytes()
    row = _send(pid, data, "demo.mp4", "video/mp4", len(data))
    assert row["scenes"][0]["clip_ready"] and str(tmp_path) not in str(row)
    assert Path(vp.get_raw(pid)["scenes"][0]["upload"]).read_bytes() == data
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "DEMO-B", "kind": "client"})
    with pytest.raises(HTTPException) as exc:
        _send(pid, data, "demo.mp4", "video/mp4")
    assert exc.value.status_code == 404
    assert len(list((vp.root() / pid / "attachments").iterdir())) == 1


@pytest.mark.parametrize("bad", ["mismatch", "invalid", "declared", "stream", "truncated", "empty"])
def test_upload_rejected_without_orphans(renders, bad, monkeypatch):
    from operator_ai import video_ads

    save(renders).write_bytes(b"DEMO")
    pid = vp.create_from_job(renders)["id"]
    monkeypatch.setattr(video_ads, "MAX_BYTES", 64)
    length = {"declared": 65, "truncated": 56}.get(bad)
    data = b"x" * ({"stream": 80, "empty": 0}.get(bad, 32))
    with pytest.raises(HTTPException) as exc:
        _send(pid, data, "demo.mp4", "image/png" if bad == "mismatch" else "video/mp4", length)
    assert exc.value.status_code == 400
    assert not list((vp.root() / pid / "attachments").glob("*"))


@needs_ffmpeg
def test_failed_finish_does_not_publish_an_unmodified_copy(renders, monkeypatch):
    from operator_ai import ad_finish

    _clip(save(renders), "blue")
    p = vp.create_from_job(renders)
    vp.update_post(p["id"], {"music_volume": 0.42, "music": True})
    seen = []

    def fail(*args, **kw):
        seen.append(kw["music_volume"])
        raise OSError("DEMO mix failure")

    monkeypatch.setattr(ad_finish, "_mix", fail)
    with pytest.raises(HTTPException) as exc:
        api.video_project_edit(p["id"], {"action": "rerender"}, u={})
    assert exc.value.status_code == 400 and seen == [0.42]
    assert vp.get(p["id"])["versions"] == p["versions"]
    assert vp.get(p["id"])["url"] == p["url"]
    assert not list(creatives.FILES.glob("vp-*"))
