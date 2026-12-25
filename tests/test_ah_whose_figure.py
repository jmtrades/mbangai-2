"""A6.1: a client's figure never becomes the member's goal, and one correction is enough. Every name and figure here is made up."""
import json
import secrets

import pytest

from operator_ai import agent, client_memory, member_context, member_memory as MM, threads, turn_evidence as te, vslfunnel, whose_fact as W, workers
from tests.audit596_kit import client, me, model, model_off, turn


@pytest.fixture
def who():
    """A fresh member with their own rows, removed again afterwards."""
    from operator_ai import db
    u = "ah61-" + secrets.token_hex(4)
    MM.ensure(); W._init(); client_memory._init(); workers.init()
    yield u
    for t, c in (("member_memory", "username"), ("figure_owners", "username"), ("client_profiles", "owner"), ("client_history", "owner")): db.x(f"DELETE FROM {t} WHERE {c}=?", (u,))


def goals(u): return [r["text"] for r in MM.list_(u, ["goal"])]


def test_a_target_for_a_client_is_not_saved_as_the_members_goal(who):
    said = "we want to hit £427K with this for Northwind Studio"
    assert MM.extract(said, who) == []
    W.learn(who, said, None)
    assert list(W.foreign(who).values()) == ["Northwind Studio"] and W.foreign(who, "write the Northwind Studio ads") == {}


@pytest.mark.parametrize("said,want", [("Our goal is 100k a month.", "Our goal is 100k a month"), ("We want to hit £50k a month by June.", "We want to hit £50k a month by June"),
                                       ("I want to reach 20 clients for January", "I want to reach 20 clients for January")])
def test_their_own_goal_is_still_saved(who, said, want):
    assert [(k, t) for k, t, _ in MM.extract(said, who)] == [("goal", want)]


@pytest.mark.parametrize("correction,name", [("this was for Northwind not me", "Northwind"), ("That was for Northwind.", "Northwind"), ("no, that's not my goal", "someone else"),
                                             ("The £427K was for Northwind, not us", "Northwind"), ("not mine", "someone else"), ("that figure isn't ours, it was for northwind", "northwind")])
def test_one_correction_takes_the_figure_off_the_member(who, correction, name):
    tid = agent.new_thread({"username": who, "role": "student"}, "figures")
    threads.add_message(tid, "user", "we want to hit £427K a month"); MM.save(who, "goal", "We want to hit £427K a month", "auto", tid, key="goal")
    MM.save(who, "goal", "90-day goal: £427K", "chat", tid, key="goal_90d")
    got = W.learn(who, correction, tid)
    assert got["correction"] and goals(who) == [] and list(W.foreign(who).values()) == [name]
    assert "427" not in MM.block(who, "what is my goal this month?")


def test_a_corrected_goal_replaces_every_old_one_at_once(who):
    workers.put_profile(who, {"goal_90d": "£427K a month"}, who); MM.save(who, "goal", "90-day goal: £427K a month", "chat", None, key="goal_90d")
    W.learn(who, "no, this was for Northwind, not me. our goal is 100k a month", None)
    assert goals(who) == ["Our goal is 100k a month"] and member_context.profile(who)["goal_90d"] == "100k a month"
    W.learn(who, "actually our goal is £427K a month", None)   # and if it really is theirs, their word wins again
    assert W.foreign(who) == {} and goals(who) == ["Our goal is £427K a month"]


def test_the_profile_goal_is_left_out_once_it_is_a_clients(who):
    workers.put_profile(who, {"goal_90d": "£427K a month"}, who); W.learn(who, "that £427K was for Northwind, not me", None)
    assert "goal_90d" not in member_context.profile(who)


@pytest.mark.parametrize("ask", [", what matters most?", ", how do we get there?", " - what matters most?", ". What matters most?"])
def test_a_target_followed_by_a_question_still_has_its_owner(who, ask):
    """Found by the release gate: the question at the end hid the client's figure, and it came back as the member's own goal."""
    W.learn(who, "we want to hit £427K with this for Northwind Studio" + ask, None)
    assert list(W.foreign(who, "what is my own goal?").values()) == ["Northwind Studio"]


def test_a_question_about_a_figure_gives_it_to_nobody(who):
    W.learn(who, "should we aim for £427K for Northwind Studio?", None); assert W.foreign(who) == {}


def test_two_clients_and_the_agency_are_three_separate_scopes(who):
    user = {"username": who, "role": "student"}
    a, _ = client_memory.add(user, "Northwind Studio", research=False); b, _ = client_memory.add(user, "Bluebell Dental", research=False)
    W.learn(who, "Northwind Studio wants to hit £427K this year", None); W.learn(who, "For Bluebell Dental we want to reach £90k a month", None)
    assert set(W.foreign(who)) == {427000.0, 90000.0}
    assert set(W.foreign(who, "", a["id"])) == {90000.0} and set(W.foreign(who, "write ads for Bluebell Dental")) == {427000.0}
    assert "£427K" in json.dumps(client_memory.get(user, a["id"])["profile"]["notes"], ensure_ascii=False)


def test_an_open_card_drops_the_figure(who):
    user = {"username": who, "role": "student"}; tid = agent.new_thread(user, "card")
    vslfunnel._set_pending(tid, user, {"offer": "A call-booking system", "result": "£427K a month"})
    threads.add_message(tid, "user", "we want to hit £427K a month")
    W.learn(who, "this was for Northwind not me", tid)
    assert vslfunnel._pending(tid) == {"offer": "A call-booking system"}


def test_a_reply_cannot_state_it_as_theirs_or_put_it_in_another_clients_copy():
    e = te.Evidence(1); e.member_input("write 2 ads for Bluebell Dental", current=True); e.foreign = {427000.0: "Northwind"}
    out = e.check("Ad 1: Join the clinics doing £427K a month.\n\nAd 2: New smiles, no waiting list.")
    assert "427" not in out and "[number]" in out and "New smiles, no waiting list." in out
    e = te.Evidence(1); e.member_input("what should I focus on?", current=True); e.foreign = {427000.0: "Northwind"}
    assert "427" not in e.check("Your goal is £427K a month. Focus on booked calls first.")
    assert e.check("The £427K target is Northwind's, so I'll leave it out of yours.") == "The £427K target is Northwind's, so I'll leave it out of yours."


def test_a_goal_the_member_never_stated_is_not_given_to_them():
    e = te.Evidence(1); e.member_input("what should I focus on?", current=True)
    assert "£427K" not in e.check("Your goal is £427K a month. Focus on booked calls first.")
    e = te.Evidence(1); e.member_input("my goal is £50k a month, what should I focus on?", current=True)
    assert e.check("Your goal is £50k a month. Focus on booked calls first.") == "Your goal is £50k a month. Focus on booked calls first."


def test_only_typed_figures_can_be_saved_as_the_goal(who):
    tid = agent.new_thread({"username": who, "role": "student"}, "goal")
    threads.add_message(tid, "user", "help me set a goal"); threads.add_message(tid, "assistant", "Agencies like yours reach £427K a month.")
    assert not W.typed(who, tid, "£427K a month", "yes set that") and W.typed(who, tid, "£30k a month", "set my goal to £30k a month") and W.typed(who, tid, "more referrals", "more referrals")


def test_a_chat_recap_keeps_none_of_our_own_figures(who):
    tid = agent.new_thread({"username": who, "role": "student"}, "Goals")
    threads.add_message(tid, "user", "how do I grow my agency?")
    t = type("T", (), {"tid": tid, "user_text": "how do I grow my agency?", "text": "Pick one niche first. A good target is £427K a month. Then raise prices."})()
    s = MM._summary(t)
    assert "427" not in s and "Pick one niche first." in s and "Then raise prices." in s


def test_the_whole_conversation(monkeypatch):
    """The reported chat: a client's figure, two corrections, then ads for a different client. No later prompt or reply holds the figure as the member's."""
    o = client("student"); calls = model(monkeypatch, reply="Got it. Lead with one clear promise.")
    tid, _ = turn(o, "we want to hit £427K with this for Northwind Studio, what matters most?")
    _, m = turn(o, "this was for Northwind Studio not me", tid)
    assert m["text"].startswith("Got it. £427K belongs to Northwind Studio, so I won't use it for you"), m["text"]
    _, m = turn(o, "no, our goal is 100k a month", tid)
    assert m["text"].startswith("Got it. Your goal is 100k a month."), m["text"]
    calls.clear()
    turn(o, "talk me through how you'd split our time between delivery and sales", tid)
    assert any("Northwind" in str(c["user"]) + str(c["system"]) for c in calls), "the earlier messages are in the prompt"
    assert not [c for c in calls if "427" in str(c["system"]) + str(c["user"])], "the figure is in a prompt"
    model(monkeypatch, reply="Your goal is £427K a month. Lead with one clear promise.")
    _, m = turn(o, "which matters more for growth, our price or our lead volume, and why?", tid)
    assert "427" not in m["text"] and "Lead with one clear promise." in m["text"], m["text"]
    model_off(monkeypatch); u = me(o)["username"]
    from operator_ai import db
    with db.use(db.DEMO_DB): assert not [g for g in goals(u) if "427" in g]
