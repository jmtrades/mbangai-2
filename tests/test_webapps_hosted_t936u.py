"""t936u: member web apps built, changed and published by chat, hosted at /a/<slug>/ on our own server (no outside account)."""
import json, re
import pytest


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path)); monkeypatch.setenv("OPERATOR_ENV", "test"); monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    from operator_ai import agent, db, threads
    monkeypatch.setattr(agent, "_paying", lambda: True)
    threads.init()
    U = {"username": "qa-webapp-t936u", "role": "client"}
    tid = threads.create(U, "QA webapp")
    def turn(text):
        threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        return db.q("SELECT text FROM messages WHERE id=?", (mid,), one=True)["text"]
    return turn, U


def _app(U):
    from operator_ai import webapp_hosted as H
    return H.mine("main", U["username"])[0]


def test_build_edit_publish_by_chat_and_the_hosted_app_works(env):
    turn, U = env
    out = turn("Build me a web app to track clients, bookings and invoices")
    assert "/a/" in out and "private draft" in out and "credits" in out
    assert "Added **Phone number**" in turn("add a phone number field to clients")
    assert "options: lead, booked, client" in turn("add a status field to clients with options lead, booked, client")
    assert "Payments" in turn("add a payments table with amount, paid, notes")
    assert "Removed **Notes**" in turn("remove the notes field from clients")
    assert "QA Client HQ" in turn("rename my app to QA Client HQ")
    h = _app(U)
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    assert c.get(h.url).status_code == 404                     # a draft is private
    assert "is live" in turn("publish my app")
    r = c.get(h.url); assert r.status_code == 200 and "<title>QA Client HQ</title>" in r.text
    api = h.url + "api"
    r = c.post(api + "/auth/signup", json={"email": "qa-user@example.test", "password": "correct horse battery"}); assert r.status_code == 201
    hd = {"authorization": "Bearer " + r.json()["token"]}
    r = c.post(api + "/client", json={"full_name": "QA", "phone_number": "+44 7700 900000", "status": "booked"}, headers=hd); assert r.status_code == 201
    assert c.post(api + "/client", json={"full_name": "QA", "status": "nope"}, headers=hd).status_code == 400
    assert len(c.get(api + "/client", headers=hd).json()["items"]) == 1
    assert c.post(api + "/payment", json={"amount": 99.5, "paid": True}, headers=hd).status_code == 201
    assert c.get(api + "/client").status_code == 401
    r2 = c.post(api + "/auth/signup", json={"email": "other@example.test", "password": "correct horse battery"})
    assert c.get(api + "/client", headers={"authorization": "Bearer " + r2.json()["token"]}).json()["items"] == []   # own rows only
    assert "offline" in turn("take my app offline")
    assert c.get(h.url).status_code == 404
    assert list((h.dir / "versions").glob("app-*.db"))        # every change backed the data up first


def test_edit_keeps_existing_rows_and_new_required_field_does_not_break_old_rows(env):
    turn, U = env
    turn("Build me a web app to track leads")
    from operator_ai import webapp_hosted as H, webapp_preview as PV
    h = _app(U)
    s, j = PV.handle(h, "POST", "auth/signup", None, {"email": "a@example.test", "password": "correct horse battery"})
    hd = "Bearer " + j["token"]
    assert PV.handle(h, "POST", "lead", hd, {"full_name": "Old row"})[0] == 201
    turn("add a budget field to leads")
    turn("remove the stage field from leads")
    h = _app(U)
    s, j = PV.handle(h, "GET", "lead", hd, None, {})
    assert s == 200 and j["items"][0]["full_name"] == "Old row" and "budget" in j["items"][0]
    assert PV.handle(h, "POST", "lead", hd, {"full_name": "New", "budget": 2000})[0] == 201


def test_website_and_funnel_asks_stay_with_their_builders():
    from operator_ai import webapp_chat as W
    for t in ["Build me a website for my gym", "Build me a landing page", "Make me a webinar funnel", "build me a calculator app", "Build me a booking page"]:
        assert not W.is_new(t), t
    for t in ["Build me a web app to track clients", "Create a client portal with logins", "build me a CRM for my leads", "make me an app to manage my bookings"]:
        assert W.is_new(t), t


def test_sign_in_attempts_are_rate_limited():
    from operator_ai import webapp_hosted as H
    assert all(H.rate_ok("aaaaaaaaaaaa", "1.2.3.4", limit=3) for _ in range(3))
    assert not H.rate_ok("aaaaaaaaaaaa", "1.2.3.4", limit=3)
