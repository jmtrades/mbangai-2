"""Whop area: checkout link and product write-gated with an Idempotency-Key, membership cancel change-gated, list read-only;
the company id must be set. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)


def _t(co="biz_company0001"): return tenant("whop", {"token": "wh_user", "company_id": co}, live=True, area="whop")


def test_checkout_link_one_time_with_idempotency(net):
    net.on("POST", "api.whop.com/api/v1/checkout_configurations", {"id": "ch_abc123456", "purchase_url": "https://whop.com/checkout/ch_abc123456/", "plan": {"id": "plan_x1"}})
    net.on("GET", "api.whop.com/api/v1/checkout_configurations/ch_abc123456", {"id": "ch_abc123456", "purchase_url": "https://whop.com/checkout/ch_abc123456/"})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("whop", "create_checkout", {"product_id": "prod_course01", "price": 97}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["purchase_url"].startswith("https://whop.com/checkout/")
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://whop.com/checkout/ch_abc123456/"
    assert [(x["method"], x["url"]) for x in net.calls[1:]] == [("GET", "https://api.whop.com/api/v1/checkout_configurations/ch_abc123456")]
    c = net.calls[0]
    assert c["headers"]["Authorization"] == "Bearer wh_user" and c["headers"]["Idempotency-Key"].startswith("mbang-")
    assert c["json"] == {"mode": "payment", "plan": {"company_id": "biz_company0001", "currency": "usd", "product_id": "prod_course01",
                                                     "plan_type": "one_time", "initial_price": 97.0}}
    assert "wh_user" not in json.dumps(d)


def test_recurring_checkout_and_sandbox_host(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_WHOP_MODE", "sandbox")
    net.on("POST", "sandbox-api.whop.com/api/v1/checkout_configurations", {"id": "ch_s1", "purchase_url": "https://sandbox.whop.com/checkout/ch_s1/"})
    net.on("GET", "sandbox-api.whop.com/api/v1/checkout_configurations/ch_s1", {"id": "ch_s1", "purchase_url": "https://sandbox.whop.com/checkout/ch_s1/"})   # Phase H: the read-back goes to the sandbox host too
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("whop", "create_checkout", {"product_id": "prod_course01", "price": 49, "billing_period_days": 30}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done", d
    assert d["result"]["confirmed"] is True and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"] == "https://sandbox-api.whop.com/api/v1/checkout_configurations/ch_s1"
    plan = net.calls[0]["json"]["plan"]; assert (plan["plan_type"], plan["renewal_price"], plan["billing_period"]) == ("renewal", 49.0, 30)


def test_cancel_membership_is_change_gated(net):
    net.on("POST", "/api/v1/memberships/mem_abc12345/cancel", {"status": "active", "cancel_at_period_end": True})
    net.on("GET", "/api/v1/memberships/mem_abc12345", {"id": "mem_abc12345", "status": "active", "cancel_at_period_end": True})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("whop", "cancel_membership", {"membership_id": "mem_abc12345"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[0]["json"]["cancel_at_period_end"] is True
    assert d["result"]["confirmed"] is True and [(x["method"], x["url"]) for x in net.calls[1:]] == [("GET", "https://api.whop.com/api/v1/memberships/mem_abc12345")]


def test_missing_company_cannot_go_live(net):
    with pytest.raises(hub.SetupNeeded): _t(co="")   # company id is required: the card stays in setup, nothing is called
    assert not net.calls


def test_bad_product_id_fails_before_any_call(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("whop", "create_checkout", {"product_id": "nope", "price": 5}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("whop", "create_checkout", {"product_id": "prod_course01", "price": 5}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
