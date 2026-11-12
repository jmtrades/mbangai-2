"""Launch v2 (12 Nov, Junior's live test on 05c5aee2): every POST /api/coach run failed at decompose_question with
PermissionError [Errno 13] (the spend-ledger files had been created by a root shell; the app runs as uid 10001), 0 tokens, an empty
error run. Now: a ledger file error is a labelled spend block, decompose falls back to the rules split on any error, and the coach
always returns a real, labelled answer, whatever fails. Offline: no real provider call."""
import httpx
import pytest
from operator_ai import llm, settings, retrieval, ai_ledger
from operator_ai.agents import coach
from tests import _spend_fixture as SF
from tests.test_access_and_budget import _wait
from tests.test_v2 import client

Q = "My webinar show-up rate is 22%. What should I fix first to get it above 40%?"
DENIED = PermissionError(13, "Permission denied", "/data/ai_ledger/.lock")

@pytest.fixture
def ai_on(tmp_path, monkeypatch):
    client("owner")
    SF.setup(tmp_path, monkeypatch); SF.llm_reachable(monkeypatch); monkeypatch.setitem(llm._sup, "at", 0.0)
    SF.verified_supplier(monkeypatch)
    calls = []
    monkeypatch.setattr(llm.httpx, "post", lambda url, json=None, **k: calls.append(1) or httpx.Response(500, request=httpx.Request("POST", url)))
    return calls

def test_ledger_permission_error_is_a_labelled_spend_block_not_a_crash(ai_on, monkeypatch):
    monkeypatch.setattr(ai_ledger, "begin", lambda *a, **k: (_ for _ in ()).throw(DENIED))
    with pytest.raises(llm.SpendBlocked) as e: llm.chat("s", "u", max_tokens=10)
    assert e.value.code == "ledger_io" and "PermissionError" in e.value.reason and not ai_on   # nothing sent

def test_decompose_falls_back_to_rules_on_any_error(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(DENIED))
    parts, mode = retrieval.decompose(Q)
    assert mode == "heuristic" and parts and parts[0]["sub"]

def test_coach_answers_when_the_ledger_is_unwritable(ai_on, monkeypatch):
    monkeypatch.setattr(ai_ledger, "begin", lambda *a, **k: (_ for _ in ()).throw(DENIED))
    out = coach.run(Q, student="owner")
    assert out["answer"].strip() and out.get("_run_id") and not ai_on

def test_coach_answers_even_when_retrieval_itself_fails(ai_on, monkeypatch):
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: (_ for _ in ()).throw(DENIED))
    out = coach.run(Q, student="owner")
    assert out["answer"].strip() and out.get("_run_id")
    assert "rules-only" in out.get("budget_note", "") and "PermissionError" in out["budget_note"]

def test_post_api_coach_returns_a_done_run_with_an_answer_when_the_ledger_is_unwritable(ai_on, monkeypatch):
    monkeypatch.setattr(ai_ledger, "begin", lambda *a, **k: (_ for _ in ()).throw(DENIED))
    settings.put("ai_token_budget", 1000, "test")
    try:
        s = client("owner")
        r = s.post("/api/coach", json={"question": Q}).json()
        out = _wait(s, r["run_id"])
        assert out["status"] == "done" and out["output"]["answer"].strip(), out
        assert not ai_on
    finally:
        settings.put("ai_token_budget", 0, "test")
