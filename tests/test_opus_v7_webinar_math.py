"""Item 2 (and 13): a sum on the member's own counts is worked out. It is never answered with the stored pipeline, and a person for the
team directory is never added as a client."""
import pytest
from operator_ai import office_chat, own_math
from operator_ai.areas import clients
from tests.opus_v8_kit import blob, cards, model, model_off, signed_up, tools_run, turn, who  # noqa: F401

LIVE = ("My client's webinar had 120 registrants and 36 attendees, and we closed 4 deals at £3,000 each. What is our show rate, "
        "close rate from attendees, and total revenue, and what should we fix first?")
READOUTS = ("Show my pipeline", "What's my revenue this month?", "Give me a summary of my pipeline", "What's in my pipeline?")


def no_pipeline(m):
    t = blob(m)
    assert "Your pipeline" not in t and "no deals tracked" not in t and "Stripe isn't connected" not in t, t[:600]


@pytest.mark.parametrize("on", [True, False], ids=["model", "no model"])
def test_the_live_webinar_question(who, monkeypatch, on):
    role, c = who
    if on: model(monkeypatch, chat=lambda s, u, js: {"covered": "yes", "answer": "Your show rate is low. Fix the reminders first.", "gap_examples": []} if js else "Fix the reminders first.")
    else: model_off(monkeypatch)
    _, m = turn(c, LIVE)
    no_pipeline(m)
    assert "30%" in m["text"] and ("11.1%" in m["text"] or "11.11%" in m["text"]) and "£12,000" in m["text"], (role, m["text"])


@pytest.mark.parametrize("ask,want", [
    ("Our webinar had 200 registrants and 50 attendees and we closed 5 deals at $2,000 each. What's the show rate, close rate and total revenue?", ("25%", "10%", "$10,000")),
    ("We had 80 registrants, 40 attendees, and closed 2 deals at €1,500 each. What is our show rate and total revenue?", ("50%", "€3,000")),
    ("We had 40 booked calls and 30 showed up, and we closed 6 deals at £1,000 each. What's our show rate, close rate and total revenue?", ("75%", "20%", "£6,000"))])
def test_other_currencies_and_counts(signed_up, monkeypatch, ask, want):
    model_off(monkeypatch)
    _, m = turn(signed_up, ask)
    no_pipeline(m)
    for x in want: assert x in m["text"], (x, m["text"])


@pytest.mark.parametrize("ask", READOUTS)
def test_the_readouts_still_open(who, monkeypatch, ask):
    role, c = who
    model_off(monkeypatch)
    _, m = turn(c, ask)
    assert not own_math.asks(ask)
    if role == "student": assert "Your pipeline" not in blob(m)   # the workspace's numbers are never a student login's
    else: assert "Your pipeline" in blob(m), (role, m["text"])


def test_what_is_a_pipeline_is_a_general_question(monkeypatch):
    assert office_chat._general_q("What is a pipeline?")


def test_a_person_for_the_team_directory_is_not_a_client(who, monkeypatch):
    role, c = who
    model_off(monkeypatch)
    for t in ("Add DEMO Person to my team directory", "Add DEMO Person to the calendar"):
        assert clients.parse(t, {"username": "demo", "role": "owner"})[0] != "client_add", t
    _, m = turn(c, "Add DEMO Person to my team directory")
    assert "client_add" not in tools_run(m) and not [x for x in cards(m) if "client" in str(x.get("kind"))], (role, m["text"])


def test_a_named_demo_client_is_still_added():
    got = clients.parse("Add new DEMO Northstar Mindset Coaching fictional demo no website", {"username": "demo", "role": "owner"})
    assert "client_add" in str(got) and "Northstar Mindset Coaching" in str(got)


RATES = "I had 35 booked calls, 22 showed up and 7 bought. What are my show rate and close rate?"


@pytest.mark.parametrize("said,kept", [("Your show rate is 63% (22 of 35) and your close rate is 32% (7 of 22).", True), ("Your show rate is 62.9% and your close rate is 31.8%.", True),
                                       ("Your show rate is 45% and your close rate is 32%.", False), ("Both rates look healthy. Keep going.", False)])
def test_a_written_answer_is_held_to_the_sum(who, monkeypatch, said, kept):
    """Only rates asked for: a right answer stays as written, a wrong or missing rate is replaced by the worked one."""
    model(monkeypatch, said, chat=lambda s, u, js: ({"covered": "yes", "answer": said, "gap_examples": []} if '"answer"' in s else None) if js else said)
    _, m = turn(who[1], RATES)
    no_pipeline(m)
    assert (said in m["text"]) is kept, m["text"]
    if not kept: assert "62.9%" in m["text"] and "31.8%" in m["text"] and "45%" not in m["text"], m["text"]


def test_the_check_reads_only_sums_on_their_own_counts():
    assert own_math.checked("Aim for a 40% show rate.", "What is a good show rate?") == "Aim for a 40% show rate."
    assert own_math.checked("", RATES) == ""
