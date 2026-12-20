"""DEMO orders and non-generating quotes. Never use a provider account."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from operator_ai import commas_billing as C, credits, higgsfield as hf, higgsfield_tariff as tariff
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_commas_billing import START, buy, deliver, event, merchant, wallet  # noqa: F401


@pytest.mark.parametrize("patch", [
    {"event_type": "subscription.canceled"}, {"item": {"type": "onetime"}},
    {"total_price": 1}, {"unit_price": "297.001"}, {"order_bumps": [{"amount": 2}]},
    {"subscription": {"frequency_days": 365}}, {"api_metadata": {"data": ["bad"]}},
])
def test_signed_inconsistent_order_never_unlocks(app, merchant, patch):
    client, tenant = owner(app)
    msg = event(buy(client, merchant))
    for field, value in patch.items():
        if isinstance(value, dict):
            msg["data"][field].update(value)
        else:
            msg["data"][field] = value
    assert deliver(app, msg) == "review"
    assert wallet(tenant)["plan"] == "free"


def test_receipt_replay_must_identify_the_same_payment(app, merchant):
    client, tenant = owner(app)
    msg = event(buy(client, merchant))
    data = msg["data"]
    data.update(event_type=msg["type"], unit_price=297, total_price=297, quantity=1)
    data["item"]["type"] = "subscription"
    assert deliver(app, msg) == "paid"
    assert deliver(app, msg) == "duplicate"
    data["payment_id"] += "-different"
    assert deliver(app, msg) == "review"
    assert wallet(tenant)["plan"] == "membership"


@pytest.mark.parametrize("patch", [
    {"currency": "EUR"}, {"is_active": False}, {"expiration_date": "2001-01-01"},
    {"expiration_date": "invalid"}, {"success_url": "https://unrelated.example/"},
    {"subscription": {"frequency_days": 30, "initial_fee": 10}},
])
def test_contradictory_checkout_is_not_issued_or_recovered(monkeypatch, merchant, patch):
    body = C.session_body(C.catalog()["monthly"], "DEMO")
    result = dict(body, id="demo", checkout_session_id=1,
                  payment_link="https://sandbox.commas.net/agency-checkout/shop/demo")
    assert C.valid_session(C.confirm_session(result, "DEMO", body))
    result.update(patch)
    monkeypatch.setattr(C, "_api", lambda *args, **kwargs: result)
    for response in (result, {"id": "demo"}):
        assert not C.valid_session(C.confirm_session(response, "DEMO", body))


def test_grant_while_provider_creates_link_suppresses_duplicate_checkout(app, merchant, monkeypatch):
    client, _ = owner(app)
    provider = C._api
    original = credits._wallet

    def grant(*args, **kwargs):
        result = provider(*args, **kwargs)
        if args[0] == "POST":
            monkeypatch.setattr(credits, "_wallet", lambda: {"plan": "membership"})
        return result

    monkeypatch.setattr(C, "_api", grant)
    response = client.post(START, json={"item": "monthly"})
    assert response.status_code == 409 and "checkout_url" not in response.json()
    monkeypatch.setattr(credits, "_wallet", original)
    assert client.post(START, json={"item": "monthly"}).status_code == 409
    assert len(merchant) == 1


@pytest.mark.parametrize("quote", [
    {"currency": "USD", "data": {"estimate": {"total_price": "0.3570"}}},
    {"result": {"total_cost": {"currency": "usd", "amount": "0.357"}}},
    {"price": {"amount": "0.357", "currency": "USD"}, "total_cost_usd": "0.3570"},
])
def test_explicit_scoped_usd_quote(quote):
    assert hf._live_price(quote, *hf._sample_request("video")) == (Decimal("0.357"), "account")


@pytest.mark.parametrize("bad", [
    {"status": "failed"}, {"data": {"ok": False, "price_usd": "0.42"}},
    {"errors": ["unavailable"]}, {"_correlation_id": "DEMO"},
    {"data": None}, {"result": {"currency": "EUR", "amount": 1}, "currency": "USD"},
    {"price_usd": "0.31", "currency": "USD", "total": "0.54"},
    {"price_usd": "0.31", "total_price_usd": "0.9"},
])
def test_invalid_estimate_never_uses_public_price(monkeypatch, bad):
    monkeypatch.setattr(tariff, "live", lambda *_: pytest.fail("catalog fallback"))
    with pytest.raises(ValueError):
        hf._live_price(bad, *hf._sample_request("video"))


def test_catalog_pages_share_one_time_budget(monkeypatch):
    seconds = [2.0]
    calls = []

    def get(url, **kwargs):
        assert not kwargs["allow_redirects"] and "headers" not in kwargs
        calls.append(url)
        seconds[0] += 6
        assert sum(kwargs["timeout"]) <= 12 / len(calls)
        return SimpleNamespace(status_code=200, json=lambda: {"results": [], "next": "ignored"})

    monkeypatch.setattr(tariff, "time", SimpleNamespace(monotonic=lambda: seconds[0]))
    monkeypatch.setattr(tariff.requests, "get", get)
    assert tariff.live(*hf._sample_request("video")) is None
    assert calls == [tariff.BASE, tariff.BASE + "?page=2"]
