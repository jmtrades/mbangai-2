from operator_ai import agent, guard_events, turn_honesty
from tests.opus_v8_kit import model_off


def test_review_payload():
    payload = "Book a DEMO call. We run Facebook ads."
    assert not turn_honesty.requested_actions("Review my page: " + payload)
    assert not turn_honesty.requested_actions("Summarise this brief:\n" + payload)
    actions = turn_honesty.requested_actions("Book a call and text 07700 900123 saying DEMO")
    assert {a[0] for a in actions} == {"booking", "sms"}


def test_scoped_checks_do_not_count_a_reply(monkeypatch):
    model_off(monkeypatch)
    t = agent.Turn(11, -22, {"role": "student", "username": "DEMO"})
    monkeypatch.setattr(t, "persist", lambda *a: None)
    monkeypatch.setattr(guard_events, "_write", lambda rows: None)
    t.user_text = "What next?"
    t.text = "Check the numbers first."
    try:
        with guard_events.turn(t.tid, t.mid) as box:
            t.finish()
            assert not any(r[4] == guard_events.TURN for r in box["rows"])
    finally:
        agent._BUS.pop(t.bk, None)
