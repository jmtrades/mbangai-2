"""MASTER FINAL C1 / J5: Google sign-up and sign-in.
  - the GOOGLE_OAUTH_READY switch end to end: unset or true = button shown and start redirects to Google; false = hidden
    (/api/signup/mail google:false), start answers a friendly page, the callback sends nobody anywhere;
  - the owner self-check (GET /api/owner/google-oauth-check, also logged at startup) reports the exact redirect URI(s) the app sends,
    the switch and booleans only: never the client id or secret. Owner only: members 403, signed out 401;
  - the callback, with a faked token exchange (no network): a new Google user gets one new workspace and lands in onboarding
    (the setup wizard is `needed`); an existing user signs in to the same workspace.
"""
import base64, json, os, time, uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

CID = "c1-client-id-not-real.apps.googleusercontent.com"
SECRET = "c1-secret-not-real"
BASE = "https://mbangai.test"
URI = BASE + "/api/auth/google/callback"


@pytest.fixture(scope="module")
def app():
    keys = ("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_PUBLIC_URL", "OPERATOR_SIGNUP_MAIL", "GOOGLE_OAUTH_READY",
            "OPERATOR_ALLOWED_HOSTS")
    old = {k: os.environ.get(k) for k in keys}
    os.environ.update({"OPERATOR_GOOGLE_CLIENT_ID": CID, "OPERATOR_GOOGLE_CLIENT_SECRET": SECRET, "OPERATOR_PUBLIC_URL": BASE,
                       "OPERATOR_SIGNUP_MAIL": "dev"})
    os.environ.pop("GOOGLE_OAUTH_READY", None); os.environ.pop("OPERATOR_ALLOWED_HOSTS", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db, auth
    auth.COOKIE_SECURE = False   # P1-SEC-1: an https public URL now makes cookies Secure; TestClient talks plain http to testserver
    db.DEMO_DB = Path(db.DB).with_name("demo_c1.db")
    from operator_ai.app import app as a
    boot = TestClient(a); boot.__enter__()
    with db.use(db.DB):
        try: auth.create_user("c1-platform-boss", "owner", "Platform owner", pw="c1-boss-password-12345", demo=False)
        except Exception: pass
    yield a
    for k, v in old.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v


def _jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


@pytest.fixture
def google(monkeypatch):
    """Fake Google: the token exchange is replaced, and any real outbound HTTP call fails the test."""
    import httpx
    from operator_ai import google_signin as G
    st = {"calls": 0}

    def no_net(*a, **k): raise AssertionError("network call attempted")
    monkeypatch.setattr(httpx, "post", no_net); monkeypatch.setattr(httpx, "get", no_net)

    def exchange(code, verifier):
        st["calls"] += 1
        assert code == "fake-code" and verifier
        return {"id_token": _jwt({"iss": "https://accounts.google.com", "aud": CID, "exp": time.time() + 600, "nonce": st["nonce"],
                                  "sub": st.get("sub", "c1-sub"), "email": st["email"], "email_verified": True, "name": "Cee Tester"}),
                "access_token": "x"}
    monkeypatch.setattr(G, "exchange", exchange)
    return st


def _client(app):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(app, follow_redirects=False); c.__enter__(); return c


def _flow(app, google, email, intent="signup", client=None):
    c = client or _client(app)
    r = c.get(f"/api/auth/google/start?intent={intent}")
    assert r.status_code == 302 and r.headers["location"].startswith("https://accounts.google.com/"), r.text
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    google.update(email=email, nonce=q["nonce"])
    cb = c.get(f"/api/auth/google/callback?code=fake-code&state={q['state']}")
    assert cb.status_code == 302, cb.text
    return c, cb.headers["location"], q


def _email(): return f"c1-{uuid.uuid4().hex[:8]}@shop.example"
def _tenants():
    from operator_ai import tenancy
    return {t["id"] for t in tenancy.all_tenants()}


# ------------------------------------------------------------------------------------------------ the switch, end to end
@pytest.mark.parametrize("val", [None, "true"])
def test_switch_unset_or_true_shows_the_button_and_redirects(app, monkeypatch, val):
    if val is None: monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    else: monkeypatch.setenv("GOOGLE_OAUTH_READY", val)
    c = _client(app)
    assert c.get("/api/signup/mail").json()["google"] is True
    r = c.get("/api/auth/google/start?intent=signup")
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith("https://accounts.google.com/") and q["redirect_uri"] == [URI]


def test_switch_false_hides_everywhere(app, google, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "false")
    before = _tenants()
    c = _client(app)
    assert c.get("/api/signup/mail").json()["google"] is False          # the only thing the door, sign-in, sign-up and landing read
    for intent in ("signup", "signin"):
        r = c.get(f"/api/auth/google/start?intent={intent}")
        assert r.status_code == 200 and "location" not in r.headers and "accounts.google.com" not in r.text
        assert "email" in r.text.lower() and "#/signin" in r.text and "#/signup" in r.text
    cb = c.get("/api/auth/google/callback?code=fake-code&state=whatever")
    assert cb.status_code == 302 and cb.headers["location"].endswith("google=off") and google["calls"] == 0 and _tenants() == before


def test_ui_reads_the_switch_from_signup_mail():
    """The door bundle (sign-in, sign-up, landing) only shows the button when /api/signup/mail says google: true."""
    door = Path("web/src/door/Door.tsx").read_text(encoding="utf-8"); land = Path("web/src/door/Landing.tsx").read_text(encoding="utf-8")
    assert "/api/signup/mail" in door and "j.google" in door and "/api/signup/mail" in land and "j.google" in land
    others = [p for p in Path("web/src").rglob("*.tsx") if "Continue with Google" in p.read_text(encoding="utf-8")]
    assert sorted(p.name for p in others) == ["Door.tsx", "Landing.tsx"]


# ------------------------------------------------------------------------------------------------ the self-check
def test_self_check_reports_the_uri_and_booleans_only(app, monkeypatch):
    from operator_ai import google_signin as G
    monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    s = G.oauth_check()
    assert s["redirect_uri"] == URI and s["register_redirect_uris"] == [URI] and s["register_js_origins"] == [BASE]
    assert s["switch"] == "unset" and s["button_shown"] is True and s["client_id_set"] is True and s["client_secret_set"] is True
    assert s["www_served"] is False
    blob = json.dumps(s)
    assert CID not in blob and SECRET not in blob and "c1-client-id" not in blob
    # the URI reported is exactly the one start() sends
    c = _client(app)
    q = parse_qs(urlparse(c.get("/api/auth/google/start?intent=signin").headers["location"]).query)
    assert q["redirect_uri"] == [s["redirect_uri"]]
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "false")
    s = G.oauth_check(); assert s["switch"] == "false" and s["button_shown"] is False and s["redirect_uri"] == URI


def test_self_check_lists_www_when_served_and_start_hops_to_the_public_url(app, monkeypatch):
    from operator_ai import google_signin as G
    monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    monkeypatch.setenv("OPERATOR_ALLOWED_HOSTS", "mbangai.test,www.mbangai.test")
    s = G.oauth_check()
    assert s["www_served"] is True and s["redirect_uri"] == URI
    assert s["register_redirect_uris"] == [URI, "https://www.mbangai.test/api/auth/google/callback"]
    assert s["register_js_origins"] == [BASE, "https://www.mbangai.test"]
    c = _client(app)
    r = c.get("/api/auth/google/start?intent=signup", headers={"host": "www.mbangai.test"})
    assert r.status_code == 302 and r.headers["location"] == BASE + "/api/auth/google/start?intent=signup"
    assert "opai_gstate" not in r.headers.get("set-cookie", "")
    r = c.get("/api/auth/google/start?intent=signup", headers={"host": "evil.example"})      # any other host: never trusted, never hopped
    assert r.headers["location"].startswith("https://accounts.google.com/")


def test_self_check_without_config(monkeypatch):
    from operator_ai import google_signin as G
    monkeypatch.delenv("OPERATOR_PUBLIC_URL", raising=False); monkeypatch.delenv("OPERATOR_GOOGLE_CLIENT_SECRET", raising=False)
    s = G.oauth_check()
    assert s["redirect_uri"] is None and s["register_redirect_uris"] == [] and s["button_shown"] is False
    assert s["public_url_set"] is False and s["client_secret_set"] is False and s["notes"]


def test_startup_logs_the_self_check():
    src = Path("operator_ai/app.py").read_text(encoding="utf-8")
    assert "_gs0.oauth_check()" in src


def test_owner_endpoint_is_owner_only(app, google):
    anon = _client(app)
    assert anon.get("/api/owner/google-oauth-check").status_code == 401
    boss = _client(app)
    assert boss.post("/api/auth/login", json={"username": "c1-platform-boss", "password": "c1-boss-password-12345"}).status_code == 200
    r = boss.get("/api/owner/google-oauth-check")
    assert r.status_code == 200, r.text
    j = r.json(); assert j["redirect_uri"] == URI and j["client_id_set"] is True
    assert CID not in r.text and SECRET not in r.text
    member, loc, _ = _flow(app, google, _email(), intent="signup")      # a member's own workspace (they are its owner): still 403
    assert loc == "/"
    assert member.get("/api/owner/google-oauth-check").status_code == 403
    h = anon.get("/health").text
    assert "google/callback" not in h and CID not in h


# ------------------------------------------------------------------------------------------------ the callback (faked exchange)
def test_new_google_user_gets_a_workspace_and_lands_in_onboarding(app, google, monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    from operator_ai import tenancy
    em = _email(); before = _tenants()
    c, loc, _ = _flow(app, google, em, intent="signup", )
    assert loc == "/" and google["calls"] == 1
    new = _tenants() - before; assert len(new) == 1
    tid = list(new)[0]
    assert tenancy.login_tenant(em)["id"] == tid and tenancy.get(tid)["kind"] == "client"
    assert c.get("/api/me").json()["user"]["username"] == em
    ob = c.get("/api/tenant/onboard"); assert ob.status_code == 200, ob.text
    ob = ob.json()
    assert ob["needed"] is True and ob["done"] is False and ob["next"] == "business"     # the app opens the setup wizard
    # the same person comes back: signs in, same workspace, nothing new created
    c2, loc2, _ = _flow(app, google, em, intent="signin")
    assert loc2 == "/" and _tenants() - before == new
    assert c2.get("/api/me").json()["user"]["username"] == em and c2.cookies.get("opai_session").startswith(f"T.{tid}.")


def test_existing_user_signing_up_again_just_signs_in(app, google, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "true")
    em = _email(); _flow(app, google, em, intent="signup")
    before = _tenants()
    c, loc, _ = _flow(app, google, em, intent="signup")
    assert loc == "/" and _tenants() == before and c.get("/api/me").json()["user"]["username"] == em
