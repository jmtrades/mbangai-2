import time

from operator_ai import agent, guard_events


def test_no_evidence_no_summary(monkeypatch):
    turn = agent.Turn.__new__(agent.Turn)
    turn.__dict__.update(text="", events=[], deliverables=[], user={"username": "DEMO"},
                         user_text="Build a page", t0=time.time(), done=False)
    turn.say = lambda s, pace=True: setattr(turn, "text", s)
    turn.emit = lambda event, save=True: turn.events.append(event) or event
    turn.persist = lambda status: None
    turn.wake = lambda: None
    turn._prior = lambda: []
    agent._question(turn, "What do you sell?", ["Books", "Mugs"])
    writes = []
    monkeypatch.setattr(guard_events, "_write", lambda rows: writes.extend(r[4] for r in rows))
    with guard_events.turn(11, 22):
        guard_events.record("DEMO", "pass")
        turn.finish()
        assert turn.done and writes == ["demo"]
