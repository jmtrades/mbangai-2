"""F-100 rest: a member can cancel an account deletion request for 7 days (nothing is erased before that), asking twice never files
two requests, and the platform owner sees every request in a deletion queue (client workspaces and demo owners can't)."""
import time
import pytest
from operator_ai import db, tenancy, office
from tests.test_api_exec import app, owner  # noqa: F401

O = "/api/office"
PHRASE = {"confirm": "DELETE MY ACCOUNT"}


def test_request_shows_window_and_cancel_reopens(app, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    r = c.post(O + "/workspace-data/delete-account", json=PHRASE).json()
    assert r["pending"]["can_cancel"] and "cancel here until" in r["message"]
    again = c.post(O + "/workspace-data/delete-account", json=PHRASE).json()
    assert again["code"] == r["code"] and "already requested" in again["message"]   # never two requests
    st = c.get(O + "/workspace-data").json()
    assert st["pending_delete"]["code"] == r["code"]
    x = c.post(O + "/workspace-data/delete-account/cancel", json={"code": r["code"]})
    assert x.status_code == 200 and x.json()["cancelled"], x.text
    assert c.get(O + "/workspace-data").json()["pending_delete"] is None
    assert c.post(O + "/workspace-data/delete-account/cancel", json={}).status_code == 404   # nothing left to cancel
    with db.use(db.DB):
        assert db.q("SELECT status FROM data_deletion_requests WHERE code=?", (r["code"],), one=True)["status"] == "cancelled"
    assert tenancy.get(tid)["status"] == "active"


def test_cancel_after_seven_days_is_refused(app, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    code = c.post(O + "/workspace-data/delete-account", json=PHRASE).json()["code"]
    with db.use(db.DB):
        db.x("UPDATE data_deletion_requests SET created=? WHERE code=?", (time.time() - 8 * 86400, code))
    r = c.post(O + "/workspace-data/delete-account/cancel", json={"code": code})
    assert r.status_code == 400 and "cancel window ended" in r.text


def test_suspended_request_is_reopened_by_cancel(app, monkeypatch):
    c, tid = owner(app)
    monkeypatch.setenv("OPERATOR_VIKTOR_WIPE", "1")
    r = c.post(O + "/workspace-data/delete-account", json=PHRASE).json()
    assert r["suspended"] and tenancy.get(tid)["status"] == "suspended"
    out = office.cancel_delete({"username": "owner", "role": "owner"}, r["code"], True)   # platform owner, from the queue
    assert out["cancelled"] and tenancy.get(tid)["status"] == "active"


def test_queue_lists_requests_and_is_owner_workspace_only(app, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    code = c.post(O + "/workspace-data/delete-account", json=PHRASE).json()["code"]
    r = c.get(O + "/deletion-requests")   # a member workspace never sees the queue; L-09 corrected: a plain note (200), not a 403 box
    assert r.status_code == 200 and r.json()["requests"] == [] and r.json()["available"] is False
    with db.use(db.DB):
        q = office.deletion_queue()
    row = next(x for x in q["requests"] if x["code"] == code)
    assert row["status"] == "pending" and row["in_cancel_window"] and not row["overdue"] and row["due"] and q["pending"] >= 1


def test_platform_owner_queue_route():
    from fastapi.testclient import TestClient
    from operator_ai.app import app as real_app
    from operator_ai import auth
    c = TestClient(real_app); c.__enter__()
    with db.use(db.DB):
        try: auth.create_user("owner-f100", "owner", "Owner", pw="owner-f100-pw-1", demo=False)
        except Exception: pass
    assert c.get(O + "/deletion-requests").status_code == 401
    assert c.post("/api/auth/login", json={"username": "owner-f100", "password": "owner-f100-pw-1"}).status_code == 200
    r = c.get(O + "/deletion-requests")
    assert r.status_code == 200 and {"requests", "pending", "overdue", "cancel_days"} <= set(r.json()), r.text
    assert c.post(O + "/deletion-requests/cancel", json={"code": "WDNOPE0000"}).status_code == 404
    d = TestClient(real_app); d.__enter__()
    assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    assert d.get(O + "/deletion-requests").status_code == 403   # practice/demo owner: never the real queue
