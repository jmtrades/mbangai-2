"""Regression checks for an abandoned script intake and client-specific chat facts."""
from types import SimpleNamespace
import time

import pytest

from operator_ai import (action_claims, advice_math, agent, agent_memory, client_memory,
                         coach_followup, member_context, member_memory, question_gate,
                         settings, tenancy, threads, workers)
from operator_ai.agents import coach
from tests.audit596_kit import client, model_off, turn
from tests.exec_fakes import OWNER, tenant


@pytest.mark.parametrize("text", [
    "stop writing scripts", "don't give me another script", "No more scripts",
    "I didn't ask for a script. Why do people drop off?", "This is the wrong client",
    "You keep giving me scripts", "you're going in circles", "I already told you that",
    "what should I change first", "why aren't people showing up", "I'm asking about pricing",
    "how many attended last week", "please explain my costs", "should I lower my price",
])
def test_new_question_drops_script_intake_without_changing_profile(text, monkeypatch):
    with tenancy.use(tenant()):
        workers.init()
        agent._ask_set(310, {"field": "offer", "skill": "sales_call", "request": "Write a script",
                             "client_id": None, "at": time.time()})
        monkeypatch.setattr(workers, "put_profile", lambda *_a, **_k: pytest.fail("saved a question as an offer"))
        assert agent.take_answer(310, text, OWNER) is None
        assert agent._ask_get(310) is None


def test_new_question_beats_script_plan_and_stale_inline_reply():
    q = "What should I change first"
    for p in [{"action": "tools", "calls": [{"tool": "edit", "request": "old script"}]},
              {"action": "reply", "reply": "Here's your sales call script: Hello, is this a good time?"}]:
        assert question_gate.protect_answer(p, q, [])["calls"] == [{"tool": "coach", "question": q}]
    stale = {"action": "tools", "calls": [{"tool": "coach", "question": "Give me a script"}]}
    assert question_gate.protect_answer(stale, q, [])["calls"][0]["question"] == q
    assert not question_gate.bad_advice("Write me a script", "Sales script: Start here", [])
    assert not question_gate.correction("Write me a sales call script")
    assert question_gate.correction("Stop writing scripts. Why are sales falling?") == ("script", "Why are sales falling?")


@pytest.mark.parametrize("example", ["My client is a high-ticket fitness coach charging $5k.",
                                     "Hypothetically, my business is selling $25k coaching.",
                                     "For example, I am a yoga coach.", "For a prospect, my price is $9,000."])
def test_scenario_is_not_a_member_fact(example):
    assert member_memory.extract(example) == []
    assert member_memory.extract("My offer is bookkeeping for small businesses.")


def test_wrong_client_never_becomes_an_agency_fact():
    with tenancy.use(tenant()):
        workers.init()
        u = OWNER["username"]
        settings.put("business", {"name": "DEMO agency", "price": "£7311", "goal": "80 meetings"}, by=u)
        member_memory.save(u, "fact", "My client is a fitness coach", "auto")
        assert "fitness coach" not in agent_memory.context(u)
        member_memory.save(u, "fact", "My offer is sailing lessons", "auto")
        a, _ = client_memory.add(u, "DEMO Cedar", research=False)
        b, _ = client_memory.add(u, "DEMO Birch", research=False)
        client_memory.set_field(u, a["id"], "offer", "Yoga coaching")
        client_memory.set_field(u, b["id"], "offer", "Piano coaching")
        threads.init()
        tid = threads.create(OWNER)
        agent.set_for(tid, OWNER, a["id"])
        threads.add_message(tid, "user", "Yoga coaching", meta={"chat_client": a["id"]})
        threads.add_message(tid, "assistant", "Yoga script", meta={"chat_client": a["id"], "deliverables": [{"id": 4}]})
        agent._ask_set(tid, {"field": "offer", "skill": "sales_call", "at": time.time(), "client_id": a["id"]})
        agent.set_for(tid, OWNER, b["id"])
        assert agent._ask_get(tid) is None
        tok = member_context.FOR_CLIENT.set(b["id"])
        student = coach._STUDENT.set(u)
        try:
            assert agent._hist(tid) == [] and agent._latest_deliverable(tid) is None
            mem = agent_memory.context_for(u, "What is my coaching offer for DEMO Cedar?", tid=tid)
            ctx = coach._client_business() + mem["block"]
            assert "Piano coaching" in ctx
            for old in ("Yoga coaching", "7311", "sailing lessons", "80 meetings", "fitness coach"):
                assert old not in ctx
            assert advice_math.figures(u)["price"] is None
            member_memory.after_turn(SimpleNamespace(tid=tid, user=OWNER, events=[], text="Okay", user_text="My offer is Piano coaching."), "done")
            threads.add_message(tid, "user", "What is my offer?", meta={"chat_client": b["id"]})
            assert [r["text"] for r in agent._hist(tid)] == ["What is my offer?"]
        finally:
            coach._STUDENT.reset(student)
            member_context.FOR_CLIENT.reset(tok)
        assert "Piano coaching" not in agent_memory.context(u)
        assert not agent._hist(tid)
        assert advice_math.figures(u)["price"] == 7311


def test_previous_question_uses_student_role_without_memory_or_current_turn():
    hist = [{"role": "student", "text": "MEMBER MEMORY: old", "memory": True}]
    assert coach._prev_turn(hist) == ("", "")
    hist += [{"role": "student", "text": "Which ad first?"}, {"role": "coach", "text": "The product demo."}]
    assert coach._prev_turn(hist) == ("Which ad first?", "The product demo.")


def test_rate_needs_evidence_for_that_metric():
    msg = "Assuming a 25% close rate you need 20 calls."
    for evidence in ("25 booked calls", "show rate is 25%", "I pay $125", "25% booking rate"):
        assert "example" in coach_followup.label_assumptions(msg, evidence)
    for evidence in ("25% close rate", "my close rate is 25%"):
        assert coach_followup.label_assumptions(msg, evidence) == msg


@pytest.mark.parametrize("status", ["done", "running", "failed"])
def test_unrelated_task_never_proves_a_refund_or_booking(status):
    t = SimpleNamespace(_step_status={"s": status}, _step_tools={"s": "creative"}, _step_labels={"s": "Rendering an image"},
                        events=[{"t": "plan", "how": "control"}], user_text="Pause my ad campaign, refund it and book an appointment.")
    assert not action_claims.evidence(t) & {"refunded", "booked", "paused", "updated"}
    assert "I refunded" not in action_claims.scrub("I refunded the payment.", t)
    t.events.append({"t": "card", "kind": "ex_action", "action": {"area": "notes", "status": "done", "summary": {"gate": "write"}}})
    assert "booked" not in action_claims.evidence(t)


def test_script_then_coaching_over_member_http(monkeypatch):
    model_off(monkeypatch)
    c = client("student")
    replies = []
    def respond(turn, sid, label, fn, question, history, *args, **kwargs):
        assert fn == coach.run
        replies.append((question, history))
        return {"answer": "Compare attendance by booking delay. Offer an earlier slot first.", "covered": True}, None
    monkeypatch.setattr(agent, "_tail", respond)
    try:
        tid, first = turn(c, "Stop writing scripts")
        assert "stopped drafting" in first["text"].lower()
        _, m = turn(c, "Stop writing scripts. Why are people missing booked calls?", tid)
        assert "earlier slot" in m["text"].lower()
        assert replies and replies[-1][0].startswith("Why are people missing booked calls")
        assert not any(row for row in replies[-1][1] if not row.get("memory"))
        assert not m["meta"].get("deliverables")
    finally:
        c.__exit__(None, None, None)


def test_repeated_script_never_delivered_as_advice(monkeypatch):
    """Both planner and writer stubbornly return the old draft. Reject it before streaming."""
    model_off(monkeypatch)
    c = client("student")
    stale = "Sales call script: Good morning. What brings you in today?"
    monkeypatch.setattr(agent, "plan", lambda *a: ({"action": "reply", "reply": stale}, "ai"))
    seen = []
    def bad_writer(t, sid, label, fn, question, history, *a, **kw):
        seen.append(question)
        return {"answer": stale, "covered": True}, None
    monkeypatch.setattr(agent, "_tail", bad_writer)
    try:
        tid, initial = turn(c, "Write a sales call script")
        assert "good morning" in initial["text"].lower()
        ask = "Why is my attendance dropping?"
        _, response = turn(c, ask, tid)
        assert seen == [ask]
        assert "booking" in response["text"].lower()
        assert "script" not in response["text"].lower()
        assert "good morning" not in response["text"].lower()
        assert not response["meta"].get("deliverables")
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("text", [
    "I never asked you for a script", "don't do scripts", "I've already told you",
    "bro stop giving me the same scripts", "Different client", "just answer my question",
    "I'm not asking for a script", "You sent me this before", "are you serious",
    "I want advice not a script", "I want ideas, not a sales script", "Lets start over",
    "not what I asked", "does this work",
])
def test_conversational_interruptions_are_never_offers(text):
    from operator_ai import ask_answer
    assert ask_answer.is_new_request(text)


def test_coach_uses_existing_rewrite_attempt_for_off_topic_script(monkeypatch):
    from operator_ai import llm, member_method
    prompts = []
    def complete(system, prompt, **kwargs):
        prompts.append(system)
        if len(prompts) == 1: return {"answer": "Sales script: Are you ready to take the next step?"}, 0
        return {"answer": "Measure attendance by booking delay. Compare the same weekday across two weeks before changing your calendar."}, 0
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", complete)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda *args, **kwargs: [])
    answer = coach._best_practice("Why is attendance dropping?")
    assert len(prompts) == 2 and "unwanted script" in prompts[-1]
    assert "booking delay" in str(answer) and "Sales script" not in str(answer)


def test_script_refusal_can_still_request_an_email():
    p = {"action": "tools", "calls": [{"tool": "build", "skill": "copy"}]}
    kind, request = question_gate.correction("No more scripts. Write a welcome email.")
    assert kind == "script" and request == "Write a welcome email."
    assert question_gate.protect_answer(p, request, [], corrected=True) is p
