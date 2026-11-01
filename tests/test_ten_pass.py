"""10/10 pass regressions: advice questions answer instead of running tools; member guidance guard is not over-strict."""
from operator_ai import agent_web as W
from operator_ai.agents import coach

OWNER = {"role": "owner", "username": "o"}

def test_advice_questions_do_not_run_tools():
    for t in ["What should I post on Instagram this week to get coaching leads?", "How do I recruit sales people?",
              "Which questions should I ask when hiring a setter?", "Any tips for finding leads on TikTok?"]:
        assert W.fast(t, 1, OWNER) is None, t

def test_imperatives_still_run_tools():
    assert W.fast("Find 5 fitness coach prospects on Instagram who coach busy dads.", 1, OWNER)[0]["calls"][0]["tool"] == "prospect_find"
    assert W.fast("Can you find me 10 leads on Instagram?", 1, OWNER)[0]["calls"][0]["tool"] == "prospect_find"
    assert W.fast("Write a job description for hiring an appointment setter.", 1, OWNER)[0]["calls"][0]["tool"] == "hire"

def test_member_guard_allows_plain_programme_word_but_blocks_attribution():
    assert not coach._CLIENT_BP_BAD.search("Price your 12 week programme on the outcome, not the hours.")
    for bad in ["The course says to charge more.", "MBang teaches this", "the lessons cover it", "my programme got 40 clients"]:
        assert coach._CLIENT_BP_BAD.search(bad), bad
