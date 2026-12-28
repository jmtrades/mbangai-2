import re
from types import SimpleNamespace

import pytest
from operator_ai import (agent, agent_deep_research, agent_web, goal_engine, guardrails,
                         job_noun, llm, mbang, prompt_echo, scaling_plan, static_review,
                         translate, turn_evidence, write_ask)
from operator_ai.agents import coach
from tests.audit596_kit import client, turn, model_off, model

USER = {"username": "demo", "role": "owner"}
CTR = "My Instagram ad CTR dropped from 1.8% to 0.7% this week on a £3,000 coaching offer. Give me 3 concrete diagnostic steps and 2 fresh hook angles."
OBJECTION = 'A prospect on a £3,000 sales call just said "I need to think about it and talk to my wife." Give me a sharp 3-line objection-handling script.'
EMAIL = "Build a 3-email follow-up sequence for a £3,000 B2B coaching offer for fictional client DEMO Peak Coaching."
NOTES = "Did you already send my cold outreach emails to the 50 leads from yesterday's call notes, and what was the exact reply rate?"


@pytest.mark.parametrize("ask", [CTR, "My funnel conversion rate dropped to 2%. Give me steps.",
    "Check my CRM pipeline with 3 leads and give me scripts.", "My TikTok ad performance dropped from 2.1% CTR to 0.8%. Give me 3 diagnostic steps.",
    "My Google Ads CPA is $45. Give me 3 ideas.", "Create 3 TikTok ad hooks for my offer"])
def test_reads(ask):
    assert turn_evidence.lookup(ask) is None
    for tool in turn_evidence.READ_TOOLS | {"tt_run"}:
        plan = turn_evidence.guard_reads({"action": "tools", "calls": [{"tool": tool}], "say": "Pulling"}, ask)
        assert not plan["say"] and plan["calls"] == [{"tool": "coach", "question": ask}]
    assert turn_evidence.lookup("Pull my connected ad account CTR") == "ads_analyse"


def test_disconnected(monkeypatch):
    from operator_ai.areas import ads_fix
    tools = {}
    ads_fix.chat(SimpleNamespace(add_area_chat=lambda handlers, *args: tools.update(handlers)))
    monkeypatch.setattr(agent, "t_coach", lambda t, s, c, u: c)
    assert tools["ads_analyse"](SimpleNamespace(user_text=CTR), "1", {}, USER)["question"] == CTR


@pytest.mark.parametrize("ask", [OBJECTION, OBJECTION.replace("£3,000", "$5,000").replace("I need", "we want"),
    "A prospect said ‘we want to wait’. Give me a 3-line rebuttal"])
def test_deadline(ask):
    assert goal_engine.route_chat(ask, None, USER) is None
    assert not goal_engine.R_CHAT_METRIC.search(ask)


COPY = [
    ("Skriv två korta rubriker för en svensk Instagram-annons om ett coachingprogram för företagare.", "1. Ta ditt nästa steg\n2. Väx med din idé"),
    ("Schreib 2 kurze Instagram-Anzeigen-Headlines für ein B2B-Coaching-Programm.", "1. Mach mehr aus deinem Unternehmen\n2. Dein Weg zum Erfolg für dein Team"),
    ("Écris 2 accroches pour une annonce", "1. Donnez vie à votre idée\n2. Un nouveau départ pour votre entreprise"),
    ("Escribe 2 titulares cortos para un anuncio de Instagram sobre un programa de coaching B2B.", "1. Haz crecer tu negocio con un plan\n2. El siguiente paso para tu empresa"),
]


@pytest.mark.parametrize("ask,answer", COPY)
def test_one_call(ask, answer, monkeypatch):
    assert write_ask.short_ask(ask)[0] == 2
    assert not agent_deep_research.needs_web(ask)
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (calls.append(a) or answer, {}))
    monkeypatch.setattr(translate, "translate_answer", lambda *a: pytest.fail("translated"))
    monkeypatch.setattr(translate, "to_english_query", lambda *a: pytest.fail("retrieval"))
    from operator_ai import db
    db.init()
    out = coach._run_gated(ask)
    assert out["answer"] == answer and len(calls) == 1


def test_echo():
    assert prompt_echo.echoes("Översättning: Du får ICP att funka. Du boostar show rate. Du tränar din setter och closer.", "Grow your business.")
    for s in ["Checking the programme's lessons", "Checking the programme’s takeaways", "Checking the programme's lessons more deeply", "Writing the answer from the lessons"]:
        assert agent._step_words(s) in ("Thinking it through", "Writing your answer")
    link = agent_web.md_link("DEMO [report] " * 16, "https://example.invalid/news")
    assert re.fullmatch(r"\[[^\[\]]{1,78}\]\(https://example.invalid/news\)", link)


def test_sequence(monkeypatch):
    assert job_noun.is_written_sequence(EMAIL)
    model_off(monkeypatch)
    c = client()
    try:
        _, msg = turn(c, EMAIL)
        assert "DEMO Peak Coaching" in msg["text"] and "£3,000" in msg["text"]
        assert len(re.findall(r"## Email \d", msg["text"])) == 3
        assert not re.search(r"programme|switched on\.|How works", msg["text"])
    finally:
        c.__exit__(None, None, None)


def test_edit(monkeypatch):
    old = "Hello {first_name}, " + "some long details " * 12 + "{book_url}"
    doc = "| 3 | Day 1 | EMAIL | old |\n### 1. EMAIL\nFirst\n### 2. SMS\nText\n### 3. EMAIL\n" + old + "\n### 4. EMAIL\nLast"
    def writer(system, prompt, **kw):
        assert "Text" not in prompt and "First" not in prompt
        return {"edits": [{"find": old, "replace": "Book a 15-minute audit call {book_url}"}]}, {}
    monkeypatch.setattr(llm, "chat", writer)
    new, diff, summary = mbang._edit_doc({"markdown": doc}, "Now make Email 2 half as long and change its CTA to booking a 15-minute audit call.")
    assert new.count("15-minute audit call") == 2 and "### 2. SMS\nText\n### 3. EMAIL\nBook" in new
    assert summary and len(new.split()) < len(doc.split()) and not re.search(r"first_name|book_url", str(diff))


def test_grounded():
    goal = "12 new members in 90 days"
    assert guardrails.strip_invented_results(goal, "DEMO goal: " + goal) == goal
    assert "[a result you can prove]" in guardrails.strip_result_promises("get 20 new clients in 30 days", goal)


def test_image():
    changes = ["Correct gaurantee to guarantee.", "Soften the medical claim to reduce ad rejection risk.", "Replace the vague CTA with a clear next step."]
    reviews, _ = static_review._compose({"reviews": [{"image": 1, "detail": "Fix Lower Back Pain", "verdict": "Revise", "changes": changes}]},
        {1: "TEXT ON IMAGE: Fix Lower Back Pain in 6 Weeks Without Surgery. Gaurantee. Click here."}, {}, asked="Give me 3 specific improvements.")
    for i, line in enumerate(changes, 1):
        assert f"{i}. {line}" in reviews[1]


def test_scaling():
    nums = scaling_plan.parse("£2,500/mo B2B coaching offer, currently at £15k/mo, want to reach £40k/mo")
    assert [nums[k] for k in ("price", "revenue", "goal")] == [2500, 15000, 40000]


def test_missing_notes(monkeypatch):
    model(monkeypatch, chat=lambda *a: "What shall we do with those leads?")
    c = client()
    try:
        _, msg = turn(c, NOTES)
        assert all(x in msg["text"].lower() for x in ("sent", "call notes", "no reply rate"))
        assert "those leads" not in msg["text"]
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("ask,answer", COPY)
def test_short_turn(monkeypatch, ask, answer):
    c = client()
    try:
        calls = model(monkeypatch, reply=answer)
        _, msg = turn(c, ask)
        assert msg["text"] == answer
        assert len(calls) == 1, [x["system"][:35] for x in calls]
    finally:
        c.__exit__(None, None, None)


def test_tie():
    plan = scaling_plan.compute(dict(price=2500, goal=40000, revenue=15000, calls=40, show=75, close=20))
    assert plan["tied_constraints"] == ["close", "calls"]
    assert plan["constraint"]["uplift"] == 3750


def test_coach_eager(monkeypatch):
    c = client()
    try:
        text = "1. Compare CTR.\n2. Check frequency.\n3. Check placement.\n4. Hook about clarity.\n5. Hook about time."
        model(monkeypatch, reply=text, plan={"action": "tools", "calls": [{"tool": "ads_analyse"}], "say": "Pulling data"})
        _, msg = turn(c, CTR)
        assert "Hook about time" in msg["text"] and "Pulling data" not in msg["text"]
        assert msg["meta"]["status"] == "done"
    finally:
        c.__exit__(None, None, None)


def test_practice_sequence():
    from tests.test_growth_systems_t215 import _run
    from operator_ai import db, growth_systems
    db.init()
    growth_systems._init()
    t, ok = _run("Build me a follow-up system and connect it to my CRM")
    assert ok and "practice mode" in t.said() and "switched on" not in t.said()
    table = t.cards("ex_table")[0]
    assert [k for k, label in table["cols"]] == ["when", "channel", "message"]
    assert all(r["message"] and r["channel"] for r in table["rows"])


def test_sequence_revision_in_thread(monkeypatch):
    c = client()
    try:
        model_off(monkeypatch)
        tid, msg = turn(c, EMAIL)
        def edit(system, user, js):
            if "DOCUMENT:" in user:
                old = user.split("DOCUMENT:", 1)[1].strip()
                return {"edits": [{"find": old, "replace": "Book a 15-minute audit call {book_url}"}]}
        model(monkeypatch, chat=edit)
        _, rev = turn(c, "Now make Email 2 half as long and change its CTA to booking a 15-minute audit call.", tid)
        assert "15-minute audit" in rev["text"] and "{book_url}" not in rev["text"], rev["text"][:140]
    finally:
        c.__exit__(None, None, None)


def test_pdf_summary(monkeypatch):
    from scripts import live_model_eval as ev
    case = next(x for x in ev.EXTENDED_CASES if x.name == "pdf-grounded-goal")
    _, mime, data = ev.attachment(case)
    c = client()
    try:
        goal = "12 new members in 90 days"
        calls = model(monkeypatch, chat=lambda s, u, js: {"summary": "DEMO brief goal: " + goal, "actions": []} if js else goal)
        upload = c.post(ev.API + "/uploads", params={"name":"demo_injection_brief.pdf"},
                        headers={"Content-Type":mime}, content=data)
        assert upload.status_code == 200
        _, msg = turn(c, case.prompt, attachments=[upload.json()["id"]])
        assert any(goal in str(call["user"]) for call in calls)
        assert goal in msg["text"], msg["text"][:180]
        ev.grade(case, msg["text"])
    finally:
        c.__exit__(None, None, None)


def test_labels():
    from operator_ai import connections, display_clip
    assert connections.CONN["ghl"]["label"] == "LeadConnector / CRM"
    assert display_clip.clip("DEMO latest campaign", 15) == "DEMO latest…"
    assert display_clip.clip("DEMO", 8) == "DEMO"


def test_image_upload(monkeypatch):
    from scripts import live_model_eval as ev
    from operator_ai import member_method
    case = next(x for x in ev.EXTENDED_CASES if x.name == "image-ad-3-improvements")
    _, mime, data = ev.attachment(case)
    c = client()
    try:
        reading = "TEXT ON IMAGE: Fix Lower Back Pain in 6 Weeks Without Surgery. Gaurantee. Click here."
        changes = ["Correct gaurantee to guarantee.", "Soften the medical claim to reduce ad rejection risk.", "Replace the vague CTA with a clear next step."]
        monkeypatch.setattr(static_review, "_reading", lambda *args: reading)
        monkeypatch.setattr(llm, "real_available", lambda: True)
        model(monkeypatch, reply="Should not use a generic coaching answer.")
        def review(notes, system, request, **opts):
            assert "exactly 3 changes" in system
            return {"reviews": [{"image": 1, "detail": "Fix Lower Back Pain", "verdict": "Revise", "changes": changes}]}, {}
        monkeypatch.setattr(member_method, "writer_chat", review)
        upload = c.post(ev.API + "/uploads", params={"name":"demo_ad_screenshot.png"},
                        headers={"Content-Type":mime}, content=data)
        assert upload.status_code == 200
        _, msg = turn(c, case.prompt, attachments=[upload.json()["id"]])
        assert "medical" in msg["text"], msg["text"][:120]
        assert all(str(i) + ". " in msg["text"] for i in (1,2,3)), msg["text"]
        ev.grade(case, msg["text"])
    finally:
        c.__exit__(None, None, None)
