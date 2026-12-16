"""Microsoft 365 areas: exact Graph calls for one send and one write per area, gates hold until approved, no token in results."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(area): return tenant(area, {"token": "ms_secret"}, live=True, area=area)


def test_mail_send_waits_for_approval_then_posts_sendmail(net):
    net.on("POST", "graph.microsoft.com/v1.0/me/sendMail", {})
    with tenancy.use(_t("microsoft_mail")):
        a = hub.propose("microsoft_mail", "send", {"to": ["sam@example.com"], "subject": "Hello", "body": "Hi Sam"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done", d
    call = [x for x in net.calls if x["url"].endswith("/me/sendMail")][0]
    assert call["method"] == "POST" and call["headers"]["Authorization"] == "Bearer ms_secret"
    assert call["json"] == {"message": {"subject": "Hello", "body": {"contentType": "Text", "content": "Hi Sam"},
                                        "toRecipients": [{"emailAddress": {"address": "sam@example.com"}}]}, "saveToSentItems": True}
    assert "ms_secret" not in json.dumps(d)


def test_calendar_event_with_teams_link(net):
    net.on("GET", "graph.microsoft.com/v1.0/me/events/E1", {"id": "E1", "webLink": "https://outlook/e1"})   # Phase H: read back before "done"
    net.on("POST", "graph.microsoft.com/v1.0/me/events", {"id": "E1", "webLink": "https://outlook/e1", "onlineMeeting": {"joinUrl": "https://teams/j1"}})
    with tenancy.use(_t("microsoft_calendar")):
        a = hub.propose("microsoft_calendar", "create_event", {"subject": "Strategy call", "start": "2026-11-20T10:00:00", "end": "2026-11-20T10:30:00",
                                                                "time_zone": "Europe/London", "attendees": ["sam@example.com"], "teams": True}, OWNER)
        assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["teams_link"] == "https://teams/j1"
    assert d["result"]["confirmed"] is True and d["result"]["event_id"] == "E1" and d["result"]["link"] == "https://outlook/e1"
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://graph.microsoft.com/v1.0/me/events"), ("GET", "https://graph.microsoft.com/v1.0/me/events/E1")]
    body = [x for x in net.calls if x["url"].endswith("/me/events")][0]["json"]
    assert body["isOnlineMeeting"] is True and body["onlineMeetingProvider"] == "teamsForBusiness"
    assert body["start"] == {"dateTime": "2026-11-20T10:00:00", "timeZone": "Europe/London"}
    assert body["attendees"] == [{"emailAddress": {"address": "sam@example.com"}, "type": "required"}]


def test_files_upload_is_a_write_gate_and_refuses_path_escape(net):
    net.on("GET", "graph.microsoft.com/v1.0/me/drive/items/F1", {"id": "F1", "webUrl": "https://onedrive/f1"})   # Phase H: read back before "done"
    net.on("PUT", "graph.microsoft.com/v1.0/me/drive/root:", {"id": "F1", "name": "plan.txt", "webUrl": "https://onedrive/f1"})
    with tenancy.use(_t("microsoft_files")):
        a = hub.propose("microsoft_files", "upload", {"path": "MBang/plan.txt", "content": "week 1"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
        bad = hub.decide(hub.propose("microsoft_files", "upload", {"path": "../x.txt", "content": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["item_id"] == "F1" and d["result"]["confirmed"] is True and d["result"]["link"] == "https://onedrive/f1"
    assert [(x["method"], x["url"]) for x in net.calls][1:] == [("GET", "https://graph.microsoft.com/v1.0/me/drive/items/F1")]
    up = [x for x in net.calls if x["method"] == "PUT"][0]
    assert up["url"] == "https://graph.microsoft.com/v1.0/me/drive/root:/MBang/plan.txt:/content" and up["headers"]["Content-Type"] == "text/plain"
    assert bad["status"] == "failed" and len([x for x in net.calls if x["method"] == "PUT"]) == 1


def test_teams_channel_post(net):
    net.on("POST", "/channels/C1/messages", {"id": "M1"})
    with tenancy.use(_t("microsoft_teams")):
        d = hub.decide(hub.propose("microsoft_teams", "post_channel", {"team_id": "T1", "channel_id": "C1", "text": "Launch is live"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done"
    c = [x for x in net.calls if x["url"].endswith("/teams/T1/channels/C1/messages")][0]
    assert c["json"] == {"body": {"contentType": "text", "content": "Launch is live"}}


def test_practice_never_calls_graph(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("microsoft_mail", "send", {"to": "sam@example.com", "subject": "S", "body": "B"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
