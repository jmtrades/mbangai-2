"""Live bug 16 Nov (ref b525e7e6): a fresh email sign-up, link opened, "Create my workspace" -> 500.
Repro with fakes only: DEV mail transport (local outbox file), TestClient, no network, no email, no spend. Run on its own."""
import json, os, re, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "b525-repro-Password-77"
SENT = []
TOKEN_RX = re.compile(r"\b(SU|PR)-[A-Za-z0-9_-]{20,}")

@pytest.fixture(scope="module")
def env():
    os.environ["OPERATOR_SIGNUP_MAIL"] = "provider"
    os.environ["OPERATOR_ENV"] = "production"
    from operator_ai import signup_mail
    signup_mail.set_provider(lambda kind, to, link, hint="": (SENT.append((kind, to, link)) or {"delivered": True, "accepted": True}))
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_b525.db")
    from operator_ai.app import app
    from operator_ai import auth; auth.COOKIE_SECURE = False   # P1-SEC-1: production makes cookies Secure; TestClient talks plain http
    boot = TestClient(app, raise_server_exceptions=True); boot.__enter__()
    yield {"app": app}
    os.environ.pop("OPERATOR_SIGNUP_MAIL", None); os.environ.pop("OPERATOR_ENV", None)
    from operator_ai import signup_mail; signup_mail.set_provider(None)

def _c(env):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"], raise_server_exceptions=True); c.__enter__(); return c

def _token(email):
    rows = [x for x in SENT if x[1] == email and x[0] == "signup"]; assert rows, "no signup mail handed to the fake provider"
    return TOKEN_RX.search(rows[-1][2]).group(0)

@pytest.mark.parametrize("email,display,business", [
    ("ramseyoperator+b525a@gmail.com", "Ramsey", None),
    ("ramseyoperator+b525b@gmail.com", "Ramsey", "Ramsey Test Co"),
])
def test_door_signup_link_then_create_workspace(env, email, display, business):
    body = {"email": email, "display": display, "accept_terms": True}
    if business: body["business"] = business
    r = _c(env).post("/api/signup/start", json=body); assert r.status_code == 200, r.text
    c = _c(env)
    v = c.post("/api/signup/verify", json={"token": _token(email), "password": PW})
    assert v.status_code == 200, v.text
    assert v.json()["recovery_code"].startswith("RC-")
    me = c.get("/api/me"); assert me.status_code == 200, me.text
    assert me.json()["user"]["username"] == email

@pytest.mark.parametrize("pw", ["Kq7#mZp2xT", "Kq7#mZp2xTw"])   # 10 and 11 characters: the door's own minimum is 10
def test_ten_character_password_creates_the_workspace_not_a_500(env, pw):
    """The live cause: the door allows 10+, tenancy.provision demanded 12+ and raised -> 500 'Create my workspace'."""
    from operator_ai import tenancy
    email = f"ramseyoperator+b525pw{len(pw)}@gmail.com"
    before = len(tenancy.all_tenants())
    r = _c(env).post("/api/signup/start", json={"email": email, "display": "Ramsey", "accept_terms": True}); assert r.status_code == 200, r.text
    c = _c(env)
    v = c.post("/api/signup/verify", json={"token": _token(email), "password": pw})
    assert v.status_code == 200, v.text
    assert c.get("/api/me").json()["user"]["username"] == email
    assert len(tenancy.all_tenants()) == before + 1

def test_short_owner_password_refused_before_any_row_is_written(env):
    from operator_ai import tenancy
    before = len(tenancy.all_tenants())
    with pytest.raises(tenancy.TenantError): tenancy.provision("b525-orphan-check", "Orphan Co", kind="client", owner_username="x@example.com", owner_password="short")
    assert tenancy.get("b525-orphan-check") is None and len(tenancy.all_tenants()) == before
