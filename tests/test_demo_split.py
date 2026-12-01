"""Demo split (21 Oct 21:13 order, Part 1): the pitch demo lives in its own database; the real owner's database never gets demo
rows, and NO owner endpoint returns a demo marker. Fails the build if any owner endpoint does. Run this file on its own.
Uses FICTIONAL Live rows in tmp files (never the real tracker) with names that carry no demo marker."""
import base64, csv, json, os, re, stat, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
ROOT = Path(__file__).resolve().parents[1]
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture", re.I)   # same as scripts/live_audit.py
HDR = ["Business name", "IG handle", "Date found", "DM sent (Y/N)", "DM sent at", "Reply (Y/N)", "Reply at", "Call booked (Y/N)", "Next step", "Sender",
       "Opening move", "Preview line (first ~40 chars)", "Outreach version", "Outcome (positive/neutral/negative/none)", "Quality conversation (Y/N)",
       "Booking link sent (Y/N)", "Showed (Y/N)", "Closed at", "Accepted/Seen (Y/N)", "Follow-up 1 at", "Follow-up 2 at"]
SKIP = ("/api/auth/", "/api/live/export")

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from operator_ai import db
    from tests._web_build import ensure_built
    ensure_built()   # the owner sweep follows redirects to "/": that must be the built interface (as deployed), not the legacy pitch page a checkout without web/dist falls back to
    tmp = tmp_path_factory.mktemp("live")
    rows = [["Fictional Studio One", "@fict_one", "2026-10-12", "Y", "2026-10-13 10:00", "Y", "2026-10-14 09:00", "N", "", "Sender A", "Reaction to reel", "Loved the reel on time blocking", "v4", "positive", "Y", "", "", "", "Y", "", ""],
            ["Fictional Studio Two", "@fict_two", "2026-10-12", "Y", "2026-10-13 11:00", "N", "", "N", "", "Sender A", "Their words back", "Your line about to-do lists stuck", "v4", "none", "", "", "", "", "", "", ""],
            ["Fictional Studio Three", "@fict_three", "2026-10-12", "Y", "2026-10-19 11:00", "Y", "2026-10-19 12:00", "Y", "", "Sender B", "Reaction to reel", "That carousel was sharp", "v4.2", "positive", "Y", "Y", "", "", "Y", "", ""]]
    t = tmp / "tracker.csv"
    with open(t, "w", newline="") as f: w = csv.writer(f); w.writerow(HDR); w.writerows(rows)
    (tmp / "send_log.csv").write_text("date,time_uk,handle,route,device,text,warning\n2026-10-19,13:22,fict_two,DM,phone,hello,\n2026-10-20,13:22,fict_one,DM,phone,hi,\n")
    (tmp / "dossiers").mkdir(); (tmp / "dossiers" / "fict_one.md").write_text("# one\nScore: 77\n")
    (tmp / "skool.csv").write_text("timestamp,members,visitors_30d,signups_30d,conversion_pct,mrr,engagement_pct,src_direct,src_skool,src_facebook,src_instagram,level,level2_status,notes\n"
                                   "2026-10-12 09:00 BST,20,80,2,2.5,$150,35,1,1,1,1,1,locked,private\n2026-10-20 09:00 BST,27,92,3,3.3,$194,24,1,1,1,1,1,locked,private\n")
    (tmp / "strategy.md").write_text('## 2. Offer\n**Name: The Test Op System**\n**Promise (outcome, no guarantee):** "One operator builds the engine." x\n'
                                     "1. **Roots: Viral Niche.** a\n2. **Trunk: AI Departments.** b\n3. **Fruit: Conversion Engine.** c\n"
                                     "**Who it's for:** coaches with an offer. Not for x.\n**Front-end vs back-end mechanism (course pattern):** front end = \"The Test Op System\". Back end = a weekly build call, and a dashboard.\n")
    os.environ.update(OPERATOR_LIVE_TRACKER=str(t), OPERATOR_LIVE_SEND_LOG=str(tmp / "send_log.csv"), OPERATOR_LIVE_DOSSIERS=str(tmp / "dossiers"),
                      OPERATOR_LIVE_SKOOL=str(tmp / "skool.csv"), OPERATOR_LIVE_PAUSE=str(tmp / "none.flag"), OPERATOR_LIVE_STRATEGY=str(tmp / "strategy.md"))
    db.DEMO_DB = Path(db.DB).with_name("demo_split.db")      # split mode: two files
    from operator_ai.app import app
    from operator_ai import auth
    c = TestClient(app); c.__enter__()
    with db.use(db.DB): auth.create_user("owner-real-test", "owner", "Owner", pw="test-only-pw", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-real-test", "password": "test-only-pw"}).status_code == 200
    pitch = TestClient(app); pitch.__enter__()
    assert pitch.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    yield {"app": app, "owner": owner, "pitch": pitch, "tmp": tmp}

def _wait(c, rid, s=60):
    end = time.time() + s
    while time.time() < end:
        r = c.get(f"/api/runs/{rid}").json()
        if r["status"] != "running": return r
        time.sleep(0.3)
    raise AssertionError("run did not finish")

def owner_gets(app):
    from tests._routes import all_routes
    return sorted({r.path for r in all_routes(app) if getattr(r, "methods", None) and "GET" in r.methods and r.path.startswith("/api/") and "{" not in r.path
                   and not r.path.startswith(SKIP) and "stream" not in r.path})

def test_startup_seed_writes_only_the_demo_db(env):
    from operator_ai import db
    assert db.split()
    with db.use(db.DB):
        assert (db.q("SELECT COUNT(*) n FROM students", one=True)["n"]) == 0
        assert (db.q("SELECT COUNT(*) n FROM users WHERE demo=1", one=True)["n"]) == 0
        assert (db.q("SELECT COUNT(*) n FROM mock_ads", one=True) or {"n": 0})["n"] == 0 if db.q("SELECT name FROM sqlite_master WHERE name='mock_ads'") else True
    with db.use(db.DEMO_DB):
        assert db.q("SELECT COUNT(*) n FROM students", one=True)["n"] > 0          # the pitch still has its fictional cohort
    assert env["pitch"].get("/api/students").json()                                 # pitch screenshots still come from the demo
    assert env["owner"].get("/api/students").json() == []

def test_every_owner_get_has_zero_demo_markers(env):
    bad = {}
    for p in owner_gets(env["app"]):
        r = env["owner"].get(p)
        hits = list(MARK.finditer(r.text))
        if hits: bad[p] = (len(hits), [r.text[max(0, m.start() - 60):m.end() + 30] for m in hits[:2]])   # the count and WHAT leaked (review of 5f971863, item 13)
    assert not bad, f"demo markers on owner endpoints: {bad}"

def test_owner_actions_stay_real_and_marker_free(env):
    o = env["owner"]
    assert o.post("/api/owner/alerts/digest", json={}).status_code == 200
    rid = o.post("/api/chain/webinar", json={}).json()["run_id"]; r = _wait(o, rid, 120)
    assert r["status"] == "done" and not MARK.search(json.dumps(r["output"])) and "Test Op System" in json.dumps(r["output"])
    rid = o.post("/api/webinar", json={"title": "Workshop", "registrants": 10, "attendees_csv": "email,minutes,chat_msgs,clicked_offer,applied\nx@y.z,70,3,yes,no\n"}).json()["run_id"]
    r = _wait(o, rid, 120); out = json.dumps(r["output"])
    assert r["status"] == "done" and "x@y.z" not in out and "att-" in out and not MARK.search(out)
    w = [x for x in o.get("/api/workers").json() if x["skill"] == "lead_rescue"][0]
    rid = o.post(f"/api/workers/{w['id']}/run", json={"from_connector": True}).json()["run_id"]
    r = _wait(o, rid, 60); out = json.dumps(r["output"])
    assert "Fictional Studio" not in out and not MARK.search(out)                   # anonymous ids, no fixtures
    for p in ("/api/queue", "/api/runs", "/api/audit", "/api/owner/alerts", "/api/accountability/summary"):
        assert not MARK.search(o.get(p).text), p

T = ("Closer: Thanks for jumping on. What made you book the call today?\nProspect: My show rate is bad, about a third of people turn up.\n"
     "Closer: What have you tried so far, and what happens if nothing changes over the next six months?\nProspect: I lose money on ads and I burn out every quarter.\n"
     "Closer: Here is how it works, step by step, for your situation, including weekly reviews.\nProspect: Sounds good but I need to think about it.\n"
     "Closer: What would you need to see to decide?\nProspect: Let me get back to you next week on it.")
def test_call_pipeline_end_to_end_with_consent(env):
    """Row 11: consent first, then a (synthetic) transcript is scored and stored on the real DB, not marked demo."""
    o = env["owner"]; now = time.strftime("%Y-%m-%dT%H:%M")
    assert o.post("/api/calls/review", json={"consent_id": 999, "transcript": "Closer: hi"}).status_code in (400, 412)
    cid = o.post("/api/calls/consent", json={"call_ref": "Discovery call", "parties": [{"name": "Rep", "role": "rep", "consented": True, "method": "verbal_on_recording", "at": now},
                                                                                     {"name": "Prospect", "role": "prospect", "consented": True, "method": "verbal_on_recording", "at": now}]}).json()["consent_id"]
    r = o.post("/api/calls/review", json={"consent_id": cid, "rep": "Rep", "transcript": T})
    assert r.status_code == 200 and not MARK.search(r.text), r.text[:300]
    assert o.get("/api/calls").json()["calls"]

def test_demo_only_features_refused_for_the_real_owner(env):
    o = env["owner"]
    for p in ("/api/demo/reset", "/api/profile/demo", "/api/ads/practice/reset", "/api/demo/run"):
        assert o.post(p, json={}).status_code == 403, p
    assert o.post("/api/owner/members/simulate-payment", json={"email": "a@b.c"}).status_code == 403
    assert o.post("/api/owner/members/webhook", content=b"{}").status_code in (404, 405, 409)    # real payments need the Stripe secret
    me = o.get("/api/me").json()
    assert "demo" not in me["features"] and "burst" not in me["features"] and "live" in me["features"]

def test_needs_login_rows_name_the_exact_login(env):
    o = env["owner"]
    a = o.get("/api/ads/account").json(); assert a["mode"] == "needs_login" and a["needs"] == "needs Meta Business Manager admin login"
    r = o.get("/api/connectors/ghl/pipeline"); assert r.status_code == 409 and "GHL agency or sub-account admin login" in r.text
    st = {c["id"]: c for c in o.get("/api/connectors").json()}; assert st["meta_ads"]["mode"] == "needs_login"
    conns = o.get("/api/owner/connections").json()["connections"]
    assert {c["id"] for c in conns} >= {"meta_ads", "ghl", "telegram", "slack", "stripe", "twilio", "voice", "drive", "mailbox", "hosting"}
    assert all(c["needs"].startswith("needs ") and c["login"] in c["needs"] for c in conns)
    t = o.post("/api/owner/connections/slack/test", json={}).json(); assert not t["ran"] and "Slack workspace admin login" in t["message"]
    assert env["pitch"].get("/api/owner/connections").status_code == 403           # the pitch demo can't see the vault

@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes (0o700/0o600): Windows has no chmod bits; runs on Linux CI and Render")
def test_vault_stores_keys_encrypted_and_never_returns_them(env, monkeypatch):
    from operator_ai import connections, config
    o = env["owner"]; secret = "xoxb-test-only-" + "9" * 20
    r = o.post("/api/owner/connections/slack", json={"values": {"bot_token": secret, "signing_secret": "sig-test-only"}})
    assert r.status_code == 200 and secret not in r.text and r.json()["ready"]
    for p in ("/api/owner/connections", "/api/audit", "/api/settings", "/api/integrations"):
        assert secret not in o.get(p).text, p
    d = Path(config.DATA_DIR) / "secrets"
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and stat.S_IMODE((d / "vault.bin").stat().st_mode) == 0o600 and stat.S_IMODE((d / "vault.key").stat().st_mode) == 0o600
    assert secret.encode() not in (d / "vault.bin").read_bytes() and secret.encode() not in base64.b64decode((d / "vault.bin").read_bytes().split(b":", 1)[-1] if (d / "vault.bin").read_bytes().startswith(b"v2:") else (d / "vault.bin").read_bytes())
    called = {}
    monkeypatch.setitem(connections.CONN["slack"], "test", lambda c: (called.setdefault("tok", c["bot_token"]) == secret, "bot token valid"))
    t = o.post("/api/owner/connections/slack/test", json={}).json()
    assert t["ran"] and t["ok"] and called["tok"] == secret
    assert o.delete("/api/owner/connections/slack").json()["ready"] is False

def test_live_change_trigger_fires_on_a_source_change(env):
    from operator_ai import db, workers
    with db.use(db.DB):
        u = db.q("SELECT * FROM users WHERE username='owner-real-test'", one=True)
        wid = workers.create_worker(dict(u), "On change", "cohort_report", trigger="on_live_change")
        db.x("UPDATE workers SET last_run=0 WHERE id=?", (wid,))
        assert wid not in [w["id"] for w in workers.due()]          # first look arms it
        p = Path(os.environ["OPERATOR_LIVE_SEND_LOG"]); p.write_text(p.read_text() + "2026-10-21,09:00,fict_one,DM,phone,hey,\n")
        assert wid in [w["id"] for w in workers.due()]              # a Live change fires it

def test_profile_and_prefill_come_from_live_files(env):
    o = env["owner"]
    f = o.get("/api/profile/from-sources").json()
    assert f["fields"]["offer"] == "The Test Op System" and f["editable"] and "price" not in f["fields"]
    d = o.get("/api/diagnostic/demo").json(); assert d["demo"] is False and d["outbound"]["sent"] == 3
    w = o.get("/api/prefill/webinar_ops").json(); assert w["fields"]["daily_registrations"] == 0.1
    c = o.get("/api/coaching/demo").json(); assert c["examples"] and all("Fictional" not in e["text"] for e in c["examples"])
    acc = o.get("/api/live/accountability").json(); assert acc["weeks"] and acc["level"] in ("low", "medium", "high")
    onb = o.get("/api/live/onboarding").json(); assert onb["joins"][-1]["new_members"] == 7

def test_signin_opens_on_the_owner_login():
    s = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")
    sign = s[s.index("function SignIn("):s.index("function OwnerSignIn(")]
    assert "<OwnerSignIn" in sign and "Pitch demo" not in s and "Open the demo workspace" not in sign   # launch v2 CP-01: role switcher deleted
    assert "Demo workspace</button>" not in s                       # no demo switcher inside the real owner's workspace
