"""Owner grants from Members must select a single, still-free sign-up."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient


def test_membership_by_login(monkeypatch):
    from operator_ai import auth, buyer, db, paywall
    from operator_ai.app import app

    monkeypatch.setenv("OPERATOR_BILLING_V2", "1")
    monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    buyer.invalidate_overview()
    paywall.invalidate()
    with TestClient(app) as owner, TestClient(app) as first, TestClient(app) as second:
        password = "fictional-pass-739!"
        with db.use(db.DB):
            auth.create_user("access-admin", "owner", "Owner", pw=password, demo=False)
        assert owner.post("/api/auth/login", json={"username": "access-admin", "password": password}).is_success
        code = owner.post("/api/buyers/community", json={"max_uses": 3}).json()["code"]
        a, b = "jane@example.org", "jules@example.org"
        for client, user in [(first, a), (second, b)]:
            resp = client.post("/api/signup", json={"invite": code, "business": "Same Studio",
                               "display": "Creator", "username": user, "password": password, "accept_terms": True})
            assert resp.is_success, resp.text
            assert client.get("/api/membership").json()["active"] is False

        with monkeypatch.context() as m:
            m.setattr(paywall, "tenant_paid", lambda ten: None)
            assert first.get("/api/membership").status_code == 503
            recovery = first.get("/membership")
            assert recovery.status_code == 503 and "Try again" in recovery.text
            assert "Join monthly" not in recovery.text

        def members():
            return {row["owner"]: row for row in owner.get("/api/buyers/overview?include_test=1").json()["members"]}

        rows = members()
        assert rows[a]["plan_id"] == rows[b]["plan_id"] == "free"
        tid = rows[a]["id"]
        url = f"/api/owner/credits/{tid}/plan"
        grant = {"expected_owner": a.upper(), "plan": "membership"}
        assert first.post(url, json=grant).status_code in (401, 402, 403)
        assert owner.post(url, json={**grant, "expected_owner": b}).status_code == 409
        assert owner.post(url, json={**grant, "plan": "free"}).status_code == 409
        assert first.get("/api/membership").json()["active"] is False
        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(lambda _: owner.post(url, json=grant), range(2)))
        assert sorted(r.status_code for r in results) == [200, 409]
        assert next(r for r in results if r.is_success).json()["plan"] == "membership"
        assert owner.post(url, json=grant).status_code == 409
        assert members()[a]["plan_id"] == "membership"
        assert first.get("/api/membership").json()["active"] is True
        assert first.get("/api/buyers/overview").status_code == 403
        assert second.get("/api/membership").json()["active"] is False
        other = rows[b]["id"]
        assert owner.post("/api/buyers/suspend", json={"tid": other}).is_success
        assert members()[b]["status"] == "suspended"
        assert owner.post(f"/api/owner/credits/{other}/plan", json={**grant, "expected_owner": b}).status_code == 409
        assert owner.post("/api/buyers/suspend", json={"tid": other, "resume": True}).is_success
        assert members()[b]["plan_id"] == "free"
