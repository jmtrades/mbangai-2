"""Production mode and the member spend path. Isolated ledger, no live accounts or network."""
import contextlib
import json

import pytest

from operator_ai import ai_ledger as ledger, config, llm
from tests import _spend_fixture as spend
from tests.test_standing_member_approval import _on, _spend


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    data = spend.setup(tmp_path, monkeypatch, activate=False)
    spend.llm_reachable(monkeypatch)
    spend.verified_supplier(monkeypatch)
    monkeypatch.setenv("OPERATOR_ENV", "production")
    monkeypatch.delenv("OPERATOR_LLM_CACHE_ONLY", raising=False)
    monkeypatch.setenv("OPERATOR_AI_STANDING_FILE", str(tmp_path / "ai_activation" / "standing.json"))
    monkeypatch.setattr(llm, "STREAM_BACKOFF_S", 0)
    monkeypatch.setattr(llm, "STREAM_TRIES", 2)
    monkeypatch.setattr(llm, "_ensure_supplier", lambda: None)
    with ledger.binding(tenant="DEMO-A", member="DEMO-member"):
        yield data


@pytest.mark.parametrize("legacy", [False, True])
def test_chat_approval_survives_only_the_additional_speech_meter(workspace, monkeypatch, tmp_path, legacy):
    assert _on() == 0
    record = ledger.standing()["record"]
    record["pricing_sha256"] = "0b7c89c640e1ad08132ec1bd2068945d563b74df0a6144a40b02f478a4b9b878"
    if legacy:
        record.pop("pricing_prices_sha256")
    else:
        record["pricing_prices_sha256"] = "8140cd2ebf360257349c39d3b540cb794e89147f178c796fa26133748fc4e3c8"
    ledger.standing_path().write_text(json.dumps(record))
    assert ledger.standing()["state"] == "ACTIVE"
    assert not ledger.block_reason(purpose="chat") and not ledger.block_reason(purpose="stream")
    assert ledger.block_reason(purpose="stt", model="grok-voice-transcribe-2.0#rest", unit="audio_second")
    table = ledger.pricing()
    table["models"][config.LLM_MODEL]["prompt"] *= 2
    path = tmp_path / "revised.json"
    path.write_text(json.dumps(table))
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(path))
    assert ledger.standing()["state"] == "HELD"
    assert ledger.block_reason(purpose="stream")


@pytest.mark.parametrize("name", ["OPERATOR_LLM_STUB", "OPERATOR_LLM_CACHE", "OPERATOR_LLM_CACHE_ONLY"])
def test_production_cannot_replay_or_bill_a_stub(workspace, monkeypatch, tmp_path, name):
    from operator_ai import app
    assert _on() == 0
    assert llm.ai_state()["on"]
    monkeypatch.setenv(name, str(tmp_path / "replay") if name == "OPERATOR_LLM_CACHE" else "1")
    assert not llm.real_available() and not llm.ai_state()["on"] and not llm.ai_state("stream")["on"]
    assert any(k == "test_switch_on" and name in v for k, v in app._ready_blockers())
    assert not app._coach_ai_state()["on"]
    assert not ledger.chat_real_ok()[0]
    monkeypatch.setattr(llm, "_cache_get", lambda *_: pytest.fail("replay"))
    monkeypatch.setattr(llm, "_stub_chat", lambda *_: pytest.fail("stub"))
    with pytest.raises(llm.LLMError):
        llm.chat("s", "u")
    with pytest.raises(llm.LLMError):
        list(llm.stream("s", "u"))
    assert spend.ops(workspace) == ["identity"]
    monkeypatch.setenv("OPERATOR_ENV", "staging")
    assert not llm.production_test_modes()


def test_workspace_budget_exact_boundary_never_disables_a_different_member(workspace):
    assert _on(tenant=0.1, daily=0.2) == 0
    _spend("DEMO-A", 0.1, 0.1)
    assert llm.ai_state("chat")["code"] == "today"
    with ledger.binding(tenant="DEMO-B", member="DEMO-2"):
        assert llm.ai_state("stream")["on"]
        _spend("DEMO-B", 0.1, 0.1)
    with ledger.binding(tenant="DEMO-C", member="DEMO-3"):
        assert llm.ai_state("stream")["code"] == "today"


def _wire(workspace, monkeypatch, codes, *, backup=True, empty=False):
    assert llm.BACKUP_MODEL and llm.BACKUP_MODEL != config.LLM_MODEL
    approvals = spend.default_approvals()
    if backup:
        approvals.append(dict(approvals[1], id="second-stream", model=llm.BACKUP_MODEL))
    spend.write_activation(workspace.parent, monkeypatch, approvals=approvals)
    calls = []

    @contextlib.contextmanager
    def fake_stream(*args, **kwargs):
        import httpx
        calls.append(kwargs["json"]["model"])
        frame = {"choices": [] if empty else [{"delta": {"content": "Verified."}}],
                 "usage": {"prompt_tokens": 8, "completion_tokens": 3}}
        yield httpx.Response(codes[len(calls) - 1], text="data: " + json.dumps(frame) + "\n\ndata: [DONE]\n")

    monkeypatch.setattr(llm.httpx, "stream", fake_stream)
    return calls


@pytest.mark.parametrize("codes", [[404, 200], [429, 429, 200]])
def test_stream_backup_reserves_only_after_unbilled_rejection(workspace, monkeypatch, codes):
    calls = _wire(workspace, monkeypatch, codes)
    assert "".join(llm.stream("s", "u", max_tokens=30)) == "Verified."
    assert calls == [config.LLM_MODEL] * (len(codes) - 1) + [llm.BACKUP_MODEL]
    assert llm.last_model() == llm.BACKUP_MODEL
    assert spend.ops(workspace) == ["identity"] + ["reserve", "release"] * (len(codes) - 1) + ["reserve", "commit"]
    assert {r["tenant"] for r in ledger._state().values()} == {"DEMO-A"}


@pytest.mark.parametrize("code", [401, 402, 403, 500, 503, 200])
def test_no_stream_retry_after_denial_unknown_or_empty_success(workspace, monkeypatch, code):
    calls = _wire(workspace, monkeypatch, [code, 200], empty=True)
    with pytest.raises(llm.LLMError):
        list(llm.stream("s", "u", max_tokens=30))
    assert calls == [config.LLM_MODEL]
    assert spend.ops(workspace).count("reserve") == 1


def test_stream_backup_requires_separate_approval(workspace, monkeypatch):
    calls = _wire(workspace, monkeypatch, [404, 200], backup=False)
    with pytest.raises(llm.SpendBlocked):
        list(llm.stream("s", "u", max_tokens=30))
    assert calls == [config.LLM_MODEL]
    assert spend.ops(workspace) == ["identity", "reserve", "release"]


def test_stopping_after_first_chunk_closes_reservation_once(workspace, monkeypatch):
    calls = _wire(workspace, monkeypatch, [200])
    chunks = llm.stream("s", "u", max_tokens=30)
    assert next(chunks) == "Verified."
    chunks.close()
    assert calls == [config.LLM_MODEL]
    assert spend.ops(workspace) == ["identity", "reserve", "commit"]


def test_pinned_request_never_switches_models(workspace, monkeypatch):
    calls = _wire(workspace, monkeypatch, [404, 200])
    with pytest.raises(llm.LLMError):
        list(llm.stream("s", "u", max_tokens=30, model=config.LLM_MODEL))
    assert calls == [config.LLM_MODEL]
    assert spend.ops(workspace) == ["identity", "reserve", "release"]
