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


# ---- NEW-58 (corrections 67849aa4): v4 B5 returned None for ANY ask containing "script", so "make a video ad from this script"
# stopped rendering. A script ask is one where the script is the thing to make; a render ask names a video / ad to make from a
# script that is supplied or referenced.
SCRIPT = "Hook (0-3 s): Still training like you're 25? Body (3-12 s): Three 20-minute sessions a week. Call to action (12-15 s): Tap to book."
RENDERS = ["Create a video ad using this script: " + SCRIPT, "Turn this script into a video ad", "make a 15s video ad, here is the script",
           "Render a video ad from this script", "Make a 15s video ad from this script"]


@pytest.mark.parametrize("text", RENDERS)
def test_NEW58_a_video_ad_from_a_supplied_script_is_a_render(text):
    from operator_ai import chat_quote
    threads.init()
    tid = threads.create(U, "QA TEST render from script")
    assert agent.creative_intent(text) == "video", text
    p = agent.plan(text, tid, U)
    plan = p[0] if isinstance(p, tuple) else p
    calls = (plan or {}).get("calls") or []
    assert [c.get("tool") for c in calls] == ["creative"] and calls[0].get("kind") == "video", (text, plan)
    assert chat_quote.asks_render(text), text   # the message's quote names the render


@pytest.mark.parametrize("text", ASKS + ["Rewrite this script for my video ad", "Tighten this script: " + SCRIPT, "Write the script for my video ad"])
def test_NEW58_making_or_editing_the_script_is_never_a_render(text):
    from operator_ai import chat_quote
    assert agent.creative_intent(text) is None, text
    assert not chat_quote.asks_render(text), text


def _run(monkeypatch, text):
    """One real agent.run_turn with the two tools recorded (CONTROLLED: no render, no AI). Returns (tools run, saved reply)."""
    from operator_ai import db
    threads.init()
    tid = threads.create(U, "QA TEST NEW-58 turn")
    threads.add_message(tid, "user", text)
    mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
    ran = []
    real_script = agent_methodlab.t_ad_script
    def fake_creative(turn, sid, c, user):   # the render tool: records the call, answers with its own render quote
        ran.append(("creative", c.get("kind")))
        return {"tool": "creative", "kind": c.get("kind"), "status": "needs_quote", "credits": 0, "message": "Making the video is a render: up to 150 credits."}
    def spy_script(turn, sid, c, user):
        ran.append(("ad_script", None)); return real_script(turn, sid, c, user)
    monkeypatch.setattr(agent_methodlab, "_profile", lambda user: {"offer": "QA TEST 12-week strength programme", "avatar": "busy dads over 40",
                                                                  "pain": "no time to train", "niche": "fitness"}, raising=False)
    agent._ensure_tools() if hasattr(agent, "_ensure_tools") else None
    agent_methodlab.register()
    monkeypatch.setitem(agent.TOOLS, "creative", fake_creative)
    monkeypatch.setitem(agent.TOOLS, "ad_script", spy_script)
    agent.run_turn(tid, mid, U, text)
    return ran, db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)["text"] or ""


@pytest.mark.parametrize("text", RENDERS[:3])
def test_NEW58_run_turn_renders_from_the_supplied_script(monkeypatch, text):
    ran, reply = _run(monkeypatch, text)
    assert ran == [("creative", "video")], (text, ran, reply[:300])
    assert "is a render" in reply, reply[:400]   # the render tool's own quote reached the member


def test_NEW58_run_turn_script_ask_writes_the_timed_script_and_promises_no_video(monkeypatch):
    ran, reply = _run(monkeypatch, ASKS[0])
    assert ran == [("ad_script", None)], (ran, reply[:300])
    beats = re.findall(r"\*\*(\d+)-(\d+)s · ([^:*]+):\*\*", reply)   # timed beats: hook, the body beats, call to action
    names = [b[2].strip().lower() for b in beats]
    assert names and names[0] == "hook" and names[-1] == "call to action" and len(names) >= 4, (names, reply[:600])   # hook / body / CTA
    assert beats[0][0] == "0" and beats[-1][1] == "30", beats   # timings run 0 s to 30 s
    assert not re.search(r"making the (?:ad )?video|render it|rendering|is a render", reply, re.I), reply[:600]
