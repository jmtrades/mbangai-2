"""Master prompt 3 Dec 2026, item 5: credit packs showed pounds (£15 / £65) next to the dollar membership.
Packs are shown in dollars from ONE constant (price_book.PACK_PRICES_USD). Until Junior fills it, every pack says 'Price coming soon'
and no pound price reaches a member. Once filled, the same numbers are what members see and what a pack is charged.
CONTROLLED: DEMO test workspaces, the test client, no network."""
import pytest
from operator_ai import auto_refill, credits, price_book
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)


def test_the_constant_ships_empty_so_no_price_is_invented():
    assert price_book.PACK_PRICES_USD == {}


def test_members_see_price_coming_soon_and_never_pounds(app, boss):
    c, _ = owner(app)
    j = c.get("/api/credits").json()
    assert j["topup"]["packs"]
    for p in j["topup"]["packs"].values():
        assert p["currency"] == "usd" and p["price_minor"] is None and p["price_pending"] is True
    b = c.get("/api/credits/billing").json()
    assert b["pack_prices"] and all(v["price_pending"] and v["price_minor"] is None for v in b["pack_prices"].values())
    assert "£" not in auto_refill.consent_text("pack_1k", 1000, 3)


def test_filling_the_constant_shows_and_charges_dollars(app, boss, monkeypatch):
    monkeypatch.setattr(price_book, "PACK_PRICES_USD", {"pack_1k": 19})
    c, _ = owner(app)
    p = c.get("/api/credits").json()["topup"]["packs"]["pack_1k"]
    assert p["currency"] == "usd" and p["price_minor"] == 1900 and p["price_pending"] is False
    assert credits.packs()["pack_1k"]["currency"] == "usd" and credits.packs()["pack_1k"]["price_minor"] == 1900
    assert "$19.00" in auto_refill.consent_text("pack_1k", 1000, 3)
    other = [k for k in credits.member_packs() if k != "pack_1k"]
    assert other and all(credits.member_packs()[k]["price_pending"] for k in other)   # a pack without a number stays 'coming soon'
