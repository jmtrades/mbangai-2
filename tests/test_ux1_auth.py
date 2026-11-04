"""ux1 door: sign up with just name + email + password + invite code, sign in with the email in any case, keep-me-signed-in off
gives a browser-session cookie, email-free reset by email, friendly errors. Run on its own."""
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "Door-test-pw-9"

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_ux1auth.db")
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-ux1", "owner", "Owner", pw="owner-ux1-pw-12", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-ux1", "password": "owner-ux1-pw-12"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 20, "days": 7, "note": "ux1"}).json()["code"]
    yield {"app": app, "code": code}

def _c(env):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__(); return c

def _signup(env, **kw):
    body = {"invite": env["code"], "display": "Jane Doe", "email": "jane@shop.example", "password": PW, "accept_terms": True}
    body.update(kw); c = _c(env); return c, c.post("/api/signup", json=body)

def test_email_signup_no_business_no_username(env):
    c, r = _signup(env)
    assert r.status_code == 200, r.text
    assert r.json()["recovery_code"].startswith("RC-") and r.json()["tenant"]["name"] == "Jane's business"
    me = c.get("/api/me").json(); assert me["user"]["username"] == "jane@shop.example"
    _, again = _signup(env, display="Other")
    assert again.status_code == 409 and "Sign in instead" in again.json()["detail"]

def test_signin_with_email_any_case_and_remember(env):
    c = _c(env)
    r = c.post("/api/auth/login", json={"username": "  Jane@Shop.Example ", "password": PW})
    assert r.status_code == 200, r.text
    assert "max-age" in r.headers["set-cookie"].lower()
    c2 = _c(env)
    r2 = c2.post("/api/auth/login", json={"username": "jane@shop.example", "password": PW, "remember": False})
    assert r2.status_code == 200 and "max-age" not in r2.headers["set-cookie"].lower()
    assert c2.get("/api/me").json()["user"]["username"] == "jane@shop.example"
    assert _c(env).post("/api/auth/login", json={"username": "jane@shop.example", "password": "nope-nope-nope"}).status_code == 401

def test_clear_errors(env):
    for kw, needle in ((dict(email="not-an-email", display="X"), "valid email"),
                       (dict(email="b@shop.example", password="short"), "at least 10"),
                       (dict(email="c@shop.example", password="aaaaaaaaaaaa"), "too easy"),
                       (dict(email="d@shop.example", display=""), "your name"),
                       (dict(email="e@shop.example", accept_terms=False), "terms"),
                       (dict(email="f@shop.example", invite=""), "invite code")):
        _, r = _signup(env, **kw)
        assert r.status_code == 400 and needle in r.json()["detail"], (kw, r.text)
    _, r = _signup(env, email="g@shop.example", invite="JOIN-wrong")
    assert r.status_code == 403

def test_reset_by_email(env):
    c, r = _signup(env, email="reset@shop.example", display="Rae")
    rc = r.json()["recovery_code"]
    r2 = _c(env).post("/api/auth/reset", json={"email": "Reset@Shop.example", "code": rc, "password": "Brand-new-pw-7"})
    assert r2.status_code == 200, r2.text
    assert _c(env).post("/api/auth/login", json={"username": "reset@shop.example", "password": "Brand-new-pw-7"}).status_code == 200

def test_classic_username_still_works(env):
    c, r = _signup(env, email="", username="classic-user", display="Cal")
    assert r.status_code == 200, r.text
    assert _c(env).post("/api/auth/login", json={"username": "classic-user", "password": PW}).status_code == 200
