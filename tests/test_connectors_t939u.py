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


def test_connectors_answer_matches_the_page():
    """t939u deploy 2: the chat list uses the same Connected / You can connect / Coming soon split as the page."""
    from operator_ai import connectors_q as Q
    cards = [
        {"id": "pipedrive", "title": "Pipedrive", "group": "CRM", "ready": True,
         "badge": {"state": "connected", "text": "Connected · tested 05 Dec 10:00"},
         "connect": {"kind": "oauth", "available": True}},
        {"id": "notion", "title": "Notion", "group": "Files and work", "ready": False,
         "badge": {"state": "not_connected", "text": "Not connected"},
         "connect": {"kind": "oauth", "available": True}},
        {"id": "ghl", "title": "HighLevel", "group": "CRM", "ready": False,
         "badge": {"state": "not_connected", "text": "Not connected"},
         "connect": {"kind": "oauth", "available": False, "status_text": "Coming soon",
                     "reason": "HighLevel sign-in is being finished and checked on our side; it will switch on here once it's proven."}},
        {"id": "google_ads", "title": "Google Ads (launch, monitor, pause, scale)", "group": "Ads", "ready": False,
         "connect": {"kind": "oauth", "available": False, "status_text": "Coming soon",
                     "reason": "Waiting on Google to verify the app for this access (Gmail, Calendar, Sheets and Ads); signing in with Google already works."}},
        {"id": "sheets", "title": "Google Sheets (reporting)", "group": "Files and work", "ready": False,
         "connect": {"kind": "oauth", "available": False, "status_text": "Coming soon",
                     "reason": "Waiting on Google to verify the app for this access (Gmail, Calendar, Sheets and Ads); signing in with Google already works."}},
        {"id": "activecampaign", "title": "ActiveCampaign", "group": "CRM", "ready": False,
         "connect": {"kind": "key", "guided": True}},
        {"id": "telegram", "title": "Telegram bot", "group": "Messaging", "ready": True,
         "badge": {"state": "untested", "text": "Saved, not tested yet"},
         "connect": {"kind": "key", "guided": True}},
        {"id": "twilio", "title": "SMS and phone (Twilio)", "group": "Messaging", "ready": True,
         "badge": {"state": "error", "text": "Error: the test failed"},
         "connect": {"kind": "key", "guided": True}},
    ]
    out = Q.answer(cards)
    assert "Connected right now: Pipedrive." in out
    assert "Saved but not tested yet: Telegram bot." in out
    assert "Needs attention: SMS and phone (Twilio) (Error: the test failed)" in out
    assert "You can connect these accounts now." in out and "- CRM: ActiveCampaign" in out and "- Files and work: Notion" in out
    assert "Pipedrive" not in out.split("You can connect these accounts now.")[1].split("These aren't ready to connect yet.")[0]
    assert "HighLevel" not in out.split("You can connect these accounts now.")[1].split("These aren't ready to connect yet.")[0]
    assert "These aren't ready to connect yet." in out
    assert "HighLevel: HighLevel sign-in is being finished and checked on our side; it will switch on here once it's proven." in out
    assert "Google Ads, Google Sheets (reporting): Waiting on Google to verify the app for this access" in out


def test_connectors_answer_reads_the_page_inventory(monkeypatch):
    from operator_ai import connectors_q as Q, connections as C
    seen = {}
    def _status(*, for_member=False, cid=None):
        seen["for_member"] = for_member
        return [{"id": "notion", "title": "Notion", "group": "Files and work", "platform": False, "ready": False,
                 "connect": {"kind": "oauth", "available": True}}]
    monkeypatch.setattr(C, "status", _status)
    out = Q.answer()
    assert seen["for_member"] is None
    assert "You can connect these accounts now." in out and "Notion" in out and "These aren't ready to connect yet." not in out


def test_stripe_pay_is_a_member_key_form(monkeypatch, clean_states):
    """t940u: members paste their own restricted Stripe key; platform Connect is not offered."""
    from operator_ai import connections as C, oauth_connect as oc
    monkeypatch.setattr(oc, "missing", lambda p: [])
    monkeypatch.setattr(oc, "google_rolling_out", lambda aid: False)
    w = C._wiring_map()
    assert "stripe_pay" not in w
    info = C.connect_info("stripe_pay", w.get("stripe_pay"), True)
    assert info["kind"] == "key" and info.get("guided") is True
    assert info.get("available") is not False   # a key form is not Coming soon


def test_connectors_answer_headings_survive_member_safe():
    from operator_ai import connectors_q as Q, agent
    cards = [
        {"id": "notion", "title": "Notion", "group": "Files and work", "ready": False,
         "connect": {"kind": "oauth", "available": True}},
        {"id": "ghl", "title": "HighLevel", "group": "CRM", "ready": False,
         "connect": {"kind": "oauth", "available": False, "reason": "HighLevel sign-in is being finished and checked on our side; it will switch on here once it's checked."}},
    ]
    raw = Q.answer(cards)
    assert "You can connect these accounts now." in raw and "These aren't ready to connect yet." in raw
    out = agent.safe(raw)
    assert "You can connect these accounts now." in out
    assert "These aren't ready to connect yet." in out
    assert "HighLevel sign-in is being finished" in out
