"""Audit of 596beae5, HIGH 6 (app-state questions answered from the course library) and HIGH 7 (invented conversation history).

On 596beae5: "How many leads do I have?" -> "You don't have a number… [S4]" with 3 leads; "What have you scheduled for me?" -> "(10 for
$60k at $6k each) [S3]"; "How much AI budget is left?" -> "isn't tracked in the sources"; "What's the total maximum spend over 7 days?"
-> "$20K/month"; "Has she paid?", "Is it live?", "What's blocking it right now?" -> invented facts; "What time does it start for
someone in New York?" -> "sources don't cover" (7pm UK is 2pm in New York); "What sources did you use?" -> KB S1-S5; and after eight
turns "What did I ask you to remove?" -> "the fork in the road slide from your webinar deck [S1]".

After the fix operator_ai/state_answers.py answers these from the database and the thread's own messages before any planning.
Over HTTP, with the model ON and stubbed to give the audit's wrong answers: each reply must match the API instead."""
import json, re
from operator_ai import agent_schedules as AS, db, sites
from tests.audit596_kit import A, client, kinds, lazy, me, model, turn
SA = lazy("state_answers")   # a new module: each test fails on its own item at 596beae5

WRONG = "You don't have a number for that in the sources [S4]. Typical is 10 for $60k at $6k each [S3], about $20K/month."


def _ok(m):
    assert not re.search(r"\[S\d+\]", m["text"]), m["text"]                 # no library markers on an app-state answer
    assert "card:sources" not in kinds(m), kinds(m)
    assert "$60k" not in m["text"] and "sources don't cover" not in m["text"] and "isn't tracked in the sources" not in m["text"], m["text"]


def test_state_questions_use_app_state(monkeypatch):
    o = client("owner"); uo = me(o)
    calls = model(monkeypatch, reply=WRONG, plan={"action": "tools", "say": "", "calls": [{"tool": "coach", "question": "x"}]})
    for s in AS.items(uo["username"]): AS.delete(uo["username"], s["id"])
    for nm, msg in (("Jane Smith", "Do you treat lower back pain?"), ("Tom Reed", "How much is the assessment?"), ("Priya Patel", "Can I come on Saturdays?")):
        assert o.post("/api/leads", json={"name": nm, "email": nm.split()[0].lower() + "@example.com", "message": msg}).status_code == 200

    # leads: the number the API gives
    total = o.get("/api/leads").json()["total"]; assert total >= 3
    n0 = len(calls); tid, m = turn(o, "How many leads do I have?")
    _ok(m); assert f"You have {total} lead" in m["text"], m["text"]
    assert len(calls) == n0, "an app-state answer needs no model call"

    # schedules: what the schedules API lists
    with db.use(db.DB): AS.create(uo, AS.parse("Every Monday at 9am send me my numbers summary"), tid)
    api = o.get(f"{A}/schedules").json()["items"]
    _, m = turn(o, "What have you scheduled for me?", tid)
    _ok(m); assert all(s["title"] in m["text"] for s in api) and f"You have {len(api)} schedule" in m["text"] and "Monday" in m["text"], m["text"]

    # budget: the credits / ledger state, never "not in the sources"
    _, m = turn(o, "How much AI budget is left?", tid)
    _ok(m)
    cr = o.get("/api/credits").json()
    if cr.get("charged"): assert f"{float(cr.get('available', cr.get('balance')) or 0):,.0f} credits" in m["text"], m["text"]
    else: assert "isn't charged credits" in m["text"], m["text"]

    # total maximum spend: the budget typed in THIS chat x the days asked (was "$20K/month")
    tid2, _ = turn(o, "I want to test Meta ads at £5/day for my back pain assessment")
    _, m = turn(o, "What's the total maximum spend over 7 days?", tid2)
    _ok(m); assert "£35" in m["text"] and "£5" in m["text"] and "20K" not in m["text"] and "$" not in m["text"], m["text"]

    # has she paid: what is recorded for the lead this chat is about, nothing invented
    tid3, _ = turn(o, "Jane Smith enquired about the back pain assessment yesterday")
    _, m = turn(o, "Has she paid?", tid3)
    _ok(m); assert "No payment from Jane Smith is recorded" in m["text"], m["text"]

    # is it live / what's blocking it: this chat's page, from its stored state
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False); monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    tid4, _ = turn(o, "hello")
    with db.use(db.DB): s = sites.build("landing", uo, "# Back pain class\n\nA landing page.", "Back pain landing page", thread_id=tid4)
    _, m = turn(o, "Is it live?", tid4)
    _ok(m); assert m["text"].startswith("No:") and "private draft" in m["text"] and "Back pain landing page" in m["text"], m["text"]
    with db.use(db.DB): assert not sites._meta(s["slug"]).get("published")       # the question changed nothing
    _, m = turn(o, "What's blocking it right now?", tid4)
    _ok(m); assert "Back pain landing page" in m["text"] and ("Nothing is blocking" in m["text"] or "can't go live yet" in m["text"]), m["text"]
    _, m = turn(o, "Publish it.", tid4)                                           # now a card is waiting
    _, m = turn(o, "What's blocking it right now?", tid4)
    _ok(m); assert "waiting for approval" in m["text"] and "taps Approve" in m["text"], m["text"]
    _, m = turn(o, "Is it live?", tid4)
    _ok(m); assert m["text"].startswith("No:") and "waiting for the workspace owner's tap" in m["text"], m["text"]

    # New York: 7pm UK is 2pm in New York
    tid5, _ = turn(o, "My taster workshop starts at 7pm UK time on Thursday")
    _, m = turn(o, "What time does it start for someone in New York?", tid5)
    _ok(m); assert "7pm UK time is 2pm in New York" in m["text"], m["text"]

    # what sources did you use: the research sources of the last answer, not the library's S1-S5
    tid6, _ = turn(o, "hi")
    with db.use(db.DB):
        row = db.q("SELECT id, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (tid6,), one=True)
        mm = json.loads(row["meta"] or "{}")
        mm["events"] = (mm.get("events") or []) + [{"t": "card", "kind": "sources", "items": [
            {"title": "NHS: Back pain", "url": "https://www.nhs.uk/conditions/back-pain/"}, {"title": "NICE guideline NG59", "url": "https://www.nice.org.uk/guidance/ng59"}]}]
        db.x("UPDATE messages SET meta=? WHERE id=?", (json.dumps(mm), row["id"]))
    _, m = turn(o, "What sources did you use?", tid6)
    assert not re.search(r"\[S\d+\]", m["text"]) and "https://www.nhs.uk/conditions/back-pain/" in m["text"] and "NICE guideline NG59" in m["text"], m["text"]


def test_thread_recall_from_messages(monkeypatch):
    o = client("owner")
    model(monkeypatch, reply="You asked me to remove the fork in the road slide from your webinar deck [S1].",
          plan={"action": "reply", "reply": "Noted, I have updated the message."})
    tid, _ = turn(o, "Draft a reminder message for my Saturday back pain class")
    for t in ("Add where to park", "Make it warmer", "Add what to bring", "Remove the parking bit", "Make it shorter"):
        turn(o, t, tid)
    _, m = turn(o, "What did I ask you to remove?", tid)
    assert "parking" in m["text"].lower(), m["text"]
    assert "fork in the road" not in m["text"] and not re.search(r"\[S\d+\]", m["text"]) and "card:sources" not in kinds(m), m["text"]
    _, m = turn(o, "What did I ask you to add?", tid)
    assert "what to bring" in m["text"].lower() and "park" in m["text"].lower(), m["text"]
    tid2, _ = turn(o, "hello")
    _, m = turn(o, "What did I ask you to remove?", tid2)
    assert "haven't asked me to remove anything" in m["text"], m["text"]


def test_state_router_leaves_real_questions_alone():
    u = {"username": "x", "role": "owner"}
    for t in ("How do I get more leads?", "What should I schedule for my launch week?", "How many leads should I aim for each week?",
              "Is it worth running ads at £5 a day?", "What time should I post?", "What is a good ad budget?"):
        assert SA.answer(t, None, u) is None, t
