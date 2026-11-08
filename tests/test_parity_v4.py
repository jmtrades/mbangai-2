"""§12 rows 15, 17, 18, 22, 27, 33: Slack, email, SMS and phone (mock transports), lead-magnet minis + embed, curated integrations.
Invariants: zero AI calls, nothing sent, every outgoing message is a queue draft, fictional numbers only."""
import hashlib, hmac, json, time
from operator_ai import db, settings
from tests.test_parity_v3 import client, _no_ai

def _stu(): return db.q("SELECT username, student_id FROM users WHERE role='student' AND demo=1 ORDER BY id LIMIT 1", one=True)

def test_slack_events_link_dm_mention_and_signature(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner"); stu = _stu()
    code = o.post("/api/channels/slack/link", json={"username": stu["username"]}).json()["code"]
    sim = lambda text, **k: o.post("/api/channels/slack/simulate", json={"text": text, "user": "U0TEST1", **k}).json()
    assert sim("hi")["action"] == "unlinked"
    assert sim(f"/start {code}")["action"] == "linked"
    a = sim("how do I improve my show rate?"); assert a["action"] == "answer" and a["reply"]["status"] == "pending_approval"
    assert sim("random chatter", channel_type="channel")["ignored"]                       # channel message, not addressed
    assert sim("<@U0COACH> what is a good show rate?", channel_type="channel", mention=True)["action"] == "answer"
    q = db.q("SELECT * FROM queue WHERE id=?", (a["reply"]["queue_id"],), one=True)
    assert q["agent"] == "slack" and "MOCK" in q["channel"] and "Slack app" in json.loads(q["meta"])["go_live"]
    d = o.post(f"/api/queue/{q['id']}/decide", json={"decision": "approved"}).json(); assert "MOCK Slack" in d["delivery"]
    # real Slack webhook route: no signing secret configured -> 401; with the LOCAL mock secret and a valid v0 signature -> handled
    body = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
    assert o.post("/api/channels/slack/events", content=body).status_code == 401
    settings.put("slack_signing_secret", "local-mock-secret", "test"); ts = str(int(time.time()))
    sig = "v0=" + hmac.new(b"local-mock-secret", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    r = o.post("/api/channels/slack/events", content=body, headers={"x-slack-request-timestamp": ts, "x-slack-signature": sig})
    assert r.json() == {"challenge": "abc"}
    assert o.post("/api/channels/slack/events", content=body, headers={"x-slack-request-timestamp": ts, "x-slack-signature": "v0=bad"}).status_code == 401
    settings.put("slack_signing_secret", "", "test")
    assert calls == []

def test_email_channel_strips_quotes_commands_and_drafts(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner"); stu = _stu()
    code = o.post("/api/channels/email/link", json={"username": stu["username"]}).json()["code"]
    sim = lambda **m: o.post("/api/channels/email/simulate", json=m).json()
    assert sim(**{"from": "Ava <ava.member@example.test>", "subject": "hello", "text": "hi"})["action"] == "unlinked"
    assert sim(**{"from": "ava.member@example.test", "subject": "link", "text": f"/start {code}\n\nThanks"})["action"] == "linked"
    a = sim(**{"from": "ava.member@example.test", "subject": "Re: show rate", "text": "How do I improve my show rate?\n\nOn Mon, 19 Oct 2026 Coach wrote:\n> old quoted text about refunds"})
    assert a["action"] == "answer"
    inbound = db.q("SELECT text FROM channel_messages WHERE channel='email' AND direction='in' ORDER BY id DESC LIMIT 1", one=True)["text"]
    assert "show rate" in inbound and "refunds" not in inbound                            # quoted history dropped
    ck = sim(**{"from": "ava.member@example.test", "subject": "week", "text": "/checkin outreach=40 booked=3 shown=2"}); assert ck["action"] == "checkin"
    db.x("DELETE FROM checkins WHERE student_id=? AND blockers='via Email (mock)'", (stu["student_id"],))
    q = db.q("SELECT agent, channel FROM queue WHERE id=?", (a["reply"]["queue_id"],), one=True); assert q["agent"] == "email" and "MOCK" in q["channel"]
    assert calls == []

def test_sms_and_phone_fictional_numbers_consent_first(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner"); stu = _stu()
    assert o.post("/api/channels/sms/simulate", json={"from": "+447911123456", "text": "hi"}).status_code == 400   # real-looking UK mobile refused
    code = o.post("/api/channels/sms/link", json={"username": stu["username"]}).json()["code"]
    sms = lambda text: o.post("/api/channels/sms/simulate", json={"from": "07700 900123", "text": text}).json()
    assert sms(f"START {code}")["action"] == "linked"
    a = sms("how do I improve my show rate"); assert a["action"] == "answer" and a["reply"]["status"] == "pending_approval"
    # phone: no consent -> nothing processed, no session
    n0 = db.q("SELECT COUNT(*) n FROM voice_sessions", one=True)["n"]
    r = o.post("/api/channels/phone/simulate", json={"from": "+447700900123", "consent": "", "utterances": ["hello"]}).json()
    assert r["action"] == "no_consent" and db.q("SELECT COUNT(*) n FROM voice_sessions", one=True)["n"] == n0
    assert o.post("/api/channels/phone/simulate", json={"from": "+447700900999", "consent": "1", "utterances": ["hi"]}).json()["action"] == "unlinked"
    r = o.post("/api/channels/phone/simulate", json={"from": "+447700900123", "consent": "1",
                                                     "utterances": ["How do I get more people to show up?", "Remind me to follow up tomorrow"]}).json()
    assert r["action"] == "call" and len(r["turns"]) == 2 and r["thread_id"] and r["recap_queue_id"] and r["actions"]
    st = o.get("/api/channels/status").json(); assert st["sms"]["linked"] >= 1 and "real number" in st["phone"]["go_live"]
    assert calls == []

def test_lead_magnet_mini_scope_limit_consent_and_embed(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    assert client("student").post("/api/minis", json={"name": "x", "topics": ["webinar"]}).status_code == 403
    assert o.post("/api/minis", json={"name": "Show-rate checker"}).status_code == 400     # topics required
    m = o.post("/api/minis", json={"name": "Show-rate checker", "intro": "Three free questions about show rates.", "topics": ["show rate", "webinar", "reminder"],
                                    "max_questions": 2, "cta": "Book a free review call."}).json()
    slug = m["slug"]; assert 'data-mini="' + slug in m["embed"] and m["go_live"].startswith("needs hosting")
    pub = client(None)                                                                      # anonymous visitor
    off = pub.post(f"/api/mini/{slug}/ask", json={"question": "Write my tax return"}).json(); assert off["off_topic"]
    v = off["visitor"]
    a1 = pub.post(f"/api/mini/{slug}/ask", json={"visitor": v, "question": "How do I raise my webinar show rate?"}).json(); assert a1["left"] == 1 and a1["answer"]
    a2 = pub.post(f"/api/mini/{slug}/ask", json={"visitor": v, "question": "What reminder sequence works?"}).json(); assert a2["left"] == 0 and a2["cta"]
    assert pub.post(f"/api/mini/{slug}/ask", json={"visitor": v, "question": "One more about show rate"}).json()["limit_reached"]
    assert pub.post(f"/api/mini/{slug}/lead", json={"visitor": v, "name": "Visitor", "email": "visitor@example.test", "consent": False}).status_code == 400
    L = pub.post(f"/api/mini/{slug}/lead", json={"visitor": v, "name": "Visitor", "email": "visitor@example.test", "consent": True}).json()
    lead = db.q("SELECT * FROM leads WHERE id=?", (L["lead_id"],), one=True); assert lead["demo"] == int(db.is_demo_db()) and json.loads(lead["answers"])["consent"]["how"]   # a real visitor's lead is real data; demo only in the demo DB (PRODUCTION_DATA_AUDIT)
    q = db.q("SELECT status FROM queue WHERE id=?", (L["queue_id"],), one=True); assert q["status"] in ("pending", "blocked_guardrail")
    page = pub.get(f"/mini/{slug}"); assert page.status_code == 200 and "local preview" in page.text and "frame-ancestors *" in page.headers["content-security-policy"]
    assert "<script>" not in page.text and pub.get("/embed.js").status_code == 200 and pub.get("/mini-widget.js").status_code == 200
    o.post(f"/api/minis/{m['id']}/status", json={"status": "paused"})
    assert pub.get(f"/mini/{slug}").status_code == 404 and pub.post(f"/api/mini/{slug}/ask", json={"question": "webinar?"}).status_code == 404
    assert o.post(f"/api/minis/{m['id']}/status", json={"status": "published"}).status_code == 400   # publishing needs approval
    o.post(f"/api/minis/{m['id']}/status", json={"status": "archived"})
    assert calls == []

def test_curated_integrations_list():
    o = client("owner"); r = o.get("/api/integrations").json()
    ids = {i["id"]: i for i in r["integrations"]}
    assert {"telegram", "slack", "email", "sms", "phone", "meta_ads", "ghl", "embed", "drive"} <= set(ids)
    assert all(i["go_live"] for i in r["integrations"]) and ids["youtube"]["status"] == "blocked"
    assert client("coach").get("/api/integrations").status_code == 403

def test_installable_app_manifest_and_service_worker():
    from operator_ai.app import WEB_DIST
    import pytest
    if not (WEB_DIST / "manifest.webmanifest").exists(): pytest.skip("web not built")
    c = client(None)
    m = c.get("/preview/manifest.webmanifest"); assert m.status_code == 200 and json.loads(m.text)["display"] == "standalone"
    sw = c.get("/preview/sw.js"); assert sw.status_code == 200 and "caches" in sw.text and "never cached" in sw.text
    assert 'rel="manifest"' in c.get("/preview/").text
