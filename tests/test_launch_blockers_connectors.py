"""The five historically blocked connectors stay Coming soon for members, with no dead OAuth start."""
import pytest
from operator_ai import connector_states as CS, oauth_connect as oc

FIVE = ("clickfunnels", "figma", "close", "square", "typeform")


@pytest.fixture
def defaults(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    monkeypatch.setattr(CS, "_row", lambda q: None)


@pytest.mark.parametrize("p", FIVE)
def test_five_blocked_connectors_are_coming_soon_for_members(defaults, p):
    assert CS.start_blocked(p) is True


def test_clickfunnels_authorize_asks_for_a_new_installation():
    extra = oc.PROV["clickfunnels"].get("extra") or {}
    assert extra.get("new_installation") == "true"
    assert extra.get("grant_type") == "authorization_code"


def test_member_start_of_each_blocked_connector_is_not_offered(defaults, monkeypatch):
    from fastapi import HTTPException
    from operator_ai import api_oauth as AO, exec_hub as hub
    monkeypatch.setattr(AO, "_owner", lambda u: None)
    monkeypatch.setattr(hub, "_is_member", lambda: True)
    monkeypatch.setattr(AO, "_start_inner", lambda *a, **k: pytest.fail("a member reached the provider start"))
    for p in FIVE:
        for n in oc._envn(p):
            monkeypatch.setenv(n, "TEST-" + n)
        with pytest.raises(HTTPException) as e:
            AO._start(p, "", None, {"username": "m"})
        assert e.value.status_code == 404 and e.value.detail["kind"] == "not_offered"
