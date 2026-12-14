"""Replays of the exact live conversations from 14 Dec 2026, through the real chat path (threads -> agent.run_turn -> intent -> tool).
The round before had unit tests that passed while the live site failed, so each test here types what the member typed, word for word,
into a real thread in a member workspace and reads what the member would see."""
import contextlib
import datetime as dt
import json

import pytest

from tests.exec_fakes import OWNER, tenant


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


@pytest.fixture
def chat(monkeypatch):
    """A member workspace (a paying member who owns it) and a function that types one message into a chat and returns the reply row."""
    from operator_ai import agent, db, tenancy, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    t = tenant(practice=False)
    U = dict(OWNER)
    with tenancy.use(t):
        threads.init()

        def say(tid, text):
            threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
            agent.run_turn(tid, mid, U, text)
            r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
            meta = json.loads(r["meta"] or "{}")
            return {"text": r["text"] or "", "meta": meta, "raw": str(r["meta"]), "cards": [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict) and e.get("t") == "card"]}

        say.new = lambda title="chat": threads.create(U, title)
        say.user = U
        yield say


BANNED = ("claude", "gpt", "grok", "anthropic", "openai", "xai", "lesson", "module", "cited", "citation", "sop", "gohighlevel", "highlevel", "ghl", "haynes")
CLINIC = ("physio", "clinic", "injury", "pain_duration", "which area is bothering you")


def banned_in(text):
    import re
    low = str(text).lower()
    return [w for w in BANNED if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low)]


def _goal_checks(chat, r, tid):
    from operator_ai import goal_engine as GE
    assert "Taken on as a goal" in r["text"], r["text"]
    assert "count as success" not in r["text"] and "By when" not in r["text"]
    card = next(c for c in r["cards"] if c["kind"] == "goal_engine")
    assert card["href"] == "#/goal-engine" and card["id"].startswith("ge_")
    assert card["intake"]["success_criteria"] == ["5 new clients"]                       # the member's own number, nothing invented
    when = dt.datetime.fromtimestamp(float(card["deadline"]), dt.timezone.utc)
    assert (when.year, when.month, when.day) == (2027, 1, 31)                          # the member's own date
    goals = GE.list_goals(chat.user)
    assert [g["id"] for g in goals] == [card["id"]]                                    # exactly one goal exists
    v = GE.view(chat.user, card["id"])                                                # what "Open in Goals" loads
    blob = (r["raw"] + json.dumps(v, default=str)).lower()
    assert "[object object]" not in blob and "undefined" not in blob
    assert not [w for w in CLINIC if w in blob], [w for w in CLINIC if w in blob]      # a non-clinic business never gets clinic fields
    assert not banned_in(r["text"])
    assert str((v["intake"].get("business_context") or {}).get("thread")) == str(tid)  # the goal belongs to the chat that made it
    return card


def test_bug1_goal_is_created_after_the_first_answer(chat):
    """Live: 'Can you get me more clients?' -> deadline question -> 'By 31 January 2027, 5 new clients.' -> asked for the number AGAIN."""
    tid = chat.new()
    r = chat(tid, "Can you get me more clients?")
    assert "By when" in r["text"] and not r["cards"]
    r = chat(tid, "By 31 January 2027, 5 new clients.")
    card = _goal_checks(chat, r, tid)
    # the member's third live message, sent after the goal exists, shows the same goal and never starts another or another builder
    r = chat(tid, "5 new clients in total by 31 January 2027.")
    assert "already recorded" in r["text"] and [c["id"] for c in r["cards"] if c["kind"] == "goal_engine"] == [card["id"]]
    from operator_ai import goal_engine as GE
    assert len(GE.list_goals(chat.user)) == 1


def test_bug1_goal_is_created_from_the_second_live_wording(chat):
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "5 new clients in total by 31 January 2027.")
    _goal_checks(chat, r, tid)


def test_bug1_two_separate_answers_also_create_the_goal_and_nothing_is_invented(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "By 31 January 2027")
    assert "count as success" in r["text"] and not GE.list_goals(chat.user)             # no number yet: asked, not invented
    r = chat(tid, "5 new clients")
    _goal_checks(chat, r, tid)


def test_bug1_an_unrelated_number_is_never_taken_as_the_target(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "By 31 January 2027")
    assert not GE.list_goals(chat.user)
    other = chat.new("another chat")                                                   # the pending question stays in its own chat
    r = chat(other, "5 new clients")
    assert "Taken on as a goal" not in r["text"] and not GE.list_goals(chat.user)


def test_checklist_a_advice_question_gets_an_answer_and_no_goal(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    r = chat(tid, "What should I change first this week?")
    assert r["text"].strip() and not [c for c in r["cards"] if c["kind"] in ("goal_engine", "goal")]
    assert "By when" not in r["text"] and not GE.list_goals(chat.user)
