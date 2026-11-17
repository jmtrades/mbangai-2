"""P0 (Junior, 17 Nov): "Continue with Google" is the PRIMARY sign-up control on the landing page, sign-up and sign-in whenever
GET /api/signup/mail reports google: true; with google: false only the email path shows. Source + built-bundle checks (no browser),
plus the endpoint the components read. No network, no Google call."""
import os, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

WEB = Path(__file__).resolve().parents[1] / "web"
LANDING = (WEB / "src/door/Landing.tsx").read_text(encoding="utf-8")
DOOR = (WEB / "src/door/Door.tsx").read_text(encoding="utf-8")
START = "/api/auth/google/start?intent=signup"


def test_landing_primary_cta_is_google_when_on_and_email_when_off():
    assert f'GOOGLE_SIGNUP_HREF = "{START}"' in LANDING
    body = LANDING.split("function StartCta", 1)[1].split("\nconst Arrow", 1)[0]
    off, on = body.split("if (!google)", 1)[1].split("\n", 1)
    assert 'href="#/signup"' in off and "GOOGLE_SIGNUP_HREF" not in off          # google false: email CTA only, no Google control
    assert "href={GOOGLE_SIGNUP_HREF}" in on and "Continue with Google" in on       # google true: the primary control IS the Google start
    assert "terms" in on and "privacy policy" in on and 'href="#/signup"' in on     # terms line on the sign-up intent; email stays as the fallback
    assert "/api/signup/mail" in LANDING and "j.google" in LANDING


def test_every_landing_start_cta_goes_through_the_google_aware_control():
    assert not re.search(r'<CtaLink[^>]*href="#/signup"[^>]*>\s*Start free', LANDING), "a 'Start free' CTA still opens only the email form"
    assert LANDING.count("<StartCta") >= 5 and '<StartCta id="hero-cta"' in LANDING


def test_signup_and_signin_keep_google_on_top_with_the_matching_intent():
    assert "/api/auth/google/start?intent=${intent}" in DOOR and "or with your email" in DOOR
    for intent in ("signin", "signup"):
        i = DOOR.index(f'<GoogleButton intent="{intent}" />')
        fn = DOOR[:i].rsplit("\nfunction ", 1)[1]            # the component it sits in: Google comes before any field of that form
        assert "<input" not in fn and "<Field" not in fn, intent
    assert "GOOGLE_MSG" in DOOR and "failed:" in DOOR   # #/<view>?google=<code> still maps to a plain message


@pytest.fixture
def app_client(monkeypatch):
    from operator_ai.app import app
    with TestClient(app) as c: yield c, monkeypatch


def test_mail_endpoint_reports_google_true_and_false(app_client):
    c, mp = app_client
    for k in ("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_PUBLIC_URL"): mp.delenv(k, raising=False)
    assert c.get("/api/signup/mail").json()["google"] is False
    mp.setenv("OPERATOR_GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com"); mp.setenv("OPERATOR_GOOGLE_CLIENT_SECRET", "test-secret-not-real")
    mp.setenv("OPERATOR_PUBLIC_URL", "https://app.example.invalid")
    assert c.get("/api/signup/mail").json()["google"] is True
    r = c.get(START, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://accounts.google.com/")
    assert "redirect_uri=https%3A%2F%2Fapp.example.invalid%2Fapi%2Fauth%2Fgoogle%2Fcallback" in r.headers["location"]


def test_built_door_bundle_contains_the_google_control():
    dist = WEB / "dist" / "assets"
    js = [p for p in dist.glob("door-*.js")] if dist.exists() else []
    if not js: pytest.skip("web/dist not built here (the deploy builds it); run `npm run build` in web/ to check the bundle")
    text = "".join(p.read_text(encoding="utf-8", errors="replace") for p in js)
    assert "Continue with Google" in text and START in text
