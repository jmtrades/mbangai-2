"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-01 (NJ-14): a public /subprocessors page built from ONE data structure (legal.SUBPROCESSORS), the
same one the Privacy "Who processes data for us" list uses, so the two can't drift. On-use entries say "not active" until their
setting is there; the member-connected list is generated from the connector registry (oauth_connect.PROV), not typed by hand."""
import os, re
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, legal, oauth_connect

CORE = ("Render Services, Inc.", "xAI Corp.", "Twilio SendGrid", "Cloudflare, Inc.", "Stripe", "Brave Software, Inc.", "Google LLC")
GATED_ENV = ("OPERATOR_SENTRY_DSN", "SENTRY_DSN", "OPERATOR_OFFSITE_S3_ENDPOINT", "OPERATOR_OFFSITE_S3_BUCKET", "OPERATOR_OFFSITE_S3_ACCESS_KEY_ID",
             "OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY", "OPERATOR_OFFSITE_BACKUP_KEY", "OPERATOR_TWILIO_ACCOUNT_SID", "TWILIO_ACCOUNT_SID")


@pytest.fixture
def c(monkeypatch):
    for k in GATED_ENV: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def _sp(html): return set(re.findall(r"data-sp='([^']+)'", html))


def test_page_is_public_and_names_every_core_company(c):
    r = c.get("/subprocessors")
    assert r.status_code == 200, r.status_code
    for co in CORE: assert co in r.text, co
    assert "United States (Oregon)" in r.text
    assert "30 days before adding a new core subprocessor" in r.text
    assert f"Version {legal.VERSION}" in r.text
    assert "self-hosted on our servers, no third party" in r.text   # speech-to-text and the stock voice (JI-03)
    assert "href='/subprocessors'" in c.get("/privacy").text          # linked from Privacy and the legal footer
    assert "href='/subprocessors'" in c.get("/terms").text


def test_on_use_entries_are_not_active_when_their_setting_is_unset(c):
    rows = {s["company"]: s for s in legal.subprocessors()}
    for co in ("Sentry", "Twilio"): assert rows[co]["active"] is False, co
    backup = [s for s in legal.subprocessors() if s["category"] == "on_use" and "ackup" in s["purpose"]][0]
    assert backup["active"] is False and "not configured" in backup["company"]
    html = c.get("/subprocessors").text
    for co in ("Sentry", "Twilio"):
        row = re.search(rf"<tr data-sp='{re.escape(co)}'.*?</tr>", html, re.S).group(0)
        assert "not active" in row, row


def test_backup_provider_name_comes_from_the_endpoint_host(monkeypatch):
    monkeypatch.setenv("OPERATOR_OFFSITE_S3_ENDPOINT", "https://abc123.r2.cloudflarestorage.com")
    assert legal.backup_provider() == "Cloudflare R2"
    monkeypatch.setenv("OPERATOR_OFFSITE_S3_ENDPOINT", "https://s3.eu-central-003.backblazeb2.com")
    assert legal.backup_provider() == "Backblaze B2"
    monkeypatch.setenv("OPERATOR_OFFSITE_S3_ENDPOINT", "https://s3.eu-west-2.amazonaws.com")
    assert legal.backup_provider() == "AWS S3"


def test_privacy_and_subprocessors_are_built_from_the_same_structure(c):
    want = {s["company"] for s in legal.subprocessors() if s["category"] in ("core", "on_use")}
    assert _sp(c.get("/privacy").text) == want
    assert _sp(c.get("/subprocessors").text) == want


def test_member_connected_list_equals_the_connector_registry(c):
    html = c.get("/subprocessors").text
    assert set(re.findall(r"data-mc='([^']+)'", html)) == set(oauth_connect.PROV)
    assert "not our subprocessors" in html


def test_app_bundle_scan_allows_provider_names_only_on_the_legal_routes():
    from tests import test_next_da246_bundle_scan as S
    assert "/subprocessors" in S.LEGAL_ALLOWED and "/privacy" in S.LEGAL_ALLOWED
    assert not any(p.startswith("/api") for p in S.LEGAL_ALLOWED)
