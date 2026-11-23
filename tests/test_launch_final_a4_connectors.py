"""Launch FINAL A-4: connector readiness from a real authorize-page probe; Whop nonce; google_calendar starts through google."""
import urllib.parse
import pytest
from operator_ai import connector_states as CS, oauth_connect as oc


class _R:
    def __init__(self, status=200, text="", loc=""): self.status_code, self.text, self.headers = status, text, ({"location": loc} if loc else {})


@pytest.fixture
def creds(monkeypatch):
    for p in ("whop", "salesforce", "notion"):
        for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
    puts = {}
    monkeypatch.setattr(CS, "_put", lambda p, st, why: puts.__setitem__(p, (st, why)))
    monkeypatch.setattr(CS, "_row", lambda p: ({"state": puts[p][0], "reason": puts[p][1]} if p in puts else None))
    return puts


def test_probe_marks_rejections_and_never_marks_ok(creds):
    assert CS.probe("notion", get=lambda u: _R(200, "<html>Sign in</html>")) is None and "notion" not in creds
    assert CS.provider_state("notion")[0] == "ready_to_connect"
    assert CS.probe("notion", get=lambda u: _R(302, loc="https://x/cb?error=invalid_client"))[0] == "provider_rejected"
    assert CS.provider_state("notion")[0] == "provider_rejected"
    assert CS.probe("salesforce", get=lambda u: _R(400, "error=redirect_uri_mismatch"))[0] == "redirect_not_registered"
    assert CS.probe("whop", get=lambda u: _R(403, "forbidden"))[0] == "provider_rejected"
    assert CS.member_view.__name__   # rejected rows are coming_soon for members (see _SOON)
    assert "provider_rejected" in CS._SOON and "redirect_not_registered" in CS._SOON and "pending_provider_review" in CS._SOON


def test_google_and_tiktok_coming_soon_until_review(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    monkeypatch.setattr(CS, "_row", lambda p: None)
    for p in ("google", "tiktok"):
        for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
        assert CS.provider_state(p)[0] == "pending_provider_review"
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", "google")
    assert CS.provider_state("google")[0] == "ready_to_connect" and CS.provider_state("tiktok")[0] == "pending_provider_review"


def test_whop_authorize_url_sends_a_nonce_with_openid(creds):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(oc.probe_url("whop")).query)
    assert "openid" in q["scope"][0] and q.get("nonce") and q.get("code_challenge")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(oc.probe_url("notion")).query)
    assert "nonce" not in q


def test_google_calendar_connector_starts_through_google(monkeypatch):
    from operator_ai import api_oauth as AO, exec_hub as hub
    seen = {}
    monkeypatch.setattr(AO, "_start_inner", lambda p, a, r, u, acc=None: seen.update(p=p, a=a) or "https://example.invalid/auth")
    monkeypatch.setattr(AO, "_owner", lambda u: None)
    monkeypatch.setattr(hub, "_is_member", lambda: False)
    assert AO._start("google_calendar", "", None, {"username": "boss"}) and seen == {"p": "google", "a": "booking"}
    AO._start("google", "google_calendar", None, {"username": "boss"}); assert seen == {"p": "google", "a": "booking"}


def test_member_is_never_sent_to_a_rejected_provider(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    from fastapi import HTTPException
    from operator_ai import api_oauth as AO, exec_hub as hub
    for n in oc._envn("google"): monkeypatch.setenv(n, "TEST-" + n)
    monkeypatch.setattr(CS, "_row", lambda p: None)
    monkeypatch.setattr(AO, "_owner", lambda u: None)
    monkeypatch.setattr(hub, "_is_member", lambda: True)
    with pytest.raises(HTTPException) as e: AO._start("google_calendar", "", None, {"username": "m"})
    assert e.value.status_code == 404 and e.value.detail["kind"] == "not_offered"   # L-08 corrected: never "coming soon" to a member
