"""t939u (Junior: connectors must work end to end): a member never sees a Connect button whose start would fail.
 - member_features-hidden connectors (HighLevel, Calendly, TikTok content) show Coming soon with a reason, not a dead Connect;
 - providers whose app credentials the provider rejected on the live check (Salesforce, ClickFunnels, Typeform) are Coming soon until
   a real sign-in records ok;
 - the CRM is named HighLevel in member copy (app/CRM brand names are allowed; only AI model/provider names are not).
CONTROLLED: no network."""
import pytest
from operator_ai import connections as C, connector_states as CS, member_surface, member_features as MF


@pytest.fixture
def clean_states(monkeypatch):
    monkeypatch.setattr(CS, "_row", lambda p: None)
    yield


@pytest.mark.parametrize("p", ["salesforce", "clickfunnels", "typeform"])
def test_rejected_creds_block_until_ok(clean_states, monkeypatch, p):
    assert CS.start_blocked(p)
    monkeypatch.setattr(CS, "_row", lambda q: {"state": "ok"} if q == p else None)
    assert not CS.start_blocked(p)


def test_whop_note_is_gone_and_whop_not_blocked(clean_states):
    assert "whop" not in CS.KNOWN and not CS.start_blocked("whop")


def test_hidden_connector_is_coming_soon_for_members(monkeypatch, clean_states):
    from operator_ai import oauth_connect as oc
    monkeypatch.setattr(oc, "missing", lambda p: [])
    monkeypatch.setattr(oc, "google_rolling_out", lambda aid: False)
    monkeypatch.setattr(MF, "connector_hidden", lambda cid, p="": str(cid) in ("calendly", "ghl") or p == "calendly")
    m = C.connect_info("calendly", ("calendly", "calendly"), True)
    assert m["available"] is False and m["status_text"] == CS.COMING_SOON and "being finished" in m["reason"]
    o = C.connect_info("calendly", ("calendly", "calendly"), False)   # the owner keeps the working button to test it
    assert o["available"] is True
    v = C.connect_info("pipedrive", ("pipedrive", "pipedrive"), True)
    assert v["available"] is True


def test_highlevel_named_in_member_copy():
    assert member_surface.text("GoHighLevel") == "HighLevel"
    assert member_surface.text("Connect GHL to sync") == "Connect HighLevel to sync"
    assert member_surface.text("xAI and Grok") == "the AI service and the AI service"   # AI provider names stay out
