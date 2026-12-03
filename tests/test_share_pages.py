"""Shared public pages (/s/<slug>): a signed-out visitor must see a full HTML page (or an honest HTML message), never a blank
tab with raw JSON. Covers webinar register, VSL/landing and booking pages, plus the design layer (fonts and colours)."""
import json, time
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, config, funnel_design as FD, sites, webinarrun as W

BROWSER = {"accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}

@pytest.fixture
def c():
    return TestClient(A.app, raise_server_exceptions=False)

def test_missing_share_url_is_html_for_browsers_not_json(c):
    r = c.get("/s/aaaaaaaaaaaa/register", headers=BROWSER)
    assert r.status_code == 404
    assert "text/html" in r.headers.get("content-type", "")
    assert "isn't available" in r.text
    assert '{"detail"' not in r.text
    assert "Go to the home page" in r.text

def test_missing_share_url_stays_json_for_api_clients(c):
    r = c.get("/s/aaaaaaaaaaaa/register", headers={"accept": "application/json"})
    assert r.status_code == 404 and r.headers.get("content-type", "").startswith("application/json")
    assert r.json()["detail"] == "not found"

def _design(brand="Dad Strong"):
    return FD.design_for({"business_name": brand, "niche": "fat loss for dads", "avatar": "busy dads over 35",
                          "offer": "12-week coaching", "tone": "direct"}, brand=brand)

def _put(meta):
    d = sites.root() / meta["slug"]; d.mkdir(parents=True, exist_ok=True)
    (d / "site.json").write_text(json.dumps(meta))
    return meta["slug"]

def _webinar(published=True, slug="bbbbbbbbbbbb", design=True):
    brand = "Dad Strong"
    t = _design(brand) if design else None
    web = {"title": "Free training for busy dads", "headline": "How busy dads lose 10 kg without living in the gym",
           "sub": "A free live training that shows the plan, start to finish.", "learn": ["The one shift that makes it stick"],
           "learn_head": "In this training you'll learn", "for": ["You are a busy dad over 35"], "not_for": ["You want a magic pill"],
           "faq": [{"q": "Is it free?", "a": "Yes, registration is free."}], "host_line": "The training is run by Dad Strong."}
    ev = {"starts": time.time() + 86400, "duration_min": 60, "mode": "slides", "open_min": 15, "offer_min": 45,
          "qa_staffed": False, "schedule_kind": "single"}
    m = {"slug": slug, "kind": "webr", "title": f"{brand}: webinar", "tenant": "main", "username": "owner",
         "pages": list(W.PAGES), "copy": {"brand": brand, "accent": (t or {}).get("accent") or "#2f5bff", "who": "busy dads over 35",
                                          "web": web, "cta": "Apply for a call", "price": "", "offer": ""},
         "event": ev, "slides": [{"title": "Welcome", "bullets": ["Let's begin"], "say": "Welcome.", "at": 0, "seg": "open"}],
         "published": {"at": time.time(), "url": f"https://mbangai.example/s/{slug}/register"} if published else None}
    if t: m["design"] = t
    return _put(m)

def test_published_webinar_renders_for_signed_out_visitor(c):
    slug = _webinar(published=True)
    r = c.get(f"/s/{slug}/register", headers=BROWSER)
    assert r.status_code == 200, r.text[:400]
    assert "text/html" in r.headers.get("content-type", "")
    assert "How busy dads lose 10 kg" in r.text
    assert "Save your free spot" in r.text and 'name="email"' in r.text
    assert "@font-face" in r.text and "/fx/fonts/" in r.text
    assert "--ink:" in r.text and "--bg:" in r.text
    assert "isn't ready yet" not in r.text and "isn't available" not in r.text
    csp = r.headers.get("content-security-policy", "")
    assert "style-src 'unsafe-inline'" in csp and "font-src 'self'" in csp
    assert "script-src 'unsafe-inline'" not in csp

def test_unpublished_webinar_is_honest_html_for_signed_out_visitor(c, monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)  # live behaviour: drafts are private
    slug = _webinar(published=False, slug="cccccccccccc")
    r = c.get(f"/s/{slug}/register", headers=BROWSER)
    assert r.status_code == 404
    assert "isn't available" in r.text and "How busy dads lose 10 kg" not in r.text
    assert '{"detail"' not in r.text

def test_published_landing_and_booking_pages_render_for_signed_out_visitor(c):
    t = _design("Clinic North")
    landing = {"slug": "dddddddddddd", "kind": "vsl", "title": "Clinic North landing", "tenant": "main", "username": "owner", "ai": False,
               "pages": ["watch", "apply", "confirm"], "brand": "Clinic North", "design": t,
               "copy": {"brand": "Clinic North", "accent": t["accent"], "headline": "A calmer way to get clear skin",
                        "sub": "A short page for people who want a plan, not a hard sell.", "cta": "Book a call",
                        "landing": True, "booking": True, "bullets": ["A clear plan for the first month"],
                        "for_who": ["Busy parents who want clear skin"], "eyebrow": "For busy parents",
                        "how": ["Tell us what you need", "We suggest a time", "You get a plan"],
                        "questions": ["What result do you want?", "What have you already tried?"],
                        "apply_head": "Book a call", "apply_sub": "Tell us a little so we can check it's a fit.",
                        "steps": ["Tell us what you need", "We suggest a time", "You get a plan"]},
               "published": {"at": time.time(), "url": "https://mbangai.example/s/dddddddddddd/watch"}}
    _put(landing)
    watch = c.get("/s/dddddddddddd/watch", headers=BROWSER, follow_redirects=True)
    assert watch.status_code == 200, watch.text[:400]
    assert "A calmer way to get clear skin" in watch.text
    assert "isn't ready yet" not in watch.text
    assert "Built-in draft" in watch.text and "template copy" not in watch.text.lower()
    assert "@font-face" in watch.text and "/fx/fonts/" in watch.text
    book = c.get("/s/dddddddddddd/apply", headers=BROWSER)
    assert book.status_code == 200, book.text[:400]
    assert "Clinic North" in book.text and "isn't ready yet" not in book.text
