"""P9 #6: GOOGLE_OAUTH_READY. Unset or true: the button shows exactly as before (when Google is configured). false: hidden
(/api/signup/mail google:false) and the start route answers a friendly page instead of a redirect into Google's refusal."""
import pytest
from fastapi.testclient import TestClient
from operator_ai import google_signin as G


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(G, "client_id", lambda: "cid.apps.example")
    monkeypatch.setattr(G, "_secret", lambda: "s")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")


@pytest.mark.parametrize("val,shown", [(None, True), ("true", True), ("1", True), ("false", False), ("FALSE", False), ("0", False)])
def test_flag(configured, monkeypatch, val, shown):
    if val is None: monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    else: monkeypatch.setenv("GOOGLE_OAUTH_READY", val)
    assert G.enabled() is shown
    assert G.self_check()["button_shown"] is shown


def test_unconfigured_stays_hidden(monkeypatch):
    monkeypatch.setattr(G, "client_id", lambda: "")
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "true")
    assert G.enabled() is False


def _client():
    from operator_ai import app as A
    return TestClient(A.app)


def test_signup_mail_and_start_when_false(configured, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "false")
    c = _client()
    assert c.get("/api/signup/mail").json()["google"] is False
    r = c.get("/api/auth/google/start?intent=signup", follow_redirects=False)
    assert r.status_code == 200 and "location" not in r.headers and "email" in r.text.lower()


def test_start_redirects_when_unset(configured, monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    c = _client()
    assert c.get("/api/signup/mail").json()["google"] is True
    r = c.get("/api/auth/google/start?intent=signup", follow_redirects=False)
    assert r.status_code == 302 and "accounts.google.com" in r.headers["location"]


def test_self_check_prints_no_values(configured, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_READY", "false")
    s = str(G.self_check())
    assert "cid.apps.example" not in s and "mbangai.com" not in s


def test_e2e_label_is_honest():
    src = open("scripts/e2e_full_system.py", encoding="utf-8").read()
    assert "redirect issued" in src and "Google start 302 with" not in src
