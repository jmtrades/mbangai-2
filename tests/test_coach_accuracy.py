"""Coach accuracy guards (1 Nov): content questions go to the coach, not a publish tool; numbered steps never skip."""
from operator_ai import agent_plus
from operator_ai.agents.coach import _renumber, CLIENT_BP_PROMPT, BP_PROMPT

def test_steps_renumbered_inline_and_lines():
    assert _renumber("Steps: 1. Add bonuses. 3. Test it. 4. Ask 5 dads.") == "Steps: 1. Add bonuses. 2. Test it. 3. Ask 5 dads."
    assert _renumber("1. a\n3. b\n4. c") == "1. a\n2. b\n3. c"
    assert _renumber("It costs 2. Then more.") == "It costs 2. Then more."

def test_content_question_is_advice_not_a_post():
    for q in ("What should I post on Instagram this week to get coaching leads?", "Give me content ideas for TikTok", "Which reels should I post this week?"):
        assert agent_plus.CONTENT_Q.search(q), q
    for q in ("post to instagram: hello https://x.com/a.jpg", "Post on Instagram that our class is back"):
        assert not agent_plus.CONTENT_Q.search(q), q

def test_prompts_demand_checked_maths_and_hedged_benchmarks():
    for p in (CLIENT_BP_PROMPT, BP_PROMPT):
        assert "must add up" in p and "rule of thumb" in p and "no gaps" in p
