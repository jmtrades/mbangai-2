"""Notifications: Slack/Telegram/WhatsApp shapes, ok:false mapping, token never in the call log, gated, chat routing."""
import json, pytest
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

def _go(conn, net_setup, text="3 new leads today", user=OWNER, **p):
    t = tenant("notify", conn, live=True)
    with tenancy.use(t):
        a = hub.propose("notify", "send", {"text": text, **p}, user); assert a["status"] == "awaiting"
        return hub.decide(a["id"], "approved", OWNER)

def test_slack_shape(net):
    net.on("POST", "chat.postMessage", {"ok": True, "ts": "1.2"})
    d = _go({"channel": "slack", "token": "xoxb-secret", "target": "C123"}, None)
    c = net.calls[0]; assert d["result"] == {"channel": "slack", "ts": "1.2"} and c["headers"]["Authorization"] == "Bearer xoxb-secret"
    assert c["json"]["channel"] == "C123" and c["json"]["text"].startswith("3 new leads today") and "AI assistant" in c["json"]["text"]
    assert "xoxb-secret" not in json.dumps(d)

def test_slack_ok_false_maps(net):
    net.on("POST", "chat.postMessage", {"ok": False, "error": "not_in_channel"})
    d = _go({"channel": "slack", "token": "xoxb-s", "target": "C1"}, None)
    assert d["status"] == "failed" and d["error"]["kind"] == "permission" and "/invite" in d["error"]["fix"]

def test_telegram_token_redacted_in_call_log(net):
    net.on("POST", "/sendMessage", {"ok": True, "result": {"message_id": 77}})
    d = _go({"channel": "telegram", "token": "123:ABCsecret", "target": "42"}, None)
    assert d["result"]["message_id"] == 77 and net.calls[0]["url"] == "https://api.telegram.org/bot123:ABCsecret/sendMessage" and net.calls[0]["json"]["chat_id"] == "42"
    assert "ABCsecret" not in json.dumps(d) and "ABCsecret" not in json.dumps(hub.public(d["id"]) if hasattr(hub, "public") else d)

def test_whatsapp_shape_and_window(net):
    net.on("POST", "/PN1/messages", {"messages": [{"id": "wamid.1"}]}, Resp(400, {"error": {"message": "(#131047) Re-engagement message", "code": 131047}}))
    conn = {"channel": "whatsapp", "token": "EAAsecret", "target": "+44 7700 900123", "phone_number_id": "PN1"}
    d = _go(conn, None); assert d["result"]["message_id"] == "wamid.1" and net.calls[0]["json"]["to"] == "447700900123" and net.calls[0]["json"]["type"] == "text"
    e = _go(conn, None, text="second one"); assert e["status"] == "failed" and e["error"]["kind"] == "window"

def test_channel_mismatch_and_coach(net):
    d = _go({"channel": "slack", "token": "x", "target": "C1"}, None, channel="telegram")
    assert d["status"] == "failed" and "connected notification channel is Slack" in d["error"]["message"] and not net.calls
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("notify", "send", {"text": "hi"}, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("notify me on slack: 3 new leads booked today") == "notify_send"
    assert tool("send a telegram message saying the launch is live") == "notify_send"
    assert tool("every monday send me my numbers on slack") == "schedule"
    assert tool("connect slack") == "ex_connect"
    t = tenant()
    with tenancy.use(t):
        tn = T("notify me on slack: 3 new leads booked today"); X.TOOLS["notify_send"](tn, 1, {}, OWNER)
        a = tn.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting" and a["payload"] == {"text": "3 new leads booked today", "channel": "slack"}
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "done"
    assert net.calls == []
