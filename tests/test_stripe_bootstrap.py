"""Billing v2 B5: scripts/stripe_bootstrap.py against a recorded-style fake Stripe (in memory, no network). It refuses live and missing
keys, creates the TEST catalogue once, is idempotent on a second run, replaces a price whose amount changed (moving the lookup key),
and publishes the lookup_key -> price id map into the price book."""
import importlib.util, json, pathlib, uuid
import pytest
from operator_ai import db, price_book

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("stripe_bootstrap", ROOT / "scripts" / "stripe_bootstrap.py")
SB = importlib.util.module_from_spec(spec); spec.loader.exec_module(SB)
FAKE_KEY = "sk_test_" + "FAKEFAKEFAKE0000"


class Resp:
    def __init__(self, code, body): self.status_code, self._b, self.content = code, body, json.dumps(body).encode()
    def json(self): return self._b


class FakeStripe:
    """Just enough of the Stripe API for the bootstrap: products, prices (lookup keys), coupons, portal configurations."""
    def __init__(self): self.products, self.prices, self.coupons, self.portals, self.calls, self.keys = {}, {}, {}, {}, [], set()

    def __call__(self, method, url, data=None, params=None, headers=None, timeout=None):
        assert url.startswith("https://api.stripe.com/v1/") and headers["Authorization"] == "Bearer " + FAKE_KEY
        path = url.split("/v1", 1)[1]; data = dict(data or {}); self.calls.append((method, path))
        if method == "POST": assert headers.get("Idempotency-Key")
        seg = path.strip("/").split("/")
        if seg[0] == "products":
            if method == "GET": p = self.products.get(seg[1]); return Resp(200, p) if p else Resp(404, {"error": {"message": "no such product"}})
            pid = seg[1] if len(seg) > 1 else data["id"]; self.products.setdefault(pid, {"id": pid, "active": True}).update(name=data.get("name")); return Resp(200, self.products[pid])
        if seg[0] == "prices":
            if method == "GET":
                q = dict(params); lk = q["lookup_keys[]"]
                return Resp(200, {"data": [p for p in self.prices.values() if p.get("lookup_key") == lk and p["active"]][:1]})
            if len(seg) > 1: self.prices[seg[1]]["active"] = data.get("active") != "false"; return Resp(200, self.prices[seg[1]])
            pid = f"price_{len(self.prices) + 1}"
            if data.get("transfer_lookup_key") == "true":
                for p in self.prices.values():
                    if p.get("lookup_key") == data["lookup_key"]: p["lookup_key"] = None
            self.prices[pid] = {"id": pid, "active": True, "lookup_key": data["lookup_key"], "product": data["product"], "currency": data["currency"],
                                "unit_amount": int(data["unit_amount"]), "tax_behavior": data["tax_behavior"],
                                "recurring": {"interval": data["recurring[interval]"]} if "recurring[interval]" in data else None}
            return Resp(200, self.prices[pid])
        if seg[0] == "coupons":
            if method == "GET": c = self.coupons.get(seg[1]); return Resp(200, c) if c else Resp(404, {})
            self.coupons[data["id"]] = {"id": data["id"], "percent_off": float(data["percent_off"])}; return Resp(200, self.coupons[data["id"]])
        if seg[0] == "billing_portal":
            if method == "GET": return Resp(200, {"data": list(self.portals.values())})
            cid = seg[2] if len(seg) > 2 else f"bpc_{len(self.portals) + 1}"
            self.portals[cid] = {"id": cid, "metadata": {"opai_portal": data.get("metadata[opai_portal]")}, "data": data}
            return Resp(200, self.portals[cid])
        raise AssertionError("unexpected call " + path)


@pytest.fixture
def owner(monkeypatch, tmp_path):
    from operator_ai import config
    monkeypatch.setattr(price_book, "_path", lambda: tmp_path / "price_book.json"); price_book._cache["m"] = None
    with db.use(db.DB):
        db.init(); yield
    price_book._cache["m"] = None


@pytest.mark.parametrize("key", ["", "sk_live_" + "x" * 20, "rk_live_" + "x" * 20, "pk_test_abc"])
def test_refuses_live_or_missing_keys(owner, monkeypatch, key):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", key)
    fake = FakeStripe()
    with pytest.raises(SB.Refused): SB.run(apply=True, send=fake, log=lambda *a: None)
    assert not fake.calls


def test_catalogue_names_and_tax_behaviour(owner):
    products, prices = SB.catalogue()
    ids = {p["id"] for p in products}
    assert {"opai_plan_starter", "opai_plan_agency", "opai_pack_1k", "opai_pack_50k", "opai_addon_seat", "opai_addon_subaccount", "opai_addon_pause"} <= ids
    lk = {p["lookup_key"]: p for p in prices}
    assert lk["opai_starter_m_usd"]["unit_amount"] == 9700 and lk["opai_starter_m_usd"]["interval"] == "month"
    assert lk["opai_growth_y_gbp"]["interval"] == "year" and lk["opai_scale_founding_m_usd"]["interval"] == "month"
    assert lk["opai_pack_1k_usd"]["interval"] is None and lk["opai_addon_seat_m_gbp"]["interval"] == "month"
    assert "opai_free_m_usd" not in lk


def test_apply_creates_once_then_is_idempotent_and_publishes(owner, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", FAKE_KEY)
    fake = FakeStripe(); out = []
    r = SB.run(apply=True, send=fake, log=out.append)
    _, prices = SB.catalogue()
    assert len(fake.prices) == len(prices) and all(p["tax_behavior"] == "exclusive" for p in fake.prices.values())
    assert "PLAN_MEMBER_15" in fake.coupons and len(fake.portals) == 1
    portal = next(iter(fake.portals.values()))["data"]
    assert portal["features[subscription_cancel][mode]"] == "at_period_end" and "features[subscription_pause][enabled]" not in portal
    b = price_book.current(); assert b["plan_prices"] == r["price_ids"] and b["version"] == r["published"]
    assert FAKE_KEY not in json.dumps(out) and FAKE_KEY not in json.dumps(b)
    n_calls = len([c for c in fake.calls if c[0] == "POST"])
    r2 = SB.run(apply=True, send=fake, log=lambda *a: None)
    posts2 = [c for c in fake.calls if c[0] == "POST"][n_calls:]
    assert len(fake.prices) == len(prices) and r2["published"] is None
    assert all(p[1].startswith("/billing_portal") for p in posts2)          # only the portal is re-applied


def test_changed_amount_gets_a_new_price_and_moves_the_lookup_key(owner, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", FAKE_KEY)
    fake = FakeStripe(); r1 = SB.run(apply=True, send=fake, log=lambda *a: None)
    old = r1["price_ids"]["opai_pack_1k_usd"]
    packs = price_book.current()["packs"]; packs["pack_1k"]["prices"]["usd"] = 21
    price_book.publish(price_book.draft_from_current("pb-test-" + uuid.uuid4().hex[:6], packs=packs), "test", "pack price change")
    r2 = SB.run(apply=True, send=fake, log=lambda *a: None)
    new = r2["price_ids"]["opai_pack_1k_usd"]
    assert new != old and not fake.prices[old]["active"] and fake.prices[new]["unit_amount"] == 2100 and fake.prices[old]["lookup_key"] is None


def test_dry_run_calls_nothing(owner, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", FAKE_KEY)
    fake = FakeStripe(); r = SB.run(apply=False, send=fake, log=lambda *a: None)
    assert r["mode"] == "dry-run" and not fake.calls
