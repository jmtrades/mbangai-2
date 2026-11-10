"""PayPal area: sandbox hosts by default; actions use the platform token + PayPal-Auth-Assertion for the member's merchant id;
an order is write-gated, a capture/payout spend-gated with the amount as money. Offline (exec_fakes)."""
import base64, json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_ID", "ppid"); monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_SECRET", "ppsec")
    monkeypatch.delenv("OPERATOR_PAYPAL_MODE", raising=False)


def _t(): return tenant("paypal_pay", {"token": "pp_user", "merchant_id": "ABCDEFGH1234", "email": "shop@example.com"}, live=True, area="paypal_pay")


def test_sandbox_order_with_platform_token_and_auth_assertion(net):
    net.on("POST", "api-m.sandbox.paypal.com/v1/oauth2/token", {"access_token": "platform_tok"})
    net.on("POST", "api-m.sandbox.paypal.com/v2/checkout/orders", {"id": "5O190127TN364715T", "status": "CREATED",
           "links": [{"rel": "payer-action", "href": "https://www.sandbox.paypal.com/checkoutnow?token=5O19"}]})
    with tenancy.use(_t()):
        a = hub.propose("paypal_pay", "create_order", {"amount": 49, "currency": "gbp", "description": "Workshop"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["order_id"] == "5O190127TN364715T" and d["result"]["approve_url"].startswith("https://www.sandbox.paypal.com/")
    tok, order = net.calls[0], net.calls[1]
    assert tok["auth"] == ("ppid", "ppsec") and tok["data"] == {"grant_type": "client_credentials"}
    assert order["headers"]["Authorization"] == "Bearer platform_tok" and order["json"]["purchase_units"][0]["amount"] == {"currency_code": "GBP", "value": "49.00"}
    claims = order["headers"]["PayPal-Auth-Assertion"].split(".")[1]
    assert json.loads(base64.urlsafe_b64decode(claims + "==")) == {"iss": "ppid", "payer_id": "ABCDEFGH1234"}
    assert not any(x in json.dumps(d) for x in ("platform_tok", "ppsec", "pp_user"))


def test_live_mode_uses_live_hosts(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_MODE", "live")
    net.on("POST", "api-m.paypal.com/v1/oauth2/token", {"access_token": "t"})
    net.on("POST", "api-m.paypal.com/v2/checkout/orders", {"id": "LIVEORDER0001", "status": "CREATED"})
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("paypal_pay", "create_order", {"amount": 5}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and all("sandbox" not in x["url"] for x in net.calls)


def test_payout_is_spend_gated(net):
    net.on("POST", "/v1/oauth2/token", {"access_token": "t"})
    net.on("POST", "/v1/payments/payouts", {"batch_header": {"payout_batch_id": "B1", "batch_status": "PENDING"}})
    with tenancy.use(_t()):
        a = hub.propose("paypal_pay", "create_payout", {"amount": 20, "email": "coach@example.com"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"payout_batch_id": "B1", "status": "PENDING"}


def test_bad_amount_fails_before_any_call(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("paypal_pay", "create_order", {"amount": -3}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("paypal_pay", "create_order", {"amount": 5}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
