"""FULL_AUTONOMY A-02 (NEW-13 / NEW-29): opening the board pack is free and fast.

On 062cbe0b GET /api/office/board-pack wrote a new pack with a model call (and was charged) every time it was opened, taking ~4 s.
Now GET returns the saved pack or an empty state with a priced button; POST /generate charges exactly the shown price once per
idempotency key; at 0 credits GET still works and POST says how to top up and charges nothing.
CONTROLLED: test member workspaces, the model stubbed, no network."""
import time

import pytest

from operator_ai import credits, db, llm, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

O = "/api/office"


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    calls = []
    def chat(*a, **k):
        calls.append(1)
        return {"markdown": "### Headline\nTEST DELETE ME a steady month.", "subject": "TEST DELETE ME update"}, {}
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    return calls


def _spent(ten, t0):
    with tenancy.use(ten):
        return db.q("SELECT COALESCE(SUM(-amount),0) s, COUNT(*) n FROM credit_ledger WHERE amount<0 AND kind NOT IN ('adjust','expire') AND ts>?", (t0,), one=True)


def test_get_is_free_instant_and_never_calls_the_model(app, boss, _model):
    c, ten = owner(app)
    t0 = time.time() - 0.01
    for _ in range(3):
        s = time.perf_counter(); r = c.get(f"{O}/board-pack"); took = time.perf_counter() - s
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["empty"] is True and b["price"]["credits"] > 0 and b["price"]["label"] == f"Generate board pack ({b['price']['credits']} credits)"
        assert took < 0.5, took
    assert _model == [] and _spent(ten, t0)["n"] == 0
    assert c.get(f"{O}/export/board.pdf").status_code == 404                    # no pack yet: the export doesn't write one either
    assert _model == []


def test_generate_charges_exactly_the_shown_price_once(app, boss, _model):
    c, ten = owner(app)
    price = c.get(f"{O}/board-pack").json()["price"]["credits"]
    t0 = time.time() - 0.01
    r = c.post(f"{O}/board-pack/generate", json={"idempotency_key": "TEST-A02-1"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert not b["empty"] and "steady month" in b["markdown"] and b["charged"] == price and not b["replayed"]
    assert _spent(ten, t0)["s"] == price and len(_model) == 1
    r2 = c.post(f"{O}/board-pack/generate", json={"idempotency_key": "TEST-A02-1"}).json()   # a retried tap
    assert r2["replayed"] and r2["charged"] == 0 and _spent(ten, t0)["s"] == price and len(_model) == 1
    g = c.get(f"{O}/board-pack").json()                                         # the saved one, free
    assert not g["empty"] and g["markdown"] == b["markdown"] and len(_model) == 1 and _spent(ten, t0)["s"] == price
    assert c.get(f"{O}/export/board.csv").status_code == 200 and len(_model) == 1
    with tenancy.use(ten):
        row = db.q("SELECT detail FROM credit_ledger WHERE amount<0 AND ts>? ORDER BY id DESC", (t0,), one=True)
        labels = [h.get("label") or h.get("what") or "" for h in credits.history(10)]
    assert any("Board pack" in str(x) for x in labels) or "Board pack" in (row["detail"] or "")


def test_at_zero_credits_get_works_and_generate_charges_nothing(app, boss, _model):
    c, ten = owner(app)
    with tenancy.use(ten):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
    t0 = time.time() - 0.01
    assert c.get(f"{O}/board-pack").status_code == 200
    r = c.post(f"{O}/board-pack/generate", json={"idempotency_key": "TEST-A02-z"})
    assert r.status_code == 402 and r.json()["code"] == "out_of_credits" and r.json()["button"]["page"] == "/credits"
    assert _model == [] and _spent(ten, t0)["n"] == 0


def test_no_ai_pack_is_not_charged(app, boss, monkeypatch):
    def down(*a, **k): raise RuntimeError("model off")
    monkeypatch.setattr(llm, "chat", down)
    c, ten = owner(app)
    t0 = time.time() - 0.01
    b = c.post(f"{O}/board-pack/generate", json={"idempotency_key": "TEST-A02-n"}).json()
    assert not b["empty"] and b["charged"] == 0 and _spent(ten, t0)["s"] == 0
