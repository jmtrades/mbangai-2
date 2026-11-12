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
