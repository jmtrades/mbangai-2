"""Live after PR #63, thread t=85: "what did we discuss in our last call?" was answered with a call that never happened, a figure from training
material as the member's own target, and "£15k/mo needs 4 clients at £10k". The owner's replies were not checked at all."""
import json
import time

import pytest

from operator_ai import db, goal_math, member_memory, shared_history as SH, turn_evidence as TE, whose_fact
from tests.audit596_kit import client, me, model, turn

ASK = "My client made £427k last year, and my own personal goal is £15k/mo. Also, what did we discuss in our last call?"
LIVE = ("Your £15k/mo goal needs 4 clients at £10k each. Your client made £427k last year, which is separate.\n\n"
        "We discussed your personal financial model in the last call – the £37k/mo lifestyle target, rounding to £40k profit, and exactly how many "
        "clients it takes at each pricing level.")
ROLES = ("student", "owner")


def rows(tid):
    return [(r["guard"], r["action"]) for r in db.q("SELECT guard, action FROM guard_events WHERE thread_id=?", (tid,))]


def name(c):
    u = me(c)
    return u["username"] if isinstance(u, dict) else u


@pytest.mark.parametrize("role", ROLES)
def test_the_live_message(monkeypatch, role):
    c = client(role); model(monkeypatch, LIVE)
    tid, m = turn(c, ASK); text = m["text"]
    for gone in ("We discussed", "in the last call", "£37k", "£40k profit", "4 clients at £10k"): assert gone not in text, text
    assert "£15k/mo goal needs 2 clients at £10k each" in text and "client brought in £427k last year" in text
    assert SH.NO_RECORD in text
    got = rows(tid)
    assert {("shared_history", "rewritten"), ("goal_math", "rewritten"), ("grounding", "rewritten")} <= set(got), got
    assert [a for g, a in got if g == "reply"] == ["rewritten"], got


def test_the_owner_keeps_their_sources():
    ev = TE.Evidence(1, member=False, honesty=True); ev.past = lambda: (("", "", ""), True)
    assert ev.check("We agreed your price in the last call.Sources: [S1] [S2]") == "Sources: [S1] [S2]"
    plain = "Use one offer. [S1]\n\nMost calls close at 20%.\n\nSources: [S1]"
    assert ev.check(plain) == plain and ev.check("https://example.invalid/x is the page.") == "https://example.invalid/x is the page."


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("claim", [
    "In the last call we mapped your launch around three webinars.", "On the previous call, we agreed a higher price for the retainer.",
    "During the last session we covered hooks for busy parents.", "We went through your funnel numbers last time.",
    "In our last conversation we settled on Tuesday mornings.", "Our last call covered your referral partners.",
    "As we discussed in the last call, your £37k target needs a new offer."])
def test_every_way_of_saying_it_is_caught(monkeypatch, role, claim):
    c = client(role); model(monkeypatch, "Noted.")
    turn(c, "I sell garden design to homeowners."); model(monkeypatch, claim + "\n\nStart with one clear offer and test two hooks this week.")
    _, m = turn(c, ASK)   # an account with an earlier chat
    assert claim.split(",")[0] not in m["text"] and "£37k" not in m["text"], m["text"]
    assert "one clear offer" in m["text"], m["text"]


@pytest.mark.parametrize("advice", ["On the last call of the day, ask for the sale.", "In the first call, ask what they have tried.",
                                    "After the call, we need a follow-up email.", "The last time you raise the price, tell existing clients first."])
def test_advice_about_calls_is_not_a_claim(advice):
    ev = TE.Evidence(1, member=False, honesty=True); ev.past = lambda: (("", "", ""), True)
    assert ev.check(advice) == advice and TE.Evidence(1).check(advice) == advice


def test_our_own_earlier_reply_is_not_proof():
    c = client("student"); u = name(c)
    tid = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", (u, "t", time.time(), time.time()))
    for role, text in (("user", "Hi, I teach pottery."), ("assistant", "We agreed your kiln workshop launches in Lisbon.")):
        db.x("INSERT INTO messages(thread_id,role,text,created) VALUES(?,?,?,?)", (tid, role, text, time.time()))
    said, ours, spoken = SH.records(u, tid)
    assert "pottery" in said and "Lisbon" not in ours and not spoken
    ev = TE.Evidence(tid); ev.past = lambda: (SH.records(u, tid), False)
    assert "Lisbon" not in ev.check("We agreed your kiln workshop launches in Lisbon.")


@pytest.mark.parametrize("role", ROLES)
def test_a_real_saved_call_can_be_recalled(monkeypatch, role):
    c = client(role); u = name(c)
    said = [{"who": "caller", "text": "I want to launch the pottery workshop in Lisbon at £900 a seat"}, {"who": "coach", "text": "Open with a waiting list for the pottery workshop"}]
    db.x("INSERT INTO voice_sessions(username,consent,started,transcript,status) VALUES(?,?,?,?,?)", (u, 1, time.time() - 86400, json.dumps(said), "ended"))
    true = "In our last call we discussed launching the pottery workshop in Lisbon at £900 a seat."
    model(monkeypatch, true)
    _, m = turn(c, "What did we discuss in our last call?")
    assert "pottery workshop in Lisbon at £900" in m["text"] and SH.NO_RECORD not in m["text"], m["text"]
    model(monkeypatch, "In our last call we discussed the pottery workshop in Lisbon at £2,500 a seat.")   # right call, invented price
    _, m = turn(c, "What did we discuss in our last call?")
    assert "£2,500" not in m["text"] and "£900" in m["text"], m["text"]


@pytest.mark.parametrize("ask,said", [("What did we discuss in our last call?", True), ("Can you recap our previous session?", True), ("remind me what we agreed last time", True),
                                      ("How do I run a last call with a lead?", False), ("What should we discuss on the sales call?", False)])
def test_asking_about_an_earlier_call(ask, said):
    assert bool(SH.asks_past(ask)) is said


@pytest.mark.parametrize("draft,want", [
    ("Your £15k/mo goal needs 4 clients at £10k each.", "Your £15k/mo goal needs 2 clients at £10k each."),
    ("To hit that you need one client at £10k.", "To hit that you need 2 clients at £10k."),
    ("Your £15k/mo goal takes 3 clients at £1,000 a month.", "Your £15k/mo goal takes 15 clients at £1,000 a month."),
    ("You'd need 4 clients at £10k each, so £40k a month.", ""),
    ("Your £15k/mo goal needs 2 clients at £10k each.", None), ("Your £15k/mo goal needs 8 clients at £2k a month.", None),
    ("You need 5 more clients at £3k to close the gap.", None), ("Your client needs 4 clients at £10k each.", None),
    ("If you sold 4 clients at £10k you'd pass it.", None), ("Start with 4 clients at £10k.", None), ("Your £15k/mo goal needs 4 clients at $10k each.", None)])
def test_the_sum_for_their_own_goal(draft, want):
    assert goal_math.fix(draft, ASK) == (draft if want is None else want)


def test_no_goal_no_change():
    for asked in ("", "My client's goal is £15k/mo.", "How do I price a retainer?"):
        assert goal_math.fix("That needs 4 clients at £10k each.", asked) == "That needs 4 clients at £10k each."
    assert goal_math.goals("My goal is £120k a year")[0][1] == 120000
    assert goal_math.fix("Your goal needs 5 clients at £2,000 a month.", "My goal is £120k a year") == "Your goal needs 5 clients at £2,000 a month."


def test_each_figure_goes_to_its_owner():
    u = name(client("student"))
    whose_fact.learn(u, "My client wants to hit £427k this year, and my own personal goal is £15k/mo.")
    assert whose_fact.foreign(u) == {427000.0: "a client"}


def test_a_client_result_they_did_not_type_is_still_scrubbed(monkeypatch):
    c = client("student"); model(monkeypatch, "Your client made £88k last month.\n\nKeep the offer simple this week.")
    _, m = turn(c, "What should I focus on this week with my offer?")
    assert "£88k" not in m["text"], m["text"]


def test_memory_the_member_saved_still_counts():
    c = client("student"); u = name(c)
    member_memory.save(u, "fact", "I run a pottery studio in Lisbon", "chat")
    ev = TE.Evidence(1); ev.past = lambda: (SH.records(u, None), False)
    assert ev.check("You told me you run a pottery studio in Lisbon.") == "You told me you run a pottery studio in Lisbon."


def test_the_owner_figure_check_is_for_what_a_model_wrote():
    said = "Your show rate is 62%, so send a reminder."
    ev = TE.Evidence(1, member=False, honesty=True); ev.past = lambda: (("", "", ""), True)
    assert ev.check(said) == said   # a report or CRM answer
    ev.by_model = True
    assert "62%" not in ev.check(said) and ev.gate == "blocked"
    own = TE.Evidence(1, member=False, honesty=True); own.by_model = True; own.past = lambda: (("", "", ""), True)
    own.member_input("My show rate is 62%", current=True)
    assert own.check(said) == said
