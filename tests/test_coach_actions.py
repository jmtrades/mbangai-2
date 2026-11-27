"""Delphi-parity section 4 / P1-1, P1-2: a grounded coach answer offers the next job; starting it uses the agent path and sends nothing.

- a covered, cited webinar answer carries a "Build this webinar" action; the text never says it was launched or sent;
- a refused question carries no action;
- starting the action opens an agent chat with the build request and leaves nothing sent in the queue;
- an action the answer did not offer, an unknown answer, or someone else's answer cannot be started;
- no banned name in the action cards.
Offline: the model is a fixture and the agent turn itself is not run."""
import json

import pytest

from operator_ai import agent, cite_gate, coach_actions, db, index, llm
from operator_ai.agents import coach

OWNER = {"username": "owner", "role": "owner"}
Q = "How should I structure a webinar funnel?"


@pytest.fixture(scope="module")
def corpus_ready():
    from operator_ai import seed
    db.init(); seed.seed(); index.get_index(rebuild=True)


@pytest.fixture
def grounded(monkeypatch):
    monkeypatch.setenv("OPERATOR_NO_REPLAY", "1")
    monkeypatch.setattr(llm, "available", lambda: True)

    def chat(system, user, **k):   # the first source's own words, cited
        if "SOURCES:\n" not in user: raise llm.LLMError("fixture: only the grounded answer is planted")
        first = user.split("SOURCES:\n", 1)[1].split("\n", 1)[-1].replace("\n", " ")
        sent = next((s.strip() for s in first.split(". ") if len(s.split()) >= 8), first[:160])
        return {"covered": "yes", "answer": f"{sent}. [S1]"}, 0.0
    monkeypatch.setattr(llm, "chat", chat)


def _covered(out):
    if out["covered"] not in ("yes", "partial") or not out["citations"]:
        pytest.skip("this index has no direct passage for the question")


def test_offer_rules():
    cited = {"covered": "yes", "citations": [{"ref": "S1"}]}
    acts = coach_actions.offer(Q, cited)
    assert [a["id"] for a in acts][0] == "build_webinar" and len(acts) <= coach_actions.MAX_ACTIONS
    assert all(a["needs_approval"] is True and a["payload"]["brief"] for a in acts)
    assert coach_actions.offer(Q, {"covered": "no", "citations": []}) == []
    assert coach_actions.offer(Q, {**cited, "not_covered_honest": True}) == []
    assert coach_actions.offer(Q, {"covered": "yes", "citations": []}) == [], "no source left, no action"
    assert coach_actions.offer("What mindset should I have?", cited) == [], "nothing the agent builds"
    assert not cite_gate.BANNED.search(json.dumps(coach_actions.KINDS)) and not cite_gate.BANNED.search(coach_actions.NOTE)


def test_covered_answer_offers_the_build_and_never_claims_it_ran(corpus_ready, grounded):
    out = coach.run(Q, student="owner")
    _covered(out)
    assert any(a["id"] == "build_webinar" and a["label"] == "Build this webinar" for a in out["actions"]), out["actions"]
    low = out["answer"].lower()
    assert "i've launched" not in low and "i've sent" not in low and "i have sent" not in low
    assert not cite_gate.BANNED.search(json.dumps(out["actions"]))


def test_refused_question_offers_nothing(corpus_ready):
    out = coach.run("How do I deploy a Kubernetes cluster?", student="owner")
    assert out["covered"] == "no" and out.get("actions") == []


def test_start_opens_the_agent_chat_and_sends_nothing(corpus_ready, grounded, monkeypatch):
    out = coach.run(Q, student="owner")
    _covered(out)
    monkeypatch.setattr(agent, "_run_gated", lambda *a, **k: None)   # the agent turn itself is covered by the agent's own tests
    before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    got = coach_actions.start(out["_run_id"], "build_webinar", OWNER)
    assert got["sent"] is False and got["kind"] == "webinar" and got["thread_id"]
    msgs = db.q("SELECT role, text FROM messages WHERE thread_id=? ORDER BY id", (got["thread_id"],))
    assert msgs and msgs[0]["role"] == "user" and "Build my webinar" in msgs[0]["text"] and "wait for my approval" in msgs[0]["text"]
    assert Q in msgs[0]["text"]
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == before, "starting the action queues and sends nothing by itself"
    assert not db.q("SELECT id FROM queue WHERE status IN ('sent', 'approved', 'executed')")


def test_start_is_refused_when_the_answer_did_not_offer_it(corpus_ready, grounded, monkeypatch):
    monkeypatch.setattr(agent, "_run_gated", lambda *a, **k: None)
    refused = coach.run("How do I deploy a Kubernetes cluster?", student="owner")
    with pytest.raises(ValueError): coach_actions.start(refused["_run_id"], "build_webinar", OWNER)
    with pytest.raises(ValueError): coach_actions.start(refused["_run_id"], "wire_money", OWNER)
    with pytest.raises(ValueError): coach_actions.start(99999999, "build_webinar", OWNER)
    out = coach.run(Q, student="owner")
    _covered(out)
    with pytest.raises(PermissionError): coach_actions.start(out["_run_id"], "build_webinar", {"username": "someone_else", "role": "student"})


def test_route_uses_the_coach_permission():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "operator_ai" / "api_v3.py").read_text(encoding="utf-8")
    i = src.index('@router.post("/api/coach/actions/{action_id}/start")')
    assert 'R("coach")' in src[i:i + 260]


# ------------------------------------------------------------------ end to end: the real agent turn (offline), nothing stubbed
def _seed_run(q):
    import time
    acts = coach_actions.offer(q, {"covered": "yes", "citations": [{"ref": "S1"}]})
    db.x("INSERT INTO runs(agent,title,status,input,output,started,subject) VALUES('coach','t','done',?,?,?,?)",
         (json.dumps({"question": q, "student": "owner"}), json.dumps({"actions": acts}), time.time(), "owner"))
    return db.q("SELECT MAX(id) i FROM runs WHERE agent='coach'", one=True)["i"]


def _finish(mid, limit=150):
    import time
    t0 = time.time()
    while time.time() - t0 < limit:
        m = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
        meta = json.loads(m["meta"] or "{}")
        if meta.get("status") != "running": return m["text"] or "", meta
        time.sleep(0.5)
    raise AssertionError("the agent turn did not finish")


def _kinds(meta):
    return [e.get("type") or e.get("kind") or e.get("tool") for e in (meta.get("events") or [])]


def test_end_to_end_webinar_action_opens_the_intake_and_sends_nothing(corpus_ready):
    got = coach_actions.start(_seed_run("How do I plan the running order of my first webinar?"), "build_webinar", OWNER)   # not Q: the agent refuses the same message twice (double-tap guard)
    text, meta = _finish(got["message_id"])
    assert meta.get("status") == "done" and "webinar_intake" in _kinds(meta), (_kinds(meta), text[:200])
    assert not db.q("SELECT id FROM queue WHERE status IN ('sent', 'approved', 'executed')")
    low = text.lower()
    assert "i've sent" not in low and "has been sent" not in low


def test_end_to_end_message_drafts_about_a_webinar_do_not_start_a_webinar_build(corpus_ready):
    q = "How do I follow up with webinar registrants who didn't show?"
    got = coach_actions.start(_seed_run(q), "draft_outreach", OWNER)
    user_msg = db.q("SELECT text FROM messages WHERE thread_id=? ORDER BY id LIMIT 1", (got["thread_id"],), one=True)["text"]
    assert "webinar" not in user_msg.lower() and "live session registrants" in user_msg
    text, meta = _finish(got["message_id"])
    assert meta.get("status") == "done" and "webinar_run" not in _kinds(meta) and "webinar_intake" not in _kinds(meta), _kinds(meta)
    assert not db.q("SELECT id FROM queue WHERE status IN ('sent', 'approved', 'executed')")


# ------------------------------------------------------------------ P1-3: the ads action never renders by itself
def test_ads_action_drafts_in_the_chat_and_starts_no_render(corpus_ready, monkeypatch):
    from pathlib import Path
    from operator_ai import creative_jobs
    src = (Path(__file__).resolve().parent.parent / "operator_ai" / "coach_actions.py").read_text(encoding="utf-8")
    for word in ("creative_jobs", "media_providers", "media_approval", "httpx", "requests"):
        assert word not in src, f"coach_actions must not reach {word}: renders go through the agent's capped, consent-gated job path"
    calls = []
    monkeypatch.setattr(creative_jobs, "start", lambda *a, **k: calls.append(("start", a, k)) or {"id": "x", "status": "queued"})
    monkeypatch.setattr(creative_jobs, "start_presenter", lambda *a, **k: calls.append(("presenter", a, k)) or {"id": "x", "status": "queued"})
    got = coach_actions.start(_seed_run("What hook should my dentist ad open with?"), "build_ads", OWNER)
    assert got["kind"] == "ads" and got["sent"] is False
    text, meta = _finish(got["message_id"])
    assert meta.get("status") == "done"
    assert not calls, "starting the ads action does not start a render or a presenter clip"
    assert not db.q("SELECT id FROM queue WHERE status IN ('sent', 'approved', 'executed')")


def test_member_view_of_a_coach_run_keeps_the_action_cards():
    from operator_ai import app
    acts = coach_actions.offer(Q, {"covered": "yes", "citations": [{"ref": "S1"}]})
    seen = app.member_run_view({"agent": "coach", "id": 1, "input": {"question": Q}, "output": {"answer": "x", "actions": acts, "citations": [{"ref": "S1", "title": "t"}]}})
    assert seen["output"]["actions"] == acts and "citations" not in seen["output"]
