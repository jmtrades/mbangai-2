"""B8: a member with nothing set up was told "15% reply, 5 calls a week, 40% show, 25% close" as if those were their numbers."""
import pytest

from operator_ai import db, example_numbers as X, member_memory, turn_evidence
from tests.audit596_kit import client, me, model, turn

ASK = "I'm new here and I have nothing set up yet. What should I focus on?"


def check(reply, *said):
    e = turn_evidence.Evidence(1)
    for t in said[:-1]: e.member_input(t)
    e.member_input(said[-1] if said else ASK, current=True)
    return e.check(reply)


@pytest.mark.parametrize("reply", [
    "Right now: 15% of DMs reply, you take 5 calls a week, 40% show and 25% close.",
    "Baseline: 5 calls a week, 40% show, 25% close. That gives you 2 sales a month.",
    "**Your baseline:** 5 calls a week, 40% show, 25% close.",
    "Currently: 40% show rate, 25% close rate.",
    "Where you are now:\n- Reply rate: 15%\n- Calls booked: 5 a week\n- Show rate: 40%\n- Close rate: 25%\nStart with more messages.",
    "- Reply rate: 15%\n- Show rate: 40%\n- Close rate: 25%\nStart with more messages.",
    "| Metric | Now | Target |\n|---|---|---|\n| Show rate | 40% | 70% |\n| Close rate | 25% | 35% |"])
def test_made_up_baselines_are_labelled_as_examples(reply):
    out = check(reply)
    assert "xample" in out and "baseline:" not in out.lower() and "right now:" not in out.lower() and "| Now |" not in out, out
    for line in out.splitlines():
        if line.startswith("- ") and "%" in line: assert line.startswith("- Example "), out


@pytest.mark.parametrize("reply", ["Your baseline is a 15% reply rate, 5 calls a week, a 40% show rate and a 25% close rate. Start with more messages.",
                                   "You're at a 40% show rate and a 25% close rate. Start with more messages."])
def test_stated_as_fact_it_goes_and_the_real_number_is_asked_for(reply):
    out = check(reply); assert "40%" not in out and "Start with more messages." in out and "real numbers" in out, out


THEIRS = "15% of my DMs reply, I take 5 calls a week, 40% show and I close 25%."
FINE = ["Right now: 15% of DMs reply, you take 5 calls a week, 40% show and 25% close.", "- Reply rate: 15%\n- Show rate: 40%\n- Close rate: 25%",
        "| Metric | Now | Target |\n|---|---|---|\n| Show rate | 40% | 70% |"]


@pytest.mark.parametrize("reply", FINE)
def test_the_members_own_numbers_stay_as_they_are(reply): assert check(reply, THEIRS) == reply


@pytest.mark.parametrize("reply", [
    "Targets to aim for:\n- Reply rate: 15%\n- Show rate: 60%\n- Close rate: 25%", "A good baseline: 60% show and 20% close.", "Aim for 5 calls a week and a 25% close rate.",
    "Right now: send 20 messages and book 5 calls.", "Example assumptions (replace them with yours): 15% reply, 5 calls a week, 40% show, 25% close.",
    "| Day | Now | Later |\n|---|---|---|\n| Monday | Write the offer | Post it |", "- Hook: 3 seconds\n- Story: 40 seconds\n- Offer: 20 seconds", "Today: send 20 DMs."])
def test_targets_advice_and_labelled_examples_are_left_alone(reply): assert check(reply) == reply


def test_a_number_given_for_one_thing_does_not_back_another():
    out = check("- Show rate: 25%\n- Close rate: 40%", THEIRS); assert "Show rate: 25%" not in out and "Close rate: 40%" not in out, out


def test_shadow_and_off_change_nothing(monkeypatch):
    for mode in ("shadow", "off"): monkeypatch.setenv("OPERATOR_TURN_LEDGER", mode); assert check(FINE[0]) == FINE[0]


def test_an_example_is_never_saved_or_reused_as_their_number(monkeypatch):
    o = client("student"); who = me(o)["username"]
    model(monkeypatch, reply="Right now: 15% of DMs reply, 40% show and 25% close. Start with more messages.")
    tid, m = turn(o, ASK); assert "Example numbers to replace with yours" in m["text"], m["text"]
    turn(o, "ok thanks, that makes sense to me", tid)
    with db.use(db.DB): saved = " ".join(r["text"] for r in member_memory.list_(who, limit=400))
    assert "40%" not in saved and "25%" not in saved, saved
    model(monkeypatch, reply="You have a 40% show rate and a 25% close rate. Send more messages first.")
    for thread in (tid, None):
        _, m = turn(o, "what should I work on first this week?", thread); assert "40%" not in m["text"] and "25%" not in m["text"], m["text"]


def test_a_recap_keeps_what_they_did_say():
    assert "40%" in member_memory._their_figures("You said 40% show. Work on reminders.", ["40% of people show"])
    assert member_memory._their_figures("At 40% show you need 28 calls. Work on reminders.", ["help me"]) == "Work on reminders."


def test_nothing_to_label_is_the_same_object(): t = "No numbers here."; assert X.label(t, lambda n: False) is t
