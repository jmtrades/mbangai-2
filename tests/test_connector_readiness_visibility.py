"""Members must see the same sign-in eligibility in Connections and chat."""
import pytest
from operator_ai import (api_oauth, connections as C, connector_health, connector_states as CS,
                         connectors_q, exec_hub, meta_ads, oauth_connect, tenancy)
from tests.exec_fakes import tenant


@pytest.mark.parametrize("cid", ["ghl", "email_send", "calendly", "notify"])
def test_alternate_fields_do_not_advertise_a_blocked_member_card(monkeypatch, cid):
    exec_hub.load_areas()
    monkeypatch.setattr(oauth_connect, "missing", lambda provider: ["missing"])
    with tenancy.use(tenant()):
        row = next(r for r in C.status(for_member=True) if r["id"] == cid)
        info = row["connect"]
        assert row.get("private") or info.get("alt_key")
        assert not info["available"] and info["status_text"] == "Coming soon"
        assert connectors_q._soon(row)
        assert CS.member_view(cid)["status"] == "coming_soon"
        assert not connectors_q._soon({**row, "ready": True})
        assert not connectors_q._soon({**row, "connect": {**info, "available": True}})


@pytest.mark.parametrize("cid", ["twilio", "whatsapp", "social_meta", "meta_ads"])
def test_incomplete_registration_and_platform_setup_match_chat(monkeypatch, cid):
    exec_hub.load_areas()
    monkeypatch.setattr(api_oauth, "_registered", lambda k: k not in ("twilio", "whatsapp"))
    monkeypatch.setattr(meta_ads, "app_config", lambda: {"ready": False})
    with tenancy.use(tenant()):
        row = next(r for r in C.status(for_member=True) if r["id"] == cid)
        assert connectors_q._soon(row)
        assert CS.member_view(cid)["status"] == "coming_soon"


def test_guided_setup_requires_a_real_connection_check(monkeypatch):
    with tenancy.use(tenant()):
        assert C.connect_info("telegram", None, True).get("guided")
        monkeypatch.setitem(C.CONN["telegram"], "test", None)
        assert C.connect_info("telegram", None, True)["status_text"] == "Coming soon"
        assert CS.member_view("telegram")["status"] == "coming_soon"


def test_health_exception_never_asserts_a_working_connection(monkeypatch):
    def unreadable(*args):
        raise RuntimeError("unreadable")
    monkeypatch.setattr(connector_health, "health", unreadable)
    with tenancy.use(tenant()):
        view = CS.member_view("discord", connected=True)
        assert view["health"] == "not_tested" and view["fix"]["action"] == "test"
        assert "unreadable" not in str(view)


@pytest.mark.parametrize("kind", ["key", "oauth"])
def test_release_diagnostic_cannot_override_an_explicit_registration_block(monkeypatch, kind):
    from operator_ai import deploy_checks
    monkeypatch.setattr(C, "connect_info", lambda *args, **kw: {
        "kind": kind, "status_text": "Coming soon", "available": False, "alt_key": "Manual"
    })
    assert deploy_checks._route("figma") == "setup_blocked"
