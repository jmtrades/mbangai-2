"""P1.7: on the real instance no channel claims success on a mock. /api/channels/status shows "live" or "not_connected"
(with reasons), and approving a reply while the channel is not connected says "Not sent", never "Delivered". The pitch demo keeps
its labelled MOCK wording (tests/test_parity_v3.py, test_parity_v4.py). Offline: no provider is contacted."""
from operator_ai import channels, live_ops
from tests.test_parity_v3 import client, _no_ai


def test_status_on_the_real_instance_never_says_mock(monkeypatch):
    _no_ai(monkeypatch); monkeypatch.setattr(live_ops, "real", lambda: True)
    st = client("owner").get("/api/channels/status").json()
    for c in ("telegram", "slack", "email", "sms"):
        assert st[c]["transport"] == "not_connected" and st[c]["reasons"], (c, st[c])
    assert st["phone"]["transport"] == "not_connected" and st["voice"]["provider"] == "not_connected"
    assert "mock" not in str(st).lower()


def test_approved_reply_on_a_disconnected_channel_says_not_sent(monkeypatch):
    monkeypatch.setattr(live_ops, "real", lambda: True)
    msg = channels.deliver_mock({"id": 1, "agent": "slack", "body": "hi", "meta": {}})
    assert msg.startswith("Not sent: Slack is not connected") and "Delivered" not in msg and "MOCK" not in msg


def test_demo_keeps_its_labelled_mock_wording(monkeypatch):
    monkeypatch.setattr(live_ops, "real", lambda: False)
    assert "MOCK Telegram" in channels.deliver_mock({"id": 2, "agent": "telegram", "body": "hi", "meta": {}})
