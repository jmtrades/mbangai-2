"""t947: PayPal partner onboarding. CONTROLLED: PayPal is a fake (tests/exec_fakes.FakeNet). The real sandbox call answered 403
NOT_AUTHORIZED because MBang AI's sandbox app isn't a Platform (partner) app yet, so nothing here is proven against PayPal itself."""
import base64, json
import pytest
from operator_ai import tenancy, connections, settings, exec_hub as hub, oauth_connect as oc, paypal_onboard as po
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401

SB = "https://api-m.sandbox.paypal.com"
PID = "PARTNER12345"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_ID", "ppid"); monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_SECRET", "ppsec")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.delenv("OPERATOR_PAYPAL_MODE", raising=False); monkeypatch.delenv("OPERATOR_PAYPAL_BN_CODE", raising=False)


def _routes(net, ready=True):
    net.on("POST", "/v1/oauth2/token", {"access_token": "platform_tok"})
    net.on("POST", "/v2/customer/partner-referrals", {"links": [{"rel": "self", "href": SB + "/v2/customer/partner-referrals/x"},
                                                               {"rel": "action_url", "href": "https://www.sandbox.paypal.com/bizsignup/partner/entry?referralToken=abc"}]})
    net.on("GET", "merchant-integrations?tracking_id=", {"merchant_id": "MERCH0001AB", "tracking_id": "x"})
    net.on("GET", "merchant-integrations/MERCH0001AB", {"merchant_id": "MERCH0001AB", "primary_email": "shop@example.com",
           "payments_receivable": ready, "primary_email_confirmed": True,
           "oauth_integrations": [{"integration_type": "OAUTH_THIRD_PARTY", "oauth_third_party": [{"partner_client_id": "ppid", "merchant_client_id": "m",
                                   "scopes": ["https://uri.paypal.com/services/payments/realtimepayment", "https://uri.paypal.com/services/payments/refund"]}]}]})


def test_off_without_partner_id(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAYPAL_PARTNER_ID", raising=False)
    assert not po.enabled()
    with tenancy.use(tenant()):
        url = oc.start("paypal", "paypal_pay", OWNER)
    assert "/connect/" in url or "paypal.com" in url and "partner-referrals" not in url   # still Log in with PayPal


def test_connect_goes_to_partner_onboarding_and_back(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_PARTNER_ID", PID); _routes(net)
    with tenancy.use(tenant()):
        url = oc.start("paypal", "paypal_pay", OWNER)
        ref = [c for c in net.calls if c["url"].endswith("/partner-referrals")][0]
        body = ref["json"]; tid = body["tracking_id"]
        st = po.complete(tid, OWNER)
        again = pytest.raises(po.OnboardError, po.complete, tid, OWNER)   # one use
        assert connections.get("paypal_pay", "merchant_id") == "MERCH0001AB" and connections.has("paypal_pay")
        assert connections.identity("paypal_pay").get("verified")
    assert url.startswith("https://www.sandbox.paypal.com/bizsignup/")
    assert body["operations"][0]["api_integration_preference"]["rest_api_integration"]["integration_type"] == "THIRD_PARTY"
    assert body["partner_config_override"]["return_url"] == f"https://mbangai.com/oauth/paypal/onboarded?state={tid}"
    assert ref["headers"]["Authorization"] == "Bearer platform_tok"
    assert st["ready"] and st["permissions"] and st["merchant_id"] == "MERCH0001AB"
    assert [c["url"] for c in net.calls if "merchant-integrations" in c["url"]][0] == f"{SB}/v1/customer/partners/{PID}/merchant-integrations?tracking_id={tid}"


def test_not_ready_says_what_is_left(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_PARTNER_ID", PID); _routes(net, ready=False)
    with tenancy.use(tenant()):
        oc.start("paypal", "paypal_pay", OWNER); tid = [c for c in net.calls if c["url"].endswith("/partner-referrals")][0]["json"]["tracking_id"]
        st = po.complete(tid, OWNER)
    assert not st["ready"] and any("receive payments" in t for t in st["todo"])


def test_forged_or_foreign_state_refused(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_PARTNER_ID", PID); _routes(net)
    with tenancy.use(tenant()):
        with pytest.raises(po.OnboardError): po.complete("mb" + "0" * 20, OWNER)
        with pytest.raises(po.OnboardError): po.complete("../../x", OWNER)
        oc.start("paypal", "paypal_pay", OWNER); tid = [c for c in net.calls if c["url"].endswith("/partner-referrals")][0]["json"]["tracking_id"]
        with pytest.raises(po.OnboardError): po.complete(tid, {"role": "coach", "username": "someone_else"})
        assert not connections.has("paypal_pay")


def test_not_a_partner_yet_is_honest(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_PARTNER_ID", PID)
    net.on("POST", "/v1/oauth2/token", {"access_token": "platform_tok"})
    net.on("POST", "/v2/customer/partner-referrals", Resp(403, {"name": "NOT_AUTHORIZED", "message": "Authorization failed due to insufficient permissions."}))
    with tenancy.use(tenant()):
        with pytest.raises(oc.OAuthError) as e: oc.start("paypal", "paypal_pay", OWNER)
    assert e.value.kind == "not_partner" and "platform_tok" not in str(e.value)


def test_onboarded_merchant_actions_assert_that_merchant(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYPAL_PARTNER_ID", PID); _routes(net)
    net.on("POST", "/v2/checkout/orders", {"id": "5O190127TN364715T", "status": "CREATED"})
    t = tenant("paypal_pay", {"token": "x", "merchant_id": "OLDMERCH0001"}, live=True, area="paypal_pay")
    with tenancy.use(t):
        oc.start("paypal", "paypal_pay", OWNER); tid = [c for c in net.calls if c["url"].endswith("/partner-referrals")][0]["json"]["tracking_id"]
        po.complete(tid, OWNER)
        a = hub.propose("paypal_pay", "create_order", {"amount": 10, "currency": "GBP"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done", (a.get("error"), d.get("error"))
    order = [c for c in net.calls if c["url"].endswith("/v2/checkout/orders")][0]
    claims = json.loads(base64.urlsafe_b64decode(order["headers"]["PayPal-Auth-Assertion"].split(".")[1] + "=="))
    assert d["status"] == "done" and claims == {"iss": "ppid", "payer_id": "MERCH0001AB"}
