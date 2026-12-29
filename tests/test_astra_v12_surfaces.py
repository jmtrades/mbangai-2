from operator_ai import (brief_doc, member_face, vslfunnel, export_clean, agent_web,
                         research, claims_ready, short_advice)
from operator_ai.areas import email_send
from tests.audit596_kit import client, model_off, turn


def test_coach_and_followup(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        tid, msg = turn(c,"I have a 2% opt-in rate and 15% show rate. Give me 3 changes to fix this.")
        assert all(w in msg["text"] for w in ["2%", "15%", "1.", "2.", "3."]), msg["text"]
        _, msg = turn(c,"Okay, should I scale ad spend to £5,000/day right now?",tid)
        assert "wouldn't" in msg["text"] and "15%" in msg["text"], msg["text"]
        _, msg = turn(c,"Write 3 cold Instagram DM openers to pitch established coaching business owners.")
        assert msg["text"].count("?")==0 and len([line for line in msg["text"].splitlines() if line.strip()])==3 and not short_advice.UNSAFE.search(msg["text"])
        assert not msg["meta"].get("deliverables")
    finally:
        c.__exit__(None,None,None)


def test_brief():
    doc = "DEMO\nCTA: Book a free consultation\nNo before-and-after promises and no guaranteed results.\nBudget: £1,500\nApprover: demo.owner@example.invalid"
    question = "Summarise the key details and list any risks"
    base = brief_doc.read(doc,question)
    out = brief_doc.summary_details(base["summary"],doc,question)
    assert not base["actions"]
    for item in ["£1,500","demo.owner@example.invalid","No before-and-after","Risks"]:
        assert item in out


def test_copy():
    for fn in (member_face.scrub,export_clean.clean):
        assert "programme" not in fn("Our coaching programme. Our programmes.").lower()
    assert email_send._invented_contact("Following our discovery call from last week", "Write 3 emails")
    assert not email_send._invented_contact("We spoke yesterday", "We spoke yesterday")
    answers = vslfunnel.merge_answers("VSL funnel answers\nBusiness name: DEMO Peak Studio", {})
    assert vslfunnel._display_brand(answers["business_name"], answers) == "DEMO Peak Studio"
    intake = vslfunnel.intake_card(answers)
    assert next(f["value"] for f in intake["fields"] if f["key"] == "business_name") == "DEMO Peak Studio"
    for line in ["eight focused coaching sessions","dozens of UK business leaders","you pay nothing","weekly calls"]:
        assert vslfunnel.unsupported_copy(line,{})
        assert not vslfunnel.unsupported_copy(line,{"offer":line})
    for kind in ("vsl_funnel","webinar_run"):
        assert claims_ready.produced([{"t":"card","kind":kind}])


def test_public_research(monkeypatch):
    import datetime
    assert str(datetime.date.today().year) in research._planning_date("new")
    assert agent_web.md_link("DEMO", "https://example.invalid/?id=43&amp=&__hssc=xyz&utm_source=DEMO").endswith("id=43)")
    monkeypatch.setattr(agent_web,"matched_sources",lambda _,sources: sources[:2]+sources[3:])
    model_off(monkeypatch)
    sources = [{"n":i,"text":f"DEMO offers for group {i} require a clearly defined buyer and a price."} for i in range(1,5)]
    answer = agent_web._verified_summary("3 takeaways on DEMO offers",{"sources":sources},"summary")
    assert [s["n"] for s in answer["sources"]]==[1,2,3]
    assert "[3]" in answer["summary"] and "[4]" not in answer["summary"]
