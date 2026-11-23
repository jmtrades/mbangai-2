"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-06 (NJ-10): first-party, cookieless page-view counting for PUBLIC pages only, OFF unless
OPERATOR_ANALYTICS=self. Stores day, path (no query), referrer host, a coarse country header and a daily-rotating salted hash used only for
unique counts; never a raw IP, never a cookie, never a third-party request; the CSP is unchanged."""
import inspect, os, time
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, analytics, legal


@pytest.fixture
def c(monkeypatch):
    monkeypatch.delenv("OPERATOR_ANALYTICS", raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB):
        db.init(); analytics.init(); db.x("DELETE FROM page_views"); db.x("DELETE FROM page_view_uniques")
    return TestClient(A.app)


def _rows():
    with db.use(db.DB): return [dict(r) for r in db.q("SELECT * FROM page_views")]


def test_off_by_default_writes_nothing_and_sets_no_cookie(c):
    r = c.get("/privacy")
    assert r.status_code == 200 and "set-cookie" not in {k.lower() for k in r.headers}
    assert _rows() == []


def test_on_counts_a_visit_without_cookie_raw_ip_or_query(c, monkeypatch):
    csp_off = c.get("/privacy").headers.get("content-security-policy")
    monkeypatch.setenv("OPERATOR_ANALYTICS", "self")
    r = c.get("/privacy?utm_source=x&email=a@b.com", headers={"referer": "https://www.google.com/search?q=mbang", "cf-ipcountry": "GB",
                                                              "x-forwarded-for": "203.0.113.77"})
    assert r.status_code == 200 and "set-cookie" not in {k.lower() for k in r.headers}
    assert r.headers.get("content-security-policy") == csp_off
    rows = _rows()
    assert len(rows) == 1 and rows[0]["path"] == "/privacy" and rows[0]["referrer"] == "www.google.com" and rows[0]["country"] == "GB", rows
    with db.use(db.DB):
        blob = " ".join(str(v) for t in ("page_views", "page_view_uniques") for r in db.q(f"SELECT * FROM {t}") for v in dict(r).values())
    for raw in ("203.0.113.77", "testclient", "utm_source", "a@b.com", "search?q"):
        assert raw not in blob, raw


def test_app_and_api_routes_are_never_counted(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_ANALYTICS", "self")
    c.get("/api/health"); c.get("/api/config")
    assert _rows() == []


def test_salt_rotates_by_date_and_is_dropped_after_a_day(c, monkeypatch):
    d1, d2 = "2026-11-22", "2026-11-23"
    assert analytics.visitor_hash("1.2.3.4", "UA", d1) != analytics.visitor_hash("1.2.3.4", "UA", d2)
    assert analytics.visitor_hash("1.2.3.4", "UA", d2) == analytics.visitor_hash("1.2.3.4", "UA", d2)
    monkeypatch.setenv("OPERATOR_ANALYTICS", "self")
    c.get("/terms")
    with db.use(db.DB):
        db.x("UPDATE page_view_uniques SET day='2000-01-01'")
        analytics.prune(time.time())
        assert db.q("SELECT COUNT(*) n FROM page_view_uniques", one=True)["n"] == 0
        assert db.q("SELECT COUNT(*) n FROM page_views", one=True)["n"] == 1   # the aggregate stays (13 months)


def test_no_external_requests_and_no_client_side_tracking():
    src = inspect.getsource(analytics)
    for bad in ("urllib", "requests", "httpx", "http.client", "socket", "set_cookie", "localStorage"):
        assert bad not in src, bad


def test_owner_dashboard_card_says_off_when_unset(monkeypatch):
    from tests.test_v2 import client
    monkeypatch.delenv("OPERATOR_ANALYTICS", raising=False)
    r = client("owner").get("/api/owner/analytics").json()
    assert r["enabled"] is False and "OPERATOR_ANALYTICS=self" in r["how"]
    assert client("setter").get("/api/owner/analytics").status_code == 403


def test_cookie_policy_says_so(c):
    assert "We count page visits without cookies or tracking identifiers." in c.get("/cookies").text
