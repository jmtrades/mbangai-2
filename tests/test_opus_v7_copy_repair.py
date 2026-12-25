"""v7 item 6: a claim cut out of the middle of a sentence left a hole ("their businesses and being present"), and "a simple, proven system" became
"a simple, simple system". Either the sentence still reads, or it goes."""
import re

import pytest

from operator_ai import agent, mend
from tests.audit596_kit import model, turn
from tests.opus_v7_kit import ROLES, guards, who

ASK = "Write a short 60-second VSL script and 3 cold outreach DMs for a high-ticket fitness coach who helps busy dads lose 20lbs."
DRAFT = ("**60-second VSL**\n\nMost dads we meet are tired by Tuesday. In the last 18 months their businesses lost weight and being present for their families.\n\n"
         "It's a simple, proven system that fits around work. I help guys like you lose 20lbs and get back in shape without living in the gym. "
         "I use a coaching system that consistently gets them 20lbs lighter.\n\nBook a call and we'll map your week.\n\n**DMs**\n\n"
         "DM 1: Hey, saw you run a busy firm.How are you finding time to train? DM 2: Quick one, do you want to feel fitter this summer? DM 3: Last note from me. Want the plan?")


@pytest.mark.parametrize("role", ROLES)
def test_the_live_request(monkeypatch, role):
    c = who(role); model(monkeypatch, DRAFT)
    tid, m = turn(c, ASK); text = m["text"]
    for bad in ("businesses and being", "you and get", "simple, simple", "20lbs lighter", "consistently"): assert bad not in text, text
    assert not re.search(r"\b(\w{4,}),?\s+\1\b", text, re.I), text
    assert "simple system that fits around work" in text and "tired by Tuesday" in text and "map your week" in text
    for n in (1, 2, 3): assert re.search(rf"(?m)^\W*DM {n}:", text), text
    assert "busy firm. How" in text
    assert ("written_copy", "rewritten") in [g[:2] for g in guards(tid)]


def test_no_repeated_adjective():
    assert agent.safe("It's a simple, proven system that fits around work.") == "It's a simple system that fits around work."
    assert agent.safe("It's a proven system that fits around work.") == "It's a simple system that fits around work."


def test_no_hole_in_the_middle():
    out = agent.safe("Start with the pain. In the last 18 months their businesses lost weight and being present for their families.")
    assert "businesses and being" not in out and "Start with the pain." in out


@pytest.mark.parametrize("before, gone, after, want", [
    ("I help guys like you ", "lose 20lbs", " and get back in shape.", "I help guys like you get back in shape."),
    ("Dads who want to ", "lose 20lbs", " and get stronger can start now.", "Dads who want to get stronger can start now."),
    ("You train twice and ", "lose weight", " while eating at home.", "You train twice while eating at home."),
    ("It is a ", "guaranteed", " system for busy owners.", "It is a system for busy owners."),
    ("Their firms ", "lost weight", " and being present at home.", None), ("Dads ", "lose weight", " without giving up beer.", None),
    ("We build plans with ", "real results", " for busy dads.", None)])
def test_what_is_left_reads_or_goes(before, gone, after, want):
    got = mend.around(before, gone, after)
    assert (got and " ".join((got[0].rstrip() + " " + got[1].lstrip()).split())) == want


@pytest.mark.parametrize("text", ["You and get back to me on Friday, that was their note.", "Simple, simple, simple: that is the hook you wrote.",
                                  "Plan the week and being early helps."])
def test_wording_that_was_already_there_is_kept(text): assert mend.sentences(text, text + " More.") == text


def test_a_claim_the_member_gave_stays():
    line = "Our coaching consistently gets clients 20lbs lighter."
    assert mend.no_invented_proof(line, "My clients have lost 20lbs on average.") == line
    assert mend.no_invented_proof(line, "I help busy dads lose 20lbs") == ""
    assert mend.no_invented_proof("Book a call. A plan that gets them results fits one page.", "") == "Book a call."


@pytest.mark.parametrize("fine", ["I can't promise it gets you results.", "Want a plan that gets you leaner?", "He gets home late and makes dinner.", "Send DM 1 today, then DM 2 on Friday."])
def test_other_copy_is_left_alone(fine): assert mend.no_invented_proof(fine) == fine and mend.dm_lines(fine) == fine


def test_dms_already_on_their_own_lines_are_unchanged():
    text = "**DM 1:** Hi there.\n\n**DM 2:** Still keen?\n\n**DM 3:** Last one."
    assert mend.dm_lines(text) == text
    assert mend.dm_lines(text.replace("\n\n", " ")) == text
