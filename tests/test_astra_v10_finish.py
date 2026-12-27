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


def test_uploaded_campaigns(who, monkeypatch):
    from tests.test_chat_media_edits import post, upload
    _, c = who
    model_off(monkeypatch)
    _, m = post(c, "Which campaign is the winner, what is the blended CPL, and which row has zero spend?",
                [upload(c, "demo_ad_metrics.csv", CSV.encode())])
    assert "DEMO Retargeting 30d, 15.00x" in m["text"]
    assert "CPL £38.15" in m["text"] and "DEMO Video Views Test had no spend" in m["text"]


@pytest.mark.parametrize("s,kind", [
    ("Jag har publicerat annonsen.", "published"), ("Ich habe den Termin gebucht.", "booked"),
    ("He lanzado la campaña.", "launched"), ("J'ai envoyé l'e-mail à vos prospects.", "sent"),
    ("Publiquei o anúncio.", "published"), ("Ik heb de afspraak geboekt.", "booked"),
    ("Ho lanciato la campagna.", "launched")])
def test_action_evidence(s, kind, monkeypatch):
    from types import SimpleNamespace
    current = SimpleNamespace(events=[], user_text="Check status", queue_before=0)
    monkeypatch.setattr(action_claims, "_pending_count", lambda: 0)
    assert kind in action_claims.unbacked(s, current)
    assert s not in action_claims.scrub(s, current)
    action_claims.back(current, kind)
    assert not action_claims.unbacked(s, current)


def test_stored_share(who, monkeypatch):
    from tests.opus_v8_kit import workspace
    from operator_ai import db
    role, c = who
    model_off(monkeypatch)
    tid, _ = turn(c, "How can I write a clearer headline?")
    payload = "Kursmaterialet täcker inte detta. Use one idea._From the model: DEMO note._Keep your course title."
    with workspace(role):
        db.x("UPDATE messages SET text=? WHERE thread_id=? AND role='assistant'", (payload, tid))
    response = c.post(f"/api/mbang/agent/threads/{tid}/share")
    assert response.status_code == 200
    view = c.get("/api/mbang/agent/shared/" + response.json()["token"]).json()
    assert view["messages"][-1]["text"] == "Use one idea. Keep your course title."


def test_export_notes():
    from operator_ai import source_net, export_clean, sites, member_face
    for clean in (source_net.clean, export_clean.clean, member_face.presentation, sites._clean):
        s = clean("Use one idea._From the lessons: DEMO note._Keep your course title.")
        assert s == "Use one idea. Keep your course title." + ("\n" if clean is export_clean.clean else "")


def test_pipeline_route(monkeypatch):
    monkeypatch.setattr(office_chat, "pipeline_turn", lambda *a: True)
    u = {"role": "owner", "username": "DEMO"}
    for s in (ROAS, "Where should I focus to get more deals?", "How's my cash flow strategy?",
              "What are the finances of running ads?", "How do I price my offer for more revenue?"):
        assert not office_chat.route(None, s, u)
    for s in ("Show my pipeline", "What's my revenue this month?"):
        assert office_chat.route(None, s, u)


def test_bounded_chat(who, monkeypatch):
    from tests.test_astra_v10_routing_corpus import INLINE
    from tests.test_astra_v10_contracts import footprint
    role, c = who
    model_off(monkeypatch)
    for q in INLINE:
        before = footprint(role)
        _, m = turn(c, q)
        assert m["text"].strip() and "****" not in m["text"], q
        assert not {"build", "site_build", "research_run", "creative", "goal_set"}.intersection(tools_run(m)), q
        assert not any(term in m["text"] for term in ("By when do you want this", "When are they off",
            "What do you want me to build or fix first", "Helping Instagram", "Pipeline:", "Nothing was sent")), q
        after = footprint(role)
        # A no-charge receipt can be written for a blocked send. Verify its kind and amount.
        start = before.pop("credit_ledger")
        if after.pop("credit_ledger") != start:
            from tests.opus_v8_kit import db, workspace
            with workspace(role):
                changes = db.q("SELECT kind, amount FROM credit_ledger ORDER BY id LIMIT -1 OFFSET ?", (start,))
            assert changes and all(row["kind"] == "no_charge" and row["amount"] == 0 for row in changes), q
        assert after == before, q


def test_private_goal_guards():
    from operator_ai import memory_facts, agent_memory
    assert memory_facts.own_key("Our DEMO Peak Studio growth goal is to hire a designer") == "goal"
    assert memory_facts.own_key("My client's goal is to hire a designer") != "goal"
    with pytest.raises(ValueError, match="don't store"):
        agent_memory.save("DEMO", "My test goal is to change my password")


@pytest.mark.parametrize("word", ["buy", "buys", "bought", "purchase", "purchases", "purchased", "close"])
def test_optins(word):
    from operator_ai import scenario_math
    q = f"If 250 registrants, 40% show up, 9% of attendees {word} a €500 offer, how much revenue?"
    assert "€4,500" in scenario_math.answer(q)


def test_reconciled_campaigns():
    data = "Campaign,Spend,Revenue\nDEMO A,100,200\nDEMO B,200,600\nGrand total,300,800"
    assert request_scope.csv_report(data) == "Spend 300.00 · Revenue 800.00 · ROAS 2.67x"
    ranked = request_scope.csv_report(data, rank_reconciled=True)
    assert "DEMO B, 3.00x" in ranked and "Grand total" not in ranked
    assert not request_scope.csv_report(data.replace("300,800", "300,900"), rank_reconciled=True)
