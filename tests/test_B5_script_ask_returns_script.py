"""v4 B5 (26afd53e live, AG-30): "Write a 30-second video ad script for my offer." quoted 30, charged 12 and replied "On it. Writing the
brief and making the ad video now. ... Say 'make the video' and I'll render it." No script anywhere, and a video claim that wasn't true.
creative_intent saw "video ad" and sent it to the render pipeline; the timed script tool never matched the phrasing.

Now a script ask goes to the timed script writer: the reply IS the script (hook / body / call to action with timings), ~30 s when 30 s
was asked, no render, no "making the video" claim. An explicit render ask still renders. CONTROLLED: no network, no AI."""
import re

import pytest

from operator_ai import agent, agent_methodlab, threads

U = {"username": "qa-b5", "role": "client"}
ASKS = ["Write a 30-second video ad script for my offer.", "Write me a video ad script for my coaching offer",
        "Can you draft a 60 second ad script?", "I need a script for a video ad"]


@pytest.mark.parametrize("text", ASKS)
def test_B5_script_asks_plan_the_script_writer_not_a_render(text):
    threads.init()
    tid = threads.create(U, "QA TEST script ask")
    assert agent.creative_intent(text) is None, text
    p = agent.plan(text, tid, U)
    plan = p[0] if isinstance(p, tuple) else p
    tools = [c.get("tool") for c in (plan or {}).get("calls") or []]
    assert tools == ["ad_script"], (text, plan)


def test_B5_render_asks_still_render():
    for text in ("Make me a video ad for my offer", "Create an image ad for my webinar"):
        assert agent.creative_intent(text) in ("video", "image"), text


def test_B5_the_reply_is_a_timed_30_second_script(monkeypatch):
    threads.init()
    tid = threads.create(U, "QA TEST script reply")
    mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
    t = agent.Turn(tid, mid, U); t.user_text = "Write a 30-second video ad script for my offer."
    monkeypatch.setattr(agent_methodlab, "_profile", lambda user: {"offer": "QA TEST 12-week strength programme", "avatar": "busy dads over 40",
                                                                  "pain": "no time to train", "niche": "fitness"}, raising=False)
    out = agent_methodlab.t_ad_script(t, "s1", {}, U)
    assert out.get("tool") == "ad_script" and out.get("id"), out
    txt = t.text
    assert re.search(r"\bhook\b", txt, re.I) and re.search(r"call to action", txt, re.I), txt
    assert re.search(r"\b0\s*[-–]\s*\d+\s*s", txt) or re.search(r"\b0:0\d", txt), "no timings in the script: " + txt[:400]
    assert re.search(r"\b30\s*s|30 seconds", txt, re.I), "a 30-second ask gets a 30-second script: " + txt[:400]
    assert not re.search(r"making the (?:ad )?video|render it|rendering", txt, re.I), txt
