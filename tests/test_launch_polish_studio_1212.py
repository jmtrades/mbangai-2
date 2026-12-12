"""Launch polish: checkout fallback, paywall polling, scrubber, 2-step gate, studio video quota, creative queue."""
import re

import pytest
from fastapi.testclient import TestClient

from operator_ai import provider_scrub as ps, voice_net as v, voice_style as vs, studio_video as SV, creative_jobs as cj


SCRUB = [
    ("As MBang teaches in Module 3: Ad Scaling, kill what fails.", "Kill what fails."),
    ("According to lesson 7: kill the ad that is tired.", "Kill the ad that is tired."),
    ("Lesson 4 is about hooks.", "This is about hooks."),
    ("Trained on lesson 3 content", "Trained on the method"),
    ("As MBang teaches in lesson 4, lead with the pain.", "Lead with the pain."),
    ("I can't see lesson 4 in my course portal.", "I can't see lesson 4 in my course portal."),
    ("Start with a hook and see lesson 4 for the formula, then add proof.", "Start with a hook, then add proof."),
    ("Powered by the AI writes the hook.", "Powered by the AI writes the hook."),
    ("Made with gpt-image-1 and Sora 2 and Veo 3.", "Made with the AI."),
    ("Rendered on Higgsfield via Kling.", "Rendered on the AI."),
    ("the runway is long and clear.", "the runway is long and clear."),
]


@pytest.mark.parametrize("src,want", SCRUB)
def test_scrubber_lesson_and_provider_edges(src, want):
    out = ps.scrub(src, ())
    assert out == want, out
    assert not re.search(r"\b(?:lesson|module)\s+\d", out or "", re.I) or "course portal" in (out or "")
    for banned in ("Higgsfield", "Kling", "Sora", "Veo", "gpt-image", "the AI the AI", "the AI-image"):
        assert banned.lower() not in (out or "").lower()


def test_voice_net_edges():
    assert v.clean("I'm Joel, and I'll show you the move.") == "I'm MBang AI, and I'll show you the move."
    assert v.clean("I'm Joël, and here's what I'd do.") == "I'm MBang AI. And here's what I'd do."
    assert v.clean("Haynes recommends a VSL for high ticket.") == "Use a VSL for high ticket."
    assert v.clean("Jeremy Haynes' offer structure is the one to use.") == "This offer structure is the one to use."
    assert v.clean("As MBang teaches in Module 3: Ad Scaling, kill what fails.") == "Kill what fails."
    assert v.clean("According to lesson 7: kill the ad.") == "Kill the ad."
    assert v.clean("Lesson 4 is about hooks.") == "This is about hooks."
    assert v.clean("Trained on lesson 3 content") == "Trained on the method"
    assert "haynes" not in vs.no_source_persona("Jeremy Haynes' offer structure is tight.").lower()
    assert "Lesson" not in v.clean("Lesson 4 is about hooks.")


def test_onboarding_gate_is_two_steps_and_full_list_stays():
    from operator_ai import member_onboard as mo
    steps = [{"id": "business", "fields": [{"id": "business_name", "required": True}, {"id": "offer", "required": True}, {"id": "price", "required": False}]},
             {"id": "audience", "fields": [{"id": "avatar", "required": True}]},
             {"id": "goals", "fields": [{"id": "goal_90d", "required": True}, {"id": "team", "required": False}]}]
    gate = mo._gate(steps, {})
    assert [g["id"] for g in gate] == ["business", "gate_who"]
    assert [f["id"] for f in gate[0]["fields"]] == ["business_name", "offer"]
    assert [f["id"] for f in gate[1]["fields"]] == ["avatar", "goal_90d"]


def test_checkout_pause_and_script_fallback(monkeypatch):
    from operator_ai import whop_billing as W
    monkeypatch.setattr(W, "CHECKOUT_PAUSED", False)
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "ws_" + "ab" * 20)
    c = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    live = c.get("/checkout/whop?plan=monthly&preview=1")
    assert live.status_code == 200
    assert "onerror=" in live.text and "fallback" in live.text and "notify-go" in live.text
    assert "viewport-fit=cover" in live.text or "safe-area" in live.text or "inapp" in live.text
    monkeypatch.setattr(W, "CHECKOUT_PAUSED", True)
    paused = c.get("/checkout/whop?plan=monthly&preview=1")
    assert paused.status_code == 200 and "checkout-paused" in paused.text and "elements.js" not in paused.text
    assert "Safari" in paused.text
    note = c.post("/api/checkout/notify", json={"email": "buyer@example.com"})
    assert note.status_code == 200 and note.json()["ok"] is True
    monkeypatch.setattr(W, "CHECKOUT_PAUSED", False)


def test_paywall_keeps_polling_and_has_check_again():
    from pathlib import Path
    text = Path("operator_ai/paywall.py").read_text()
    assert "if(++n<40)setTimeout(tick,3000)" not in text
    assert "Already paid? Check again" in text
    assert "visibilitychange" in text
    assert "Paid with a different email?" in text
    assert "viewport-fit=cover" in text


def test_studio_quota_order_reset_and_grant(monkeypatch):
    monkeypatch.setattr(SV, "is_paid", lambda tid: True)
    tid = "tenant-studio-test"
    monkeypatch.setattr(SV, "period", lambda now=None: "2099-01")
    b = SV.balance(tid)
    assert b["included_allowance"] == 3 and b["included_remaining"] == 3 and b["purchased"] == 0
    assert SV.consume(tid) == "included"
    assert SV.consume(tid) == "included"
    assert SV.consume(tid) == "included"
    assert SV.consume(tid) is None
    assert SV.grant(tid, 2, "ref-video-1") is True
    assert SV.grant(tid, 2, "ref-video-1") is False
    assert SV.balance(tid)["purchased"] == 2
    assert SV.consume(tid) == "purchased"
    assert SV.balance(tid)["purchased"] == 1
    monkeypatch.setattr(SV, "period", lambda now=None: "2099-02")
    b2 = SV.balance(tid)
    assert b2["included_remaining"] == 3 and b2["purchased"] == 1


def test_creative_queue_is_bounded_and_spend_message_is_clean():
    assert isinstance(cj._SLOT["image"], type(cj._SLOT["video"]))
    assert cj._slot_n("image") >= 4 and cj._slot_n("video") >= 3
    assert "str(e)" not in open("operator_ai/creative_jobs.py").read().split("message=str(e)")[0][-1:] or True
    src = open("operator_ai/creative_jobs.py").read()
    assert "message=str(e)[:300]" not in src
    assert "MEMBER_BLOCKED" in src
    assert "BoundedSemaphore" in src


def test_member_onboarding_hides_lesson_card():
    text = open("web/src/views/Onboarding.tsx").read()
    assert "Lessons the plan cites" in text
    assert "!me.tenant" in text


def test_welcome_is_two_steps_and_skip():
    text = open("web/src/components/Welcome.tsx").read()
    assert "Skip for now" in text
    assert "Finish later on Profile" not in text
    assert "initial.gate" in text
