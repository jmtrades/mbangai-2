"""Owner visibility is a local read, never a payment or a wallet repair."""
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from operator_ai import commas_activity as activity, commas_billing as C, credits, db, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_commas_billing import buy, deliver, event, merchant  # noqa: F401
from tests.test_owner_command import boss  # noqa: F401
from tests.test_owner_command_truth import coach  # noqa: F401


ROUTE = "/api/owner/billing/commas"


def test_owner_membership_activity_is_private_and_read_only(app, boss, coach, merchant, monkeypatch):
    member, tid = owner(app)
    assert TestClient(app).get(ROUTE).status_code in (401, 403)
    assert coach.get(ROUTE).status_code in (403, 404)
    assert member.get(ROUTE).status_code == 402  # before activation the paywall runs first
    purchase = buy(member, merchant, "yearly")
    ref = purchase[1]["metadata"]["mbang_order"]
    assert boss.get(ROUTE).json()["rows"][0]["state"] == "not_confirmed"
    payment = event(purchase)
    assert deliver(app, payment) == "paid"
    assert member.get(ROUTE).status_code in (403, 404)  # even after payment, only the platform owner
    response = boss.get(ROUTE)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    data = response.json()
    assert data["mode"] == "sandbox"
    row = data["rows"][0]
    assert row["state"] == "applied" and row["paid_event"] is True
    assert row["wallet"] == "matched" and row["sku"] == "yearly"
    assert row["until"] == C._access(tid)["expires"]
    assert set(row) == {"workspace", "sku", "created", "state", "paid_event", "wallet", "until", "closed"}
    for secret in (ref, purchase[0], payment["id"], payment["data"]["payment_id"], tid):
        assert secret not in json.dumps(data)
    with tenancy.use(tid):
        db.x("UPDATE credit_wallet SET interval='m',term_end=NULL WHERE id=1")
        before = db.q("SELECT * FROM credit_wallet")
    with monkeypatch.context() as audit:
        def forbidden(*args, **kwargs):
            pytest.fail("Reporting must never contact a provider, sync a payment or refresh a wallet.")
        audit.setattr(C, "_api", forbidden)
        audit.setattr(C, "sync", forbidden)
        audit.setattr(credits, "_wallet", forbidden)
        assert activity.recent()["rows"][0]["wallet"] == "term_mismatch"
    with tenancy.use(tid):
        assert db.q("SELECT * FROM credit_wallet") == before
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET applied=0 WHERE ref=?", (ref,))
    assert boss.get(ROUTE).json()["rows"][0]["state"] == "not_applied"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET env='production' WHERE ref=?", (ref,))
    assert not boss.get(ROUTE).json()["rows"]


def test_unavailable_records_do_not_become_a_false_empty_list(app, boss, monkeypatch):
    def unavailable():
        raise sqlite3.OperationalError("DEMO internal database detail")
    monkeypatch.setattr(activity, "recent", unavailable)
    result = boss.get(ROUTE)
    assert result.status_code == 503 and "internal database detail" not in result.text
