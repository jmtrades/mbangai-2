"""t983u: the four open chat items. Pure functions, no model."""
from operator_ai import coach_followup as cf

PROF = {"units": 40.0, "unit": "members", "horizon": 30, "close": None}


def test_calls_per_week_for_a_goal_in_the_message_is_arithmetic_with_labelled_examples():
    a = cf.howmany_reply("how many sales calls do i need a week to get 40 members a month", PROF)
    assert a and "By when" not in a
    assert "40 members a month" in a and "40 sales" in a
    assert "Examples only" in a and "replace them with your real number" in a
    assert "47 calls a week" in a and "38 calls a week" in a and "29 calls a week" in a   # 9.3 sales a week at 20%, 25%, 33% close


def test_own_close_rate_is_used_not_labelled():
    a = cf.howmany_reply("if 25% of my calls close how many calls do i need to book a month to hit my goal", PROF)
    assert a and "your 25% close rate" in a and "160 calls a month" in a and "Examples only" not in a
    assert "20k" not in a and "40 members a month" in a   # the profile goal, never another figure


def test_no_profile_goal_and_no_target_falls_through():
    assert cf.howmany_reply("how many calls do i need to book a month to hit my goal", {}) is None
    assert cf.howmany_reply("how many calls did i get last week", PROF) is None


def test_ads_question_is_advice_not_a_launch():
    a = cf.howmany_reply("how many clients can i get if i run ads at a 25% close rate", PROF)
    assert a and "Nothing was launched" in a and "25 new clients" in a and "budget" in a
    b = cf.howmany_reply("how many clients would i get if i run ads", PROF)
    assert b and "examples only" in b and "Nothing was launched" in b


def test_a_rate_the_member_gave_is_theirs_and_unlabelled_example_rates_never_invented():
    a = cf.howmany_reply("how many calls do i need a month to get 10 clients", PROF)
    assert "which I don't have" in a   # no close rate on file or given: examples only


def test_phantom_deliverable_is_rewritten():
    ans = "You need to finish the DM openers I gave you, send 10-20 a day."
    assert cf.no_phantom(ans, "Tell me which to build first: DM openers, a content plan, or an ad?") == "You need to build the DM openers, send 10-20 a day."
    real = "Here are your DM openers: 1. Hi..."
    assert cf.no_phantom(ans, real) == ans


def test_followup_instruction_forbids_inventing_what_was_given():
    q = cf.resolve("which one should i do first", "Outreach, content or ads?")
    assert "never say 'I gave you'" in q
