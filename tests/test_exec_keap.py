"""Keap area: contact upsert matched on email (write gate); tagging is send-gated; orders/appointments validated."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("keap", {"token": "kp_secret"}, live=True, area="keap")


def test_create_contact_waits_then_puts(net):
    net.on("PUT", "api.infusionsoft.com/crm/rest/v1/contacts", {"id": 88})
    net.on("GET", "api.infusionsoft.com/crm/rest/v1/contacts/88", {"id": 88, "given_name": "Sam"})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("keap", "upsert_contact", {"email": "sam@example.com", "given_name": "Sam", "phone": "+15551234567"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"contact_id": 88, "confirmed": True}
    assert d["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("PUT", "https://api.infusionsoft.com/crm/rest/v1/contacts"), ("GET", "https://api.infusionsoft.com/crm/rest/v1/contacts/88")]
    c = net.calls[0]
    assert c["url"] == "https://api.infusionsoft.com/crm/rest/v1/contacts" and c["headers"]["Authorization"] == "Bearer kp_secret"
    assert c["json"] == {"email_addresses": [{"email": "sam@example.com", "field": "EMAIL1"}], "duplicate_option": "Email", "given_name": "Sam",
                         "phone_numbers": [{"number": "+15551234567", "field": "PHONE1"}]}
    assert "opt_in_reason" not in c["json"] and "kp_secret" not in json.dumps(d)


def test_tag_is_send_gated_and_order_appointment_validation(net):
    net.on("POST", "/tags/12/contacts", {})
    net.on("POST", "/orders", {"id": 3})
    net.on("POST", "/appointments", {"id": 4})
    net.on("GET", "/contacts/88/tags", {"tags": [{"tag": {"id": 12, "name": "Lead"}}]})   # Phase H: read back before "done"
    net.on("GET", "/orders/3", {"id": 3}); net.on("GET", "/appointments/4", {"id": 4})
    with tenancy.use(_t()):
        t = hub.propose("keap", "apply_tag", {"tag_id": "12", "contact_ids": [88]}, OWNER); assert t["status"] == "awaiting"
        td = hub.decide(t["id"], "approved", OWNER)
        od = hub.decide(hub.propose("keap", "create_order", {"contact_id": "88", "order_date": "2026-11-10T12:00:00Z", "items": [{"product_id": 5, "quantity": 2}]}, OWNER)["id"], "approved", OWNER)
        bad_date = hub.decide(hub.propose("keap", "create_appointment", {"contact_id": "88", "title": "Call", "start": "tomorrow", "end": "later"}, OWNER)["id"], "approved", OWNER)
        ap = hub.decide(hub.propose("keap", "create_appointment", {"contact_id": "88", "title": "Call", "start": "2026-11-20T15:00:00Z", "end": "2026-11-20T15:30:00Z"}, OWNER)["id"], "approved", OWNER)
    assert td["status"] == "done" and net.calls[0]["json"] == {"ids": [88]}
    assert od["result"]["order_id"] == 3 and bad_date["status"] == "failed" and ap["result"]["appointment_id"] == 4
    assert [x for x in net.calls if x["url"].endswith("/orders")][0]["json"]["order_items"] == [{"product_id": 5, "quantity": 2}]
    assert td["result"] == {"tagged": 1, "confirmed": True} and od["status"] == "done" and od["result"]["confirmed"] is True and ap["status"] == "done" and ap["result"]["confirmed"] is True
    assert [(x["method"], x["url"].split("/rest/v1")[1]) for x in net.calls] == [("POST", "/tags/12/contacts"), ("GET", "/contacts/88/tags"), ("POST", "/orders"), ("GET", "/orders/3"),
        ("POST", "/appointments"), ("GET", "/appointments/4")]   # each write goes out once, followed by one read


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("keap", "upsert_contact", {"email": "a@example.com"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
