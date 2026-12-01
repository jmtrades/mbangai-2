"""Audit of 596beae5, HIGH 4 (follow-up turns lose the object) and the schedule half of BLOCKER 2 ("Pause it for Christmas week").

On 596beae5: "Change it to Fridays at 4pm" went to ops_practice_plan; "Make the second one shorter" got "Which piece?"; "Now make it
every Monday" created a schedule titled "**Now make it**"; "Make the hook stronger" after a VSL and "Make the headline shorter" after a
creative got "Tell me the core topic"; "Add that cancellations need 24 hours notice" (assistant) and "Change month 3 to focus on
referrals" (scaling plan) got "Which piece?"; "Tag Tom Reed as price-sensitive in the CRM" got "Tell me what you want built";
"Pause it for Christmas week." was answered "Done… paused… resumes 30 Dec" with nothing changed.

After the fix operator_ai/thread_followups.py resolves it / that / the second one / the headline against this thread's last
deliverable, card or schedule. Over HTTP; the model is stubbed (ON) for the edits that need it and OFF for the rest."""
import datetime as dt, json
from operator_ai import agent, agent_assistants as AA, agent_schedules as AS, db, mbang, scaling_plan as SP
from tests.audit596_kit import A, cards, client, kinds, lazy, me, model, model_off, turn
TF = lazy("thread_followups")   # a new module: each test fails on its own item at 596beae5

VSL = "# VSL script\n\n## Hook\nYour back hurts every morning and you have tried everything.\n\n## Problem\nStretching alone has not fixed it.\n\n## Offer\nA back pain assessment.\n\n## Close\nBook your assessment."
EMAILS = ("# Three emails\n\n## Email 1\nSubject: Welcome\n\nThanks for getting in touch about your back.\n\n## Email 2\nSubject: What to expect\n\n"
          "Here is a long and rambling second email that goes on and on about what happens at the assessment and then repeats it.\n\n## Email 3\nSubject: Ready?\n\nBook when you are ready.")


def _dels(c):
    j = c.get("/api/mbang/deliverables").json()
    return j.get("items") if isinstance(j, dict) else j

def _save(user, skill, title, request, md):
    with db.use(db.DB): return mbang.save(user["username"], skill, title, request, md, [], {"ai": True}, None, bool(db.is_demo_db()))

def _in_thread(c, tid, did):
    """Put an existing deliverable on the chat's last assistant message, as a build turn does."""
    with db.use(db.DB):
        row = db.q("SELECT id, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (tid,), one=True)
        d = agent._dl(did, None); m = json.loads(row["meta"] or "{}")
        m["deliverables"] = (m.get("deliverables") or []) + [d]; m["events"] = (m.get("events") or []) + [{"t": "deliverable", **d}]
        db.x("UPDATE messages SET meta=? WHERE id=?", (json.dumps(m, default=str), row["id"]))


def test_followup_turns_edit_prior_artefact(monkeypatch):
    o = client("owner"); uo = me(o)
    for s in AS.items(uo["username"]): AS.delete(uo["username"], s["id"])

    # ---- a schedule: "Change it to Fridays at 4pm" changes THAT schedule (new version, same title), never a practice plan
    model_off(monkeypatch)
    tid, m = turn(o, "Every Monday at 9am send me my numbers summary")
    s0 = o.get(f"{A}/schedules").json()["items"]; assert len(s0) == 1 and "Monday" in s0[0]["label"]
    _, m = turn(o, "Change it to Fridays at 4pm", tid)
    s1 = o.get(f"{A}/schedules").json()["items"]
    assert len(s1) == 1 and s1[0]["id"] == s0[0]["id"] and s1[0]["title"] == s0[0]["title"], s1          # the parent's title, not a new schedule
    assert "Friday" in s1[0]["label"] and "16:00" in s1[0]["label"] and s1[0]["version"] == 2, s1[0]
    assert dt.datetime.fromtimestamp(s1[0]["next_run"], AS.TZ).weekday() == 4
    assert "practice plan" not in m["text"].lower() and "card:schedule" in kinds(m)

    # ---- blocker 2: "Pause it for Christmas week." runs the schedule tool; the claim and the API state agree
    _, m = turn(o, "Pause it for Christmas week.", tid)
    s2 = o.get(f"{A}/schedules").json()["items"][0]
    assert s2["paused"] and "Christmas week" in s2["paused"][0]["label"], s2
    a, b = (dt.datetime.fromtimestamp(s2["paused"][0][k], AS.TZ) for k in ("from", "to"))
    assert a.weekday() == 0 and (b - a).days == 7 and a.date() <= dt.date(a.year, 12, 25) < b.date()       # the Mon-Sun week holding 25 December
    nxt = dt.datetime.fromtimestamp(s2["next_run"], AS.TZ)
    assert not (a <= nxt < b), "a run is still planned inside the pause window"
    assert "Paused" in m["text"] and "resumes 30 Dec" not in m["text"]
    assert a.strftime("%d %b %Y") in m["text"]                                                              # the exact dates are said
    w = TF.window("pause it for Christmas week", now=dt.datetime(2026, 12, 1, 12, 0, tzinfo=AS.TZ).timestamp())
    assert dt.datetime.fromtimestamp(w[0], AS.TZ).date() == dt.date(2026, 12, 21) and dt.datetime.fromtimestamp(w[1], AS.TZ).date() == dt.date(2026, 12, 28)
    _, m = turn(o, "Resume it", tid)
    assert o.get(f"{A}/schedules").json()["items"][0]["paused"] == [] and "Resumed" in m["text"]

    # ---- "Now make it every Monday" after a piece: a schedule titled from the parent, never "**Now make it**"
    tid2, _ = turn(o, "hello")
    d_hooks = _save(uo, "content", "Five hooks for the back pain class", "Give me 5 hooks for my back pain class", "# Hooks\n\n1. Still stiff every morning?\n2. Your desk is not the problem.\n")
    _in_thread(o, tid2, d_hooks)
    n0 = len(o.get(f"{A}/schedules").json()["items"])
    _, m = turn(o, "Now make it every Monday", tid2)
    new = [s for s in o.get(f"{A}/schedules").json()["items"] if s["id"] != s0[0]["id"]]
    assert len(new) == 1 and len(o.get(f"{A}/schedules").json()["items"]) == n0 + 1
    assert new[0]["title"] == "Five hooks for the back pain class" and "Now make it" not in new[0]["title"] and "Monday" in new[0]["label"], new[0]
    assert "**Now make it**" not in m["text"]

    # ---- a deliverable: "Make the hook stronger" after a VSL edits the VSL (model ON, as the edit needs it)
    tid3, _ = turn(o, "hello again")
    d_vsl = _save(uo, "vsl", "VSL script for the back pain assessment", "Write a VSL for my back pain assessment", VSL)
    _in_thread(o, tid3, d_vsl)
    stronger = VSL.replace("Your back hurts every morning and you have tried everything.", "Every morning your back decides how your day goes. That stops here.")
    model(monkeypatch, reply="The hook is stronger now.", chat=lambda s, u, j: ({"edits": [{"find": "Your back hurts every morning and you have tried everything.",
                                                                                         "replace": "Every morning your back decides how your day goes. That stops here."}], "summary": "Stronger hook"} if j else stronger))
    before = {d["id"] for d in _dels(o)}
    _, m = turn(o, "Make the hook stronger", tid3)
    assert "Tell me the core topic" not in m["text"] and "Which piece" not in m["text"], m["text"]
    made = [d for d in _dels(o) if d["id"] not in before]
    assert len(made) == 1, (kinds(m), m["text"])
    with db.use(db.DB): nv = mbang.deliverable(made[0]["id"])
    assert (nv["meta"].get("parent") == d_vsl or nv["meta"].get("edited_from") == d_vsl) and nv["meta"].get("version", 2) >= 2           # a new version of THAT piece
    assert "VSL script for the back pain assessment" in nv["title"]                                                                  # the title comes from the parent
    assert "That stops here" in nv["markdown"]

    # ---- "Make the second one shorter" after three emails: the same piece, pointed at the second item, not "Which piece?"
    tid4, _ = turn(o, "hi")
    d_em = _save(uo, "outreach", "Three follow-up emails", "Write 3 follow-up emails", EMAILS)
    _in_thread(o, tid4, d_em)
    seen = []
    def _chat(s, u, j):
        seen.append(u)
        if j: return {"edits": [{"find": "Here is a long and rambling second email that goes on and on about what happens at the assessment and then repeats it.",
                                 "replace": "Here is what happens at your assessment."}], "summary": "Shorter second email"}
        return EMAILS.replace("Here is a long and rambling second email that goes on and on about what happens at the assessment and then repeats it.", "Here is what happens at your assessment.")
    model(monkeypatch, reply="The second email is shorter.", chat=_chat)
    before = {d["id"] for d in _dels(o)}
    _, m = turn(o, "Make the second one shorter", tid4)
    assert "Which piece" not in m["text"], m["text"]
    made = [d for d in _dels(o) if d["id"] not in before]; assert len(made) == 1
    with db.use(db.DB): nv = mbang.deliverable(made[0]["id"])
    assert "Three follow-up emails" in nv["title"] and "Here is what happens at your assessment." in nv["markdown"] and "Thanks for getting in touch" in nv["markdown"]
    assert any("second item" in x for x in seen), "the edit was not pointed at the second item"

    # ---- an assistant: "Add that cancellations need 24 hours notice" adds the rule to THAT assistant
    model_off(monkeypatch)
    tid5, m = turn(o, "Create an assistant called Front Desk that answers patient questions about appointments")
    a0 = [c["assistant"] for c in cards(m, "assistant")]
    assert a0, (kinds(m), m["text"])
    _, m = turn(o, "Add that cancellations need 24 hours notice", tid5)
    assert "Which piece" not in m["text"], m["text"]
    with db.use(db.DB): a1 = AA.get(uo["username"], a0[0]["id"])
    assert "cancellations need 24 hours notice" in a1["instructions"].lower() and a1["name"] == a0[0]["name"] and a1["version"] == 2 and a1["versions"]

    # ---- a scaling plan: "Change month 3 to focus on referrals" changes weeks 9-12 of THAT plan
    with db.use(db.DB):
        pl = SP.create(uo["username"], {"revenue": 8000, "goal": 16000, "price": 400, "leads": 60, "calls": 30, "show": 70, "close": 30, "ad_spend": 500}, [])
    tid6, _ = turn(o, "hey")
    with db.use(db.DB):
        row = db.q("SELECT id, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (tid6,), one=True)
        mm = json.loads(row["meta"] or "{}"); mm["events"] = (mm.get("events") or []) + [{"t": "card", "kind": "scaling_plan", "plan": pl}]
        db.x("UPDATE messages SET meta=? WHERE id=?", (json.dumps(mm, default=str), row["id"]))
    _, m = turn(o, "Change month 3 to focus on referrals", tid6)
    assert "Which piece" not in m["text"], m["text"]
    with db.use(db.DB): p2 = SP.get(uo["username"])
    assert all(w["focus"] == "Referrals" for w in p2["weeks"] if 9 <= w["week"] <= 12) and all(w["focus"] != "Referrals" for w in p2["weeks"] if w["week"] < 9)
    assert p2["version"] == 2 and p2["versions"] and "scaling plan" in m["text"]

    # ---- "Tag Tom Reed as price-sensitive in the CRM" tags the stored lead; it is not a build request
    r = o.post("/api/leads", json={"name": "Tom Reed", "email": "tom.reed@example.com", "message": "How much is the assessment?"})
    assert r.status_code == 200, r.text
    _, m = turn(o, "Tag Tom Reed as price-sensitive in the CRM")
    assert "Tell me what you want built" not in m["text"] and "price-sensitive" in m["text"], m["text"]
    with db.use(db.DB):
        lead = db.q("SELECT id FROM leads WHERE name='Tom Reed' ORDER BY id DESC LIMIT 1", one=True)
        assert [r["tag"] for r in db.q("SELECT tag FROM lead_tags WHERE lead_id=?", (lead["id"],))] == ["price-sensitive"]
    _, m = turn(o, "Tag Nobody Atall as vip in the CRM")
    assert "Nothing was tagged" in m["text"]


def test_followup_resolver_unit():
    for t in ("Change it to Fridays at 4pm", "Make the second one shorter", "Now make it every Monday", "Make the hook stronger", "Make the headline shorter",
              "Add that cancellations need 24 hours notice", "Change month 3 to focus on referrals", "Pause it for Christmas week.", "Actually make it 11am instead."):
        assert TF.is_followup(t), t
    for t in ("Write me a VSL for my back pain class", "Make me 5 hooks", "How do I change the headline?", "Build my webinar", "Give me a new offer"):
        assert not TF.is_followup(t), t
    assert TF.ordinal("Make the second one shorter") == 1 and TF.ordinal("Make post 2 a carousel") == 1 and TF.ordinal("shorten the last one") == -1
    assert TF.route("Make the hook stronger", None, {"username": "x", "role": "owner"}) is None      # no chat, nothing to follow up on


def test_followup_after_a_creative_remakes_that_creative(monkeypatch):
    """'Make the headline shorter' after an ad creative goes to the creative it follows (it used to get 'Tell me the core topic')."""
    o = client("owner"); model_off(monkeypatch)
    tid, _ = turn(o, "hello")
    with db.use(db.DB):
        row = db.q("SELECT id, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (tid,), one=True)
        mm = json.loads(row["meta"] or "{}")
        mm["events"] = (mm.get("events") or []) + [{"t": "card", "kind": "creative", "job": {"id": "job_abc123", "kind": "image", "prompt": "Ad image for the back pain assessment"},
                                                    "headline": "Wake up without the stiff lower back that ruins your morning", "angle": "morning stiffness"}]
        db.x("UPDATE messages SET meta=? WHERE id=?", (json.dumps(mm), row["id"]))
        a = TF.last_artefact(tid)
        assert a["type"] == "creative" and a["job"]["id"] == "job_abc123"
        p, how = TF.route("Make the headline shorter", tid, me(o))
    call = p["calls"][0]
    assert how == "followup" and call["tool"] == "creative_edit" and call["parent"]["headline"].startswith("Wake up without")
    seen = {}
    monkeypatch.setattr(agent, "t_creative", lambda turn, sid, c, user: seen.update(c) or {"tool": "creative", "status": "rendering", "kind": c["kind"]})
    _, m = turn(o, "Make the headline shorter", tid)
    assert "Tell me the core topic" not in m["text"]
    assert seen.get("parent_job") == "job_abc123" and "Make the headline shorter" in seen["prompt"] and "Wake up without" in seen["prompt"]
