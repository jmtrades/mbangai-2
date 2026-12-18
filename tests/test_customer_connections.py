"""Customer connection lifecycle at the authenticated HTTP boundary, using isolated provider responses."""
import time
import urllib.parse

from operator_ai import connections as C, oauth_connect as oc, tenancy
from tests.exec_fakes import net, Resp  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import creds, _go  # noqa: F401
from tests.test_botfix_oauth_connect_page import _card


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
