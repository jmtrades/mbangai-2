"""Close area: lead create and activity logging are write-gated; email/SMS are send-gated with status outbox; ids validated."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("close", {"token": "cl_secret"}, live=True, area="close")


def test_create_lead_waits_then_posts(net):
    net.on("POST", "api.close.com/api/v1/lead/", {"id": "lead_abc123", "contacts": [{"id": "cont_abc123"}]})
    net.on("GET", "api.close.com/api/v1/lead/lead_abc123/", {"id": "lead_abc123", "name": "Sam's Bakery"})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("close", "create_lead", {"name": "Sam's Bakery", "contact": {"name": "Sam", "email": "sam@example.com", "phone": "+15551234567"}}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"lead_id": "lead_abc123", "contact_ids": ["cont_abc123"], "confirmed": True, "link": "https://app.close.com/lead/lead_abc123/"}
    assert d["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.close.com/api/v1/lead/"), ("GET", "https://api.close.com/api/v1/lead/lead_abc123/")]
    c = net.calls[0]
    assert c["url"] == "https://api.close.com/api/v1/lead/" and c["headers"]["Authorization"] == "Bearer cl_secret"
    assert c["json"] == {"name": "Sam's Bakery", "contacts": [{"name": "Sam", "emails": [{"email": "sam@example.com", "type": "office"}], "phones": [{"phone": "+15551234567", "type": "office"}]}]}
    assert "cl_secret" not in json.dumps(d)


def test_email_sms_are_send_gated_opportunity_in_cents(net):
    net.on("POST", "/api/v1/activity/email/", {"id": "acti_e1", "status": "outbox"})
    net.on("POST", "/api/v1/activity/sms/", {"id": "acti_s1", "status": "outbox"})
    net.on("POST", "/api/v1/opportunity/", {"id": "oppo_1abcdef"})
    net.on("GET", "/api/v1/activity/email/acti_e1/", {"id": "acti_e1", "lead_id": "lead_abc123", "status": "outbox"})   # Phase H: read back before "done"
    net.on("GET", "/api/v1/activity/sms/acti_s1/", {"id": "acti_s1", "lead_id": "lead_abc123", "status": "outbox"})
    net.on("GET", "/api/v1/opportunity/oppo_1abcdef/", {"id": "oppo_1abcdef", "lead_id": "lead_abc123"})
    with tenancy.use(_t()):
        e = hub.propose("close", "send_email", {"lead_id": "lead_abc123", "to": ["sam@example.com"], "subject": "Hi", "body": "Following up"}, OWNER)
        assert e["status"] == "awaiting"
        ed = hub.decide(e["id"], "approved", OWNER)
        sd = hub.decide(hub.propose("close", "send_sms", {"lead_id": "lead_abc123", "to": "+15551234567", "from_number": "+15557654321", "text": "Hi Sam"}, OWNER)["id"], "approved", OWNER)
        bad = hub.decide(hub.propose("close", "send_sms", {"lead_id": "lead_abc123", "to": "555", "from_number": "+15557654321", "text": "x"}, OWNER)["id"], "approved", OWNER)
        od = hub.decide(hub.propose("close", "create_opportunity", {"lead_id": "lead_abc123", "value": 1500.5, "confidence": 70}, OWNER)["id"], "approved", OWNER)
        badid = hub.decide(hub.propose("close", "update_lead", {"lead_id": "../x", "name": "n"}, OWNER)["id"], "approved", OWNER)
    assert ed["status"] == "done" and sd["status"] == "done" and bad["status"] == "failed" and badid["status"] == "failed"
    em = [x for x in net.calls if x["url"].endswith("/activity/email/")][0]["json"]; assert em["status"] == "outbox" and em["to"] == ["sam@example.com"]
    sm = [x for x in net.calls if x["url"].endswith("/activity/sms/")][0]["json"]; assert sm == {"lead_id": "lead_abc123", "remote_phone": "+15551234567", "local_phone": "+15557654321", "text": "Hi Sam", "status": "outbox"}
    op = [x for x in net.calls if x["url"].endswith("/opportunity/")][0]["json"]; assert op["value"] == 150050 and op["confidence"] == 70
    assert od["result"]["opportunity_id"] == "oppo_1abcdef"
    assert ed["result"]["confirmed"] is True and sd["result"]["confirmed"] is True and od["status"] == "done" and od["result"]["confirmed"] is True
    assert all(r["result"]["link"] == "https://app.close.com/lead/lead_abc123/" for r in (ed, sd, od))
    assert [(x["method"], x["url"].split("/api/v1")[1]) for x in net.calls] == [("POST", "/activity/email/"), ("GET", "/activity/email/acti_e1/"), ("POST", "/activity/sms/"),
        ("GET", "/activity/sms/acti_s1/"), ("POST", "/opportunity/"), ("GET", "/opportunity/oppo_1abcdef/")]   # each send goes out once, followed by one read


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("close", "send_email", {"lead_id": "lead_abc123", "to": ["a@example.com"], "subject": "s", "body": "b"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
