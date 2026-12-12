"""Launch package D: robots.txt, sitemap.xml, favicon and root icons, manifest, OG image, meta tags, branded error pages, the
'Page drafted with AI' footer setting, member-domain robots/sitemap, and a branding grep."""
import re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, public_site as PS, live_ops, legal

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def c(): return TestClient(A.app)


def test_robots_dev_disallows_everything_and_production_version_is_ready(c, monkeypatch):
    monkeypatch.setattr(live_ops, "production", lambda: False)
    r = c.get("/robots.txt"); assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain") and "Disallow: /\n" in r.text
    prod = PS.robots_text(production=True)
    for p in ("/terms", "/privacy", "/refunds", "/acceptable-use", "/cookies"): assert f"Allow: {p}" in prod
    for d in ("/api/", "/app/", "/preview/", "/d/"): assert f"Disallow: {d}" in prod
    assert re.search(r"^Sitemap: https://\S+/sitemap\.xml$", prod, re.M) and "Disallow: /\n" not in prod


def test_sitemap_lists_only_public_pages(c):
    r = c.get("/sitemap.xml"); assert r.status_code == 200 and "xml" in r.headers["content-type"]
    locs = re.findall(r"<loc>([^<]+)</loc>", r.text)
    assert {l.rsplit("/", 1)[-1] for l in locs} >= {"", "terms", "privacy", "refunds", "acceptable-use", "cookies", "data-deletion"}
    assert not any(x in r.text for x in ("/api/", "/preview/", "/d/", "/app/")) and f"<lastmod>{PS.DEPLOYED}</lastmod>" in r.text   # v3 L-W13: the deploy date


@pytest.mark.parametrize("path,ctype", [("/favicon.ico", "image/"), ("/apple-touch-icon.png", "image/png"),
                                        ("/apple-touch-icon-precomposed.png", "image/png"), ("/icon.svg", "image/svg"),
                                        ("/icon-192.png", "image/png"), ("/og-image.png", "image/png"), ("/manifest.webmanifest", "application/manifest+json")])
def test_icons_and_manifest_answer_logged_out(c, path, ctype):
    r = c.get(path, follow_redirects=False); assert r.status_code == 200 and r.headers["content-type"].startswith(ctype), path


def test_og_image_is_1200_by_630():
    from PIL import Image
    assert Image.open(PS.BRAND / "og-image.png").size == (1200, 630)


def test_home_and_door_shells_carry_meta_and_og():
    for f in ("web/index.html", "web/door.html"):
        h = (ROOT / f).read_text(encoding="utf-8")
        for tag in ('name="description"', 'rel="canonical"', 'property="og:title"', 'property="og:description"', 'property="og:image"',
                    'property="og:url"', 'name="twitter:card"', 'name="theme-color"', '<html lang='): assert tag in h, (f, tag)


def test_legal_pages_carry_unique_titles_and_og(c, monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": {"OPERATOR_PUBLIC_URL": "https://mbangai.example"}.get(k, d))
    titles = set()
    for p in ("/terms", "/privacy", "/refunds", "/acceptable-use", "/cookies", "/data-deletion"):
        t = c.get(p).text; titles.add(re.search(r"<title>([^<]+)</title>", t).group(1))
        for tag in ("name='description'", "rel='canonical'", "property='og:title'", "property='og:image'", "name='twitter:card'", "lang='en-GB'"): assert tag in t, (p, tag)
    assert len(titles) == 6


def test_branded_404_for_browsers_json_for_api(c):
    r = c.get("/no-such-page-xyz", headers={"accept": "text/html"})
    assert r.status_code == 404 and "Page not found" in r.text and legal.SUPPORT_EMAIL_DEFAULT in r.text and "Traceback" not in r.text
    j = c.get("/api/no-such-route-xyz", headers={"accept": "text/html"})
    assert j.status_code == 404 and j.headers["content-type"].startswith("application/json")


def test_branded_500_page_has_ref_and_no_trace():
    r = PS.error_page(500, "abcd1234"); b = r.body.decode()
    assert r.status_code == 500 and "abcd1234" in b and "Traceback" not in b and "Go to the home page" in b


def test_ai_footer_env_off_owner_on_preview_unchanged(monkeypatch):
    from operator_ai import sites, settings
    monkeypatch.delenv("OPERATOR_SITE_AI_FOOTER", raising=False)
    monkeypatch.setattr(settings, "get", lambda k, d=None: d)
    pv = "Preview, not live · form entries stay in your workspace, nothing is emailed · page drafted with AI"
    assert not sites.ai_footer_on() and "drafted with AI" not in sites.unpreview(pv)
    h = f"<footer><span class='preview'>{pv}</span></footer>"
    assert "drafted with AI" not in sites.finish({"ai": True, "kind": "vsl", "copy": {}, "published": True}, h)   # live: off by default
    assert pv in sites.finish({"ai": True, "kind": "vsl", "copy": {}}, h)                                         # preview: unchanged
    monkeypatch.setattr(settings, "get", lambda k, d=None: True if k == "site_ai_footer" else d)                  # owner turns it on
    assert sites.ai_footer_on() and "Page drafted with AI" in sites.finish({"ai": True, "kind": "vsl", "copy": {}, "published": True}, h)
    monkeypatch.setattr(settings, "get", lambda k, d=None: False if k == "site_ai_footer" else d)
    monkeypatch.setenv("OPERATOR_SITE_AI_FOOTER", "1"); assert not sites.ai_footer_on()                          # the owner setting wins


def test_member_domain_robots_and_sitemap():
    r = PS.member_robots("example-member.test")
    assert "Allow: /" in r and "Disallow: /preview/" in r and "Sitemap: https://example-member.test/sitemap.xml" in r
    s = PS.member_sitemap("example-member.test", ["watch", "apply"])
    assert "https://example-member.test/watch" in s and "mbangai" not in s


BANNED = re.compile(r"\bMBan" + r"k\b|lorem ipsum|>\s*(undefined|null|NaN)\s*<|\[placeholder\]", re.I)


def test_branding_grep_over_ui_build_and_rendered_pages(c):
    """Member-facing output only: the UI source, the built web app and the server-rendered public pages (server code that DETECTS
    placeholders, e.g. funnel_qa / meaning_guard, is not output and is not scanned)."""
    hits = []
    files = list((ROOT / "web" / "src").rglob("*.tsx")) + [ROOT / "web/index.html", ROOT / "web/door.html"]
    dist = ROOT / "web" / "dist"
    if dist.exists(): files += list(dist.rglob("*.html")) + list(dist.rglob("*.js"))
    texts = [(f.name, f.read_text(encoding="utf-8", errors="ignore")) for f in files]
    texts += [(p, c.get(p, headers={"accept": "text/html"}).text) for p in ("/terms", "/privacy", "/refunds", "/acceptable-use", "/cookies", "/data-deletion", "/support", "/robots.txt", "/sitemap.xml", "/nope-404")]
    for name, t in texts:
        for m in BANNED.finditer(t): hits.append(f"{name}: {m.group(0)[:30]}")
    assert not hits, hits[:10]


BROWSER = {"accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}


def test_owner_api_is_html_for_browsers_json_for_api_clients(c):
    r = c.get("/api/owner/insights", headers=BROWSER)
    assert r.status_code in (401, 403)
    assert "text/html" in r.headers.get("content-type", "")
    assert "This area is for the platform owner" in r.text
    assert "Go to your workspace" in r.text and "/#/" in r.text
    assert '{"detail"' not in r.text
    j = c.get("/api/owner/insights", headers={"accept": "application/json"})
    assert j.status_code in (401, 403) and j.headers.get("content-type", "").startswith("application/json")
    assert "detail" in j.json()


def test_owner_door_is_html_for_browsers(c):
    r = c.get("/owner", headers=BROWSER, follow_redirects=False)
    assert r.status_code in (401, 403)
    assert "text/html" in r.headers.get("content-type", "")
    assert "This area is for the platform owner" in r.text
    assert '{"detail"' not in r.text


def test_fetch_to_owner_api_still_gets_json(c):
    """A same-origin fetch (Sec-Fetch-Dest: empty) must keep JSON, even if Accept also lists text/html."""
    r = c.get("/api/owner/insights", headers={"accept": "text/html,application/json", "sec-fetch-dest": "empty"})
    assert r.status_code in (401, 403) and r.headers.get("content-type", "").startswith("application/json")
    assert "detail" in r.json()
