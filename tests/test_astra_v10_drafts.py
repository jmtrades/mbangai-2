from types import SimpleNamespace

import pytest

from operator_ai import agent, agent_exec, agent_schedules, db, notifications, turn_honesty

OWNER = {"username": "owner", "role": "owner"}


def stand_in(ask):
    lines = []
    return SimpleNamespace(user_text=ask, raw_text=ask, tid=1, lines=lines, say=lines.append,
                           step=lambda *a, **kw: None, emit=lambda *a: None)


@pytest.mark.parametrize("ask, body", [
    ("Send a follow-up SMS to my demo lead John on 07700 900123 saying I'll call tomorrow", "I'll call tomorrow"),
    ("Text 07700 900123 that I'm running 10 minutes late", "I'm running 10 minutes late"),
])
def test_sms(ask, body, monkeypatch):
    from operator_ai.areas import sms_send
    agent_exec._load_area_chat()
    sent = []
    monkeypatch.setattr(sms_send, "contacts_named", lambda name: [])
    monkeypatch.setattr(sms_send.settings, "get", lambda key, default=None: default)
    monkeypatch.setattr(db, "enqueue", lambda *a, **k: sent.append((a, k)) or 1)
    monkeypatch.setattr(db, "q", lambda *a, **k: {"status": "pending"})
    monkeypatch.setattr(agent_exec, "connect_card", lambda *a, **kw: None)
    turn = stand_in(ask)
    assert agent._executor_routed(ask, None, OWNER)
    agent_exec.TOOLS["sms_draft"](turn, "draft", {}, OWNER)
    assert len(sent) == 1 and sent[0][0][4] == "+447700900123"
    assert body in sent[0][0][6] and sent[0][1]["meta"]["sms_consent"] is False
    assert "approval queue" in turn.lines[-1]


def test_email(monkeypatch):
    agent_exec._load_area_chat()
    turn = stand_in("Email john@example.invalid and ask if Thursday 2pm still works")
    proposals = []
    monkeypatch.setattr(agent_exec, "propose_and_report", lambda *a: proposals.append(a[5]) or {"status": "awaiting"})
    agent_exec.TOOLS["email_send"](turn, "draft", {}, OWNER)
    assert proposals[0]["to"] == ["john@example.invalid"]
    assert "Thursday 2pm" in proposals[0]["body"]
    assert "A quick note" not in proposals[0]["subject"]


def test_multiple(monkeypatch):
    turn = stand_in("Book a call on my calendar and send a follow-up SMS to 07700 900123")
    monkeypatch.setattr(turn_honesty, "_state", lambda *a: "disconnected")
    assert turn_honesty.answer_actions(turn, OWNER, turn.user_text)
    assert "calendar" in turn.lines[0].lower() and "text message" in turn.lines[0].lower()


@pytest.mark.parametrize("status", ["done", "error", "stopped"])
def test_schedule(status, monkeypatch, tmp_path):
    monkeypatch.setattr(agent_schedules, "_file", lambda user: tmp_path / "schedule.json")
    monkeypatch.setattr(agent, "get_thread", lambda *a: {})
    monkeypatch.setattr(agent, "post", lambda *a: 22)
    monkeypatch.setattr(db, "x", lambda *a: None)
    monkeypatch.setattr(db, "q", lambda *a, **kw: {"meta": '{"status":"running"}'})
    notes = []
    monkeypatch.setattr(notifications, "add", lambda *a, **kw: notes.append(a))
    agent_schedules._save("owner", [dict(id=1, kind="reminder", prompt="DEMO task", thread_id=11, title="DEMO", freq="once")])
    agent_schedules.run(OWNER, 1)
    assert not notes
    for _ in range(2):
        agent_schedules.completed("owner", 11, 22, status)
    assert len(notes) == int(status == "done")
