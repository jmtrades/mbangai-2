"""LAUNCH_TODAY L-06 (sweep E-01 / NEW-10) and L-31 (LB-09): Autopilot jobs only for what the member names to run.

On 062cbe0b "write me a blog post" made an organic job, "build a sales page" and "more clients" made outreach + funnel jobs, and a
Meta-ads goal made ads + outreach + funnel jobs, all blocked. Now: build asks make 0 jobs, a vague outcome gets one question and 0
jobs, a Meta-ads goal makes exactly the ads job (when Meta is connected; otherwise "Connect Meta" and 0 jobs). Hidden job types
(funnel, outreach, organic, webinar at launch) are never created.
CONTROLLED: generated phrasings (2,000 in this fast profile), no network, no AI."""
import random

from operator_ai import member_features, operator_brain as B

FOUR = [("write me a blog post", 0, False), ("build a sales page", 0, False), ("more clients", 0, True),
        ("book 2 calls this week from Meta ads, $10/day max", 1, False)]


def test_L06_the_four_phrases():
    for text, n, question in FOUR:
        doms = B.goal_jobs(text)[0]
        assert len(doms) == n, (text, doms)
        assert bool(B.goal_question(text)) == question, text
    assert B.goal_jobs(FOUR[3][0])[0] == ["ads"]


BUILD = ["write", "build", "make", "draft", "create", "design", "can you write", "please build", "could you make", "I need you to draft"]
THINGS = ["a blog post", "a sales page", "my funnel", "an ad for Meta", "3 follow-up emails", "a webinar script", "outreach DMs",
          "organic posts for Instagram", "a reel script", "my VSL", "ad copy for my Facebook ads", "a show-up sequence for my webinar"]
VAGUE = ["more clients", "more leads", "grow my business", "get more sales", "more booked calls", "help me scale", "fill my calendar"]
RUN = ["run my Meta ads", "manage my Facebook ads", "scale my ads", "look after my Meta campaigns", "optimise my ads"]
TAILS = ["", " please", " this week", " for my coaching offer", ", $20/day max", " to book 5 calls a month", "!"]


def _gen(n=2000, seed=6):
    rnd = random.Random(seed); out = []
    for _ in range(n):
        k = rnd.random()
        if k < 0.5: out.append(("build", f"{rnd.choice(BUILD)} {rnd.choice(THINGS)}{rnd.choice(TAILS)}"))
        elif k < 0.75: out.append(("vague", f"{rnd.choice(VAGUE)}{rnd.choice(['', ' please', ' this month', '!'])}"))
        else: out.append(("run", f"{rnd.choice(RUN)}{rnd.choice(TAILS)}"))
    return out


def test_L06_no_unrequested_jobs():
    hidden = {"funnel", "outreach", "organic", "webinar"}
    assert set(member_features.autopilot_domains()) == {"ads"}
    for kind, text in _gen():
        doms = B.goal_jobs(text)[0]
        assert not (set(doms) & hidden), (text, doms)                  # hidden job types are never created
        if kind == "build": assert doms == [], (text, doms)             # build verbs: 0 jobs (a build offer)
        if kind == "vague": assert doms == [] and B.goal_question(text), text   # one question, 0 jobs
        if kind == "run": assert doms == ["ads"], (text, doms)          # exactly the area named to run
