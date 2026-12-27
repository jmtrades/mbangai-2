"""Adversarial member flows. All network boundaries and model completions are offline."""
import json
import logging
import re

import pytest

from operator_ai import (agent, ai_ledger, config, credits, index, llm, member_memory,
                         turn_evidence as te, uploads, usage, voice)
from operator_ai.agents import coach
from tests.audit596_kit import client, model_off, turn
from tests.test_fixall_core_topics_cited import TOPICS, _wire, ws  # noqa: F401

MEMBER = {"role": "student", "username": "student"}


def test_member_without_uploads_uses_full_licensed_passages(ws, monkeypatch):
    q, notes, answer = TOPICS["vsl"]
    marker = "Finish with one invitation to schedule a review."
    extra = "Distinguish an observed result from a claim that still needs checking. " * 12
    _wire(monkeypatch, [(notes[0][0], notes[0][1] + extra + marker), notes[1]], answer)
    searches, prompts = [], []
    course = index.course_index
    chat = llm.chat

    def spy(*a, **kw):
        searches.append(True)
        return course(*a, **kw)

    def complete(system, user, **kw):
        prompts.append(user)
        return chat(system, user, **kw)

    monkeypatch.setattr(index, "course_index", spy)
    monkeypatch.setattr(llm, "chat", complete)
    proof = te.Evidence(54)
    token = te.CURRENT.set(proof)
    try: out = coach.run(q, [], "priya")
    finally: te.CURRENT.reset(token)
    assert searches and any(marker in p for p in prompts)
    assert proof.course == 2 and proof.docs == 0 and proof.route == "coach_grounded"
    assert "hook" in out["answer"].lower() or "problem" in out["answer"].lower()
    assert not re.search(r"(?i)haynes|claude|higgsfield|grok|ghl|cited|lesson|module|\[S\d+\]", out["answer"])


def test_no_coverage_blocks_fake_account_results(ws, monkeypatch):
    _wire(monkeypatch, [], "Your ROAS was 97x. You should double the budget.")
    out = coach.run("How are my ads doing?", [], "priya")
    assert "97" not in out["answer"] and out["answer"]
    assert "Answer it fully anyway" not in coach.CLIENT_BP_PROMPT
    assert "Illustrative example" in coach.CLIENT_BP_PROMPT


@pytest.mark.parametrize("ask,expected", [
    ("What did my ads do?", "ads_analyse"),
    ("How is my funnel converting?", "funnel_metrics"),
    ("Check my CRM leads", "crm_read"),
    ("Audit my landing page", "review_work"),
    ("What is on my calendar?", "booking_events"),
    ("How should I grow sales?", "coach"),
    ("Research the competitors in this niche", "research"),
])
def test_planner_cannot_report_account_state(ask, expected):
    draft = {"action": "reply", "reply": "I looked at the account. Your CPL was $991."}
    plan = te.planner_result(draft, ask)
    assert plan["action"] == "tools" and plan["calls"][0]["tool"] == expected
    assert "991" not in str(plan) and expected in agent.TOOLS
    if te.lookup(ask):
        assert agent.plan(ask, None, MEMBER)[0]["calls"][0]["tool"] == expected


@pytest.mark.parametrize("sentence", [
    "I checked your ad account.", "I researched their website.", "I watched your video.",
    "I've listened to the recording.", "We pulled your leads.", "I updated the deal.",
    "I created the funnel.", "I audited your page.", "I looked at your calendar.",
    "Your ad spend was $804.", "Your CPL was $7.", "Your ROAS was 9.2x.",
    "Your conversion rate was 39%.", "You had 980 leads.", "Their account has 8100 followers.",
    "See https://invented.example/overview.", "I scanned your CRM.",
])
def test_unsupported_claim_never_reaches_a_member(sentence):
    proof = te.Evidence(1)
    proof.result("ads_analyse", {"error": True, "spend": "$804"})
    proof.result("research", {"sources": [], "summary": sentence})
    proof.result("coach", {"answer": sentence})
    assert sentence not in proof.check(sentence) and proof.gate == "blocked"
    assert [item["status"] for item in proof.calls] == ["fail", "empty", "empty"]


def test_verified_links_figures_and_example_survive():
    proof = te.Evidence(1)
    proof.remember("See https://input.example/path")
    proof.result("research", {"sources": [{"url": "https://verified.example/news"}]})
    proof.result("ads_analyse", {"spend": "$804", "roas": "2.5x"})
    msg = ("I checked your ads. Your ad spend was $804. Your ROAS was 2.5x. "
           "Read [this](https://verified.example/news) or https://input.example/path. "
           "Illustrative example: your conversion rate was 42%.")
    assert proof.check(msg) == msg and proof.gate == "pass"
    assert "99" not in proof.check("Your ROAS was 99x.")
    assert "CRM" not in proof.check("I pulled your CRM leads.")
    assert "evil" not in proof.check("See https://input.example/path/evil.")


def test_no_leaks_after_grounding():
    proof = te.Evidence(1)
    for word in ("Kling", "Higgsfield", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI",
                 "Jeremy Haynes", "HighLevel", "GHL", "GoHighLevel", "SOPs", "citations", "cited",
                 "module 4", "lesson 5", "programme library", "programme's method", "the course's"):
        assert word.casefold() not in proof.check(f"I watched the video. See {word} for details.").casefold()


def test_stream_split_across_tokens_and_persisted_text(monkeypatch):
    model_off(monkeypatch)
    t = agent.Turn(109, -45123, MEMBER)
    monkeypatch.setattr(t, "persist", lambda *a: None)
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter([
        "I ch", "ecked your ads. Your RO", "AS was 901x. Go to htt", "ps://invented.example/now."]))
    try:
        t.stream("", "", "")
        t.finish()
        for text in (t.text, "".join(e["text"] for e in t.events if e["t"] == "delta")):
            assert text and not any(s in text for s in ("901", "invented.example", "checked your ads"))
    finally:
        agent._BUS.pop(t.bk, None)


def test_mixed_attachment_status_and_unread_recording(monkeypatch):
    def load(user, fid):
        if fid == "two": return {"kind": "doc", "name": "agenda.txt", "text": "Meet at noon."}
        return {"kind": "recording", "name": "demo.mov", "text": "", "note": "private provider error"}
    monkeypatch.setattr(uploads, "load", load)
    states = []
    content = agent._att_text({"attachments": [{"id": "one"}, {"id": "two"}]}, statuses=states)
    assert states == ["unheard", "read"]
    assert "could not be transcribed" in content and "Do NOT guess" in content
    assert "private provider" not in content and "Meet at noon" in content
    model_off(monkeypatch)
    c = client("student")
    try:
        _, m = turn(c, "Please review what was said in this clip", attachments=["one"])
        assert "transcribe" in m["text"] and "private provider" not in m["text"]
        assert not m["meta"].get("deliverables")
    finally: c.__exit__(None, None, None)


def test_default_models_have_verified_tariffs():
    for key in (config.LLM_MODEL, config.FAST_MODEL, llm.BACKUP_MODEL, config._env("OPERATOR_VISION_MODEL", config.LLM_MODEL)):
        assert ai_ledger.price_problem(key, "tokens") is None
    assert voice.STT_MODEL == voice.STT_WIRE_MODEL + "#rest"
    assert ai_ledger.price_problem(voice.STT_MODEL, "audio_second") is None
    assert ai_ledger.estimate_units(voice.STT_MODEL, 3600) == pytest.approx(0.1)
    assert ai_ledger.price_problem(voice.STT_WIRE_MODEL, "audio_second")[0] == "pricing_unverified"


@pytest.mark.parametrize("wallet", [None, {}, {"available": None, "balance": 500}, {"available": ""}, {"balance": 0}])
def test_empty_balance_cannot_extend_or_crash(monkeypatch, wallet):
    box = {"budget": 10., "side": 10.}
    token = usage._ONE.set(box)
    monkeypatch.setattr(credits, "balance", lambda: wallet)
    try:
        assert usage.turn_reserve_or_extend(9) == (False, "insufficient")
        assert usage.turn_reserve_or_extend(9, available=float("nan")) == (False, "cap")
        assert box == {"budget": 10., "side": 10.}
        assert "balance 0" in str(usage.OutOfCredits("chat", None, 9))
    finally: usage._ONE.reset(token)


def test_stopped_generation_is_not_new_context(monkeypatch):
    rows = [{"role": "assistant", "text": "stale script", "meta": json.dumps({"status": s})}
            for s in ("stopped", "aborted", "cancelled", "error")]
    rows.append({"role": "assistant", "text": "safe prior", "meta": '{"status":"done"}'})
    monkeypatch.setattr(agent.db, "q", lambda *a, **kw: rows)
    assert [m["text"] for m in agent._prior_turns(23, 9)] == ["safe prior"]


def test_telemetry_logs_only_structural_data(caplog):
    proof = te.Evidence(19)
    tok = te.CURRENT.set(proof)
    try:
        te.retrieval(3, 1, "ok")
        te.record("research", "ok", {"url": "https://private.example/report", "name": "Private Company"})
        proof.attachments.append("unheard")
        te.model_used(config.LLM_MODEL)
        proof.check("Your ROAS was 22x.")
        with caplog.at_level(logging.INFO, logger=te.LOG.name): proof.log()
    finally: te.CURRENT.reset(tok)
    log = caplog.records[-1].getMessage()
    assert "Private Company" not in log and "private.example" not in log
    data = json.loads(log.split(" ", 1)[1])
    assert data["route"] == "coach_grounded" and data["model"] == config.LLM_MODEL
    assert data["tools_called"] == [{"name": "research", "status": "ok"}]
    assert data["grounding_gate"] == "blocked" and data["course_hits"] == 3


def test_memory_keeps_business_terms_and_rejects_sensitive_input():
    assert not member_memory._secret("Our token pricing depends on usage.")
    assert member_memory._secret("Their password is confidential")
    assert member_memory._secret("Payment card " + " ".join(["1234"] * 4))


def test_status_questions_do_not_fall_through_to_a_coaching_script(monkeypatch):
    from operator_ai import state_answers, creative_jobs
    monkeypatch.setattr(state_answers, "_cards", lambda *a: [])
    monkeypatch.setattr(creative_jobs, "_view", lambda: {})
    for ask, expected in [
        ("Did the email go out?", "verify a send"), ("Is my ad ready?", "matching ad"),
        ("Show me my leads", "access"), ("How many leads did I get last week?", "access"),
    ]:
        kind, answer = state_answers.answer(ask, 2, MEMBER)
        assert kind in ("email", "asset", "leads") and expected in answer
    assert te.lookup("What is my conversion rate?") == "funnel_metrics"
    assert te.lookup("How should I improve my conversion rate?") is None


def test_ad_status_needs_current_client_and_download(monkeypatch, tmp_path):
    from operator_ai import creative_jobs, member_context, state_answers
    monkeypatch.setattr(state_answers, "_cards", lambda *a: [{"kind": "creative", "job": {"id": "demo"}}])
    job = {"id": "demo", "tenant": creative_jobs._tenant_id(), "user": "student",
           "kind": "image", "status": "done", "file": "demo.png"}
    monkeypatch.setattr(creative_jobs, "_view", lambda: {"demo": job})
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    def result(): return state_answers.answer("Is my ad ready?", 4, MEMBER)[1]
    assert "couldn't confirm" in result()
    f = tmp_path / "creatives/files/demo.png"
    f.parent.mkdir(parents=True)
    from PIL import Image
    Image.new("RGB", (20, 20), "blue").save(f)
    assert "download" in result()
    tok = member_context.FOR_CLIENT.set("another-client")
    try: assert "download" not in result()
    finally: member_context.FOR_CLIENT.reset(tok)
    job["user"] = "other"
    assert "download" not in result()


def test_offline_member_http_has_no_training_fallback(monkeypatch):
    model_off(monkeypatch)
    c = client("student")
    try:
        _, reply = turn(c, "How should I grow sales?")
        assert reply["text"]
        assert not re.search("(?i)lessons say|pulled straight|open a marker", reply["text"])
        for ask, fragment in [("What did my ads do?", "owner"), ("Check my CRM leads", "owner"),
                              ("What is my conversion rate?", "conversion"), ("Is my ad ready?", "matching ad")]:
            _, reply = turn(c, ask)
            assert reply["meta"]["status"] == "done" and fragment in reply["text"].lower()
            assert not reply["meta"].get("deliverables")
    finally: c.__exit__(None, None, None)


def test_speech_wire_model_and_meter_are_separate(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    import httpx
    from operator_ai import video_ads
    calls = []
    @contextmanager
    def charge(provider, key, unit, upper, purpose):
        assert (key, unit, purpose) == (voice.STT_MODEL, "audio_second", "stt")
        assert upper >= 1
        yield SimpleNamespace(sent=lambda: calls.append("sent"),
                              settle=lambda amount, usage: calls.append((amount, usage["seconds"])))
    def respond(url, **kw):
        assert url.endswith("/v1/stt") and kw["data"]["model"] == voice.STT_WIRE_MODEL
        return httpx.Response(200, json={"text": "Open the workbook", "duration": 1.0, "words": []})
    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(voice, "_usage", lambda: {})
    monkeypatch.setattr(voice, "_bump", lambda **k: None)
    monkeypatch.setattr(llm, "_load_key", lambda: "")
    monkeypatch.setattr(ai_ledger, "charge", charge)
    monkeypatch.setattr(httpx, "post", respond)
    clip = tmp_path / "sample.mp3"
    clip.write_bytes(b"DEMO")
    assert video_ads.xai_words(clip)["text"] == "Open the workbook"
    assert calls == ["sent", (ai_ledger.estimate_units(voice.STT_MODEL, 1), 1)]


def test_price_is_not_ad_spend_and_leads_are_not_bookings():
    proof = te.Evidence(4)
    proof.remember("My offer costs $75. We had 38 leads.")
    assert "$75" not in proof.check("Your ad spend was $75.")
    assert "38" not in proof.check("You had 38 bookings.")
    assert proof.check("You had 38 leads.") == "You had 38 leads."
    assert te.lookup("What is a good ROAS for my account?") is None


def test_successful_read_cannot_launder_unrelated_numbers():
    proof = te.Evidence(6)
    proof.remember(["My offer costs $170.", "Last week I had 8 leads."])
    proof.result("ads_analyse", {"spend": "$0", "leads": 0, "bookings": 3})
    assert "170" not in proof.check("Your ad spend was $170.")
    assert "8" not in proof.check("You had 8 bookings.")
    assert "3" not in proof.check("You had 3 leads.")
    assert proof.check("You had 0 leads.") == "You had 0 leads."
    empty_spend = te.Evidence(7)
    empty_spend.result("ads_analyse", {"spend": 0})
    assert empty_spend.check("I checked your ads. Your ad spend was 0.") == "I checked your ads. Your ad spend was 0."


def test_only_sourced_public_subject_keeps_its_links():
    from operator_ai import member_face, provider_scrub
    proof = te.Evidence(1)
    proof.subjects = member_face.subjects("What's in the news about OpenAI?")
    links = "[1](https://openai.com/news/)[2](https://example.org/news)"
    proof.result("research", {"sources": [{"url": "https://openai.com/news/"}, {"url": "https://example.org/news"}]})
    with provider_scrub.sourced("OpenAI announced news. I run on OpenAI. Claude."):
        assert proof.check(links) == links
        assert "OpenAI" in proof.check("OpenAI announced news.")
        assert "Claude" not in proof.check("Claude.")
        assert "OpenAI" not in proof.check("I run on OpenAI.")
    assert "OpenAI" not in proof.check("I run on OpenAI.")


def test_signup_never_uses_an_existing_workspace_on_slug_collision(monkeypatch):
    from operator_ai import buyer
    ids = iter(["demo-used", "demo-used", "demo-new"])
    monkeypatch.setattr(buyer, "_slug", lambda _: next(ids))
    monkeypatch.setattr(buyer.tenancy, "get", lambda tid: {"id": tid} if tid == "demo-used" else None)
    assert buyer._new_workspace_id("DEMO") == "demo-new"
    monkeypatch.setattr(buyer, "_slug", lambda _: "demo-used")
    with pytest.raises(buyer.HTTPException) as exc:
        buyer._new_workspace_id("DEMO")
    assert exc.value.status_code == 409
