"""A2: a reply guard that crashes is logged, recorded and fails safe. It never passes silently."""
import json

import pytest

from operator_ai import agent, db
from tests.audit596_kit import lazy, model_off

ge = lazy("guard_events")
MEMBER = {"role": "student", "username": "student"}


@pytest.fixture
def reply(monkeypatch):
    """Finish one reply holding `text`, the way run_turn does, and return (turn, its rows)."""
    model_off(monkeypatch)
    made = []

    def run(text, ask="how is it going?", **attrs):
        t = agent.Turn(701, -70100 - len(made), MEMBER); made.append(t)
        monkeypatch.setattr(t, "persist", lambda *a: None)
        t.user_text = ask; t.text = text
        for k, v in attrs.items(): setattr(t, k, v)
        with ge.turn(701, t.mid) as box:
            t.finish(); rows = list(box["rows"])
        return t, [dict(zip(("ts", "tenant", "thread", "message", "guard", "action", "reason", "error", "sha"), r)) for r in rows]
    yield run
    for t in made: agent._BUS.pop(t.bk, None)


def boom(*a, **k): raise RuntimeError("private detail 4471")


def test_a_crashed_guard_is_logged_recorded_and_never_silent(reply, monkeypatch, capsys):
    from operator_ai import action_claims
    monkeypatch.setattr(action_claims, "scrub", boom)
    t, rows = reply("Your plan is below.\n\nI've sent the email to all 40 leads. Keep the subject line short.", "send the email")
    out, err = capsys.readouterr()
    assert "sent the email to all" not in t.text and "Keep the subject line short" in t.text and "couldn't confirm" in t.text
    assert [(r["guard"], r["action"], r["error"]) for r in rows if r["action"] == "error"] == [("action_claims", "error", "RuntimeError")]
    assert "Traceback" in err and "boom" in err
    lines = [json.loads(x) for x in out.splitlines() if x.startswith('{"event":"guard"')]
    assert any(x["guard"] == "action_claims" and x["action"] == "error" for x in lines)
    assert "4471" not in out and "4471" not in json.dumps(rows)


def test_a_crashed_figure_check_drops_the_figures(reply, monkeypatch):
    from operator_ai import told_numbers
    monkeypatch.setattr(told_numbers, "fix", boom)
    t, rows = reply("Lead with the price. Your close rate is 41%. Ask for the call at the end.")
    assert "41" not in t.text and "Lead with the price" in t.text and "couldn't check some of the figures" in t.text
    assert ("told_numbers", "error") in {(r["guard"], r["action"]) for r in rows}


def test_a_crashed_final_check_never_shows_the_draft_or_kills_the_turn(reply, monkeypatch):
    t0 = agent.turn_evidence.Evidence
    monkeypatch.setattr(t0, "check", boom)
    t, rows = reply("I've booked the call. Your revenue was $9,000.")
    assert t.done and "booked the call" not in t.text and "9,000" not in t.text and t.text.strip()
    assert "grounding" in {r["guard"] for r in rows if r["action"] == "error"}


@pytest.mark.parametrize("module,name", [("claims_ready", "scrub"), ("turn_honesty", "unaddressed"), ("reply_fixes", "finish"), ("member_facts", "guard_reply"),
                                         ("ads_thread", "price_guard"), ("meaning_guard", "honour"), ("reply_lang", "apply"), ("reply_tidy", "tidy")])
def test_every_guard_that_breaks_says_so(reply, monkeypatch, module, name):
    monkeypatch.setattr(__import__("operator_ai." + module, fromlist=["x"]), name, boom)
    t, rows = reply("Lead with one clear promise, then ask for the call.")
    assert t.done and "one clear promise" in t.text
    assert [r for r in rows if r["action"] == "error" and r["error"] == "RuntimeError"], rows


def test_a_rewrite_is_counted_and_a_clean_reply_leaves_no_row(reply):
    t, rows = reply("I've sent the email to your list.", "send the email to my list")
    assert "I've sent" not in t.text and ("action_claims", "rewritten") in {(r["guard"], r["action"]) for r in rows}
    t, rows = reply("Lead with one clear promise, then ask for the call.")
    assert rows == []


def test_a_failed_write_never_breaks_a_reply(reply, monkeypatch, capsys):
    from operator_ai import action_claims
    monkeypatch.setattr(action_claims, "scrub", boom)
    monkeypatch.setattr(db, "conn", boom)
    t, _ = reply("Lead with one clear promise.")
    assert t.done and "one clear promise" in t.text
    assert "guard_events_unwritten" in capsys.readouterr().out
