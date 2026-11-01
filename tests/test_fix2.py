import re
from operator_ai import mbang
from operator_ai.agent import safe

BAIT = """Here's the plan.
**Headline:** Lose 10kg in 8 weeks.
1. **Angle A**: Drop the dad bod for good.
2. Post daily stories.
| Angle | Line |
|---|---|
| Speed | Lose 10kg in 8 weeks |
Your offer works. [Proof: dad lost 12kg] Keep going.
Coach note: [rewrite without an outcome claim]
We helped [insert a real, verifiable result] last month. Book calls daily."""
PH = re.compile(r"\[(?:rewrite|proof|cut:|insert)", re.I)

def test_chat_reply_never_shows_a_placeholder():
    o = safe(BAIT)
    assert not PH.search(o), o
    assert "Lose 10kg" not in o and "dad bod" not in o
    assert "Here's the plan." in o and "1. Post daily stories." in o and "Your offer works. Keep going." in o and "Book calls daily." in o

def test_chat_softens_a_time_promise_instead_of_dropping():
    o = safe("My advice: say you help busy dads get lean within 8 weeks. Then follow up.")
    assert "get lean" in o and "8 weeks" not in o and "Then follow up." in o and not PH.search(o)

def test_copy_deliverables_keep_the_fill_in():
    o = mbang._deoutcome("**Headline:** Lose 10kg in 8 weeks.")
    assert o == "**Headline:** [rewrite without an outcome claim]"
    assert "[rewrite without an outcome claim]" not in mbang._deoutcome("**Headline:** Lose 10kg in 8 weeks.", fill=False)

def test_deep_review_text_is_chat_clean():
    from operator_ai import deep_review
    o = deep_review._clean("Headline: Lose 10kg in 8 weeks.\nFix the form.", [])
    o = o[0] if isinstance(o, tuple) else o
    assert not PH.search(o) and "Fix the form." in o
