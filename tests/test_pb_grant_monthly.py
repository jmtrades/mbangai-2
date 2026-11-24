"""MASTER_FINAL PART 4 group 4b: the free monthly allowance as a recurring owner grant (section 4.2).

P-02 test_grant_monthly_recurrence: one lot per (grant, member, cycle), even with 20 concurrent applications at a cycle rollover;
     it expires at that cycle's end; nothing rolls over.
P-03 test_grant_owner_only: members get 403 on every grant route; creating one is audited.
Plus: applies_to programme_members, the owner template (not created by default), and the exposure in USD before confirming.
CONTROLLED: temp registry and tenants, billing v2 (test default), no network, no Stripe."""
import threading

import pytest

from operator_ai import credit_grants as G, credits, price_book, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    G.init()
    G._reg("UPDATE credit_grants SET active=0", write=True)
    yield
    G._reg("UPDATE credit_grants SET active=0", write=True)


def _lots(ten, now):
    from operator_ai import credit_lots as L
    with tenancy.use(ten), L.txn() as cx: return [x for x in L._open_lots(cx, now) if x["source"] == "launch"]


def test_grant_monthly_recurrence(app, boss):
    if not credits._v2(): pytest.skip("lot expiry is a billing v2 feature")
    c, ten = owner(app)
    g = G.create("TEST DELETE ME monthly", 6500, applies_to="list", members=[ten], recurrence="monthly", by="test")
    assert g["recurrence"] == "monthly" and g["expires_at"] is None
    cs, ce = G.cycle(ten)
    assert cs <= __import__("time").time() < ce
    out = []
    ts = [threading.Thread(target=lambda: out.append(G.apply_for(ten))) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(out) == 6500 and G.apply_for(ten) == 0                     # once in this cycle, even with 20 at once
    lots = _lots(ten, cs + 1)
    assert len(lots) == 1 and lots[0]["remaining"] == 6500 and abs(lots[0]["expires_at"] - ce) < 2   # ends with the cycle
    # next cycle: 20 concurrent rollovers give exactly one new lot; the old one is gone (no rollover)
    nxt = ce + 60
    cs2, ce2 = G.cycle(ten, now=nxt)
    assert abs(cs2 - ce) < 2 and ce2 > cs2
    out = []
    ts = [threading.Thread(target=lambda: out.append(G.apply_for(ten, now=nxt))) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(out) == 6500 and G.apply_for(ten, now=nxt) == 0
    lots2 = _lots(ten, nxt)
    assert len(lots2) == 1 and lots2[0]["remaining"] == 6500 and abs(lots2[0]["expires_at"] - ce2) < 2
    n = G._reg("SELECT COUNT(*) n FROM credit_grant_cycles WHERE grant_id=? AND tenant_id=?", (g["id"], ten), one=True)["n"]
    assert n == 2
    v = G.member_view(ten, now=nxt)
    assert v and "6,500" in v["label"] and "this month" in v["label"]
    G.set_active(g["id"], False)


def test_one_off_grant_unchanged(app, boss):
    """recurrence 'none' (the default) still applies once per member, ever."""
    c, ten = owner(app)
    g = G.create("TEST DELETE ME once", 300, applies_to="list", members=[ten], expires_days=30, by="test")
    assert g["recurrence"] == "none"
    assert G.apply_for(ten) == 300 and G.apply_for(ten, now=G.cycle(ten)[1] + 60) == 0
    G.set_active(g["id"], False)


def test_programme_members_only(app, boss):
    c1, t1 = owner(app); c2, t2 = owner(app)
    tenancy.reg_exec("CREATE TABLE IF NOT EXISTS programme_marks(tid TEXT PRIMARY KEY, on_ INTEGER)", write=True)
    tenancy.reg_exec("INSERT OR REPLACE INTO programme_marks(tid, on_) VALUES(?,1)", (t1,), write=True)
    tenancy.reg_exec("INSERT OR REPLACE INTO programme_marks(tid, on_) VALUES(?,0)", (t2,), write=True)
    g = G.create("TEST DELETE ME prog", 100, applies_to="programme_members", recurrence="monthly", by="test")
    assert G.apply_for(t1) == 100 and G.apply_for(t2) == 0
    G.set_active(g["id"], False)


def test_validation():
    with pytest.raises(ValueError): G.create("x", 10, applies_to="list", members=["a"], recurrence="weekly", by="test")
    with pytest.raises(ValueError): G.create("x", 10, applies_to="list", members=["a"], recurrence="monthly", expires_days=10, by="test")


def test_template_not_created_by_default_and_exposure_in_usd(app, boss):
    t = G.TEMPLATES["free_monthly_allowance"]
    assert t["amount"] == 6500 and t["recurrence"] == "monthly" and t["applies_to"] == "programme_members"
    assert not [g for g in G.listing() if g["active"] and g["recurrence"] == "monthly" and g["applies_to"] == "programme_members"]
    c, ten = owner(app)
    g = G.create("TEST DELETE ME exp", 6500, applies_to="list", members=[ten], recurrence="monthly", by="test")
    e = G.exposure(g)
    assert e["eligible_now"] == 1 and e["per"] == "month"
    assert e["worst_case_usd"] == pytest.approx(6500 * price_book.worst_credit_usd(), abs=0.01)
    G.set_active(g["id"], False)


def test_grant_owner_only(app, boss):
    c, ten = owner(app)   # a member workspace owner
    body = {"name": "x", "amount": 6500, "applies_to": "programme_members", "recurrence": "monthly"}
    for m, p, j in (("GET", "/api/owner/credit-grants", None), ("POST", "/api/owner/credit-grants", body),
                    ("POST", "/api/owner/credit-grants/preview", body), ("GET", "/api/owner/credit-grants/templates", None)):
        assert c.request(m, p, json=j).status_code == 403, (m, p)
    r = boss.get("/api/owner/credit-grants/templates"); assert r.status_code == 200 and "free_monthly_allowance" in r.json()["templates"]
    r = boss.post("/api/owner/credit-grants/preview", json=body); assert r.status_code == 200, r.text
    assert r.json()["exposure"]["per"] == "month" and "worst_case_usd" in r.json()["exposure"]
    r = boss.post("/api/owner/credit-grants", json={**body, "name": "TEST DELETE ME api", "applies_to": "list", "members": [ten]})
    assert r.status_code == 200 and r.json()["grant"]["recurrence"] == "monthly", r.text
    from operator_ai import db
    with db.use(db.DB):
        assert db.q("SELECT 1 FROM audit WHERE action='credit_grant_created' AND target=?", (f"credit_grant:{r.json()['grant']['id']}",), one=True)
    G.set_active(r.json()["grant"]["id"], False)
