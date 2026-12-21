"""Use the same two sound options as the published per-second schedule."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from operator_ai import higgsfield as hf, higgsfield_tariff as tariff
from tests.test_higgsfield_pricing_routing import _catalog_page


@pytest.fixture
def prices(monkeypatch):
    page = _catalog_page()
    monkeypatch.setattr(hf, "enabled", lambda: True)
    monkeypatch.setattr(hf.MP, "_hdr", lambda *args: {})
    monkeypatch.setattr(tariff.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: page))
    return page


@pytest.mark.parametrize("duration", range(3, 16))
@pytest.mark.parametrize("sound, rate", [("off", "0.0714"), ("on", "0.1071")])
def test_integer_seconds(prices, duration, sound, rate):
    path, body = hf._sample_request("video")
    body.update(duration=duration, sound=sound, multi_shots=False)
    expected = duration * Decimal(rate)
    assert tariff.match(prices, path, body) == expected
    assert tariff.live(path, body) == expected
    assert hf._live_price({"credits": "1"}, path, body) == (expected, "catalog")
    with pytest.raises(ValueError, match="missing_price"):
        hf._price_usd({"credits": "1"})


@pytest.mark.parametrize("duration", [0, 2, 16, 10.0, "5", True, None])
def test_reject_unsafe_durations(prices, duration):
    path, body = hf._sample_request("video")
    assert tariff.live(path, {**body, "duration": duration}) is None


@pytest.mark.parametrize("change", [
    {"currency": "EUR"}, {"unit": "minute"}, {"discount_percentage": "12"}, {"original_amount": "1"},
    {"amount": "NaN"}, {"amount": 0}, {"amount": "10"}, {"configuration": None},
])
def test_no_ambiguous_prices(prices, change):
    row = prices["results"][0]["modes"][0]
    path, body = hf._sample_request("video")
    row["pricing"]["options"][1].update(change)
    assert tariff.live(path, {**body, "duration": 10, "sound": "on"}) is None


def test_refuse_duplicate_and_disabled(prices):
    modes = prices["results"][0]["modes"]
    path, body = hf._sample_request("video")
    modes[0]["availability_state"] = "disabled"
    assert tariff.live(path, body) is None
    modes[0]["availability_state"] = "available"
    modes.append(modes[0])
    assert tariff.live(path, body) is None


@pytest.mark.parametrize("variant", ["flare", "sunburst"])
def test_catalogue_availability_is_not_an_exact_portrait_price(prices, variant):
    _, body = hf._sample_request("image")
    path = "/marketing-studio/image/" + variant
    assert hf._live_price({"credits": "1"}, path, body) == (Decimal("0.0222"), "catalog")
    with pytest.raises(ValueError, match="missing_price"):
        hf._live_price({"credits": "1"}, path, body, exact_image=True)
    assert hf._live_price({"usd": "0.093"}, path, body, exact_image=True) == (Decimal("0.093"), "account")
    mode = next(m for m in prices["results"][1]["modes"] if m["slug"] == path[1:])
    mode["pricing"]["options"].append({"amount": "0.067", "currency": "USD", "unit": "image",
        "configuration": {"quality": "high", "resolution": "2k", "aspect_ratio": "9:16"}})
    assert hf._live_price({"credits": "1"}, path, body, exact_image=True) == (Decimal("0.067"), "catalog")


def test_owner_estimates_only_fixed_codes(prices, monkeypatch, capsys):
    calls = []
    def read(method, url, **kwargs):
        assert method == "POST" and url.startswith(hf.API + "/estimate/")
        assert not kwargs["allow_redirects"] and kwargs["timeout"] == 12
        calls.append(kwargs["json"])
        return SimpleNamespace(status_code=status, json=lambda: payload)
    monkeypatch.setattr(hf, "_http", read)
    payload, status = {"credits": "1", "note": "untrusted"}, 200
    assert hf.owner_quote_codes(10, "on") == {
        "flare": "missing_price", "sunburst": "missing_price", "video": "catalog_verified"}
    assert len(calls) == 3
    assert all(b["quality"] == "high" and b["aspect_ratio"] == "9:16" for b in calls[:2])
    assert calls[2]["sound"] == "on" and calls[2]["duration"] == 10 and not calls[2].get("multi_shots")
    assert hf.owner_quote_codes(15, "on")["video"] == "over_approved_price"
    assert hf.owner_quote_codes(16, "on")["video"] == "request_rejected"
    payload = {"usd": "0.08"}
    assert set(hf.owner_quote_codes().values()) == {"quote_verified"}
    for status, code in [(401, "invalid_credentials"), (422, "request_rejected"), (500, "unavailable")]:
        assert set(hf.owner_quote_codes().values()) == {code}
    assert capsys.readouterr() == ("", "")
