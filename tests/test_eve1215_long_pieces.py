"""15 Dec evening, item 5: "Write my VSL script" and "give me a 7 day content plan" said "That didn't finish".

Cause: a long piece is written as one JSON answer. With the short default room the answer was cut off mid-script, the cut-off JSON
could not be read, the writer fell back to the template, and a member is never given a template in place of a draft, so nothing was
saved and the chat said it didn't finish. Now the long pieces get more room, and a cut-off answer is asked once more with more room."""
import pytest

from operator_ai import llm
from operator_ai.roles import core, copywriter, extras

USER = {"username": "demo-eve-long", "role": "client"}
SCRIPT = "### Hook (0:00-0:30)\n" + "If you coach busy parents and want steady bookings, here is the plan for this week. " * 12


def _cut(room):
    e = llm.LLMError("model returned invalid JSON"); e.raw = '{"markdown": "' + "word " * int(room * 0.8); return e


@pytest.fixture
def ai(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True)

    def install(answers):
        it = iter(answers)

        def chat(system, user, json_mode=False, max_tokens=1800, **kw):
            calls.append(max_tokens); a = next(it)
            if isinstance(a, Exception): raise a
            return (a(max_tokens) if callable(a) else a), 0.1
        monkeypatch.setattr(llm, "chat", chat)
    return install, calls


def test_a_cut_off_answer_is_asked_once_more_with_more_room(ai):
    install, calls = ai
    install([_cut(1400), {"markdown": SCRIPT}])
    assert core.ai_json("s", "p") == {"markdown": SCRIPT}
    assert calls == [1400, core.more_room(1400)] and calls[1] > calls[0]


def test_a_second_cut_off_answer_is_not_asked_a_third_time(ai):
    install, calls = ai
    install([_cut(1400), _cut(core.more_room(1400)), {"markdown": SCRIPT}])
    assert core.ai_json("s", "p") is None and len(calls) == 2


@pytest.mark.parametrize("err", [llm.LLMError("HTTP 503"), llm.LLMError("model returned invalid JSON"), ValueError("x")])
def test_other_failures_are_not_retried(ai, err):
    install, calls = ai
    if str(err) == "model returned invalid JSON": err.raw = '{"markdown": 7'   # short and broken: not a cut-off answer
    install([err, {"markdown": SCRIPT}])
    assert core.ai_json("s", "p") is None and len(calls) == 1


def test_a_complete_answer_costs_one_call(ai):
    install, calls = ai
    install([{"markdown": SCRIPT}])
    assert core.ai_json("s", "p", max_tokens=900) == {"markdown": SCRIPT} and calls == [900]


def test_the_retry_never_asks_for_more_than_the_ceiling(ai):
    install, calls = ai
    install([_cut(3000), {"markdown": SCRIPT}])
    core.ai_json("s", "p", max_tokens=3000)
    assert calls == [3000, core.ROOM_MAX]
    assert not core.cut_off(_cut(core.ROOM_MAX), core.ROOM_MAX)


def test_long_pieces_get_more_room_than_short_ones(monkeypatch):
    seen = {}
    monkeypatch.setattr(core, "ai_json", lambda s, p, max_tokens=1400: seen.setdefault("room", max_tokens) and None)
    monkeypatch.setattr(core, "facts", lambda u, r: {"business": "DEMO Coaching", "offer": "DEMO 12-week plan", "niche": "busy parents", "promise": "steady bookings", "price": "500"})
    monkeypatch.setattr(core, "ground", lambda *a, **k: []); monkeypatch.setattr(core, "memory_lines", lambda u: [])
    monkeypatch.setattr(core, "method_context", lambda *a, **k: ([], ""))
    copywriter.write("Write my VSL script", USER); vsl = seen.pop("room")
    copywriter.write("give me 5 hooks", USER); hooks = seen.pop("room")
    assert vsl >= 3000 > hooks == 1400
    monkeypatch.setattr(core, "ai_artifact", lambda *a, **k: seen.update(k, spec=a[1]) or None)
    extras.run("calendar", "give me a 7 day content plan", USER)
    assert seen["max_tokens"] >= 2600 and "exactly 7 rows" in seen["spec"]


@pytest.mark.parametrize("req,want", [("give me a 7 day content plan", "exactly 7 rows"), ("a 30-day content plan", "exactly 30 rows"),
                                      ("content plan for two weeks", "exactly 14 rows"), ("1 week content calendar", "exactly 7 rows"),
                                      ("content calendar please", ""), ("a 90 day content plan", "")])
def test_the_length_the_member_named_is_the_length_written(req, want):
    got = extras.length_asked("calendar", req)
    assert (want in got) if want else got == ""
    assert extras.length_asked("offer", req) == ""
