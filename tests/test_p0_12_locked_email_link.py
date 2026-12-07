"""Launch day P0-12 (b): the emailed link is the way back in while an account is locked.

Anyone who knows a member's email can fill the account-wide sign-in lock (8 wrong tries, any address). The member's known devices
already get through (tests/test_B2_lockout_known_device.py). A member on a NEW device has the emailed link: it proves the mailbox, so
  - asking for it and using it both work while the account is locked,
  - using it signs that browser in, clears the lock, and marks the browser as a known device,
  - so when the guessing starts again and the lock refills, that browser still signs in; a fresh device still gets 429.
The link never weakens guessing: without the mailbox there is no token, and a wrong token is a 403.
Mail runs on the DEV transport (a local outbox file; nothing leaves the machine)."""
import itertools

import pytest

from operator_ai import auth, buyer
from tests.test_signup_nocode import env, _c, _signup, _token_from_outbox, PW  # noqa: F401

_edge = itertools.count(1)
NEW_PW = "Back-in-by-mail-pw-7"


def _h(visitor):
    n = next(_edge)
    return {"true-client-ip": visitor, "x-forwarded-for": f"{visitor}, 172.71.{n % 250}.{n % 200 + 1}"}


@pytest.fixture
def locked(env, monkeypatch):  # noqa: F811
    """A member whose account has just been locked by 8 wrong passwords from a stranger's address."""
    email = f"p012-{next(_edge)}@shop.example"
    _signup(env, email)
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("OPERATOR_LOGIN_FAILS_PER_USER", raising=False)
    auth._FAILS.clear(); buyer._RL.clear()
    _guess(env, email, "203.0.113.50"); _fill_hard(email)
    yield env, email
    auth._FAILS.clear()


def _fill_hard(email):
    """t985u: 8 misses lock one address + account pair; the account-wide lock for new devices is the hard ceiling."""
    for i in range(auth.FAIL_HARD_USER): auth.note_failure(f"203.0.113.{100 + i}", email)


def _guess(env, email, ip, n=8):
    for i in range(n):
        r = _c(env).post("/api/auth/login", json={"username": email, "password": f"wrong-guess-{i}"}, headers=_h(ip))
        assert r.status_code in (401, 429), r.text


def _login(c, email, pw, ip):
    return c.post("/api/auth/login", json={"username": email, "password": pw}, headers=_h(ip))


def test_the_account_is_locked_for_a_fresh_device_even_with_the_right_password(locked):
    env, email = locked
    r = _login(_c(env), email, PW, "198.51.100.7")
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_the_emailed_link_works_while_locked_and_signs_the_browser_in(locked):
    env, email = locked
    r = _c(env).post("/api/auth/reset/start", json={"email": email}, headers=_h("198.51.100.7"))
    assert r.status_code == 200 and r.json().get("ok") is True, r.text
    tok = _token_from_outbox(email, "reset")
    x = _c(env)
    ok = x.post("/api/auth/reset/verify", json={"token": tok, "password": NEW_PW}, headers=_h("198.51.100.7"))
    assert ok.status_code == 200 and ok.json()["signed_in"] is True, ok.text
    assert x.get("/api/me").json()["user"]["username"] == email
    # the mailbox was proved, so the lock is gone: the member's other new devices sign in with the new password
    assert _login(_c(env), email, NEW_PW, "198.51.100.8").status_code == 200


def test_the_browser_that_used_the_link_is_a_known_device_afterwards(locked):
    env, email = locked
    _c(env).post("/api/auth/reset/start", json={"email": email}, headers=_h("198.51.100.7"))
    tok = _token_from_outbox(email, "reset")
    x = _c(env)
    ok = x.post("/api/auth/reset/verify", json={"token": tok, "password": NEW_PW}, headers=_h("198.51.100.7"))
    assert ok.status_code == 200
    sc = [v for k, v in ok.headers.multi_items() if k.lower() == "set-cookie" and v.startswith(auth.DEVICE_COOKIE + "=")]
    assert len(sc) == 1 and "httponly" in sc[0].lower() and "samesite=lax" in sc[0].lower(), sc
    assert x.post("/api/auth/logout").status_code == 200
    _guess(env, email, "203.0.113.51"); _fill_hard(email)   # the guessing starts again and refills the lock
    assert _login(_c(env), email, NEW_PW, "198.51.100.9").status_code == 429, "a fresh device is still locked out"
    back = _login(x, email, NEW_PW, "198.51.100.7")
    assert back.status_code == 200, back.text
    assert x.get("/api/me").json()["user"]["username"] == email


def test_a_reset_forgets_older_devices_but_keeps_the_one_that_reset(locked):
    """64acd678 made a reset forget every known device (a stolen laptop loses its way round the lock). The resetting browser is the
    one device that just proved the mailbox, so it alone is known afterwards."""
    env, email = locked
    auth._FAILS.clear()
    old = _c(env)
    assert _login(old, email, PW, "198.51.100.20").status_code == 200   # an older known device
    assert old.cookies.get(auth.DEVICE_COOKIE)
    _c(env).post("/api/auth/reset/start", json={"email": email}, headers=_h("198.51.100.7"))
    x = _c(env)
    assert x.post("/api/auth/reset/verify", json={"token": _token_from_outbox(email, "reset"), "password": NEW_PW},
                  headers=_h("198.51.100.7")).status_code == 200
    assert auth.device_known(email, x.cookies.get(auth.DEVICE_COOKIE)) is True
    assert auth.device_known(email, old.cookies.get(auth.DEVICE_COOKIE)) is False


def test_the_link_is_no_way_round_for_a_guesser(locked):
    env, email = locked
    for bad in ("PR-" + "a" * 30, "PR-" + "b" * 43):
        r = _c(env).post("/api/auth/reset/verify", json={"token": bad, "password": NEW_PW}, headers=_h("203.0.113.50"))
        assert r.status_code in (400, 403), r.text
    assert _login(_c(env), email, PW, "198.51.100.7").status_code == 429, "still locked: nothing was proved"


def test_two_factor_accounts_are_not_signed_in_or_marked_by_the_link(locked, monkeypatch):
    """A reset never skips the second factor (master e3): no session, so no known-device mark either."""
    env, email = locked
    from operator_ai import mfa
    monkeypatch.setattr(mfa, "enabled", lambda u: True)
    _c(env).post("/api/auth/reset/start", json={"email": email}, headers=_h("198.51.100.7"))
    x = _c(env)
    ok = x.post("/api/auth/reset/verify", json={"token": _token_from_outbox(email, "reset"), "password": NEW_PW}, headers=_h("198.51.100.7"))
    assert ok.status_code == 200 and ok.json()["signed_in"] is False
    assert not [v for k, v in ok.headers.multi_items() if k.lower() == "set-cookie" and v.startswith(auth.DEVICE_COOKIE + "=")]
