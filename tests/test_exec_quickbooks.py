"""QuickBooks area: sandbox host by default, realm id in the path, requestid idempotency; invoice write-gated, emailing it
send-gated. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.delenv("OPERATOR_QUICKBOOKS_MODE", raising=False)


def _t(): return tenant("quickbooks", {"token": "qb_user", "realm_id": "9130355"}, live=True, area="quickbooks")


def test_invoice_on_sandbox_host_with_requestid(net):
    net.on("POST", "sandbox-quickbooks.api.intuit.com/v3/company/9130355/invoice", {"Invoice": {"Id": "130", "DocNumber": "1001", "TotalAmt": 250.0}})
    net.on("GET", "sandbox-quickbooks.api.intuit.com/v3/company/9130355/invoice/130", {"Invoice": {"Id": "130", "DocNumber": "1001"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("quickbooks", "create_invoice", {"customer_id": "58", "amount": 250, "item_id": "1", "due_date": "2026-12-01"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"invoice_id": "130", "number": "1001", "total": 250.0, "confirmed": True}
    assert [(x["method"], x["url"].split("/company/")[1]) for x in net.calls] == [("POST", "9130355/invoice"), ("GET", "9130355/invoice/130")] and "requestid" not in net.calls[1]["params"]
    c = net.calls[0]
    assert c["headers"]["Authorization"] == "Bearer qb_user" and c["params"]["minorversion"] and c["params"]["requestid"].startswith("mbang-")
    assert c["json"]["CustomerRef"] == {"value": "58"} and c["json"]["Line"][0]["SalesItemLineDetail"]["ItemRef"] == {"value": "1"}
    assert "qb_user" not in json.dumps(d)


def test_send_invoice_is_send_gated_and_live_host(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_QUICKBOOKS_MODE", "live")
    net.on("POST", "https://quickbooks.api.intuit.com/v3/company/9130355/invoice/130/send", {"Invoice": {"Id": "130", "EmailStatus": "EmailSent"}})
    net.on("GET", "https://quickbooks.api.intuit.com/v3/company/9130355/invoice/130", {"Invoice": {"Id": "130", "EmailStatus": "EmailSent"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("quickbooks", "send_invoice", {"invoice_id": "130", "email": "client@example.com"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["email_status"] == "EmailSent" and net.calls[0]["params"]["sendTo"] == "client@example.com"
    assert d["result"]["confirmed"] is True and [(x["method"], x["url"].split("/company/")[1]) for x in net.calls] == [("POST", "9130355/invoice/130/send"), ("GET", "9130355/invoice/130")]   # sent once, read once
    assert all("sandbox" not in x["url"] for x in net.calls)


def test_bad_customer_id_fails_before_any_call(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("quickbooks", "create_invoice", {"customer_id": "abc", "amount": 5}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("quickbooks", "create_invoice", {"customer_id": "1", "amount": 5}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
