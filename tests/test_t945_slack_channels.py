"""t945 (c): Slack channel tools. Creating a channel in the member's own workspace is internal setup (no tap); it needs new Slack
permissions, which are asked for only when OPERATOR_SLACK_CHANNEL_SCOPES=1 (Slack refuses the whole install for a scope the app lacks).
Members who connected earlier see Reconnect for the channel tools while their alerts keep working.
CONTROLLED: Slack is a fake (tests/exec_fakes.FakeNet); not proven against a real workspace."""
import pytest
from operator_ai import tenancy, connections, exec_hub as hub, oauth_connect as oc
from operator_ai.areas import notify
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

pytestmark = pytest.mark.setup_runs_now
OLD = ["chat:write", "incoming-webhook"]


def _sl(): return tenant("notify", {"channel": "slack", "token": "xoxb-secret", "target": "C1"}, live=True, area="notify")


def test_scopes_only_asked_when_switched_on(monkeypatch):
    monkeypatch.delenv("OPERATOR_SLACK_CHANNEL_SCOPES", raising=False)
    assert oc.requested_scopes("notify") == OLD
    monkeypatch.setenv("OPERATOR_SLACK_CHANNEL_SCOPES", "1")
    assert oc.requested_scopes("notify") == OLD + ["channels:read", "channels:manage", "groups:write"]


def test_create_runs_now_when_granted(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_SLACK_CHANNEL_SCOPES", "1")
    net.on("POST", "slack.com/api/conversations.create", {"ok": True, "channel": {"id": "C9", "name": "client-wins", "is_private": False}})
    net.on("GET", "slack.com/api/conversations.info", {"ok": True, "channel": {"id": "C9", "name": "client-wins"}})   # Phase H: the channel is read back
    with tenancy.use(_sl()):
        connections.set_identity("notify", "slack", "Team/T1", True, oc.requested_scopes("notify"), oc.requested_scopes("notify"))
        a = hub.propose("notify", "create_channel", {"name": "#Client Wins"}, OWNER)
    assert hub.effective_gate("notify", "create_channel") is None
    assert a["status"] == "done" and a["result"] == {"id": "C9", "name": "client-wins", "private": False, "confirmed": True}
    assert [(c["method"], c["url"].rsplit("/", 1)[-1]) for c in net.calls] == [("POST", "conversations.create"), ("GET", "conversations.info")] and net.calls[1]["params"] == {"channel": "C9"}
    assert net.calls[0]["json"] == {"name": "client-wins", "is_private": False} and "xoxb-secret" not in str(a)


def test_old_grant_reconnect_for_channels_but_alerts_keep_working(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_SLACK_CHANNEL_SCOPES", "1")
    with tenancy.use(_sl()):
        connections.set_identity("notify", "slack", "Team/T1", True, OLD, OLD)
        a = hub.propose("notify", "create_channel", {"name": "wins"}, OWNER)
        assert hub.missing_scopes("notify", "send") == []
        st = hub.area_status("notify")
    assert a["status"] == "failed" and a["error"]["kind"] == "reconnect" and not net.calls
    assert st["reconnect"] and "channels:manage" in st["reconnect"]["text"]


def test_unavailable_until_switched_on(net, monkeypatch):
    monkeypatch.delenv("OPERATOR_SLACK_CHANNEL_SCOPES", raising=False)
    with tenancy.use(_sl()):
        connections.set_identity("notify", "slack", "Team/T1", True, OLD, OLD)
        a = hub.propose("notify", "create_channel", {"name": "wins"}, OWNER)
        st = hub.area_status("notify")
    assert a["status"] == "failed" and a["error"]["kind"] == "unavailable" and not net.calls
    assert not st["reconnect"]   # nothing to reconnect for while the server doesn't ask


def test_list_and_name_taken(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_SLACK_CHANNEL_SCOPES", "1")
    net.on("GET", "conversations.list", {"ok": True, "channels": [{"id": "C1", "name": "general", "num_members": 4, "is_member": True}]})
    net.on("POST", "conversations.create", {"ok": False, "error": "name_taken"})
    with tenancy.use(_sl()):
        connections.set_identity("notify", "slack", "Team/T1", True, oc.requested_scopes("notify"), oc.requested_scopes("notify"))
        l = hub.propose("notify", "list_channels", {}, OWNER)
        c = hub.propose("notify", "create_channel", {"name": "general"}, OWNER)
    assert l["status"] == "done" and l["result"]["channels"] == [{"id": "C1", "name": "general", "members": 4, "bot_in": True}]
    assert c["status"] == "failed" and "already has a channel" in c["error"]["message"]


def test_telegram_connection_is_not_slack(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_SLACK_CHANNEL_SCOPES", "1")
    with tenancy.use(tenant("notify", {"channel": "telegram", "token": "t", "target": "1"}, live=True, area="notify")):
        a = hub.propose("notify", "create_channel", {"name": "wins"}, OWNER)
    assert a["status"] == "failed" and "not Slack" in a["error"]["message"] and not net.calls


@pytest.mark.parametrize("text,tool", [("create a Slack channel called client-wins", "slack_channel"),
                                       ("Make a new private Slack channel named launch team", "slack_channel"),
                                       ("show my slack channels", "slack_channels"),
                                       ("notify me on Slack: 3 new leads", "notify_send")])
def test_chat_routes(text, tool):
    from operator_ai import agent_plus as AP
    r = AP.fast_plan(text, 1, OWNER)
    assert r and r[0]["calls"][0]["tool"] == tool, (text, r)
    assert notify.channel_name("  #Client Wins 2026! ") == "client-wins-2026"
