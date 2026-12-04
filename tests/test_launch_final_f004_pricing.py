"""F-004 (CLAUDE_LAUNCH_FINAL): one price source and one currency. The public /pricing page and a member's Credits payload show the
same pound prices from the price book, checkout uses that same currency, members never see a TEST/payments mode, packs that need a
paid plan say so, and 'Join the paid-plan list' records interest without sending anything.
CONTROLLED: DEMO test workspaces, the test client, no network."""
import re
import pytest
from fastapi.testclient import TestClient
from operator_ai import credits, price_book
from operator_ai.app import app as A
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)


def _pounds(html):
    return set(re.findall(r"£([\d,]+)", html))


def test_pricing_page_shows_the_one_membership_in_dollars():
    """launch-push (Junior, 3 Dec 2026): the public page quotes ONE membership, $297 a month or $2,497 a year, and no old £ plan table."""
    h = TestClient(A).get("/pricing").text
    assert "$297 a month" in h and "$2,497 a year" in h and "50,000 credits a month included" in h and "TEST" not in h
    assert "£" not in h and "Starter" not in h and "opening soon" not in h.lower()
    assert "Card payments open shortly" in h and "nothing is charged until then" in h      # honest until card payments are on
    assert "free plan; no card" not in h and "<h2>Free" not in h and "there is no free plan" in h.lower()   # v6 copy brief: no free tier


def test_credits_payload_matches_pricing_page_and_has_no_test_mode(app, boss):
    c, _ = owner(app)
    j = c.get("/api/credits").json()
    assert j["currency"] == "gbp" and j["paid_open"] is False
    assert "payments" not in j and "test_mode" not in j and "TEST mode" not in str(j)
    for k, p in j["topup"]["packs"].items():
        assert p["currency"] == "usd"   # master prompt 3 Dec item 5: packs in dollars next to the dollar membership, never pounds
        assert p["free_ok"] == bool(price_book.current()["packs"][k].get("free_ok", True))
    assert "payments" not in c.get("/api/credits/billing").json()


def test_owner_can_set_a_us_member_to_dollars(app, boss, monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: "usd" if k == "billing_currency" else d)
    assert credits.currency() == "usd"
    monkeypatch.setattr(settings, "get", lambda k, d=None: d)
    assert credits.currency() == "gbp"


def test_join_the_paid_plan_list_records_and_sends_nothing(app, boss):
    c, tid = owner(app)
    r = c.post("/api/credits/paid-plan-list", json={"pack": "pack_1k"}).json()
    assert r["ok"] and r["message"] == credits.PAID_LIST_MSG
    assert c.post("/api/credits/topup", json={"pack": "pack_1k"}).status_code == 403   # buying itself stays closed (A-3)


def test_price_book_margin_floor_still_holds():
    assert price_book.floor_check()["below"] == []   # every action >= 4.5x its worst-case provider cost at the cheapest credit price


def test_f148_cost_quote_says_whether_credits_cover_it(monkeypatch):
    from operator_ai import cost_confirm
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    short = cost_confirm.ConfirmCost("webinar_build", 1650, 500, "Webinar build").body()
    assert short["covered"] is False and short["paid_open"] is False and short["short"] is True
    assert short["credits"] == 1650 and short["balance"] == 500 and short["action"] == "webinar_build" and short["detail"]
    ok = cost_confirm.ConfirmCost("webinar_build", 120, 500, "Small build").body()
    assert ok["covered"] is True and ok["balance_after"] == 380


def test_credits_payload_carries_the_membership_price_from_the_one_source(app, boss):
    """launch-push: the Credits screen shows the same membership line as /pricing ($297 a month or $2,497 a year)."""
    c, _ = owner(app)
    m = c.get("/api/credits").json()["membership"]
    assert (m["monthly"], m["yearly"], m["symbol"]) == (297, 2497, "$") and m["line"] == price_book.membership_price_line()
    assert m["included_credits"] == 50000 and m["credits_line"] == price_book.membership_credits_line()
    assert m["line"] in TestClient(A).get("/terms").text
