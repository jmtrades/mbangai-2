"""28 Oct parity build: voice agent (browser + Twilio phone), consented voice clone gate, GoHighLevel adapter (mock + live via fake
transport), WhatsApp + website widget + unified inbox, live delivery gates. Invariants: zero AI calls in the demo, nothing sent,
every outward step is an approval-queue draft, switches OFF by default."""
import base64, hashlib, hmac, json
import httpx, pytest
from operator_ai import db, settings
from operator_ai.live import net, twilio
from operator_ai.adapters import ghl
from tests.test_parity_v3 import client, _no_ai

def test_switches_default_off():
    from operator_ai import tenancy
    for k in settings.LIVE_SWITCHES:
        assert settings.DEFAULTS[k] is False and tenancy.DEFAULT_SETTINGS[k] is False and k in settings.BOX_ONLY

def test_voice_agent_coach_typed_turn_cited_and_measured(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    h = o.get("/api/voice/agent").json()
    assert "coach" in h["modes"] and "setter" in h["modes"] and "browser" in h["tts"]["engine"] and h["tts"]["live"] is False
    assert o.post("/api/voice/agent/start", json={"consent": False}).status_code == 400          # consent first
    s = o.post("/api/voice/agent/start", json={"consent": True, "mode": "coach"}).json()
    assert "an AI" in s["greeting"]
    t = o.post(f"/api/voice/agent/{s['session_id']}/turn", json={"text": "How do I improve my show rate?"}).json()
    assert t["heard"] and t["answer"] and "[S" not in t["speak"]
    tm = t["timings"]; assert tm["stt_ms"] == 0 and tm["total_ms"] >= tm["brain_ms"] + tm["stt_ms"] and isinstance(tm["total_ms"], int), tm   # typed turn: no STT; total covers the stages
    assert t["citations"] or t["covered"] == "no"
    x = o.post(f"/api/voice/agent/{s['session_id']}/turn", json={"text": "What's the capital of Peru?"}).json()
    assert x["citations"] == [] and x["label"] == "flagged for the team"
    o.post(f"/api/voice/agent/{s['session_id']}/end").json()
    m = o.get("/api/voice/metrics").json(); assert m["turns"] >= 2 and m["total_ms"]["p50"] is not None
    assert calls == []

def test_voice_setter_qualifies_offers_two_slots_and_queues_booking(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    s = o.post("/api/voice/agent/start", json={"consent": True, "mode": "setter"}).json()
    sid = s["session_id"]
    said = ["I saw your ad and want more clients", "Ten new clients a month", "I do referrals only", "No consistent lead flow", "Straight away", "Just me"]
    outs = [o.post(f"/api/voice/agent/{sid}/turn", json={"text": t}).json() for t in said]
    assert outs[-1]["label"] == "offering two free slots" and " or " in outs[-1]["answer"]
    b = o.post(f"/api/voice/agent/{sid}/turn", json={"text": "The first one works"}).json()
    assert b["booking"]["queue_id"]
    q = db.q("SELECT * FROM queue WHERE id=?", (b["booking"]["queue_id"],), one=True)
    assert q["status"] == "pending" and q["kind"] == "ghl-change"
    assert client("setter").post(f"/api/queue/{q['id']}/decide", json={"decision": "approved"}).status_code == 403   # owner-only
    d = o.post(f"/api/queue/{q['id']}/decide", json={"decision": "approved"}).json()
    assert "MOCK GoHighLevel" in d["delivery"]
    assert calls == []

def test_voice_setter_respects_opt_out(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    sid = o.post("/api/voice/agent/start", json={"consent": True, "mode": "setter"}).json()["session_id"]
    r = o.post(f"/api/voice/agent/{sid}/turn", json={"text": "Not interested, stop calling"}).json()
    assert r["label"] == "opt-out respected"

def test_student_cannot_use_setter_mode():
    s = client("student")
    assert s.post("/api/voice/agent/start", json={"consent": True, "mode": "setter"}).status_code == 403

def _tone_wav(secs):
    """A 220 Hz mono 16 kHz 16-bit tone of `secs` seconds, written with the standard library (no ffmpeg binary needed to make the sample)."""
    import io, math, struct, wave
    rate = 16000; buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 220 * i / rate))) for i in range(rate * secs)))
    return buf.getvalue()

def test_voice_clone_needs_owner_own_voice_and_exact_consent():
    from operator_ai import voice_clone
    o = client("owner"); c = client("coach")
    st = o.get("/api/voice/clone").json(); assert st["live"] is False and st["statement"]
    assert c.get("/api/voice/clone").status_code == 403
    wav = base64.b64encode(_tone_wav(31)).decode()
    base = {"audio_b64": wav, "filename": "me.wav", "own_voice": True, "statement": voice_clone.STATEMENT}
    assert o.post("/api/voice/clone/consent", json={**base, "own_voice": False}).status_code == 400
    assert o.post("/api/voice/clone/consent", json={**base, "statement": "yes"}).status_code == 400
    assert o.post("/api/voice/clone/consent", json={**base, "filename": "jeremy_haynes.wav"}).status_code == 400
    assert o.post("/api/voice/clone/consent", json={**base, "audio_b64": base64.b64encode(_tone_wav(5)).decode()}).status_code == 400
    r = o.post("/api/voice/clone/consent", json=base).json()
    assert r["stored"] is False and "discarded" in r["status"]              # demo: checked, never kept
    assert o.post(f"/api/voice/clone/{r['id']}/create").status_code == 400     # switch OFF
    assert "revoked" in o.post(f"/api/voice/clone/{r['id']}/revoke").json()["status"]

def test_twilio_signature_and_phone_simulator(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    assert o.post("/api/twilio/voice", data={"CallSid": "CA1"}).status_code == 403            # unsigned
    sig = twilio.signature("http://x/y", {"b": "2", "a": "1"}, "tok")
    assert twilio.verify.__name__ and sig == base64.b64encode(hmac.new(b"tok", b"http://x/ya1b2", hashlib.sha1).digest()).decode()
    r = o.post("/api/voice/phone/simulate", json={"say": ["yes", "I want more clients", "ten a month", "referrals", "no leads", "this month", "just me", "first one"]}).json()
    tw = [s["twiml"] for s in r["steps"]]
    assert "an AI assistant" in tw[0] and "<Gather" in tw[0] and twilio.VOICE in tw[0]
    assert "<Hangup/>" in tw[-1] and "pencilled in" in tw[-1]
    assert calls == []

def test_twilio_live_sms_send_blocked_when_switch_off():
    with pytest.raises(PermissionError): twilio.send_sms("+447700900123", "hi")

def test_ghl_mock_reads_and_writes_only_via_approval(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    h = o.get("/api/crm/ghl").json()
    assert h["mode"] == "mock" and h["pipelines"][0]["name"].startswith("DEMO") and len(h["slots"]) >= 2
    assert all(c["email"].endswith("@example.com") for c in h["contacts"])
    opp = h["opportunities"][0]
    before = opp["pipelineStageId"]
    p = o.post("/api/crm/ghl/propose", json={"action": "move_stage", "args": {"opp_id": opp["id"], "stage_id": "stg_won"}}).json()
    assert o.get("/api/crm/ghl").json()["opportunities"][0]["pipelineStageId"] in (before,)   # nothing changed yet
    d = o.post(f"/api/queue/{p['queue_id']}/decide", json={"decision": "approved"}).json(); assert "MOCK" in d["delivery"]
    ops = {x["id"]: x for x in o.get("/api/crm/ghl").json()["opportunities"]}; assert ops[opp["id"]]["pipelineStageId"] == "stg_won"
    assert o.post("/api/crm/ghl/propose", json={"action": "delete_everything"}).status_code == 400
    assert client("student").get("/api/crm/ghl").status_code == 403

def test_ghl_live_adapter_against_fake_transport(monkeypatch):
    monkeypatch.setenv("OPERATOR_TEST_GHL_LOCATION_ID", "loc1")   # the owner / test workspace may only operate on its sandbox location: this test's fake one
    seen = []
    def h(req):
        seen.append(req)
        assert req.headers["Authorization"] == "Bearer pit-test" and req.headers["Version"] == ghl.VERSION
        p = req.url.path
        if p == "/contacts/search" and req.method == "POST":   # sandbox run S14: contacts are read with the v2 search endpoint (GET /contacts/ is deprecated)
            return httpx.Response(200, json={"contacts": [{"id": "c1", "firstName": "Test", "email": "t@example.com"}], "total": 1})
        if p == "/opportunities/pipelines": return httpx.Response(200, json={"pipelines": [{"id": "p1", "name": "Sales", "stages": [{"id": "s1", "name": "New"}]}]})
        if p.endswith("/free-slots"): return httpx.Response(200, json={"2026-10-29": {"slots": ["2026-10-29T10:00:00+00:00", "2026-10-29T10:30:00+00:00"]}})
        if p == "/calendars/events/appointments": return httpx.Response(201, json={"id": "ap1"})
        return httpx.Response(404, json={})
    net.set_transport(httpx.MockTransport(h))
    try:
        a = ghl.LiveGHL({"private_token": "pit-test", "location_id": "loc1", "calendar_id": "cal1"}, tenant="t")
        assert a.contacts("test")[0]["id"] == "c1" and a.pipelines()[0]["stages"][0]["id"] == "s1"
        assert len(a.free_slots(n=2)) == 2
        assert a.book("cal1", "c1", "2026-10-29T10:00:00+00:00", "2026-10-29T10:30:00+00:00", "x")["id"] == "ap1"
        assert any(r.url.params.get("locationId") == "loc1" for r in seen)
        assert not any(r.url.path == "/contacts/" for r in seen)
    finally: net.set_transport(None)
    assert ghl.gates()["ok"] is False   # demo: switch OFF -> mock

def test_whatsapp_webhook_signature_link_answer_and_mock_delivery(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    from operator_ai import channels_ext as CX
    assert o.get("/api/channels/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"}).status_code == 403
    stu = db.q("SELECT username FROM users WHERE role='student' AND demo=1 ORDER BY id LIMIT 1", one=True)
    code = o.post("/api/channels/telegram/link", json={"username": stu["username"], "channel": "whatsapp"}).json().get("code")
    from operator_ai import channels
    code = channels.link_code(stu["username"], "test", channel="whatsapp")
    sim = lambda t: o.post("/api/channels/whatsapp/simulate", json={"text": t, "from": "+447700900456"}).json()["handled"][0]
    assert sim("hi")["action"] == "unlinked"
    assert sim(f"start {code}")["action"] == "linked"
    a = sim("How do I improve my show rate?"); assert a["action"] == "answer"
    d = o.post(f"/api/queue/{a['reply']['queue_id']}/decide", json={"decision": "approved"}).json(); assert "MOCK WhatsApp" in d["delivery"]
    raw = json.dumps(CX.wa_payload("+447700900456", "hi")).encode()
    assert o.post("/api/channels/whatsapp/webhook", content=raw, headers={"x-hub-signature-256": "sha256=bad"}).status_code == 401
    inbox = o.get("/api/inbox").json(); assert any(c["channel"] == "whatsapp" for c in inbox["conversations"])
    assert inbox["channels"]["whatsapp"]["live"] is False
    assert calls == []

def test_widget_is_setter_only_and_approval_first(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    w = o.get("/api/widget/setup").json(); key = w["key"]
    assert "<script" in w["snippet"]
    assert o.post("/api/widget/wrong/message", json={"vid": "v1", "text": "hi"}).status_code == 403
    r = o.post(f"/api/widget/{key}/message", json={"vid": "vtest1", "text": "Hi, I want more clients for my agency"}).json()
    assert r["status"] == "pending_approval"
    assert [m["from"] for m in o.get(f"/api/widget/{key}/messages", params={"vid": "vtest1"}).json()] == ["you"]   # reply hidden until approved
    o.post(f"/api/queue/{r['queue_id']}/decide", json={"decision": "approved"})
    assert [m["from"] for m in o.get(f"/api/widget/{key}/messages", params={"vid": "vtest1"}).json()] == ["you", "team"]
    assert "Chat with us" in o.get(f"/api/widget/{key}/embed.js").text
    assert calls == []

def test_live_delivery_needs_switch_and_keys():
    from operator_ai import channels_ext as CX
    for ch in ("telegram", "slack", "sms", "whatsapp"): assert CX.live_state(ch)["live"] is False

# ---------------------------------------------------------------- agent workspace
def test_workspace_plans_runs_steps_and_queues_outward(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    h = o.get("/api/workspace").json()
    leads = next(f for f in h["files"] if "leads" in f["name"]); onb = next(f for f in h["files"] if "onboarding" in f["name"])
    r = o.post("/api/workspace/run", json={"goal": "Find the top 3 warm leads by budget, check what the course says about following up with "
               "warm leads, save them to a sheet and draft a follow-up email to the top lead.", "file_ids": [leads["id"]]}).json()
    tools = [s["tool"] for s in r["steps"]]
    assert tools == ["analyse_table", "kb_search", "write_sheet", "draft_message"] and r["status"] == "done", r
    t = r["steps"][0]["output"]
    assert t["filter"] == {"column": "stage", "value": "warm"} and len(t["top"]) == 3 and t["top"][0]["name"] == "DEMO Ken Ito"
    sheet = r["steps"][2]["output"]; csvtxt = o.get(f"/api/workspace/files/{sheet['file_id']}").text
    assert csvtxt.splitlines()[0].startswith("name,email") and len(csvtxt.splitlines()) == 4
    dr = r["steps"][3]["output"]; q = db.q("SELECT * FROM queue WHERE id=?", (dr["queue_id"],), one=True)
    assert q["status"] in ("pending", "blocked_guardrail") and q["recipient"] == "ken.ito@example.com" and q["agent"] == "workspace"
    r2 = o.post("/api/workspace/run", json={"goal": "Turn the onboarding doc into a checklist sheet and draft a Slack note to the team.", "file_ids": [onb["id"]]}).json()
    assert [s["tool"] for s in r2["steps"]] == ["read_doc", "write_sheet", "draft_message"] and r2["steps"][2]["output"]["channel"] == "slack"
    assert calls == []

def test_workspace_web_read_guarded():
    from operator_ai import workspace
    for bad in ["http://127.0.0.1/", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "http://localhost:8850/ready",
                "http://user:pw@example.com/", "http://example.com:8850/", "http://[::1]/", "gopher://example.com/"]:
        with pytest.raises(ValueError): workspace.check_url(bad)
    out = workspace.t_web_read("https://demo.operator.local/competitor-offer")
    assert out["mode"].startswith("DEMO") and "£2,997" in out["prices"] and out["claims_to_check"]
    with pytest.raises(PermissionError): workspace.t_web_read("https://www.wikipedia.org/")   # switch OFF (or refused before network)

def test_workspace_other_users_cannot_read_runs_or_files():
    o, s = client("owner"), client("setter")
    r = o.post("/api/workspace/run", json={"goal": "Read https://demo.operator.local/competitor-offer and summarise it."}).json()
    up = o.post("/api/workspace/files", json={"name": "private.txt", "text": "owner only"}).json()
    assert s.get(f"/api/workspace/runs/{r['id']}").status_code == 404 and s.get(f"/api/workspace/files/{up['id']}").status_code == 404
    assert client("student").get("/api/workspace").status_code == 403

def test_kb_bulk_import_stages_holds_refuses_and_needs_owner_approval():
    o = client("owner")
    db.q("SELECT COUNT(*) n FROM kb_import", one=True)["n"] if db.q("SELECT name FROM sqlite_master WHERE name='kb_import'") else 0
    r = o.post("/api/owner/kb-import", json={"urls": ["https://demo.operator.local/faq", "https://demo.operator.local/hype", "http://169.254.169.254/x", "https://www.wikipedia.org/"],
                                              "docs": [{"title": "short.txt", "text": "too short"}]}).json()
    st = {i["src"]: i["status"] for i in r["items"]}
    assert st["https://demo.operator.local/faq"] == "staged" and st["https://demo.operator.local/hype"] == "held"
    assert st["http://169.254.169.254/x"] == "refused" and st["https://www.wikipedia.org/"] == "blocked" and st["short.txt"] == "skipped"
    q = db.q("SELECT * FROM queue WHERE id=?", (r["queue_id"],), one=True)
    assert q["status"] == "pending" and q["kind"] == "kb-import-change" and "Held" in q["body"] and "hype" not in q["body"].lower()
    assert client("coach").post(f"/api/queue/{r['queue_id']}/decide", json={"decision": "approved"}).status_code == 403
    d = o.post(f"/api/queue/{r['queue_id']}/decide", json={"decision": "approved"}).json()
    assert "DEMO" in d["delivery"] or "added" in d["delivery"]
    again = o.post("/api/owner/kb-import", json={"urls": ["https://demo.operator.local/faq"]}).json()
    assert again["items"][0]["status"] == "skipped" and again["queue_id"] is None   # duplicate
    assert client("student").get("/api/owner/kb-import").status_code == 403
    assert o.post("/api/owner/kb-import", json={"urls": []}).status_code == 400


def test_voice_rules_quotes_are_sayable_and_demo_ai_gate_respects_switch(monkeypatch):
    from operator_ai import voice_agent
    assert not voice_agent._sayable("If they start bitching, you fire them, bro.")
    assert not voice_agent._sayable("The the the breakthrough advertising is different.")
    assert not voice_agent._sayable("Like, are you trying to sign your first client?")
    assert not voice_agent._sayable("The price itself is Junior's decision (offer docs).")
    assert voice_agent._sayable("You have to reframe the objection and handle it on the call itself.")
    monkeypatch.setenv("OPERATOR_VOICE_DEMO_AI", "0")
    assert voice_agent._demo_ai_on() is False


def test_sms_simulator_runs_the_webhook_handler_and_queues_no_send(client_owner=None):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    c.post("/api/auth/demo", json={"role": "owner"})
    r = c.post("/api/channels/sms/simulate", json={"from": "+447700900123", "text": "How do I follow up with a cold lead?"})
    assert r.status_code == 200, r.text
    assert r.json()["reply"]["status"] == "pending_approval"
    assert c.post("/api/channels/sms/simulate", json={"from": "not a number", "text": "hi"}).status_code == 400


def test_demo_proxy_routes_model_calls_through_the_capped_gate_and_offline_wins(monkeypatch):
    from operator_ai import llm, demo_ai, config
    monkeypatch.setattr(config, "DISABLE_LLM", True)
    with llm.demo_proxy(25.0): assert not llm._proxied()   # kill switch beats the proxy
    monkeypatch.setattr(config, "DISABLE_LLM", False)
    seen = {}
    def fake_call(fn, demo, deadline=None): seen.update(demo=demo, deadline=deadline); return ("ok", 0.1)
    monkeypatch.setattr(demo_ai, "on", lambda: True); monkeypatch.setattr(demo_ai, "call", fake_call)
    with llm.demo_proxy(25.0):
        assert llm.available() and llm.chat("s", "u") == ("ok", 0.1) and seen == {"demo": True, "deadline": 25.0}
        with llm.offline(): assert not llm._proxied()
    assert not llm._proxied()   # scoped to the with-block
    monkeypatch.setattr(demo_ai, "on", lambda: False)
    with llm.demo_proxy(25.0), pytest.raises(llm.LLMError): llm.chat("s", "u")
    assert "demo_ok=False" in open("operator_ai/minis.py").read()   # public mini never spends


def test_mini_network_cap_stops_fresh_visitor_ids_resetting_the_free_questions(monkeypatch):
    from operator_ai import minis
    m = {"id": 991, "max_questions": 2}
    k = minis._net_key(m, "203.0.113.9")
    assert "203.0.113.9" not in str(k)   # only a hash of the address is kept, in memory, per day
    minis._NET[k] = 2 * minis.NET_FACTOR
    monkeypatch.setattr(minis, "get", lambda slug: {**m, "status": "preview", "topics": ["webinar"], "cta": "Book a call"})
    monkeypatch.setattr(minis, "_session", lambda mm, v: {"id": 1, "visitor": v or "fresh", "questions": 0})
    r = minis.ask("x", "brand-new-visitor", "How do I raise my webinar show rate?", net="203.0.113.9")
    assert r.get("limit_reached") and r["left"] == 0
    minis._NET.pop(k, None)
