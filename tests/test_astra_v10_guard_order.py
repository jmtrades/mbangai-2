import pytest

from operator_ai import guard_events as events


@pytest.mark.parametrize("action", ["rewritten", "error", "blocked", "pass"])
def test_summary_visible_before_exit(action, monkeypatch):
    written = []
    monkeypatch.setattr(events, "_write", lambda rows: written.extend((r[4],r[5]) for r in rows))
    with events.turn(11,22):
        events.record("DEMO", action)
        events.flush(final=True)
        assert written == [("demo",action),("reply",action)]
        events.flush(final=True)
    assert written.count(("reply",action)) == 1
