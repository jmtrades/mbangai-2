"""B6: every rate comes from one pair the member gave, a rate they state is used as stated, and two possible bases get one question."""
import pytest

from operator_ai import bottleneck_scan as B, diagnostic as D, measured_funnel as M, turn_evidence
from tests.audit596_kit import client, model, turn


def answer(text, sources=(), earlier=()):
    data, origins = M.select(list(sources), text); d = B._public_diagnosis(D.analyse(data), data)
    return M.explain(dict(diagnosis=d, measurement_sources=origins, question=M.question(text), stated=M.said_rates(sources, text, earlier)))


@pytest.mark.parametrize("text,want", [
    ("22 of 35 showed and I closed 7", dict(booked=35, showed=22, closed=7)), ("22 out of 35 showed up", dict(booked=35, showed=22)), ("showed 22 of 35", dict(booked=35, showed=22)),
    ("booked 35, 22 of them showed, 7 closed", dict(booked=35, showed=22, closed=7)), ("7 of 22 closed", dict(showed=22, closed=7)), ("22/35 showed", dict(booked=35, showed=22)),
    ("22 of the 35 booked calls showed", dict(booked=35, showed=22)), ("35 booked, 22 of 35 showed, 7 of 22 closed", dict(booked=35, showed=22, closed=7)),
    ("I closed 7 of 22", dict(showed=22, closed=7)), ("100 booked, 40 showed, 2 closed", dict(booked=100, showed=40, closed=2))])
def test_a_count_is_out_of_the_number_it_was_given_with(text, want): assert M.from_message(text)["outbound"] == want


def test_another_number_in_the_message_is_never_the_base():
    data = M.from_message("249 leads, 22 of 35 showed")
    assert data["outbound"] == dict(booked=35, showed=22) and data["ads"] == dict(leads=249)
    said = answer("249 leads, 22 of 35 showed")
    assert "22/35" in said and "22/249" not in said and "62.8571%" in said


def test_two_bases_for_one_count_get_one_question():
    said = answer("249 booked, 22 of 35 showed, where am I leaking?")
    assert said.count("?") == 1 and "out of 35 or out of 249" in said and "62.9%" in said and M.from_message("249 booked, 22 of 35 showed") == {}


@pytest.mark.parametrize("text,want", [
    ("my close rate is 32%", dict(close_rate=32)), ("I have a 32% close rate", dict(close_rate=32)), ("close rate: 32 percent and show rate 60%", dict(close_rate=32, show_rate=60)),
    ("I want a 40% close rate", {}), ("is a 32% close rate good?", dict(close_rate=32)), ("the average close rate is 25%", {}), ("get my close rate from 20% to 40%", {}), ("a 12% discount", {}), ("my client has a 32% close rate", {})])
def test_a_stated_rate_is_read(text, want): assert M.stated_rates(text) == want


def test_a_stated_rate_is_used_as_stated():
    said = answer("my close rate is 32%, where am I leaking?")
    assert "close rate 32%" in said and "as you told me" in said and "Insufficient evidence" not in said and "at least 20" in said
    assert "close rate 32%" in answer("where am I leaking?", earlier=("my close rate is 32%",))
    assert "close rate 32%" in answer("where am I leaking?", sources=[B._src("profile", "used", {"close_rate": 0.32})])


def test_the_20_rule_still_limits_a_benchmark():
    said = answer("booked 10, showed 6")
    assert "6/10 = 60%" in said and "small sample" in said and "Check Booked" not in said


def test_a_stated_rate_that_disagrees_with_the_counts_gets_one_question():
    said = answer("booked 40, showed 30, closed 6. my close rate is 32%")
    assert "6 of 30 is 20%" in said and "Which one should I use?" in said and said.count("?") == 1
    assert "Which one" not in answer("booked 40, showed 22, closed 7. my close rate is 32%")


def ev(*said):
    e = turn_evidence.Evidence(1)
    for t in said: e.member_input(t, current=True)
    return e


def test_a_reply_cannot_pair_a_count_with_the_wrong_number():
    e = ev("I had 249 leads last month and 22 of 35 showed")
    out = e.check("Your show rate is the leak. 22 of 249 is 8.8%, which is very low. Fix the reminders first.")
    assert "249" not in out and "22 of 35, which is 62.9%" in out and "Fix the reminders first." in out


@pytest.mark.parametrize("reply", ["22 of 35 showed, so 62.9% of booked calls happened.", "Write 3 of 5 ads today.", "For example, 22 of 249 would be 8.8%."])
def test_a_right_pair_is_left_alone(reply):
    assert ev("I had 249 leads last month and 22 of 35 showed").check(reply).strip() == reply


@pytest.mark.parametrize("bought", ["7 bought", "7 signed up", "7 closed"])
def test_their_own_rates_shown_with_the_working_are_kept(bought):
    """Found by the release gate: the right answer was replaced with "I don't have verified figures for that"."""
    e = ev(f"I had 35 booked calls, 22 showed up and {bought}. What are my show rate and close rate?")
    right = "Your show rate is 63% (22 of 35) and your close rate is 32% (7 of 22)."
    assert e.check(right) == right
    for wrong in ("Your show rate is 80% (22 of 35).", "Your show rate is 63% (22 of 40).", "Your show rate is 63% (12 of 35)."): assert wrong not in ev("I had 35 booked calls, 22 showed up").check(wrong)


def test_their_own_rates_are_not_called_a_rule_of_thumb():
    from operator_ai.agents import coach
    ask = "I had 35 booked calls, 22 showed up and 7 bought. What are my show rate and close rate?"
    assert coach._not_their_sum(["63%", "32%"], ask) == []
    assert coach._not_their_sum(["63%", "20%", "£500"], ask) == ["20%", "£500"] and coach._not_their_sum(["63%"], "how do I sell more?") == ["63%"]


def test_in_chat_a_stated_rate_is_not_thrown_away(monkeypatch):
    o = client("student"); model(monkeypatch, reply="Ok.")
    _, m = turn(o, "my close rate is 32%, where am I leaking?")
    assert "32%" in m["text"] and "Insufficient evidence" not in m["text"], m["text"]
