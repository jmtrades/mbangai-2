"""Restart a member film from its on-disk journal. Only the media transport is a stand-in."""
import json
import shutil
import subprocess

import httpx
import pytest

from operator_ai import agent, ai_ledger, creative_jobs as jobs, credits, db, video_long
from operator_ai.live import net
from scripts.higgsfield_smoke import BRIEF
from tests.test_higgsfield_worker_delivery import member_studio as member_studio


@pytest.mark.parametrize("seconds", [60, 300])
def test_recovered_film_delivery(seconds, member_studio, tmp_path, monkeypatch):
    user, mid = member_studio
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://example.org")
    credits._v2_grant(70000, why="DEMO", eid="DEMO-film")
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=1080x1080:rate=8:duration=15", "-f", "lavfi", "-i",
                    "sine=frequency=300:sample_rate=48000:duration=15", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", "-preset", "ultrafast", "-threads", "2", "-c:a", "aac",
                    str(clip)], check=True, timeout=90)
    refs = []
    count = seconds // 15
    def reply(req):
        if req.method == "POST":
            body = json.loads(req.content)
            assert body["duration"] == 15 and body["multi_shots"] is False
            # Scene one is already on disk. No fresh text order is allowed.
            assert req.url.path.endswith("/image-to-video") and "aspect_ratio" not in body
            ref = body["image_url"].rsplit("/", 1)[-1]
            assert jobs.continuation(ref).is_file()
            refs.append(ref)
            return httpx.Response(200, json={"request_id":f"f{len(refs)}", "status":"queued"})
        if req.url.host == "example.org":
            return httpx.Response(200, content=clip.read_bytes())
        assert req.url.path.endswith(f"/f{len(refs)}/status")
        return httpx.Response(200, json={"request_id":f"f{len(refs)}", "status":"completed",
                                         "video":{"url":"https://example.org/v.mp4"}})

    net.set_transport(httpx.MockTransport(reply))
    try:
        with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
            params = dict(user=user["username"], pro=True, chat_card=True, seconds=seconds, ai=True)
            quote = jobs.start("video", "1:1", BRIEF, **params)
            assert quote["status"] == "needs_confirmation" and not refs
            cost = quote["credit_estimate"]
            order = jobs.start("video", "1:1", BRIEF, confirmed_credits=cost, **params)
            assert order["status"] == "queued"
            jid = order["id"]
            e = agent._late_event(mid, {"t":"card", "kind":"creative", "job":order})
            assert e and agent.saved_creative(mid, jid, user["username"])
            jobs._set(jid, card_mid=mid, card_at=e["at"], awaiting_card=False)
            jobs.C.FILES.mkdir(exist_ok=True)
            shutil.copyfile(clip, jobs.C.FILES / "first.mp4")
            jobs._checkpoint(jid, 0, state="completed", file="first.mp4", request_id="already_received")
            jobs._VIEW.update(k=None, d={})
            jobs.run(jid)
            jobs.run(jid)
            final = jobs.get(jid)
            assert final["status"] == "done" and len(refs) == len(set(refs)) == count - 1
            assert not any(jobs.continuation(v) for v in refs)
            journal = jobs._load()[jid]["shots"]
            assert journal[0]["request_id"] == "already_received" and len(journal) == count
            assert all(row["state"] == "completed" for row in journal)
            video, audio, duration = video_long.probe(jobs.C.FILES / final["file"])
            assert abs(duration - seconds) < .45 and video["width"] == video["height"] == 1080
            assert video["codec_name"] == "h264" and video["r_frame_rate"] == "30/1"
            assert audio["codec_name"] == "aac" and int(audio["sample_rate"]) == 48000
            assert agent.saved_creative(mid, jid, user["username"], final)
            assert any(c["id"] == jid and c["url"] == final["url"] and c["message_id"] == mid
                       for c in agent.library(user) if c["type"] == "creative")
            assert db.q("SELECT status,settled FROM credit_holds") == [{"status":"committed","settled":cost}]
    finally:
        net.set_transport(None)
