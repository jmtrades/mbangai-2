"""Check the opt-in, scoped release diagnostics without provider traffic."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from operator_ai import connections, deploy_checks as D, shutdown, tenancy, test_accounts as accounts
from operator_ai.live import ghl_http
from tests.standins import SANDBOX_LOC


def test_release_switch_requires_exact_host_revision_and_starts_once(monkeypatch):
    calls = []
    monkeypatch.setattr(D, "_started", False)
    monkeypatch.setattr(D, "threading", SimpleNamespace(Thread=lambda **kw: SimpleNamespace(start=lambda: calls.append(kw))))
    sha = "8" * 40
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.delenv("OPERATOR_VERIFY_PROVIDERS_SHA", raising=False)
    assert not D.start()
    monkeypatch.setenv("RENDER_GIT_COMMIT", sha)
    for value in ("1", "*", sha[:8], "a" * 40):
        monkeypatch.setenv("OPERATOR_VERIFY_PROVIDERS_SHA", value)
        assert not D.start()
    monkeypatch.setenv("OPERATOR_VERIFY_PROVIDERS_SHA", sha)
    assert D.start() and not D.start()
    assert len(calls) == 1 and calls[0]["args"] == (sha,) and calls[0]["daemon"]


def test_no_tenant_checks_and_no_provider_text_in_logs(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(shutdown, "requested", lambda: False)
    monkeypatch.setattr(D, "PROVIDERS", ("ghl", "higgsfield", "commas"))

    def check(cid):
        seen.append(cid)
        if cid == "ghl":
            raise RuntimeError("private details")
        return "private details" if cid == "commas" else "usage_verified"

    monkeypatch.setattr(D, "_platform", check)
    monkeypatch.setattr(tenancy, "current", lambda: {"kind": "client"})
    D._run("a" * 40)
    assert not seen
    monkeypatch.setattr(tenancy, "current", lambda: None)
    monkeypatch.setattr(D, "_saved", lambda cid: "not_connected")
    D._run("a" * 40)
    log = capsys.readouterr().out
    assert "private" not in log and seen == list(D.PROVIDERS)
    assert "platform.ghl=check_failed" in log and "platform.commas=unverified" in log
    assert "platform.higgsfield=usage_verified" in log and "finished=yes" in log


def test_ghl_never_uses_unapproved_or_wrong_location(monkeypatch):
    monkeypatch.delenv("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", raising=False)
    monkeypatch.setenv("GHL_PRIVATE_INTEGRATION_TOKEN", "fixture")
    monkeypatch.setenv("GHL_LOCATION_ID", "other")
    monkeypatch.setenv(accounts.GHL_LOCATION, SANDBOX_LOC)
    monkeypatch.delenv(accounts.GHL_ALLOWLIST, raising=False)
    monkeypatch.setattr(accounts, "in_scope", lambda: True)
    calls = []

    def get(method, path, **kw):
        assert (method, path) == ("GET", "/locations/" + SANDBOX_LOC)
        assert kw["location_id"] == SANDBOX_LOC and kw["attempts"] == 1
        calls.append(path)
        return SimpleNamespace(status_code=200, json=lambda: {"location": {"id": "other" if len(calls) == 1 else SANDBOX_LOC}})

    monkeypatch.setattr(ghl_http, "request", get)
    assert D._location() == "scope_mismatch" and not calls
    monkeypatch.setenv("GHL_LOCATION_ID", SANDBOX_LOC)
    assert D._location() == "location_mismatch"
    assert D._location() == "read_verified"


@pytest.mark.parametrize("cid,reply", [
    ("activecampaign", {"user": {"id": 17}}), ("telegram", {"ok": True, "result": {"id": 25}}),
    ("slack", {"ok": True, "user_id": "test"}), ("discord", {"bot": True, "id": "test"}),
    ("stripe", {"object": "account", "id": "test"}), ("cloudflare", {"success": True, "result": {"status": "active"}}),
    ("xai", {"data": [{"id": "test"}]}), ("sendgrid", {"scopes": ["mail.send"]}),
])
def test_fixed_host_reads_need_evidence(monkeypatch, cid, reply):
    from operator_ai import llm, oauth_connect
    monkeypatch.setattr(llm, "_load_key", lambda: "chat-fixture")
    monkeypatch.setattr(oauth_connect, "env", lambda n: "https://demo.api-us1.com" if n.endswith("_API_URL") else "fixture")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fixture")
    statuses = iter([(200, {}), (200, dict(reply, error=True)), (401, reply), (302, reply), (200, reply)])

    def check(method, url, **kw):
        assert url.startswith("https://") and kw["allow_redirects"] is False
        assert method == ("POST" if cid == "slack" else "GET")
        if cid == "xai":
            assert url == llm.BASE + "/models"
            assert kw["headers"]["Authorization"] == "Bearer chat-fixture"
        assert "json" not in kw and "data" not in kw
        code, payload = next(statuses)
        return SimpleNamespace(status_code=code, json=lambda: payload)

    monkeypatch.setattr(requests, "request", check)
    assert D._platform(cid) != "read_verified"
    assert D._platform(cid) != "read_verified"
    assert D._platform(cid) == "invalid_credentials"
    assert D._platform(cid) == "unavailable"
    assert D._platform(cid) == "read_verified"


def test_saved_connection_requires_successful_badge(monkeypatch):
    monkeypatch.setattr(connections, "has", lambda cid: False)
    assert D._saved("ghl") == "not_connected"
    monkeypatch.setattr(connections, "has", lambda cid: True)
    monkeypatch.setattr(connections, "test", lambda *a: {"ok": True, "ran": True, "badge": {"state": "reconnect"}})
    assert D._saved("ghl") == "check_failed"


def test_history_review_is_pinned_to_individual_locations():
    root = Path(__file__).resolve().parents[1]
    fp = [s for s in (root / ".gitleaksignore").read_text().splitlines() if s and not s.startswith("#")]
    assert len(set(fp)) == len(fp) == 69
    for line in fp:
        assert re.fullmatch(r"[a-f0-9]{40}:[a-zA-Z0-9_./-]+:(generic-api-key|stripe-access-token):[0-9]+", line)
        path = line.split(":")[1]
        if path.startswith("prospects/"):
            assert not (root / path).exists()
        if path.startswith("research/") and (root / "research/sources/x").is_dir():
            # Preserve the indexed research records. Pagination is no longer needed.
            assert '"next_token"' not in (root / path).read_text(encoding="utf-8")

def test_sandbox_credential_does_not_borrow_the_platform_binding(monkeypatch):
    monkeypatch.setenv("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", "sandbox-fixture")
    monkeypatch.setenv("GHL_PRIVATE_INTEGRATION_TOKEN", "unused")
    monkeypatch.setenv("GHL_LOCATION_ID", "other")
    monkeypatch.setenv(accounts.GHL_LOCATION, SANDBOX_LOC)
    monkeypatch.delenv(accounts.GHL_ALLOWLIST, raising=False)
    monkeypatch.setattr(accounts, "in_scope", lambda: True)

    def location(method, path, **kw):
        assert (method, path) == ("GET", "/locations/" + SANDBOX_LOC)
        assert kw["token"] == "sandbox-fixture"
        return SimpleNamespace(status_code=200, json=lambda: {"location": {"id": SANDBOX_LOC}})

    monkeypatch.setattr(ghl_http, "request", location)
    assert D._location() == "read_verified"
    monkeypatch.setenv(accounts.GHL_LOCATION, next(iter(accounts.GHL_NEVER)))
    assert D._location() == "scope_mismatch"
    monkeypatch.delenv(accounts.GHL_LOCATION)
    assert D._location() == "not_configured"


@pytest.mark.parametrize("status,reason", [
    (200, "unexpected_response"), (307, "redirect_refused"), (400, "request_rejected"),
    (401, "invalid_credentials"), (403, "forbidden"), (429, "rate_limited"),
    (503, "provider_error"), (requests.Timeout, "provider_timeout"),
    (requests.ConnectionError, "network_unavailable"),
])
def test_merchant_read_reports_safe_status_only(monkeypatch, status, reason):
    from operator_ai import commas_billing as c
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "sandbox")
    monkeypatch.setenv("OPERATOR_COMMAS_API_KEY", "fixture")
    calls = []

    def read(method, url, **kw):
        assert method == "GET" and url == c.BASES["sandbox"] + "/public-api/webhook-subscriptions"
        assert kw["allow_redirects"] is False
        calls.append(method)
        if not isinstance(status, int):
            raise status("sensitive detail")
        return SimpleNamespace(status_code=status, json=lambda: {"error": "sensitive detail"})

    monkeypatch.setattr(requests, "request", read)
    assert c.connection_check() == {"state": reason, "ok": False}
    assert calls == ["GET"]
    with pytest.raises(c.HTTPException) as caught:
        c._api("GET", "webhook-subscriptions")
    assert caught.value.status_code == 502
    assert reason not in caught.value.detail and "sensitive" not in caught.value.detail
