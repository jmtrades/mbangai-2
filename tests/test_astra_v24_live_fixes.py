"""Offline v24 isolation, routing, grounded copy and presentation regressions."""
import re
import threading
from types import SimpleNamespace

import pytest

from operator_ai import (agent, agent_methodlab as lab, api_agent, chat_capture, claim_check,
                         clean_text, creative_cut, csv_rank, db, exec_hub, export_clean, guardrails,
                         lead_lookup, llm, mbang, member_context as mc, member_facts, question_gate,
                         request_scope, settings, signoff, thread_followups, voice_style, workers)
from operator_ai.agents import coach
from operator_ai.areas import email_send  # noqa: F401
from tests.audit596_kit import model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401


def test_same_named_leads(tmp_path, monkeypatch):
    def lead(*a):
        return [{"name": "John Smith", "source": db.path().stem}]
    monkeypatch.setattr(lead_lookup, "named", lead)
    with db.use(tmp_path / "north.db"):
        north = member_facts.lead_names("John Smith")
    with db.use(tmp_path / "south.db"):
        south = member_facts.lead_names("John Smith")
        assert north == south == ["John Smith"]
        assert "north" not in south.records["john smith"]
        assert "south" not in north.records["john smith"]


def test_shared_profiles(tmp_path):
    with db.use(tmp_path / "users.db"):
        db.init()
        db.x("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT,role TEXT)")
        db.x("INSERT INTO users(username,role) VALUES('alice','owner'),('bob','coach')")
        workers.init()
        settings.put("business", {"name": "North Print", "offer": "Catalogues", "price": "£360"}, "alice")
        assert mc._own_profile("alice")["offer"] == "Catalogues"
        workers.put_profile("bob", {"offer": "Design"}, "bob")
        own = mc._own_profile("bob")
        assert own["offer"] == "Design"
        assert not own.get("price") and not own.get("business_name")
        assert "North Print" not in member_facts.business_name("bob")


def test_cut_thread(tmp_path, monkeypatch):
    done, seen = threading.Event(), []
    monkeypatch.setattr(agent, "client", lambda: False)
    monkeypatch.setattr(creative_cut, "get", lambda cid: {"user": "demo", "status": "draft"})
    monkeypatch.setattr(creative_cut, "public", dict)

    def render(*args):
        seen.append(str(db.path()))
        done.set()
    monkeypatch.setattr(creative_cut, "render", render)
    path = tmp_path / "demo.db"
    with db.use(path):
        api_agent.cut_render("demo", {"username": "demo", "role": "owner"})
    assert done.wait(5) and seen == [str(path)]


def test_frame_isolation_and_bound(monkeypatch):
    monkeypatch.setattr(voice_style, "_MAX_SCOPES", 2)
    line = "Compare the bookings to attended appointments for each referral route. " * 3
    assert voice_style.vary_frame(line, "a") == line.strip()
    for key in ("a", "b", "c"):
        voice_style.vary_frame("Listen. " + line, key)
    assert list(voice_style._last) == ["b", "c"]
    assert voice_style._last["b"] is not voice_style._last["c"]


@pytest.mark.parametrize("ask", ["Don't keep this in memory", "For this test, build an example", "Hypothetically, write an ad"])
def test_private_library(tmp_path, ask):
    with db.use(tmp_path / "draft.db"):
        db.init()
        token = mc.TURN_DRAFTS.set({})
        private = mc.PRIVATE_TURN.set(chat_capture.ephemeral(ask))
        try:
            did = mbang.save("demo", "email", "Draft", ask, "Visit the workshop in York.", [], {"ai": True}, None, False)
            assert did < 0
            assert "York" in mbang.deliverable(did, "demo")["markdown"]
            assert not db.q("SELECT id FROM deliverables")
        finally:
            mc.TURN_DRAFTS.reset(token)
            mc.PRIVATE_TURN.reset(private)


@pytest.mark.parametrize("topic", ["B2B security software targeting fintech CTOs (ACV £24k/yr)",
                                   "luxury wedding photography in the Cotswolds (£6,500 packages)"])
def test_strategy(topic):
    plan = {"action": "tools", "calls": [{"tool": "build", "skill": "optimise"}]}
    ask = "What should I focus on first this week for my " + topic + "?"
    assert question_gate.to_coach(plan, ask, quick=True)["calls"][0]["tool"] == "coach"
    for counts in ("booked 60, showed 42, closed 9", "550 clicks", "CTR 2%", "spent $900"):
        assert question_gate.to_coach(plan, "What should I fix? " + counts) == plan


def test_email_revision(demo, monkeypatch):
    model(monkeypatch, "Subject: Bristol practice\nHi there,\nI noticed a gap in your booking flow.\nCan we talk?")
    tid, first = turn(demo, "Write a 4-line cold email to a private dental practice owner in Bristol.")
    ask = "Make it 30% shorter, swap Bristol for Bath, and change the CTA to asking if I can send a 60-second audit video."
    assert thread_followups.bare_edit(ask)
    calls = model(monkeypatch, "Subject: Bath practice\nCan I send a 60-second audit video?")
    _, second = turn(demo, ask, tid)
    assert "Bristol" in first["text"] and any("booking flow" in str(c["user"]) for c in calls)
    assert "Bath" in second["text"] and "audit video" in second["text"]
    assert "no email draft" not in second["text"]


@pytest.mark.parametrize("prep", "on in at for to with from".split())
def test_refs(prep):
    s = f"This risks violating ad policies {prep} [S1].\n1. [E2]"
    from operator_ai import member_face, attribution
    for clean in (clean_text.without_refs, agent.safe, member_face.presentation, attribution.no_lessons_text, export_clean.clean):
        assert clean(s).strip() == "This risks violating ad policies."


@pytest.mark.parametrize("column", ["closes", "closed", "sales", "customers", "purchases"])
def test_blended_costs(column):
    data = f"campaign,spend,leads,{column},revenue\nNorth,£2000,50,2,3500\nSouth,£1000,20,1,2500"
    out = request_scope.csv_report(data)
    assert "Blended CPL: £42.86" in out and "Blended CPA: £1,000" in out and "ROAS 2.00x" in out
    assert "Blended CPA: £1,000" in request_scope.csv_report(f"spend,leads,{column}\n£3000,70,3")
    for metric in ("Blended CPA", "CAC"):
        fixed, changed = csv_rank.fix(f"{metric}: £42.86", [data])
        assert changed and fixed == "Blended CPL: £42.86"


@pytest.mark.parametrize("tool", list(lab._CREATIVE))
def test_writer_first(monkeypatch, tool):
    output = "See how York florists keep bouquets fresh during deliveries."
    calls = model(monkeypatch, output)
    brief = {"topic": "York florists", "offer": "Fresh flowers", "audience": "York florists", "tone": "warm"}
    monkeypatch.setattr(lab, "_profile", lambda user: brief)
    monkeypatch.setattr(lab, "_save", lambda *a, **kw: 7)
    replies = []
    t = SimpleNamespace(user_text="Help with York florists", tid=None, step=lambda *a, **kw: None,
                        say=replies.append, emit=lambda e: None)
    result = getattr(lab, "t_" + tool)(t, "step", brief, {"username": "demo"})
    assert calls and "York florists" in str(calls[0]["user"])
    assert result["id"] == 7 and output in replies[-1]
    monkeypatch.setattr(llm, "available", lambda: False)
    assert lab._write_creative(t, "step", {}, tool, brief) is None


def test_topic_relevance():
    from operator_ai import voice_private, layers
    policy = coach._strategy("How can a local knee rehab clinic reach runners?", [])
    assert "audience" in policy and "location" in policy
    assert "webinar" not in (policy + voice_private.INSTRUCTIONS + str(voice_private.EXAMPLES)).lower()
    assert "Extra drill:" not in layers.PROMPT


def test_passive_payback():
    s = "The clinics we partner with usually see the investment returned through the additional patients within the first 6-8 weeks."
    assert guardrails.ROI_PROMISE.search(s)
    assert "investment returned" not in claim_check.check(s, mode="prospect")[0]
    assert export_clean.dedupe_headings("**Goal:**\n\n**Next:**\nCall back") == "**Next:**\nCall back"


def test_intro_and_gaps():
    assert signoff.clean_slots("Hi, it's [Name] here from Acme Growth") == "Hi, reaching out from Acme Growth"
    assert signoff.clean_slots("Book directly here: [booking link]") == "Book directly on the booking page"
    assert "[" not in signoff.clean_slots("[time] [Expert] [specific result] [new times] [date] [day]")


@pytest.mark.parametrize("claim", ["jump to 7–8 next week", "rescue 2–3 of the 8 no-shows immediately", "you'd likely get 2–3 sales/week"])
def test_projection(claim):
    assert guardrails.CHANGE.search(claim)
    assert claim not in claim_check.check(claim, mode="chat")[0]


@pytest.mark.parametrize("phone", ["0161 123 4567", "555-0199", "+44 7700 900123"])
def test_contacts(phone):
    msg = f"Call {phone}. Tuesday 11am or Wednesday 2pm?"
    assert not re.search(r"\d", guardrails.contact_copy(msg, ""))
    assert guardrails.contact_copy(msg, msg) == msg


def test_setup():
    result = exec_hub.SetupNeeded("email_send").public()
    assert result["fix"] and result["fix"] not in result["message"]
