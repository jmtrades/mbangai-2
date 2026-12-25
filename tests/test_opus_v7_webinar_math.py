"""v7 item 2: a question that brings its own registrants, attendees, sales and price is a sum. It was answered with the stored pipeline."""
import pytest

from operator_ai import office_chat, webinar_math as W
from tests.audit596_kit import model, model_off, turn
from tests.opus_v7_kit import ROLES, who

LIVE = ("My client's webinar had 120 registrants and 36 attendees, and we closed 4 deals at £3,000 each. What is our show rate, close rate from attendees, "
        "and total revenue, and what should we fix first?")
CALLS = "I had 40 booked calls, 30 showed up and 6 bought. What are my show rate and close rate?"
DIAGNOSE = ("Find my bottleneck. 100 booked, 40 showed, 2 closed", "Find my bottleneck. 500 registrants, 100 attended, 2 closed",
            "We booked 40 calls, 24 showed up and closed 6. What should I fix first?")
READOUTS = ("Show my pipeline", "What's my revenue this month?", "Give me a summary of my pipeline", "What's in my pipeline?")


@pytest.mark.parametrize("on", (True, False))
@pytest.mark.parametrize("role", ROLES)
def test_the_live_message(monkeypatch, role, on):
    c = who(role); model(monkeypatch, "Fine.") if on else model_off(monkeypatch)
    _, m = turn(c, LIVE); text = m["text"]
    for bad in ("Your pipeline", "no deals tracked", "Stripe isn't connected"): assert bad not in text and bad not in str(m["meta"].get("events")), text
    for good in ("30%", "11.1%", "£12,000", "Fix first"): assert good in text, text


@pytest.mark.parametrize("text, want", [
    ("Our webinar had 200 registrants and 50 attendees and we closed 5 deals at $2,000 each. What's our show rate, close rate and total revenue?", ("25%", "10%", "$10,000")),
    ("We had 80 sign-ups, 20 attended and 2 bought at €1,500 each. What is our conversion rate and how much revenue did we make?", ("25%", "10%", "€3,000")),
    ("We had 120 registrants, 36 booked calls and closed 4 deals at £3,000 each. What's our close rate from booked calls and total revenue?", ("30%", "11.1%", "£12,000")),
    ("120 people registered, 36 showed up and four bought at £3k each. How many of them showed up as a percentage, and how much revenue is that?", ("30%", "11.1%", "£12,000")),
    ("Registrants: 1,200, attendees: 300, deals: 6, price: £500. What should we fix first?", ("25%", "2%", "£3,000")),
    ("36 of the 120 registrants attended and we closed 4 deals. What's our show rate and close rate?", ("30%", "11.1%")),
    ("We booked 40 calls, 24 showed up and we closed 6 clients at $1,000 each. What's our show rate and close rate?", ("60%", "25%", "$6,000"))])
def test_the_sums(text, want):
    out = W.answer(text)
    for w in want: assert w in out, out


@pytest.mark.parametrize("text", [
    "I want to close 4 deals at £3,000 each this month. What should I fix first?", "What if 40% of our 120 registrants showed up?",
    "Write a follow-up email for the 36 attendees of our webinar, 4 bought at £3,000 each. What should we fix?", "What is a good show rate for a webinar?",
    "How do I get more webinar attendees?", CALLS, *DIAGNOSE, *READOUTS])
def test_other_questions_are_left_alone(text): assert W.answer(text) == ""


@pytest.mark.parametrize("role", ROLES)
def test_a_right_answer_about_calls_goes_out_as_written(monkeypatch, role):
    said = "Your show rate is 75% (30 of 40) and your close rate is 20% (6 of 30)."
    c = who(role); model(monkeypatch, said, plan={"action": "reply", "reply": said, "answer": said, "text": said})
    _, m = turn(c, CALLS)
    assert said in m["text"] and "Your pipeline" not in str(m["meta"].get("events")), m["text"]


@pytest.mark.parametrize("role", ROLES)
def test_find_my_bottleneck_keeps_its_own_answer(monkeypatch, role):
    c = who(role); model_off(monkeypatch)
    _, m = turn(c, DIAGNOSE[0])
    assert "2/40" in m["text"] and "20%" in m["text"], m["text"]


def test_numbers_that_cannot_be_right_are_questioned():
    assert "don't line up" in W.answer("We had 36 registrants and 120 attendees. What is our show rate?")


@pytest.fixture
def opened(monkeypatch):
    monkeypatch.setattr(office_chat, "pipeline_turn", lambda turn, user: "pipeline")
    return lambda text: office_chat.route(None, text, {"username": "demo", "role": "owner"})


@pytest.mark.parametrize("text", READOUTS + ("please show my deals", "Can you show me our revenue?", "how's the pipeline looking"))
def test_the_readouts_still_open(opened, text): assert opened(text) == "pipeline"


@pytest.mark.parametrize("text", (LIVE, "What is a pipeline?", "Our show rate is 30% on 120 registrants, what revenue should 4 deals at £3k bring?",
                                  "What is the average revenue of a small dental clinic in Leeds?"))
def test_a_sum_never_opens_the_pipeline(opened, text): assert opened(text) is None
