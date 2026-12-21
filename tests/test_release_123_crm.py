"""Preferred sandbox, direct and company grants, and isolated approval exercise."""
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from operator_ai import connections, db, deploy_checks as checks, exec_hub as hub
from operator_ai import ghl_oauth, oauth_connect as oc, test_accounts as accounts
from operator_ai.live import ghl_http
from scripts.connected_account_proof import STEPS, allowed
from tests import sbx_kit
from tests.standins import ghl

TARGET = "DEMO_SECOND"
PRIMARY = "DEMO_PRIMARY"
NEVER = next(iter(accounts.GHL_NEVER))


@pytest.fixture
def scope(monkeypatch, standins, tmp_path):
    monkeypatch.setenv(accounts.GHL_LOCATION, PRIMARY)
    monkeypatch.setenv(accounts.GHL_ALLOWLIST, f"{TARGET},{NEVER}")
    monkeypatch.setenv(accounts.GHL_PREFERRED, TARGET)
    monkeypatch.setenv("GHL_LOCATION_ID", PRIMARY)
    monkeypatch.setenv("GHL_PRIVATE_INTEGRATION_TOKEN", ghl.TOKEN)
    monkeypatch.delenv("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", raising=False)
    monkeypatch.setattr(connections, "_dir", lambda: tmp_path)
    standins.ghl = ghl.GHLStandin(TARGET)
    with db.use(db.DB):
        db.init()
        yield standins.ghl
    assert not standins.violations


def test_missing_credential_never_uses_default(scope, monkeypatch):
    assert checks.owner_crm_check() == {"status": "scope_mismatch", "detail": "no_sandbox_credential"}
    monkeypatch.setenv("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", ghl.TOKEN)
    assert checks.owner_crm_check()["detail"] == "bound_is_not_preferred_sandbox"
    assert not scope.requests
    monkeypatch.setenv(accounts.GHL_LOCATION, TARGET)
    assert checks.owner_crm_check()["status"] == "read_verified"
    assert len(scope.requests) == 1


@pytest.mark.parametrize("loc,expected", [
    (NEVER, "bound_is_production_location"), (PRIMARY, "bound_is_not_preferred_sandbox"),
    ("DEMO_NEITHER", "bound_not_in_allowlist"), ("invalid/id", "invalid_location_format"),
])
def test_wrong_card_never_borrows_other_credentials(scope, loc, expected, monkeypatch):
    sbx_kit.vault_put("ghl", {"private_token": ghl.TOKEN, "location_id": loc})
    assert checks.owner_crm_check() == {"status": "scope_mismatch", "detail": expected}
    assert checks._location() == "scope_mismatch"
    for path in ("/contacts/", f"/locations/{TARGET}", "/calendars/", "/workflows/"):
        with pytest.raises(ghl_http.Refused):
            ghl_http.request("GET", path, token=ghl.TOKEN, location_id=loc)
    monkeypatch.setattr(accounts, "in_scope", lambda: False)
    assert checks.owner_crm_check()["detail"] == "not_in_test_scope"
    assert not scope.requests


def test_preferred_response_mismatch_and_guard_denial(scope, monkeypatch):
    sbx_kit.vault_put("ghl", {"private_token": ghl.TOKEN, "location_id": TARGET})
    assert checks.owner_crm_check()["status"] == "read_verified"
    scope.fail("GET", "/locations/", 200, {"location": {"id": PRIMARY}})
    assert checks._location() == "location_mismatch"
    def refuse(*args, **kw):
        raise ghl_http.Refused("private")
    monkeypatch.setattr(ghl_http, "request", refuse)
    assert checks.owner_crm_check() == {"status": "scope_mismatch", "detail": "guard_refused"}
    assert len(scope.requests) == 2 and all(r["path"] == "/locations/" + TARGET for r in scope.requests)


def test_block_production_before_transport(scope, monkeypatch):
    monkeypatch.setenv(accounts.GHL_LOCATION, NEVER)
    monkeypatch.setenv(accounts.GHL_PREFERRED, NEVER)
    assert checks.owner_crm_check()["detail"] == "bound_is_production_location"
    for u, params, data in [(f"/locations/{NEVER}", {}, {}), ("/contacts", {"locationId": NEVER}, {}),
                            ("/contacts/upsert", {}, {"locationId": NEVER})]:
        with pytest.raises(ghl_http.Refused):
            ghl_http.request("GET", u, token=ghl.TOKEN, location_id=TARGET, params=params, json=data)
    assert not scope.requests


def test_company_exchange_and_direct_grant_bound_to_preference(scope, monkeypatch, caplog):
    from tests.test_customer_connections import _company
    seen = []
    def exchange(url, data, **kw):
        seen.append(data["locationId"])
        if fail:
            raise ValueError("private")
        return {"locationId": TARGET, "access_token": ghl.TOKEN, "userType": "Location"}
    monkeypatch.setattr(oc, "_post", exchange)
    monkeypatch.setattr(oc, "_get", lambda url, headers: ghl_http.request(
        "GET", f"/locations/{TARGET}", token=ghl.TOKEN, location_id=TARGET).json())
    fail = False
    approved = _company(approvedLocations=[PRIMARY, TARGET])
    grant = ghl_oauth.resolve(approved, "app", {}, "owner", 0)
    oc._save_ghl(grant, time.time(), "owner", connections.generation("ghl"))
    assert connections.get("ghl", "location_id") == TARGET
    old = connections.generation("ghl")
    for bad in [_company(approvedLocations=[PRIMARY]), {"locationId": PRIMARY, "access_token": ghl.TOKEN}]:
        with pytest.raises(oc.OAuthError):
            ghl_oauth.resolve(bad, "app", {}, "owner", old)
    assert "sandbox_not_approved" in caplog.text
    fail = True
    with pytest.raises(oc.OAuthError):
        ghl_oauth.resolve(approved, "app", {}, "owner", old)
    assert seen == [TARGET, TARGET]
    assert connections.generation("ghl") == old
    assert connections.get("ghl", "location_id") == TARGET
    assert len(scope.requests) == 1 and scope.requests[0]["path"] == "/locations/" + TARGET
    assert ghl.TOKEN not in caplog.text and TARGET not in caplog.text


@pytest.mark.setup_runs_now
def test_selected_sandbox_always_requires_tap(scope, monkeypatch):
    monkeypatch.setattr(hub, "ghl_internal_standing", lambda: True)
    for op in ("upsert_contact", "note", "tag"):
        assert hub.effective_gate("ghl_full", op, {}, "live") == "write"
    assert hub.effective_gate("ghl_full", "pipeline", {}, "live") is None
    for op in ("message", "enroll", "book", "sms", "email", "dm", "unknown"):
        assert not allowed(dict(area="ghl_full", op=op, payload={}, mode="live", status="awaiting"), op, {})


def test_default_cli_uses_offline_standin_only():
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "scripts/connected_account_proof.py", "--sandbox", "preferred"],
                         cwd=root, env={**os.environ, "OPERATOR_TEST_GHL_LOCATION_ID": NEVER},
                         capture_output=True, text=True, timeout=210)
    assert out.stdout.splitlines() == [step + " PASS" for step in STEPS]
    assert out.returncode == 0 and not out.stderr
    assert all(value not in out.stdout for value in (NEVER, TARGET, ghl.TOKEN))
