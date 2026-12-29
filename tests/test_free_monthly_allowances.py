"""Owner and member HTTP flows and cycle upgrades on isolated DEMO workspaces."""
from concurrent.futures import ThreadPoolExecutor
import time
import uuid

import pytest

from operator_ai import (api_credits, buyer, credit_lots, credits, db, price_book, tenancy)
from tests.test_owner_analytics import app, boss, member  # noqa: F401

PUBLISH = "/api/owner/credits/price-book/publish"


@pytest.fixture(autouse=True)
def isolated_book(tmp_path, monkeypatch):
    from operator_ai import owner_signup_alert
    monkeypatch.setattr(owner_signup_alert, "notify", lambda *a, **k: None)
    monkeypatch.setattr(price_book, "_path", lambda: tmp_path / "price_book.json")
    monkeypatch.setattr(price_book, "_cache", {"m": None, "v": None})
    buyer.invalidate_overview()
    yield
    buyer.invalidate_overview()


@pytest.mark.parametrize("open_signup", [False, True])
def test_new_free_cycle(app, monkeypatch, open_signup):
    from operator_ai import abuse
    monkeypatch.setattr(abuse, "open_signup", lambda tid: open_signup)
    c, tid = member(app, business="Studio DEMO " + uuid.uuid4().hex[:6])
    with tenancy.use(tid):
        b = credits.balance()
        assert b["plan"] == "free" and b["plan_label"] == "Free"
        assert b["allowance"] == b["allowance_left"] == 30_000
        assert credit_lots.verify_ledger()["ok"]
    assert c.get("/api/credits/auto-refill/consent").json()["threshold"] == 4500
    assert c.post(PUBLISH, json={"free_monthly_credits": 90000}).status_code == 403
    c.__exit__(None, None, None)


@pytest.mark.parametrize("plan,limit,left", [("free", 500, 500), ("free", 500, 183), ("free", 200, 0),
                                              ("free", 34000, 31111), ("membership", 50000, 43000),
                                              ("unlimited", 0, 0)])
def test_existing_cycle_upgrade(app, plan, limit, left):
    tid = "wallet-" + uuid.uuid4().hex[:8]
    tenancy.provision(tid, "Wallet DEMO", "client")
    now = int(time.time())
    with tenancy.use(tid):
        credits._init()
        db.x("INSERT INTO credit_wallet(id,plan,cycle_start,cycle_end,anchor_day,allowance,allowance_left,topup_left)"
             " VALUES(1,?,?,?,1,?,?,700)", (plan, now-3000, now+86400, limit, left))
    def read(_):
        with tenancy.use(tid):
            return credits.balance()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read, range(5)))
    delta = max(0, 30000 - limit) if plan == "free" else 0
    for b in results:
        assert b["allowance"] == limit + delta
        assert b["allowance_left"] == left + delta and b["topup_left"] == 700
    with tenancy.use(tid):
        assert credit_lots.verify_ledger()["ok"]
        increases = db.q("SELECT amount FROM credit_ledger WHERE reason='Free monthly allowance increase'")
        assert [r["amount"] for r in increases] == ([delta] if delta else [])


def test_owner_publishes_version_and_preserves_history(boss):
    old = price_book.get("pb-2026-11-11c")
    assert old["free"]["monthly_credits"] == 500 and old["free"]["open_signup_monthly"] == 200
    before = price_book.current()
    assert before["version"] != old["version"]
    assert before["packs"] == old["packs"] and credits.config()["plans"]["membership"]["monthly_credits"] == 50_000
    for p in ({}, {"packs": {}}, {"free_monthly_credits": 2.5}, {"free_monthly_credits": True},
              {"open_signup_monthly": -1}, {"membership_monthly_credits": 0}):
        assert boss.post(PUBLISH, json=p).status_code == 400
    assert price_book.current() == before
    p = {"free_monthly_credits": 32000, "open_signup_monthly": 31000, "expected_version": before["version"]}
    response = boss.post(PUBLISH, json=p)
    assert response.status_code == 200
    book = response.json()
    assert book["version"] != before["version"] and book["packs"] == before["packs"]
    assert book["plans"]["free"]["monthly_credits"] == book["free"]["monthly_credits"] == 32000
    assert book["free"]["open_signup_monthly"] == 31000
    assert boss.post(PUBLISH, json=p).status_code == 400
    price_book._cache["m"] = None
    assert price_book.current() == book
    assert boss.post(PUBLISH, json={"membership_monthly_credits": 52000}).status_code == 200
    assert credits.config()["plans"]["membership"]["monthly_credits"] == 52000
    assert price_book.get(book["version"]) == book and price_book.get(before["version"]) == before
    with pytest.raises(ValueError):
        price_book.publish(book, "DEMO")


def test_filter_before_scanning_and_grant(app, boss, monkeypatch):
    real = []
    for i in range(16):
        tid = "studio-" + uuid.uuid4().hex[:9]
        tenancy.provision(tid, f"Studio {i} DEMO", "client")
        tenancy.set_test(tid, False)
        real.append(tenancy.get(tid))
        with tenancy.use(tid):
            if i == 15:
                credits.set_plan("membership")
            else:
                credits.balance()
    synthetic = [dict(real[0], id=f"demo-{i}", status="suspended", name=f"DEMO sample {i}") for i in range(45)]
    monkeypatch.setattr(tenancy, "all_tenants", lambda: synthetic + real)
    expected = {t["id"] for t in real}
    for path, group, key in (("/api/owner/credits","workspaces","tenant"), ("/api/buyers/overview","members","id")):
        normal = boss.get(path).json()
        assert {r[key] for r in normal[group]} == expected and normal["test_total"] == 45
        assert not normal["partial"] and all(not r["test"] for r in normal[group])
        assert sum((r.get("plan_id") or r["plan"]) == "free" for r in normal[group]) == 15
        full = boss.get(path + "?include_test=1").json()[group]
        assert len(full) == 61 and {r[key] for r in full[:16]} == expected and all(r["test"] for r in full[16:])
        assert len(boss.get(path).json()[group]) == 16
    tid = real[0]["id"]
    assert boss.post(f"/api/owner/credits/{tid}/grant", json={"amount": 111, "why": "DEMO"}).status_code == 200
    overview = boss.get("/api/buyers/overview").json()
    assert next(r["credits_left"] for r in overview["members"] if r["id"] == tid) == 30111
    assert api_credits._credits_row(real[0])["balance"] == 30111


def test_existing_lots_upgrade_on_dashboard_and_renewal(app, monkeypatch):
    tid = "wallet-" + uuid.uuid4().hex[:8]
    tenancy.provision(tid, "Studio DEMO", "client")
    with tenancy.use(tid):
        with monkeypatch.context() as patch:
            patch.setattr(credits, "_plan_allow", lambda plan: 500)
            w = credits._wallet()
            with credit_lots.txn() as c:
                credit_lots.consume(c, 127, "demo-spend")
                credit_lots.grant(c, "topup", 700, None, "demo-pack")
        for read in (lambda: credits.balance(summary=True), credits.balance, credits.balance):
            b = read()
            assert (b["allowance_left"], b["topup_left"], b["balance"]) == (29873, 700, 30573)
        assert credits._wallet(w["cycle_end"] + 60)["allowance_left"] == 30000
        assert credit_lots.verify_ledger()["ok"]


def test_free_without_grants_covers_both_builds(boss):
    h = boss.get("/api/owner/credit-grants/health").json()
    assert h["plan_credits"] == 30_000 and h["new_member_covered"]
    assert "covers" in h["line"] and "Create one" not in h["line"]


def test_published_descendant_keeps_its_own_history(boss):
    book = price_book.current()
    book["version"] += "-stripe-demo"
    book["plan_prices"] = {"demo": "membership"}
    price_book.publish(book, "DEMO")
    price_book.publish_allowances({"open_signup_monthly": 31_000}, "DEMO")
    assert price_book.get(book["version"]) == book
    with pytest.raises(ValueError):
        price_book.publish(book, "DEMO")
