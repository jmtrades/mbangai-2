"""F-011: Continue with Google (member sign-in / sign-up). A fake Google token endpoint only: httpx.post is replaced, nothing leaves
the machine. Checks: hidden without a client id, redirect_uri from OPERATOR_PUBLIC_URL only, PKCE + state (CSRF), unverified email,
existing member, new member (sign-up button only), owner / reserved address, a different Google account for a known address, and
cross-tenant (a session only ever for the address's own workspace)."""
import base64, hashlib, json, os, time, uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

CID = "test-client-id.apps.googleusercontent.com"


@pytest.fixture(scope="module")
def env():
    old = {k: os.environ.get(k) for k in ("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_PUBLIC_URL", "OPERATOR_SIGNUP_MAIL")}
    os.environ.update({"OPERATOR_GOOGLE_CLIENT_ID": CID, "OPERATOR_GOOGLE_CLIENT_SECRET": "test-secret-not-real",
                       "OPERATOR_PUBLIC_URL": "https://mbangai.test", "OPERATOR_SIGNUP_MAIL": "dev"})
    os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db, auth
    auth.COOKIE_SECURE = False   # P1-SEC-1: an https public URL now makes cookies Secure; TestClient talks plain http to testserver
    db.DEMO_DB = Path(db.DB).with_name("demo_gsi.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        try: auth.create_user("gsi-boss@owner.example", "owner", "Owner by email", pw="owner-gsi-pw-12345", demo=False)
        except Exception: pass
    yield app
    for k, v in old.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v


def _jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


@pytest.fixture
def google(monkeypatch):
    """The fake token endpoint: checks the PKCE verifier against the challenge from /start, then answers with an ID token."""
    import httpx
    st = {"calls": []}

    class R:
        def __init__(self, code, j): self.status_code, self._j = code, j
        def json(self): return self._j

    def post(url, data=None, **k):
        from operator_ai import google_signin as G
        assert url == G.TOKEN_URL, url
        st["calls"].append(data)
        assert data["client_secret"] == "test-secret-not-real" and data["redirect_uri"] == "https://mbangai.test/api/auth/google/callback"
        ch = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        if ch != st["challenge"]: return R(400, {"error": "invalid_grant"})
        c = {"iss": "https://accounts.google.com", "aud": CID, "exp": time.time() + 600, "nonce": st["nonce"], "sub": st.get("sub", "g-1"),
             "email": st["email"], "email_verified": st.get("verified", True), "name": "Gee Tester"}
        c.update(st.get("override", {}))
        return R(200, {"id_token": _jwt(c), "access_token": "x"})

    monkeypatch.setattr(httpx, "post", post)
    return st


def _client(app):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(app, follow_redirects=False); c.__enter__(); return c


def _flow(app, google, email, intent="signup", client=None, state=None, **kw):
    c = client or _client(app)
    r = c.get(f"/api/auth/google/start?intent={intent}")
    assert r.status_code == 302, r.text
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    google.update(email=email, challenge=q["code_challenge"], nonce=q["nonce"], **kw)
    cb = c.get(f"/api/auth/google/callback?code=fake-code&state={state or q['state']}")
    assert cb.status_code == 302, cb.text
    return c, cb.headers["location"], q


def _email(): return f"gsi-{uuid.uuid4().hex[:8]}@shop.example"


def test_highlevel_resume_requires_verified_owner_and_signed_intent(env, google, monkeypatch):
    from operator_ai import mfa, vip_access
    email = "gsi-boss@owner.example"
    monkeypatch.setattr(vip_access, "OWNER_GOOGLE_EMAIL", email)
    c, target, _ = _flow(env, google, _email(), intent="signin-crm")
    assert target == "/#/signin?connect=crm&google=not_here" and "opai_session" not in c.cookies
    c, target, _ = _flow(env, google, email, intent="signin-crm", state="wrong")
    assert "expired" in target and "opai_session" not in c.cookies
    start = c.get("/api/auth/google/start?intent=signin-crm")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    cancelled = c.get("/api/auth/google/callback", params={"error": "access_denied", "state": state})
    assert cancelled.headers["location"] == "/#/signin?connect=crm&google=cancelled" and "opai_session" not in c.cookies
    with monkeypatch.context() as patch:
        patch.setattr(mfa, "enabled", lambda user: True)
        c, target, _ = _flow(env, google, email, intent="signin-crm")
        assert target == "/#/signin?connect=crm&google=mfa" and "opai_session" not in c.cookies
    c, target, _ = _flow(env, google, email, intent="signin-crm")
    assert target == "/oauth/crm/start?area=ghl_full" and "opai_session" in c.cookies
    _, target, _ = _flow(env, google, email, intent="signin&next=//example.invalid")
    assert target == "/"
def _tenants():
    from operator_ai import tenancy
    return {t["id"] for t in tenancy.all_tenants()}


def test_hidden_and_off_without_a_client_id(env, monkeypatch):
    monkeypatch.delenv("OPERATOR_GOOGLE_CLIENT_ID")
    c = _client(env)
    assert c.get("/api/signup/mail").json()["google"] is False
    r = c.get("/api/auth/google/start?intent=signup")
    assert r.status_code == 302 and r.headers["location"].endswith("google=off")


def test_start_uses_public_url_pkce_and_a_state_cookie(env, google):
    c = _client(env)
    assert c.get("/api/signup/mail").json()["google"] is True
    r = c.get("/api/auth/google/start?intent=signin", headers={"host": "evil.example", "x-forwarded-host": "evil.example"})
    loc = urlparse(r.headers["location"]); q = parse_qs(loc.query)
    assert loc.netloc == "accounts.google.com"
    assert q["redirect_uri"] == ["https://mbangai.test/api/auth/google/callback"] and q["scope"] == ["openid email profile"]
    assert q["code_challenge_method"] == ["S256"] and q["state"][0] and q["nonce"][0] and q["client_id"] == [CID]
    sc = r.headers["set-cookie"].lower()
    assert "opai_gstate=" in sc and "httponly" in sc and "path=/api/auth/google" in sc and "samesite=lax" in sc
    assert q["state"][0] not in r.headers["location"].split("state=")[0]


def test_state_mismatch_and_missing_cookie_are_refused(env, google):
    before = _tenants()
    _, loc, _ = _flow(env, google, _email(), state="forged-state")
    assert loc.endswith("google=expired") and google["calls"] == []          # never even exchanged
    c = _client(env)
    r = c.get("/api/auth/google/callback?code=fake-code&state=abc")           # no cookie at all (a CSRF'd callback)
    assert r.headers["location"].endswith("google=expired") and _tenants() == before


def test_unverified_email_is_refused(env, google):
    before = _tenants()
    _, loc, _ = _flow(env, google, _email(), verified=False)
    assert loc.endswith("signup?google=unverified") and _tenants() == before


def test_bad_token_claims_are_refused(env, google):
    for bad in ({"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": time.time() - 5}, {"nonce": "replayed"}):
        _, loc, _ = _flow(env, google, _email(), override=bad)
        assert loc.endswith("google=failed"), bad


def test_new_email_from_sign_up_creates_one_workspace_and_signs_in(env, google):
    from operator_ai import tenancy
    em = _email(); before = _tenants()
    c, loc, _ = _flow(env, google, em, intent="signup")
    assert loc == "/"
    new = _tenants() - before; assert len(new) == 1
    me = c.get("/api/me").json(); assert me["user"]["username"] == em
    assert c.cookies.get("opai_session").startswith(f"T.{list(new)[0]}.")
    assert tenancy.login_tenant(em)["id"] in new
    # signing in again with the same Google account: same workspace, nothing new
    c2, loc2, _ = _flow(env, google, em, intent="signin")
    assert loc2 == "/" and _tenants() - before == new and c2.get("/api/me").json()["user"]["username"] == em


def test_new_email_from_sign_in_creates_nothing(env, google):
    before = _tenants()
    _, loc, _ = _flow(env, google, _email(), intent="signin")
    assert loc.endswith("#/signup?google=no_account") and _tenants() == before


def test_owner_addresses_are_never_linked_or_created(env, google, monkeypatch):
    before = _tenants()
    _, loc, _ = _flow(env, google, "gsi-boss@owner.example")                   # the owner's own login (main database)
    assert loc.endswith("google=not_here") and _tenants() == before
    from operator_ai import action_safety
    monkeypatch.setattr(action_safety, "never_contact", lambda a: "owner-mail" in str(a))
    _, loc, _ = _flow(env, google, "owner-mail@shop.example")                  # an owner address on the never-contact list
    assert loc.endswith("google=not_here") and _tenants() == before


def test_cross_tenant_and_a_different_google_account(env, google):
    a, b = _email(), _email()
    _flow(env, google, a, sub="sub-a"); _flow(env, google, b, sub="sub-b")
    from operator_ai import tenancy
    ta, tb = tenancy.login_tenant(a)["id"], tenancy.login_tenant(b)["id"]
    assert ta != tb
    # a browser still holding A's session signs in as B: the new session is B's workspace only
    ca, _, _ = _flow(env, google, a, intent="signin", sub="sub-a")
    _, loc, _ = _flow(env, google, b, intent="signin", client=ca, sub="sub-b")
    assert loc == "/" and ca.cookies.get("opai_session").startswith(f"T.{tb}.")
    assert ca.get("/api/me").json()["user"]["username"] == b
    # another Google account claiming A's address is refused (the first linked account wins)
    _, loc, _ = _flow(env, google, a, intent="signin", sub="sub-attacker")
    assert loc.endswith("google=not_here")


def test_crm_resume_existing_customer(env, google):
    email = _email()
    _, target, _ = _flow(env, google, email, intent="signup")
    assert target == "/"
    _, target, _ = _flow(env, google, email, intent="signin-crm")
    assert target == "/oauth/crm/start?area=ghl_full"
