"""DFY A2 / AG-16: an empty chat message created an empty thread (200, message_id null). Expected 400 and no thread. Creating a new chat
with no message at all ({} body, the New chat button and many tests) stays 200. CONTROLLED: no network, no AI."""
import pytest

from tests.test_api_exec import app, owner  # noqa: F401


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "   "}, {"text": "\n\t"}, {"text": "", "attachments": []}])
def test_AG16_empty_message_is_400_and_makes_no_thread(app, body):  # noqa: F811
    c, _t = owner(app)
    before = len(c.get("/api/mbang/agent/threads").json()["items"])
    r = c.post("/api/mbang/agent/threads", json=body)
    assert r.status_code == 400 and "message" in r.json()["detail"].lower(), (r.status_code, r.text[:200])
    assert len(c.get("/api/mbang/agent/threads").json()["items"]) == before


def test_AG16_new_chat_without_a_message_still_works(app):  # noqa: F811
    c, _t = owner(app)
    r = c.post("/api/mbang/agent/threads", json={})
    assert r.status_code == 200 and r.json()["id"], r.text[:200]
