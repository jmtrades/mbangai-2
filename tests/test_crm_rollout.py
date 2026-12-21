"""The CRM release requires separate sign-off. No network or real accounts."""
import pytest

from operator_ai import connections as C, connector_states as CS, connectors_q, exec_hub, tenancy
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_botfix_oauth_connect_page import _card
from tests.test_oauth_connect import creds  # noqa: F401


@pytest.fixture
def paused(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    # Platform success alone cannot release every member workspace.
    monkeypatch.setattr(CS, "_row", lambda provider: {"state": "ok"})


def test_member_card_chat_and_area_agree_while_platform_can_test(app, creds, paused, net):
    member, tid = owner(app)
    card, _ = _card(member, "ghl")
    assert not card["ready"] and card["connect"]["available"] is False
    assert card["connect"]["status_text"] == "Coming soon"
    assert not card.get("pick") and not card["connect"].get("button")
    assert "Coming soon" in connectors_q.one("Is my CRM connected?", [card])
    assert "OPERATOR_" not in str(card["connect"])
    with tenancy.use(tid):
        assert CS.member_view("ghl")["status"] == "coming_soon"
        assert exec_hub.area_status("ghl_full")["oauth"]["ready"] is False
        assert not C.crm_pending("calendly")
    platform = C.connect_info("ghl", ("leadconnector", "ghl_full"), member=False)
    assert platform["available"] and platform["area"] == "ghl_full"
    assert not net.calls


def test_stale_forms_and_deep_links_do_not_start_provider_or_store_keys(app, creds, paused, net):
    member, tid = owner(app)
    for path in ("/oauth/crm/start?area=ghl_full", "/api/oauth/leadconnector/start",
                 "/oauth/crm/callback?state=old", "/api/oauth/callback/leadconnector?code=old"):
        r = member.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/#/connections?q=ghl"
    for path in ("/api/oauth/leadconnector/start", "/api/oauth/ghl/start", "/api/oauth/ghl_full/start",
                 "/api/oauth/leadconnector/pick", "/api/owner/connections/ghl",
                 "/api/owner/connections/ghl_full", "/api/owner/connections/ghl/verify",
                 "/api/mbang/exec/areas/ghl_full/connect"):
        r = member.post(path, json={"access": "agency", "area": "ghl_full", "values": {"location_id": "DEMO"}})
        assert r.status_code == 409, (path, r.status_code)
        assert "coming_soon" in r.text and "DEMO" not in r.text and "OPERATOR_" not in r.text
    with tenancy.use(tid):
        assert not C.get("ghl")
    assert not net.calls


def test_saved_connection_keeps_its_controls_and_does_not_unlock_a_neighbor(app, creds, paused, net):
    member, tid = owner(app)
    second, _ = owner(app)
    with tenancy.use(tid):
        C.save("ghl", {"location_id": "DEMO", "private_token": "DEMO-local-fixture"}, "test")
        assert not C.crm_pending("ghl_full")
    card, _ = _card(member, "ghl")
    assert card["ready"] and card["connect"]["available"]
    assert _card(second, "ghl")[0]["connect"]["status_text"] == "Coming soon"
    assert member.delete("/api/owner/connections/ghl").status_code == 200
    assert _card(member, "ghl")[0]["connect"]["status_text"] == "Coming soon"
    assert not net.calls


def test_explicit_release_keeps_app_rejection_in_force(app, creds, paused, monkeypatch):
    member, _ = owner(app)
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", "google,leadconnector")
    assert _card(member, "ghl")[0]["connect"]["available"]
    monkeypatch.setattr(CS, "_row", lambda provider: {"state": "provider_rejected"})
    assert _card(member, "ghl")[0]["connect"]["status_text"] == "Coming soon"
    assert member.post("/api/oauth/leadconnector/start", json={}).status_code == 404


def test_unconfigured_app_preserves_not_offered_api_and_browser_fallback(app, paused, monkeypatch, net):
    from operator_ai import oauth_connect
    member, _ = owner(app)
    monkeypatch.setattr(oauth_connect, "missing", lambda p: ["missing"])
    for name in ("leadconnector", "crm", "ghl", "ghl_full"):
        path = f"/api/oauth/{name}/start"
        r = member.post(path, json={})
        assert r.status_code == 404 and "not_offered" in r.text
        assert "coming soon" not in r.text.lower() and "OPERATOR_" not in r.text
        redirect = member.get(path, follow_redirects=False)
        assert redirect.status_code == 303 and redirect.headers["location"] == "/#/connections?q=ghl"
    assert _card(member, "ghl")[0]["connect"]["status_text"] == "Coming soon"
    assert not net.calls
