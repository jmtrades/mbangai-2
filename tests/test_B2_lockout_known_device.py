"""Corrections 67849aa4 section 2 (B2 "lockout as a weapon"): v4 locks a USERNAME after 8 failed tries from any IP and refuses even the
right password while locked, so anyone who knows a member's email could lock them out for 15 minutes, again and again.

The lock stays (v4 B2). The way through, without weakening guessing protection:
- a device that has signed in to that account before carries a known-device cookie (random, stored hashed, per account). From that
  device the account-wide lock does not apply; the device has its own 8-try limit, so the cookie is never an unlimited guessing pass;
- a fresh device still gets 429 while the account is locked, with the right password too;
- the owner is alerted when one username crosses the limit from more than N different addresses.
All local: temp data dir, no network."""
import itertools

import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, buyer
from tests.test_api_exec import app, owner, PW, _n  # noqa: F401

_edge = itertools.count(1)
NEEDS_SESSION = "/api/mbang/exec/areas"   # 401 without a session


def _h(visitor):
    n = next(_edge)
    return {"true-client-ip": visitor, "x-forwarded-for": f"{visitor}, 172.71.{n % 250}.{n % 200 + 1}"}


@pytest.fixture
def member(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("OPERATOR_LOGIN_FAILS_PER_USER", raising=False)
    auth._FAILS.clear(); buyer._RL.clear()
    owner(app)
    name = f"ex-boss-{_n[0]}"
    yield app, name
    auth._FAILS.clear()


def _login(c, name, pw, ip):
    return c.post("/api/auth/login", json={"username": name, "password": pw}, headers=_h(ip))


def _attack(app, name, ip="203.0.113.50", n=8):
    a = TestClient(app)
    codes = [_login(a, name, "wrong-pass-1", ip).status_code for _ in range(n)]
    assert codes == [401] * n, codes
    assert _login(a, name, "wrong-pass-1", ip).status_code == 429
    return a


def _fill_hard(name):
    """t985u: the account's hard ceiling (FAIL_HARD_USER misses from many addresses). Past it every device the account has not signed in on waits."""
    for i in range(auth.FAIL_HARD_USER): auth.note_failure(f"203.0.113.{100 + i}", name)


def test_a_member_locked_by_someone_else_still_signs_in_from_their_known_device(member):
    app, name = member
    home = TestClient(app)
    r = _login(home, name, PW, "198.51.100.10")
    assert r.status_code == 200 and home.cookies.get(auth.DEVICE_COOKIE), "a sign-in marks the device as known"
    home.post("/api/auth/logout")                       # signed out: the known-device cookie is not the session
    assert home.cookies.get(auth.DEVICE_COOKIE) and home.get(NEEDS_SESSION).status_code == 401
    _attack(app, name)                                  # someone else fills the lock from IP A
    first = TestClient(app)                             # t985u: 8 misses from one address no longer refuse the member's first try elsewhere
    assert _login(first, name, PW, "192.0.2.76").status_code == 200
    _fill_hard(name)                                    # guessing spread over many addresses: the account's hard ceiling
    fresh = TestClient(app)
    r = _login(fresh, name, PW, "192.0.2.77")           # a device the account has never used: locked, right password or not
    assert r.status_code == 429 and int(r.headers.get("retry-after", "0")) > 0
    r = _login(home, name, PW, "198.51.100.10")         # the member's own device: through
    assert r.status_code == 200, r.text
    assert home.get(NEEDS_SESSION).status_code == 200
    r = _login(fresh, name, PW, "192.0.2.77")           # the member signing in does not open the door for everyone else
    assert r.status_code == 429


def test_the_known_device_cookie_is_not_a_guessing_pass(member):
    app, name = member
    home = TestClient(app)
    assert _login(home, name, PW, "198.51.100.11").status_code == 200
    home.post("/api/auth/logout")
    codes = [_login(home, name, f"guess-{i}-wrong", "198.51.100.11").status_code for i in range(9)]
    assert codes == [401] * 8 + [429], codes            # the device has the same 8-try limit
    assert _login(home, name, PW, "198.51.100.11").status_code == 429
    # moving the cookie to another address does not reset its count
    assert _login(home, name, PW, "198.51.100.99").status_code == 429


def test_a_device_cookie_only_counts_for_its_own_account_and_cannot_be_forged(member):
    app, name = member
    owner(app)
    other = f"ex-boss-{_n[0]}"
    dev = TestClient(app)
    assert _login(dev, other, PW, "198.51.100.12").status_code == 200   # this device is known for `other`, not for `name`
    _fill_hard(name)
    assert _login(dev, name, PW, "198.51.100.12").status_code == 429
    forged = TestClient(app); forged.cookies.set(auth.DEVICE_COOKIE, "A" * 43)
    assert _login(forged, name, PW, "198.51.100.13").status_code == 429
    assert not auth.device_known(name, "A" * 43) and not auth.device_known(name, "") and not auth.device_known(name, None)
    assert not auth.device_known(name, "x" * 5000)


def test_keep_me_signed_in_off_leaves_nothing_that_outlives_the_browser(member):
    """Full-suite red at 74f8e6e8 (test_ux1_auth): the device mark was always persistent, so a sign-in on a shared computer with
    "keep me signed in" off still left a 180-day cookie behind."""
    app, name = member
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": PW, "remember": False}, headers=_h("198.51.100.15"))
    assert r.status_code == 200 and auth.DEVICE_COOKIE in r.headers["set-cookie"]
    assert "max-age" not in r.headers["set-cookie"].lower() and "expires" not in r.headers["set-cookie"].lower()
    c2 = TestClient(app)
    r = c2.post("/api/auth/login", json={"username": name, "password": PW}, headers=_h("198.51.100.16"))
    assert f"max-age={auth.DEVICE_TTL}" in r.headers["set-cookie"].lower()


def test_a_wrong_password_never_marks_a_device_as_known(member):
    app, name = member
    c = TestClient(app)
    assert _login(c, name, "wrong-pass-1", "198.51.100.14").status_code == 401
    assert not c.cookies.get(auth.DEVICE_COOKIE)


def test_owner_is_alerted_when_one_username_is_locked_from_many_addresses(member, monkeypatch):
    app, name = member
    from operator_ai import ops_alerts
    got = []
    monkeypatch.setattr(ops_alerts, "alert", lambda key, text, now=None: got.append((key, text)) or {"sent": [], "skipped": None})
    monkeypatch.setattr(auth, "LOCK_ALERT_IPS", 3)
    a = TestClient(app)
    for i in range(8):                                  # 8 failures spread over 4 addresses: over the limit from more than 3
        assert _login(a, name, "wrong-pass-1", f"203.0.113.{60 + i % 4}").status_code == 401
    assert _login(a, name, "wrong-pass-1", "203.0.113.60").status_code == 429
    assert len(got) >= 1 and got[0][0].startswith("login_lock:"), got
    assert name not in got[0][0] and name not in got[0][1], "the alert never carries the full sign-in name"
    assert "4 different addresses" in got[0][1], got[0][1]


def test_no_alert_for_one_person_mistyping_their_own_password(member, monkeypatch):
    app, name = member
    from operator_ai import ops_alerts
    got = []
    monkeypatch.setattr(ops_alerts, "alert", lambda key, text, now=None: got.append((key, text)) or {"sent": [], "skipped": None})
    _attack(app, name, ip="203.0.113.70")
    assert got == []
