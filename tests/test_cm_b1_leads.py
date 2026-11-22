"""Fix-all 81b79317 batch B1 (leads + currency): P1-3 one currency per offer (the member's symbol in THIS message wins, else the
profile's; amounts never converted), P1-5 the Leads panel (qualification results in the payload the panel reads, plain status,
reload after actions, never "Hi Lead,"), P1-6 the outreach AI draft gets the house rules and ONE retry with the broken rule quoted
before the template, P1-8 one "Draft outreach" / "Draft follow-up" label set and a real follow-up draft for a contacted lead.
The model is always faked: no network, no paid call."""
import json, uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, llm, member_context as MC, member_lead as ML, outreach_loop as OL, tenancy, usage, workers

ROOT = Path(__file__).resolve().parents[1]
PW = "correct-horse-battery-1"
PROF = {"business_name": "Back Right Physio", "offer": "a 6-week back pain rehab programme", "avatar": "desk workers with lower back pain",
        "result": "get through the workday without pain", "pain": "another month of painkillers", "price": 3000, "currency": "GBP"}
GOOD = {"opener": "I help desk workers with lower back pain get through the workday without pain, and your reel on pacing long runs is exactly the crowd I work with.",
        "followups": ["Desk workers in Northside Studio's crowd often stretch after the run instead of before it. I can send the short routine I give clients. Reply 'routine' and I'll send it.",
                      "I've sketched how a six-week back pain rehab programme could sit alongside your classes. Reply 'sketch' and it's yours.",
                      "This is my last note for now. If back pain at the desk comes up for your crowd, reply 'desk' and I'll send the setup checklist."]}


@pytest.fixture
def member(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"cb{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"CM B1 {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    tenancy.add_login(email, t)
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": email, "password": PW}).status_code == 200
    with tenancy.use(t):
        db.init(); workers.init(); workers.put_profile(email, PROF, "test")
        credits.set_plan("growth"); credits._wallet()
    return {"t": t, "email": email, "c": c}


@pytest.fixture
def message():
    """The member's message for this build (what run_turn's topic carries in production)."""
    toks = []
    def set_(text): toks.append(MC.MESSAGE.set(text))
    yield set_
    for t in reversed(toks): MC.MESSAGE.reset(t)


def _lead(m, **kw):
    body = {"name": "Sam Lee", "email": f"sam.{uuid.uuid4().hex[:6]}@example.invalid", "company": "Northside Studio", "notes": "runs a Sunday run club", **kw}
    r = m["c"].post("/api/leads", json=body)
    assert r.status_code == 200, r.text
    return r.json()["lead"]


def _queue(m, lid=None):
    with tenancy.use(m["t"]):
        rows = db.q("SELECT * FROM queue ORDER BY id")
    out = []
    for r in rows:
        meta = json.loads(r["meta"] or "{}") if isinstance(r["meta"], str) else (r["meta"] or {})
        if lid is None or meta.get("lead_id") == lid: out.append({**r, "meta": meta})
    return out


# ============================================================================================ P1-3: one currency per offer
def test_offer_currency_message_symbol_wins_else_profile_and_amounts_are_never_converted():
    gbp = {"price": 3000, "currency": "GBP"}
    assert MC.offer_currency(gbp, "Build a deck for my $3k coaching offer") == "USD"
    assert MC.offer_currency(gbp, "Build my webinar deck") == "GBP"
    assert MC.offer_currency(gbp, "price it at 3000 EUR") == "EUR"
    assert MC.offer_currency({}, "build my deck") == ""                          # never guessed
    assert MC.price_text(gbp, "my $3k offer") == "$3,000" and MC.price_text(gbp, "") == "£3,000"
    assert MC.one_currency("Invest £3,000 today (was $3000).", "USD") == "Invest $3,000 today (was $3,000)."
    assert MC.one_currency("Their $3k offer", "GBP") == "Their £3k offer"         # the typed amount is kept; only the symbol is unified
    assert MC.one_currency("£3,000", "") == "£3,000"                             # no currency known: untouched


def _fake_webinar(monkeypatch, seen):
    from operator_ai import full_build as FB
    def call(system, user, max_tokens, temperature=0.5):
        seen.append(user)
        if "TASK: decide the spine" in system:
            return {"title": "Back pain webinar", "promise": "Get through the workday", "secrets": ["a", "b", "c"]}
        if "slide deck" in system:   # the model mixes currencies, as in the R7 retest
            return {"slides": [{"beat": "Offer", "headline": "The programme", "body": ["Investment £3,000", "Or $3000 in two parts"], "notes": "Say £3,000 once."},
                               {"beat": "Close", "headline": "Your next step", "body": ["Apply today"], "notes": ""}]}
        return {"sections": [{"heading": "Offer", "body": "The investment is £3,000."}]}
    monkeypatch.setattr(FB, "_call", call)
    got = {}
    monkeypatch.setattr(FB, "deck_files", lambda slides, title, key: got.setdefault("slides", slides) and {"html": "deck.html"})
    return FB, got


def _deck_text(got):
    return json.dumps(got["slides"], ensure_ascii=False)


def test_profile_gbp_plus_dollar_message_gives_a_dollar_deck_with_no_pound(member, monkeypatch, message):
    from operator_ai import mbang, vslfunnel
    message("Build my webinar deck for my $3k coaching offer")
    seen = []
    FB, got = _fake_webinar(monkeypatch, seen)
    with tenancy.use(member["t"]):
        ctx_line = mbang._context(member["email"])
        assert "$3,000" in ctx_line and "£" not in ctx_line and "USD" in ctx_line
        block = MC.get(member["email"], "webinar")["block"]
        assert "$3,000" in block and "£" not in block
        d, meta = FB.build({"key": "webinar", "title": "Webinar"}, "Build my webinar deck for my $3k coaching offer", [], ctx_line, None)
        assert OL.member_profile(member["email"])["currency"] == "USD"              # outreach builder
        assert vslfunnel.prefill(member["email"])["price"].startswith("$")           # VSL / funnel builder
        assert workers.get_profile(member["email"])["data"]["currency"] == "GBP"     # nothing was saved over the profile
    assert meta["currency"] == "USD"
    deck = _deck_text(got)
    assert "$3,000" in deck and "£" not in deck and "$3000" not in deck
    assert all("$3,000" in u for u in seen)                                        # every part of the build was told the same currency
    md = "\n".join(s["body"] for s in d["sections"])
    assert "Investment $3,000" in md and "£" not in md


def test_profile_gbp_and_no_symbol_in_the_message_gives_pounds_everywhere(member, monkeypatch, message):
    from operator_ai import mbang
    message("Build my webinar deck")
    seen = []
    FB, got = _fake_webinar(monkeypatch, seen)
    with tenancy.use(member["t"]):
        ctx_line = mbang._context(member["email"])
        assert "£3,000" in ctx_line and "$" not in ctx_line
        assert "£3,000" in MC.get(member["email"], "ad")["block"]
        FB.build({"key": "webinar", "title": "Webinar"}, "Build my webinar deck", [], ctx_line, None)
    deck = _deck_text(got)
    assert "£3,000" in deck and "$" not in deck


def test_saved_member_deliverable_uses_one_currency(member, message):
    from operator_ai import mbang
    message("Make my sales deck for the $3k offer")
    with tenancy.use(member["t"]):
        did = mbang.save(member["email"], "offer", "Sales deck", "Make my sales deck for the $3k offer",
                         "## Offer\n\nThe investment is £3,000, or $3000 in two parts.", [], {}, None, False)
        md = db.q("SELECT markdown FROM deliverables WHERE id=?", (did,), one=True)["markdown"]
    assert "$3,000" in md and "£" not in md


# ============================================================================================ P1-5: the Leads panel
@pytest.mark.parametrize("name", ["Lead 2", "Lead", "Test", "TEST lead", "Prospect 4", "Client", "sam@example.com", "123", "", None, "DEMO Lead 7"])
def test_first_name_is_there_for_placeholder_names(name):
    assert ML.first_name(name) == "there"


def test_first_name_keeps_real_names():
    assert ML.first_name("Sam Lee") == "Sam" and ML.first_name("DEMO Priya K") == "Priya" and ML.first_name("Zoë") == "Zoë"
    assert ML.fallback_reply("Lead 2", "how much is it?", {"offer": "rehab"}, None).startswith("Hi there,")
    assert all(f.startswith("Hi there,") for f in ML.followups("Lead 2", {}, None))


def test_a_qualify_result_appears_in_the_lead_payload_the_panel_reads(member):
    lead = _lead(member, name="Lead 2")
    q = member["c"].post(f"/api/leads/{lead['id']}/qualify", json={"answers": {"revenue": "12k", "timeline": "now", "decision": "yes", "capital": "yes"}})
    assert q.status_code == 200, q.text
    assert q.json()["next_step"]
    rows = member["c"].get("/api/leads?limit=25&offset=0&q=").json()["rows"]   # exactly what Leads.tsx loads
    row = next(r for r in rows if r["id"] == lead["id"])
    qa = json.loads(row["answers"])["qualification"]
    assert row["score"] == q.json()["score"] == qa["score"] and row["tier"] == qa["tier"] and row["status"] == q.json()["status"] == qa["status"]
    assert qa["breakdown"] and qa["next_step"] and "notes" in json.loads(row["answers"])   # the hand-added facts are kept
    # the booking draft for this lead greets "there", never "Hi Lead,", and carries meta.lead_id for the panel's drafts list
    b = member["c"].post(f"/api/leads/{lead['id']}/propose-time", json={"slots": ["2030-01-07T15:00:00+00:00"], "minutes": 30})
    assert b.status_code == 200, b.text
    d = [x for x in _queue(member, lead["id"]) if x["kind"] == "booking"]
    assert d and d[0]["body"].startswith("Hi there,") and "Hi Lead" not in d[0]["body"]


def test_member_lead_qualified_in_chat_stores_its_result_and_tags_every_draft(member):
    with tenancy.use(member["t"]):
        out = ML.run({"name": "Lead 2", "email": "lead2@example.invalid", "message": "Lead 2: \"How much is the back pain programme? My back is still killing me at the desk\"",
                      "request": "qualify this lead", "_username": member["email"]})
        row = db.q("SELECT * FROM leads WHERE id=?", (out["lead_id"],), one=True)
    qa = json.loads(row["answers"])["qualification"]
    assert qa["score"] == row["score"] and qa["tier"] == row["tier"] and qa["next_step"] and qa["breakdown"]
    assert out["reply"].startswith("Hi there,") and "Hi Lead" not in out["reply"]
    drafts = _queue(member, out["lead_id"])
    assert drafts and {x["id"] for x in drafts} == set(out["queued"])               # every lead draft carries meta.lead_id


def test_leads_view_reloads_after_actions_and_shows_qualification_in_plain_words():
    s = (ROOT / "web/src/views/Leads.tsx").read_text(encoding="utf-8")
    assert "onChange={() => { page.reload(); queue.reload(); }}" in s and "onChange={onChange}" in s
    assert "if (changed) onChange();" in s                                         # every LeadActions action reloads list + drafts
    assert '"Next step"' in s and "qa?.breakdown" in s and '"Still to ask"' in s
    assert '"Not routed yet"' not in s and "New: not qualified yet" in s and "They replied" in s
    assert '{row("Can invest", a.capital)}' not in s                                # VSL-application fields only when the lead has them


# ============================================================================================ P1-6: house rules + one retry
def _ai(monkeypatch, replies, seen):
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "available", lambda: True)
    def chat(system, user, **kw):
        seen.append(system)
        usage.record_llm({"total_tokens": 900})
        return replies[min(len(seen) - 1, len(replies) - 1)], {"total_tokens": 900}
    monkeypatch.setattr(llm, "chat", chat)


def test_a_digit_in_the_first_draft_is_retried_once_with_the_rule_quoted_and_the_clean_retry_is_used(member, monkeypatch):
    bad = {**GOOD, "opener": "I help 3 desk workers with lower back pain get through the workday without pain."}
    seen = []; _ai(monkeypatch, [bad, GOOD], seen)
    lead = _lead(member)
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={"observation": "their reel on pacing long runs"}).json()
    assert out["ai"] is True and out["template"] is False and out["cost_credits"] > 0, out
    assert len(seen) == 2
    assert "HOUSE RULES" in seen[0] and "No digits anywhere in the opener" in seen[0] and "REJECTED" not in seen[0]
    assert "REJECTED" in seen[1] and '"a number"' in seen[1]                       # the flagged rule, quoted
    q = _queue(member, lead["id"])
    assert q[0]["body"] == GOOD["opener"] and all(x["meta"]["template"] is False for x in q)
    with tenancy.use(member["t"]):
        logged = db.q("SELECT * FROM audit WHERE action='outreach_ai_retry' AND target=?", (f"lead:{lead['id']}",))
    assert logged and "a number" in logged[0]["detail"]


def test_a_second_bad_draft_falls_back_to_the_template_after_one_retry(member, monkeypatch):
    bad = {**GOOD, "opener": "I help 3 desk workers with lower back pain get through the workday without pain."}
    seen = []; _ai(monkeypatch, [bad, bad], seen)
    lead = _lead(member)
    out = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={}).json()
    assert len(seen) == 2 and out["template"] is True and out["cost_credits"] == 0 and "a number" in out["reason"]


# ============================================================================================ P1-8: one label set
def test_one_label_set_across_leads_pipeline_and_help():
    labels = (ROOT / "web/src/lib/labels.ts").read_text(encoding="utf-8")
    assert 'DRAFT_OUTREACH = "Draft outreach"' in labels and 'DRAFT_FOLLOWUP = "Draft follow-up"' in labels
    for f in ("views/Leads.tsx", "views/Office.tsx", "lib/howto.ts"):
        s = (ROOT / "web/src" / f).read_text(encoding="utf-8")
        assert 'from "@/lib/labels"' in s and "DRAFT_FOLLOWUP" in s, f
        assert '>Draft follow-up<' not in s and '"Drafting…" : "Draft follow-up"' not in s, f   # never a second, hard-coded spelling
    leads = (ROOT / "web/src/views/Leads.tsx").read_text(encoding="utf-8")
    assert "{DRAFT_OUTREACH}" in leads and "{DRAFT_FOLLOWUP}" in leads and "/follow-up`" in leads and "contacted(l.status, drafts)" in leads


def test_draft_follow_up_for_a_contacted_lead_creates_one_follow_up_draft(member):
    lead = _lead(member, name="Lead 2")
    with tenancy.use(member["t"]):
        db.x("UPDATE leads SET status='replied' WHERE id=?", (lead["id"],))
    r = member["c"].post(f"/api/leads/{lead['id']}/follow-up", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] and out["sent"] is False and out["draft"], out
    d = [x for x in _queue(member, lead["id"]) if x["id"] == out["draft"]["id"]]
    assert d and d[0]["kind"].startswith("follow-up") and d[0]["meta"]["lead_id"] == lead["id"] and "Hi Lead" not in d[0]["body"]
    dnc = _lead(member, do_not_contact=True)
    assert member["c"].post(f"/api/leads/{dnc['id']}/follow-up", json={}).status_code == 409
