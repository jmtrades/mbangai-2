"""Item 12, live t=107 / t=108: news and questions about a named client reach the memory, never the pipeline readout."""
import pytest
from operator_ai import memory_facts
from tests.opus_v8_kit import blob, model_off, signed_up, turn, who  # noqa: F401

M2 = "Update on DEMO Ironclad Plumbing: they just raised their offer to £3,500/mo and hit £28k/mo revenue. Please update what you know about them."
M3 = "What is DEMO Ironclad Plumbing's current monthly revenue and offer price?"


@pytest.fixture(autouse=True)
def _quiet(monkeypatch): model_off(monkeypatch)


def _no_pipeline(role, m):
    b = blob(m); assert "Your pipeline" not in b and "Stripe isn't connected" not in b and "no deals tracked" not in b, (role, b)


def test_the_live_messages(who):
    role, c = who
    _, m = turn(c, M3); _no_pipeline(role, m)
    assert "don't have anything saved for DEMO Ironclad Plumbing" in m["text"], (role, m["text"])
    turn(c, "Remember: my client DEMO Ironclad Plumbing does £12k/mo and charges £2,000/mo.")
    _, m = turn(c, M2); _no_pipeline(role, m)
    assert "Updated DEMO Ironclad Plumbing: offer £3,500/mo, revenue £28k/mo." in m["text"], (role, m["text"])
    _, m = turn(c, M3); _no_pipeline(role, m)
    assert "£3,500/mo" in m["text"] and "£28k/mo" in m["text"] and "£12k" not in blob(m) and "£2,000" not in blob(m), (role, m["text"])
    _, m = turn(c, "Has DEMO Ironclad Plumbing changed its offer?"); _no_pipeline(role, m)
    assert "£3,500/mo" in m["text"] and "£2,000" not in m["text"], (role, m["text"])
    _, m = turn(c, "what's demo ironclad plumbing's show rate?")
    assert "don't have the show rate" in m["text"], (role, m["text"])


def test_a_client_first_named_in_an_update(who):
    role, c = who
    _, m = turn(c, "Quick update: DEMO Client Northstar Dental now charges £1,800/mo"); _no_pipeline(role, m)
    assert "Updated DEMO Client Northstar Dental: offer £1,800/mo." in m["text"], (role, m["text"])
    _, m = turn(c, "What's DEMO Client Northstar Dental's current price?"); _no_pipeline(role, m)
    assert "£1,800/mo" in m["text"], (role, m["text"])
    assert not c.get("/api/mbang/agent/clients").json().get("clients"), role   # no client record is made without being asked


@pytest.mark.parametrize("ask", ["Show my pipeline", "What's my revenue this month?", "Give me a summary of my pipeline", "What's in my pipeline?"])
def test_the_pipeline_still_opens(who, ask):
    role, c = who
    _, m = turn(c, ask)
    if role != "student": assert "pipeline" in blob(m).lower(), (role, m["text"])   # a student login has no workspace numbers
    assert memory_facts.intent(ask) is None and not memory_facts.names_other(ask)


@pytest.mark.parametrize("ask", ["What is Tesla's revenue?", "Give me an update on Meta ads", "What do you know about SEO?", "How much does Meta charge for ads?", "What is a good close rate?", "What's the best offer price for a coach?",
                                 "Write an ad for my client DEMO Ironclad Plumbing at £3,500/mo", "Update my landing page price to £2k", "I had 400 visitors, 30% registered and 5 bought at £2,000. What's my revenue?"])
def test_other_questions_are_left_alone(ask): assert memory_facts.intent(ask) is None


@pytest.mark.parametrize("said,fields", [
    ("Update on DEMO Acme Gym: close rate went from 20% to 31%", {"close rate": "31%"}), ("DEMO Client Acme Gym just hit £50k/mo", {"revenue": "£50k/mo"}),
    ("News about DEMO Acme Gym: they now spend £2k/mo on ads and want to hit £60k/mo", {"ad spend": "£2k/mo", "goal": "£60k/mo"})])
def test_what_an_update_says(said, fields): assert memory_facts.intent(said).client.fields == fields


def test_the_members_own_update(who):
    role, c = who
    _, m = turn(c, "Update: my revenue is now £20k/mo"); _no_pipeline(role, m)
    assert "£20k/mo" in m["text"] and "Updated" in m["text"], (role, m["text"])
