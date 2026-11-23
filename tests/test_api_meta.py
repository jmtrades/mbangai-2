"""HTTP surface for Connect Meta + run ads, as a fresh buyer workspace owner. Fake Graph at the network boundary only."""
import json, time, urllib.parse, pytest, httpx
from fastapi.testclient import TestClient
from operator_ai import meta_ads, meta_graph
from operator_ai.meta_graph import PracticeGraph
from operator_ai.live import net

PW = "buyer-test-password-1"
TOKEN = "EAA" + "x" * 40
SECRET = "appsec-test"

@pytest.fixture(scope="module")
def app():
    from pathlib import Path
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_meta_api.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    return app

@pytest.fixture(autouse=True)
def env(monkeypatch):
    net.set_sleep(lambda s: None); meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    clock = {"t": time.time()}; monkeypatch.setattr(meta_graph, "CLOCK", lambda: clock["t"])
    real = PracticeGraph(token=TOKEN, account="act_111", secret=SECRET); _REAL.append(real)
    def t(req):
        if req.url.path.endswith("oauth/access_token"):
            a = dict(urllib.parse.parse_qsl(req.url.query.decode()))
            return httpx.Response(200, json={"access_token": TOKEN if a.get("grant_type") == "fb_exchange_token" else "EAAshort" + "y" * 30})
        return real.handle(req) if "graph.facebook.com" in str(req.url) else httpx.Response(599)
    net.set_transport(httpx.MockTransport(t))
    for k in ("OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET", "OPERATOR_META_LOGIN_CONFIG_ID", "OPERATOR_PUBLIC_URL"): monkeypatch.delenv(k, raising=False)
    yield {"fake": fake, "clock": clock}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

_REAL = []
_n = [0]
def owner(app):
    from operator_ai import buyer; buyer._RL.clear(); _n[0] += 1
    code = buyer.new_invite("test", 7, "test")
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": f"Meta Co {_n[0]}", "display": "Boss", "username": f"meta-boss-{_n[0]}", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]

P = "/api/mbang/meta"

def test_status_setup_card_and_auth(app):
    c, _ = owner(app)
    s = c.get(P + "/status").json()
    assert s["mode"] == "practice" and not s["oauth_ready"] and s["setup_needed"] and "OPERATOR_" not in json.dumps(s) and s["can_edit"]   # L-07: env names stay owner-side
    r = c.post(P + "/oauth/start"); assert r.status_code == 409 and r.json()["detail"]["kind"] == "setup"
    assert TestClient(app).get(P + "/status").status_code == 401

def test_oauth_round_trip(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123"); monkeypatch.setenv("OPERATOR_META_APP_SECRET", SECRET)
    monkeypatch.setenv("OPERATOR_TRUST_PROXY", "1"); monkeypatch.setenv("OPERATOR_ALLOWED_HOSTS", "app.example.test")   # forwarded host only from a trusted proxy + allowlist (W6)
    c, _ = owner(app)
    url = c.post(P + "/oauth/start", headers={"x-forwarded-proto": "https", "x-forwarded-host": "app.example.test"}).json()["url"]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    assert url.startswith("https://www.facebook.com/v26.0/dialog/oauth?") and q["redirect_uri"] == "https://app.example.test/api/assistant/meta/oauth/callback"
    r = c.get("/api/assistant/meta/oauth/callback", params={"code": "c1", "state": q["state"]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("meta=connected")
    s = c.get(P + "/status").json(); assert s["connected"] and s["token_source"] == "oauth" and TOKEN not in json.dumps(s)
    r = c.get(P + "/oauth/callback", params={"code": "c1", "state": q["state"]}, follow_redirects=False)
    assert r.headers["location"].endswith("meta=failed")                                   # single-use state
    assert c.get(P + "/oauth/callback", params={"error": "access_denied"}, follow_redirects=False).headers["location"].endswith("meta=cancelled")

def test_token_assets_select_live_cap_disconnect(app):
    c, _ = owner(app)
    assert c.post(P + "/token", json={"token": "short", "app_secret": SECRET}).status_code == 400
    bad = c.post(P + "/token", json={"token": "EAA" + "z" * 40, "app_secret": SECRET}); assert bad.status_code == 400 and bad.json()["detail"]["fix"]
    r = c.post(P + "/token", json={"token": TOKEN, "app_secret": SECRET}).json()
    assert r["ok"] and TOKEN not in json.dumps(r) and SECRET not in json.dumps(r)
    a = c.get(P + "/assets").json(); assert a["accounts"][0]["id"] == "act_111" and TOKEN not in json.dumps(a)
    s = c.post(P + "/select", json={"account_id": "act_111", "page_id": "pg_1", "pixel_id": "px_1", "names": {"account": "Test"}}).json()
    assert s["ad_account_id"] == "act_111" and s["mode"] == "practice"
    assert c.post(P + "/select", json={"account_id": "123"}).status_code == 400
    assert c.post(P + "/live", json={"on": True}).json()["mode"] == "live"
    assert c.post(P + "/cap", json={"amount": 80}).status_code == 403                  # standing cap locked: spend changes always ask
    assert c.post(P + "/cap", json={"amount": 0}).json()["auto_cap"] == 0
    s = c.post(P + "/disconnect").json(); assert not s["connected"] and s["mode"] == "practice" and not s["live_enabled"]
    assert getattr(_REAL[-1], "revoked", False)          # grant revoked at Meta before the local wipe

def test_launch_approve_perf_pause_scale(app, env):
    from operator_ai import tenancy
    c, tid = owner(app)
    with tenancy.use(tid):
        spec = meta_ads.build_spec({"role": "owner", "username": "boss"}, "run at £50/day for 7 days to https://acme.test/apply",
                                   [{"kind": "image", "path": __file__, "headline": "H", "text": "Book a call", "cta": "BOOK_NOW", "job": "j"}], {"business_name": "Acme"})
        spec["_practice_q"] = [0.95, 0.05]
        spec["creatives"].append(dict(spec["creatives"][0], headline="H2"))
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), {"role": "owner", "username": "boss"})
    got = c.get(P + f"/actions/{a['id']}").json()
    assert got["status"] == "awaiting" and got["can_approve"] and got["summary"]["daily_txt"] == "£50/day"
    assert env["fake"].requests == []
    assert c.post(P + f"/actions/{a['id']}/maybe").status_code == 404
    done = c.post(P + f"/actions/{a['id']}/approve").json(); assert done["status"] == "done"
    assert c.post(P + f"/actions/{a['id']}/reject").json()["status"] == "done"            # a decided action can't be re-decided
    env["clock"]["t"] += meta_graph.SIM_SECS_PER_DAY * 4
    perf = c.get(P + "/perf").json(); assert perf["rows"]
    assert c.post(P + "/pause", json={"adset_ids": ["not-ours"]}).status_code == 400
    n = len(env["fake"].requests)
    p = c.post(P + "/pause", json={"losers": True}).json(); assert p["paused"] == [] and p["proposed"] and p["action"]["status"] == "awaiting" and p["action"]["kind"] == "pause"
    assert not [q for q in env["fake"].requests[n:] if q["method"] == "POST"]          # pause waits for the tap
    assert c.post(P + f"/actions/{p['action']['id']}/approve").json()["status"] == "done"
    sc = c.post(P + "/scale", json={"pct": 50}).json()
    assert sc["status"] == "approval"
    if sc["status"] == "approval": assert sc["action"]["status"] == "awaiting" and sc["plan"]["go"][0]["new_minor"] <= int(sc["plan"]["go"][0]["old_minor"] * 1.2)
    calls = c.get(P + "/calls").json()["calls"]; assert calls and TOKEN not in json.dumps(calls)
    assert c.get(P + "/actions/ma_nope").status_code == 404

def test_team_member_cannot_touch_meta(app):
    c, _ = owner(app)
    code = c.post("/api/tenant/team/invite", json={"role": "student", "email": "s@example.invalid"}).json()["code"]
    s = TestClient(app); s.__enter__()
    assert s.post("/api/join", json={"accept_terms": True, "code": code, "display": "S", "username": f"meta-stu-{_n[0]}", "password": PW}).status_code == 200
    for m, u in (("get", "/status"), ("post", "/pause"), ("post", "/scale"), ("get", "/perf")):
        assert getattr(s, m)(P + u).status_code == 403
