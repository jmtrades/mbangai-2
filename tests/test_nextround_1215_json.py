"""Next round (15 Dec): a JSON answer from the model is always an object.

Found by the real-tools scenario tier: when the model answered a JSON question with a bare list (or a string, a number, null), two
builders crashed in the member's turn with "'list' object has no attribute 'get'". Every caller reads the answer with .get(), so
llm.chat(json_mode=True) now treats anything that is not an object as an invalid answer (the same LLMError a broken answer raises, which
every caller already handles). No network: httpx.post is faked, as in tests/test_llm_backup.py."""
import pytest
from operator_ai import llm


class _R:
    status_code, text = 200, ""
    def __init__(self, content): self._c = content
    def json(self): return {"choices": [{"message": {"content": self._c}}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}}


@pytest.fixture
def answer(monkeypatch):
    monkeypatch.setattr(llm, "_off", lambda: False); monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(llm, "_stub_on", lambda: False); monkeypatch.setattr(llm, "_cache_dir", lambda: None)
    monkeypatch.setattr(llm, "_load_key", lambda: "test-key"); monkeypatch.setattr(llm, "_ledger_begin", lambda b, p, images=0: "rid")
    monkeypatch.setattr(llm, "_ledger_end", lambda *a, **k: None); monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "_ST", {"last_ok": llm.time.time(), "last_err": None, "last_err_at": None, "kind": None, "fails": 0, "model_err_at": None})
    def setup(content): monkeypatch.setattr(llm.httpx, "post", lambda url, json=None, headers=None, timeout=None: _R(content))
    return setup


@pytest.mark.parametrize("content", ['["a", "b"]', '[]', '"just a string"', '42', 'null', 'true', '[1, 2, 3] and some words'])
def test_a_json_answer_that_is_not_an_object_is_an_invalid_answer(answer, content):
    answer(content)
    with pytest.raises(llm.LLMError) as e: llm.chat("s", "u", json_mode=True)
    assert "invalid JSON" in str(e.value)


@pytest.mark.parametrize("content,want", [('{"criteria": []}', {"criteria": []}), ('Here you go: {"a": [1, 2]} hope that helps', {"a": [1, 2]}), ('{}', {})])
def test_an_object_answer_is_returned_as_before(answer, content, want):
    answer(content)
    assert llm.chat("s", "u", json_mode=True)[0] == want


def test_plain_text_answers_are_untouched(answer):
    answer('["a", "b"]')
    assert llm.chat("s", "u")[0] == '["a", "b"]'
