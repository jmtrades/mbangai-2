"""Auto-dial pieces (7 Dec): opt-in capture, the scheduler, and the CRM call bridge (HighLevel first). Nothing dials: every network
path is refused in these tests and a stand-in CRM records what would have been sent."""
import pytest

from operator_ai import auto_dial as AD, call_bridge as B, db, settings
from operator_ai.live import ghl_http, net
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_voice_video_autodial_t990u import AFTERNOON, NOON, LATE, P1, P2, FakeCRM, _on, ad, ready  # noqa: F401


@pytest.fixture
def nonet(monkeypatch):
    def boom(*a, **k): raise AssertionError("no real network in tests")
    monkeypatch.setattr(ghl_http, "request", boom); monkeypatch.setattr(net, "request", boom)


# ---------------------------------------------------------------- 1. opt-in capture
def test_form_tick_box_records_consent_with_its_source(ad, nonet):
    assert AD.capture({"name": "Ann", "phone": "+44 7700 900123"}, "form") is None              # no tick, no statement: nothing
    L = AD.capture({"name": "Ann", "phone": "07700 900123", "call_consent": "1"}, "form", "funnel:x")
    assert L["phone"] == P1 and L["consent_source"] == "form" and L["tz"] == "Europe/London" and "ticked" in L["consent_detail"]
    B2 = AD.capture({"name": "Bo", "phone": P2, "when": "Thu 3pm", "message": "please call me after 5"}, "booking")
    assert B2["consent_source"] == "booking" and "wrote" in B2["consent_detail"]
    assert AD.capture({"phone": "+15555550123", "message": "don't call me, email only"}, "form") is None
    us = AD.capture({"phone": "+12125550123", "call_consent": "on"}, "form")
    assert us and us["tz"] is None   # +1 spans zones: no guess, so the scheduler won't call until a zone is recorded


def test_inbound_message_call_me_opts_in_and_stop_goes_to_dnc(ad, nonet):
    L = AD.on_inbound_message(P1, "Yes please call me tomorrow", "sms")
    assert L["consent_source"] == "inbound_message" and "sms" in L["consent_detail"]
    assert AD.on_inbound_message(P1, "STOP", "sms") == {"dnc": True} and AD.on_dnc(P1)
    assert AD.on_inbound_message(P2, "please don't ring me", "sms") == {"dnc": True} and AD.on_dnc(P2)
    assert AD.capture({"phone": P2, "call_consent": "1"}, "form") is None   # on the DNC list: a later tick never re-opts them in


def test_consent_box_only_shows_when_capture_is_on(ad):
    db.x("DELETE FROM settings WHERE k=?", (B.CAPTURE_KEY,))
    assert AD.consent_field_html() == ""
    settings.put(B.CAPTURE_KEY, True)
    try:
        h = AD.consent_field_html()
        assert 'name="call_consent"' in h and "AI assistant" in h and "checked" not in h   # optional, never pre-ticked
    finally:
        db.x("DELETE FROM settings WHERE k=?", (B.CAPTURE_KEY,))


def test_capture_is_wired_into_forms_bookings_and_inbound_sms():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "operator_ai"
    assert "auto_dial.capture(fields" in (root / "autofunnel.py").read_text()
    assert "auto_dial.capture(f," in (root / "vslfunnel.py").read_text() and "_call_box()" in (root / "vslfunnel.py").read_text()
    assert "auto_dial.on_inbound_message(n, text" in (root / "channels.py").read_text()
    assert (root / "sites.py").read_text().count("_call_box()") >= 2


# ---------------------------------------------------------------- TPS
def test_uk_numbers_need_a_recent_tps_screen(ad, nonet):
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    assert any("TPS in the last 28 days" in r for r in AD.plan_call(P1, NOON)["reasons"])
    AD.record_tps(P1, True)
    assert any("on the TPS" in r for r in AD.plan_call(P1, NOON)["reasons"])
    AD.record_tps(P1, False)
    assert not any("TPS" in r for r in AD.plan_call(P1, NOON)["reasons"])
    assert AD.tps_reason("+12125550123") is None   # not a UK number


# ---------------------------------------------------------------- 2. the scheduler
def test_scheduler_does_nothing_while_auto_dial_is_off_or_killed(ad, nonet):
    AD.record_optin(P1, "form", tz="Europe/London")
    assert AD.tick(NOON) == {"ran": False, "why": "Auto-dial is off"}
    _on(); AD.set_kill_switch({"username": "owner", "role": "owner"}, True)
    try: assert AD.tick(NOON)["why"] == "kill switch on"
    finally: AD.set_kill_switch({"username": "owner", "role": "owner"}, False)
    assert AD.owner_view()["calls"] == []


def test_scheduler_logs_each_decision_once_and_stays_inert_when_not_connected(ad, nonet):
    _on()
    AD.record_optin(P1, "form", tz="Europe/London"); AD.record_tps(P1, False)
    AD.record_optin(P2, "form", tz="Europe/London"); AD.add_dnc(P2, "asked")
    out = AD.tick(NOON)
    assert out["ran"] and out["not_connected"] == 1 and out["skipped"] == 1 and out["queued"] == 0
    calls = AD.owner_view()["calls"]
    nc = [c for c in calls if c["outcome"] == "not_connected"]; sk = [c for c in calls if c["outcome"] == "skipped"]
    assert len(nc) == 1 and "queued, not connected" in nc[0]["reasons"][0] and nc[0]["dialled"] == 0
    assert len(sk) == 1 and any("do-not-call" in r for r in sk[0]["reasons"])
    db.x("UPDATE autodial_leads SET next_check=NULL")
    AD.tick(NOON + 7200)                                  # same day, same decisions: no new log rows
    assert len(AD.owner_view()["calls"]) == 2


def test_scheduler_respects_calling_hours(ad, nonet):
    _on(); AD.record_optin(P1, "form", tz="Europe/London"); AD.record_tps(P1, False)
    AD.tick(LATE)
    c = AD.owner_view()["calls"][0]
    assert c["outcome"] == "skipped" and any("outside calling hours" in r for r in c["reasons"])
    assert AD.lead(P1)["next_check"] > LATE


def test_scheduler_queues_through_the_crm_and_writes_results_back(ready):
    crm = ready
    _on(); AD.record_optin(P1, "form", name="Ann", tz="Europe/London")
    out = AD.tick(NOON, p=crm)
    assert out["queued"] == 1 and crm.enrolled == [("c_0123", "wf_test123")]
    row = AD.owner_view()["calls"][0]
    assert row["outcome"] == "dialling" and row["dialled"] == 1 and row["crm_contact"] == "c_0123"
    crm.result = {"outcome": "booked", "summary": "Booked Thu 3pm", "transcript": "", "id": "log1"}
    assert AD.collect_results(NOON + 600, p=crm) == 1
    assert AD.owner_view()["calls"][0]["outcome"] == "booked"
    cid, outcome, note = crm.notes[-1]
    assert cid == "c_0123" and outcome == "booked" and "Booked Thu 3pm" in note and "said it was an AI" in note


def test_crm_do_not_disturb_blocks_and_adds_to_dnc(ready):
    crm = ready; crm.dnd = True
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    a = AD.attempt(P1, NOON, p=crm)
    assert a["outcome"] == "blocked" and not crm.enrolled and AD.on_dnc(P1)


def test_agent_must_say_it_is_an_ai_or_nothing_dials(ready):
    crm = ready; crm.discloses = False
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    a = AD.attempt(P1, NOON, p=crm)
    assert a["outcome"] == "not_connected" and not crm.enrolled
    assert any("say it's an AI" in r for r in a["reasons"])


def test_stop_in_the_call_transcript_goes_to_dnc(ready):
    crm = ready
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    AD.tick(NOON, p=crm)
    crm.result = {"outcome": "connected", "summary": "", "transcript": "Lead: stop calling me", "id": "x"}
    AD.collect_results(NOON + 600, p=crm)
    assert AD.on_dnc(P1)


# ---------------------------------------------------------------- 3. the bridge: readiness and inertness
def test_readiness_checklist_and_a2p_only_when_texting(ad, nonet):
    r = B.readiness()
    assert [i["label"] for i in r["items"]] == ["CRM connected", "A phone number on it", "Consent capture on", "Auto-dial on"]
    assert r["ready"] is False and "live calling isn't switched on for this platform yet" in r["blockers"]
    settings.put(B.SMS_KEY, True)
    try: assert B.readiness()["items"][-1]["label"].startswith("A2P registration")
    finally: db.x("DELETE FROM settings WHERE k=?", (B.SMS_KEY,))


def test_place_is_a_no_op_without_readiness(ad, nonet):
    crm = FakeCRM()
    res = B.place({"phone": P1, "name": "Ann"}, "form", p=crm)
    assert res["placed"] is False and res["outcome"] == "not_connected" and not crm.enrolled and res["missing"]


def test_platform_switch_is_box_only_and_off_by_default():
    assert "autodial_calls_enabled" in settings.BOX_ONLY
    with db.use(db.DB): assert settings.get(B.PLATFORM_KEY, False) is False


def test_protected_location_is_never_used(ad, monkeypatch, nonet):
    from operator_ai import connections, test_accounts as TA
    from operator_ai.adapters import ghl
    monkeypatch.setattr(ghl, "gates", lambda: {"ok": True, "reasons": []})
    monkeypatch.setattr(connections, "get", lambda *a, **k: {"private_token": "x", "location_id": next(iter(TA.GHL_NEVER))})
    assert B.provider() is None


def test_hubspot_is_listed_as_cant_dial():
    assert B.HubSpotNoDial.can_dial is False and B.PROVIDERS[0] == "highlevel"


def test_crm_setup_route(ad, nonet):
    c = ad
    r = c.post("/api/autodial/crm", json={"workflow_id": "bad id!"})
    assert r.status_code in (400, 403)


# ---------------------------------------------------------------- 8 Dec review (Claude): docs-checked HighLevel calls and three tightenings
class _Adapter:
    """Records the requests the HighLevel provider would make (path, params, version). Nothing leaves the test."""
    loc = "loc_test"

    def __init__(self, replies): self.replies, self.calls = replies, []

    def _req(self, method, path, **kw):
        self.calls.append((method, path, kw)); return self.replies.get(path, {})


def test_highlevel_agent_lookup_follows_the_documented_call():
    a = _Adapter({"/voice-ai/agents/ag1": {"id": "ag1", "welcomeMessage": "Hi, this is an AI assistant calling for Calm Physio."}})
    assert B.HighLevelProvider(a).agent_discloses("ag1") is True
    m, path, kw = a.calls[0]
    assert (m, path) == ("GET", "/voice-ai/agents/ag1") and kw["params"] == {"locationId": "loc_test"} and kw["version"] == B.VOICE_AI_VERSION
    b = _Adapter({"/voice-ai/agents/ag2": {"id": "ag2", "welcomeMessage": "Hi, it's Sam from Calm Physio.", "agentPrompt": "You are an AI assistant"}})
    assert B.HighLevelProvider(b).agent_discloses("ag2") is False   # only the line the lead HEARS first counts, never the hidden prompt


def test_highlevel_call_log_without_a_status_field_reads_as_connected_or_booked():
    log = {"id": "l1", "contactId": "c1", "createdAt": "2026-12-04T12:05:00Z", "summary": "Asked about pricing", "transcript": "...", "executedCallActions": []}
    a = _Adapter({"/voice-ai/dashboard/call-logs": {"callLogs": [log], "total": 1}})
    r = B.HighLevelProvider(a).call_result("c1", NOON - 60)
    assert r["outcome"] == "connected" and r["summary"] == "Asked about pricing"
    assert a.calls[0][2]["params"]["locationId"] == "loc_test" and a.calls[0][2]["params"]["contactId"] == "c1"
    log2 = dict(log, executedCallActions=[{"actionType": "APPOINTMENT_BOOKING"}])
    a2 = _Adapter({"/voice-ai/dashboard/call-logs": {"callLogs": [log2]}})
    assert B.HighLevelProvider(a2).call_result("c1", NOON - 60)["outcome"] == "booked"
    assert B.HighLevelProvider(_Adapter({"/voice-ai/dashboard/call-logs": {"callLogs": []}})).call_result("c1", NOON - 60) is None


def test_highlevel_numbers_and_enrolment_shapes():
    a = _Adapter({"/phone-system/numbers/location/loc_test": {"numbers": [{"phoneNumber": "+447700900999", "capabilities": {"voice": True, "sms": True}},
                                                                            {"phoneNumber": "+447700900998", "capabilities": {"voice": False}}]},
                  "/contacts/c1/workflow/wf1": {"succeded": True}})
    p = B.HighLevelProvider(a)
    assert p.voice_numbers() == ["+447700900999"]
    assert p.place_call("c1", "wf1") == "c1:wf1" and a.calls[-1][0] == "POST"
    with pytest.raises(RuntimeError): B.HighLevelProvider(_Adapter({})).place_call("c1", "wf1")
    assert p.contact_dnd({"dndSettings": {"Call": {"status": "active"}}}) and not p.contact_dnd({"dndSettings": {"Call": {"status": "inactive"}}})


def test_voice_ai_version_header_reaches_the_guarded_request():
    assert ghl_http.headers("t")["Version"] == ghl_http.VERSION and ghl_http.headers("t", "2021-04-15")["Version"] == "2021-04-15"


def test_disclosure_is_checked_again_right_before_each_call(ready):
    crm = ready
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    assert B.readiness(p=crm)["ready"]            # cached as disclosing
    crm.discloses = False                          # the member edits the agent's greeting afterwards
    a = AD.attempt(P1, NOON, p=crm)
    assert a["outcome"] == "not_connected" and not crm.enrolled and any("say it's an AI" in r for r in a["reasons"])
    assert not B.readiness(p=crm)["ready"]        # and the card shows it straight away


US = "+12125550123"


def test_us_numbers_need_the_ticked_written_statement(ready):
    crm = ready; _on()
    AD.on_inbound_message(US, "please call me", "sms")
    db.x("UPDATE autodial_leads SET tz='America/New_York' WHERE phone=?", (US,))
    g = AD.plan_call(US, AFTERNOON)
    assert not g["allowed"] and any("ticked written consent" in r for r in g["reasons"])
    assert AD.attempt(US, AFTERNOON, p=crm)["outcome"] == "blocked" and not crm.enrolled
    L = AD.capture({"phone": US, "call_consent": "1", "tz": "America/New_York"}, "form", "funnel:x")
    assert AD.written_consent(L) and "AI assistant" in L["consent_detail"]
    assert AD.plan_call(US, AFTERNOON)["allowed"]
    uk = AD.on_inbound_message(P1, "yes call me", "sms")
    assert not AD.written_consent(uk) and AD.plan_call(P1, NOON)["allowed"]   # the +1 rule doesn't change other countries


def test_results_are_still_collected_after_auto_dial_is_turned_off(ready):
    crm = ready
    _on(); AD.record_optin(P1, "form", tz="Europe/London")
    AD.tick(NOON, p=crm)
    AD.set_standing({"username": "owner", "role": "owner"}, False)
    crm.result = {"outcome": "booked", "summary": "Booked Fri 10am", "transcript": "", "id": "log9"}
    assert AD.tick(NOON + 600, p=crm) == {"ran": False, "why": "Auto-dial is off"}
    assert AD.owner_view()["calls"][0]["outcome"] == "booked" and crm.notes and len(crm.enrolled) == 1
