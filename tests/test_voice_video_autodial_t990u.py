"""t990u / t991u: the "Voice and video calls" menu row works (video + voice-only avatar mode), chat no longer says video calls are
"coming soon", and the outbound AI setters get a standing-approval Auto-dial (default OFF) with every compliance guardrail in code.
Offline: nothing here starts a real avatar call or dials a phone."""
import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from operator_ai import auto_dial as AD, avatar_call as AC, db, launch_soon as LS, member_features as MF, settings
from tests.test_api_exec import app, owner  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
NOON = dt.datetime(2026, 12, 4, 12, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()
AFTERNOON = dt.datetime(2026, 12, 4, 15, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()
LATE = dt.datetime(2026, 12, 4, 22, 30, tzinfo=ZoneInfo("Europe/London")).timestamp()
NY_LATE = dt.datetime(2026, 12, 4, 23, 30, tzinfo=ZoneInfo("America/New_York")).timestamp()   # 04:30 next day in London
P1, P2 = "+447700900123", "+447700900456"


def _member(app, programme=True):  # noqa: F811
    from operator_ai import tenancy
    c, tid = owner(app)
    tenancy.set_programme(tid, programme)
    return c, tid


# ------------------------------------------------------------------ menu + coming soon wording
def test_menu_voice_and_video_row_is_clickable_and_opens_the_call_page():
    menu = (ROOT / "web/src/components/SimpleMenu.tsx").read_text(encoding="utf-8")
    soon = menu[menu.index("export const COMING_SOON"):menu.index("];", menu.index("export const COMING_SOON"))]
    assert "Voice and video calls" not in soon and "Phone line" in soon
    assert 'label: VIDEO_CALL.menu' in menu and "location.assign(VIDEO_CALL.href)" in menu
    lib = (ROOT / "web/src/lib/videoCall.ts").read_text(encoding="utf-8")
    assert 'menu: "Voice and video calls"' in lib and 'href: "/video-call"' in lib
    assert MF.COMING_SOON["voice.calls"]["label"] is None


def test_member_screens_no_longer_say_video_calls_are_coming_soon():
    for f in ("web/src/components/MemberCall.tsx", "web/src/views/VoiceAgent.tsx"):
        t = (ROOT / f).read_text(encoding="utf-8")
        assert "Voice and video calls are Coming soon" not in t and 'soon("Call (voice or video)"' not in t
        assert 'href="/video-call"' in t
    land = (ROOT / "web/src/door/Landing.tsx").read_text(encoding="utf-8")
    assert '["Live voice and video calls with the AI", "R"]' not in land and "Voice is coming soon" not in land


def test_chat_answers_about_video_calls_point_to_the_avatar_call(app):  # noqa: F811
    c, _ = _member(app)
    for q in ("can I video call MBang", "can I voice call you", "video call with MBang", "can I talk to MBang on video"):
        r = LS.avatar_question(q)
        assert r and r["reply"] == LS.AVATAR_ANSWER and "Coming soon" not in r["reply"], q
    for q in ("review my sales call video", "how do I get leads to book a video call", "write a video call script for my leads"):
        assert LS.avatar_question(q) is None, q
    r = LS.route("start a video call")
    assert r["reply"] == LS.ANSWERS["voice.calls"] and "Coming soon" not in r["reply"] and "video-call" in r["reply"]
    assert "isn't connected yet" in r["reply"] and "nothing was dialled" in r["reply"]


def test_other_workspaces_never_hear_about_the_avatar(app):  # noqa: F811
    from operator_ai import tenancy
    c, tid = _member(app, programme=False)
    with tenancy.use(tid):
        assert LS.avatar_question("can I video call MBang") is None
        assert LS.route("start a video call")["reply"] == LS.NO_AVATAR_CALLS
    c2, tid2 = _member(app, programme=True)
    with tenancy.use(tid2):
        assert LS.avatar_question("can I video call MBang")["reply"] == LS.AVATAR_ANSWER


# ------------------------------------------------------------------ voice-only mode on /video-call
def test_voice_only_mode_uses_documented_embed_attributes_and_the_same_gate(app):  # noqa: F811
    c, _ = _member(app)
    r = c.get("/video-call?mode=voice")
    assert r.status_code == 200 and AC.LABEL in r.text
    assert 'camera-on-start","off"' in r.text
    assert json.dumps(AC.VOICE_OVERRIDE) in r.text and AC.VOICE_OVERRIDE["customization"]["conversation"]["modality"] == "audio"
    assert 'data-testid="mode-voice"' in r.text and 'data-testid="mode-video"' in r.text
    assert "mode:MODE" in r.text   # the start log records the mode
    assert "camera=(self)" in r.headers["permissions-policy"]


def test_mode_is_logged_and_video_and_voice_share_the_daily_limit(app):  # noqa: F811
    c, _ = _member(app)
    with db.use(db.DB):
        AC._init(); db.x("DELETE FROM avatar_calls"); settings.put("avatar_call_enabled", True); settings.put("avatar_call_per_member_per_day", 1)
    r = c.post("/api/avatar-call/start", json={"conversation_id": "c_voice_1", "mode": "voice"}).json()
    assert r["allowed"] is True
    v = c.get("/api/owner/avatar-call")
    if v.status_code == 200:
        assert v.json()["calls"][0]["mode"] == "voice"
    else:   # a client workspace can't open the owner view: read the row directly
        with db.use(db.DB): assert db.q("SELECT mode FROM avatar_calls", one=True)["mode"] == "voice"
    c.post("/api/avatar-call/end", json={"call_id": r["call_id"]})
    again = c.post("/api/avatar-call/start", json={"conversation_id": "c_video_2", "mode": "video"}).json()
    assert again["allowed"] is False and again["code"] == "limit_member"
    assert AC.clean_mode("VOICE") == "voice" and AC.clean_mode("x") == "video"


# ------------------------------------------------------------------ Auto-dial
@pytest.fixture
def ad(app):  # noqa: F811
    c, tid = owner(app)
    def clean():
        AD._init()
        for t in ("autodial_leads", "autodial_dnc", "autodial_log", "autodial_tps"): db.x(f"DELETE FROM {t}")
        db.x("DELETE FROM settings WHERE k IN (?, 'autodial_daily_cap', 'autodial_per_lead_daily_cap', 'autodial_retry_limit')", (AD.STANDING_KEY,))
    clean()
    with db.use(db.DB): db.x("DELETE FROM settings WHERE k=?", (AD.KILL_KEY,))
    yield c
    clean()


def _on():
    return AD.set_standing({"username": "boss", "role": "owner"}, True, AD.STATEMENT)


def test_auto_dial_defaults_off_and_needs_the_consent_statement(ad):
    assert AD.standing()["on"] is False
    assert "Auto-dial is off" in AD.plan_call(P1, NOON)["reasons"]
    with pytest.raises(Exception): AD.set_standing({"username": "boss"}, True, "yes")
    st = _on()
    assert st["on"] is True and st["by"] == "boss" and st["at"] and st["statement"] == AD.STATEMENT
    off = AD.set_standing({"username": "boss"}, False)
    assert off["on"] is False and off["off_at"]


def test_only_recorded_opt_in_leads_and_source_is_kept(ad):
    _on()
    assert "no recorded opt-in to calls for this lead" in AD.plan_call(P1, NOON)["reasons"]
    with pytest.raises(Exception): AD.record_optin(P1, "bought_list", tz="Europe/London")
    L = AD.record_optin(P1, "form", name="Ann", tz="Europe/London", detail="application form, calls box ticked")
    assert L["consent_source"] == "form" and L["consent_at"]
    g = AD.plan_call(P1, NOON)
    assert not any("opt-in" in r for r in g["reasons"])


def test_calling_hours_in_the_leads_own_time_zone(ad):
    _on()
    AD.record_optin(P1, "booking", tz="America/New_York")
    assert not any("calling hours" in r for r in AD.plan_call(P1, AFTERNOON)["reasons"])   # 10:00 in New York
    g = AD.plan_call(P1, NY_LATE)                                                              # 23:30 in New York
    assert any("outside calling hours" in r for r in g["reasons"]) and g["next_allowed"] > NY_LATE
    AD.record_optin(P2, "booking")                                                             # no time zone
    assert any("time zone isn't recorded" in r for r in AD.plan_call(P2, NOON)["reasons"])


def test_stop_or_dont_call_adds_to_dnc_immediately(ad):
    _on()
    AD.record_optin(P1, "inbound_message", tz="Europe/London")
    assert AD.lead_said(P1, "please don't call me again")["dnc"] is True and AD.on_dnc(P1)
    assert any("do-not-call" in r for r in AD.plan_call(P1, NOON)["reasons"])
    AD.record_optin(P2, "form", tz="Europe/London")
    assert AD.lead_said(P2, "STOP")["dnc"] is True


def test_owner_kill_switch_stops_all_dialling(ad):
    _on()
    AD.record_optin(P1, "form", tz="Europe/London")
    AD.set_kill_switch({"username": "owner", "role": "owner"}, True)
    try:
        assert any("kill switch" in r for r in AD.plan_call(P1, NOON)["reasons"])
    finally:
        AD.set_kill_switch({"username": "owner", "role": "owner"}, False)


class FakeCRM:
    """A stand-in HighLevel: records what would have been sent. Nothing leaves the test."""
    # This existing fixture exercises only the offline transport. The approval tests
    # also run this recorder with simulated=False through the real owner tap path.
    simulated = True
    name, label, can_dial = "highlevel", "HighLevel", True

    def __init__(self, discloses=True, numbers=("+447700900999",), dnd=False, result=None):
        self.discloses, self.numbers, self.dnd, self.result = discloses, list(numbers), dnd, result
        self.enrolled, self.notes = [], []

    def voice_numbers(self): return self.numbers
    def find_or_create_contact(self, phone, name, consent): return {"id": "c_" + phone[-4:], "phone": phone, "dnd": self.dnd}
    def contact_dnd(self, c): return bool(c.get("dnd"))
    def agent_discloses(self, agent_id): return self.discloses
    def place_call(self, cid, wf): self.enrolled.append((cid, wf)); return f"{cid}:{wf}"
    def call_result(self, cid, since): return self.result
    def write_back(self, cid, outcome, note): self.notes.append((cid, outcome, note))


@pytest.fixture
def ready(ad, monkeypatch):
    """Everything on the readiness checklist done, against the stand-in CRM; real network refused."""
    from operator_ai import call_bridge as B
    from operator_ai.live import ghl_http, net
    def boom(*a, **k): raise AssertionError("no real network in tests")
    monkeypatch.setattr(ghl_http, "request", boom); monkeypatch.setattr(net, "request", boom)
    for k, v in ((B.WORKFLOW_KEY, "wf_test123"), (B.AGENT_KEY, "agent_test123"), (B.CAPTURE_KEY, True)): settings.put(k, v)
    with db.use(db.DB): settings.put(B.PLATFORM_KEY, True)
    for k in (B.NUMBER_CACHE, B.AGENT_CACHE): db.x("DELETE FROM settings WHERE k=?", (k,))
    crm = FakeCRM()
    monkeypatch.setattr(B, "provider", lambda: crm)
    for ph in (P1, P2): AD.record_tps(ph, False, "test screening")
    yield crm
    for k in (B.WORKFLOW_KEY, B.AGENT_KEY, B.CAPTURE_KEY, B.SMS_KEY, B.NUMBER_CACHE, B.AGENT_CACHE): db.x("DELETE FROM settings WHERE k=?", (k,))
    with db.use(db.DB): db.x("DELETE FROM settings WHERE k=?", (B.PLATFORM_KEY,))
    db.x("DELETE FROM autodial_tps")


def test_caps_and_retry_limits(ready):
    crm = ready
    _on()
    AD.record_optin(P1, "form", tz="Europe/London")
    settings.put("autodial_per_lead_daily_cap", 1)
    a = AD.attempt(P1, NOON)
    assert a["outcome"] == "dialling" and a["dialled"] is True and crm.enrolled == [("c_0123", "wf_test123")]
    db.x("UPDATE autodial_log SET outcome='no_answer' WHERE id=?", (a["log_id"],))
    b = AD.attempt(P1, NOON + 60)
    assert b["outcome"] == "blocked" and any("today's calls" in r for r in b["reasons"])
    settings.put("autodial_retry_limit", 1)
    day = 86400
    a2 = AD.attempt(P1, NOON + day)                                          # 2nd unanswered attempt = 1 retry: allowed
    assert a2["outcome"] == "dialling"
    db.x("UPDATE autodial_log SET outcome='busy' WHERE id=?", (a2["log_id"],))
    c3 = AD.attempt(P1, NOON + 2 * day)                                      # would be the 2nd retry: blocked
    assert c3["outcome"] == "blocked" and any("retry limit" in r for r in c3["reasons"])
    settings.put("autodial_daily_cap", 0)
    AD.record_optin(P2, "form", tz="Europe/London")
    assert any("call cap" in r for r in AD.plan_call(P2, NOON + 5 * day)["reasons"])


def test_not_connected_never_uses_up_caps_or_retries(ad):
    _on()
    AD.record_optin(P1, "form", tz="Europe/London"); AD.record_tps(P1, False)
    for k in range(4):
        a = AD.attempt(P1, NOON + k * 60)
        assert a["outcome"] == "not_connected" and a["dialled"] is False
    assert AD.plan_call(P1, NOON + 600)["allowed"] is True


def test_every_attempt_is_logged_with_outcome_and_disclosure_and_nothing_dials(ad):
    _on()
    AD.record_optin(P1, "form", tz="Europe/London"); AD.record_tps(P1, False)
    AD.attempt(P1, NOON)
    AD.attempt(P2, NOON)   # no opt-in: blocked
    v = AD.owner_view()
    outs = [c["outcome"] for c in v["calls"]]
    assert "not_connected" in outs and "blocked" in outs and all(c["dialled"] == 0 for c in v["calls"])
    assert all("AI assistant" in (c["disclosure"] or "") for c in v["calls"])
    assert v["connection"]["connected"] is False and v["connection"]["status_text"].startswith("Calling isn't connected yet")
    assert [i["label"] for i in v["connection"]["checklist"]] == ["CRM connected", "A phone number on it", "Consent capture on", "Auto-dial on"]
    assert AD.opening_line("Acme").startswith("Hi, this is an AI assistant calling on behalf of Acme.")


def test_api_signed_out_and_member_demo(app):  # noqa: F811
    assert TestClient(app).get("/api/autodial").status_code == 401
    c, _ = owner(app)
    r = c.get("/api/autodial")
    assert r.status_code == 200 and r.json()["standing"]["on"] is False


def test_outcome_route_logs_and_opt_out_goes_to_dnc(ad):
    c = ad
    _on()
    AD.record_optin(P1, "form", tz="Europe/London"); AD.record_tps(P1, False)
    AD.attempt(P1, NOON)
    lid = AD.owner_view()["calls"][0]["id"]
    # the test client is a member workspace with its own database; call the handler's logic directly in this database
    out = AD.record_outcome(lid, "qualified", "don't call me again")
    assert out["dnc"] is True and AD.on_dnc(P1)
    assert AD.owner_view()["calls"][0]["outcome"] == "qualified"
    with pytest.raises(Exception): AD.record_outcome(lid, "nonsense")
    assert c.post("/api/autodial/outcome", json={}).status_code == 400   # the route exists and validates
