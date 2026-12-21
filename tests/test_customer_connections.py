"""Customer connection lifecycle at the authenticated HTTP boundary, using isolated provider responses."""
import os
import time
import urllib.parse

import pytest

from operator_ai import connections as C, oauth_connect as oc, tenancy
from tests.exec_fakes import net, Resp  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import creds, _go  # noqa: F401
from tests.test_botfix_oauth_connect_page import _card


@pytest.fixture(autouse=True)
def released_crm(monkeypatch):
    # These provider lifecycle contracts exercise the released flow, including
    # real refusal branches. test_crm_rollout covers the default closed state.
    current = os.environ.get("OPERATOR_PROVIDERS_READY", "")
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", current + ",leadconnector")


def _callback(c, q):
    response = c.get("/oauth/crm/callback", params={"code": "fake-code", "state": q["state"]}, follow_redirects=False)
    assert response.status_code == 303
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(response.headers["location"]).query))


def _grant(loc, test_id):
    return dict(access_token="access-" + test_id, refresh_token="rotate-" + test_id,
                userType="Location", locationId=loc, expires_in=3600)


def test_two_customer_workspaces_own_their_crm_grants(app, net, creds, monkeypatch):
    from operator_ai.live import net as live
    monkeypatch.setattr(live, "request", lambda method, url, **kw: net(method, url, headers=kw.get("headers")))
    a, tid = owner(app)
    b, other = owner(app)
    card, _ = _card(a, "ghl")
    assert card["title"] == "CRM" and card["connect"]["available"] and card["private"]
    net.on("POST", "services.leadconnectorhq.com/oauth/token",
           _grant("CUSTOMER_A", "first"), _grant("CUSTOMER_B", "second"),
           _grant("CUSTOMER_A", "new"), _grant("MISMATCH", "rejected"),
           _grant("CUSTOMER_B", "wrong-refresh"))
    net.on("GET", "/locations/CUSTOMER_A", {"location": {"id": "CUSTOMER_A"}})
    net.on("GET", "/locations/CUSTOMER_B", {"location": {"id": "CUSTOMER_B"}})
    net.on("GET", "/locations/MISMATCH", {"location": {"id": "UNEXPECTED"}})
    _, qa = _go(a, "leadconnector", "ghl_full")
    _, qb = _go(b, "leadconnector", "ghl_full")
    assert qa["state"] != qb["state"] and "oauth_error" in _callback(b, qa)
    assert not net.calls
    assert _callback(a, qa)["ready"] == "1"
    assert "oauth_error" in _callback(a, qa)
    assert _callback(b, qb)["ready"] == "1"
    assert all(not r["allow_redirects"] for r in net.calls if r["method"] == "POST")
    card, body = _card(a, "ghl")
    assert card["ready"] and "access-first" not in body and "rotate-first" not in body and "CUSTOMER_B" not in body
    with tenancy.use(tid):
        assert C.identity("ghl")["verified"]
        oc._meta("ghl", expires_at=time.time() - 1)
        assert oc.fresh("ghl", C.get("ghl"))["private_token"] == "access-new"
        assert oc.oauth_meta("ghl")["refresh_token"] == "rotate-new"
    _, reconnect = _go(a, "leadconnector", "ghl_full")
    assert "oauth_error" in _callback(a, reconnect)
    with tenancy.use(tid):
        assert C.get("ghl", "private_token") == "access-new"
        assert oc.oauth_meta("ghl")["account"] == "CUSTOMER_A"
        oc._meta("ghl", expires_at=time.time() - 1)
        oc.fresh("ghl", C.get("ghl"))
        assert C.get("ghl", "private_token") != "access-wrong-refresh" and C._flag("ghl") == "revoked"
    assert a.post("/api/oauth/leadconnector/disconnect", json={"area": "ghl_full"}).status_code == 200
    with tenancy.use(tid):
        assert not C.get("ghl") and not oc.oauth_meta("ghl")
    with tenancy.use(other):
        assert C.get("ghl", "private_token") == "access-second"
        assert oc.oauth_meta("ghl")["account"] == "CUSTOMER_B"


def test_private_crm_rejects_mismatches_and_delayed_callbacks(app, net, creds, monkeypatch):
    from operator_ai.live import net as live
    monkeypatch.setattr(live, "request", lambda method, url, **kw: net(method, url, headers=kw.get("headers")))
    c, tid = owner(app)
    _, q = _go(c, "leadconnector", "ghl_full")
    url = "/api/owner/connections/ghl/verify"
    values = {"private_token": "private-test-value", "location_id": "MY_LOC"}
    net.on("GET", "/locations/MY_LOC", {"location": {"id": "other"}}, {"location": {"id": "MY_LOC"}})
    assert c.post(url, json={"values": values}).status_code == 400
    with tenancy.use(tid):
        assert not C.get("ghl")
    r = c.post(url, json={"values": values})
    assert r.status_code == 200 and values["private_token"] not in r.text
    assert net.calls[-1]["headers"]["Authorization"] == "Bearer private-test-value"
    net.on("POST", "services.leadconnectorhq.com/oauth/token", _grant("MY_LOC", "stale"))
    assert "oauth_error" in _callback(c, q)
    assert c.post(url, json={"values": values}).status_code == 400
    with tenancy.use(tid):
        assert values.items() <= C.get("ghl").items() and not oc.oauth_meta("ghl")
        assert C.identity("ghl")["account"] == "MY_LOC"


def test_all_private_integrations_require_provider_identity(app, net, creds, monkeypatch):
    from operator_ai.private_connections import HELP
    c, tid = owner(app)
    cases = {"figma": {"id": "123"}, "close": {"id": "user"}, "calendly": {"resource": {"uri": "account"}},
             "notion": {"id": "bot"}, "asana": {"data": {"gid": "123"}}, "airtable": {"id": "usr"},
             "typeform": {"email": "owner@example.com"}, "clickfunnels": {"id": 23}}
    assert set(cases) == set(HELP) - {"ghl"}
    calls = []

    def read(method, url, headers, timeout, redirects):
        calls.append((url, headers))
        assert method == "GET" and not redirects and url.startswith("https://")
        return status, identity
    monkeypatch.setattr(C, "_http", read)
    for cid, identity in cases.items():
        path = f"/api/owner/connections/{cid}/verify"
        token = {"figma": "figd_", "close": "api_"}.get(cid, "") + "dummy-private-credential"
        values = {"token": token}
        if cid == "clickfunnels":
            values.update(team_url="https://untrusted.invalid/path.myclickfunnels.com", workspace_id="23")
            before = len(calls)
            assert c.post(path, json={"values": values}).status_code == 400 and len(calls) == before
            values["team_url"] = "https://example.myclickfunnels.com"
        for status in (401, 200):
            r = c.post(path, json={"values": values})
            assert r.status_code == (200 if status == 200 else 400), (cid, r.text[:100])
            assert token not in r.text
            with tenancy.use(tid):
                assert C.has(cid) == (status == 200)
        headers = calls[-1][1]
        if cid == "close": assert headers["Authorization"].startswith("Basic ")
        elif cid == "figma": assert headers["X-Figma-Token"] == token
        else: assert headers["Authorization"] == "Bearer " + token
        card, body = _card(c, cid)
        assert card["ready"] and token not in body and card["badge"]["state"] == "connected"


def test_customer_advertised_oauth_starts(app, net, creds):
    c, _ = owner(app)
    cards = c.get("/api/owner/connections").json()["connections"]
    opened = set()
    for card in cards:
        k = card["connect"]
        if k["kind"] != "oauth" or not k["available"] or k["start"] == "meta":
            continue
        p = k["provider"]
        response = c.post(f"/api/oauth/{p}/start", json={"area": k["area"]})
        assert response.status_code == 200, (card["id"], response.text[:120])
        assert response.json()["url"].startswith(("https://", "/api/oauth/google/notice"))
        opened.add(p)
    assert {"calendly", "leadconnector", "notion"} <= opened
    assert not net.calls


def test_redirects_cannot_verify_or_issue_grants(net):
    import pytest
    net.on("GET", "example.invalid", Resp(302, {"id": "not-authorized"}))
    net.on("POST", "example.invalid", Resp(307, {"access_token": "not-authorized"}))
    assert oc._get("https://example.invalid") == {}
    with pytest.raises(oc.OAuthError):
        oc._post("https://example.invalid")
    assert all(not r["allow_redirects"] for r in net.calls)


def _company(**response):
    return {"companyId": "AGENCY_A", "userType": "Company", "access_token": "agency-token-example",
            "refresh_token": "agency-refresh-example", "appId": "APP_A", "expires_in": 3600, **response}


def _agency_start(c):
    response = c.post("/api/oauth/leadconnector/start", json={"area": "ghl_full", "access": "agency"})
    assert response.status_code == 200
    params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(response.json()["url"]).query))
    assert {"oauth.readonly", "oauth.write"} <= set(params["scope"].split())
    return params


def test_ordinary_sign_in_with_company_grant_scopes_to_approved_sandbox(app, creds, net, monkeypatch):
    from operator_ai import test_accounts as accounts
    from operator_ai.live import net as live
    monkeypatch.setattr(live, "request", lambda method, url, **kw: net(method, url, headers=kw.get("headers")))
    c, tid = owner(app)
    monkeypatch.setattr(accounts, "in_scope", lambda: True)
    monkeypatch.setenv(accounts.GHL_LOCATION, "SANDBOX_ONE")
    monkeypatch.setenv(accounts.GHL_ALLOWLIST, "SANDBOX_TWO")
    monkeypatch.setenv("OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", "SANDBOX_TWO")
    net.on("POST", "/oauth/token", _company(isBulkInstallation=True))
    net.on("POST", "/oauth/locationToken", _grant("SANDBOX_TWO", "sandbox-test"))
    net.on("GET", "/locations/SANDBOX_TWO", {"location": {"id": "SANDBOX_TWO"}})
    _, q = _go(c, "leadconnector", "ghl_full")
    assert "oauth.write" not in q["scope"]
    result = _callback(c, q)
    assert result["ready"] == "1"
    assert net.calls[0]["data"]["user_type"] == "Location"
    exchange = net.calls[1]
    assert exchange["method"] == "POST" and exchange["url"].endswith("/oauth/locationToken")
    assert not exchange["allow_redirects"]
    assert exchange["headers"]["Authorization"] == "Bearer agency-token-example"
    assert exchange["headers"]["Version"] == "2021-07-28"
    assert exchange["data"] == {"companyId": "AGENCY_A", "locationId": "SANDBOX_TWO"}
    for r in net.calls[2:]:
        assert r["headers"]["Authorization"] == "Bearer access-sandbox-test" and r["url"].endswith("/locations/SANDBOX_TWO")
    with tenancy.use(tid):
        assert oc.oauth_meta("ghl")["refresh_token"] == "rotate-sandbox-test"
        assert C.get("ghl", "location_id") == "SANDBOX_TWO"
        assert "agency-token-example" not in str(C._load())


def test_installed_choices_are_private_expiring_and_single_use(app, creds, net, monkeypatch):
    from operator_ai import db
    a, tid = owner(app)
    b, _ = owner(app)
    monkeypatch.setenv("OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", "OTHER")
    net.on("POST", "/oauth/token", _company(approveAllLocations=True))
    net.on("GET", "/oauth/installedLocations", {"locations": [
        {"_id": "MY_LOC", "companyId": "AGENCY_A", "isInstalled": True, "name": "Shop"},
        {"_id": "SECOND", "isInstalled": True, "name": "Bakery"},
        {"_id": "IGNORED", "isInstalled": False, "name": "Old"},
        {"_id": "WRONG", "companyId": "OTHER", "isInstalled": True}]})
    net.on("POST", "/oauth/locationToken", _grant("SECOND", "chosen"))
    net.on("GET", "/locations/SECOND", {"location": {"id": "SECOND"}})
    assert _callback(a, _agency_start(a)) == {"crm_pick": "1"}
    assert net.calls[0]["data"]["user_type"] == "Company"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(net.calls[1]["url"]).query)
    assert query["restrictToUserLocations"] == ["true"] and query["isInstalled"] == ["true"]
    assert not net.calls[1]["allow_redirects"]
    card, body = _card(a, "ghl")
    pick = card["pick"]
    assert not card["ready"] and "agency-token-example" not in body and "agency-refresh-example" not in body
    assert [x["title"] for x in pick["choices"]] == ["Shop (MY_LOC)", "Bakery (SECOND)"]
    payload = {"selection": pick["choices"][1]["id"]}
    endpoint = pick["endpoint"]
    assert not _card(b, "ghl")[0].get("pick")
    assert b.post(endpoint, json=payload).status_code == 400
    assert a.post(endpoint, json={"selection": "MY_LOC"}).status_code == 400
    with tenancy.use(tid):
        row = db.q("SELECT verifier FROM oauth_states WHERE provider='crm_location_choice'", one=True)
        assert b"agency-token-example" not in row["verifier"]
        assert not C.has("ghl")
    assert len(net.calls) == 2
    assert a.post(endpoint, json=payload).json()["ok"]
    assert a.post(endpoint, json=payload).status_code == 400
    assert len(net.calls) == 4
    with tenancy.use(tid):
        assert C.get("ghl", "location_id") == "SECOND"
        assert C.get("ghl", "private_token") == "access-chosen"
    assert _callback(a, _agency_start(a)) == {"crm_pick": "1"}
    payload = {"selection": _card(a, "ghl")[0]["pick"]["choices"][0]["id"]}
    with tenancy.use(tid):
        db.x("UPDATE oauth_states SET created=0 WHERE provider='crm_location_choice'")
    assert a.post(endpoint, json=payload).status_code == 400
    with tenancy.use(tid):
        assert C.get("ghl", "location_id") == "SECOND"


def test_agency_refusals_never_overwrite_a_working_connection(app, creds, net, monkeypatch):
    from operator_ai import test_accounts as accounts
    c, tid = owner(app)
    with tenancy.use(tid):
        C.save("ghl", {"private_token": "preserved", "location_id": "OLD"}, "owner")
    monkeypatch.setattr(accounts, "in_scope", lambda: True)
    monkeypatch.setenv(accounts.GHL_LOCATION, "APPROVED")
    monkeypatch.setenv(accounts.GHL_ALLOWLIST, "")
    monkeypatch.setenv("OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", "APPROVED")
    approved = _company(approvedLocations=["APPROVED"])
    net.on("POST", "/oauth/token", _company(approvedLocations=["OTHER"]), _company(approvedLocations=[]),
           {"access_token": "missing-location", "userType": "Location", "companyId": "AGENCY_A"},
           approved, approved, approved, approved, approved)
    net.on("POST", "/oauth/locationToken", _grant("WRONG", "wrong"), _company(locationId="APPROVED"),
           Resp(403, {"error": "unauthorized", "error_description": "agency-token-example"}),
           dict(_grant("APPROVED", "bad"), companyId="WRONG"),
           dict(_grant("APPROVED", "bad"), access_token="agency-token-example"))
    for i in range(8):
        redirect = _callback(c, _agency_start(c))
        assert redirect["oauth_error"] == "crm_setup" and "agency-token-example" not in str(redirect)
        with tenancy.use(tid):
            assert C.get("ghl", "private_token") == "preserved"
            assert not oc.oauth_meta("ghl")
        assert len(net.calls) == i + 1 + max(0, i - 2)
    assert not net.urls("GET")
