"""Phase 4: connectors. Ones whose platform keys exist connect, show Connected and disconnect; ones without keys (or that the provider
still rejects) show "Coming soon" to members, never env names or redirect URIs. No network: the providers are the test doubles."""
import json
from operator_ai import connections, connector_states as cs, oauth_connect as oc
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import ENV, BASE, creds, _go, _cb  # noqa: F401


def _keys_off(monkeypatch, *keep):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for k in ENV:
        if k not in keep: monkeypatch.delenv(k, raising=False)


def test_member_sees_coming_soon_not_setup_steps(app, net, monkeypatch):
    _keys_off(monkeypatch)
    c, _ = owner(app)
    st = c.get("/api/mbang/exec/areas/tiktok_ads").json()
    assert st["connector"]["status"] == "coming_soon" and st["connector"]["label"] == "Coming soon"
    assert st["oauth"]["ready"] is False and st["oauth"]["missing"] == [] and st["oauth"]["redirect_uri"] == ""
    body = json.dumps(st)
    assert "OPERATOR_" not in body and "/callback" not in body and "CONNECT_SETUP" not in body
    r = c.post("/api/oauth/tiktok/start", json={"area": "tiktok_ads"}); d = r.json()["detail"]
    assert r.status_code == 404 and d["kind"] == "not_offered" and "coming soon" not in d["message"].lower()   # L-08 corrected
    assert "OPERATOR_" not in json.dumps(d) and "callback" not in json.dumps(d)


def test_platform_owner_still_sees_what_to_set(monkeypatch):
    _keys_off(monkeypatch)
    from operator_ai import exec_hub as hub
    hub.load_areas()
    i = hub._oauth_info("tiktok_ads")   # no client tenant in scope: the platform's own view
    assert i["missing"] == ["OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"] and i["redirect_uri"].endswith("/api/oauth/callback/tiktok")


def test_known_rejected_provider_is_coming_soon_even_with_keys(monkeypatch):
    monkeypatch.setattr(cs, "provider_state", lambda p: ("provider_rejected", "invalid_client") if p == "whop" else ("ready_to_connect", ""))
    v = {}
    whop = next((cid for cid in connections.CONN if connections._wiring(cid)[0] == "whop"), None)
    if whop: assert cs.member_view(whop, v)["status"] == "coming_soon"


def test_keyed_connector_connects_shows_connected_and_disconnects(app, net, creds, monkeypatch):
    """Calendly has its (fake) app keys: Connect -> provider sign-in -> callback -> Connected; Disconnect -> back to available.
    L-08: Calendly is hidden from members at launch until its callback is proven on live; this flow runs with it switched visible."""
    from operator_ai import member_features as MF
    monkeypatch.setitem(MF.FEATURES, "connect.calendly", {"visible": True})
    c, tid = owner(app)
    assert c.get("/api/mbang/exec/areas/calendly").json()["connector"]["status"] == "available"
    net.on("GET", "api.calendly.com/users/me", {"resource": {"name": "Demo Owner", "uri": "https://api.calendly.com/users/U1"}})   # Phase H: Connected only after this check passes
    net.on("POST", "auth.calendly.com/oauth/token", {"access_token": "cal_a1", "refresh_token": "cal_r1", "expires_in": 7200, "owner": "https://api.calendly.com/users/U1"})
    _, q = _go(c, "calendly", "calendly"); _cb(c, "calendly", q)
    st = c.get("/api/mbang/exec/areas/calendly").json()
    assert st["connected"] and st["connector"]["status"] == "connected" and st["connector"]["label"] == "Connected"
    r = c.post("/api/oauth/calendly/disconnect", json={"area": "calendly"}); assert r.status_code == 200 and r.json()["connected"] is False
    st = c.get("/api/mbang/exec/areas/calendly").json()
    assert not st["connected"] and st["connector"]["status"] == "available"


def test_status_list_covers_every_connector_with_three_member_states():
    rows = cs.member_summary()
    assert rows and {r["id"] for r in rows} == set(connections.CONN)
    assert {r["status"] for r in rows} <= {"connected", "available", "coming_soon"}
    assert all("OPERATOR_" not in json.dumps({k: r[k] for k in ("label", "text")}) for r in rows)
