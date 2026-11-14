"""Stress test 12 Nov 2026 (C5/C6) on the public host: docs hidden, HSTS, branded 404s, friendly sign-in redirects,
/api/me says nothing to a signed-out visitor, and /s/ pages allow their own fonts. Offline."""
from fastapi.testclient import TestClient


def _c(monkeypatch, public=True):
    if public: monkeypatch.setenv("RENDER", "true")
    else: monkeypatch.delenv("RENDER", raising=False); monkeypatch.delenv("OPERATOR_PUBLIC_EDGE", raising=False)
    from operator_ai.app import app
    c = TestClient(app, base_url="https://testserver"); c.__enter__(); return c


def test_docs_hidden_on_the_public_host(monkeypatch):
    c = _c(monkeypatch)
    for p in ("/docs", "/redoc", "/openapi.json"):
        r = c.get(p); assert r.status_code == 404 and "openapi" not in r.text.lower(), p


def test_docs_still_work_locally(monkeypatch):
    c = _c(monkeypatch, public=False)
    assert c.get("/openapi.json").status_code == 200


def test_hsts_and_nosniff(monkeypatch):
    c = _c(monkeypatch)
    r = c.get("/health")
    assert r.headers["strict-transport-security"].startswith("max-age=") and r.headers["x-content-type-options"] == "nosniff"


def test_branded_404_and_redirects(monkeypatch):
    c = _c(monkeypatch)
    r = c.get("/login", follow_redirects=False); assert r.status_code == 302 and r.headers["location"] == "/#/signin"
    r = c.get("/signup", follow_redirects=False); assert r.status_code == 302 and r.headers["location"] == "/#/signup"
    r = c.get("/no-such-page-xyz", headers={"accept": "text/html"})   # /pricing is a real public page since 00619bce
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")
    r = c.get("/api/nope", headers={"accept": "text/html"}); assert r.status_code == 404 and "json" in r.headers["content-type"]   # APIs stay JSON


def test_api_me_signed_out_says_nothing(monkeypatch):
    c = _c(monkeypatch)
    me = c.get("/api/me").json()
    assert me == {"user": None, "features": []}


def test_site_pages_allow_own_fonts():
    from operator_ai import sites
    assert "font-src 'self'" in sites._HDR["Content-Security-Policy"]


def test_member_can_unpublish_and_restore_a_page(monkeypatch):
    """C6: a real delete/unpublish control for funnels and webinars (the stress test could not remove its TEST pages)."""
    monkeypatch.delenv("RENDER", raising=False)
    from operator_ai.app import app
    from operator_ai import tenancy, sites
    from tests.exec_fakes import tenant, OWNER
    c = TestClient(app); c.__enter__()
    t = tenant()
    with tenancy.use(t):
        m = sites.build("webinar", OWNER, "# TEST Unpublish Me\n\nA plain test page.", "TEST Unpublish Me")
        slug = m["slug"] if isinstance(m, dict) else m
        page = sites._meta(slug)["pages"][0]
        assert c.get(f"/s/{slug}/{page}").status_code in (200, 503)
        # fix prompt v2 P0: unpublish no longer archives (the owner keeps it in their list); republish never goes public by itself
        r = sites.site_unpublish(slug, OWNER); assert r["published"] is None and r["archived"] is False
        assert sites._meta(slug)["published"] is None
        assert sites.site_republish(slug, OWNER)["published"] is None and not sites._meta(slug).get("published")


def test_custom_domain_with_domain_alone_is_not_a_404():
    """C2: POST with just a domain used to 404 ('can't find that funnel'). Now: one page -> that page; none -> a plain 400."""
    from fastapi import HTTPException
    from operator_ai import tenancy, api_custom_domains as A
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):
        try: A.cd_request({"domain": "test-example.invalid"}, OWNER); raise AssertionError("expected 400 or 402")
        except HTTPException as e:   # master I-7: a plan with no own domains answers 402 first; otherwise the page question (400)
            assert (e.status_code == 400 and "Build a page" in str(e.detail)) or (e.status_code == 402 and "Your plan includes no own domains." in str(e.detail))
