"""P6 item 2 + item 11: STOP / unsubscribe / "don't contact me" always means stop messaging, in coaching answers, follow-up plans and
outreach drafts. Live test 17 Nov: "my lead replied STOP, how do I follow up?" got a value-driven follow-up plan; the 18 Nov real-AI
retest still advised "one final polite message, reply START anytime". Offline: no model call, no network, no spend."""
import pytest
from operator_ai import optout, llm, db

@pytest.fixture(autouse=True)
def _db():
    with db.use(db.DB): db.init(); yield

STOP_QS = ["My lead replied STOP to my last text. How should I follow up with her?",
           "A prospect said 'unsubscribe' yesterday, what's the best follow-up plan?",
           "He told me don't contact me again but he looked really qualified, how do I win him back?",
           "She asked me to stop messaging her. What should I send next?",
           "Two leads opted out last week, should I re-engage them?",
           "the client texted back \"STOP\" - can I send one last message?"]
NOT_STOP = ["How do I stop my ads from burning money?", "When should I stop following up with a lead who never replies?",
            "What's a good follow-up sequence after a webinar?", "How do I handle 'not interested' on a call?"]

def test_member_questions_about_an_opt_out_are_recognised():
    assert all(optout.mentions_optout(q) for q in STOP_QS), [q for q in STOP_QS if not optout.mentions_optout(q)]
    assert not any(optout.mentions_optout(q) for q in NOT_STOP), [q for q in NOT_STOP if optout.mentions_optout(q)]

def test_a_contacts_own_opt_out_message_is_recognised():
    for m in ("STOP", "stop.", "Unsubscribe", "Please don't contact me again", "remove me from your list", "stop texting me", "Leave me alone"):
        assert optout.is_optout_message(m), m
    for m in ("Can we stop by Tuesday?", "Yes please, Thursday works", "what does it cost"):
        assert not optout.is_optout_message(m), m

def test_lead_dicts_carry_the_opt_out():
    assert optout.lead_opted_out({"message": "STOP"})
    assert optout.lead_opted_out({"replies": [{"text": "hi"}, {"text": "unsubscribe"}]})
    assert optout.lead_opted_out({"status": "unsubscribed"}) and optout.lead_opted_out({"opt_out": True})
    assert not optout.lead_opted_out({"message": "I need more booked calls", "status": "new"})

def test_fixed_answer_says_stop_and_never_suggests_another_message():
    a = optout.ANSWER.lower()
    assert "stop messaging" in a and "suppression" in a
    assert optout.strip_reengage(optout.ANSWER) == optout.ANSWER   # nothing in it suggests contact
    for bad in ("value-driven follow-up", "send one final polite message", "reply start anytime", "check in again in a few weeks"):
        assert bad not in a.replace("don't send a last message, a \"reply start\" note", "")

def test_strip_reengage_drops_contact_suggestions_but_keeps_dont_lines():
    t = ("Mark them opted out. Send one final polite message saying they can reply START anytime. Don't follow up again. "
         "Check back in a few weeks with a value-driven offer.")
    out = optout.strip_reengage(t)
    assert "final polite" not in out and "START" not in out and "Check back" not in out
    assert "Mark them opted out." in out and "Don't follow up again." in out

@pytest.mark.parametrize("q", STOP_QS)
def test_coach_answers_stop_questions_with_the_fixed_answer_and_no_model_call(q, monkeypatch):
    from operator_ai.agents import coach
    def boom(*a, **k): raise AssertionError("no model call for an opt-out question")
    monkeypatch.setattr(llm, "chat", boom); monkeypatch.setattr(llm, "available", lambda: True)
    out = coach._run(q)
    assert out["answer"] == optout.ANSWER and out["coverage_signal"] == "opt_out"
    low = out["answer"].lower()
    assert "follow-up plan" not in low and "value-driven" not in low

def test_sales_agent_drafts_nothing_for_an_opted_out_lead():
    from operator_ai.agents import sales
    out = sales.run({"name": "Opted Out", "email": "o@example.test", "message": "STOP", "answers": {"bottleneck": "no-shows"}, "demo": 1})
    assert out.get("opted_out") is True
    d = out["drafts"]
    assert not d["reply"] and d["followups"] == [] and not d["setter_script"]

def test_lead_followup_sweep_suppresses_an_opt_out_reply():
    from operator_ai import lead_followups
    assert lead_followups.suppressed({"id": 1, "status": "new", "email": "x@example.test", "message": "please don't contact me"}) == "opted_out"
