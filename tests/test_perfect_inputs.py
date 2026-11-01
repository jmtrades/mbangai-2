"""perfect-v1: a new chat with a wrong-typed body is a 4xx and leaves NO empty thread behind."""
from tests.test_parity_v3 import client, _no_ai

def test_new_thread_bad_types_4xx_no_empty_thread(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    n0 = len(c.get("/api/mbang/agent/threads").json()["items"])
    for body in ({"text": 123}, {"text": {"a": 1}}, {"text": ["x"]}, {"text": "hi", "attachments": "abc"}):
        r = c.post("/api/mbang/agent/threads", json=body)
        assert 400 <= r.status_code < 500, (body, r.status_code)
    assert len(c.get("/api/mbang/agent/threads").json()["items"]) == n0
    ok = c.post("/api/mbang/agent/threads", json={})          # the New chat button: empty body is fine
    assert ok.status_code == 200 and ok.json()["id"]
    tid = ok.json()["id"]
    assert 400 <= c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": 5}).status_code < 500

def test_webinar_ops_input_checked_and_ai_flag(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from operator_ai.app import _web_input
    assert _web_input({"title": " T ", "registrants": "140", "show_rate": "30", "length_min": 75}) == {"title": "T", "registrants": 140, "show_rate": 0.3, "length_min": 75}
    for bad in ({"registrants": "lots"}, {"title": 5}, {"show_rate": 7000}, {"days_left": True}, [1]):
        with pytest.raises(HTTPException) as e: _web_input(bad)
        assert e.value.status_code == 422
    _no_ai(monkeypatch); c = client("owner")
    assert c.post("/api/webinar", json={"text": 5, "registrants": "x"}).status_code == 422
    from operator_ai.agents import webinar_ops
    out = webinar_ops.run({"title": "DEMO t", "registrants": 10, "days_left": 2, "daily_registrations": 5, "show_rate": .3, "length_min": 60})
    assert out["ai"] is False and "template" in out["ai_note"] and out["pack"]["run_of_show"]
