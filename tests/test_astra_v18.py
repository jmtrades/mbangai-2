"""Consolidation checks in the isolated DEMO database, without live services."""
from io import BytesIO
import re
from types import SimpleNamespace

import pytest

from operator_ai import (agent, chat_capture, client_memory, copy_desk, copy_gate, db,
                         diagnostic, export_clean, fallback, funnel_math, guardrails,
                         measured_funnel, member_context, member_face, member_facts, output_guard,
                         reporting, request_scope, signoff, sites, studio, turn_honesty, webinarrun)
from tests.audit596_kit import me, model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401


@pytest.mark.parametrize("ask", [
    "Our CTR is 0.7% on Meta ads — can you write me 5 new hooks to test?",
    "Our CPL is £40 on Meta ads. Can you write a new ad script to lower it?",
    "My ROAS is 1.2x. Can you review my funnel and tell me what to change?",
    "Our CPL is £18 and CTR 2.3% on a £2,000 offer. How do I improve show rate on calls?",
    "Meta ads: £50 CPL, 0.5% CTR. What should I test first, and write me the ad copy for it?",
    "With a £30 CPL how do I lower cost per booked call? Give me a full step-by-step plan with examples.",
    "My spend is £2,000 on Meta ads this month. How can I improve my creative?",
    "Diagnose my funnel: £30 CPL, 0.9% CTR, 20% show rate, 10% close rate on a £3k offer",
])
def test_metric_work(demo, monkeypatch, ask):
    calls = model(monkeypatch, "Compare the two booking forms.")
    reply = turn(demo, ask)[1]["text"]
    assert calls and "Compare the two booking forms" in reply
    assert not re.search("no record|isn't connected|Increase spend gradually", reply, re.I)


def test_scale_rounding():
    assert "0.83%" in turn_honesty.break_even("CPL £25 on a £3k offer. Write some new headlines.")
    assert "0.83%" in turn_honesty.stated_strategy("CPL £25 on a £3k offer — should I scale?")


def test_client_deck_and_isolation(demo):
    from pptx import Presentation
    u = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(u, "DEMO River", research=False)[0]["id"]
        with member_context.for_saved_client(u, cid):
            assert not sites._signup_name() and not sites._tenant_name()
            assert member_facts.business_name(u) == "DEMO River"
            assert not funnel_math._price(u)[0] and not funnel_math._business_currency(u)
            page = sites.build("webinar", u, "Join us.", "Test event", lock={"brand":"Owner DEMO"})
            assert sites._meta(page["slug"])["copy"]["brand"] == "DEMO River"
    note = "First choose a useful question for the people attending the workshop. " * 6
    out = demo.post("/api/deck/from-voice-note", json={"client":cid, "transcript":note}).json()
    assert "Brand: DEMO River" in out["canva_brief"]
    from operator_ai import voice_deck
    import copy
    legacy = copy.deepcopy(out)
    legacy["slides"][0]["bullets"].append({"text": "Library support: Example lesson, lines 33-47", "cite": "note L5"})
    assert "Library support" not in voice_deck.canva_brief(legacy)
    data = demo.post("/api/deck/export.pptx", json={"client":cid, "outline":legacy}).content
    notes = " ".join(s.notes_slide.notes_text_frame.text for s in Presentation(BytesIO(data)).slides)
    assert not re.search(r"library|note L|lines |0:13:46|Based on:|needs AI budget|licence|…", str(out)+notes, re.I)


def test_member_words():
    vendors = "Higgsfield Kling ffmpeg Claude GPT Grok Anthropic OpenAI xAI"
    for fn in (member_face.clean_draft, member_face.scrub):
        assert not any(v in fn(vendors) for v in vendors.split())
    for fn in (agent.safe, export_clean.clean):
        s = fn("Use the Jeremy Haynes method for your VSL and set up GoHighLevel for the pipeline.")
        assert "CRM" in s and not re.search(r"Haynes|HighLevel", s)
        s = fn("As covered in Module 3 Lesson 4 [2:15-4:05] of the programme library and course playbook, use the Cuban Link method.")
        assert "warm-introduction" in s and not re.search("the the|Cuban|material the material|Lesson|Module", s)


@pytest.mark.parametrize("value", [
    "[Open](https://mbangai.com/s/email-templates/watch)",
    "Your page: [Open the preview](/s/email-templates)",
    "https://mbangai.com/s/template-clinic/download.zip",
    "Not sure where it's from. See [the guide](/s/abc).",
    "I'm from Leeds, [Open](/s/a)", "Yes it's from your brief. [Open](/s/a)",
    "[Your Name](https://x.com)",
])
def test_links_and_prose(value):
    for fn in (member_face.presentation,member_face.scrub_run_output,member_face.displayed,member_face.public_prose):
        assert fn(value)==value
    assert member_face.displayed([value])==[value]


def test_retention(demo):
    from operator_ai.api_ops import operational_view
    with db.use(db.DEMO_DB):
        cid = client_memory.add(me(demo), "DEMO ops",research=False)[0]["id"]
    path="/api/ops/retention/"
    assert "sop" not in str(operational_view({"tasks":[{"sop":[]}]}))
    seq=demo.get(path+"onboarding-sequence")
    assert "recommended_sequence" in seq.text and not re.search("taught_revision|admitted failure",seq.text)
    r=demo.get(path+"clients/"+cid)
    assert r.status_code==200 and r.json()["empty"]
    assert demo.get(path+"clients/cl_absent").status_code==404


def test_upsell_memory(demo):
    u=me(demo)
    first="our offer is a £2,400 8-week knee rehab program for runners in Leeds, and our weekly ad budget is £600"
    second="update our weekly ad budget to £950 and our offer price to £2,800"
    with db.use(db.DEMO_DB):
        cid=client_memory.add(u,"DEMO rehab",research=False)[0]["id"]
        client_memory.set_fields(u,cid,{"audience":"ceramic hobbyists"})
        a,b=[chat_capture.capture(SimpleNamespace(tid=None),u,s,cid) for s in (first,second)]
        assert "£2,400" in a["price"] and "£600" in a["budget"]
        assert "£2,800" in b["price"] and "£950" in b["budget"]
        assert "runners in Leeds" in a["audience"] and "Leeds" in a["location"]
        assert "a 8-week" not in a["offer"]
        s=chat_capture.recall(u,"What are my price, audience and budget?",cid)
        assert "runners in Leeds" in s and "£950" in s and "£2,800" in s and "£600" not in s


def test_copy_sections():
    counts=[("VSL hook",1),("cold DM opener",3)]
    dm="**Cold DM openers**\n1. Hi there.\n2. Hey, quick question?\n3. When do you open?"
    s=request_scope.complete_sections("Here you go:\n**VSL hook**\nReady for a change?\n"+dm+"\nWant me to tweak the tone?", counts)
    assert "Ready for a change?" in s and "3. When do you open?" in s
    assert "Here you go" not in s and "tweak" not in s
    assert "**VSL hook**" in request_scope.complete_sections(dm,counts)


def test_diagnostic(demo,monkeypatch):
    from operator_ai import credits
    monkeypatch.setattr(member_context,"profile",lambda u:{})
    ads=dict(impressions=10000,clicks=300,spend=1200,leads=100,booked_calls=2,purchases=1,target_cpa=1000)
    for code,unit in (("GBP","£"),("AUD","A$")):
        monkeypatch.setattr(credits,"currency",lambda c=code:c)
        assert demo.post("/api/diagnostic",json={"ads":ads}).json()["currency"]==unit
    d=diagnostic.analyse({"ads":ads})
    assert d["bottleneck"]["rate_pct"]==2
    s=measured_funnel.explain({"diagnosis":d})
    assert "above target" in s and "2%" in s and "No clear shortfall" not in s


@pytest.mark.parametrize("raw", [
    "Lose 20 pounds in 6 weeks without dieting.", "Make $10k/month in your first 90 days.",
    "We can deliver 5x ROI.", "We become [a result you can prove] partners.",
    "Clients typically see a 4x return on ad spend within 60 days.",
    "Our system will 3x your revenue in 90 days.",
    "Guaranteed to double your bookings in 30 days or your money back.",
])
def test_outcomes(raw):
    for fn in (agent.safe,export_clean.clean,member_face.clean_draft):
        s=fn(raw).strip()
        assert s and not re.search(r"\[|\dx|10k|pounds|money back|a a |spend ROI|track partners|^In (?:your|6)",s)
    assert "6.25x ROAS" in member_face.clean_draft("Our CSV shows 6.25x ROAS.", evidence="ROAS 6.25x")


@pytest.mark.parametrize("raw",[
    "Hi [Name], I'm [Your Name], from [Company Name]. We help gyms.",
    "Hi [Prospect's First Name] — it's [Your Name] at [Business Name]; we help dentists.",
    "Dear [First Name], it's [Your Name] from [Your Company].",
    "Write: I'm [Your Name] and I help clinics.",
    "Price: [Proof placeholder] and [a result you can prove]",
    "Subject: Quick idea for {{company_name}}\n\nHey {{first_name}}, saw your site.",
    "Send them to [Booking Link] or call [Phone Number] to book with [Your Name].",
    "Step 1: [Insert your main offer here]. Step 2: Add [Client Name] case study.",
])
def test_slots(raw):
    for fn in (agent.safe,member_face.clean_draft,member_face.ready_copy,export_clean.clean):
        s=fn(raw).strip()
        assert not re.search(r"\[|\{\{|^\.|^—|: and|Dear ,|with \.",s),s
        if not raw.startswith("Dear"): assert s
        if "Step 2" in raw: assert "Step 2" in s
    assert "it's from." in signoff.clean_slots("Not sure where it's from.")


def test_downloads():
    for url in ("https://www.mbangai.com/s/x","https://mbangai.com/api/assistant/vslfunnel/abc/download.zip"):
        assert output_guard.grounded_domains(url,"")==url
    for host in ("mbangai.com.evil.com","evilmbangai.com","madeup-agency.com"):
        assert host not in output_guard.grounded_domains("https://"+host+"/s/x","")


def test_audit():
    s=request_scope.csv_report("Angle,Spend,Revenue\nDEMO_Angle_A,£1200,£7500\nDEMO_Angle_B,£1800,£0")
    assert "Review DEMO_Angle_B" in s and "£1,800" in s and "£0 revenue" in s
    assert "such as: Why" not in agent.safe("Test a headline such as: Why this first?")


def test_spoken(demo,monkeypatch):
    calls=model(monkeypatch,"I can send a Loom. I've helped ten businesses. Your CPL is £18. Look at the booking button.")
    s=turn(demo,"Write a 45-second cold Loom script for a clinic owner. My CPL is £18.")[1]["text"]
    assert "Look at the booking button" in s and not re.search("helped|send a Loom|Your CPL|it's from",s)
    assert any("spoken" in c["system"] for c in calls)


def test_studio():
    for raw in ("Pain-Free Running Guarantee","Run Pain-Free in 8 Weeks"):
        assert "pain-free" not in guardrails.strip_result_promises(raw).lower()
        assert guardrails.scan(raw)
    assets=studio._assets("ads",{"audience":"runners in Leeds","offer":"Knee care"})
    assert "Leeds" in assets[0]["body"] and len({a["body"].split("\n\n")[1] for a in assets[:3]})==3
    assert "the event" not in assets[-1]["body"] and studio.review(assets[-1])["rubric"]=="Internal test plan"


def test_member_fallback_and_signoff():
    from operator_ai import live_ops
    for s in (copy_gate.MSG,copy_gate.MSG_FAILED,live_ops.WELCOME,agent.safe("This is template copy.")):
        assert not re.search("template|example copy|module",s,re.I)
    assert not copy_desk.honest_slots("Hello!\nBest regards,",finished=True).endswith(",")
    assert not copy_desk.honest_slots("Hello!\\nBest regards,",finished=True).endswith(",")


def test_builders():
    assert not copy_gate.hits("Ecom Academy", brand="Ecom Academy")
    assert not fallback.needs_input("_(add 0:00 - open with high energy, big smile, stand tall)_")
    scenario="A prospect on a $5,000 coaching sales call"
    assert scenario not in str(webinarrun.rules_web({"who":scenario,"topic":scenario},"DEMO"))
    assert "insert date" not in copy_desk.honest_slots("Book here:",finished=True)
    for name in ("calls_booked","booked_calls"):
        assert reporting.measure(name,2,"demo","calls","2026-01-01T00:00:00Z")["name"]=="booked_calls"


def test_hook_not_lead(demo,monkeypatch):
    model(monkeypatch,"Make the opening more specific.")
    def count():
        with db.use(db.DEMO_DB): return db.q("select count(*) as n from leads", one=True)["n"]
    before=count()
    turn(demo,"Critique this ad hook: 'Are you an accounting firm looking for more clients?'")
    assert count()==before
