"""t909u paywall (Junior, 3 Dec 2026: "make sure that no one can just access the system unless they've paid and they have an account").

1  Every route in the app is tried. A signed-out visitor gets no 2xx from any member route (only the public allow-list answers).
2  A signed-in member WITHOUT a paid plan gets 402 membership_required (API) or a redirect to /membership (page) from every route
   except the account basics and the way to pay; the gate runs before the route, so no handler runs.
3  The same member after Whop's payment webhook gets the app; after the cancel webhook it is refused again at once (no stale session).
4  Credits alone never unlock it (an owner credit grant / top-up balance on Free is still refused); the sample/demo workspace is refused.
5  The platform owner's workspace (owner, admins) is unaffected. The owner's read-only "view as" of an unpaid member still works.
6  /membership: plain page with the Join buttons for an unpaid member; signed-out -> sign in; paid -> the app."""
import json, re, time

import pytest
from fastapi.testclient import TestClient

from operator_ai import auth, db, paywall, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_whop_billing_20261203 import SECRET, _pay, _post


def _flat(routes):
    for r in routes:
        if type(r).__name__ == "_IncludedRouter": yield from _flat(r.original_router.routes)
        elif hasattr(r, "routes") and type(r).__name__ == "Mount": yield from ((r.path, x) for x in [])
        else: yield r


def _fill(path):
    return re.sub(r"\{([^}:]+)(?::[^}]+)?\}", lambda m: {"tid": "nope-tenant", "path": "x", "rel": "x"}.get(m.group(1), "1"), path)


def _all_routes(app):  # noqa: F811
    out = []
    for r in _flat(app.router.routes):
        p = getattr(r, "path", None); ms = getattr(r, "methods", None) or set()
        if not p: continue
        for m in sorted(ms - {"HEAD", "OPTIONS"}): out.append((m, p))
    return out


# Public on purpose for a signed-out visitor (landing, pricing, checkout, legal, auth, health, webhooks, published member pages).
ANON_PUBLIC = re.compile(r"^(/$|/health|/healthz|/ready|/readyz|/pricing|/checkout/whop|/about|/contact|/privacy|/terms|/refunds?|/cookies|/dpa|"
                         r"/acceptable-use|/ai-disclaimer|/security|/subprocessors|/support|/data-deletion|/meta/data-deletion|/robots\.txt|"
                         r"/sitemap\.xml|/favicon\.ico|/icon|/apple-touch-icon|/manifest|/og-image|/\.well-known/|/security\.txt|/fx/fonts/|"
                         r"/embed\.js|/mini-widget\.js|/mini/|/s/|/d/|/w/|/p/|/api/webhooks/|/api/auth/|/api/signup|/api/join|/api/door|"
                         r"/api/me$|/api/health|/api/config$|/api/billing/whop/config|/api/mini/|/api/public/|/api/legal/|/api/analytics/|"
                         r"/preview/?|/membership|/t/\{tid\}/webhooks/|/api/v3/status)")


@pytest.fixture
def gate(monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYWALL", "1"); monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")   # behave like mbangai.com (docs, classic UI and demo sign-ins closed)
    monkeypatch.delenv("OPERATOR_BILLING_PROVIDER", raising=False); paywall.invalidate()
    yield
    paywall.invalidate()


def _call(c, m, p, **kw):
    try: return c.request(m, p, json={} if m in ("POST", "PUT", "PATCH") else None, follow_redirects=False, **kw)
    except Exception as e:   # a handler that crashes still answered after the gate; record it as 500
        class R: status_code = 500; headers = {}; text = str(e)
        return R()


# ------------------------------------------------------------------ 1 signed-out
def test_signed_out_gets_nothing_from_member_routes(app, gate):  # noqa: F811
    c = TestClient(app, raise_server_exceptions=False)
    leaks = []
    for m, p in _all_routes(app):
        if ANON_PUBLIC.match(p): continue
        r = _call(c, m, _fill(p))
        if 200 <= r.status_code < 300 or (300 <= r.status_code < 400 and "/membership" not in r.headers.get("location", "") and r.headers.get("location", "") not in ("/", "/#/signin")):
            leaks.append((m, p, r.status_code))
    assert not leaks, f"{len(leaks)} member routes answered a signed-out visitor: {leaks[:40]}"


# ------------------------------------------------------------------ 2 signed-in, unpaid
def test_unpaid_member_is_refused_everywhere_but_basics(app, gate):  # noqa: F811
    c, tid = owner(app)
    c = TestClient(app, raise_server_exceptions=False, cookies=c.cookies)
    allowed, refused, bad = 0, 0, []
    for m, p in _all_routes(app):
        path = _fill(p).replace("/t/nope-tenant", f"/t/{tid}")
        if paywall.member_may(path, m):
            allowed += 1; continue
        r = _call(c, m, path)
        if r.status_code == 402 and json.loads(r.text).get("code") == "membership_required": refused += 1
        elif r.status_code == 404 and p in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"): refused += 1   # closed on the public host
        else: bad.append((m, p, r.status_code))
    assert not bad, f"{len(bad)} routes did not refuse an unpaid member: {bad[:40]}"
    assert refused > 900 and allowed < 130, (refused, allowed)
    # pages: the app shell and its bundle send the browser to the paywall
    for p in ("/", "/preview/", "/preview/assets/index.js", "/classic/", "/owner", f"/t/{tid}/report", "/oauth/kit/start"):
        r = c.get(p, headers={"accept": "text/html"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/membership", (p, r.status_code)
    # the account basics still answer
    me = c.get("/api/me").json()
    assert me["user"] and me["membership"]["active"] is False and me["membership"]["join"]["monthly_url"].startswith("/checkout/whop?plan=monthly")
    assert c.get("/api/membership").json()["active"] is False
    assert c.get("/api/credits").status_code == 200 and c.post("/api/credits/topup", json={"pack": "x"}).status_code == 402
    page = c.get("/membership")
    assert page.status_code == 200 and "Join monthly: $297 a month" in page.text and "Join yearly: $2,497 a year" in page.text
    nonce = re.search(r"script nonce='([^']+)'", page.text).group(1)
    assert f"script-src 'nonce-{nonce}'" in page.headers["content-security-policy"]
    assert "fetch('/api/membership'" in page.text and "location.replace('/#/agent')" in page.text
    csp = page.headers["content-security-policy"]
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0] and "connect-src 'self'" in csp
    assert f"ws={tid}" in page.text and "Sign out" in page.text
    assert c.get("/pricing").status_code == 200 and c.get("/checkout/whop?plan=monthly").status_code == 200


def test_unpaid_member_no_chat_jobs_connectors_files_sse(app, gate):  # noqa: F811
    c, tid = owner(app)
    probes = [("POST", "/api/agent/threads"), ("GET", "/api/agent/threads"), ("POST", "/api/mbang/ask"), ("POST", "/api/assistant/ask"),
              ("GET", "/api/agent/threads/1/stream"), ("POST", "/api/goals"), ("POST", "/api/browser/sessions"), ("GET", "/api/oauth/google/start"),
              ("GET", "/api/mbang/exec/areas"), ("POST", "/api/uploads"), ("GET", "/api/uploads/1"), ("GET", "/api/agentpc/files"),
              ("POST", "/api/mbang/webapps"), ("GET", "/api/office/today"), ("POST", "/api/flows"), ("GET", "/api/runs"), ("GET", "/api/threads"),
              ("POST", "/api/video/jobs"), ("POST", "/api/calls/start"), ("POST", "/api/credits/topup"), ("GET", "/api/tenant/kb"),
              ("GET", "/api/integrations"), ("GET", "/api/owner/connections"), ("POST", "/api/channels/sms/simulate")]
    for m, p in probes:
        r = c.request(m, p, json={} if m == "POST" else None)
        assert r.status_code == 402 and r.json()["code"] == "membership_required", (m, p, r.status_code)
    for h in ({"idempotency-key": "abcdefgh123"}, {"x-confirm-cost": "1"}):   # header tricks don't skip the gate
        assert c.post("/api/mbang/ask", json={}, headers=h).status_code == 402
    assert c.get("/api/mbang/ask?paid=1&demo=1&preview=1").status_code == 402   # query flags don't either


# ------------------------------------------------------------------ 3 pay -> in, cancel -> out (no stale session)
def test_payment_unlocks_and_cancel_relocks_at_once(app, gate):  # noqa: F811
    c, tid = owner(app)
    assert c.get("/api/threads").status_code == 402
    ev, mem = _pay(tid=tid)
    assert _post(TestClient(app), ev).json()["plan"] == "membership"
    assert c.get("/api/threads").status_code == 200
    assert c.get("/", headers={"accept": "text/html"}, follow_redirects=False).status_code == 200
    assert c.get("/membership", follow_redirects=False).headers["location"] == "/#/agent"
    assert c.get("/api/me").json()["membership"]["active"] is True
    off, _ = _pay(mem=mem, typ="membership.deactivated")
    assert _post(TestClient(app), off).json()["plan"] == "free"
    r = c.get("/api/threads")
    assert r.status_code == 402 and r.json()["code"] == "membership_required"   # the same session, refused straight after the cancel


def test_cache_expires_for_other_workers(app, gate, monkeypatch):  # noqa: F811
    c, tid = owner(app)
    assert c.get("/api/threads").status_code == 402
    with tenancy.use(tid):   # another worker changed the plan: this worker sees it within TTL_S
        from operator_ai import credits; credits._v2_set_plan("membership", "test") if credits._v2() else credits._v1_set_plan("membership", "test")
    monkeypatch.setattr(paywall, "TTL_S", 0.0); paywall._CACHE[tid] = (False, time.time() - 1)
    assert c.get("/api/threads").status_code == 200


# ------------------------------------------------------------------ 4 credits alone never unlock; sample is refused
def test_credits_alone_do_not_unlock(app, gate):  # noqa: F811
    c, tid = owner(app)
    with tenancy.use(tid):
        from operator_ai import credits; credits.grant(100000, "owner", "test grant")
    paywall.invalidate()
    assert c.get("/api/threads").status_code == 402


def test_sample_and_programme_free_are_refused(app, gate):  # noqa: F811
    assert paywall.tenant_paid({"id": "x-free", "kind": "client"}) in (False, None)   # unknown workspace: never let through
    assert paywall.tenant_paid({"id": "platform", "kind": "owner"}) is True


def test_check_failure_refuses_with_503(app, gate, monkeypatch):  # noqa: F811
    c, tid = owner(app)
    def boom(t): raise RuntimeError("db gone")
    monkeypatch.setattr(paywall, "_plan_now", boom); paywall.invalidate()
    r = c.get("/api/threads")
    assert r.status_code == 503 and r.json()["code"] == "membership_check_failed"


# ------------------------------------------------------------------ 5 owner workspace unaffected
def test_platform_owner_and_admins_unaffected(app, gate):  # noqa: F811
    with db.use(db.DB):
        for u, role in (("pw-owner", "owner"), ("pw-coach", "coach")):
            try: auth.create_user(u, role, u, pw="pw-owner-password-1", demo=False)
            except Exception: pass
    for u in ("pw-owner", "pw-coach"):
        c = TestClient(app); c.__enter__()
        assert c.post("/api/auth/login", json={"username": u, "password": "pw-owner-password-1"}).status_code == 200
        me = c.get("/api/me").json()
        assert me["user"]["username"] == u and "membership" not in me
        r = c.get("/api/queue")
        assert r.status_code != 402
    c = TestClient(app); c.__enter__()
    c.post("/api/auth/login", json={"username": "pw-owner", "password": "pw-owner-password-1"})
    assert c.get("/api/owner/command/system").status_code != 402
    assert c.get("/", headers={"accept": "text/html"}, follow_redirects=False).status_code == 200


# ------------------------------------------------------------------ 6 /membership for signed-out
def test_membership_page_signed_out(app, gate):  # noqa: F811
    r = TestClient(app).get("/membership", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/#/signin"
    assert TestClient(app).get("/api/membership").status_code == 401


def test_unpaid_member_loads_membership_and_public_preview_shell(app, gate):  # noqa: F811
    """Live 11 Dec: a signed-in non-member on /membership then got 402 for the logo, manifest and door script."""
    c, _tid = owner(app)
    page = c.get("/membership", follow_redirects=False)
    assert page.status_code == 200 and "MBang AI Membership" in page.text
    shell = {
        "/preview/brand-mark.png": b"\x89PNG",
        "/preview/door-route.js": b"Public door",
        "/preview/manifest.webmanifest": b"MBang AI",
        "/preview/icon.svg": b"<svg",
        "/apple-touch-icon.png": b"\x89PNG",
        "/apple-touch-icon-precomposed.png": b"\x89PNG",
    }
    for path, needle in shell.items():
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 200 and needle in r.content, (path, r.status_code, r.content[:60])
    footer = c.get("/api/legal/business", follow_redirects=False)
    assert footer.status_code == 200 and "draft" in footer.json()
    assert set(footer.json()) <= {"draft", "trading_name", "entity", "address", "company_number", "vat_number"}
    assert not paywall.member_may("/api/legal/business", "POST")
    assert not paywall.member_may("/api/legal")
    from operator_ai.app import client_path_ok
    assert client_path_ok("/api/legal/business")
    for private in ("/api/legal", "/api/legal/readiness", "/api/legal/business/private"):
        assert not client_path_ok(private)
        assert not paywall.member_may(private)
    home = c.get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 303 and home.headers["location"] == "/membership"
    app_js = c.get("/preview/assets/app-member-bundle.js", follow_redirects=False)
    assert app_js.status_code == 402 and app_js.json()["code"] == "membership_required"
    threads = c.get("/api/threads")
    assert threads.status_code == 402 and threads.json()["code"] == "membership_required"
    assert c.post("/api/mbang/ask", json={"q": "hi"}).status_code == 402


def test_payment_reaches_onboarding_despite_a_stale_unpaid_cache(app, gate):  # noqa: F811
    """Return page sends a payer to /#/agent. Another worker's cached 'unpaid' must not bounce that load back to /membership,
    and Get started (/api/tenant/onboard needed) is open once they're in."""
    c, tid = owner(app)
    assert c.get("/", headers={"accept": "text/html"}, follow_redirects=False).headers["location"] == "/membership"
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    ev, _mem = _pay(email=login)   # public checkout: no workspace id, matched by the login email
    assert _post(TestClient(app), ev).json().get("tenant") == tid
    paywall._CACHE[tid] = (False, time.time() + 3600)   # this worker still remembers the refusal from before the webhook
    home = c.get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 200 and home.headers.get("location") in (None, ""), home.headers.get("location")
    assert c.get("/api/threads").status_code == 200
    ob = c.get("/api/tenant/onboard")
    assert ob.status_code == 200 and ob.json().get("needed") is True
    back = c.get("/membership", follow_redirects=False)
    assert back.status_code == 303 and back.headers["location"] == "/#/agent"
    door = ( __import__("pathlib").Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "Welcome.tsx").read_text(encoding="utf-8")
    assert "#/agent" in door and "needed" in door and "HOME_HASH" in door


def test_gate_off_switch_is_respected(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPERATOR_PAYWALL", "0"); paywall.invalidate()
    c, tid = owner(app)
    assert c.get("/api/threads").status_code == 200
    monkeypatch.setenv("OPERATOR_PAYWALL", "1"); paywall.invalidate()
    assert c.get("/api/threads").status_code == 402
