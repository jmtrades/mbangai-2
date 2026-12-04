"""OAB-57 P4 (t932u): owner/admin all-members view counts Whop revenue (estimated from stored webhook records + list prices) beside
Stripe, shows actions per member, and is owner/admin only (admin allowlist OPERATOR_ADMIN_EMAILS empty by default)."""
import json, time, uuid

import pytest
from fastapi.testclient import TestClient

from operator_ai import db, owner_analytics as oa, owner_revenue_whop as W, whop_billing as WB
from tests.test_owner_analytics import app, boss, member  # noqa: F401

ROUTES = ["/api/owner/insights", "/api/owner/insights/members", "/api/owner/insights/members.csv"]


def _seed_whop(tid, tid2=None):
    WB._init()
    now = time.time()
    with db.use(db.DB):
        for t in ("whop_events", "whop_memberships", "whop_credit_pack_orders"):
            db.x(f"DELETE FROM {t}")
        # two successful membership payments for tid (monthly), one ignored (other product), one pack payment
        for i, res in enumerate([{"tenant": tid, "active": True}, {"tenant": tid, "active": True, "changed": False},
                                 {"ignored": "payment.succeeded", "reason": "not the MBang AI product"}, {"pack": True, "tenant": tid}]):
            db.x("INSERT INTO whop_events(event_id,type,ts,result) VALUES(?,?,?,?)", (f"ev_{uuid.uuid4().hex}", "payment.succeeded", now - i, json.dumps(res)))
        db.x("INSERT INTO whop_memberships(membership_id,tenant,email,plan,status,applied,updated) VALUES(?,?,?,?,?,?,?)",
             ("mem_" + uuid.uuid4().hex[:8], tid, "a@example.com", WB.PLAN_MONTHLY, "active", "active", now))
        if tid2:   # a public-page purchase claimed later: membership row, no payment event with that tenant
            db.x("INSERT INTO whop_memberships(membership_id,tenant,email,plan,status,applied,updated) VALUES(?,?,?,?,?,?,?)",
                 ("mem_" + uuid.uuid4().hex[:8], tid2, "b@example.com", WB.PLAN_YEARLY_DEFAULT, "active", "active", now))


def test_whop_membership_payments_estimated_from_list_price(app):
    c, tid = member(app)
    _seed_whop(tid)
    rows = W.whop_rows()
    mem = [r for r in rows if r["kind"].startswith("whop_membership")]
    assert len(mem) == 2 and all(r["tenant"] == tid and r["net_minor"] == 29700 and r["estimated"] for r in mem)


def test_claimed_later_yearly_membership_counted_once(app):
    c, tid = member(app); c2, tid2 = member(app)
    _seed_whop(tid, tid2)
    rows = [r for r in W.whop_rows() if r["tenant"] == tid2]
    assert len(rows) == 1 and rows[0]["net_minor"] == 249700 and rows[0]["kind"] == "whop_membership_yearly"


def test_credit_pack_net_of_clawback(app, monkeypatch):
    c, tid = member(app)
    _seed_whop(tid)
    monkeypatch.setenv("WHOP_CREDIT_PACKS", json.dumps({"plan_packtest1": {"credits": 1000, "price": 50}}))
    with db.use(db.DB):
        db.x("""INSERT INTO whop_credit_pack_orders(purchase_key,event_id,payment_id,membership_id,plan,tenant,email,credits,credited,clawed,status,created)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", ("pk1", "e1", "p1", "", "plan_packtest1", tid, "", 1000, 1000, 250, "refunded", time.time()))
        db.x("""INSERT INTO whop_credit_pack_orders(purchase_key,event_id,payment_id,membership_id,plan,tenant,email,credits,credited,clawed,status,created)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", ("pk2", "e2", "p2", "", "plan_unknownpack", tid, "", 500, 500, 0, "credited", time.time()))
    packs = [r for r in W.whop_rows() if r["kind"] == "whop_credit_pack"]
    by = {r["note"]: r for r in packs}
    assert by["partly refunded"]["net_minor"] == 3750 and by["partly refunded"]["gross_minor"] == 5000
    assert by["pack price not configured"]["net_minor"] == 0


def test_owner_summary_reports_revenue_by_source(app, boss):
    c, tid = member(app)
    _seed_whop(tid)
    j = boss.get("/api/owner/insights?include_test=1").json()
    rbs = j["revenue_by_source"]
    whop = sum(v.get("usd", 0) for v in rbs["whop_estimated"].values())
    assert whop >= 59400
    assert "list prices" in rbs["whop_note"]
    rows = boss.get("/api/owner/insights/members?include_test=1&per=500").json()["rows"]
    me = next(r for r in rows if r["id"] == tid)
    assert me["revenue_by_source"]["usd"]["whop"] == 59400 and "actions" in me


def test_members_get_403_and_admin_allowlist_empty_by_default(app, boss, monkeypatch):
    monkeypatch.delenv("OPERATOR_ADMIN_EMAILS", raising=False)
    assert oa.admin_emails() == set()
    c, tid = member(app)
    for r in ROUTES: assert c.get(r).status_code == 403, r
    assert TestClient(app).get("/api/owner/insights").status_code in (401, 403)
    for r in ROUTES: assert boss.get(r).status_code == 200, r


def test_owner_workspace_non_owner_only_if_allowlisted(app, boss, monkeypatch):
    from operator_ai import auth
    k = uuid.uuid4().hex[:6]; name = f"adm-{k}@example.com"
    with db.use(db.DB):
        auth.create_user(name, "coach", "Admin candidate", pw="admin-candidate-pw-1", demo=False)
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": name, "password": "admin-candidate-pw-1"}).status_code == 200
    monkeypatch.delenv("OPERATOR_ADMIN_EMAILS", raising=False)
    for r in ROUTES: assert c.get(r).status_code == 403, r
    monkeypatch.setenv("OPERATOR_ADMIN_EMAILS", name.upper())
    for r in ROUTES: assert c.get(r).status_code == 200, r
