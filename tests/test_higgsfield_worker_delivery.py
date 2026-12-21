"""Exercise every priced route past validation, through file delivery and wallet settlement.

The only media is an FFmpeg test pattern. Every order has a fresh DEMO database.
No network or live account is used. The provider transport is the test double.
"""
import json
import socket
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest

from operator_ai import agent, ai_ledger, creative_jobs as jobs, credits, db, threads
from operator_ai.live import net
from scripts.higgsfield_smoke import BRIEF, registry, sample
from tests import _spend_fixture as fixture


@pytest.fixture(scope="module")
def media_files(tmp_path_factory):
    cache = tmp_path_factory.mktemp("demo-media")

    def pattern(seconds, high_res=False):
        size = "2160x3840" if high_res else "1080x1920"
        file = cache / (f"{size}-{seconds}.mp4" if seconds else "tiles.png")
        if not file.exists():
            inputs = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=8:duration={seconds or 1}"]
            outputs = ["-frames:v", "1"]
            if seconds:
                inputs += ["-f", "lavfi", "-i", f"sine=frequency=300:sample_rate=48000:duration={seconds}"]
                outputs = ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"]
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", *inputs, *outputs,
                            "-threads", "2", str(file)], check=True, timeout=90)
        return file

    return pattern


@pytest.mark.parametrize("path", list(registry.ENTRIES))
def test_paid_member_delivery_offline(path, media_files, tmp_path, monkeypatch):
    def no_socket(*args, **kwargs):
        pytest.fail("Network access in offline creative test")

    monkeypatch.setattr(socket.socket, "connect", no_socket)
    monkeypatch.setattr(socket, "create_connection", no_socket)
    fixture.setup(tmp_path, monkeypatch, activate=False)
    with TemporaryDirectory(dir=tmp_path) as directory, db.use(Path(directory) / "member.db"):
        root = Path(directory)
        db.init()
        threads.init()
        monkeypatch.setattr(jobs.C, "ROOT", root)
        monkeypatch.setattr(jobs.C, "FILES", root / "media")
        monkeypatch.setattr(jobs, "JOBS", root / "jobs.json")
        monkeypatch.setattr(jobs, "_tenant_id", lambda: "demo-studio")
        monkeypatch.setattr(jobs, "_SLEEP", lambda *_: None)
        monkeypatch.setattr(net, "_SLEEP", lambda *_: None)
        monkeypatch.setattr(jobs.M, "configured", lambda: True)
        monkeypatch.setattr(jobs.M, "_hdr", lambda *args, **kwargs: {})
        monkeypatch.setattr(credits, "_charged", lambda: True)
        monkeypatch.setattr(credits, "_v2", lambda: True)
        monkeypatch.setattr(credits, "_warn_if_low", lambda: None)
        monkeypatch.setattr(jobs, "_save_project", lambda *_: None)
        credits._v2_wallet()
        credits._v2_grant(7000, why="DEMO", eid="fictional-credits")
        user = {"username":"tester@example.org", "role":"owner"}
        tid = threads.create(user, "DEMO ceramics", source=agent.SOURCE)
        mid = threads.add_message(tid, "assistant", "DEMO")
        row = registry.ENTRIES[path]
        opts, expected, quote = sample(row)
        seconds = quote["units"] if row["kind"] == "video" else None
        file = media_files(seconds, "/4k/" in path)
        url = "https://example.org/" + file.name
        calls = []

        def reply(req):
            if str(req.url) == url:
                calls.append("download")
                return httpx.Response(200, content=file.read_bytes())
            if req.method == "POST":
                calls.append("submit")
                assert req.url.path == path
                paid = json.loads(req.content)
                assert paid.pop("prompt")
                assert paid == {k:v for k,v in expected.items() if k != "prompt"}
                return httpx.Response(200, json={"request_id":"demo001", "status":"queued"})
            assert req.url.path.endswith("/demo001/status")
            calls.append("poll")
            result = {"video":{"url":url}} if seconds else {"images":[{"url":url}]}
            return httpx.Response(200, json={"request_id":"demo001", "status":"completed", **result})

        net.set_transport(httpx.MockTransport(reply))
        try:
            with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
                inputs = {k:v for k,v in opts.items() if k.endswith(("_url","_urls")) or k == "sound"}
                options = dict(user=user["username"], pro=True, defer=True, seconds=seconds,
                               studio_inputs=inputs, studio_paths=[path])
                estimate = jobs.start(row["kind"], "9:16", BRIEF, **options)
                assert estimate["status"] == "needs_confirmation"
                assert estimate["credit_estimate"] == quote["credits"] and not calls
                assert not db.q("SELECT id FROM credit_holds")
                order = jobs.start(row["kind"], "9:16", BRIEF, confirmed_credits=quote["credits"], **options)
                assert order["status"] == "queued" and not calls
                jid = order["id"]
                event = agent._late_event(mid, {"t":"card","kind":"creative","job":order})
                assert event and agent.saved_creative(mid, jid, user["username"])
                jobs._set(jid, card_mid=mid, card_at=event["at"], awaiting_card=False, smoke=True)
                jobs.run(jid)
                jobs.run(jid)  # stale queue notification
                final = jobs.get(jid)
                assert calls == ["submit", "poll", "download"]
                assert final["status"] == "done" and (jobs.C.FILES / final["file"]).is_file()
                assert agent.saved_creative(mid, jid, user["username"], final)
                assert any(item["id"] == jid and item["url"] == final["url"] and item["message_id"] == mid
                           for item in agent.library(user) if item["type"] == "creative")
                assert db.q("SELECT status,settled FROM credit_holds") == [
                    {"status":"committed", "settled":quote["credits"]}]
        finally:
            net.set_transport(None)
