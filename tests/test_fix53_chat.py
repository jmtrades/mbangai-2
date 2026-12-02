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
