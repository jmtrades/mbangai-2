"""Launch package E1/E2: every connector shows exactly one launch state, names only, never a value. Mocked: no network."""
import json
import pytest
from operator_ai import connections as C, connector_states as CS, oauth_connect as oc

FAKE = {}

@pytest.fixture
def envs(monkeypatch):
    FAKE.clear()
    monkeypatch.setattr(oc, "_raw", lambda n: FAKE.get(n, ""))
    monkeypatch.setattr(CS, "_row", lambda p: ROWS.get(p))
    monkeypatch.setattr(CS, "_put", lambda p, s, r: ROWS.__setitem__(p, {"state": s, "reason": r}))
    ROWS.clear(); return FAKE
ROWS = {}

def _cid(p):
    for cid in list(C.CONN):
        if C._wiring(cid)[0] == p: return cid
    pytest.skip(f"no connector wired to {p}")

def _setp(p):
    for n in oc._envn(p): FAKE[n] = "x-test-" + n.lower()

def test_states_vocabulary_and_missing_env_flips_without_code_change(envs):
    cid = _cid("netlify")
    s = CS.launch_state(cid, {})
    assert s["state"] == "setup_required" and set(s["missing_env"]) == {"OPERATOR_NETLIFY_CLIENT_ID", "OPERATOR_NETLIFY_CLIENT_SECRET"}
    _setp("netlify")
    assert CS.launch_state(cid, {})["state"] == "ready_to_connect"

@pytest.mark.parametrize("p,state,needle", [("salesforce", "provider_rejected", "re-copy the Consumer Key"),
                                            ("clickfunnels", "provider_rejected", "/oauth/clickfunnels/callback"),
                                            ("typeform", "provider_rejected", "/oauth/typeform/callback"),
                                            ("square", "provider_rejected", "/oauth/square/callback"),
                                            ("stripe", "redirect_not_registered", "/api/oauth/callback/stripe"),
                                            ("close", "redirect_not_registered", "/oauth/close/callback")])
def test_ramsey_owed_items_show_specific_state_until_first_success(envs, p, state, needle):
    cid = _cid(p); _setp(p)
    s = CS.launch_state(cid, {})
    assert s["state"] == state and needle in s["reason"] and s["member_text"] and needle not in s["member_text"]
    CS.record_ok(p)
    assert CS.launch_state(cid, {})["state"] == "ready_to_connect"

def test_tiktok_ads_never_uses_content_keys(envs):
    cid = _cid("tiktok")
    FAKE.update({"OPERATOR_TIKTOK_CONTENT_CLIENT_KEY": "k", "OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET": "s"})
    s = CS.launch_state(cid, {})
    assert s["state"] == "setup_required" and "OPERATOR_TIKTOK_APP_ID" in s["missing_env"]

def test_live_rejection_is_recorded_with_safe_reason(envs):
    _setp("calendly")
    assert CS.provider_state("calendly")[0] == "ready_to_connect"
    CS.record_rejected("calendly", 'HTTP 401 {"error":"invalid_client","detail":"secret abc123"}')
    st, why = CS.provider_state("calendly")
    assert st == "provider_rejected" and "abc123" not in why
    assert CS.record_rejected("calendly", "timeout") is None

def test_member_grant_states(envs):
    cid = _cid("calendly"); _setp("calendly")
    assert CS.launch_state(cid, {C.STATE_KEY: {cid: {"state": "refresh_failed"}}})["state"] == "provider_rejected"
    assert CS.launch_state(cid, {C.STATE_KEY: {cid: {"state": "revoked"}}})["state"] == "ready_to_connect"

def test_every_connector_has_one_state_and_no_values(envs):
    FAKE["OPERATOR_WHOP_CLIENT_SECRET"] = "supersecretvalue999"
    rows = [CS.launch_state(cid, {}) for cid in list(C.CONN)]
    assert all(r["state"] in CS.STATES for r in rows)
    assert "supersecretvalue999" not in json.dumps(rows)

def test_env_notes_names_only(envs):
    FAKE.update({"OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY": "same1", "OPERATOR_TIKTOK_CONTENT_CLIENT_KEY": "same1",
                 "MONDAY_CLIENT_ID": "old", "OPERATOR_MONDAY_CLIENT_ID": "new"})
    n = CS.env_notes()
    assert any("confirm that is intentional" in x for x in n) and any("MONDAY_CLIENT_ID" in x for x in n)
    assert "same1" not in json.dumps(n) and oc.env("OPERATOR_MONDAY_CLIENT_ID") == "new"

def test_aliases():
    a = oc.ENV_ALIAS
    assert "DROPBOX_APP_KEY" in a["OPERATOR_DROPBOX_APP_KEY"]
    assert "OPERATOR_SALESFORCE_CLIENT_ID" in a["OPERATOR_SALESFORCE_CONSUMER_KEY"]
    assert not any(x.endswith("_SECRET_ID") for v in a.values() for x in v)
    assert "PINTEREST_APP_ID" in a["OPERATOR_PINTEREST_APP_ID"]
    assert not any("TIKTOK_CONTENT" in x for x in a.get("OPERATOR_TIKTOK_APP_ID", ()))
