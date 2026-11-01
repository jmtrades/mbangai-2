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
