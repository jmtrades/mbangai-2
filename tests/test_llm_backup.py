"""Launch v2 CP-02: primary -> backup model (same provider, same key) only after an unbilled failure. No network: httpx.post is faked."""
import pytest
from operator_ai import llm, config


class _R:
    def __init__(self, code, text="ok"): self.status_code, self.text, self._t = code, "err" if code != 200 else "", text
    def json(self): return {"choices": [{"message": {"content": self._t}}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}}


@pytest.fixture
def fake(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "_off", lambda: False); monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(llm, "_stub_on", lambda: False); monkeypatch.setattr(llm, "_cache_dir", lambda: None)
    monkeypatch.setattr(llm, "_load_key", lambda: "test-key"); monkeypatch.setattr(llm, "_ledger_begin", lambda b, p, images=0: "rid")
    monkeypatch.setattr(llm, "_ledger_end", lambda *a, **k: None); monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "BACKUP_MODEL", "grok-4")
    # a running process whose key has already answered (since a8b79bf7 a cold process first runs a 1-token key check; that path has
    # its own test below). Without this the first test in the file also counted that probe call.
    monkeypatch.setattr(llm, "_ST", {"last_ok": llm.time.time(), "last_err": None, "last_err_at": None, "kind": None, "fails": 0, "model_err_at": None})
    def setup(codes):
        def post(url, json=None, headers=None, timeout=None):
            calls.append(json["model"]); return codes[json["model"]]
        monkeypatch.setattr(llm.httpx, "post", post)
        return calls
    return setup


def test_backup_answers_when_primary_model_is_gone(fake):
    calls = fake({config.LLM_MODEL: _R(404), "grok-4": _R(200, "from backup")})
    text, _ = llm.chat("s", "u")
    assert text == "from backup" and llm.last_model() == "grok-4" and calls == [config.LLM_MODEL, "grok-4"]


def test_rate_limited_primary_retries_then_backup(fake):
    calls = fake({config.LLM_MODEL: _R(429), "grok-4": _R(200, "b")})
    assert llm.chat("s", "u")[0] == "b" and calls == [config.LLM_MODEL, config.LLM_MODEL, "grok-4"]


def test_possibly_billed_failure_never_falls_through(fake):
    calls = fake({config.LLM_MODEL: _R(500), "grok-4": _R(200, "b")})
    with pytest.raises(llm.LLMError): llm.chat("s", "u")
    assert calls == [config.LLM_MODEL]   # a 5xx may have been billed: no second paid attempt


def test_spend_block_is_not_retried_on_backup(fake, monkeypatch):
    fake({config.LLM_MODEL: _R(200), "grok-4": _R(200)})
    def blocked(b, p, images=0): raise llm.SpendBlocked("no_approval", "no approval")
    monkeypatch.setattr(llm, "_ledger_begin", blocked)
    with pytest.raises(llm.SpendBlocked): llm.chat("s", "u")


def test_primary_404_keeps_the_supplier_verified_so_the_backup_can_be_reserved(fake, monkeypatch):
    """With the real ledger, ai_ledger.supplier() must stay verified after a 404/429 (the key was accepted), or the CP-02 backup
    call is held as 'supplier unverified' every time the primary model is gone."""
    from operator_ai import ai_ledger
    fake({config.LLM_MODEL: _R(404), "grok-4": _R(200, "from backup")})
    with pytest.raises(llm.LLMError): llm._chat_one("s", "u", False, 0.2, 10, False, config.LLM_MODEL)
    assert ai_ledger.supplier()["verified"] is True
    monkeypatch.setattr(config, "DISABLE_LLM", False); monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "spend_block_reason", lambda **k: None)
    assert llm._status_core(probe=False)["state"] == "degraded"   # the header still shows the failure


def test_cold_key_check_falls_back_to_the_backup_model(fake, monkeypatch):
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0, "model_err_at": None})
    monkeypatch.setattr(llm, "_sup", {"at": 0.0})
    calls = fake({config.LLM_MODEL: _R(404), "grok-4": _R(200, "OK")})
    llm._ensure_supplier()
    from operator_ai import ai_ledger
    assert calls == [config.LLM_MODEL, "grok-4"] and ai_ledger.supplier()["verified"] is True
