"""Opus master fix v5, P0-2: a pasted DM is answered, never turned into a video render. Offline: no model."""
import json

import pytest
from operator_ai import agent, creative_requests, dm_reply, film_story, llm, member_facts
from tests.test_chat_media_edits import chat, post  # noqa: F401

LIVE = "I got this IG DM from a warm prospect: 'Saw your reel on scaling agencies...' Review it and write a reply"
DMS = [LIVE,
       "Review this IG DM from a prospect: 'Saw your reel on scaling agencies' and tell me what to reply",
       "Review this DM a lead sent me and write a reply: Loved your reel on hiring, how do you find setters?",
       "what should I reply to this: 'loved your video ad'",
       "What should I reply to this: \u201cIt's brilliant, can you make me a video like that?\u201d",
       "critique my setter's reply to 'saw your reel'",
       "A prospect just messaged me \"make a video ad for my gym, how much?\" What should I say?"]
MAKES = ["make me a reel", "make a video ad for my offer", "generate a video ad for my coaching offer", "Create a 15 second reel about my offer"]


def _tools(plan):
    if isinstance(plan, tuple): plan = plan[0]
    return [c.get("tool") for c in (plan or {}).get("calls", [])]


@pytest.mark.parametrize("msg", DMS)
def test_a_pasted_message_never_picks_the_creative_tool(msg):
    assert "creative" not in _tools(agent.direct_action(msg))
    assert "creative" not in _tools(agent.plan_rules(msg, None, False))
    assert agent.creative_intent(msg) is None
    assert creative_requests.request(msg) is None and not film_story.intent(msg)
    assert dm_reply.wants(msg)


@pytest.mark.parametrize("msg", MAKES)
def test_the_members_own_order_still_makes_a_video(msg):
    plan = agent.direct_action(msg)
    assert _tools(plan) == ["creative"] and plan["calls"][0]["kind"] == "video"
    assert not dm_reply.wants(msg)


@pytest.mark.parametrize("msg", ["review my reel", "review my video ad", "check my video ad"])
def test_looking_at_a_video_is_not_an_order_for_one(msg):
    assert "creative" not in _tools(agent.direct_action(msg))


@pytest.mark.parametrize("msg", ["review my DM script", "How do I handle 'I need to think about it' on a sales call?", "Write 3 cold DMs for gym owners",
                                 "Make a reel from this script: 'Most agencies stall at 10 clients. Here is why.'",
                                 "Write a follow-up email to a lead who said 'send me the price'", "Critique this email: 'Hi there, quick one'"])
def test_other_work_keeps_its_own_route(msg):
    assert not dm_reply.wants(msg)


def test_only_the_pasted_words_are_taken_out():
    own, spans = dm_reply.split("I'm stuck. It's from a lead: 'Saw your reel, what's it cost?' What do I say?")
    assert spans == ["Saw your reel, what's it cost?"]
    assert own.startswith("I'm stuck. It's from a lead:") and "reel" not in own


@pytest.mark.parametrize("msg", DMS)
def test_live_dm_gets_a_critique_and_a_reply(chat, monkeypatch, msg):
    made = []
    monkeypatch.setitem(agent.TOOLS, "creative", lambda *a, **k: made.append(a) or "")
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    text = _reply(post(chat, msg, []))
    assert made == []
    assert "to send:**" in text and "\n> " in text and "Nothing has been sent." in text
    low = text.lower()
    assert "making the video" not in low and "credits" not in low and "listen." not in low


def test_the_writer_reply_is_used_and_a_bad_draft_is_not(chat, monkeypatch):
    from operator_ai import member_method
    monkeypatch.setattr(llm, "available", lambda *a, **k: True)
    seen = []
    def write(notes, system, user, **k):
        seen.append(json.loads(user))
        return ({"read": "They saw your reel and reached out first.", "reply": "Glad it landed. Are you running an agency yourself?", "next": "Ask about team size."}, "m")
    monkeypatch.setattr(member_method, "writer_chat", write)
    text = _reply(post(chat, LIVE, []))
    assert "Are you running an agency yourself?" in text
    assert seen[0]["pasted_message"].startswith("Saw your reel")
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: ({"read": "ok", "reply": "Hi [name], here's https://x.y"}, "m"))
    text = _reply(post(chat, LIVE, []))
    assert "[name]" not in text and "https://" not in text and "**Reply to send:**" in text


@pytest.mark.parametrize("text,want", [("Listen.", ""), ("Your reply is ready.\n\nListen.", "Your reply is ready."), ("Send it today. **Listen up.**", "Send it today."),
                                       ("Listen. Send it today.", "Listen. Send it today."), ("Ask them to listen.", "Ask them to listen.")])
def test_no_reply_is_or_ends_on_a_bare_interjection(text, want):
    assert member_facts.no_bare_interjection(text) == want



def _reply(r):
    return r[1]["text"]
