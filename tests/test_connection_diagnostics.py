"""OAuth diagnostics must stay bounded and avoid forwarding credentials."""
import json
from types import SimpleNamespace

import pytest
import requests

from operator_ai import connector_states as health, oauth_connect as oauth


@pytest.mark.parametrize("provider", ["clickfunnels", "square", "pipedrive", "figma"])
def test_platform_check_has_no_redirects(monkeypatch, provider):
    calls = []
    monkeypatch.setattr(oauth, "missing", lambda p: [])
    monkeypatch.setattr(oauth, "creds", lambda p: ("demo-public", "demo-placeholder"))
    def reply(*a, **kw):
        calls.append(kw)
        return SimpleNamespace(status_code=307, text="")
    monkeypatch.setattr(requests, "post", reply)
    assert health.creds_check(provider, record=False)["creds"] == "unknown"
    assert len(calls) == 1 and calls[0]["allow_redirects"] is False
    assert 0 < calls[0]["timeout"] <= 20


@pytest.mark.parametrize("status", [307, 429, 500, 502, 503, 504])
@pytest.mark.parametrize("code", ["invalid_client", "invalid_grant"])
def test_outage_or_redirect_does_not_set_or_clear_a_rejection(status, code):
    assert health._creds_verdict("clickfunnels", status, json.dumps({"error": code}))[0] == "unknown"
    assert oauth.figma_creds_verdict(status, {"error": code})[0] == "unknown"


def test_credentials_refused_is_not_an_accepted_code():
    assert health._creds_verdict("typeform", 401, '{"error":"invalid_client"}')[0] == "rejected"
    assert health._creds_verdict("typeform", 401, '{"code":"ErrTokenInvalid"}')[0] == "ok"


@pytest.mark.parametrize("code", ["invalid_scope", "invalid_grant", "demo_canary"])
def test_callback_and_token_refusal_keep_raw_text_out_of_logs_and_messages(monkeypatch, caplog, code):
    bad = {"error": code, "error_description": "demo_canary upstream message"}
    issue = oauth._provider_error("canva", bad)
    monkeypatch.setattr(requests, "request", lambda *a, **kw: SimpleNamespace(status_code=400, json=lambda: bad))
    with pytest.raises(oauth.OAuthError) as exc:
        oauth._post(oauth.FIGMA_TOKEN)
    assert "demo_canary" not in str((issue, issue.code, issue.fix, exc.value, exc.value.code, caplog.text))
    assert "demo_canary" not in str(health._creds_verdict("canva", 400, json.dumps(bad)))
    assert "demo_canary" not in str(oauth.figma_creds_verdict(400, bad))
