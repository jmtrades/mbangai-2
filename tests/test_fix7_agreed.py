"""fix7: 'remind me ... what we agreed I'd do this week' with nothing on file got an invented week plan from the model.
Commitments are now read from what the member locked in; none on file says so."""
import datetime as dt
from operator_ai import agent, db

Q = "New session. Remind me what my offer and price are, who my ideal client is, and what we agreed I'd do this week."

def _rows(monkeypatch, rows):
    monkeypatch.setattr(db, "q", lambda sql, args=(), **k: rows if "commitment:" in sql else [])
    from operator_ai.roles import core
    monkeypatch.setattr(core, "facts", lambda u, r="": {"offer": "DEMO Keys After Work", "price": "£397", "avatar": "busy adults 35-60", "niche": "x"})

def test_nothing_on_file_never_invented(monkeypatch):
    _rows(monkeypatch, [])
    a = agent.agreed_answer("m", Q)
    assert "DEMO Keys After Work" in a and "£397" in a and "busy adults 35-60" in a
    assert "haven't locked in any commitments" in a and "post 3 pieces" not in a

def test_this_weeks_commitments_listed(monkeypatch):
    y, w, _ = dt.date.today().isocalendar()
    _rows(monkeypatch, [{"text": f"Commitments for week {w}: post 3 times; call 5 leads", "key": f"commitment:{y}-W{w:02d}"}])
    a = agent.agreed_answer("m", "what did I commit to this week?")
    assert "- [ ] Post 3 times" in a and "- [ ] Call 5 leads" in a

def test_last_week_only(monkeypatch):
    _rows(monkeypatch, [{"text": "Commitments for week 1: send 20 DMs", "key": "commitment:2000-W01"}])
    a = agent.agreed_answer("m", "what were my commitments again?")
    assert "Nothing's locked in" in a and "send 20 DMs" in a

def test_unrelated_question_untouched():
    assert agent.agreed_answer("m", "what's my offer?") is None
