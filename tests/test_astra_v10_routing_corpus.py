import pytest

from operator_ai import agent, agent_research
from tests.opus_v8_kit import model_off, signed_up, tools_run, turn  # noqa: F401

INLINE = [
    "I don't want anything built, just tell me: should my landing page have a video?",
    "No need to build it, what would you put above the fold on a landing page?",
    "Make this shorter: 'We are absolutely delighted to be able to invite you to join our upcoming webinar.'",
    "I spend £50 a day on ads and get 3 leads a day. What's my CPL?",
    "If I spend £1,000 and get 50 leads, what's my cost per lead?",
    "Review this: 'We help coaches get clients.' What's weak about it?",
    "Can you check my maths: 12 calls, 3 closes, is that 25%?",
    "My team is out of ideas for hooks, help",
    "A prospect asked for a refund, what do I say?",
    "How do I top up my clients' motivation?",
    "Show me how to use credits in my offer as a bonus",
    "Is there anything pending on their side before I send the contract?",
    "Don't send anything. Just show me what a good no-show text looks like.",
    "Compare these two headlines: A) Get fit fast B) Drop a dress size in 6 weeks",
    "Give me just one subject line for my follow-up email",
    "Write one short Facebook ad primary text for my gym, under 50 words",
    "Write me a two line bio for Instagram",
    "Send me a summary of what we talked about",
    "my ads r dying cpl went frm 12 to 48 wt do i do",
    "Compare my two ads and say which is better",
    "Compare my two DEMO ads.",
    "Compare mes deux annonces.",
    "Who handles objections on sales calls?",
    "Give me 3 concrete ways to lift show-up rate on a high-ticket B2B webinar from 22% to 40%. No intro, just 3 numbered items, max 2 sentences each.",
    "Where should I focus to get more deals?",
    "Show me my usage of hooks in ads",
    "Make a case study template I can send to DEMO clients",
    "Write a board update for my investors",
    "I'm building a new offer for DEMO BrightSmile — £4,500 package.",
]


@pytest.mark.parametrize("ask", INLINE)
def test_no_side_effect_plan(ask, monkeypatch):
    model_off(monkeypatch)
    plan, _ = agent.plan(ask, None, {"username": "owner", "role": "owner"})
    assert plan["calls"] and all(c["tool"] in ("answer", "coach", "review") for c in plan["calls"]), plan


@pytest.mark.parametrize("ask", INLINE[19:22])
def test_no_research(ask, monkeypatch):
    monkeypatch.setattr(agent_research.RA, "enabled", lambda: True)
    assert agent_research.fast(ask, 1, {"username": "owner"}) is None


@pytest.mark.parametrize("i,want", [(3, "£16.67"), (4, "£20"), (6, "25%"), (18, "48"), (22, "objection")])
def test_in_chat(i, want, signed_up, monkeypatch):
    model_off(monkeypatch)
    _, msg = turn(signed_up, INLINE[i])
    assert want in msg["text"].lower()
    assert "When are they off" not in msg["text"] and "team directory" not in msg["text"]
    assert "build" not in tools_run(msg)


@pytest.mark.parametrize("kind", ["note", "preference", "reminder", "fact"])
def test_note_is_not_client(kind):
    from operator_ai.areas.clients import _entity_add
    assert _entity_add(f"Add a {kind} that DEMO Sarah prefers mornings") is None
