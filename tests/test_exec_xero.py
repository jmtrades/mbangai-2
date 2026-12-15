"""Xero area: every call carries Xero-tenant-id and writes an Idempotency-Key; invoice write-gated (draft by default), emailing it
send-gated. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

XT = "11111111-2222-3333-4444-555555555555"
CONTACT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
INV = "12345678-1234-1234-1234-123456789012"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})


def _t(): return tenant("xero", {"token": "xe_user", "tenant_id": XT}, live=True, area="xero")


def test_invoice_draft_with_tenant_header(net):
    net.on("POST", "api.xero.com/api.xro/2.0/Invoices", {"Invoices": [{"InvoiceID": INV, "InvoiceNumber": "INV-0042", "Status": "DRAFT", "Total": 120.0}]})
    net.on("GET", f"api.xero.com/api.xro/2.0/Invoices/{INV}", {"Invoices": [{"InvoiceID": INV, "Status": "DRAFT"}]})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("xero", "create_invoice", {"contact_id": CONTACT, "amount": 120, "account_code": "200", "due_date": "2026-12-01"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"invoice_id": INV, "number": "INV-0042", "status": "DRAFT", "total": 120.0, "confirmed": True}
    assert [(x["method"], x["url"].split("/2.0/")[1]) for x in net.calls] == [("POST", "Invoices"), ("GET", f"Invoices/{INV}")]
    rb = net.calls[1]["headers"]; assert rb["Xero-tenant-id"] == XT and "Idempotency-Key" not in rb   # the read-back is a plain read in the same organisation
    c = net.calls[0]
    assert c["headers"]["Xero-tenant-id"] == XT and c["headers"]["Authorization"] == "Bearer xe_user" and c["headers"]["Idempotency-Key"].startswith("mbang-")
    i = c["json"]["Invoices"][0]
    assert (i["Type"], i["Status"], i["Contact"], i["DueDate"]) == ("ACCREC", "DRAFT", {"ContactID": CONTACT}, "2026-12-01")
    assert i["LineItems"][0]["UnitAmount"] == 120.0 and i["LineItems"][0]["AccountCode"] == "200"
    assert "xe_user" not in json.dumps(d)


def test_email_invoice_is_send_gated(net):
    net.on("POST", f"/Invoices/{INV}/Email", {})
    with tenancy.use(_t()):
        a = hub.propose("xero", "email_invoice", {"invoice_id": INV}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[0]["headers"]["Xero-tenant-id"] == XT


def test_bad_contact_fails_before_any_call(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("xero", "create_invoice", {"contact_id": "x", "amount": 5, "account_code": "200"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("xero", "create_invoice", {"contact_id": CONTACT, "amount": 5, "account_code": "200"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and not net.calls
