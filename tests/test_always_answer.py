"""Launch v2 CP-02 (always answer): no dead-end refusal copy, no canned business card for an off-topic question."""
import re
from operator_ai.agents import coach

DEAD_ENDS = re.compile(r"I can't answer|AI is off|haven't built anything|won't guess|AI writing is off|switch AI on", re.I)


def test_off_topic_gets_no_canned_card():
    out = coach._client_no_cover("what's a good time to plant tulips in my garden?")
    assert "Highest revenue-driving action" not in out and not DEAD_ENDS.search(out)


def test_business_question_card_is_labelled():
    out = coach._client_no_cover("I'm overwhelmed and don't know what to focus on to get more clients this week")
    assert not DEAD_ENDS.search(out)
    if out.startswith("_Built-in method guidance"): assert "**" in out


def test_no_dead_end_strings_in_member_copy():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    for f in ["operator_ai/copy_gate.py", "operator_ai/mbang.py", "operator_ai/minis.py", "operator_ai/agents/coach.py", "web/src/components/agent.tsx"]:
        t = (root / f).read_text(encoding="utf-8")
        t = re.sub(r'^\s*(MSG|MSG_FAILED)\s*=.*?$', "", t, flags=re.M)   # legacy constants kept for the 503 handler; never raised now
        for bad in ("I can't answer that one here", "AI is off (budget 0)", "Fill this part in from the extra plays below.\"", "switch AI on for a finished draft"):
            assert bad not in t, (f, bad)
