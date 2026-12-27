"""Real HTTP reads, ownership and intent boundaries in isolated workspaces."""
import pytest
from operator_ai import member_context
from tests.opus_v8_kit import blob, client, model_off, signed_up, turn, who  # noqa: F401

API = "/api/mbang/agent"


@pytest.mark.parametrize("prompt", [
    "Can you build my audit landing page",
    "Make a page to sell my audit",
    "Put up a page for my free posture check",
])
def test_page_from_profile(who, monkeypatch, prompt):
    role, c = who
    model_off(monkeypatch)
    original = member_context.profile

    def filled(*args, **kwargs):
        return {**(original(*args, **kwargs) or {}), "business": "DEMO Studio",
                "offer": "DEMO posture check", "audience": "desk workers"}

    monkeypatch.setattr(member_context, "profile", filled)
    _, reply = turn(c, prompt)
    data = blob(reply).lower()
    assert "paste the link" not in data
    assert "start?" in data or "preview" in data, (role, reply["text"])
    assert "now live" not in reply["text"] and "now published" not in reply["text"]


def test_private_artifacts(signed_up, monkeypatch):
    model_off(monkeypatch)
    owner = client("owner")
    try:
        mark = "DEMO Orange Valley"
        tid, _ = turn(owner, "Remember: my client " + mark + " sells mugs.")
        upload = owner.post(API+"/uploads?name=DEMO.txt", content=mark.encode(), headers={"content-type": "text/plain"})
        assert upload.status_code == 200
        fid = upload.json()["id"]
        assert mark in owner.get(API+"/uploads/"+fid).text
        for path in [API+"/uploads/"+fid, "/api/owner/command", API+"/threads/"+str(tid),
                     API+"/memory/all", API+"/threads"]:
            result = signed_up.get(path)
            assert result.status_code in (200, 403, 404)
            assert mark not in result.text
            if path.startswith((API+"/uploads", "/api/owner")):
                assert result.status_code in (403, 404)
    finally:
        owner.__exit__(None, None, None)


def test_memory_update_and_forget(who, monkeypatch):
    _, c = who
    model_off(monkeypatch)
    for value in ("£12k", "£16k"):
        _, msg = turn(c, f"Remember: my DEMO test goal is to hit {value} a month by April for DEMO Peak Studio.")
        assert value in msg["text"]
        goals = [m for m in c.get(API+"/memory/all").json()["items"] if m["kind"] == "goal"]
        assert len(goals) == 1 and value in goals[0]["text"]
    _, current = turn(c, "What is my goal?")
    assert "£16k" in current["text"] and "£12k" not in current["text"]
    removed = c.delete(API+"/memory/"+str(goals[0]["id"]))
    assert removed.status_code == 200
    _, recalled = turn(c, "What is my goal?")
    assert "£16k" not in recalled["text"] and "£12k" not in recalled["text"]
