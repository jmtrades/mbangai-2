"""Corrections 67849aa4 section 2 (B2), the known-device follow-up: a password reset is what a member does when a device or a
password is lost. It already signs every session out; it must also forget the account's known devices, or a lost laptop would keep
its way round the account lock after the reset. Removing a member forgets theirs too. All local, no network."""
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "launch-test-password-1"


@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_b2_reset.db")
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-b2r", "owner", "Owner", pw="owner-b2r-pw-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-b2r", "password": "owner-b2r-pw-1"}).status_code == 200
    r = owner.post("/api/buyers/community", json={"max_uses": 5, "days": 7, "note": "b2 reset"})
    assert r.status_code == 200, r.text
    yield {"app": app, "owner": owner, "code": r.json()["code"]}


def _member(env, user):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    r = c.post("/api/signup", json={"invite": env["code"], "business": f"{user} Biz", "display": user, "username": user, "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return r.json()["recovery_code"]


def test_a_password_reset_forgets_every_known_device(env):
    from operator_ai import auth
    rc = _member(env, "member-b2r-one")
    laptop = TestClient(env["app"]); laptop.__enter__()
    assert laptop.post("/api/auth/login", json={"username": "member-b2r-one", "password": PW}).status_code == 200
    tok = laptop.cookies.get(auth.DEVICE_COOKIE)
    assert tok and auth.device_known("member-b2r-one", tok)
    x = TestClient(env["app"]); x.__enter__()
    ok = x.post("/api/auth/reset", json={"username": "member-b2r-one", "code": rc, "password": "brand-new-password-1"})
    assert ok.status_code == 200, ok.text
    assert not auth.device_known("member-b2r-one", tok), "the lost laptop keeps its way round the account lock after a reset"
    # the next completed sign-in marks a device again
    assert laptop.post("/api/auth/login", json={"username": "member-b2r-one", "password": "brand-new-password-1"}).status_code == 200
    assert auth.device_known("member-b2r-one", laptop.cookies.get(auth.DEVICE_COOKIE))


def test_a_wrong_reset_code_forgets_nothing(env):
    from operator_ai import auth
    _member(env, "member-b2r-two")
    dev = TestClient(env["app"]); dev.__enter__()
    assert dev.post("/api/auth/login", json={"username": "member-b2r-two", "password": PW}).status_code == 200
    tok = dev.cookies.get(auth.DEVICE_COOKIE)
    x = TestClient(env["app"]); x.__enter__()
    assert x.post("/api/auth/reset", json={"username": "member-b2r-two", "code": "RC-wrong", "password": "brand-new-password-1"}).status_code == 403
    assert auth.device_known("member-b2r-two", tok), "anyone could wipe a member's known devices by guessing a code"


def test_a_signed_in_member_signing_in_again_still_gets_a_session(env):
    """A guard, not the reproduction (this passed before the fix: the sign-in path is not bound to the member workspace). The red
    was tests/test_addendum_g_sales.py::test_g22_settings_api_validates_the_cadence at 74f8e6e8 and the helper test below: rewritten
    member answers copied headers through a dict, so a second Set-Cookie (known device) replaced the session cookie."""
    from operator_ai import auth
    _member(env, "member-b2r-three")
    c = TestClient(env["app"]); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "member-b2r-three", "password": PW}).status_code == 200
    assert (c.get("/api/me").json() or {}).get("user")
    r = c.post("/api/auth/login", json={"username": "member-b2r-three", "password": PW})   # the request carries a member session
    assert r.status_code == 200
    names = sorted(v.split("=", 1)[0] for k, v in r.headers.multi_items() if k.lower() == "set-cookie")
    assert names == sorted(["opai_session", auth.DEVICE_COOKIE]), names
    assert (c.get("/api/me").json() or {}).get("user"), "signed out by their own sign-in"


def test_rebuilt_answers_keep_every_repeated_header():
    from starlette.responses import Response
    from operator_ai import app as A
    src = Response(b'{"a": 1}', media_type="application/json")
    src.set_cookie("one", "1"); src.set_cookie("two", "2"); src.headers["x-keep"] = "yes"
    out = A._rebuilt(src, b'{"a": 2}', "application/json")
    cookies = [v.decode().split("=", 1)[0] for k, v in out.raw_headers if k == b"set-cookie"]
    assert cookies == ["one", "two"] and out.headers["x-keep"] == "yes"
    assert out.headers["content-length"] == "8" and out.headers["content-type"].startswith("application/json")
    assert [k for k, _ in out.raw_headers].count(b"content-length") == 1 and [k for k, _ in out.raw_headers].count(b"content-type") == 1
    same = A._rebuilt(src, b"abc", None)   # media_type None: the original content type is kept
    assert same.headers["content-type"].startswith("application/json") and same.headers["content-length"] == "3"
