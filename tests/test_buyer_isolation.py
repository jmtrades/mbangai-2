"""Buyer flow + tenant isolation (28 Oct order): invite sign-up makes a NEW client workspace with no course KB; team join codes;
the labelled sample workspace; and proof that one workspace never sees the owner's (or another buyer's) data. Run on its own."""
import json, re, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "buyer-test-password-1"
# Addendum section 1 (8 Nov 2026): the product name "MBang AI" is platform branding shown in every workspace, so it is not a leak;
# the person (MBang / MBang's), outside authors, paths and owner-only marks still are.
LEAK = re.compile(r"m-?bang(?!\s+AI\b|ai\.com\b)|haynes|fladlien|devin\b|junior|jmtrades|/workspace/course|transcripts/|OWNERONLY-MARK", re.I)

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    import os
    from operator_ai import db
    tmp = tmp_path_factory.mktemp("own")
    (tmp / "tracker.csv").write_text("Business name,IG handle\nOWNERONLY-MARK Studio,@owneronly\n")
    os.environ.update(OPERATOR_LIVE_TRACKER=str(tmp / "tracker.csv"), OPERATOR_LIVE_STRATEGY=str(tmp / "strategy.md"))
    (tmp / "strategy.md").write_text("OWNERONLY-MARK strategy\n")
    db.DEMO_DB = Path(db.DB).with_name("demo_buyer.db")
    from operator_ai.app import app
    from operator_ai import auth, buyer
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-real-b", "owner", "Owner", pw="owner-only-pw-1", demo=False)
        db.x("INSERT INTO students(name,email,demo) VALUES('OWNERONLY-MARK student','x@example.invalid',0)")
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-real-b", "password": "owner-only-pw-1"}).status_code == 200
    codes = [buyer.new_invite("test", 7, "test") for _ in range(3)]
    yield {"app": app, "owner": owner, "codes": codes}

def signup(env, code, biz, user):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": biz, "display": biz + " Owner", "username": user, "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]

@pytest.fixture(scope="module")
def two(env):
    a, ta = signup(env, env["codes"][0], "Alpha Fitness", "alpha-boss")
    b, tb = signup(env, env["codes"][1], "Beta Yoga", "beta-boss")
    return {"a": a, "ta": ta, "b": b, "tb": tb}

def test_signup_needs_valid_unused_invite(env, two):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    base = {"business": "Gamma", "display": "G", "username": "gamma-boss", "password": PW, "accept_terms": True}
    assert c.post("/api/signup", json={**base, "invite": "nope"}).status_code == 403
    assert c.post("/api/signup", json={**base, "invite": env["codes"][0]}).status_code == 403          # already used
    assert c.post("/api/signup", json={**base, "invite": env["codes"][2], "password": "short"}).status_code == 400
    assert c.post("/api/signup", json={**base, "invite": env["codes"][2], "username": "alpha-boss"}).status_code in (400, 409)
    assert c.post("/api/signup", json={**base, "invite": env["codes"][2], "username": "owner-real-b"}).status_code in (400, 409)

def test_me_is_a_fresh_client_workspace(two):
    me = two["a"].get("/api/me").json()
    assert me["tenant"]["id"] == two["ta"] and me["user"]["role"] == "owner" and not me.get("demo_mode")
    f = set(me["features"])
    assert {"setup", "knowledge", "team", "billing", "help"} <= f
    assert not f & {"live", "console", "kb_import", "drive", "evals", "beyond", "chain", "mcp", "demo", "burst"}
    assert not LEAK.search(json.dumps(me))

def test_no_course_kb_or_owner_data(two):
    a = two["a"]
    assert a.get("/api/corpus").status_code == 200
    s = a.get("/api/search", params={"q": "objection handling sales call"}).json()
    assert not LEAK.search(json.dumps(s))
    for p in ("/api/kb", "/api/owner/notes", "/api/owner/kb", "/api/live/summary", "/api/beyond/status", "/api/buyers", "/api/drive/status",
              "/api/evals", "/t/x/api/me", "/mcp", "/docs", "/openapi.json", "/api/owner/brief", "/api/owner/scorecard"):
        r = a.get(p); assert r.status_code in (401, 403, 404), (p, r.status_code)
    st = a.get("/api/students").json()
    assert not any("OWNERONLY" in json.dumps(x) for x in st)
    assert a.get("/api/source", params={"path": "/workspace/course/transcripts/x.txt"}).status_code in (400, 403, 404)

def test_own_kb_is_searchable_only_in_own_workspace(two):
    a, b = two["a"], two["b"]
    text = "ALPHAMARKER our refund policy: students can pause the programme for up to four weeks if they are ill, no questions asked."
    assert a.post("/api/tenant/kb/text", json={"title": "Pause policy", "text": text}).status_code == 200
    assert any("Pause policy" in d["title"] for d in a.get("/api/tenant/kb").json()["docs"])
    assert "Pause policy" in json.dumps(a.get("/api/search", params={"q": "pause the programme ill"}).json())
    assert b.get("/api/tenant/kb").json()["docs"] == []
    assert "Pause policy" not in json.dumps(b.get("/api/search", params={"q": "pause the programme ill"}).json())
    r = b.post("/api/coach", json={"question": "Can I pause the programme if I'm ill?"}).json()
    assert "ALPHAMARKER" not in json.dumps(r) and not LEAK.search(json.dumps(r))

def test_tokens_dont_cross_workspaces(env, two):
    tok = two["a"].cookies.get("opai_session")
    assert tok.startswith(f"T.{two['ta']}.")
    forged = f"T.{two['tb']}." + tok.split(".", 2)[2]
    c = TestClient(env["app"]); c.cookies.set("opai_session", forged)
    r = c.get("/api/me"); assert not r.json().get("user") and "tenant" not in r.json() and "Beta" not in r.text, r.text
    assert c.get("/api/students").status_code == 401 and c.get("/api/tenant/setup").status_code == 401
    c2 = TestClient(env["app"]); c2.cookies.set("opai_session", tok.split(".", 2)[2])     # bare token against the owner DB
    r = c2.get("/api/me"); assert r.status_code == 401 or not r.json().get("user"), r.text
    assert c2.get("/api/students").status_code == 401
    assert env["owner"].get("/api/tenant/setup").status_code in (403, 404)                # owner has no tenant pages

def test_personality_and_settings_are_neutral(two):
    p = two["a"].get("/api/owner/personality").json()
    assert "Alpha Fitness" in json.dumps(p) and not LEAK.search(json.dumps(p))
    s = two["a"].get("/api/tenant/setup").json()
    assert s["integrations"] and all(i["mode"] in ("practice mode", "key saved") for i in s["integrations"])
    assert not LEAK.search(json.dumps(s))
    assert not LEAK.search(two["a"].get("/api/settings").text)

def test_get_crawl_has_no_leaks(env, two):
    a = two["a"]
    from tests._routes import all_routes
    paths = sorted({r.path for r in all_routes(env["app"]) if getattr(r, "methods", None) and "GET" in r.methods and "{" not in r.path and r.path.startswith("/api/")})
    bad = []
    for p in paths:
        if p.startswith(("/api/auth/", "/api/live/export")): continue
        r = a.get(p)
        if r.status_code == 200 and LEAK.search(r.text): bad.append((p, LEAK.search(r.text).group(0)))
    assert not bad, bad

def test_team_join_and_roles(env, two):
    a = two["a"]
    inv = a.post("/api/tenant/team/invite", json={"role": "student", "email": "s@example.invalid"}).json()
    code = inv["code"]
    s = TestClient(env["app"]); s.__enter__()
    r = s.post("/api/join", json={"accept_terms": True, "code": code, "display": "Sky Student", "username": "sky-student", "password": PW})
    assert r.status_code == 200 and r.json()["role"] == "student"
    me = s.get("/api/me").json(); assert me["user"]["role"] == "student" and me["tenant"]["id"] == two["ta"]
    assert s.get("/api/tenant/team").status_code == 403 and s.get("/api/tenant/setup").status_code == 403
    assert s.post("/api/checkin", json={"outreach": 10, "calls_booked": 1, "calls_shown": 1, "clients": 0, "revenue": 0, "blockers": "", "mood": 4}).status_code == 200
    s2 = TestClient(env["app"]); s2.__enter__()
    assert s2.post("/api/join", json={"accept_terms": True, "code": code, "display": "X", "username": "sky-two", "password": PW}).status_code == 403   # one-time
    s3 = TestClient(env["app"]); s3.__enter__()
    assert s3.post("/api/auth/login", json={"username": "sky-student", "password": PW}).status_code == 200
    assert s3.get("/api/me").json()["tenant"]["id"] == two["ta"]
    assert "Sky Student" not in json.dumps(two["b"].get("/api/students").json())

def test_sample_workspace_is_labelled_and_read_only(env):
    import importlib.util
    spec = importlib.util.spec_from_file_location("sample_tenant", Path(__file__).resolve().parents[1] / "scripts" / "sample_tenant.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.build(reset=True)
    for role in ("owner", "setter", "coach", "student"):
        c = TestClient(env["app"]); c.__enter__()
        assert c.post("/api/auth/sample", json={"role": role}).status_code == 200
        me = c.get("/api/me").json(); assert me["user"]["role"] == role and me["tenant"]["sample"]
        assert not LEAK.search(json.dumps(me))
    c = TestClient(env["app"]); c.__enter__(); c.post("/api/auth/sample", json={"role": "owner"})
    st = c.get("/api/students").json(); assert st and all("(example)" in x["name"] for x in st)
    assert c.post("/api/tenant/kb/text", json={"title": "x", "text": "word " * 30}).status_code == 403
    assert c.post("/api/tenant/team/invite", json={"role": "coach"}).status_code == 403
    assert c.post("/api/owner/personality", json={"assistant_name": "x"}).status_code == 403
    assert c.post("/api/auth/sample", json={"role": "admin"}).status_code == 400

def test_sample_builds_are_private_per_visitor_and_expire(env, monkeypatch):
    """vslfunnel (t228u): every sample visitor shares one example login, so what one visitor builds must not show for the next, and it expires."""
    import time
    from operator_ai import tenancy, threads, agent, mbang, sample_scope as ss, db
    a = TestClient(env["app"]); a.__enter__(); assert a.post("/api/auth/sample", json={"role": "owner"}).status_code == 200
    b = TestClient(env["app"]); b.__enter__(); assert b.post("/api/auth/sample", json={"role": "owner"}).status_code == 200
    va, vb = ss.visitor_for(a.cookies.get("opai_session")), ss.visitor_for(b.cookies.get("opai_session")); assert va != vb
    t = tenancy.get(ss.SAMPLE_TID)
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE role='owner' AND username LIKE 'sample-%' ORDER BY id LIMIT 1", one=True)
        seeded = {r["id"] for r in agent.list_threads(u)}   # seeded examples: visible to every visitor
        tok = ss.SV.set(va)
        try:
            tid = threads.create(u, "DEMO visitor A chat", source=agent.SOURCE)
            did = mbang.save(u["username"], "vsl_script", "DEMO visitor A script", "x", "# x", [], {}, None, True)
            assert tid in {r["id"] for r in agent.list_threads(u)} and did in {d["id"] for d in mbang.deliverables(u["username"])}
        finally: ss.SV.reset(tok)
    ra, rb = a.get("/api/mbang/agent/threads").json(), b.get("/api/mbang/agent/threads").json()
    ids = lambda r: {x["id"] for x in r["items"]}
    assert tid in ids(ra) and tid not in ids(rb) and seeded <= ids(rb)
    with tenancy.use(t):
        tok = ss.SV.set(vb)
        try:
            assert did not in {d["id"] for d in mbang.deliverables(u["username"])}
            with pytest.raises(PermissionError): agent.get_thread(tid, u)
        finally: ss.SV.reset(tok)
    monkeypatch.setenv("OPERATOR_SAMPLE_BUILD_TTL_H", "0.0001"); time.sleep(0.5)
    assert tid not in ids(a.get("/api/mbang/agent/threads").json())   # expired: hidden even from its maker
    c = TestClient(env["app"]); c.__enter__(); assert c.post("/api/auth/sample", json={"role": "owner"}).status_code == 200   # next visitor triggers the purge
    with tenancy.use(t):
        assert not db.q("SELECT 1 FROM threads WHERE id=?", (tid,), one=True) and not db.q("SELECT 1 FROM deliverables WHERE id=?", (did,), one=True)
        assert seeded <= {r["id"] for r in db.q("SELECT id FROM threads")}   # seeded examples are never purged

def test_signup_is_rate_limited_per_connection(env, monkeypatch):
    from operator_ai import buyer; buyer._RL.clear()
    monkeypatch.setenv("OPERATOR_SIGNUP_PER_IP_HOUR", "20")   # default is 150/hour so a 100+ room on one venue wifi can all join; the limiter itself is what's tested
    c = TestClient(env["app"])
    codes = [c.post("/api/signup", json={"invite": "bad", "business": "Zed", "username": "zed-x", "password": PW, "accept_terms": True}, headers={"x-forwarded-for": "203.0.113.9"}).status_code for _ in range(22)]
    assert codes[:20] == [403] * 20 and codes[-1] == 429   # the per-connection limit holds
    buyer._RL.clear()

def test_tools_answer_without_owner_or_author_names(two):
    import time
    a = two["a"]
    outs = [a.post("/api/diagnostic", json={"outbound": {"sent": 200, "replies": 10, "calls": 2, "shows": 1, "closes": 0}}),
            a.post("/api/coaching", json={"kind": "dm", "text": "Hey! Loved your reel, want to hop on a call about growing your coaching business?"}),
            a.post("/api/coach", json={"question": "How should I handle a lead who says it's too expensive?"}),
            a.get("/api/diagnostic/demo"), a.get("/api/coaching/demo")]
    r = a.post("/api/review", json={"text": "Headline: Get more clients. Join my programme today and transform your life with my proven system.", "kind": "auto"})
    outs.append(r)
    assert r.status_code == 200 and r.json()["run_id"], r.text   # a signed-in buyer's review is accepted, not refused
    for _ in range(60):
        rr = a.get(f"/api/runs/{r.json()['run_id']}")
        if rr.status_code != 200 or rr.json().get("status") not in ("running", "queued"): break
        time.sleep(0.2)
    assert rr.status_code == 200 and rr.json().get("status") not in ("running", "queued"), rr.text   # the buyer can read their own run to completion
    outs.append(rr)
    for o in outs:
        # every tool answers the buyer (a refusal would hide a leak); /api/coaching/demo is member-allowed since e2f71f80 (kinds list
        # only, no owner examples), so it answers 200 too and the LEAK check below still runs on it
        assert o.status_code == 200, (o.request.url, o.status_code, o.text[:200])
        assert not LEAK.search(o.text), (o.request.url, LEAK.search(o.text).group(0), o.text[:300])

def test_signed_in_buyer_can_load_ui_chunks(two):
    """Lazy screen chunks load AFTER sign-in, so a workspace session must be able to fetch the built UI (static files only)."""
    from operator_ai.app import WEB_DIST
    chunks = sorted((WEB_DIST / "assets").glob("*.js")) if (WEB_DIST / "assets").exists() else []
    if not chunks: pytest.skip("web/dist not built")
    a = two["a"]
    for f in chunks[:5]:
        r = a.get(f"/preview/assets/{f.name}")
        assert r.status_code == 200, (f.name, r.status_code)
    assert a.get("/api/owner/sources").status_code in (403, 404)

def test_dashboard_is_per_workspace_and_not_labelled_demo(env, two):
    """Risk scores are cached per workspace (never another workspace's cohort) and a buyer's real numbers are not called fictional."""
    for c in (env["owner"], two["a"], two["b"], env["owner"]):
        c.get("/api/dashboard")
    da, db_ = two["a"].get("/api/dashboard").json(), two["b"].get("/api/dashboard").json()
    assert da["kpis"]["demo_data"] is False and db_["kpis"]["demo_data"] is False
    assert not LEAK.search(json.dumps(da)) and not LEAK.search(json.dumps(db_))
    # B has nobody; A counts only its own roster (the student who joined A earlier in this file), never the owner's or B's
    assert db_["kpis"]["students"] == 0 and da["kpis"]["students"] == len(two["a"].get("/api/students").json()) <= 1

def test_member_sees_own_creatives_never_others_or_owners(two):
    from operator_ai import creative_jobs as CJ, creatives as C, tenancy
    from operator_ai.app import client_scrub_text  # noqa: F401  (app loaded)
    with tenancy.use(tenancy.get(two["ta"])): own_tid = CJ._tenant_id()
    assert own_tid == two["ta"]
    C.FILES.mkdir(parents=True, exist_ok=True)
    jobs = {"hf1000000000001111": two["ta"], "hf1000000000002222": None}      # Alpha's render, and an owner render
    for jid, tid in jobs.items():
        CJ._set(jid, id=jid, kind="image", status="done", file=f"{jid}.png", tenant=tid, created=0)
        (C.FILES / f"{jid}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    try:
        a, b = two["a"], two["b"]
        assert a.get("/api/assistant/creatives/jobs/hf1000000000001111").status_code == 200
        assert a.get("/api/assistant/creatives/hf1000000000001111.png").status_code == 200
        assert b.get("/api/assistant/creatives/hf1000000000001111.png").status_code == 404           # another member: never
        assert b.get("/api/assistant/creatives/jobs/hf1000000000001111").status_code == 404
        assert a.get("/api/assistant/creatives/hf1000000000002222.png").status_code == 404           # the owner's renders: never
    finally:
        with CJ._LOCK:
            d = CJ._load(); [d.pop(j, None) for j in jobs]; CJ._save(d)
        for j in jobs: (C.FILES / f"{j}.png").unlink(missing_ok=True)
