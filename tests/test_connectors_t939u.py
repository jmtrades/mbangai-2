"""t939u (Junior: connectors must work end to end): a member never sees a Connect button whose start would fail.
 - member_features-hidden connectors (HighLevel, Calendly, TikTok content) show Coming soon with a reason, not a dead Connect;
 - app credentials are checked live on the server (creds_check: invalid code at the token endpoint); only invalid_client-type
   answers make a card Coming soon, invalid_grant-type answers leave Connect open (no static block from a stale local copy);
 - the CRM is named HighLevel in member copy (app/CRM brand names are allowed; only AI model/provider names are not).
CONTROLLED: no network."""
import pytest
from operator_ai import connections as C, connector_states as CS, member_surface, member_features as MF


@pytest.fixture
def clean_states(monkeypatch):
    monkeypatch.setattr(CS, "_row", lambda p: None)
    yield


@pytest.mark.parametrize("p", ["salesforce", "clickfunnels"])
def test_no_static_creds_block(clean_states, p):
    assert not CS.start_blocked(p) and p not in CS.KNOWN


def test_typeform_blocked_until_real_signin(clean_states, monkeypatch):
    assert CS.start_blocked("typeform")
    monkeypatch.setattr(CS, "_row", lambda q: {"state": "ok"} if q == "typeform" else None)
    assert not CS.start_blocked("typeform")


class _R:
    def __init__(self, st, body): self.status_code, self.text = st, body


@pytest.mark.parametrize("p,st,body,want", [
    ("salesforce", 400, '{"error":"invalid_grant","error_description":"authentication failure"}', "ok"),
    ("salesforce", 400, '{"error":"invalid_client_id","error_description":"client identifier invalid"}', "rejected"),
    ("clickfunnels", 401, '{"error":"invalid_client"}', "rejected"),
    ("close", 400, '{"error":"invalid_grant"}', "ok"),
    ("typeform", 401, '{"code":"ErrTokenInvalid","description":"access denied"}', "ok"),
    ("typeform", 400, '{"code":"INVALID_AUTHORIZATION"}', "rejected"),
    ("pipedrive", 500, "oops", "unknown"),
])
def test_creds_check_classifies_and_records(monkeypatch, p, st, body, want):
    from operator_ai import oauth_connect as oc
    rows = {}
    monkeypatch.setattr(CS, "_row", lambda q: rows.get(q))
    monkeypatch.setattr(CS, "_put", lambda q, s, r: rows.__setitem__(q, {"state": s, "reason": r}))
    monkeypatch.setattr(oc, "missing", lambda q: [])
    monkeypatch.setattr(oc, "creds", lambda q: ("CID-SECRETLESS-123", "SEC-VALUE-456"))
    sent = {}
    def post(u, d, as_json, basic): sent.update(d); return _R(st, body.replace("access denied", "access denied SEC-VALUE-456"))
    out = CS.creds_check(p, post=post)
    assert out["creds"] == want and "SEC-VALUE-456" not in str(out) and sent["code"].startswith("mbang-creds-check")
    assert CS.start_blocked(p) == (want == "rejected" or p in CS.BROWSER_FAILED)
    if want == "rejected" and p not in CS.BROWSER_FAILED:   # a later accepted check clears the credential-check rejection
        CS.creds_check(p, post=lambda *a: _R(400, '{"error":"invalid_grant"}'))
        assert not CS.start_blocked(p)


def test_whop_note_is_gone_and_whop_not_blocked(clean_states):
    assert "whop" not in CS.KNOWN and not CS.start_blocked("whop")


def test_hidden_connector_is_coming_soon_for_members(monkeypatch, clean_states):
    from operator_ai import oauth_connect as oc, exec_hub
    exec_hub.load_areas()   # t966u: the Calendly card is registered by its area module; the app loads the areas at start, this test must too (it failed alone, passed after other tests)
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
    assert member_surface.text("GoHighLevel") == "your CRM"
    assert member_surface.text("Connect GHL to sync") == "Connect your CRM to sync"
    assert member_surface.text("HighLevel is connected") == "your CRM is connected"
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
