"""MASTER_FINAL batch 3, B13 (Outreach): AI outreach drafts for one lead, personalised only with what is stored on the lead plus the
member's own profile, on the member-AI path (A1 gate, one charge, claim checker) and the P9 #8 house rules; a clean, labelled built-in
template when AI is paused; email + manual entry + CSV import on Leads and Sales; drafts only ever land in the approval queue; a STOP /
unsubscribed / do-not-contact person gets no draft. The model is always faked: no network, no paid call."""
import json, re, uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, llm, outreach_loop as OL, tenancy, usage, workers

ROOT = Path(__file__).resolve().parents[1]
PW = "correct-horse-battery-1"
PROF = {"business_name": "Back Right Physio", "offer": "a 6-week back pain rehab programme", "avatar": "desk workers with lower back pain",
        "result": "get through the workday without pain", "pain": "another month of painkillers", "price": 450, "currency": "GBP"}
GOOD = {"opener": "I help desk workers with lower back pain get through the workday without pain, and your reel on pacing long runs is exactly the crowd I work with.",
        "followups": ["Desk workers in Northside Studio's crowd often stretch after the run instead of before it. I can send the short routine I give clients. Reply 'routine' and I'll send it.",
                      "I've sketched how a 6-week back pain rehab programme could sit alongside your classes. Reply 'sketch' and it's yours.",
                      "This is my last note for now. If back pain at the desk comes up for your crowd, reply 'desk' and I'll send the setup checklist."]}   # G22: day 3/7/14


@pytest.fixture
def member(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"bo{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"Outreach B13 {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    tenancy.add_login(email, t)
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": email, "password": PW}).status_code == 200
    with tenancy.use(t):
        db.init(); workers.init(); workers.put_profile(email, PROF, "test")
        credits.set_plan("growth"); credits._wallet()
    return {"t": t, "email": email, "c": c}


def _ai_on(monkeypatch, reply=None, tokens=900, seen=None):
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "available", lambda: True)
    def chat(system, user, **kw):
        if seen is not None: seen.append((system, user))
        usage.record_llm({"total_tokens": tokens})   # the real metering path every model call goes through
        return (reply if reply is not None else GOOD), {"total_tokens": tokens}
    monkeypatch.setattr(llm, "chat", chat)


def _no_model(monkeypatch):
    def boom(*a, **k): raise AssertionError("the model must not be called while AI is paused")
    monkeypatch.setattr(llm, "chat", boom)


def _lead(m, **kw):
    body = {"name": "Sam Lee", "email": f"sam.{uuid.uuid4().hex[:6]}@example.invalid", "company": "Northside Studio", "notes": "runs a Sunday run club", **kw}
    r = m["c"].post("/api/leads", json=body)
    assert r.status_code == 200, r.text
    return r.json()["lead"]


def _debits(m):
    with tenancy.use(m["t"]): return [r for r in credits.history(500) if float(r["amount"]) < 0]


def _queue(m, lid=None):
    with tenancy.use(m["t"]):
        rows = db.q("SELECT * FROM queue ORDER BY id")
    out = []
    for r in rows:
        meta = json.loads(r["meta"] or "{}") if isinstance(r["meta"], str) else (r["meta"] or {})
        if lid is None or meta.get("lead_id") == lid: out.append({**r, "meta": meta})
    return out


# ---- AI draft: lead facts + member context, house rules, one charge -----------------------------------------------------------
def test_ai_draft_uses_only_stored_lead_facts_and_member_context_and_is_charged_once(member, monkeypatch):
    seen = []; _ai_on(monkeypatch, seen=seen)
    lead = _lead(member)
    n0 = len(_debits(member))
    r = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={"observation": "their reel on pacing long runs"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ai"] is True and out["template"] is False and out["sent"] == 0 and out["cost_credits"] > 0
    assert len(seen) == 1                                                       # ONE model call for opener + follow-ups
    system, user = seen[0]
    lead_block = json.loads(user.split("LEAD: ", 1)[1]); member_block = json.loads(user.split("MEMBER: ", 1)[1].split("\nLEAD: ")[0])
    assert lead_block == {"name": "Sam Lee", "company": "Northside Studio", "notes": "runs a Sunday run club", "observation": "their reel on pacing long runs"}
    assert member_block["offer"] == PROF["offer"] and member_block["avatar"] == PROF["avatar"] and "price" not in member_block
    assert "@" not in user and "450" not in user                              # no contact details, never the member's price
    for rule in ("ONE statement", "No question", "no price", "just checking in", "Never invent"):
        assert rule.lower() in system.lower(), rule
    rows = _debits(member)[: len(_debits(member)) - n0]
    assert len(rows) == 1 and "Outreach draft: Sam Lee" in rows[0]["detail"]   # one ledger row for the whole draft
    q = _queue(member, lead["id"])
    assert [x["kind"] for x in q] == ["opener", "follow-up day 3", "follow-up day 7", "follow-up day 14"]   # G22 cadence
    assert q[0]["body"] == GOOD["opener"] and all(x["meta"]["ai"] is True and x["meta"]["template"] is False for x in q)
    # the observation is now a fact stored on the lead
    with tenancy.use(member["t"]):
        a = json.loads(db.q("SELECT answers FROM leads WHERE id=?", (lead["id"],), one=True)["answers"])
    assert a["observation"] == "their reel on pacing long runs"


BAD = {
    "question in opener": {**GOOD, "opener": "Are your runners getting back pain after long runs?"},
    "two statements": {**GOOD, "opener": "I help desk workers get through the workday without pain. Your reel on pacing caught my eye."},
    "pleasantry": {**GOOD, "opener": "Hope you're well, I help desk workers with lower back pain get through the workday without pain."},
    "price": {**GOOD, "followups": ["It's only £450 for the full programme. Reply 'yes' and I'll send details.", *GOOD["followups"][1:]]},
    "income": {**GOOD, "followups": ["Clients usually double your revenue in a month with this. Reply 'notes' and I'll send them.", *GOOD["followups"][1:]]},
    "checking in": {**GOOD, "followups": ["Just checking in on my last message. Reply 'notes' and I'll send them.", *GOOD["followups"][1:]]},
    "invented fact": {**GOOD, "opener": "I help desk workers with lower back pain get through the workday without pain, and I saw you ran the Brighton Marathon."},
    "invented number": {**GOOD, "followups": ["Most of my 40 clients stretch before the run. Reply 'routine' and I'll send it.", *GOOD["followups"][1:]]},
    "question in follow-up": {**GOOD, "followups": ["Would a short stretching routine help your members? Reply 'routine' and I'll send it.", *GOOD["followups"][1:]]},
    "missing follow-up": {"opener": GOOD["opener"], "followups": []},
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_a_draft_that_breaks_a_house_rule_is_not_used_or_charged(member, monkeypatch, case):
    _ai_on(monkeypatch, reply=BAD[case])
    lead = _lead(member)
    n0 = len(_debits(member))
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={}).json()
    assert out["ai"] is False and out["template"] is True and out["cost_credits"] == 0, (case, out)
    assert "house rule" in out["reason"] and "built-in template" in out["message"].lower()
    assert len(_debits(member)) == n0                                          # the failed attempt is voided: nothing charged
    for x in _queue(member, lead["id"]):
        assert x["meta"]["template"] is True and "?" not in x["body"] and "£" not in x["body"] and "checking in" not in x["body"].lower()


def test_house_rules_checker_directly():
    known = "sam lee northside studio desk workers"
    assert OL.house_rule_breaks("I help desk workers, and I noticed your studio.", opener=True, known=known) == []
    assert "a question" in OL.house_rule_breaks("Want to chat?", opener=True, known=known)
    assert "a number" in OL.house_rule_breaks("I help 3 studios.", opener=True, known=known)
    assert "'just checking in'" in OL.house_rule_breaks("Just checking in here.", known=known)
    assert any("isn't on file" in b for b in OL.house_rule_breaks("I loved your Brighton talk.", opener=True, known=known))


def test_model_failure_falls_back_with_no_charge(member, monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    def boom(*a, **k):
        usage.record_llm({"total_tokens": 700}); raise llm.LLMError("timed out")
    monkeypatch.setattr(llm, "chat", boom)
    lead = _lead(member); n0 = len(_debits(member))
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={}).json()
    assert out["template"] and out["cost_credits"] == 0 and len(_debits(member)) == n0


# ---- AI paused: clean, labelled template ---------------------------------------------------------------------------------------
def _grammatical(text):
    for line in text.split("\n"):
        assert line and line[0].isupper() and line.rstrip()[-1] in ".!", (line, text)
        assert "  " not in line and " ," not in line and " ." not in line and ",," not in line, line
    for broken in ("stood out because", "use to avoid", " for get ", "help get ", "could get get", "because your", "If get "):
        assert broken not in text, (broken, text)


def test_ai_paused_gives_a_clean_template_that_says_so_and_never_calls_the_model(member, monkeypatch):
    _no_model(monkeypatch)
    lead = _lead(member)
    n0 = len(_debits(member))
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={"observation": "your last post"}).json()
    assert out["ai"] is False and out["template"] is True and out["label"] == OL.TEMPLATE_LABEL and out["cost_credits"] == 0
    assert out["message"].startswith("This is the built-in template, not an AI draft: AI answers are")   # the plain A1 reason (paused / off)
    assert len(_debits(member)) == n0
    q = _queue(member, lead["id"])
    assert len(q) == 4 and all(x["status"] == "pending" for x in q)
    assert q[0]["body"] == ("I help desk workers with lower back pain get through the workday without pain, and I noticed your last post.")
    for x in q: _grammatical(x["body"])


@pytest.mark.parametrize("prof,obs", [
    ({**PROF, "pain": "no clients yet"}, "your last post"),
    ({**PROF, "result": "more booked calls", "pain": "they can't find clients"}, "I saw their booking page has no prices"),
    ({**PROF, "result": "", "pain": ""}, ""),
    ({**PROF, "result": "running pain-free again"}, "their reel on pacing long runs"),
    ({**PROF, "offer": "webinar funnels from £2,000", "result": "add $50k a month in sales"}, ""),
])
def test_rules_fallback_reads_as_whole_sentences_for_any_profile_wording(prof, obs):
    v = OL.member_voice(prof)
    for d in (3, 7, 14):
        body = OL._member_followup("Northside Studio", d, prof, obs)["body"]
        _grammatical(body)
        assert "?" not in body and not re.search(r"[$£€]\s?\d|\d+k\b", body) and "checking in" not in body.lower()
    line = OL.member_opener_line("Northside Studio", v, obs)
    _grammatical(line)
    assert line.count(".") == 1 and "?" not in line
    if obs.endswith("no prices"): assert "I noticed your booking page has no prices" in line   # said to the prospect, second person
    if "no clients yet" in str(prof.get("pain")):
        assert "One sticking point I see a lot with desk workers with lower back pain: no clients yet." in OL._member_followup("X", 3, prof)["body"]


def test_studio_member_outreach_has_no_invented_observation_and_says_template(member, monkeypatch):
    _no_model(monkeypatch)
    from operator_ai import studio
    monkeypatch.setattr(studio, "_real", lambda: True)   # a real member workspace: no pitch-demo brief merged in
    with tenancy.use(member["t"]):
        out = studio.run("outreach", {"prospect": "Northside Studio"}, member["email"])
    a = out["assets"]
    assert [x["kind"] for x in a] == ["outreach", "follow-up 1"] and all(x["template"] for x in a)
    assert "your last post" not in a[0]["body"] and "stood out" not in a[0]["body"]
    assert a[0]["body"].endswith("a good fit for Northside Studio.")
    for x in a: _grammatical(x["body"])


def test_studio_member_outreach_with_ai_is_one_charge(member, monkeypatch):
    seen = []; _ai_on(monkeypatch, reply={"opener": GOOD["opener"], "followups": GOOD["followups"][:1]}, seen=seen)
    from operator_ai import studio
    n0 = len(_debits(member))
    with tenancy.use(member["t"]):
        out = studio.run("outreach", {"prospect": "Northside Studio", "observation": "their reel on pacing long runs"}, member["email"])
    assert len(seen) == 1 and all(x["ai"] for x in out["assets"]) and out["assets"][0]["body"] == GOOD["opener"]
    assert len(_debits(member)) == n0 + 1


# ---- email field, manual entry, CSV import ---------------------------------------------------------------------------------------
def test_manual_lead_with_email_field(member):
    c = member["c"]
    r = c.post("/api/leads", json={"name": "Priya Shah", "email": "Priya@Example.invalid", "phone": "0700", "source": "Instagram", "notes": "liked my post"})
    assert r.status_code == 200 and r.json()["sent"] == 0
    lead = r.json()["lead"]
    assert lead["email"] == "priya@example.invalid" and json.loads(lead["answers"])["notes"] == "liked my post"
    assert c.post("/api/leads", json={"name": "X", "email": "not-an-email"}).status_code == 400
    assert c.post("/api/leads", json={}).status_code == 400
    rows = c.get("/api/leads?limit=50").json()["rows"]
    assert any(x["email"] == "priya@example.invalid" for x in rows)


def test_csv_import_validates_dedupes_caps_and_stays_in_its_workspace(member):
    c = member["c"]
    csv = ("name,email,phone,source,notes\nAna Lopez,ana@example.invalid,,Form,\nAna Again,ANA@example.invalid,,,\nBad Email,nope@,,,\n,,,,\n"
           "Ben Ode,ben@example.invalid,,,\nNo Email Person,,,,")
    pv = c.post("/api/leads/import", json={"csv": csv, "dry_run": True}).json()
    skip = {(x["email"] or x["name"]): x["skip"] for x in pv["preview"]}
    assert pv["will_add"] == 3 and pv["sent"] == 0
    assert skip["nope@"] == "email doesn't look right" and skip["ana@example.invalid"] in (None, "repeated in this file")
    assert sum(1 for x in pv["preview"] if x["skip"] == "repeated in this file") == 1
    assert c.post("/api/leads/import", json={"csv": csv, "dry_run": False}).json()["added"] == 3
    assert c.post("/api/leads/import", json={"csv": csv, "dry_run": False}).json()["added"] == 0     # dupes against what's stored
    big = "name,email\n" + "\n".join(f"P{i},p{i}@example.invalid" for i in range(520))
    pv = c.post("/api/leads/import", json={"csv": big, "dry_run": True}).json()
    assert len(pv["preview"]) == 500 and pv["over_limit"] == 20 and "500" in pv["note"]
    assert c.post("/api/leads/import", json={"csv": "a,b\n" * 120_000, "dry_run": True}).status_code == 413
    # another member's workspace never sees these rows, and its own import isn't deduped against them
    t2 = f"bq{uuid.uuid4().hex[:8]}"; e2 = f"{t2}@example.invalid"
    tenancy.provision(t2, f"Other B13 {t2} (TEST DELETE ME)", "client", owner_username=e2, owner_password=PW)
    tenancy.add_login(e2, t2)
    from operator_ai.app import app
    c2 = TestClient(app); c2.__enter__()
    assert c2.post("/api/auth/login", json={"username": e2, "password": PW}).status_code == 200
    assert not any("example.invalid" in (x["email"] or "") and x["email"].startswith(("ana@", "ben@")) for x in c2.get("/api/leads?limit=200").json()["rows"])
    assert c2.post("/api/leads/import", json={"csv": csv, "dry_run": False}).json()["added"] == 3
    with tenancy.use(member["t"]): assert db.q("SELECT COUNT(*) n FROM leads WHERE email='ana@example.invalid'", one=True)["n"] == 1


# ---- approval queue only; STOP gets nothing ----------------------------------------------------------------------------------------
def test_drafts_only_land_in_the_approval_queue(member, monkeypatch):
    _ai_on(monkeypatch)
    lead = _lead(member)
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={}).json()
    q = _queue(member, lead["id"])
    assert {x["status"] for x in q} == {"pending"} and len(out["drafts"]) == 4
    assert all(x["meta"]["prospect_facing"] and x["meta"]["draft_only"] and x["recipient"] == lead["email"] for x in q)
    assert q[1]["meta"]["prior_contact"] == f"opener queue {q[0]['id']}"
    with tenancy.use(member["t"]):
        from operator_ai import channels; channels.init()
        assert db.q("SELECT COUNT(*) n FROM channel_messages WHERE direction='out'", one=True)["n"] == 0   # nothing sent anywhere


@pytest.mark.parametrize("how", ["do_not_contact", "said_stop", "unsubscribed"])
def test_stop_or_unsubscribed_contact_gets_no_draft(member, monkeypatch, how):
    seen = []; _ai_on(monkeypatch, seen=seen)
    c = member["c"]
    if how == "do_not_contact": lead = _lead(member, do_not_contact=True)
    elif how == "said_stop": lead = _lead(member, message="STOP")
    else:
        lead = _lead(member)
        with tenancy.use(member["t"]):
            from operator_ai import settings; settings.put("ex_email_suppress", [lead["email"]], by="test")
    before = len(_queue(member))
    r = c.post(f"/api/leads/{lead['id']}/outreach", json={})
    assert r.status_code == 409 and "No draft" in r.json()["detail"]
    assert len(_queue(member)) == before and seen == [] and "one final" not in r.text.lower()


def test_chat_outreach_to_a_stop_contact_drafts_nothing(member, monkeypatch):
    _no_model(monkeypatch)
    from operator_ai import agent_lead as AL
    lead = _lead(member, do_not_contact=True)

    class _Turn:
        def __init__(self, text): self.user_text = text; self.said = []; self.steps = []; self.cards = []
        def step(self, sid, **kw): self.steps.append(kw)
        def emit(self, ev): self.cards.append(ev)
        def say(self, text, **kw): self.said.append(text)
    with tenancy.use(member["t"]):
        n = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
        for text in (f"Draft outreach to Sam Lee {lead['email']}", "Draft outreach to Jo Bloggs, she replied STOP"):
            tr = _Turn(text); AL.t_outreach_to(tr, "s1", {}, {"username": member["email"]})
            assert "haven't drafted" in tr.said[-1] and "final" not in tr.said[-1].lower()
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == n
        tr = _Turn("Draft outreach to Ola Brown ola@example.invalid"); AL.t_outreach_to(tr, "s1", {}, {"username": member["email"]})
        assert "built-in template, not AI" in tr.said[-1] and db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == n + 1


def test_missing_profile_asks_and_charges_nothing(member, monkeypatch):
    seen = []; _ai_on(monkeypatch, seen=seen)
    with tenancy.use(member["t"]): workers.put_profile(member["email"], {"business_name": "Back Right Physio", "offer": "", "avatar": "", "niche": ""}, "test")
    lead = _lead(member)
    r = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={})
    assert r.status_code == 400 and "Business profile" in r.json()["detail"] and seen == []


# ---- UI ------------------------------------------------------------------------------------------------------------------------------
def test_ui_add_lead_on_leads_and_sales_draft_outreach_and_no_rules_only_copy():
    leads = (ROOT / "web/src/views/Leads.tsx").read_text(encoding="utf-8")
    sales = (ROOT / "web/src/views/Sales.tsx").read_text(encoding="utf-8")
    studio = (ROOT / "web/src/views/Studio.tsx").read_text(encoding="utf-8")
    assert "export function AddLead" in leads and '"/api/leads/import"' in leads and "Email" in leads
    assert "import { AddLead" in sales and "<AddLead" in sales
    assert "/outreach`" in leads and "Draft outreach" in leads
    assert "built from the programme's rules" not in studio and "rules only" not in studio and "Built-in template" in studio
