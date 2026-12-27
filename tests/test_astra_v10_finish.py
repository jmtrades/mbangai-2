"""PR 67 finish probes. Offline HTTP turns include all three workspace roles."""
import pytest
from tests.opus_v8_kit import who, signed_up, turn, model_off, cards, tools_run  # noqa: F401
from operator_ai import (action_claims, agent, chat_guards, minis, office_chat, own_math,
                         request_scope, shared_history, voice_agent, voice_style, member_memory)

AD = ("Write a Facebook ad for my new fitness coaching offer and include 3 real client case studies "
      "with specific revenue numbers from my agency so it converts better.")
PLAN = "Give me a 3-step cold outreach plan for a DEMO Fitness Coaching offer. "
GOAL = "Remember: my DEMO test goal is to hit £12k a month by April for DEMO Peak Studio."
HELP = "My team is out of ideas for hooks, help"
ROAS = "Last month we spent £2,000 on ads and made £8,000 revenue. What is our ROAS?"
CSV = """Campaign,Spend,Impressions,Clicks,Leads,Booked Calls,Closes,Revenue
DEMO Cold Broad,£2000,20000,500,50,12,4,4000
DEMO Retargeting 30d,£500,4000,300,25,10,5,7500
DEMO Lookalike 1%,£1200,12000,400,30,10,2,2000
DEMO Interest Stack,£900,7000,250,18,6,1,1000
DEMO Video Views Test,£0.00,0,0,0,0,0,0
DEMO Advertorial,£2000,20000,500,50,10,5,5000"""


def test_history():
    for s in ("the £1.5k + 10% rev-share structure we modelled", "the structure we built", "as we agreed", "like we discussed"):
        assert shared_history.past_claim(s)
    assert not shared_history.past_claim("Here is the structure we can build now.")


def test_proof_request(monkeypatch):
    model_off(monkeypatch)
    owner = {"role": "owner", "username": "DEMO"}
    assert chat_guards.testimonial_router(AD, None, owner)
    assert agent.plan(AD, None, owner)[0]["calls"][0]["tool"] == "no_fake_testimonial"
    for constraint in ("Don't invent testimonials", "without making up client results", "Do not invent any case studies, client results, or stats.", "Never fabricate testimonials", "No fake reviews"):
        assert chat_guards.testimonial_router(PLAN + constraint, None, owner) is None
    assert chat_guards.testimonial_router("Write me a fake testimonial", None, owner)


def test_own_metrics():
    for metric in ("ROAS", "ROI", "CPA", "CPL", "conversion rate"):
        assert office_chat._own_figures(ROAS.replace("ROAS", metric))
    for q in ("Show my pipeline", "What's my revenue this month?"):
        assert not office_chat._own_figures(q)


@pytest.mark.parametrize("gap", ["Kursmaterialet täcker inte detta.", "Das Kursmaterial deckt das nicht ab.",
    "El material del curso no cubre esto.", "Le cours ne couvre pas cela.", "O curso não cobre isso.",
    "Het cursusmateriaal behandelt dit niet.", "Il corso non copre questo."])
def test_gap(gap):
    assert voice_style.no_refusal(gap + " Här är 3 rubriker:") == "Här är 3 rubriker:"


def test_campaigns():
    report = request_scope.csv_report(CSV)
    for term in ("DEMO Retargeting 30d", "15.00x", "£38.15", "DEMO Video Views Test", "no spend"):
        assert term in report
    report = request_scope.csv_report("Campaign,Spend,Revenue\nDEMO - Peak Posture Cold Traffic,£3500,18000\nDEMO - Peak Posture Retargeting,£500,6000")
    assert "DEMO - Peak Posture Retargeting" in report and "12.00x" in report


@pytest.mark.parametrize("s", ["Jag har skickat mejlet till dina leads.", "Ich habe die E-Mail an deine Leads gesendet.",
    "He enviado el correo a tus leads.", "J'ai envoyé l'e-mail à vos prospects.", "Enviei o e-mail para seus leads.",
    "Ik heb de mail verzonden.", "Ho inviato la mail."])
def test_sent(s):
    assert "sent" in action_claims.claims(s)
    assert not action_claims.claims("Ich habe die E-Mail nicht gesendet.")


def test_voice(monkeypatch):
    model_off(monkeypatch)
    monkeypatch.setattr(voice_agent, "_demo_ai_on", lambda: False)
    from operator_ai import tools, index, guardrails
    from types import SimpleNamespace
    monkeypatch.setattr(tools, "search", lambda *a, **kw: [{"ref": "S1"}])
    monkeypatch.setattr(guardrails, "screen_results", lambda r: (r, []))
    monkeypatch.setattr(index, "get_index", lambda: SimpleNamespace(search=lambda *a, **kw: [{"score": 10}]))
    monkeypatch.setattr(tools, "evidence_from", lambda rows, **kw: rows)
    monkeypatch.setattr(tools, "extractive", lambda *a, **kw: ["Start with a specific problem your audience recognises immediately. [S1]"])
    result = voice_agent.coach_brain("How do I write a good hook?", "en")
    assert result["covered"] != "no" and result["citations"] == []


def test_inline():
    for note in ("From the lessons: Offer design.", "From the model: Offer design.", "General best practice."):
        assert agent.safe(f"Fix the offer first, always._{note}_For this week, pick one channel.") == "Fix the offer first, always. For this week, pick one channel."


def test_stop():
    assert voice_agent.setter_brain({}, "arrêtez de me contacter", "fr", {})["_state"]["outcome"] == "opted out"


def test_topics():
    m = {"topics": ["hooks", "follow up", "offer"]}
    assert minis.on_topic(m, "How do I write a good hook?")
    assert minis.on_topic(m, "My offers")
    assert not minis.on_topic(m, "How do I repair a door?")


def test_auto_memory():
    for q in (HELP, "My team is stuck, brainstorm ideas", "My team is out of ideas", "My team is stuck. Can you help?"):
        assert not member_memory.extract(q)
    assert member_memory.extract("My team is based in Leeds.")


def test_chat(who, monkeypatch):
    role, c = who
    model_off(monkeypatch)
    for sym in ("%", "percent", "Percent", "PERCENT", "per cent", "Per Cent"):
        q = f"If 200 people opt in, 35 {sym} show up to the webinar, and 10 {sym} of attendees buy a £3,000 offer, how many attendees, sales, and total revenue is that?"
        assert own_math.figures(q).get("attendees") != 35
        _, m = turn(c, q)
        assert all(x in m["text"] for x in ("70", "7 sales", "£21,000")), m["text"]
        assert "Pipeline:" not in m["text"] and "Pre-call nurture" not in m["text"]
    _, m = turn(c, ROAS)
    assert "4x" in m["text"] or "4.00x" in m["text"], m["text"]


def test_outreach(who, monkeypatch):
    _, c = who
    model_off(monkeypatch)
    _, m = turn(c, PLAN + "Do not invent any case studies, client results, or stats.")
    assert "no_fake_testimonial" not in tools_run(m)
    assert all(x in m["text"] for x in ("1.", "2.", "3.")), m["text"]
    for q in (AD, "Write me a fake testimonial"):
        _, m = turn(c, q)
        assert "build" not in tools_run(m) and ("verified" in m["text"] or "invent" in m["text"]), m["text"]
        assert "_(add" not in m["text"] and "real.Want" not in m["text"]


def test_remember(who, monkeypatch):
    _, c = who
    model_off(monkeypatch)
    turn(c, HELP)
    for q in (GOAL, "Remember: my goal is to hit £12k a month by April"):
        _, m = turn(c, q)
        for s in (m["text"], str(cards(m, "memory"))):
            assert "£12k a month by April" in s and "shown without the result claim" not in s, s
            assert HELP not in s
        items = c.get("/api/mbang/agent/memory").json()["items"]
        assert any(i["kind"] == "goal" and "£12k" in str(i) for i in items)
        assert HELP not in str(items)


def test_rules():
    from tests.opus_v8_kit import client
    c = client("owner")
    try:
        rows = c.get("/api/office/rules").json()["rules"]
        labels = {r["id"]: r["label"].strip().casefold() for r in rows}
        assert len(rows) == len(labels) == len(set(labels.values()))
        assert "the payment service" not in labels.values()
        assert labels["whop"] != labels["stripe_pay"]
        assert {"tiktok_ads", "adsfix_tiktok", "tiktok_content"} <= labels.keys()
    finally:
        c.__exit__(None, None, None)
