import pytest
"""t918u: anonymous / and /pricing are served from an in-process copy (same bytes and headers), shared-cache headers are safe
(Vary: Cookie, browser max-age=0), and anything carrying a cookie, a query or a session header bypasses the copy."""
from fastapi.testclient import TestClient

from operator_ai import public_page_cache as pc
from tests.test_api_exec import app  # noqa: F401


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_PAGE_CACHE", "1")


def _strip(h): return {k: v for k, v in h.items() if k != "x-page-cache"}


def test_anonymous_pages_cached_identical(app):  # noqa: F811
    c = TestClient(app); pc.clear()
    for p in ("/", "/pricing"):
        a = c.get(p, headers={"accept-encoding": "gzip"})
        b = c.get(p, headers={"accept-encoding": "gzip"})
        assert a.headers.get("x-page-cache") == "miss" and b.headers.get("x-page-cache") == "hit"
        assert a.content == b.content and _strip(a.headers) == _strip(b.headers)
        assert b.headers["cache-control"] == "public, max-age=0, s-maxage=60, must-revalidate"
        assert "cookie" in b.headers["vary"].lower() and "accept-encoding" in b.headers["vary"].lower()
        assert "set-cookie" not in b.headers


def test_cookie_or_query_bypasses_cache(app):  # noqa: F811
    c = TestClient(app); pc.clear()
    c.get("/"); c.get("/pricing")
    assert c.get("/", headers={"cookie": "opai_csrf=x"}).headers.get("x-page-cache") is None
    assert c.get("/pricing", headers={"x-session": "T.x.y"}).headers.get("x-page-cache") is None
    assert c.get("/pricing?utm=1").headers.get("x-page-cache") is None
    assert c.post("/pricing").headers.get("x-page-cache") is None


def test_ttl_expiry(app, monkeypatch):  # noqa: F811
    c = TestClient(app); pc.clear()
    monkeypatch.setenv("OPERATOR_PUBLIC_PAGE_CACHE_TTL_S", "0")
    c.get("/pricing")
    assert c.get("/pricing").headers.get("x-page-cache") == "miss"


def test_switch_off(app, monkeypatch):  # noqa: F811
    c = TestClient(app); pc.clear()
    monkeypatch.setenv("OPERATOR_PUBLIC_PAGE_CACHE", "0")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    c.get("/pricing")
    r = c.get("/pricing")
    assert r.headers.get("x-page-cache") is None and r.headers.get("cache-control") is None


def test_host_is_part_of_the_key(app):  # noqa: F811
    c = TestClient(app); pc.clear()
    a = c.get("/", headers={"host": "mbangai.com"})
    b = c.get("/", headers={"host": "staging.example.test"})
    assert a.headers.get("x-page-cache") == "miss" and b.headers.get("x-page-cache") == "miss"
    assert c.get("/", headers={"host": "staging.example.test"}).headers.get("x-page-cache") == "hit"
