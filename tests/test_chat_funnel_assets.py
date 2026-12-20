"""DEMO chat media. No network, publishing to a real account or paid renders."""
import io
import json
import shutil
import subprocess

from fastapi import HTTPException
from PIL import Image
import pytest

from operator_ai import agent, funnel_assets as assets, llm, tenancy, threads, uploads, vslfunnel as v
from tests.exec_fakes import OWNER, tenant
from tests.test_vsl_funnel_complete import ANS_A, _mk
from tests.test_vslfunnel import _offline  # noqa: F401


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(llm, "real_available", lambda: False)
    with tenancy.use(tenant()):
        tid = agent.new_thread(OWNER, "DEMO video funnel")
        m = _mk(ANS_A)
        m["thread_id"] = tid
        v._save(m)
        yield m["slug"], tid


def add(tid, name, data):
    info = uploads.save(OWNER["username"], name, data)
    threads.add_message(tid, "user", "DEMO file", meta={"attachments": [dict(info, owner=OWNER["username"])]})
    return info["id"]


def change(slug, **kw):
    args = dict(revision=assets.listing(slug, OWNER)["revision"], permission=True, slot="testimonial")
    return assets.change(slug, OWNER, {**args, **kw})


def test_explicit_approved_excerpt_escapes_html_and_never_publishes_original_document(demo):
    slug, tid = demo
    fid = add(tid, "DEMO client notes.txt", b"Internal notes. Kept my own hours.")
    initial = assets.listing(slug, OWNER)
    assert [f["kind"] for f in initial["files"]] == ["document"]
    assert "Internal notes" not in str(initial)
    info = dict(name="D. R.", id=fid, quote="Kept <my> own hours.")
    for wrong in (False, "yes", 1):
        with pytest.raises(HTTPException) as e:
            change(slug, permission=wrong, **info)
        assert e.value.status_code == 400
    change(slug, **info)
    out = assets.render(v.load(slug), {})
    assert "Kept &lt;my&gt; own hours." in out and "D. R." in out
    assert fid not in out and "Internal notes" not in out and "client notes" not in out
    with pytest.raises(HTTPException) as e:
        change(slug, revision=initial["revision"], **info)
    assert e.value.status_code == 409 and len(assets.listing(slug, OWNER)["stories"]) == 1


def test_chat_boundaries_and_live_confirmation(demo):
    slug, tid = demo
    foreign = add(agent.new_thread(OWNER, "DEMO other client"), "private.txt", b"Private")
    assert not assets.listing(slug, OWNER)["files"]
    with pytest.raises(HTTPException) as e:
        change(slug, id=foreign, name="D.", quote="Private")
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        assets.listing(slug, dict(OWNER, username="another-demo-member"))
    assert e.value.status_code in (403, 404)
    with tenancy.use(tenant()):
        with pytest.raises(HTTPException) as e:
            assets.listing(slug, OWNER)
        assert e.value.status_code in (403, 404)
    m = v.load(slug)
    m["published"] = {"url": "https://demo.example/watch"}
    v._save(m)
    info = dict(name="D.", quote="Kept my own hours.")
    with pytest.raises(HTTPException) as e:
        change(slug, update_live="true", **info)
    assert e.value.status_code == 409
    change(slug, update_live=True, **info)
    assert assets.listing(slug, OWNER)["stories"][0]["name"] == "D."


def test_photo_is_reencoded_and_revoked_without_deleting_private_original(demo):
    slug, tid = demo
    src = io.BytesIO()
    img = Image.new("RGB", (160, 160), "blue")
    img.save(src, format="PNG")
    fid = add(tid, "DEMO.png", src.getvalue())
    change(slug, name="D. R.", quote="Kept my own hours.", id=fid)
    story, = assets.listing(slug, OWNER)["stories"]
    from operator_ai import attribution
    assert "file" not in story
    delivered = attribution.member_text(json.dumps(assets.listing(slug, OWNER)))
    assert json.loads(attribution.no_lessons_json_text(delivered))["stories"] == [story]
    path = v.load(slug)["copy"]["member_stories"][0]["file"]
    assert path.endswith(".jpg") and path in assets.render(v.load(slug), {})
    assert v.page(v.load(slug), path, None).headers["cache-control"] == "private, no-store"
    change(slug, remove=True, key=story["key"])
    with pytest.raises(HTTPException) as e:
        v.page(v.load(slug), path, None)
    assert e.value.status_code == 404
    assert uploads.file_path(OWNER["username"], fid).read_bytes() == src.getvalue()


def test_movie_rejects_invalid_uploads(tmp_path):
    for content in [b"not a movie", b"\x00\x00\x00\x18ftypmp42broken"]:
        p = tmp_path / "demo.mp4"
        p.write_bytes(content)
        with pytest.raises(HTTPException) as e:
            assets.validate_movie(p)
        assert e.value.status_code in ((400,) if shutil.which("ffprobe") else (400, 503))


def test_movie_real_file_main_thanks_and_story(demo, tmp_path):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg required for the live file fixture")
    slug, tid = demo
    src = tmp_path / "demo.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=180x320:d=8",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", "-metadata", "title=PRIVATE_DEMO", str(src)], check=True, timeout=20)
    fid = add(tid, "DEMO-" + "a"*210 + ".mp4", src.read_bytes())
    row, = assets.listing(slug, OWNER)["files"]
    assert row["kind"] == "video" and row["name"].endswith(".mp4")
    for slot, (key, _) in assets.SLOTS.items():
        change(slug, id=fid, slot=slot)
        name = v.load(slug)["copy"][key]
        assert assets.attached(v.load(slug), name)
        served = v.page(v.load(slug), name, None)
        assert b"PRIVATE_DEMO" in src.read_bytes() and b"PRIVATE_DEMO" not in served.path.read_bytes()
        change(slug, slot=slot, remove=True)
        assert not assets.attached(v.load(slug), name)
    change(slug, id=fid, name="D.")
    assert "<video" in assets.render(v.load(slug), {})
    checks = v.fidelity(v.load(slug))["structure"]
    assert checks["video_truthful"] and checks["proof_truthful"]


def test_json_original_is_not_overwritten_by_upload_metadata(demo):
    data = b'{"note":"DEMO"}'
    fid = add(demo[1], "brief.json", data)
    assert uploads.file_path(OWNER["username"], fid).read_bytes() == data
    assert uploads.load(OWNER["username"], fid)["name"] == "brief.json"


def test_build_never_treats_extracted_proof_as_consent(demo):
    m = _mk(ANS_A, proof_list=[dict(name="D.", outcome="Kept my own hours.")])
    assert m["copy"]["proof"] and not m["copy"]["proof_confirmed"]
    v.settings_(m["slug"], OWNER, {"proof_confirmed": "false"})
    assert not v.load(m["slug"])["copy"]["proof_confirmed"]


def test_chat_rejects_excess_batch_before_creating_conversation(monkeypatch):
    from tests.test_agent import A, client, _no_ai
    _no_ai(monkeypatch)
    c = client("student")
    before = c.get(A + "/threads").json()
    response = c.post(A + "/threads", json={"text": "DEMO files", "attachments": ["file"] * 7})
    assert response.status_code == 422 and "six" in response.text
    assert c.get(A + "/threads").json() == before


def test_ugc_analyzes_each_distinct_clip_once_without_launching(demo, monkeypatch, tmp_path):
    from operator_ai import agent_video, footage_ads, video_ads
    from tests.test_video_ads_chat import T

    monkeypatch.setattr(footage_ads, "renders_enabled", lambda: True)
    records = []
    monkeypatch.setattr(uploads, "file_path", lambda u, fid: None if fid == "gone" else tmp_path / fid)
    def create(user, att, path, **kwargs):
        assert kwargs["thread_id"] == demo[1]
        records.append(path.name)
        return {"id": att["id"]}
    monkeypatch.setattr(video_ads, "create", create)
    monkeypatch.setattr(video_ads, "analyse", lambda p, *a, **kw: dict(
        p, hooks=[dict(n=1, text=p["id"], s=1., reason="DEMO")], variants=[{}], words=10,
        speech_secs=12, kind="speech", warnings=[]))
    monkeypatch.setattr(video_ads, "public", lambda p: p)
    monkeypatch.setattr(footage_ads, "await_confirm", lambda u, p: dict(
        p, quote=dict(ads=1, per_ad=2, credits=2, charged=True)))
    monkeypatch.setattr(video_ads, "start_render", lambda *args: pytest.fail("unapproved render"))
    files = [dict(id=i, kind="recording", name=i+".mp4", ext="mp4") for i in ("a", "gone", "b", "a")]
    turn = T("Create UGC from these", demo[1], files)
    assert agent_video.wants_cut(turn)
    result = agent_video.t_video_ads(turn, "edit", {}, OWNER)
    assert records == ["a", "b"]
    assert result["status"] == "partial" and result["credits"] == 4
    assert [r["status"] for r in result["clips"]] == ["awaiting_confirm", "expired", "awaiting_confirm"]
    assert [r["pkg"]["id"] for r in turn.cards("video_ads")] == ["a", "b"]


def test_new_attachment_or_explicit_link_never_picks_old_footage(demo, monkeypatch):
    from operator_ai import agent_video
    from tests.test_video_ads_chat import T
    tid = demo[1]
    threads.add_message(tid, "user", "DEMO footage", meta={"attachments": [{"ext": "mp4", "id": "prior"}]})
    monkeypatch.setattr(uploads, "load", lambda user, fid: True)
    assert agent_video._video_att(T("edit the clip from earlier", tid), OWNER)["id"] == "prior"
    assert agent_video._video_att(T("edit this", tid, [{"ext": "png", "kind": "image"}]), OWNER) is None
    assert agent_video._video_att(T("cut this into ads https://media.example/raw.mp4", tid), OWNER) is None
