"""DEMO only. Exercise the sliding windows and a shared store outage without external calls."""

import asyncio
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pytest

from operator_ai import workspace_limits as limits
from tests.test_parity_v3 import client


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(limits, "_BUCKETS", OrderedDict())
    monkeypatch.delenv("OPERATOR_LIMITS_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("OPERATOR_LIMITS_REDIS_REST_TOKEN", raising=False)


def test_sliding_and_simultaneous_attempts():
    caps = {"DEMO tenant": 4, "DEMO member": 2}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: limits._local(caps, now=1), range(20)))
    assert results.count(0) == 2 and results.count(60) == 18
    assert limits._local(caps, now=60.1) == 1
    assert limits._local({"DEMO tenant": 4, "DEMO other": 2}, now=60.5) == 0
    assert limits._local(caps, now=61) == 0
    assert limits._local(caps, now=61.5) == 0
    assert limits._local(caps, now=121.5) == 0


def test_shared_decision_and_warm_local_outage(monkeypatch):
    import secrets

    monkeypatch.setenv("OPERATOR_LIMITS_REDIS_REST_URL", "https://demo.invalid")
    monkeypatch.setenv("OPERATOR_LIMITS_REDIS_REST_TOKEN", secrets.token_urlsafe(12))
    seen = []

    async def send(self, url, json, **kw):
        assert json[:3] == ["EVAL", limits._SCRIPT, 1]
        assert "DEMO" not in json[3]
        seen.append(1)
        if len(seen) > 1:
            raise limits.httpx.ConnectTimeout("DEMO offline")
        return limits.httpx.Response(
            200, request=limits.httpx.Request("POST", url), json={"result": 23}
        )

    monkeypatch.setattr(limits.httpx.AsyncClient, "post", send)
    caps = {limits._key("chat", "workspace", "DEMO tenant"): 2}
    assert asyncio.run(limits._take(caps)) == 23
    assert asyncio.run(limits._take(caps)) == 0
    assert 1 <= asyncio.run(limits._take(caps)) <= 60
    assert len(seen) == 2


def test_authenticated_guard_observes_all_three_dimensions(monkeypatch):
    c = client("owner")
    seen = []

    async def record(caps):
        seen.extend(key.split(":")[-2] for key in caps)
        return 19 if "member" in seen else 0

    monkeypatch.setattr(limits, "_take", record)
    r = c.post("/api/mbang/agent/threads", json={"text": "DEMO"})
    assert r.status_code == 429 and r.headers["Retry-After"] == "19"
    assert seen == ["ip", "workspace", "member"]
    assert c.get("/api/mbang/agent/threads").status_code == 200
    assert seen == ["ip", "workspace", "member"]


def test_chat_controls_have_their_own_bounded_window(monkeypatch):
    c = client("owner")
    seen = []

    async def record(caps):
        seen.extend(
            (key.split(":")[2], key.split(":")[3], cap) for key, cap in caps.items()
        )
        return 2 if len(caps) > 1 else 0

    monkeypatch.setattr(limits, "_take", record)
    for path, key, text, group in [
        ("/api/mbang/agent/threads", "text", "pause autopilot", "control"),
        ("/api/assistant/agent/threads", "text", "how do I pause autopilot?", "chat"),
        ("/api/mbang/ask", "text", "build a sales page", "ask"),
        ("/api/coach", "question", "Write an ad", "coach"),
    ]:
        seen.clear()
        assert c.post(path, json={key: text}).status_code == 429
        assert seen == [
            ("chat", "ip", 300),
            (group, "workspace", 240),
            (group, "member", 60),
        ]


def test_window_blocks_message_61_but_reserves_safety_controls(monkeypatch):
    import httpx
    from fastapi import FastAPI, Depends
    from operator_ai import auth

    monkeypatch.setattr(auth, "current", lambda *a: {"id": 1})
    probe = FastAPI(dependencies=[Depends(limits.guard)])
    endpoint = "/api/mbang/agent/threads"

    @probe.post(endpoint)
    async def accepted():
        return {"ok": True}

    async def burst():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=probe), base_url="http://demo.invalid"
        ) as c:
            for text in ("Build a landing page", "pause autopilot"):
                for _ in range(60):
                    assert (
                        await c.post(endpoint, json={"text": text})
                    ).status_code == 200
                limit = await c.post(endpoint, json={"text": text})
                assert (
                    limit.status_code == 429 and int(limit.headers["Retry-After"]) > 0
                )

    asyncio.run(burst())
