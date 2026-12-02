"""Junior's round on 53d72055: C-3, C-4, C-5 (chat follow-up turns), over HTTP through /api/mbang/agent/threads with the model
stubbed to answer the way the real model did in the tester's transcripts.

C-3  A follow-up turn said "Editing the 90-day scaling plan ..." / "Editing the second follow-up draft ..." and then asked
     "Which piece do you want me to change?": nothing existed to edit. And the scaling plan asked for numbers given in the same message.
C-4  "Test it: can I cancel 2 hours before?" right after making a patient FAQ assistant went to the coach, which answered in
     sales-call tone and contradicted the assistant's own 24-hour rule.
C-5  A carousel made without the member's blog post said "Turned my blog post on desk posture into this simple carousel" and
     "images from the blog post", with "Listen." / "Let's go." in the member's copy."""
import json
import re

from operator_ai import db
from tests.audit596_kit import A, cards, client, kinds, me, model, model_off, tools_run, turn

EDITING = re.compile(r"\bEditing\b")


def _lead(c, name, email, note):
    r = c.post("/api/leads", json={"name": name, "email": email, "notes": note, "message": note, "source": "website form"})
    assert r.status_code == 200, r.text
    return r.json()["lead"]


def _edit_plan(say, instruction):
    """What the real model's planner returned in the audit: an "Editing ..." line and the edit tool."""
    return {"action": "tools", "say": say, "calls": [{"tool": "edit", "instruction": instruction}]}


# ------------------------------------------------------------------------------------------------------------------- C-3
def test_no_editing_claim_without_artefact(monkeypatch):
    o = client("owner"); uo = me(o)

    # ---- Case B: "Follow up the leads who haven't booked" drafts nothing; "Make the second one shorter and friendlier." has nothing to edit
    model_off(monkeypatch)
    tid, m1 = turn(o, "Follow up the leads who haven't booked")
    assert not [k for k in kinds(m1) if k == "deliverable"], kinds(m1)                    # control: nothing was drafted
    calls = model(monkeypatch, plan=_edit_plan("Editing the second follow-up draft to make it shorter and friendlier.", "make the second one shorter and friendlier"),
                  reply="Editing the second follow-up draft to make it shorter and friendlier.")
    _, m = turn(o, "Make the second one shorter and friendlier.", tid)
    low = m["text"].lower()
    assert not EDITING.search(m["text"]), m["text"]
    assert "which piece" not in low, m["text"]
    assert "there's no follow-up draft in this chat yet" in low and "haven't changed anything" in low, m["text"]
    assert "nothing was drafted last time" in low and "next step" in low, m["text"]
    assert not calls, "the plain no costs no model call"
    assert not m["meta"].get("questions") and "deliverable" not in kinds(m), kinds(m)

    # the same when the wording is not caught as a follow-up and the model's planner picks "edit": no preamble, no "Which piece?"
    calls = model(monkeypatch, plan=_edit_plan("Editing the follow-up drafts to make them friendlier.", "make the follow-ups friendlier"),
                  reply="Editing the follow-up drafts to make them friendlier.")
    _, m = turn(o, "Please edit the follow-ups so they are friendlier", tid)
    low = m["text"].lower()
    assert not EDITING.search(m["text"]) and "which piece" not in low, m["text"]
    assert "there's no follow-up draft in this chat yet" in low, m["text"]

    # ---- Case A, with no plan made yet: "Change month 3 to focus on referrals."
    tid2, _ = turn(o, "hello")
    calls = model(monkeypatch, plan=_edit_plan("Editing the 90-day scaling plan to make month 3 focus on referrals.", "make month 3 focus on referrals"),
                  reply="Editing the 90-day scaling plan to make month 3 focus on referrals.")
    _, m = turn(o, "Change month 3 to focus on referrals.", tid2)
    low = m["text"].lower()
    assert not EDITING.search(m["text"]) and "which piece" not in low, m["text"]
    assert "there's no plan in this chat yet" in low and "next step" in low, m["text"]

    # ---- and when the artefact exists the same sentence edits it (and may say so)
    model_off(monkeypatch)
    tid3, m = turn(o, "Make me a 90-day scaling plan for my physio clinic, we do 40 assessments a month at £75")
    assert cards(m, "scaling_plan"), (kinds(m), m["text"])
    _, m = turn(o, "Change month 3 to focus on referrals.", tid3)
    assert "Changed month 3" in m["text"] and "which piece" not in m["text"].lower(), m["text"]
    from operator_ai import scaling_plan as SP
    with db.use(db.DB): p2 = SP.get(uo["username"])
    assert all(w["focus"] == "Referrals" for w in p2["weeks"] if 9 <= w["week"] <= 12) and all(w["focus"] != "Referrals" for w in p2["weeks"] if w["week"] < 9)
    # the model's planner choosing "edit" for it lands on the plan too, never on "Which piece?"
    model(monkeypatch, plan=_edit_plan("Editing the 90-day scaling plan to make month 2 focus on reviews.", "make month 2 focus on reviews"), reply="Done.")
    _, m = turn(o, "Please update the plan so month 2 is about reviews", tid3)
    assert "which piece" not in m["text"].lower() and "there's no" not in m["text"].lower(), m["text"]

    # a pasted piece is still a job for the planner, not "nothing to edit"
    from operator_ai import thread_followups as TF
    assert not TF.bare_edit("Make this shorter: Hi Sam, hope you are well. I wanted to follow up on the assessment we spoke about last week.")
    assert TF.bare_edit("Make the second one shorter and friendlier.")


def test_scaling_plan_uses_given_numbers(monkeypatch):
    model_off(monkeypatch)
    o = client("owner"); uo = me(o)
    tid, m = turn(o, "Make me a 90-day scaling plan for my physio clinic, we do 40 assessments a month at £75")
    assert not cards(m, "scaling_form"), "it asked for numbers that were in the message: " + m["text"]
    low = m["text"].lower()
    assert "i need a few numbers first" not in low and "offer price" not in low, m["text"]
    pl = cards(m, "scaling_plan")
    assert pl, (kinds(m), m["text"])
    inp = pl[0]["plan"]["inputs"]
    assert float(inp["price"]) == 75.0 and float(inp["revenue"]) == 3000.0, inp          # 40 x £75, the member's own figures
    assert "40" in m["text"], m["text"]                                                   # about 40 sales a month, said back
    from operator_ai import scaling_plan as SP
    n = SP.parse("we do 40 assessments a month at £75")
    assert (n["sales"], n["price"], n["revenue"]) == (40.0, 75.0, 3000.0) and n.get("goal_assumed") is True and SP.missing(n) == []
    assert SP.parse("12 clients a month at £2k")["revenue"] == 24000.0                    # the agency wording still reads the same
    assert "sales" not in SP.parse("I posted 3 times a month about assessments")          # a count of something else is not sales


# ------------------------------------------------------------------------------------------------------------------- C-4
COACH_SAID = ("Test it with a direct reply that sets the frame: 'Yes you can cancel 2 hours before but only if you've gone through all the pre-call content I send. "
              "Serious people only. You good with that?'")
RULE_ANSWER = "No, I'm sorry: cancellations need 24 hours' notice, so 2 hours before is too late to cancel without the fee. If something urgent has come up, call us and we'll help."


def test_assistant_test_turn_uses_assistant_rules(monkeypatch):
    o = client("owner"); uo = me(o)
    model_off(monkeypatch)
    tid, m = turn(o, "Create an assistant that answers patient FAQs about parking, prices and cancellations")
    made = [c["assistant"] for c in cards(m, "assistant")]
    assert made, (kinds(m), m["text"])
    name = made[0]["name"]
    _, m = turn(o, "Add that cancellations need 24 hours notice.", tid)
    from operator_ai import agent_assistants as AA
    with db.use(db.DB): assert "24 hours notice" in AA.get(uo["username"], made[0]["id"])["instructions"].lower()

    def chat(system, user, json_mode):
        """The model answers from what it is given: with the assistant's instructions in the prompt it gives the rule; the coach, which
        never saw them, said what the audit quoted."""
        if json_mode: return {"action": "reply", "reply": RULE_ANSWER if "24 hours notice" in (system + user).lower() else COACH_SAID}
        return RULE_ANSWER if "24 hours notice" in (system + user).lower() else COACH_SAID
    calls = model(monkeypatch, chat=chat)
    _, m = turn(o, "Test it: can I cancel 2 hours before?", tid)
    low = m["text"].lower()
    assert m["meta"].get("assistant") == name, (m["meta"].get("assistant"), m["text"])           # the assistant answered, not the coach
    assert "24 hours" in low and "would answer:\n\nno, " in low, m["text"]                        # its own rule, as the answer
    assert "sources:" not in low and "card:sources" not in kinds(m) and not tools_run(m), (kinds(m), m["text"])   # not a coaching answer
    for bad in ("yes you can cancel 2 hours before", "sets the frame", "pre-call content", "serious people", "you good with that"):
        assert bad not in low, (bad, m["text"])
    assert calls and all("24 hours notice" in (c["system"] + c["user"]).lower() for c in calls if not c.get("stream") or True), "every model call of the test turn carries the assistant's rules"
    asked = [c["user"] for c in calls]
    assert any("can I cancel 2 hours before?" in u for u in asked) and not any("Test it:" in u for u in asked), asked   # the question, not the instruction to test

    # with the model off the same turn quotes the rule it found, still as the assistant
    model_off(monkeypatch)
    _, m0 = turn(o, "Test it: can I cancel 2 hours before?", tid)
    assert m0["meta"].get("assistant") == name and "cancellations need 24 hours notice" in m0["text"].lower(), m0["text"]

    # the chat is not bound to the assistant: the next ordinary message is the main chat again
    model(monkeypatch, reply="Here is a plain answer.")
    _, m2 = turn(o, "What should I post this week?", tid)
    assert not m2["meta"].get("assistant"), m2["meta"].get("assistant")
    with db.use(db.DB): assert tid not in (AA.get(uo["username"], made[0]["id"]).get("threads") or [])

    # "Test it" with no assistant in the chat is an ordinary message
    from operator_ai import assistant_test as AT
    tid2, _ = turn(o, "hello")
    with db.use(db.DB):
        assert AT.resolve(uo["username"], tid2, "Test it: can I cancel 2 hours before?") is None
        hit = AT.resolve(uo["username"], tid, "Now try it with: where do I park?")
    assert hit and hit[0]["id"] == made[0]["id"] and hit[1] == "where do I park?"
