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


# ---- t984u ----
def test_dms_a_day_is_arithmetic_with_labelled_example_rates():
    a = cf.howmany_reply("how many dms do i need to send a day to get 40 members a month", PROF)
    assert a and "By when" not in a
    assert "examples only" in a and "20% of DMs get a reply" in a and "30% of replies" in a and "25% of calls close" in a
    assert "2,667 DMs a month" in a and "89 a day" in a


def test_dm_rates_the_member_gave_are_theirs():
    a = cf.howmany_reply("how many dms do i need to send a day to get 20 clients a month if 40% reply and 50% book and 25% of calls close", PROF)
    assert a and "(yours)" in a and "examples only" not in a
    assert "a 40% reply rate" in a and "a 50% booking rate" in a and "a 25% close rate" in a
    assert "400 DMs a month" in a   # 20 sales / .25 = 80 calls / .5 = 160 talks / .4 = 400


def test_dm_question_without_a_target_falls_through():
    assert cf.howmany_reply("how many dms can i send a day on instagram", PROF) is None


def test_goal_guard_replaces_an_invented_goal_with_the_profile_goal():
    f = {"units": 40.0, "unit": "members", "horizon": 30}
    assert cf.goal_guard("Your goal is 20k a month. At $3,000 per sale...", f, "how many calls") == "Your goal on file is 40 members a month. At $3,000 per sale..."
    assert cf.goal_guard("Your goal is 20k a month.", f, "my goal is 20k a month") == "Your goal is 20k a month."
    assert cf.goal_guard("Your goal is 20k a month.", {}, "") == "Your goal is 20k a month."


def test_a_conditional_question_without_a_question_mark_is_never_saved_as_a_goal():
    from operator_ai import member_memory as MM
    assert MM.extract("if 25% of my calls close how many calls do i need to book a month to hit my goal") == []
    assert MM.extract("My goal is 40 new members a month")[0][0] == "goal"


def test_what_is_my_goal_is_the_profile_goal():
    f = {"units": 40.0, "unit": "members", "horizon": 30}
    assert cf.goal_reply("what is my goal", f).startswith("Your goal on file is 40 members a month.")
    assert cf.goal_reply("what's my goal again?", f)
    assert cf.goal_reply("what is my goal", {}) is None
    assert cf.goal_reply("what is a good goal", f) is None
