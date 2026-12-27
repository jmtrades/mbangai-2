import pytest

from operator_ai import llm


@pytest.mark.parametrize("streamed", [False, True])
@pytest.mark.parametrize("cut", [True, False])
def test_backup(monkeypatch, streamed, cut):
    monkeypatch.setattr(llm, "BACKUP_MODEL", "DEMO backup")
    calls = []

    def produce(*args):
        calls.append(args[-1])
        if len(calls) == 1:
            error = llm.LLMError("DEMO unavailable")
            error.unbilled = True
            raise error
        if cut and len(calls) == 2:
            llm._ended({"finish_reason": "length"})
            return "DEMO next steps are"
        llm._ended({"finish_reason": "stop"})
        return " ready." if streamed and cut else "DEMO next steps are ready."

    def pieces(*args):
        yield produce(*args)

    monkeypatch.setattr(llm, "_stream_one", pieces)
    monkeypatch.setattr(llm, "_chat_one", lambda *args: (produce(*args), {}))
    result = "".join(llm.stream("DEMO", "DEMO")) if streamed else llm.chat("DEMO", "DEMO")[0]
    assert result == "DEMO next steps are ready."
    assert calls[1:] == ["DEMO backup"] * (2 if cut else 1)


def test_service_error():
    msg = llm.member_visible_fallback(llm.LLMError('HTTP 500: {"error":"DEMO model offline"}'))
    assert all(word not in msg.lower() for word in ("demo", "http", "built-in", "model", "{"))


def test_interrupted_turn(monkeypatch):
    from operator_ai import agent
    from tests.test_meaning_stream import FakeTurn

    def pieces(*args, **kwargs):
        yield "Start with the offer. Then"
        raise llm.LLMError("DEMO interrupted")

    monkeypatch.setattr(llm, "stream", pieces)
    turn = FakeTurn("DEMO")
    answer = turn.stream("DEMO", "DEMO", "")
    assert "cut off" in answer.lower() and "no credits charged" in answer.lower()
    monkeypatch.setattr(agent.Turn, "_finish", lambda self, status: status)
    assert agent.Turn.finish(turn) == "error"
