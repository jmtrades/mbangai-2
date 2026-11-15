"""S0 carry-over F-025/F-027 rest: a reply with an unclosed code fence or bold marker, or prose cut off at the token cap, is
regenerated once (inside the same chat-turn charge, F-141) and, if still broken, closed and trimmed. JSON and probes are untouched."""
from operator_ai import llm


def _fake(monkeypatch, outs):
    calls = []
    def one(system, user, json_mode, temperature, max_tokens, _probe, model):
        calls.append(max_tokens); return outs[min(len(calls) - 1, len(outs) - 1)], 0.1
    monkeypatch.setattr(llm, "_chat_one", one)
    return calls


def test_good_reply_is_one_call(monkeypatch):
    calls = _fake(monkeypatch, ["All good. Next, book the call."])
    assert llm.chat("s", "u")[0] == "All good. Next, book the call." and len(calls) == 1


def test_unclosed_markdown_is_regenerated_once(monkeypatch):
    calls = _fake(monkeypatch, ["Your hook: **Stop guessing", "Your hook: **Stop guessing.**"])
    assert llm.chat("s", "u", max_tokens=500)[0] == "Your hook: **Stop guessing.**"
    assert calls == [500, 801]


def test_cut_off_reply_still_broken_is_repaired_not_shown_raw(monkeypatch):
    long = ("Plan the week. " * 140) + "Then on Friday you"
    longer = ("Plan the week. " * 220) + "Then on Friday you"      # the retry with more room is cut off at its cap too
    calls = _fake(monkeypatch, [long, longer])
    out = llm.chat("s", "u", max_tokens=500)[0]
    assert len(calls) == 2 and out.endswith("Plan the week.") and not out.endswith("you")


def test_json_and_lists_are_left_alone(monkeypatch):
    calls = _fake(monkeypatch, [{"a": "**x"}])
    assert llm.chat("s", "u", json_mode=True)[0] == {"a": "**x"} and len(calls) == 1
    assert not llm.broken(("Step one. " * 300) + "\n- Book the call", 500)
