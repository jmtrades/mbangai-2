"""Check the plain English entry point and its stored quote, before any provider call."""
import json
from types import SimpleNamespace

import pytest

from operator_ai import agent, ai_ledger, creative_jobs as jobs, credits, db, paused_builds, usage
from operator_ai import higgsfield_registry as registry
from tests.test_higgsfield_worker_delivery import member_studio as member_studio, media_files as media_files


@pytest.mark.parametrize("text,seconds", [
    ("make a 10 second video ad", 10), ("make a 2 minute VSL", 120),
    ("animate this image", 5), ("make a 10 second video ad with sound", 10),
])
def test_chat_to_worker(text, seconds, member_studio, media_files, monkeypatch):
    user, mid = member_studio
    tid = db.q("SELECT thread_id FROM messages WHERE id=?", (mid,), one=True)["thread_id"]
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(usage, "turn_reserve_or_extend", lambda *args: (True, ""))
    monkeypatch.setattr(agent, "_creative_brief", lambda *args: ({"prompt":"A blue bowl turning on a studio table"}, None))
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://example.org")
    credits._v2_grant(25000, why="DEMO", eid="DEMO-chat")
    cards = []
    turn = SimpleNamespace(tid=tid, mid=mid, user_text=text, emit=cards.append, say=lambda *a:None,
                           step=lambda *a, **k:None)
    with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
        plan, _ = agent.plan(text, tid, user)
        call, = plan["calls"]
        assert call["tool"] == "creative" and call["kind"] == "video"
        if text.startswith("animate"):
            assert agent.t_creative(turn, "s", call, user)["status"] == "needs_reference"
            jobs.C.FILES.mkdir(exist_ok=True)
            (jobs.C.FILES / "pottery.png").write_bytes(media_files(None).read_bytes())
            jobs._set("ad-111", id="ad-111", user=user["username"], tenant="demo-studio", kind="image",
                      status="done", file="pottery.png", aspect="9:16", source="ai")
            assert agent._late_event(mid, {"t":"card", "kind":"creative", "job":jobs.get("ad-111")})
        result = agent.t_creative(turn, "s", call, user)
        assert result["status"] == "awaiting_confirm", result
        card, = cards
        assert card["action"] == "film_render" and not db.q("SELECT * FROM credit_holds")
        options = json.loads(paused_builds.get(card["id"])["answers"])["options"]
        assert options["seconds"] == seconds and options["aspect"] == "9:16"
        assert options["confirmed_credits"] == card["credits"] > 0
        job = jobs.start("video", user=user["username"], pro=True, chat_card=True, ai=True, **options)
        assert job["status"] == "queued"
        raw = jobs._load()[job["id"]]
        assert all(p in registry.ENTRIES for p in raw.get("studio_paths", []))
        if text.startswith("animate"):
            assert options["reference_jobs"] == ["ad-111"] and "permission" in card["what"]
            assert "animate" in registry.ENTRIES[raw["studio_paths"][0]]["capabilities"]
            assert raw["studio_inputs"]["image_url"].startswith("https://example.org/creative-frame/")
        elif seconds == 120:
            assert len(raw["shots"]) == 8 and sum(s["seconds"] for s in raw["shots"]) == 120
        elif "with sound" in text:
            assert raw["require_audio"] and raw["studio_paths"]
            assert all("native_audio" in registry.ENTRIES[p]["capabilities"] for p in raw["studio_paths"])
        else:
            assert raw["settings"]["duration"] == 10 and not raw.get("shots")
            path, = raw["studio_paths"]
            assert path == registry.MODES["video", "std"]
            body = registry.adapt(path, raw["brief"], {"duration":10,"aspect_ratio":raw["aspect"]})
            assert body["duration"] == 10 and body["sound"] == "off" and body["aspect_ratio"] == "9:16"
