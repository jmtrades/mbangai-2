"""Item 6, live t=97: taking a claim out of copy never leaves a hole in the sentence, a doubled word or joined DMs."""
import re

import pytest
from operator_ai import agent, claim_clean, completeness, copy_proof, copy_repair, meaning_guard
from tests.opus_v8_kit import model, signed_up, turn, who  # noqa: F401

ASK = "Write a short 60-second VSL script and 3 cold outreach DMs for a high-ticket fitness coach who helps busy dads lose 20lbs."
DRAFT = """**60-second VSL**

Busy dads tell me the same thing: there is no time to train.

It's a simple, proven system that fits around work. In the last 18 months their businesses lost weight and being present for their families. I help guys like you lose 20lbs and get back in shape without living in the gym. The plan consistently gets them 20lbs lighter.

Book a call and we'll map out your week.

DM 1: Hey Sam, saw your post about training.Are you still trying to fit it around the kids? DM 2: Hey, I work with busy dads who want to lose 20lbs. Want to see the plan? DM 3: Hi, quick one. What have you tried so far?"""
BROKEN = re.compile(r"businesses and being|you and get|\bto and\b|\b(\w{4,}),? \1\b|simple, system", re.I)


def test_the_live_request(who, monkeypatch):
    role, c = who
    model(monkeypatch, DRAFT)
    _, m = turn(c, ASK); t = m["text"]
    assert not BROKEN.search(t) and "20lbs lighter" not in t and "proven" not in t.lower(), (role, t)
    assert re.findall(r"(?m)^\W*DM (\d)", t) == ["1", "2", "3"], (role, t)
    assert "training. Are you" in t and "Want to see the plan?" in t, (role, t)


@pytest.mark.parametrize("draft,want", [
    ("It's a simple, proven system that fits around work.", "It's a simple system that fits around work."), ("A simple and proven method.", "A simple method."),
    ("In the last 18 months their businesses lost weight and being present for their families.", "")])
def test_the_whole_net(draft, want): assert agent.safe(draft) == want


@pytest.mark.parametrize("s,want", [
    ("I help guys like you lose 20lbs and get back in shape.", "I help guys like you get back in shape."), ("You want to lose fat and get strong.", "You want to get strong."),
    ("You lose the weight and keep it off.", ""), ("My clients lost 20lbs in 12 weeks and kept it off.", ""), ("I help busy dads lose 20lbs.", "I help busy dads.")])
def test_a_cut_verb_is_mended_or_the_sentence_goes(s, want): assert meaning_guard._hold(s, "soften")[0] == want


def test_a_clause_that_stands_alone_is_kept():
    s = "You will lose 20lbs and nothing is sent without your approval."
    a = s.index("lose"); assert claim_clean.cut(s, a, a + len("lose 20lbs")) == "Nothing is sent without your approval."
    s = "Get a guaranteed and simple plan today."
    a = s.index("guaranteed"); assert claim_clean.cut(s, a, a + len("guaranteed")) == "Get a simple plan today."


def test_the_members_own_odd_wording_is_kept():
    own = "You and get back in shape. Their families and being present matter."
    assert completeness.drop_broken(own, own) == own and completeness.drop_broken(own, "") == ""


@pytest.mark.parametrize("s,want", [
    ("The plan consistently gets them 20lbs lighter.", ""), ("It's a system that consistently gets them 20lbs lighter.", "It's a system."),
    ("It fits around work and gets my clients results.", "It fits around work."), ("This gets them results.", ""), ("Does it get them 20lbs lighter?", "Does it get them 20lbs lighter?"),
    ("Never say it gets them 20lbs lighter.", "Never say it gets them 20lbs lighter."), ("I help busy dads lose 20lbs.", "I help busy dads lose 20lbs.")])
def test_proof_nobody_gave_goes_as_a_whole(s, want): assert copy_proof.drop(s, ASK) == want


def test_real_proof_and_advice_stay():
    line = "The plan gets them 20lbs lighter."
    assert copy_proof.drop(line, ASK + " My last 4 clients lost 20lbs in 10 weeks.") == line
    assert copy_proof.drop("A quick win in week one gets them results.", "How do I keep clients longer?") == "A quick win in week one gets them results."


def test_joined_dms_are_split_and_talk_about_dms_is_not():
    assert copy_repair.dm_lines("DM 1: Hi. DM 2: Hey.\nDM 3: Yo.") == "DM 1: Hi.\n\nDM 2: Hey.\nDM 3: Yo."
    for t in ("DM 1: Hi.\n\nDM 2: Hey.", "Send DM 2: the follow-up.", "Use DM 2: then DM 1: again."): assert copy_repair.dm_lines(t) == t


OFFER_REPLY = ("Hey, quick one.\n\nIt's a simple, proven system. I help guys like you lose 20lbs and get back in shape. It consistently gets them 20lbs lighter.\n\n"
               "1. Hi, saw your post about training with two kids. Want the plan I use?\n2. Hi, busy week? I help dads lose 20lbs without living in the gym.\n3. Hi, are you still trying to get fit before summer?")


def test_the_members_own_offer_is_said_back_and_each_dm_starts_on_its_own_line(who, monkeypatch):
    role, c = who; model(monkeypatch, OFFER_REPLY)
    _, m = turn(c, ASK); t = m["text"]
    assert "lighter" not in t and "proven" not in t.lower() and "consistently" not in t, t
    assert "I help dads lose 20lbs without living in the gym." in t and "I help guys like you lose 20lbs and get back in shape." in t, t
    for n in ("1. Hi, saw", "2. Hi, busy week?", "3. Hi, are you"): assert re.search(r"(?m)^" + re.escape(n), t), t


def test_an_offer_is_not_a_licence_to_promise():
    from operator_ai import copy_proof, mbang
    tok = copy_proof.OFFER.set(frozenset())
    try:
        assert mbang._outcome("I help dads lose 20lbs without living in the gym.")   # nobody said it: still out
        copy_proof.start(ASK)
        assert not mbang._outcome("I help dads lose 20lbs without living in the gym.")
        for s in ("You will lose 20lbs.", "I help dads lose 20lbs in 30 days.", "I help dads lose 30lbs.", "My clients lost 20lbs."): assert mbang._outcome(s), s
    finally: copy_proof.OFFER.reset(tok)


@pytest.mark.parametrize("size", [1, 7, 400])
def test_a_removed_sentence_keeps_the_break_after_it_while_streaming(size):
    from operator_ai import agent, meaning_guard as mg
    raw = "It's a simple system. It has transformed your life.\n\n1. Hi, saw your post."
    g = mg.StreamGuard(agent.safe, hold="soften", rescrub=agent.safe)
    out = "".join(g.feed(raw[i:i + size]) for i in range(0, len(raw), size)) + g.flush()
    assert out == "It's a simple system.\n\n1. Hi, saw your post." or out == "It's a simple system. \n\n1. Hi, saw your post.", out


def test_a_rule_outlives_the_claim_in_front_of_it():
    s = "Our clients made $40k in 30 days with this, but never contact people who opted out."
    for t in (s, s.replace(", but", " but")):
        a = t.index("made"); assert claim_clean.cut(t, a, a + len("made $40k")) == "But never contact people who opted out."
    past = "Our clients made $40k in 30 days, and never looked back."   # a story, not a rule
    a = past.index("made"); assert claim_clean.cut(past, a, a + len("made $40k")) == ""
