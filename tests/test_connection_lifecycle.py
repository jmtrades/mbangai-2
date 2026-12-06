"""Package 46: member-owned integrations and connection lifecycle. Fake network only (tests.exec_fakes.net); nothing leaves the box.

inventory() lists every integration with exact scopes, the account identity from a separate readback (else "unknown"), a lifecycle
state (not_configured / setup_required / connected / revoked / refresh_failed) and a capability (available / unsupported /
access_blocked / unverified) and never a stored value. Negative cases: state from another tenant or member, replayed state, scope
expansion, redirect outside the allow-list, disconnect during an in-flight action (generation), refresh races (single-flight),
bounded refresh failures (no retry storm), revoked grants (invalid_grant), and a fake exchange that never becomes "connected"."""
import json, threading, time
import pytest
import requests
from operator_ai import tenancy, connections, oauth_connect as oc, exec_hub as hub, db
from tests.exec_fakes import net, Resp  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import ENV, BASE, creds, _go, _cb  # noqa: F401


@pytest.fixture(autouse=True)
def _connectors_switched_visible(monkeypatch):
    """L-08: Google, Calendly, HighLevel and TikTok are hidden from members at launch (member_features connect.*). This file tests the
    OAuth plumbing they will use once unhidden, so it runs with them switched visible; hidden = 404 is covered by test_L08_*."""
    from operator_ai import member_features as MF
    for k in [k for k in MF.FEATURES if k.startswith("connect.")]: monkeypatch.setitem(MF.FEATURES, k, {**MF.FEATURES[k], "visible": True})

CAL_TOKEN = {"access_token": "cal_a1", "refresh_token": "cal_r1", "expires_in": 7200, "owner": "https://api.calendly.com/users/U1"}
CAL_ME = {"resource": {"uri": "https://api.calendly.com/users/U1", "email": "owner@example.com"}}

def _inv(tid, cid):
    with tenancy.use(tid): return {x["id"]: x for x in connections.inventory()}[cid]

def _route(net, method, contains, *responses):
    """FakeNet answers from the FIRST matching route, so a changed answer must replace the old route, not sit behind it."""
    net.routes[:] = [r for r in net.routes if not (r[0] == method and r[1] == contains)]; return net.on(method, contains, *responses)

def _connect_calendly(c, net):
    _route(net, "POST", "auth.calendly.com/oauth/token", CAL_TOKEN); _route(net, "GET", "api.calendly.com/users/me", CAL_ME)
    back = _cb(c, "calendly", _go(c, "calendly", "calendly")[1]); assert back["connected"] == "calendly" and back["identity"] == "verified"

# ------------------------------------------------------------------ inventory: scopes, identity, states, no values
def test_inventory_lists_every_integration_with_exact_scopes_and_no_values(app, net, creds):
    c, tid = owner(app)
    with tenancy.use(tid):
        inv = {x["id"]: x for x in connections.inventory()}
        assert set(inv) == set(connections.CONN)                                         # every supported integration, including the areas' own
        for x in inv.values():
            assert x["state"] in connections.STATES and x["capability"] in connections.CAPABILITIES
            assert x["state"] == "not_configured" and x["account"] == "unknown" and x["generation"] == 0, x
            assert x["fields_set"] == [], x   # v4 N-9: the practice verify token is kept under practice_*, so no member field reads set
        assert inv["sheets"]["scopes_requested"] == [oc.G + "drive.file", "openid", "email"]   # t941u: non-sensitive
        assert inv["email_send"]["scopes_requested"] == [oc.G + "gmail.send", "openid", "email"]   # t941u: no restricted scope
        assert inv["ghl"]["scopes_requested"] == oc.PROV["leadconnector"]["scopes"] and "ghl_full" not in inv   # sandbox run S9: one GoHighLevel card and inv["notify"]["scopes_requested"] == ["chat:write", "incoming-webhook"]
        assert inv["stripe_pay"]["scopes_requested"] == ["read_write"] and inv["tiktok_ads"]["scopes_requested"] == []   # TikTok scopes live in the app config
        assert inv["sheets"]["provider"] == "google" and inv["sheets"]["oneclick"] == "supported" and inv["twilio"]["oneclick"] == "manual_only"
        assert inv["social_meta"]["oneclick"] == "unsupported" and inv["social_meta"]["capability"] == "unsupported"   # Meta connects through meta_ads, not here
    # the whole inventory and HTTP surface carry no secret after a connection
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_secret_value"}); net.on("GET", "api.netlify.com/api/v1/user", {"email": "site@example.com"})
    _cb(c, "netlify", _go(c, "netlify", "publish_site")[1])
    r = c.get("/api/oauth/inventory"); assert r.status_code == 200
    body = r.text; assert "nf_secret_value" not in body and "nsec" not in body and "gsec" not in body
    nf = {x["id"]: x for x in r.json()["integrations"]}["netlify"]
    assert nf["state"] == "connected" and nf["account"] == "site@example.com" and nf["fields_set"] == ["token"] and nf["generation"] == 1
    assert r.json()["states"] == list(connections.STATES)

def test_setup_required_when_server_app_credentials_missing(app, net, monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for k in ENV: monkeypatch.delenv(k, raising=False)
    c, tid = owner(app)
    with tenancy.use(tid):
        inv = {x["id"]: x for x in connections.inventory()}
        assert inv["sheets"]["state"] == "setup_required" and inv["sheets"]["capability"] == "access_blocked"
        assert inv["twilio"]["state"] == "not_configured"                                 # typed-key connections don't need server app credentials
        connections.save("twilio", {"account_sid": "AC1"}, "boss")                        # half-typed
        assert connections.connection_state("twilio") == "setup_required" and connections.capability("twilio") == "access_blocked"

def test_fake_exchange_without_identity_readback_is_never_connected(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_tok"})           # exchange answers; the who-am-I readback has no route (404)
    back = _cb(c, "netlify", _go(c, "netlify", "publish_site")[1]); assert back["identity"] == "unverified"
    x = _inv(tid, "netlify")
    assert x["state"] == "setup_required" and x["capability"] == "unverified" and x["account"] == "unknown" and x["identity_verified"] is False
    with tenancy.use(tid):
        assert connections.get("netlify")["token"] == "nf_tok"                             # stored, usable, but not claimed as a connected account
        assert connections.identity("netlify")["verified"] is False and connections.identity("netlify")["account"] == "unknown"
    # the same flow with a readback IS connected, and the identity is the provider's answer
    net.on("GET", "api.netlify.com/api/v1/user", {"email": "site@example.com"})
    _cb(c, "netlify", _go(c, "netlify", "publish_site")[1])
    x = _inv(tid, "netlify"); assert x["state"] == "connected" and x["capability"] == "available" and x["account"] == "site@example.com"

def test_google_identity_and_granted_scopes_recorded(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29", "refresh_token": "1//rt", "expires_in": 3599, "scope": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file"})
    net.on("GET", "openidconnect.googleapis.com/v1/userinfo", {"email": "boss@example.com", "sub": "123"})
    _cb(c, "google", _go(c, "google", "sheets")[1])
    x = _inv(tid, "sheets")
    assert x["state"] == "connected" and x["account"] == "boss@example.com" and x["identity_verified"] and x["capability"] == "available"
    assert set(x["scopes_granted"]) == {"openid", oc.G + "userinfo.email", oc.G + "drive.file"}
    with tenancy.use(tid): assert "1//rt" not in json.dumps(connections.inventory()) and "1//rt" not in json.dumps(connections.identity("sheets"))

# ------------------------------------------------------------------ callback refusals
def test_callback_refuses_scope_expansion_and_stores_nothing(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29", "refresh_token": "1//rt", "expires_in": 3599,
                                                   "scope": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/spreadsheets https://www.googleapis.com/auth/gmail.readonly"})
    net.on("GET", "openidconnect.googleapis.com/v1/userinfo", {"email": "boss@example.com"})
    back = _cb(c, "google", _go(c, "google", "sheets")[1])
    assert back["oauth_error"] == "scope" and "gmail.readonly" in back["msg"]
    with tenancy.use(tid):
        assert connections.get("sheets") == {} and oc.oauth_meta("sheets") == {} and connections.identity("sheets") == {} and connections.generation("sheets") == 0
    assert _inv(tid, "sheets")["state"] == "not_configured"
    assert not any("userinfo" in u for u in net.urls("GET"))                                # refused before any readback
    # Slack (t961u): a comma list WIDER than the request is normal for a Slack install and is accepted; only a missing required scope is refused (tests/test_connector_fixes_t961u.py)
    net.on("POST", "slack.com/api/oauth.v2.access", Resp(200, {"ok": True, "access_token": "xoxb-1", "scope": "chat:write,incoming-webhook,users:read", "team": {"name": "T"}}),
           {"ok": True, "access_token": "xoxb-1", "scope": "chat:write,incoming-webhook", "team": {"name": "T", "id": "T1"}, "incoming_webhook": {"channel_id": "C1"}})
    net.on("POST", "slack.com/api/auth.test", {"ok": True, "team": "T", "team_id": "T1", "user_id": "U1"})
    assert _cb(c, "slack", _go(c, "slack", "notify")[1])["connected"] == "notify"
    with tenancy.use(tid): assert connections.get("notify")["token"] == "xoxb-1"
    assert _cb(c, "slack", _go(c, "slack", "notify")[1])["connected"] == "notify"
    assert _inv(tid, "notify")["state"] == "connected" and _inv(tid, "notify")["account"] == "T/T1"

def test_callback_refuses_redirect_outside_allowlist(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_tok"})
    _, q = _go(c, "netlify", "publish_site")
    with tenancy.use(tid): db.x("UPDATE oauth_states SET redirect=? WHERE state=?", ("https://evil.example/api/oauth/callback/netlify", q["state"]))
    assert _cb(c, "netlify", q)["oauth_error"] == "redirect"
    _, q = _go(c, "netlify", "publish_site")
    assert _cb(c, "netlify", q, redirect_uri="https://evil.example/api/oauth/callback/netlify")["oauth_error"] == "redirect"
    assert _cb(c, "netlify", q)["oauth_error"] == "auth"                                   # the refused state was consumed: no second try
    with tenancy.use(tid): assert connections.get("netlify") == {}
    assert oc.redirect_allowed(BASE + "/api/oauth/callback/netlify", "netlify")
    assert not oc.redirect_allowed(BASE + "/api/oauth/callback/google", "netlify")       # another provider's path
    assert not oc.redirect_allowed(BASE + "/api/oauth/callback/netlify?x=1", "netlify") and not oc.redirect_allowed("https://evil.example/api/oauth/callback/netlify", "netlify")
    assert not oc.redirect_allowed("javascript:alert(1)", "netlify") and not oc.redirect_allowed("", "netlify")

def test_callback_refuses_other_tenant_member_and_replay(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_tok"}); net.on("GET", "api.netlify.com/api/v1/user", {"email": "a@example.com"})
    _, q = _go(c, "netlify", "publish_site")
    with tenancy.use(tid):
        row = db.q("SELECT * FROM oauth_states WHERE state=?", (q["state"],), one=True)
        assert row["tenant"] == tid and row["conn"] == "netlify" and json.loads(row["scopes"]) == [] and row["by"].startswith("ex-boss")
        db.x("UPDATE oauth_states SET tenant='someone-elses-workspace' WHERE state=?", (q["state"],))
    assert _cb(c, "netlify", q)["oauth_error"] == "csrf"                                   # state minted in another workspace
    other, otid = owner(app)
    _, q = _go(c, "netlify", "publish_site")
    assert _cb(other, "netlify", q)["oauth_error"] == "auth"                               # another tenant's session can't finish this one's state
    with tenancy.use(otid): assert connections.get("netlify") == {} and connections.generation("netlify") == 0
    _, q = _go(c, "netlify", "publish_site")
    with tenancy.use(tid): db.x("UPDATE oauth_states SET by='other-member' WHERE state=?", (q["state"],))
    assert _cb(c, "netlify", q)["oauth_error"] == "csrf"                                   # another member of the same workspace
    _, q = _go(c, "netlify", "publish_site")
    assert _cb(c, "netlify", q)["connected"] == "publish_site" and _cb(c, "netlify", q)["oauth_error"] == "auth"   # replay
    with tenancy.use(tid): assert connections.generation("netlify") == 1                   # the replay saved nothing

# ------------------------------------------------------------------ disconnect during an in-flight action
def test_disconnect_during_action_marks_revoked_and_bumps_generation(app, net, creds):
    c, tid = owner(app); _connect_calendly(c, net)
    with tenancy.use(tid):
        assert connections.connection_state("calendly") == "connected" and connections.generation("calendly") == 1
        gen = oc.bind_generation("calendly")
        assert oc.live_values("calendly", gen)["token"] == "cal_a1"                        # action starts, bound to generation 1
    r = c.post("/api/oauth/calendly/disconnect", json={"area": "calendly"}); assert r.status_code == 200
    assert r.json()["connected"] is False and r.json()["state"] == "revoked" and r.json()["generation"] == 2
    with tenancy.use(tid):
        with pytest.raises(oc.OAuthError) as e: oc.check_generation("calendly", gen)
        assert e.value.kind == "revoked"
        with pytest.raises(oc.OAuthError): oc.live_values("calendly", gen)
        assert connections.has("calendly") is False and connections.get("calendly") == {} and connections.identity("calendly") == {}
        assert hub.area_status("calendly")["connected"] is False
    x = _inv(tid, "calendly"); assert x["state"] == "revoked" and x["capability"] == "access_blocked" and x["account"] == "unknown" and x["state_reason"] == "disconnected"
    # reconnect: a NEW generation; the old action's number is still refused, a freshly bound one passes
    _connect_calendly(c, net)
    with tenancy.use(tid):
        assert connections.generation("calendly") == 3 and connections.connection_state("calendly") == "connected"
        with pytest.raises(oc.OAuthError): oc.check_generation("calendly", gen)
        oc.check_generation("calendly", oc.bind_generation("calendly"))
        assert oc.live_values("calendly", 3)["token"] == "cal_a1"

def test_generation_moves_on_every_save_and_clear_not_on_token_refresh(app, net, creds):
    c, tid = owner(app)
    with tenancy.use(tid):
        assert connections.generation("twilio") == 0
        connections.save("twilio", {"account_sid": "AC1", "auth_token": "tok"}, "boss"); assert connections.generation("twilio") == 1
        connections.save("twilio", {"phone_number": "+440000"}, "boss"); assert connections.generation("twilio") == 2
        connections.clear("twilio", "boss"); assert connections.generation("twilio") == 3 and connections.connection_state("twilio") == "revoked"
        connections.save("twilio", {"account_sid": "AC1", "auth_token": "tok"}, "boss"); assert connections.generation("twilio") == 4 and connections.connection_state("twilio") == "connected"   # re-saved: the revoked flag is gone
        assert connections.capability("twilio") == "unverified"                            # typed key, never tested: not claimed available
        assert connections._load()[connections.GEN_KEY]["twilio"] == 4                     # persisted inside the vault blob under the reserved key
    _connect_calendly(c, net)
    _route(net, "POST", "auth.calendly.com/oauth/token", {"access_token": "cal_a2", "refresh_token": "cal_r2", "expires_in": 7200})
    with tenancy.use(tid):
        g = connections.generation("calendly"); oc._meta("calendly", expires_at=time.time() + 60)
        assert oc.fresh("calendly", connections.get("calendly"))["token"] == "cal_a2" and connections.generation("calendly") == g   # same grant, new token

# ------------------------------------------------------------------ refresh races, bounded failures, revoked grants
def test_refresh_is_single_flight_per_connection(app, net, creds, monkeypatch):
    c, tid = owner(app); _connect_calendly(c, net)
    with tenancy.use(tid): oc._meta("calendly", expires_at=time.time() + 60)
    calls, lock = [], threading.Lock()
    def slow(method, url, **kw):
        if "auth.calendly.com/oauth/token" in url:
            with lock: calls.append(url)
            time.sleep(0.3); return Resp(200, {"access_token": "cal_a2", "refresh_token": "cal_r2", "expires_in": 7200})
        return Resp(404, {})
    monkeypatch.setattr(requests, "request", slow)
    out = []
    def run():
        with tenancy.use(tid): out.append(oc.fresh("calendly", connections.get("calendly"))["token"])
    ts = [threading.Thread(target=run) for _ in range(4)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert len(calls) == 1 and out == ["cal_a2"] * 4                                        # one exchange; everyone gets the new token
    with tenancy.use(tid): assert oc.oauth_meta("calendly")["refresh_token"] == "cal_r2" and connections.connection_state("calendly") == "connected"

def test_failed_refresh_marks_refresh_failed_with_bounded_attempts(app, net, creds):
    c, tid = owner(app); _connect_calendly(c, net)
    _route(net, "POST", "auth.calendly.com/oauth/token", Resp(500, {"error": "server_error"}))
    with tenancy.use(tid):
        oc._meta("calendly", expires_at=time.time() + 60); before = len(net.urls("POST"))
        for _ in range(8): assert oc.fresh("calendly", connections.get("calendly"))["token"] == "cal_a1"   # stale token handed back, never raises
        assert len([u for u in net.urls("POST")[before:] if "oauth/token" in u]) == oc.REFRESH_MAX_ATTEMPTS   # 3 tries, then paused: no retry storm
        assert connections.connection_state("calendly") == "refresh_failed" and connections.capability("calendly") == "access_blocked"
        assert connections.has("calendly") is True                                         # not revoked: a later refresh may still recover it
        m = oc.oauth_meta("calendly"); assert m["refresh_fail_n"] == oc.REFRESH_MAX_ATTEMPTS and m["refresh_block_until"] > time.time()
        ns = connections.notices("calendly"); assert len(ns) == 1 and ns[0]["kind"] == "refresh_failed" and "cal_" not in ns[0]["text"]
        assert hub.area_status("calendly")["connected"] is True
    x = _inv(tid, "calendly"); assert x["state"] == "refresh_failed" and x["notices"][0]["kind"] == "refresh_failed"
    # back-off over + provider healthy again -> recovered: connected, counters reset
    _route(net, "POST", "auth.calendly.com/oauth/token", {"access_token": "cal_a3", "refresh_token": "cal_r3", "expires_in": 7200})
    with tenancy.use(tid):
        oc._meta("calendly", refresh_block_until=time.time() - 1)
        assert oc.fresh("calendly", connections.get("calendly"))["token"] == "cal_a3"
        assert connections.connection_state("calendly") == "connected" and oc.oauth_meta("calendly")["refresh_fail_n"] == 0

def test_invalid_grant_marks_revoked_notifies_owner_and_never_claims_connected(app, net, creds):
    c, tid = owner(app); _connect_calendly(c, net)
    _route(net, "POST", "auth.calendly.com/oauth/token", Resp(400, {"error": "invalid_grant", "error_description": "The refresh token is invalid"}))
    with tenancy.use(tid):
        oc._meta("calendly", expires_at=time.time() + 60); before = len(net.urls("POST"))
        for _ in range(5): oc.fresh("calendly", connections.get("calendly"))
        assert len([u for u in net.urls("POST")[before:] if "oauth/token" in u]) == 1       # revoked: no retries at all
        assert connections.connection_state("calendly") == "revoked" and connections.has("calendly") is False
        assert hub.area_status("calendly")["connected"] is False and hub.mode("calendly") != "live"
        ns = connections.notices(unread_only=True); assert [n["kind"] for n in ns] == ["grant_revoked"] and "cal_r1" not in json.dumps(ns)
        assert any(a["action"] == "oauth_grant_revoked" for a in db.q("SELECT action FROM audit"))
    x = _inv(tid, "calendly"); assert x["state"] == "revoked" and x["capability"] == "access_blocked"
    assert x["account"] == "owner@example.com"                                             # kept so the owner knows WHICH account to reconnect (a disconnect wipes it)
    r = c.get("/api/oauth/inventory"); assert [n["kind"] for n in r.json()["notices"]] == ["grant_revoked"]
    assert c.post("/api/oauth/notices/read").status_code == 200 and c.get("/api/oauth/inventory").json()["notices"] == []
    # a fresh sign-in clears the revoked flag
    _connect_calendly(c, net)
    with tenancy.use(tid): assert connections.connection_state("calendly") == "connected" and connections.has("calendly")

# ------------------------------------------------------------------ tenant separation
def test_two_tenants_connections_are_isolated(app, net, creds):
    a, ta = owner(app); b, tb = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_A"}); net.on("GET", "api.netlify.com/api/v1/user", {"email": "a@example.com"})
    _cb(a, "netlify", _go(a, "netlify", "publish_site")[1])
    xa, xb = _inv(ta, "netlify"), _inv(tb, "netlify")
    assert xa["state"] == "connected" and xa["account"] == "a@example.com" and xa["generation"] == 1
    assert xb["state"] == "not_configured" and xb["account"] == "unknown" and xb["generation"] == 0
    with tenancy.use(tb):
        assert connections.get("netlify") == {} and connections.identity("netlify") == {} and connections.notices() == []
        connections.save("twilio", {"account_sid": "AC_B", "auth_token": "tok_B"}, "boss")
    with tenancy.use(ta):
        assert connections.get("twilio") == {} and connections.generation("twilio") == 0
        connections.clear("netlify", "boss")
    assert _inv(ta, "netlify")["state"] == "revoked" and _inv(tb, "netlify")["state"] == "not_configured"
    assert "nf_A" not in b.get("/api/oauth/inventory").text and "a@example.com" not in b.get("/api/oauth/inventory").text
    # a non-owner (unauthenticated) caller gets nothing
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/oauth/inventory").status_code == 401

def test_refresh_failed_flag_is_not_sticky_once_a_refresh_works(app, net, creds):
    """t963u: one failed refresh used to leave state refresh_failed forever, and conn_block refused every live step before fresh()
    could retry, so the member had to reconnect. Now the live check retries (inside fresh()'s back-off) and a good refresh clears it."""
    c, tid = owner(app); _connect_calendly(c, net)
    _route(net, "POST", "auth.calendly.com/oauth/token", Resp(500, {"error": "server_error"}))
    with tenancy.use(tid):
        oc._meta("calendly", expires_at=time.time() + 60)
        oc.fresh("calendly", connections.get("calendly"))
        assert connections._flag("calendly") == "refresh_failed"
        assert "token refresh failed" in (hub.conn_block("calendly", None) or "")              # provider still down: still blocked
    _route(net, "POST", "auth.calendly.com/oauth/token", {"access_token": "cal_a4", "refresh_token": "cal_r4", "expires_in": 7200})
    with tenancy.use(tid):
        assert hub.conn_block("calendly", None) is None                                       # retried and recovered: the step may run
        assert connections._flag("calendly") is None and connections.get("calendly")["token"] == "cal_a4"
        assert hub.conn_block("calendly", None, mode="practice") is None
