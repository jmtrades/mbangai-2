"""Community launch sign-up (1 Nov 2026): one multi-use community code -> many isolated member workspaces, AI on for members (their
own budget, never the owner's), recovery code shown once, email-free password reset (personal + owner-issued codes), real-IP login
throttle, owner members overview. Run on its own."""
import json, re, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "launch-test-password-1"
LEAK = re.compile(r"m-?bang|haynes|fladlien|devin\b|junior|jmtrades|/workspace/course|transcripts/", re.I)

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_launch.db")
    from operator_ai.app import app
    from operator_ai import auth, buyer, settings
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-launch", "owner", "Owner", pw="owner-launch-pw-1", demo=False)
        owner_budget = settings.get("ai_token_budget")
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-launch", "password": "owner-launch-pw-1"}).status_code == 200
    r = owner.post("/api/buyers/community", json={"max_uses": 3, "days": 7, "note": "test community"})
    assert r.status_code == 200, r.text
    yield {"app": app, "owner": owner, "code": r.json()["code"], "link": r.json()["link_path"], "owner_budget": owner_budget}

def _new(env, user, code=None, **kw):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    r = c.post("/api/signup", json={"invite": code or env["code"], "business": f"{user} Biz", "display": user, "username": user, "password": PW, "accept_terms": True, **kw})
    return c, r

def test_community_code_many_isolated_workspaces(env):
    assert env["link"].startswith("/?invite=JOIN-")
    a, ra = _new(env, "member-one"); b, rb = _new(env, "member-two")
    assert ra.status_code == 200 and rb.status_code == 200, (ra.text, rb.text)
    ja, jb = ra.json(), rb.json()
    assert ja["tenant"]["id"] != jb["tenant"]["id"]
    assert ja["recovery_code"].startswith("RC-") and ja["recovery_code"] != jb["recovery_code"]
    me = a.get("/api/me").json(); assert me["tenant"]["id"] == ja["tenant"]["id"] and not LEAK.search(json.dumps(me))
    # member AI is on in their own workspace; the owner's budget is untouched
    from operator_ai import tenancy, settings, db
    with tenancy.use(tenancy.get(ja["tenant"]["id"])): assert int(settings.get("ai_token_budget")) > 0
    with db.use(db.DB): assert settings.get("ai_token_budget") == env["owner_budget"]
    # course KB stays owner-only
    assert a.get("/api/buyers/overview").status_code in (401, 403)
    assert a.post("/api/buyers/community", json={}).status_code in (401, 403)

def test_code_runs_out_and_revoke(env):
    _, r3 = _new(env, "member-three"); assert r3.status_code == 200
    _, r4 = _new(env, "member-four"); assert r4.status_code == 403   # max_uses 3
    r = env["owner"].post("/api/buyers/community", json={"max_uses": 10}); code = r.json()["code"]
    env["owner"].post("/api/buyers/community/revoke", json={"hint": code[-4:]})
    _, r5 = _new(env, "member-five", code=code); assert r5.status_code == 403
    _, r6 = _new(env, "member-six", code="JOIN-nope"); assert r6.status_code == 403

def test_terms_and_password_rules(env):
    r = env["owner"].post("/api/buyers/community", json={"max_uses": 10}); code = r.json()["code"]
    _, r1 = _new(env, "member-seven", code=code, accept_terms=False); assert r1.status_code == 400
    _, r2 = _new(env, "member-seven", code=code, password="short"); assert r2.status_code == 400
    u = env["owner"].get("/api/buyers/community").json()["codes"]; assert any(c["hint"] == code[-4:] and c["uses"] == 0 for c in u)

def test_reset_with_recovery_code_and_owner_code(env):
    from operator_ai import buyer, auth
    c, r = _new(env, "member-eight", code=env["owner"].post("/api/buyers/community", json={"max_uses": 5}).json()["code"])
    rc = r.json()["recovery_code"]
    x = TestClient(env["app"]); x.__enter__()
    assert x.post("/api/auth/reset", json={"username": "member-eight", "code": "RC-wrong", "password": "brand-new-password-1"}).status_code == 403
    ok = x.post("/api/auth/reset", json={"username": "member-eight", "code": rc, "password": "brand-new-password-1"})
    assert ok.status_code == 200, ok.text
    new_rc = ok.json()["recovery_code"]; assert new_rc != rc
    assert not (c.get("/api/me").json() or {}).get("user")                          # old sessions signed out
    assert x.post("/api/auth/reset", json={"username": "member-eight", "code": rc, "password": "another-password-12"}).status_code == 403   # old code dead
    y = TestClient(env["app"]); y.__enter__()
    assert y.post("/api/auth/login", json={"username": "member-eight", "password": "brand-new-password-1"}).status_code == 200
    oc = env["owner"].post("/api/buyers/reset-code", json={"username": "member-eight"}); assert oc.status_code == 200
    code = oc.json()["code"]; assert code.startswith("RESET-")
    assert x.post("/api/auth/reset", json={"username": "member-eight", "code": code, "password": "owner-reset-pass-12"}).status_code == 200
    assert x.post("/api/auth/reset", json={"username": "member-eight", "code": code, "password": "owner-reset-pass-13"}).status_code == 403   # one-time
    # the owner account can never be reset this way
    assert env["owner"].post("/api/buyers/reset-code", json={"username": "owner-launch"}).status_code == 404
    assert x.post("/api/auth/reset", json={"username": "owner-launch", "code": "RC-x", "password": "owner-hijack-pass-1"}).status_code == 403

def test_login_throttle_is_per_real_ip(env):
    from operator_ai import auth; auth._FAILS.clear()
    c = TestClient(env["app"]); c.__enter__()
    for i in range(auth.FAIL_LIMIT_IP):   # a shared room IP gets FAIL_LIMIT_IP (default 20) tries, not 8
        c.post("/api/auth/login", json={"username": f"nobody{i}", "password": "x" * 12}, headers={"x-forwarded-for": "203.0.113.9"})
    assert c.post("/api/auth/login", json={"username": "nobody", "password": "x" * 12}, headers={"x-forwarded-for": "203.0.113.9"}).status_code == 429
    # a different visitor behind the same proxy is NOT locked out
    _, r = _new(env, "member-nine", code=env["owner"].post("/api/buyers/community", json={"max_uses": 5}).json()["code"])
    assert c.post("/api/auth/login", json={"username": "member-nine", "password": PW}, headers={"x-forwarded-for": "198.51.100.7"}).status_code == 200
    auth._FAILS.clear()

def test_owner_overview(env):
    o = env["owner"].get("/api/buyers/overview"); assert o.status_code == 200, o.text
    j = o.json(); names = {m["owner"] for m in j["members"]}
    assert {"member-one", "member-two"} <= names and j["total"] >= 2 and j["codes"]
    assert all("credits_left" in m for m in j["members"] if m["status"] == "active")

def test_llm_busy_gate():
    from operator_ai import llm
    assert llm.friendly(llm.LLMError(llm.BUSY)) == llm.BUSY
    s = llm._GSEM; n = llm.MAX_INFLIGHT
    for _ in range(n): s.acquire()
    old = llm.SLOT_WAIT; llm.SLOT_WAIT = 0.2
    try:
        with pytest.raises(llm.LLMError):
            with llm._slot(): pass
    finally:
        llm.SLOT_WAIT = old
        for _ in range(n): s.release()
