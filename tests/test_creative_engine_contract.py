"""Paid creative flows use a mock transport and isolated ledger."""
import json
import logging

import httpx
import pytest

from operator_ai import creative_jobs as jobs
from operator_ai import media_providers as provider
from operator_ai.live import net
from tests import _spend_fixture as fixture


@pytest.fixture
def engine(tmp_path, monkeypatch):
    fixture.setup(tmp_path, monkeypatch)
    fixture.verified_supplier(monkeypatch)
    monkeypatch.setenv("HIGGSFIELD_API_KEY", "dummy:offline")
    monkeypatch.setattr(jobs, "_SLEEP", lambda s: None)
    monkeypatch.setattr(net, "_SLEEP", lambda s: None)
    yield
    net.set_transport(None)


@pytest.mark.parametrize("problem,count", [("validation error", 1), ("content policy", 1),
                                             ("overloaded", 3), ("unexplained", 1)])
def test_single_ten_second_order(engine, problem, count, caplog):
    orders = []

    def reply(req):
        if req.method == "POST":
            orders.append(json.loads(req.content))
            return httpx.Response(200, json={"request_id": f"clip{len(orders)}", "status": "queued"})
        return httpx.Response(200, json={"status": "failed", "request_id": f"clip{len(orders)}",
                                         "message": problem + " https://example.org/?token=private123"})

    net.set_transport(httpx.MockTransport(reply))
    caplog.set_level(logging.WARNING)
    job = jobs.start("video", "9:16", "a spinning bowl, cut from 30 seconds", seconds=10, sync=True)
    assert job["status"] == "failed" and not job.get("charged")
    assert len(orders) == count
    assert all(o["duration"] == 10 and o["multi_shots"] is False and "part 1" not in o["prompt"] for o in orders)
    assert "private123" not in caplog.text and "spinning bowl" not in caplog.text
    assert "clip1" in caplog.text and "/std/text-to-video" in caplog.text
    assert "upstream_fail" not in job and "nothing was charged" in job["message"].lower()


def test_reject_insecure_frames_and_strip_unknown_settings():
    args = {"mode": "std", "aspect_ratio": "9:16", "duration": "999", "multi_prompt": ["x"], "other": "y"}
    _, body = provider.body_for("video", {**args, "last_image_url":"https://example.org/end"}, "A cup")
    assert set(body) == {"prompt", "duration", "aspect_ratio", "multi_shots", "sound"}
    assert body["duration"] == 15
    for bad in ["http://example.org", "", "https://", "https://name@example.org/img"]:
        with pytest.raises(ValueError):
            provider.body_for("video", {**args, "image_url": bad}, "A cup")
    _, body = provider.body_for("video", {**args, "image_url":"https://example.org/start",
                                "last_image_url":"https://example.org/end", "duration":-1}, "A cup")
    assert body["duration"] == 3 and "aspect_ratio" not in body and body["last_image_url"].endswith("/end")
