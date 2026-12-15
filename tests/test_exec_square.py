"""Square area: sandbox hosts by default, Square-Version header, idempotency keys from the approval; payment link and customer
write-gated, invoice send-gated, refund spend-gated. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.delenv("OPERATOR_SQUARE_MODE", raising=False)


def _t(loc="LOC123456"):
    return tenant("square_pay", {"token": "sq_user", "merchant_id": "MLSANDBOX01", "location_id": loc}, live=True, area="square_pay")


def test_payment_link_sandbox_headers_and_idempotency(net):
    net.on("POST", "connect.squareupsandbox.com/v2/online-checkout/payment-links",
           {"payment_link": {"id": "PL1", "url": "https://sandbox.square.link/u/abc", "order_id": "O1"}})
    net.on("GET", "connect.squareupsandbox.com/v2/online-checkout/payment-links/PL1", {"payment_link": {"id": "PL1", "url": "https://sandbox.square.link/u/abc"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("square_pay", "create_payment_link", {"amount": 25.5, "currency": "gbp", "name": "Workshop"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["url"] == "https://sandbox.square.link/u/abc"
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://sandbox.square.link/u/abc"
    assert [(x["method"], x["url"].split("squareupsandbox.com")[-1]) for x in net.calls] == [("POST", "/v2/online-checkout/payment-links"), ("GET", "/v2/online-checkout/payment-links/PL1")]
    c = net.calls[0]
    assert c["headers"]["Authorization"] == "Bearer sq_user" and c["headers"]["Square-Version"]
    assert c["json"]["quick_pay"] == {"name": "Workshop", "price_money": {"amount": 2550, "currency": "GBP"}, "location_id": "LOC123456"}
    assert c["json"]["idempotency_key"].startswith("mbang-") and len(c["json"]["idempotency_key"]) <= 45
    assert "sq_user" not in json.dumps(d)


def test_invoice_creates_order_invoice_and_publishes(net):
    net.on("POST", "/v2/orders", {"order": {"id": "ORD1"}})
    net.on("POST", "/v2/invoices/inv:1/publish", {"invoice": {"id": "inv:1", "status": "UNPAID", "public_url": "https://sandbox.squareup.com/pay-invoice/x"}})
    net.on("POST", "/v2/invoices", {"invoice": {"id": "inv:1", "version": 0}})
    net.on("GET", "/v2/invoices/inv:1", {"invoice": {"id": "inv:1", "status": "UNPAID", "public_url": "https://sandbox.squareup.com/pay-invoice/x"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("square_pay", "create_invoice", {"amount": 100, "customer_id": "CUST0001", "due_date": "2026-12-01"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["status"] == "UNPAID", d
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://sandbox.squareup.com/pay-invoice/x"
    urls = [x["url"].split("squareupsandbox.com")[-1] for x in net.calls]
    assert urls == ["/v2/orders", "/v2/invoices", "/v2/invoices/inv:1/publish", "/v2/invoices/inv:1"]   # the three writes, then one read-back
    assert [x["method"] for x in net.calls] == ["POST", "POST", "POST", "GET"] and net.calls[-1]["json"] is None
    keys = {x["json"]["idempotency_key"] for x in net.calls[:3]}; assert len(keys) == 3


def test_refund_is_spend_gated_and_live_mode_hosts(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_SQUARE_MODE", "live")
    net.on("POST", "connect.squareup.com/v2/refunds", {"refund": {"id": "R1", "status": "PENDING"}})
    net.on("GET", "connect.squareup.com/v2/refunds/R1", {"refund": {"id": "R1", "status": "PENDING"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("square_pay", "refund_payment", {"amount": 10, "payment_id": "PAYMENT00001"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"refund_id": "R1", "status": "PENDING", "confirmed": True}
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://connect.squareup.com/v2/refunds"), ("GET", "https://connect.squareup.com/v2/refunds/R1")]   # one refund, one read-back, nothing sent twice
    assert all("sandbox" not in x["url"] for x in net.calls) and net.calls[0]["json"]["amount_money"] == {"amount": 1000, "currency": "USD"}


def test_no_location_fails_before_any_call(net):
    with tenancy.use(_t(loc="")):
        d = hub.decide(hub.propose("square_pay", "create_payment_link", {"amount": 5}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("square_pay", "create_payment_link", {"amount": 5}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
