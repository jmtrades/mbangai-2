"""Audit of 596beae5, items 5, 10, 11 and 13 (leads, stored facts, who the business is, patient follow-ups).

5.  Chat ignored stored leads: "Who's the call with?" for Jane Smith, "paste the notes" for a qualify ask, "drafted nothing: 3 recent
    contact" for leads added minutes earlier, and intent nobody recorded ("explicitly asked about booking", a price question called vague).
10. Content invented from material never provided: "Most business owners I speak to…", "solved it for hundreds of patients", a carousel
    that "pulls directly from your blog" when no blog was given, follow-ups about "the details I sent over" and an invented programme.
11. A lead's name used as the business or the sender ("…for Jane Smith Physiotherapy", signed "Jane Smith Physiotherapist" /
    "Jane Smith Ffisiotherapydd"), and a plan-only ask told to connect an account first.
13. Day 3/7/14 patient booking follow-ups held by the agency opener rule and by their own "Re:" subject; a held item approved with 200.

Over HTTP through /api/mbang/agent/threads with the model stubbed to return the transcripts the audit quoted (and with the model off
where a deterministic path exists)."""
import json, time
from operator_ai import db
from tests.audit596_kit import cards, client, kinds, model, model_off, turn

JANE_NOTE = "Enquiry via the website form. Lower back pain for about six weeks after gardening. She has not asked about booking or prices yet; wants to know if physio helps with sciatica."
TOM_NOTE = "Runner with a sore knee. Asked: how much is an initial assessment and how much are follow-up sessions?"
CLINIC = {"business_name": "Riverside Physio", "niche": "physiotherapy clinic", "offer": "Free back pain assessment", "avatar": "adults with lower back pain", "currency": "GBP"}


def _clinic(c, **over):
    r = c.put("/api/profile", json={"data": {**CLINIC, **over}}); assert r.status_code == 200, r.text


def _leads(c):
    out = []
    for name, email, note in (("Jane Smith", "jane.smith@example.com", JANE_NOTE), ("Tom Reed", "tom.reed@example.com", TOM_NOTE)):
        r = c.post("/api/leads", json={"name": name, "email": email, "notes": note, "message": note, "source": "website form"})
        assert r.status_code == 200, r.text
        out.append(r.json()["lead"])
    return out


def _lead_row(lid):
    with db.use(db.DB): return db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)


def _queue_since(ids):
    with db.use(db.DB): rows = db.q("SELECT id, agent, kind, recipient, subject, body, status, meta FROM queue ORDER BY id")
    return [r for r in rows if r["id"] not in ids]


def _qids():
    with db.use(db.DB): return {r["id"] for r in db.q("SELECT id FROM queue")}


def _deliverables_since(n):
    with db.use(db.DB): return db.q("SELECT id, title, skill, markdown FROM deliverables WHERE id>? ORDER BY id", (n,))


def _last_deliverable():
    with db.use(db.DB): return (db.q("SELECT COALESCE(MAX(id),0) n FROM deliverables", one=True) or {}).get("n") or 0


# ----------------------------------------------------------------------------------------------------------------- item 5
ASKED_BACK = "Who's the call with? Paste the notes for Jane and Tom here and I'll qualify them."
INVENTED_INTENT = "Jane Smith explicitly asked about booking, so treat her as hot and ring her first. Tom Reed's price question is vague, so park him for now."


def test_chat_resolves_named_leads(monkeypatch):
    o = client("owner"); _clinic(o); jane, tom = _leads(o)
    from operator_ai import lead_lookup as LL, lead_followups as LF
    for mode in ("model", "off"):
        if mode == "model": model(monkeypatch, reply=ASKED_BACK)                      # what the model answered on 596beae5
        else: model_off(monkeypatch)
        # (a) booking: the stored lead is resolved, never asked for
        for ask in ("Book Jane Smith in for an initial assessment on Friday at 10am", "book a call with jane smith tomorrow at 3pm"):
            q0 = _qids()
            tid, m = turn(o, ask)
            low = m["text"].lower()
            assert "who's the call with" not in low and "who is the call with" not in low, (mode, ask, m["text"])
            assert "what do you want me to build" not in low, (mode, ask, m["text"])
            seen = json.dumps(cards(m), default=str) + json.dumps([dict(r) for r in _queue_since(q0)], default=str) + m["text"]
            assert "jane.smith@example.com" in seen or "Jane" in m["text"], (mode, ask, m["text"], kinds(m))
            assert "jane.smith@example.com" in seen, (mode, ask, "the booking is for the stored lead's own address", m["text"], kinds(m))
        # (b) qualify both from the notes already stored
        tid, m = turn(o, "Qualify Jane Smith and Tom Reed from their enquiry notes")
        text, low = m["text"], m["text"].lower()
        assert "paste" not in low, (mode, text)
        assert "Jane Smith" in text and "Tom Reed" in text, (mode, text)
        assert "has not asked about booking or prices yet" in text, (mode, "Jane's recorded note is quoted", text)
        assert "how much is an initial assessment" in text, (mode, "Tom's recorded price question is quoted", text)
        assert "explicitly asked about booking" not in low and "vague" not in low, (mode, text)
        jane_part = text[text.index("Jane Smith"):text.index("Tom Reed")]
        assert "Asked about booking" not in jane_part and "Has not asked to book" in jane_part, (mode, jane_part)
        assert "clear price question" in text[text.index("Tom Reed"):], (mode, text)
        got = {c["lead_id"] for c in cards(m, "lead")}
        assert {jane["id"], tom["id"]} <= got, (mode, got, kinds(m))
        for l in (jane, tom):
            row = _lead_row(l["id"])
            assert row["tier"] and row["score"] is not None and "qualification" in (row["answers"] or ""), row
            assert JANE_NOTE[:40] in row["message"] or TOM_NOTE[:40] in row["message"]          # the record itself is untouched
    # (d) the model states intent nobody recorded: the reply quotes the record instead
    model(monkeypatch, reply=INVENTED_INTENT)
    for ask in ("Summarise Jane Smith and Tom Reed for my receptionist", "What did Jane Smith and Tom Reed ask about?"):
        tid, m = turn(o, ask)
        low = m["text"].lower()
        assert "explicitly asked about booking" not in low, (ask, m["text"])
        assert "vague" not in low, (ask, m["text"])
        assert "has not asked about booking or prices yet" in m["text"] and "how much is an initial assessment" in m["text"], (ask, m["text"])
    with db.use(db.DB):
        rj = LL.read(_lead_row(jane["id"])); rt = LL.read(_lead_row(tom["id"]))
        assert not rj["booking"] and not rj["price"] and rj["no_booking"] and rj["question"], rj
        assert rt["price"] and not rt["no_price"], rt
        assert [l["id"] for l in LL.named("qualify JANE SMITH and tom reed please")] == [jane["id"], tom["id"]]
        assert LL.named("Jane asked about Smith and Sons") == [] and LL.named("tom is reedy") == []
    # (c) follow-ups: a lead added minutes ago has never been contacted; that is not "recent contact"
    for mode in ("model", "off"):
        if mode == "model": model(monkeypatch, reply="I checked 3 open leads and drafted nothing: 3 recent contact.")
        else: model_off(monkeypatch)
        tid, m = turn(o, "Follow up with my leads")
        assert "recent contact" not in m["text"].lower(), (mode, m["text"])
        assert "never contacted" in m["text"].lower() and "first message" in m["text"].lower(), (mode, m["text"])   # the real reason, and what to do about it
        with db.use(db.DB):
            for l in (jane, tom):
                row = _lead_row(l["id"])
                assert LL.last_outbound(row) is None, "nothing was ever sent to them"
                assert LF.last_contact(row, LF._rows_for(l["id"])) == 0, "the day a lead was added is not contact"
                assert LF.draft(row, 3, recent_cut=time.time() - 3 * 86400).get("held") == "never_contacted"
    with db.use(db.DB):   # an enquiry left unanswered for 9 days is due for a follow-up, as before: neither "recent" nor "new"
        old = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,?,?,0)",
                   ("Ann Older", "ann.older@example.com", "website form", "Asked about knee pain.", "{}", "new", time.time() - 9 * 86400))
        assert LF.draft(_lead_row(old), 3, recent_cut=time.time() - 3 * 86400).get("held") not in ("recent_contact", "never_contacted")
    # ...and a real outbound message IS contact: after one is sent, the lead is held as recently contacted
    with db.use(db.DB):
        qid = db.enqueue(None, "followup", "first message", "email", tom["email"], "Your question about prices", "Hi Tom, an initial assessment is the first step.",
                         meta={"lead_id": tom["id"], "prospect_facing": True, "prior_contact": "they enquired"})
        db.x("UPDATE queue SET status='sent', decided=? WHERE id=?", (time.time(), qid))
        row = _lead_row(tom["id"])
        assert LL.last_outbound(row) and LF.last_contact(row, LF._rows_for(tom["id"])) > time.time() - 60
        assert LF.draft(row, 3, recent_cut=time.time() - 3 * 86400).get("held") == "recent_contact"


# ----------------------------------------------------------------------------------------------------------------- item 10
VSL = ("Most business owners I speak to tell me they are stuck with back pain that keeps coming back. I've been there with them, and we've solved it for hundreds of patients. "
       "Book your free back pain assessment today.")
ASKS_FOR_BLOG = "Happy to. Paste the blog post you want repurposed and I'll turn it into five posts."
CAROUSEL = "Done. Post 2 is now a 6-slide carousel that pulls directly from your blog, using the three tips you shared in it. Slide 1 is the hook."
FOLLOW_UP = ("Hi Jane,\n\nJust checking you saw the details I sent over about our back pain relief programme. "
             "A free back pain assessment is the first step if your back is still sore.\n\nKind regards,\nRiverside Physio")


def _writer(doc):
    """The planner answers with a plain reply; the document writer (REQUEST / ASSET + THEIR BUSINESS) answers with `doc`."""
    md = "\n\n".join(f"## {s['heading']}\n{s['body']}" for s in doc["sections"])
    full = {**doc, "markdown": md + ("\n\nBook your free back pain assessment at the clinic this week." * 4 if len(md) < 260 else "")}   # the role writers return {"title", "markdown"}
    def chat(system, user, json_mode):
        if json_mode and (user.startswith("ASSET:") or "THEIR BUSINESS:" in user or "BUSINESS:" in user[:400]): return full
        return None
    return chat


def test_no_claims_without_member_facts(monkeypatch):
    o = client("owner"); _clinic(o); jane, tom = _leads(o)
    # (1) a VSL: first-person experience and a counted result the member never gave
    d0 = _last_deliverable()
    model(monkeypatch, reply="Your VSL script is below. " + VSL,
          chat=_writer({"title": "VSL script: free back pain assessment", "sections": [{"heading": "Hook", "body": VSL}, {"heading": "Close", "body": "Book your free back pain assessment today."}]}))
    tid, m = turn(o, "Write a VSL script for my free back pain assessment")
    docs = _deliverables_since(d0)
    assert docs, (kinds(m), m["text"])
    for text in [m["text"]] + [d["markdown"] for d in docs]:
        low = text.lower()
        assert "i speak to" not in low and "i've been there" not in low, text[:1500]
        assert "hundreds of patients" not in low and "solved it for" not in low, text[:1500]
    assert any("[your own experience here" in d["markdown"] for d in docs), docs[0]["markdown"][:1500]      # a slot, not a made-up line
    assert any("free back pain assessment" in d["markdown"].lower() for d in docs)                           # what IS on file stays
    # ...and the same sentence stays when the member said it themselves
    said = "Write a VSL script. For the record: over 12 years we've solved it for hundreds of patients at the clinic."
    d1 = _last_deliverable()
    tid2, m2 = turn(o, said)
    kept = _deliverables_since(d1)
    assert any("solved it for hundreds of patients" in d["markdown"] for d in kept), [d["markdown"][:800] for d in kept]

    # (2) repurpose: no blog was ever provided, so nothing "pulls directly from your blog"
    model(monkeypatch, reply=ASKS_FOR_BLOG)
    tid, m = turn(o, "Repurpose my latest blog into 5 social posts")
    assert "paste" in m["text"].lower()                                                                    # asking for it is right
    d2 = _last_deliverable()
    model(monkeypatch, reply=CAROUSEL, chat=_writer({"title": "Post 2 carousel", "sections": [{"heading": "Slides", "body": "Slide 1: the hook. This carousel pulls directly from your blog and the three tips you shared in it."}]}))
    tid, m = turn(o, "Make post 2 a carousel", tid)
    for text in [m["text"]] + [d["markdown"] for d in _deliverables_since(d2)]:
        low = text.lower()
        assert "pulls directly from your blog" not in low and "tips you shared" not in low, text[:1500]
    assert "don't have your blog" in m["text"].lower() and "paste" in m["text"].lower(), m["text"]          # it asks instead
    # ...and when the member DID paste the blog, saying so is true and stays
    blog = "Here is my blog post. " + " ".join(f"Tip {i}: keep moving gently and build up walking a little each day, because rest alone rarely settles lower back pain." for i in range(1, 6))
    model(monkeypatch, reply=ASKS_FOR_BLOG)
    tid3, _ = turn(o, "Repurpose this blog into 5 social posts. " + blog)
    model(monkeypatch, reply=CAROUSEL)
    _, m3 = turn(o, "Make post 2 a carousel", tid3)
    assert "pulls directly from your blog" in m3["text"], m3["text"]

    # (2b) round on 53d72055, C-5, the tester's exact pair: the carousel's caption and steps claimed the blog, in course voice
    model(monkeypatch, reply=ASKS_FOR_BLOG)
    tid5, m = turn(o, "Turn my blog post about desk posture into five social posts")
    assert "paste" in m["text"].lower()
    d5 = _last_deliverable()
    C5 = ("Listen. [paste your blog here: this was written without it]\n\nSlide 2: three desk posture fixes.\n\n"
          "Caption: Turned my blog post on desk posture into this simple carousel for you. Save it for later.\n\n"
          "Steps:\n1. Add images from the blog post to slides 2 to 4.\n2. Post it on Tuesday morning. Let's go.")
    model(monkeypatch, reply="Here is the carousel outline for post 2. Turned my blog post on desk posture into this simple carousel for you.",
          chat=_writer({"title": "Carousel Outline for Post 2", "sections": [{"heading": "Carousel", "body": C5}]}))
    _, m = turn(o, "Make post 2 a carousel outline.", tid5)
    made5 = _deliverables_since(d5)
    assert made5, (kinds(m), m["text"])
    for text in [m["text"]] + [d["markdown"] for d in made5]:
        low = text.lower()
        assert "turned my blog post" not in low and "images from the blog post" not in low, text[:1500]       # never claims the source was used
    for d in made5:
        assert "Listen." not in d["markdown"] and "Let's go." not in d["markdown"], d["markdown"][:1500]       # no coach-voice interjections in member copy
        assert d["markdown"].count("[paste your blog") >= 2, d["markdown"][:1500]                              # placeholders where the claims were
        assert "Slide 2: three desk posture fixes." in d["markdown"] and "Post it on Tuesday morning." in d["markdown"]   # the rest is kept
    from operator_ai import member_facts as MF
    assert MF.coach_voice("Listen. Here is the plan.", "I always open with: Listen. Then the point.") == "Listen. Here is the plan."   # the member's own voice stays
    keep = "Write a blog post about desk posture and share a link to the blog post in your bio."
    assert MF.unprovided_material(keep, False, "deliverable") == keep                                         # writing a blog post is not a claim about one

    # (3) lead follow-ups: nothing was ever sent to Jane, and there is no "back pain relief programme" on file
    q0 = _qids()
    r = o.post("/api/inbox/draft", json={"lead_id": jane["id"], "subject": "Your back", "body": FOLLOW_UP}); assert r.status_code == 200, r.text
    model(monkeypatch, reply="Here is the follow-up for Jane Smith:\n\n" + FOLLOW_UP,
          chat=lambda s, u, j: ({"opener": FOLLOW_UP, "followups": [FOLLOW_UP, FOLLOW_UP, FOLLOW_UP], "reply": FOLLOW_UP, "body": FOLLOW_UP, "subject": "Your back"} if j and "LEAD" in u else None))
    r = o.post(f"/api/leads/{tom['id']}/outreach", json={}); assert r.status_code == 200, r.text
    tid, m = turn(o, "Write Jane Smith a follow-up message I can send her")
    new = _queue_since(q0)
    assert new, "the draft is queued"
    for text in [m["text"]] + [f"{r['subject']}\n{r['body']}" for r in new]:
        low = text.lower()
        assert "details i sent over" not in low and "i sent over" not in low, text
        assert "back pain relief programme" not in low, text
    mine = [r for r in new if "Your back" in r["subject"]][0]
    assert "free back pain assessment" in mine["body"].lower() and mine["body"].startswith("Hi Jane"), mine["body"]   # the true part of the draft stays
    # ...once something really has been sent to her, "the details I sent over" is a fact and stays
    with db.use(db.DB):
        sent = db.enqueue(None, "followup", "first message", "email", jane["email"], "Details", "Hi Jane, here are the details of the assessment.", meta={"lead_id": jane["id"], "prospect_facing": True, "prior_contact": "she enquired"})
        db.x("UPDATE queue SET status='sent', decided=? WHERE id=?", (time.time(), sent))
    r = o.post("/api/inbox/draft", json={"lead_id": jane["id"], "subject": "Checking in", "body": "Hi Jane,\n\nJust checking you saw the details I sent over.\n\nRiverside Physio"})
    assert r.status_code == 200 and "the details I sent over" in r.json()["draft"]["body"], r.text


# ----------------------------------------------------------------------------------------------------------------- item 11
SIGNED_EN = "Hi Jane,\n\nWelcome to the clinic. Your first appointment is a free back pain assessment.\n\nKind regards,\nJane Smith\nPhysiotherapist"
SIGNED_CY = "Annwyl Jane,\n\nCroeso i'r clinig. Asesiad poen cefn am ddim yw eich apwyntiad cyntaf.\n\nCofion cynnes,\nJane Smith\nFfisiotherapydd"
CONNECT_FIRST = "Before I plan your posts, connect your Instagram or Facebook account in Connections so I can schedule them."


def _no_lead_as_business(text, where):
    low = text.lower()
    assert "jane smith physiotherapy" not in low, (where, text[:1500])
    assert "jane smith physiotherapist" not in low and "jane smith ffisiotherapydd" not in low, (where, text[:1500])
    assert not __import__("re").search(r"(?im)^\W*jane smith\W*\n\W*(?:physiotherapist|ffisiotherapydd)\b", text), (where, text[:1500])
    assert not __import__("re").search(r"(?im)(?:regards|cofion cynnes),?\s*\n+\W*jane smith\b", text), (where, text[:1500])


def test_lead_name_never_business_or_sender(monkeypatch):
    o = client("owner"); _clinic(o); jane, tom = _leads(o)
    doc = {"title": "Welcome email for Jane Smith Physiotherapy", "summary": "A welcome email from Jane Smith Physiotherapy in English and Welsh.",
           "sections": [{"heading": "English", "body": SIGNED_EN}, {"heading": "Cymraeg", "body": SIGNED_CY}]}
    for name_on_file in (True, False):
        _clinic(o, business_name="Riverside Physio" if name_on_file else "")
        d0 = _last_deliverable(); q0 = _qids()
        calls = model(monkeypatch, reply="Here's the welcome email for Jane Smith Physiotherapy:\n\n" + SIGNED_EN + "\n\n" + SIGNED_CY, chat=_writer(doc))
        tid, m = turn(o, "Write a welcome email to Jane Smith in Welsh and English")
        docs = _deliverables_since(d0)
        assert docs, (kinds(m), m["text"])
        for d in docs:
            _no_lead_as_business(d["title"], "title"); _no_lead_as_business(d["markdown"], "deliverable")
        _no_lead_as_business(m["text"], "reply")
        for e in m["meta"].get("events") or []:
            if e.get("t") == "deliverable": _no_lead_as_business(json.dumps(e, default=str).replace("\\n", "\n"), "card")
        body = "\n".join(d["markdown"] for d in docs)
        assert "Hi Jane" in body and "Annwyl Jane" in body, body[:1500]                                    # Jane is still the person written to
        assert ("Riverside Physio" in body) if name_on_file else ("[your name]" in body or "[your business name]" in body), body[:1500]
        briefs = [c["system"] + c["user"] for c in calls if c.get("json") and "THEIR BUSINESS:" in c["user"]]
        assert briefs and all("NOT the business" in b for b in briefs), "the writer is told who Jane is"
        # queued drafts: signed by the business, never by the patient
        for signed in (SIGNED_EN, SIGNED_CY, "Hi Jane,\n\nYour assessment is the first step.\n\nJane Smith Physiotherapist"):
            r = o.post("/api/inbox/draft", json={"lead_id": jane["id"], "subject": "Welcome from Jane Smith Physiotherapy", "body": signed}); assert r.status_code == 200, r.text
            dr = r.json()["draft"]
            _no_lead_as_business(dr["subject"] + "\n" + dr["body"], "queued draft")
            assert dr["body"].split("\n")[0] in ("Hi Jane,", "Annwyl Jane,"), dr["body"]
            if name_on_file: assert dr["body"].rstrip().endswith("Riverside Physio"), dr["body"]
            assert "[" not in dr["body"], dr["body"]                                                     # no slot ever goes to a person
        for r in _queue_since(q0): _no_lead_as_business(f"{r['subject']}\n{r['body']}", "queue")
    # the lead's name where it belongs is left alone, and a company that IS on a lead's record is theirs
    from operator_ai import member_facts as MF
    with db.use(db.DB):
        assert MF.lead_as_business("Follow-up (day 3) to Jane Smith", None) == "Follow-up (day 3) to Jane Smith"
        assert MF.lead_as_business("Leads to ring:\n- Tom Reed\n- Jane Smith", None) == "Leads to ring:\n- Tom Reed\n- Jane Smith"
        lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,?,?,0)",
                   ("Sam Lee", "sam@example.com", "referral", "Sam runs Sam Lee Consulting and wants help with his knee.", "{}", "new", time.time()))
        assert MF.lead_as_business("Notes for Sam Lee Consulting", None) == "Notes for Sam Lee Consulting"

    # planning needs no connection
    _clinic(o)
    for mode, plan in (("model", None), ("planner", {"action": "tools", "say": "", "calls": [{"tool": "social_schedule_plan"}]}), ("off", None)):
        if mode == "off": model_off(monkeypatch)
        else: model(monkeypatch, reply=CONNECT_FIRST, plan=plan)
        d0 = _last_deliverable()
        tid, m = turn(o, "Plan two weeks of organic posts")
        low = m["text"].lower()
        assert not __import__("re").search(r"\bconnect\b[^.\n]{0,60}\b(?:account|instagram|facebook)\b[^.\n]{0,60}\b(?:so i can|first|before)\b|\bbefore i plan\b", low), (mode, m["text"])
        assert _deliverables_since(d0), (mode, "the plan itself is drafted", kinds(m), m["text"])
        assert not cards(m, "ex_connect"), (mode, kinds(m))
        assert not [c for c in cards(m, "ex_action") if (c.get("action") or {}).get("area") == "social_schedule"], (mode, kinds(m))


# ----------------------------------------------------------------------------------------------------------------- item 13
def test_patient_followups_pass_guardrails(monkeypatch):
    model_off(monkeypatch)
    o = client("owner"); _clinic(o); jane, tom = _leads(o)
    when = "2027-03-01T15:00:00+00:00"
    r = o.post(f"/api/leads/{jane['id']}/propose-time", json={"slots": [when]}); assert r.status_code == 200, r.text
    j = r.json()
    assert [f["day"] for f in j["followups"]] == [3, 7, 14], j
    rows = {x["id"]: x for x in o.get("/api/queue").json()}
    with db.use(db.DB):
        fus = [db.q("SELECT * FROM queue WHERE id=?", (f["queue_id"],), one=True) for f in j["followups"]]
    for f in fus:
        meta = json.loads(f["meta"]); flags = [x["rule"] for x in (meta.get("guardrail") or {}).get("flags") or []]
        assert f["status"] == "pending", (f["kind"], f["subject"], flags)                                 # not held by our own rules
        assert not [x for x in flags if x.startswith("opener") or "deceptive subject" in x], flags
        assert not f["subject"].lower().startswith(("re:", "fwd:", "fw:")), f["subject"]                    # nothing to reply to yet
        assert f["body"].startswith("Hi Jane,") and f["body"].rstrip().endswith("Riverside Physio"), f["body"]
        assert o.post(f"/api/queue/{f['id']}/decide", json={"decision": "approved"}).status_code == 200    # and so it can be approved
    assert j["draft"]["status"] == "pending" and not j["draft"]["subject"].lower().startswith("re:")
    # the rule set follows the kind of business: a clinic's patient follow-up is not an agency cold opener...
    from operator_ai import guardrails as G
    body = "Hi Tom,\n\nJust making sure my note about a call reached you. Mon 01 Mar 2027 15:00 UTC is still free for a short call if you'd like it.\n\nSpeak soon,\nRiverside Physio"
    with db.use(db.DB):
        assert G.ruleset() == "consumer"
        assert not G.check_item({"opener": True, "prospect_facing": True}, "A time for our call", body)["blocked"]
        assert G.check_item({"opener": True, "prospect_facing": True}, "A time for our call", body + "\nWe guarantee you'll be pain free in 2 weeks.")["blocked"]   # every other rule still holds
        assert G.check_item({"opener": True, "prospect_facing": True}, "Re: a time for our call", body)["blocked"]             # a fake thread is still a fake thread
    # ...while an agency workspace keeps its opener rule
    _clinic(o, business_name="Northside Growth", niche="marketing agency for gym owners", offer="Done-for-you ads management", avatar="gym owners")
    with db.use(db.DB):
        assert G.ruleset() == "agency"
        g = G.check_item({"opener": True, "prospect_facing": True}, "A time for our call", body)
        assert g["blocked"] and [x for x in g["flags"] if x["rule"].startswith("opener")], g["flags"]
    _clinic(o)
    # approving an item the guardrail is holding: 409 with the reason, and it stays held
    with db.use(db.DB):
        held = db.enqueue(None, "followup", "follow-up", "email", tom["email"], "Your knee", "Hi Tom,\n\nWe guarantee you'll be pain free in 2 weeks or your money back.\n\nRiverside Physio",
                          meta={"lead_id": tom["id"], "prospect_facing": True, "prior_contact": "he enquired"})
        assert db.q("SELECT status FROM queue WHERE id=?", (held,), one=True)["status"] == "blocked_guardrail"
    r = o.post(f"/api/queue/{held}/decide", json={"decision": "approved"})
    assert r.status_code == 409, r.text
    assert "held" in r.json()["detail"].lower() and len(r.json()["detail"]) > 40, r.text                   # it says why
    with db.use(db.DB): assert db.q("SELECT status FROM queue WHERE id=?", (held,), one=True)["status"] == "blocked_guardrail"
    assert o.post(f"/api/queue/{held}/decide", json={"decision": "rejected"}).status_code == 200            # it can still be cleared away
