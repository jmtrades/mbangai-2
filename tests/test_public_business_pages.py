"""13 Nov 2026 (TikTok developer review): public business info without a login, indexable on mbangai.com only."""
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, price_book


@pytest.fixture
def c(): return TestClient(A.app)


@pytest.mark.parametrize("path,needle", [("/pricing", "Pricing"), ("/about", "AI assistant for coaching businesses"), ("/contact", "hello@mbangai.com")])
def test_public_pages_answer_logged_out_with_real_content(c, path, needle):
    r = c.get(path, headers={"accept": "text/html"})
    assert r.status_code == 200 and needle in r.text and "MBang AI" in r.text
    assert "noindex" not in r.text and "noindex" not in r.headers.get("x-robots-tag", "")
    for bad in ("Higgsfield", "SendGrid", "OpenAI", "MBank"): assert bad not in r.text


def test_pricing_does_not_name_sops_lessons_or_sources(c):
    """3 Dec 2026: public copy never says which lesson or SOP an answer comes from, and never names a model."""
    t = c.get("/pricing").text
    low = t.lower()
    for bad in ("sop", "lesson", "citation", "source chip", "openai", "claude", "chatgpt", "grok", "higgsfield"):
        assert bad not in low, bad
    assert "Answers walk you through what to do next, one step at a time." in t


def test_pricing_uses_the_price_book_and_is_honest_before_bootstrap(c):
    b = price_book.current(); m = price_book.MEMBERSHIP
    t = c.get("/pricing").text
    assert f"${m['monthly']:,} a month" in t and f"${m['yearly']:,} a year" in t and "£79" not in t   # launch-push: the one membership
    assert f"{b['free']['monthly_credits']:,} credits a month" not in t and "no free plan" in t   # v6 copy brief (t914ua0): membership only
    if not b.get("plan_prices"): assert "Card payments open shortly" in t


def test_robots_allows_public_pages_on_mbangai_host_only(c):
    off = c.get("/robots.txt").text
    assert "Disallow: /\n" in off and "Allow" not in off   # test host: nothing indexed
    on = c.get("/robots.txt", headers={"host": "mbangai.com"}).text
    for p in ("/about", "/pricing", "/contact", "/privacy", "/terms"): assert f"Allow: {p}" in on
    for d in ("/api/", "/s/", "/preview/"): assert f"Disallow: {d}" in on
    assert "Sitemap:" in on


def test_sitemap_lists_the_business_pages(c):
    t = c.get("/sitemap.xml").text
    for p in ("/about", "/pricing", "/contact"): assert p + "</loc>" in t


def test_home_is_indexable_on_mbangai_host_only(c):
    if not (A.WEB_DIST / "door.html").exists(): pytest.skip("web not built")
    on = c.get("/", headers={"host": "mbangai.com"})
    assert on.status_code == 200 and "noindex" not in on.headers.get("x-robots-tag", "")
    off = c.get("/")
    assert "noindex" in off.headers.get("x-robots-tag", "") or 'content="noindex"' in off.text
