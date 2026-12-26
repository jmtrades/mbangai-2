import pytest

from operator_ai import own_math, scenario_math

FUNNEL = "If I spend £2k at £20 CPL, 25% book, 80% show, 20% close, offer price £4,500, what is my ROAS?"
LIVE = "Webinar: 100 signups, 40 live, 2 bought the £2k offer, 1 refunded. What is my show rate and net revenue?"


@pytest.mark.parametrize("ask, expected", [
    (LIVE, ("40%", "£4,000", "£2,000")),
    ("I had 80 people register and 20 turn up and nobody bought. why?", ("25%", "0%")),
    ("120 registrants, 36 attendees, 4 deals at £2k. What's my revenue after £500 refunds?", ("£8,000", "£7,500")),
    ("100 registrants, 40 booked calls and 30 attended. What is my show rate for booked calls?", ("75%", "30%")),
    ("100 signups, 0 deals at £2k. What's my revenue?", ("£0",)),
    ("0 deals at £2k. What's my revenue?", ("£0",)),
    ("100 signups, 4 deals at €4 000 each. What's my revenue after 0 refunds?", ("€16,000",)),
    (LIVE.replace("1 refunded", "$500 refunded"), ("exchange rate",)),
])
def test_actual(ask, expected):
    answer = own_math.answer(ask)
    for value in expected:
        assert value in answer, answer


@pytest.mark.parametrize("ask, expected", [
    (FUNNEL, ("£18,000", "9.0x")),
    (FUNNEL.replace("£20", "$20"), ("exchange rate",)),
    (FUNNEL + " Net revenue after 25% refunds?", ("£13,500", "£4,500")),
    (FUNNEL.replace("20% close", "0% close"), ("£0", "undefined")),
    (FUNNEL.replace("25% book", "0% book"), ("£0", "undefined")),
    ("My client spends £3,600 on ads at £18 CPL, 25% book a call, 60% show up, and 20% close at £4,500. Walk me through each step's exact count and total ROAS.", ("200", "50", "30", "6", "£27,000", "7.5x")),
])
def test_projection(ask, expected):
    answer = scenario_math.answer(ask)
    for value in expected:
        assert value in answer, answer


def test_missing_and_zero_denominators():
    assert "close rate" in scenario_math.answer(FUNNEL.replace("20% close,", ""))
    assert not own_math.compute({"booked": 0, "attendees": 0})
