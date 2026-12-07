"""Sweep t981u, auth and first sign-in. Each test fails on the code before the sweep.
- Google sign-in never skips two-factor.
- A wrong two-factor code says it was wrong (and still carries "6-digit code", which the sign-in forms key off).
- /api/join only says "already an account" after a real, unused join code (no probing with a made-up code).
- An emailed sign-up / reset link opens its form even when the browser already has a session.
- A session in use slides forward; an unknown login costs the same hash work as a wrong password.
- Sign-out answers {"ok": true}; the Get started "Later" flag is per account."""
import base64, hashlib, json, os, time, uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

CID = "sweep-client-id.apps.googleusercontent.com"
PW = "Sweep-test-pw-91"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def env():
    keys = ("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_PUBLIC_URL", "OPERATOR_SIGNUP_MAIL")
    old = {k: os.environ.get(k) for k in keys}
    os.environ.update({"OPERATOR_GOOGLE_CLIENT_ID": CID, "OPERATOR_GOOGLE_CLIENT_SECRET": "test-secret-not-real",
                       "OPERATOR_PUBLIC_URL": "https://mbangai.test", "OPERATOR_SIGNUP_MAIL": "dev"})
    os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db, auth
    auth.COOKIE_SECURE = False
    db.DEMO_DB = Path(db.DB).with_name("demo_sweep_auth.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        try: auth.create_user("sweep-auth-owner", "owner", "Owner", pw="owner-sweep-pw-12", demo=False)
        except Exception: pass
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "sweep-auth-owner", "password": "owner-sweep-pw-12"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 50, "days": 7, "note": "sweep"}).json()["code"]
    yield {"app": app, "owner": owner, "code": code}
    for k, v in old.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v


def _c(env, **kw):
    from operator_ai import buyer, auth
    buyer._RL.clear(); auth._FAILS.clear()
    c = TestClient(env["app"], **kw); c.__enter__(); return c


def _email(): return f"sw-{uuid.uuid4().hex[:8]}@shop.example"


def _member(env, email=None):
    email = email or _email(); c = _c(env)
    r = c.post("/api/signup", json={"invite": env["code"], "display": "Sweep Member", "email": email, "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, email


def _mfa_on(c):
    from operator_ai import mfa
    st = c.post("/api/security/mfa/start", json={}).json()
    assert c.post("/api/security/mfa/confirm", json={"code": mfa.now_code(st["secret"])}).status_code == 200
    return st["secret"]


def test_logout_answers_ok(env):
    c, _ = _member(env)
    r = c.post("/api/auth/logout")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert c.get("/api/me").json()["user"] is None


def test_wrong_two_factor_code_says_so(env):
    from operator_ai import mfa
    c, email = _member(env); secret = _mfa_on(c)
    a = _c(env)
    none = a.post("/api/auth/login", json={"username": email, "password": PW})
    assert none.status_code == 401 and none.json()["detail"] == mfa.NEED_CODE
    bad = "000000" if mfa.now_code(secret) != "000000" else "111111"
    wrong = a.post("/api/auth/login", json={"username": email, "password": PW, "code": bad})
    assert wrong.status_code == 401 and wrong.headers.get("x-mfa-required") == "1"
    assert "didn't match" in wrong.json()["detail"] and "6-digit code" in wrong.json()["detail"]
    assert wrong.json()["detail"] != none.json()["detail"]


def _jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


def _google_flow(env, monkeypatch, email):
    import httpx
    st = {}

    class R:
        def __init__(self, code, j): self.status_code, self._j = code, j
        def json(self): return self._j

    def post(url, data=None, **k):
        ch = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        assert ch == st["challenge"]
        return R(200, {"id_token": _jwt({"iss": "https://accounts.google.com", "aud": CID, "exp": time.time() + 600, "nonce": st["nonce"],
                                         "sub": "g-" + email, "email": email, "email_verified": True, "name": "Gee"}), "access_token": "x"})

    monkeypatch.setattr(httpx, "post", post)
    c = _c(env, follow_redirects=False)
    r = c.get("/api/auth/google/start?intent=signin"); assert r.status_code == 302, r.text
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    st.update(challenge=q["code_challenge"], nonce=q["nonce"])
    cb = c.get(f"/api/auth/google/callback?code=fake&state={q['state']}")
    assert cb.status_code == 302, cb.text
    return c, cb


def test_google_sign_in_works_without_two_factor(env, monkeypatch):
    _, email = _member(env)
    c, cb = _google_flow(env, monkeypatch, email)
    assert cb.headers["location"] == "/" and "opai_session=" in cb.headers.get("set-cookie", "")
    assert c.get("/api/me").json()["user"]["username"] == email


def test_google_sign_in_never_skips_two_factor(env, monkeypatch):
    m, email = _member(env); _mfa_on(m)
    c, cb = _google_flow(env, monkeypatch, email)
    assert "google=mfa" in cb.headers["location"] and "signin" in cb.headers["location"]
    assert "opai_session=" not in cb.headers.get("set-cookie", "")
    assert c.get("/api/me").json()["user"] is None
    src = (ROOT / "web/src/door/Door.tsx").read_text(encoding="utf-8")
    assert "mfa: \"This account has two-factor sign-in on." in src   # the door has words for it


def test_join_with_a_made_up_code_does_not_reveal_accounts(env):
    m, email = _member(env)
    tid = m.get("/api/me").json()["tenant"]["id"]
    a = _c(env)
    body = {"code": f"{tid}.not-a-real-code", "accept_terms": True, "display": "A", "password": PW}
    known = a.post("/api/join", json=dict(body, email=email))
    fresh = a.post("/api/join", json=dict(body, email=_email()))
    assert known.status_code == fresh.status_code == 403, (known.text, fresh.text)
    assert known.json() == fresh.json()


def test_mail_link_opens_the_door_even_with_a_live_session(env):
    if not (ROOT / "web/dist/door.html").exists(): pytest.skip("web/dist not built")
    c, _ = _member(env)
    tok = "PR-" + "a" * 32
    plain = c.get("/").text
    linked = c.get(f"/?token={tok}").text
    door = (ROOT / "web/dist/door.html").read_text(encoding="utf-8")
    marker = next(x for x in door.split('"') if "/assets/door-" in x and x.endswith(".js"))
    assert marker not in plain          # signed in: the app
    assert marker in linked             # the emailed link: the form that reads ?token=
    assert marker not in c.get("/?token=nonsense").text


def test_mail_link_helper_is_strict():
    from operator_ai import app as A

    class Rq:
        def __init__(self, path, tok): self.url = type("U", (), {"path": path})(); self.query_params = {"token": tok} if tok else {}
    assert A._mail_link(Rq("/", "SU-" + "b" * 24)) and A._mail_link(Rq("/", "PR-" + "b" * 24))
    assert not A._mail_link(Rq("/", "")) and not A._mail_link(Rq("/", "XX-" + "b" * 24)) and not A._mail_link(Rq("/", "PR-short"))
    assert not A._mail_link(Rq("/api/me", "PR-" + "b" * 24)) and not A._mail_link(None)


def test_a_session_in_use_slides_forward_and_an_idle_one_still_ends(env):
    from operator_ai import auth, db, tenancy
    c, email = _member(env)
    tok = c.cookies.get("opai_session"); ten = tenancy.login_tenant(email)
    old = time.time() - auth.SESSION_TTL + 3600          # one hour left
    with tenancy.use(ten):
        db.x("UPDATE sessions SET created=? WHERE token=?", (old, auth.th(tok)))
    auth._SEEN.clear(); db.sessions_changed() if hasattr(db, "sessions_changed") else None
    assert c.get("/api/me").json()["user"]["username"] == email
    with tenancy.use(ten):
        created = db.q("SELECT created FROM sessions WHERE token=?", (auth.th(tok),), one=True)["created"]
    assert created > time.time() - 120                   # moved to now by use
    with tenancy.use(ten):
        db.x("UPDATE sessions SET created=? WHERE token=?", (time.time() - auth.SESSION_TTL - 60, auth.th(tok)))
    auth._SEEN.clear(); db.sessions_changed() if hasattr(db, "sessions_changed") else None
    assert c.get("/api/me").json()["user"] is None           # idle past the limit: signed out


def test_unknown_login_does_the_same_hash_work(env, monkeypatch):
    from operator_ai import auth, db
    calls = []
    real = auth.checkpw
    monkeypatch.setattr(auth, "checkpw", lambda pw, h: (calls.append(h), real(pw, h))[1])
    with db.use(db.DB):
        assert auth.check("nobody-" + uuid.uuid4().hex, "whatever-pw") is None
    assert len(calls) == 1 and calls[0].split("$")[1] == str(auth.pw_iterations())


def test_get_started_later_flag_is_per_account():
    src = (ROOT / "web/src/components/Welcome.tsx").read_text(encoding="utf-8")
    assert '"onboard_later:" + (me.user?.username' in src and "readLater(laterKey(me))" in src


def test_reset_on_a_two_factor_account_sends_the_member_to_sign_in():
    src = (ROOT / "web/src/door/Door.tsx").read_text(encoding="utf-8")
    assert "rc.signed_in === false" in src and "Go to sign in" in src and "Continue to set-up" not in src
