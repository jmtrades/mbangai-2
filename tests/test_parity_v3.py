"""SPEC_MBANG_v2.md §12 parity build, end to end through the API: Telegram (mock transport) + voice (mock provider), chat threads,
projects, uploads (local parsing + OCR), memory + business profile, skills/workers/triggers, read-only connectors (fixtures),
MCP server (read-only, auth), owner console. Invariants: zero AI calls, nothing sent, every outgoing message is a queue draft."""
import base64, io, json, time
from fastapi.testclient import TestClient
from operator_ai import db, llm, channels, workers, console, mcp_server, settings, index

def client(role="owner"):
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def wait(c, rid, t=60):
    for _ in range(t * 5):
        r = c.get(f"/api/runs/{rid}").json()
        if r["status"] != "running": return r
        time.sleep(0.2)
    raise AssertionError("run did not finish")

def _no_ai(monkeypatch):
    """Count real network calls to the AI provider (llm.chat itself may be entered and refuse: that's the budget gate working)."""
    calls = []; monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: calls.append(1) or (_ for _ in ()).throw(RuntimeError("network AI call")))
    return calls

def test_telegram_link_ask_checkin_group_and_mock_delivery(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    stu = db.q("SELECT username, student_id FROM users WHERE role='student' AND demo=1 ORDER BY id LIMIT 1", one=True)
    code = o.post("/api/channels/telegram/link", json={"username": stu["username"]}).json()["code"]
    sim = lambda text, **k: o.post("/api/channels/telegram/simulate", json={"text": text, "from_id": 777, **k}).json()
    assert sim("hello")["action"] == "unlinked"                                    # unknown Telegram user: told to link, nothing answered
    r = sim(f"/start {code}"); assert r["action"] == "linked" and r["user"] == stu["username"]
    assert sim(f"/start {code}")["action"] == "link_failed"                         # one-time code
    a = sim("/ask how do I improve my show rate?"); assert a["action"] == "answer" and a["reply"]["status"] == "pending_approval"
    ck = sim("/checkin outreach=60 booked=5 shown=3 clients=1 revenue=3000"); assert ck["action"] == "checkin"
    assert db.q("SELECT outreach FROM checkins WHERE student_id=? ORDER BY id DESC LIMIT 1", (stu["student_id"],), one=True)["outreach"] == 60
    db.x("DELETE FROM checkins WHERE student_id=? AND blockers='via Telegram (mock)'", (stu["student_id"],))   # leave the shared demo student as it was
    assert sim("chatting with friends", chat_type="group", chat_id=-42)["ignored"]   # group: only answers when addressed
    g = sim("@coach_bot what is a good show rate?", chat_type="group", chat_id=-42); assert g["action"] == "answer"
    q = db.q("SELECT * FROM queue WHERE id=?", (a["reply"]["queue_id"],), one=True)
    assert q["agent"] == "telegram" and "MOCK" in q["channel"] and json.loads(q["meta"])["go_live"] == "needs a Telegram bot token"
    d = o.post(f"/api/queue/{q['id']}/decide", json={"decision": "approved"}).json(); assert "MOCK" in d["delivery"]
    assert db.q("SELECT status FROM channel_messages WHERE id=?", (a["reply"]["message_id"],), one=True)["status"] == "delivered_mock"
    assert o.post("/api/channels/telegram/webhook/wrong", json={}).status_code == 404   # webhook needs the secret (none configured)
    assert calls == []

def test_voice_consent_quota_transcript_thread_and_recap(monkeypatch):
    calls = _no_ai(monkeypatch); s = client("student")
    assert s.post("/api/voice/start", json={"consent": False}).status_code == 400
    sid = s.post("/api/voice/start", json={"consent": True}).json()["session_id"]
    r = s.post(f"/api/voice/{sid}/say", json={"text": "How do I get more people to show up to calls?"}).json()
    assert r["thinking"] and r["tts"].startswith("mock") and r["quota"]["used_min"] > 0
    s.post(f"/api/voice/{sid}/say", json={"text": "Remind me to send my follow up tomorrow"})
    e = s.post(f"/api/voice/{sid}/end").json(); assert e["thread_id"] and e["recap_queue_id"] and e["actions"]
    t = s.get(f"/api/threads/{e['thread_id']}").json(); assert len(t["messages"]) == 4 and t["source"] == "voice"
    assert s.post(f"/api/voice/{sid}/say", json={"text": "again"}).status_code == 400
    assert calls == []

def test_threads_projects_uploads_ocr_memory_profile(monkeypatch):
    calls = _no_ai(monkeypatch); s = client("student")
    assert s.post("/api/projects", json={"name": "Client A"}).json()["name"] == "Client A"
    tid = s.post("/api/threads", json={"project": "Client A"}).json()["id"]
    up = s.post("/api/uploads", json={"name": "numbers.csv", "data_b64": base64.b64encode(b"week,booked,showed\n1,10,4\n").decode()}).json()
    assert up["status"] == "ok" and up["method"] == "csv" and up["what_i_read"]["first_lines"]
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (700, 120), "white"); ImageDraw.Draw(im).text((10, 30), "Show rate 42 percent", fill="black", font=ImageFont.load_default(size=30))
    b = io.BytesIO(); im.save(b, "PNG")
    shot = s.post("/api/uploads", json={"name": "screenshot.png", "data_b64": base64.b64encode(b.getvalue()).decode()}).json()
    assert shot["method"] in ("ocr_local", "ocr_unavailable")
    if shot["method"] == "ocr_local": assert "show rate" in " ".join(shot["what_i_read"]["first_lines"]).lower()
    m = s.post(f"/api/threads/{tid}/messages", json={"text": "What does my show rate say?", "upload_ids": [up["id"]]}).json()
    wait(s, m["run_id"])
    t = s.get(f"/api/threads/{tid}").json()
    assert t["title"].startswith("What does my show rate") and t["messages"][-1]["text"] and t["messages"][0]["meta"]["uploads"][0]["name"] == "numbers.csv"
    assert any(x["id"] == tid for x in s.get("/api/threads?project=Client A").json()) and not any(x["id"] == tid for x in s.get("/api/threads?project=general").json())
    assert s.get(f"/api/shared/{s.post(f'/api/threads/{tid}/share').json()['token']}").json()["id"] == tid
    o = client("owner"); assert o.get(f"/api/threads/{tid}").status_code == 200
    other = client("setter"); assert other.get(f"/api/threads/{tid}").status_code == 403   # threads are private to the student (+ owner/coach)
    s.post("/api/memories", json={"project": "Client A", "fact": "Client A sells to dentists"})
    assert any("dentists" in x["fact"] for x in s.get("/api/memories?project=Client A").json())
    assert not any("dentists" in x["fact"] for x in s.get("/api/memories?project=general").json())   # scoped per project
    p = s.post("/api/profile/demo").json(); assert p["data"]["offer"]
    assert s.get("/api/profile").json()["sections"]
    assert calls == []

def test_skills_workers_triggers_connectors_and_approval(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    sk = {x["id"]: x for x in o.get("/api/skills").json()}; assert {"sales_call_review", "lead_rescue", "bottleneck_diagnosis", "setter_audit"} <= set(sk)
    st = client("student"); assert not {x["id"]: x for x in st.get("/api/skills").json()}["lead_rescue"]["allowed"]
    ws = {w["skill"]: w for w in o.get("/api/workers").json()}; assert ws["lead_rescue"]["locked"]
    before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    r = wait(o, o.post(f"/api/workers/{ws['lead_rescue']['id']}/run", json={"from_connector": True}).json()["run_id"])
    assert r["status"] == "done" and r["output"]["sent"] == 0
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] > before                          # drafts only, behind approval
    tr = ("Closer: Thanks for jumping on. What made you book the call today? Prospect: My show rate is bad, about a third of people turn up. "
          "Closer: What have you tried so far, and what happens if nothing changes over the next six months? Prospect: I lose money on ads and I burn out. "
          "Closer: On a scale of one to ten how important is fixing it now? Prospect: A nine. Closer: Here's how the programme works, step by step, for your situation. "
          "Prospect: Sounds good but I need to think about it. Closer: Totally fair. What part do you want to think about? Prospect: Mostly the price and timing. "
          "Closer: Let's look at what fixing show rate is worth to you per month. Do you want to start today?")
    r = wait(o, o.post(f"/api/workers/{ws['sales_call_review']['id']}/run", json={"input": {"transcript": tr}}).json()["run_id"])
    assert r["status"] == "error" and "consent" in r["output"]["error"].lower()                     # no consent -> nothing processed
    cid = o.post("/api/calls/consent", json={"call_ref": "Worker test call", "parties": PARTIES}).json()["consent_id"]
    r = wait(o, o.post(f"/api/workers/{ws['sales_call_review']['id']}/run", json={"input": {"transcript": tr, "consent_id": cid, "rep": "Ana (DEMO)"}}).json()["run_id"])
    assert r["status"] == "done" and r["output"].get("headline")
    r = wait(o, o.post(f"/api/workers/{ws['setter_audit']['id']}/run", json={"from_connector": True}).json()["run_id"]); assert r["status"] == "done"
    r = wait(o, o.post(f"/api/workers/{ws['ad_creative_diagnosis']['id']}/run", json={"from_connector": True}).json()["run_id"]); assert r["status"] == "done"
    wid = o.post("/api/workers", json={"name": "Nightly cohort check", "skill": "cohort_report", "trigger": "daily"}).json()["id"]
    assert st.post("/api/workers", json={"skill": "cohort_report", "trigger": "daily"}).status_code == 403
    db.x("UPDATE workers SET created=?, last_run=NULL WHERE id=?", (time.time() - 90000, wid))
    assert o.post("/api/workers/tick").json()["ran"] >= 1
    assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='worker' AND json_extract(meta,'$.worker')=?", (wid,), one=True)["n"] >= 1
    c = o.get("/api/connectors").json(); assert all(x["mode"] == "fixture" and x["go_live"] == "needs credentials + approval" for x in c)
    assert o.get("/api/connectors/meta_ads/insights").json()[0]["ctr_pct"] is not None
    assert o.get("/api/connectors/ghl/pipeline").json()["stages"]
    assert st.get("/api/connectors").status_code == 403
    assert calls == []

PARTIES = [{"name": "Ana (DEMO)", "role": "rep", "consented": True, "method": "verbal_on_recording", "at": "2026-10-21T10:00"},
           {"name": "Priya Shah (DEMO)", "role": "prospect", "consented": True, "method": "verbal_on_recording", "at": "2026-10-21T10:00"}]
CALL = ("Closer: Thanks for jumping on. What made you book the call today?\nProspect: My show rate is bad, about a third of people turn up.\n"
        "Closer: What have you tried so far, and what happens if nothing changes over the next six months?\nProspect: I lose money on ads and I burn out every quarter.\n"
        "Closer: Here's how the programme works, step by step, for your situation, including weekly reviews and the scripts.\n"
        "Prospect: Sounds good but I need to think about it, and honestly the price is a lot for me right now.\n"
        "Closer: Okay. It's a great programme and lots of people love it. Do you want to start today?\nProspect: Let me get back to you next week on it.")

def test_call_review_consent_gate_scoring_trends_drills(monkeypatch):
    from operator_ai import call_review
    calls = _no_ai(monkeypatch); o = client("owner"); st = client("student")
    seen = []
    monkeypatch.setattr(call_review, "transcribe_audio", lambda *a, **k: seen.append(1) or CALL)
    n_calls = db.q("SELECT COUNT(*) n FROM calls", one=True)["n"]
    # no consent / unknown id / audio without consent: refused, nothing transcribed, nothing stored
    assert o.post("/api/calls/review", json={"transcript": CALL}).status_code == 412
    assert o.post("/api/calls/review", json={"transcript": CALL, "consent_id": 99999}).status_code == 412
    assert o.post("/api/calls/review", json={"audio_b64": "AAAA", "consent_id": None}).status_code == 412 and seen == []
    # a consent record must name every party, each consented, how and when
    assert o.post("/api/calls/consent", json={"call_ref": "x", "parties": [PARTIES[0], dict(PARTIES[1], consented=False)]}).status_code == 400
    assert o.post("/api/calls/consent", json={"call_ref": "x", "parties": PARTIES[:1]}).status_code == 400
    assert o.post("/api/calls/consent", json={"call_ref": "x", "parties": [PARTIES[0], dict(PARTIES[1], method="assumed")]}).status_code == 400
    assert o.post("/api/calls/consent", json={"call_ref": "x", "parties": [PARTIES[0], dict(PARTIES[1], at="")]}).status_code == 400
    assert st.post("/api/calls/consent", json={"call_ref": "x", "parties": PARTIES}).status_code == 403
    assert db.q("SELECT COUNT(*) n FROM calls", one=True)["n"] == n_calls
    cid = o.post("/api/calls/consent", json={"call_ref": "Discovery, Priya", "parties": PARTIES}).json()["consent_id"]
    r = o.post("/api/calls/review", json={"transcript": CALL, "consent_id": cid, "rep": "Ana (DEMO)"}).json()
    assert r["consent"]["parties"][1]["method"] == "verbal_on_recording"
    assert all(s["rules"] and all(x["file"] and x["line"] > 0 for x in s["rules"]) for s in r["stages"])   # the programme's own rules, line-cited
    assert r["biggest_leak"]["key"] in ("qualification", "value", "objections") and r["biggest_leak"]["why"]
    assert {x["type"] for x in r["objections"]} >= {"think", "price"} and not any(x["isolated"] for x in r["objections"])
    assert len(r["drills"]) >= 2 and all(d["practice"] and d["rules"] for d in r["drills"])
    assert "scored by the rules" in r["ai_slot"]["reason"] and r["ai_slot"]["status"] == "inactive"   # P9 addendum L6: plain wording
    a = o.post("/api/calls/review", json={"audio_b64": "AAAA", "consent_id": cid, "rep": "Ana (DEMO)"}).json(); assert seen == [1] and a["source"].startswith("audio")
    better = CALL.replace("Closer: Okay. It's a great programme", "Closer: Totally fair. What part do you want to think about, is it the price? On a scale of one to ten how important is fixing it? It's a great programme")
    o.post("/api/calls/review", json={"transcript": better, "consent_id": cid, "rep": "Ana (DEMO)"})
    lst = o.get("/api/calls").json(); tr = next(t for t in lst["trends"] if t["rep"] == "Ana (DEMO)")
    assert tr["calls"] >= 3 and tr["most_common_leak"] and tr["open_drills"] >= 2
    w = o.post(f"/api/calls/consent/{cid}/withdraw").json(); assert w["transcripts_deleted"] >= 3
    assert db.q("SELECT COUNT(*) n FROM calls WHERE consent_id=? AND transcript IS NOT NULL", (cid,), one=True)["n"] == 0
    assert o.post("/api/calls/review", json={"transcript": CALL, "consent_id": cid}).status_code == 412   # withdrawn: no more processing
    assert calls == []

def test_voice_note_to_cited_deck_feeds_chain_and_canva_brief(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    note = ("Welcome everyone, by the end of this session you'll know exactly how to fill your calendar with calls.\n"
            "Most people think the answer is more content. The truth is the problem is your offer, not your reach.\n"
            "When I started, I struggled for a year posting every day and getting nothing back at all.\n"
            "Here's how the method works. Step one, pick one painful problem. Step two, write a promise with a timeframe.\n"
            "So the next step is to book a call using the link below and we'll map it out together.")
    assert o.post("/api/deck/from-voice-note", json={"transcript": "too short"}).status_code == 400
    d = o.post("/api/deck/from-voice-note", json={"transcript": note, "title": "Workshop idea"}).json()
    x = o.post("/api/deck/export.pptx", json={"outline": d})                              # real .pptx built locally, citations in the notes
    assert x.status_code == 200 and x.content[:2] == b"PK" and "Workshop-idea.pptx" in x.headers["content-disposition"]
    from pptx import Presentation
    prs = Presentation(io.BytesIO(x.content)); assert len(prs.slides) >= len(d["slides"]) + 1
    assert "note L" in prs.slides[1].notes_slide.notes_text_frame.text
    assert d["slides"] and all(b["cite"].startswith("note L") for s in d["slides"] for b in s["bullets"])
    assert any(s.get("library") for s in d["slides"]) and "5. The offer" in d["segments_missing"]
    assert d["canva_brief"].startswith("CANVA DESIGN BRIEF") and "nothing is created in Canva" in d["canva_brief"]
    assert "needs AI budget" in d["ai_slot"]["reason"]
    r = wait(o, o.post("/api/deck/to-webinar-chain", json={"outline": d}).json()["run_id"], t=120)
    assert r["status"] == "done"
    script = db.q("SELECT body FROM queue WHERE run_id=? AND body LIKE '%From your voice note%'", (r["id"],), one=True)
    assert script and "(note L" in script["body"]
    assert db.q("SELECT body FROM queue WHERE run_id=? AND body LIKE '%CANVA DESIGN BRIEF%'", (r["id"],), one=True)
    db.x("DELETE FROM queue WHERE run_id=?", (r["id"],)); db.x("DELETE FROM runs WHERE id=?", (r["id"],))   # leave the shared demo state as other tests expect
    assert calls == []

def test_mcp_server_read_only_with_auth(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner"); anon = client(None)
    rpc = lambda c, m, p=None, tok=None, i=1: c.post("/mcp", json={"jsonrpc": "2.0", "id": i, "method": m, "params": p or {}}, headers={"Authorization": f"Bearer {tok}"} if tok else {})
    assert rpc(anon, "tools/list").status_code == 401 and rpc(anon, "tools/list", tok="mcp_wrong").status_code == 401
    tok = o.post("/api/mcp/tokens", json={"label": "Cursor"}).json()["token"]
    init = rpc(anon, "initialize", {"protocolVersion": "2025-06-18"}, tok).json()["result"]; assert init["serverInfo"]["name"] == "mbang-coach"
    names = [t["name"] for t in rpc(anon, "tools/list", tok=tok).json()["result"]["tools"]]
    assert "ask_coach" in names and all(t["annotations"]["readOnlyHint"] for t in mcp_server.TOOLS)
    n = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    a = rpc(anon, "tools/call", {"name": "ask_coach", "arguments": {"question": "how do I raise my show rate?"}}, tok).json()["result"]; assert a["content"][0]["text"]
    s = rpc(anon, "tools/call", {"name": "search_library", "arguments": {"query": "show rate"}}, tok).json()["result"]; assert "structuredContent" in s
    bad = rpc(anon, "tools/call", {"name": "run_skill", "arguments": {"skill": "lead_rescue"}}, tok).json()["result"]; assert bad["isError"]
    ok = rpc(anon, "tools/call", {"name": "run_skill", "arguments": {"skill": "offer_check", "input": {"offer_text": "I help coaches get clients in 90 days with a done-with-you system."}}}, tok).json()["result"]
    assert not ok.get("isError")
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == n                                # read-only: nothing queued
    tid = o.get("/api/mcp/tokens").json()["tokens"][0]["id"]; o.delete(f"/api/mcp/tokens/{tid}")
    assert rpc(anon, "tools/list", tok=tok).status_code == 401
    assert calls == []

def test_owner_console_kb_personality_members_queries_alerts(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner"); st = client("student")
    assert st.get("/api/owner/kb").status_code == 403
    kb = {x["id"]: x for x in o.get("/api/owner/kb").json()}; assert kb["kajabi"]["licence_status"] == "owner"
    assert all(kb[c]["licence_status"] == "licence_pending" for c in ("ref_webinars", "ref_ads_funnels_web"))
    o.post("/api/owner/kb/priority", json={"corpus": "ref_webinars", "priority": 9}); assert index.PRIORITY["ref_webinars"] == 1.5   # clamped
    o.post("/api/owner/kb/priority", json={"corpus": "ref_webinars", "priority": 1})
    assert o.post("/api/owner/kb/docs", json={"title": "x", "text": "too short"}).status_code == 400
    p = o.put("/api/owner/personality", json={"owner_display_name": "The MBang team", "rules": ["Be direct"], "no_answer_message": "Not in the course yet."}).json()
    assert p["owner_display_name"] == "The MBang team" and "needs AI budget" in p["style_note"]
    assert o.put("/api/owner/personality", json={"rules": [str(i) for i in range(21)]}).status_code == 400
    # v5 decision 1 (brand rule): a non-owner never reads the programme owner as a person; the product name stands in
    assert st.get("/api/owner/personality").json() == {"owner_display_name": "MBang AI", "assistant_name": "MBang AI"}
    r = o.post("/api/owner/members/simulate-payment", json={"email": "new.member@example.test", "name": "New Member"}).json()
    assert r["onboarding"] == "started" and r["welcome"].startswith("drafted")
    assert any(m["username"] == "new.member@example.test" for m in o.get("/api/owner/members").json()["members"])
    assert o.post("/api/payments/mock/webhook", content=b'{"id":"x","type":"checkout.session.completed"}', headers={"x-mock-signature": "nope"}).status_code == 401
    rv = o.post("/api/owner/members/simulate-payment", json={"email": "new.member@example.test", "type": "customer.subscription.deleted"}).json(); assert rv["access"] == "revoked"
    inv = o.post("/api/owner/members/invite", json={"rows": [{"email": "a@example.test", "name": "A"}, {"email": "bad"}]}).json()
    assert inv[0]["invite"].startswith("drafted") and inv[1]["error"]
    q = o.get("/api/owner/queries").json(); assert "unanswered" in q
    al = o.get("/api/owner/alerts").json(); assert "alerts" in al
    assert o.post("/api/owner/alerts/digest").json()["queue_id"]
    settings.put("personality", {}, "test")
    assert calls == []

def test_bought_followers_is_flagged_from_the_1to1():
    from operator_ai import guardrails
    assert guardrails.check("You will have to buy some followers, just pick the first site on Google.")["blocked"]
    assert not guardrails.check("No buying followers. Grow followers by posting 2-3 times a day.")["blocked"]
