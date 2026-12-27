"""Item 7, live t=95 / t=96: a saved fact holds no instruction, a question about one client gets that client only, no internal text is shown."""
import pytest
from operator_ai import display_request, member_memory, memory_facts
from tests.opus_v8_kit import BANNED, blob, me, model_off, signed_up, turn, who, workspace  # noqa: F401

APEX = "Remember: my client DEMO Client Apex Roofers does £180k/mo and has a 42% show rate. Don't build anything yet, just confirm."
INTERNAL = ("result claim", "no credits used", "Gist: Draft", "Kursmaterialet")


@pytest.fixture(autouse=True)
def _quiet(monkeypatch): model_off(monkeypatch)


def _saved(c):
    return [r["text"] for r in c.get("/api/mbang/agent/memory/all").json()["items"]]


def test_only_the_fact_is_saved_and_only_that_client_is_recalled(who):
    role, c = who
    _, m = turn(c, APEX)
    rows = [t for t in _saved(c) if "Apex Roofers" in t and t.startswith("DEMO Client Apex")]
    assert rows and not any("build" in t.lower() or "confirm" in t.lower() for t in rows), (role, rows)
    assert "£180k/mo" in m["text"] and "42%" in m["text"], (role, m["text"])
    name = me(c)["username"]
    member_memory_rows = [('conversation', 'Chat "DEMO Swedish pricing" (01 Dec 2026, 2 messages from you): you asked "Hur prissätter jag?"; I answered: Kursmaterialet täcker inte exakt detta. Höj priset först.'),
                          ("coaching", 'Coaching (01 Dec 2026): you asked "how do I price". Gist: Draft · no credits used.')]
    with workspace(role):
        for i, (kind, text) in enumerate(member_memory_rows): member_memory.save(name, kind, text, "auto", key=f"t:{role}:{i}")
    _, m = turn(c, "What do you remember about DEMO Client Apex Roofers?"); t = blob(m)
    assert "£180k/mo" in m["text"] and "42%" in m["text"], (role, m["text"])
    assert "Swedish" not in t and "how do I price" not in t and not any(x in t for x in INTERNAL) and not BANNED.search(m["text"]), (role, t)
    listed = "\n".join(_saved(c))
    assert not any(x in listed for x in INTERNAL), (role, listed)


def test_a_line_with_nothing_but_an_instruction_saves_nothing(who):
    role, c = who
    before = _saved(c); _, m = turn(c, "Remember that. Don't build anything yet, just confirm.")
    assert "no fact in it to save" in m["text"], (role, m["text"])
    assert _saved(c) == before


def test_what_worked_still_works(who):
    role, c = who
    _, m = turn(c, "remember my close rate is 22%")
    assert "Got it" in m["text"] and "your close rate is 22%" in m["text"], (role, m["text"])
    _, m = turn(c, "what do you remember about me?")
    assert "22%" in blob(m), (role, m["text"])
    row = next(r for r in c.get("/api/mbang/agent/memory/all").json()["items"] if "22%" in r["text"])
    assert c.delete(f"/api/mbang/agent/memory/{row['id']}").status_code == 200 and not any("22%" in t for t in _saved(c))


@pytest.mark.parametrize("said,kept", [
    ("my price is £2k. Just confirm you saved it.", "my price is £2k."), ("my price is £2k, let me know it's saved. Thanks!", "my price is £2k."), ("I sell to dads. For now just tell me you got it.", "I sell to dads."),
    ("we open on 3 December. Only reply with ok", "we open on 3 December."), ("my niche is gyms. Don't do anything else.", "my niche is gyms."), ("don't send SMS to my leads", "don't send SMS to my leads"),
    ("don't use emojis", "don't use emojis"), ("I confirm every booking by text", "I confirm every booking by text"), ("don't send anything on Sundays", "don't send anything on Sundays")])
def test_what_is_an_instruction_and_what_is_a_rule(said, kept): assert memory_facts.cut(said)[0] == kept


def test_a_task_tacked_on_is_not_saved_and_not_forgotten(who):
    role, c = who
    _, m = turn(c, "Remember my webinar price is £50. Write me an ad for it.")
    assert "haven't started" in m["text"] and not any("Write me" in t for t in _saved(c)), (role, m["text"])


def test_labels_are_no_gist():
    for label in ("Draft · no credits used.", "Draft without AI · no credits used", "Built-in version · no credits used", "Written with AI", "Search-only answer"):
        assert display_request.gist(label) == "" and "Gist" not in display_request.coaching_note(f'Coaching (01 Dec 2026): you asked "x y z". Gist: {label}')
        assert display_request.gist(label + "\nRaise the price before you add more calls.") == "Raise the price before you add more calls."
    assert display_request.gist("Draft your offer around one painful problem this week.")


def test_no_internal_words_when_a_line_cannot_be_shown():
    assert member_memory.echo("I sell a plan guaranteed to earn you $10,000 a month") == "Saved."


def test_one_subject_lists_nothing_else(who):
    role, c = who
    turn(c, "remember my webinar date is 3 December"); turn(c, "remember my dog is called Biscuit")
    _, m = turn(c, "What did we talk about last time about my webinar?")
    assert "Biscuit" not in m["text"] and "I answered" not in m["text"], (role, m["text"])
