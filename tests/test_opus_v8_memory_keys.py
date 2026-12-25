"""Item 14: a new value replaces the old one, client facts sit under the client, and two different facts both stay."""
import secrets

import pytest
from operator_ai import agent_memory, db, member_memory, memory_facts
from tests.opus_v8_kit import blob, cards, model_off, signed_up, turn, who  # noqa: F401


@pytest.fixture
def name():
    db.init() if hasattr(db, "init") else None
    return "v8-" + secrets.token_hex(4)


def _facts(n): return [x["fact"] for x in agent_memory.items(n)]


def test_three_close_rates_leave_one(name):
    for f in ("my close rate is 22%", "my close rate is now 31%", "actually my close rate is 28%"): agent_memory.add(name, f)
    live = member_memory.list_(name)
    assert len(live) == 1 and "28%" in live[0]["text"]
    said = " ".join([str(agent_memory.direct(name, "what's my close rate?")), agent_memory.context(name), agent_memory.block(name, "what is my close rate"), member_memory.recall_answer(name)])
    assert "28%" in said and "22%" not in said and "31%" not in said


def test_price_and_different_facts(name):
    agent_memory.add(name, "my price is £2k"); agent_memory.add(name, "my price is £3k")
    assert agent_memory.context(name) == "my price is £3k"
    agent_memory.add(name, "my close rate is 22%"); agent_memory.add(name, "my show rate is 40%"); agent_memory.add(name, "my webinar price is £50")
    assert len(_facts(name)) == 4 and "my price is £3k" in _facts(name)


def test_lines_saved_before_facts_had_keys(name):
    for f in ("my close rate is 22%", "my close rate is 31% and my show rate is 40%", "my client DEMO Ironclad Plumbing does £12k/mo and charges £2,000/mo. Just confirm you saved it"): member_memory.save(name, "fact", f, "remembered")
    assert "Ironclad" not in agent_memory.context(name)
    agent_memory.add(name, "my close rate is 28%")
    ctx = agent_memory.context(name); assert "28%" in ctx and "40%" in ctx and "22%" not in ctx and "31%" not in ctx, ctx
    agent_memory.add(name, "my client DEMO Ironclad Plumbing now does £28k/mo")
    c = memory_facts.find(name, "how is demo ironclad plumbing doing")
    assert c[1] == {"revenue": "£28k/mo", "offer": "£2,000/mo"} and not any("confirm" in t or "£12k" in t for t in _facts(name)), (c, _facts(name))


def test_auto_saved_and_asked_for_are_one_fact(name):
    kind, text, key = member_memory.extract("My closing rate is 22%.", name)[0]
    member_memory.save(name, kind, text, "auto", key=key); agent_memory.add(name, "my close rate is 28%")
    assert [x["text"] for x in member_memory.list_(name)] == ["my close rate is 28%"]


def test_deleting_and_forgetting_bring_nothing_back(name):
    agent_memory.add(name, "my close rate is 22%"); agent_memory.add(name, "my close rate is 28%")
    assert member_memory.delete(name, member_memory.list_(name)[0]["id"]) and _facts(name) == []
    for f in ("my show rate is 30%", "my show rate is now 45%"): member_memory.save(name, "fact", f, "remembered")
    agent_memory.forget(name, "45%"); assert _facts(name) == []


def test_a_clients_facts_reach_only_that_clients_work(name):
    agent_memory.add(name, "my client DEMO Ironclad Plumbing does £12k/mo and charges £2,000/mo"); agent_memory.add(name, "my niche is fitness coaching")
    assert "Ironclad" not in agent_memory.context(name) and "£12k" not in agent_memory.block(name, "write an ad for my fitness coaching offer, revenue and price included")
    assert "£12k/mo" in agent_memory.block(name, "write an email to my client DEMO Ironclad Plumbing")


def test_the_live_message(who):
    role, c = who
    _, m = turn(c, "Remember: my client DEMO Ironclad Plumbing does £12k/mo and charges £2,000/mo. Just confirm you saved it.")
    card = next(x for x in cards(m) if x.get("kind") == "memory")
    assert card["title"] == "DEMO Ironclad Plumbing" and "Revenue: £12k/mo" in card["items"] and "Offer: £2,000/mo" in card["items"], (role, card)
    rows = [r["text"] for r in c.get("/api/mbang/agent/memory/all").json()["items"] if r["kind"] == "fact"]
    assert any(t.startswith("DEMO Ironclad Plumbing: ") for t in rows) and not any("confirm" in t.lower() for t in rows), (role, rows)
    _, m = turn(c, "remember my close rate is 22%")
    assert not any("Ironclad" in str(x) for x in cards(m)), role
    _, m = turn(c, "what do you remember about me?")
    assert "22%" in m["text"] and "Clients you've told me about" in m["text"] and not any("Ironclad" in str(x.get("items")) for x in cards(m)), (role, m["text"])
