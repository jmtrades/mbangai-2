"""Launch day P0-09: CSRF guard on every state-changing request that carries a session cookie.

A cross-site POST / PUT / PATCH / DELETE is refused (403, code "csrf") before the route runs. The same request from the app's own
origin with the double-submit token (cookie opai_csrf echoed in X-CSRF-Token) works. Requests with no session cookie (anonymous
forms, signed webhooks, x-session / bearer clients) are not checked here: there is no ambient login to ride on, and webhooks are
judged by their signature only. Offline; the demo sign-in shim from conftest provides the session.

These tests switch the conftest helper off (client.csrf_raw = True), so nothing adds the token for them."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_api_exec import app, owner, PW, _n  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
APP = "https://mbangai.com"
EVIL = "https://evil.example"
ROUTES = [("POST", "/api/auth/sessions/revoke-others"), ("POST", "/api/settings"), ("POST", "/api/credits/topup"),
          ("POST", "/api/credits/spend-cap"), ("PUT", "/api/settings"), ("PATCH", "/api/settings"), ("DELETE", "/api/settings"),
          ("POST", "/api/chat"), ("POST", "/api/no-such-route-p009")]


@pytest.fixture()
def raw(app):  # noqa: F811
    """A signed-in browser-like client (a member with their own workspace) that adds nothing by itself."""
    c, _ = owner(app)
    c.cookies.delete("opai_csrf")   # start like a browser that has the session but not yet the token
    c.csrf_raw = True
    return c


def _token(c):
    """The token the app hands a signed-in browser: issued on the first GET that carries a session."""
    r = c.get("/api/me")
    assert r.status_code == 200
    t = c.cookies.get("opai_csrf")
    assert t and len(t) >= 32, "a signed-in GET sets the opai_csrf cookie"
    return t


def _is_csrf(r):
    try: return r.status_code == 403 and r.json().get("code") == "csrf"
    except Exception: return False


@pytest.mark.parametrize("method,path", ROUTES)
def test_cross_site_write_is_refused_before_the_route_runs(raw, method, path):
    t = _token(raw)
    r = raw.request(method, path, json={}, headers={"origin": EVIL, "x-csrf-token": t})
    assert _is_csrf(r), (method, path, r.status_code, r.text[:200])
    assert r.headers["x-content-type-options"] == "nosniff" and "default-src 'none'" in r.headers["content-security-policy"]


@pytest.mark.parametrize("headers", [
    {"origin": "null"},
    {"referer": EVIL + "/page.html"},
    {"sec-fetch-site": "cross-site"},
    {"origin": "http://mbangai.com"},                 # wrong scheme
    {"origin": "https://mbangai.com.evil.example"},   # look-alike host
    {"origin": "https://evilmbangai.com"},
])
def test_bad_origin_referer_or_fetch_site_is_refused_even_with_the_token(raw, headers):
    t = _token(raw)
    r = raw.post("/api/auth/sessions/revoke-others", headers={**headers, "x-csrf-token": t})
    assert _is_csrf(r), (headers, r.status_code, r.text[:200])


def test_same_origin_without_the_token_is_refused(raw):
    _token(raw)
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others", headers={"origin": APP}))
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others"))                                   # no origin, no token
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others", headers={"origin": APP, "x-csrf-token": "x" * 40}))   # not the cookie's value
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others", headers={"origin": APP, "x-csrf-token": ""}))


def test_a_short_or_planted_cookie_value_is_not_a_token(raw):
    raw.cookies.set("opai_csrf", "abc")
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others", headers={"origin": APP, "x-csrf-token": "abc"}))


@pytest.mark.parametrize("origin", [APP, "https://www.mbangai.com", "http://testserver", None])
def test_the_apps_own_origin_with_the_token_works(raw, origin):
    t = _token(raw)
    h = {"x-csrf-token": t}
    if origin: h["origin"] = origin
    r = raw.post("/api/auth/sessions/revoke-others", headers=h)
    assert r.status_code == 200, (origin, r.status_code, r.text[:200])
    r = raw.post("/api/auth/sessions/revoke-others", headers={**h, "sec-fetch-site": "same-origin"})
    assert r.status_code == 200


def test_reads_are_never_checked(raw):
    for h in ({"origin": EVIL}, {"sec-fetch-site": "cross-site"}, {}):
        assert raw.get("/api/me", headers=h).status_code == 200
        assert raw.request("HEAD", "/", headers=h).status_code < 500
        assert not _is_csrf(raw.request("OPTIONS", "/api/settings", headers=h))


def test_no_session_cookie_means_no_csrf_check(app):  # noqa: F811
    """Anonymous forms, webhooks and header clients have no ambient login: the guard stays out of their way."""
    c = TestClient(app); c.csrf_raw = True
    for path in ("/api/signup/start", "/api/auth/login", "/api/join", "/api/billing/stripe/webhook", "/api/mail/events/sendgrid",
                 "/api/public/unsubscribe", "/api/channels/whatsapp/webhook"):
        r = c.post(path, json={}, headers={"origin": EVIL})
        assert not _is_csrf(r), (path, r.status_code, r.text[:200])
    assert "opai_csrf" not in c.cookies, "an anonymous visitor gets no token cookie"
    assert "opai_csrf" not in (c.get("/").headers.get("set-cookie") or "")


def test_header_session_clients_are_not_browser_requests(raw):
    """A client that sends the session in x-session (no cookie) can't be driven cross-site by a browser."""
    tok = raw.cookies.get("opai_session")
    c = TestClient(raw.app); c.csrf_raw = True
    r = c.post("/api/auth/sessions/revoke-others", headers={"x-session": tok})
    assert r.status_code == 200, r.text[:200]


@pytest.mark.parametrize("path", ["/api/billing/stripe/webhook", "/api/payments/mock/webhook", "/api/mail/events/sendgrid",
                                  "/api/channels/whatsapp/webhook", "/api/channels/slack/events", "/api/channels/email/inbound",
                                  "/api/higgsfield/webhook", "/api/public/unsubscribe", "/api/widget/k/message", "/api/mini/some-slug/lead",
                                  "/t/sample-studio/webhooks/meta"])
def test_signed_webhooks_and_public_forms_are_exempt_even_with_a_session_cookie(raw, path):
    """A webhook is judged by its signature check, a public form by its own rules; a stray session cookie doesn't change that."""
    r = raw.post(path, json={}, headers={"origin": EVIL})
    assert not _is_csrf(r), (path, r.status_code, r.text[:200])


def test_stripe_webhook_still_refuses_a_bad_signature(raw):
    r = raw.post("/api/billing/stripe/webhook", content=b'{"type":"checkout.session.completed"}',
                 headers={"stripe-signature": "t=1,v1=bad", "content-type": "application/json"})
    assert r.status_code in (400, 401, 403, 503) and not _is_csrf(r), (r.status_code, r.text[:200])


def test_token_cookie_attributes(raw):
    r = raw.get("/api/me")
    sc = [v for k, v in r.headers.multi_items() if k.lower() == "set-cookie" and v.startswith("opai_csrf=")]
    assert len(sc) == 1, sc
    low = sc[0].lower()
    assert "samesite=lax" in low and "path=/" in low and "httponly" not in low   # the app's script must read it
    assert len(sc[0].split(";")[0].split("=", 1)[1]) >= 32
    r2 = raw.get("/api/me")   # already has one: not re-issued
    assert not [v for k, v in r2.headers.multi_items() if k.lower() == "set-cookie" and v.startswith("opai_csrf=")]


def test_sign_in_hands_out_the_token_with_the_session(app):  # noqa: F811
    """The answer that sets the session cookie also sets the token, so the first write after sign-in already has it."""
    owner(app)
    c = TestClient(app); c.csrf_raw = True
    r = c.post("/api/auth/login", json={"username": f"ex-boss-{_n[0]}", "password": PW})
    assert r.status_code == 200, r.text[:200]
    names = [v.split("=", 1)[0] for k, v in r.headers.multi_items() if k.lower() == "set-cookie"]
    assert "opai_session" in names and "opai_csrf" in names, names


def test_conftest_helper_behaves_like_the_app(app):  # noqa: F811
    """Every other suite uses a client that echoes the token the way the web app does (tests/conftest.py)."""
    c, _ = owner(app)
    assert c.post("/api/auth/sessions/revoke-others").status_code == 200
    assert _is_csrf(c.post("/api/auth/sessions/revoke-others", headers={"origin": EVIL})), "the helper never hides a cross-site origin"


def test_both_web_entries_install_the_token_sender_first():
    src = (ROOT / "web" / "src" / "lib" / "csrf.ts").read_text(encoding="utf-8")
    assert "opai_csrf" in src and "X-CSRF-Token" in src and "XMLHttpRequest" in src and "fetch" in src
    for entry in ("main.tsx", "door/main.tsx"):
        text = (ROOT / "web" / "src" / entry).read_text(encoding="utf-8")
        imports = re.findall(r"^import .*$", text, flags=re.M)
        assert imports and "lib/csrf" in imports[0], f"{entry}: the csrf module is the first import, before any request can start"


def test_cookie_is_listed_on_the_cookies_page():
    from operator_ai import legal
    assert any(row[0] == "opai_csrf" and row[3] == "Strictly necessary" for row in legal.COOKIES)


def test_repo_tools_get_the_token_pair_with_arm_client(raw):
    """Gates and sweeps that drive the app with a cookie session call csrf_guard.arm_client (scripts/gate_names.py)."""
    from operator_ai import csrf_guard
    assert _is_csrf(raw.post("/api/auth/sessions/revoke-others"))
    csrf_guard.arm_client(raw)
    assert raw.post("/api/auth/sessions/revoke-others").status_code == 200
    assert "csrf_guard.arm_client" in (ROOT / "scripts" / "gate_names.py").read_text(encoding="utf-8")
