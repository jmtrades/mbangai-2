"""Master e3 / addendum c87a9f85: two-factor sign-in (TOTP + recovery codes) for members, a real #/security route, wrong codes
rate-limited, a recovery code works once, a password reset never skips the second factor, and the gate later switches call."""
import pathlib
import secrets

import pytest
from fastapi import HTTPException

from operator_ai import auth, mfa

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_totp_matches_rfc6238_vector():
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert mfa.code_at(secret, 59 // 30) == "287082"            # RFC 6238 appendix B, T=59, last 6 digits of 94287082
    assert mfa.code_at(secret, 1111111109 // 30) == "081804"    # T=1111111109 -> 07081804
    assert mfa.match_step(secret, "287082", now=59) == 1 and mfa.match_step(secret, "000000", now=59) is None


def _user(prefix):
    from tests.test_v2 import client
    c = client(None)
    name, pw = f"{prefix}_{secrets.token_hex(3)}", "Correct-Horse-" + secrets.token_hex(4)
    auth.create_user(name, "closer", "MFA test", pw=pw, demo=False)
    return c, name, pw


def _enrol(c, name, pw):
    assert c.post("/api/auth/login", json={"username": name, "password": pw}).status_code == 200
    assert c.get("/api/security/mfa").json() == {"enabled": False, "pending": False, "recovery_left": 0}
    st = c.post("/api/security/mfa/start", json={}).json()
    assert st["uri"].startswith("otpauth://totp/") and len(st["secret"]) >= 16
    assert c.post("/api/security/mfa/confirm", json={"code": "000000" if mfa.now_code(st["secret"]) != "000000" else "111111"}).status_code == 400
    r = c.post("/api/security/mfa/confirm", json={"code": mfa.now_code(st["secret"])}).json()
    assert r["enabled"] and len(r["recovery_codes"]) == 10
    c.post("/api/auth/logout")
    return st["secret"], r["recovery_codes"]


def test_enrol_then_sign_in_asks_for_the_code_and_a_recovery_code_works_once():
    c, name, pw = _user("mfa_e3")
    secret, codes = _enrol(c, name, pw)
    r = c.post("/api/auth/login", json={"username": name, "password": pw})
    assert r.status_code == 401 and "6-digit code" in r.json()["detail"] and r.headers.get("x-mfa-required") == "1"
    assert c.get("/api/security/mfa").status_code == 401   # no session was made
    import time
    step = int(time.time() // mfa.STEP)
    ok = c.post("/api/auth/login", json={"username": name, "password": pw, "code": mfa.code_at(secret, step + 1)})
    assert ok.status_code == 200 and c.get("/api/security/mfa").json()["enabled"]
    c.post("/api/auth/logout")
    # the same code again is a replay
    assert c.post("/api/auth/login", json={"username": name, "password": pw, "code": mfa.code_at(secret, step + 1)}).status_code == 401
    assert c.post("/api/auth/login", json={"username": name, "password": pw, "code": codes[0]}).status_code == 200
    assert c.get("/api/security/mfa").json()["recovery_left"] == 9
    c.post("/api/auth/logout")
    assert c.post("/api/auth/login", json={"username": name, "password": pw, "code": codes[0]}).status_code == 401
    # a wrong password with a right code is still a wrong password
    assert c.post("/api/auth/login", json={"username": name, "password": "nope", "code": codes[1]}).json()["detail"] == "Wrong username or password"


def test_wrong_codes_are_rate_limited():
    c, name, pw = _user("mfa_e3rl")
    _enrol(c, name, pw)
    seen = []
    for _ in range(auth.FAIL_LIMIT + 1):
        seen.append(c.post("/api/auth/login", json={"username": name, "password": pw, "code": "000001"}).status_code)
    assert seen[0] == 401 and seen[-1] == 429


def test_gate_for_later_switches_refuses_without_mfa():
    c, name, pw = _user("mfa_e3gate")
    from operator_ai import db
    u = db.q("SELECT * FROM users WHERE username=?", (name,), one=True)
    with pytest.raises(HTTPException) as e:
        mfa.required(u)
    assert e.value.status_code == 403 and "two-factor" in e.value.detail.lower()


def test_security_route_and_sign_in_forms_exist():
    app = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert '{ key: "security", label: "Security", feature: "security"' in app and 'import("@/views/Security")' in app
    assert '"2fa": ["security"]' in app and "MEMBER_HIDDEN" in app and '"security"' not in app.split("MEMBER_HIDDEN = ")[1].split("\n")[0]
    door = (ROOT / "web" / "src" / "door" / "Door.tsx").read_text(encoding="utf-8")
    assert 'id="si-code"' in door and "6-digit code" in door
    sec = (ROOT / "web" / "src" / "views" / "Security.tsx").read_text(encoding="utf-8")
    assert "/api/security/mfa/start" in sec and "/api/security/mfa/confirm" in sec and "/api/security/mfa/disable" in sec
    assert "security" in auth.ACCESS and auth.ACCESS["security"] == set(auth.ROLES)
    from operator_ai import app as A
    assert A.client_path_ok("/api/security/mfa") and A.client_path_ok("/api/security/mfa/confirm")   # members reach it in their workspace


def test_password_reset_does_not_skip_the_second_factor():
    src = (ROOT / "operator_ai" / "buyer.py").read_text(encoding="utf-8")
    assert src.count("tok = None if _mfa.enabled(u) else auth._session(") == 2 and src.count("if tok: _set_cookie(resp, tok)") == 2


# ---------------------------------------------------------------- master P1-10: last sign-in is recorded on the user row
def test_p110_sign_in_sets_last_login():
    import time
    c, name, pw = _user("p110")
    from operator_ai import db
    t0 = time.time()
    assert c.post("/api/auth/login", json={"username": name, "password": pw}).status_code == 200
    row = db.q("SELECT last_login FROM users WHERE username=?", (name,), one=True)
    assert row["last_login"] and row["last_login"] >= t0 - 1
    src = (ROOT / "operator_ai" / "buyer.py").read_text(encoding="utf-8")
    assert "SELECT MAX(last_login) t FROM users WHERE demo=0" in src
