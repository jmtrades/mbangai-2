"""Launch FINAL Section A: A-1 renders off on Render + stuck-render sweeper, A-2 no self-minted credits, A-3 paid paths closed for members,
A-5 security quick wins (no session in /api/me, /api/corpus needs a login, HTML security headers, onrender host redirect)."""
import json, time, uuid, pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, footage_ads as FA, video_ads as VA, creative_jobs as cj, tenancy, credits
from tests.test_phase1b_footage import env, T, OWNER   # noqa: F401


@pytest.fixture
def c(): return TestClient(A.app)


def test_renders_off_on_render_and_switchable(monkeypatch):
    monkeypatch.delenv("OPERATOR_FOOTAGE_RENDERS", raising=False)
    monkeypatch.setenv("RENDER", "true"); assert not FA.renders_enabled()
    monkeypatch.setenv("OPERATOR_FOOTAGE_RENDERS", "1"); assert FA.renders_enabled()
    monkeypatch.delenv("RENDER"); monkeypatch.setenv("OPERATOR_FOOTAGE_RENDERS", "0"); assert not FA.renders_enabled()


def test_go_ahead_refused_and_nothing_held_when_renders_off(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_FOOTAGE_RENDERS", "0")
    before = credits.balance()
    with pytest.raises(FA.FootageError) as e: FA.start("boss", "va0123456789")
    assert e.value.status == 409 and "isn't available" in e.value.msg and "coming soon" not in e.value.msg   # C-21: fix-or-hide wording
    assert credits.balance() == before
    t = T("make UGC ads from this")
    from operator_ai import agent_video as AV
    assert AV.t_video_ads(t, "s", {}, OWNER)["status"] == "renders_off" and "isn't available" in t.said[0]   # C-21
    assert "aren't available" in cj.not_offered("ugc")["message"]   # C-21


def test_sweeper_refunds_a_stuck_package_once(env, monkeypatch):
    hid = credits.reserve_action("footage_ad", 3, job_id=f"stuck-{uuid.uuid4().hex[:6]}", detail="TEST stuck")
    held = credits.balance().get("reserved")
    pid = "va" + uuid.uuid4().hex[:10]
    pkg = {"id": pid, "user": "boss", "status": "rendering", "confirmed_at": time.time() - 3600,
           "holds": [{"id": hid, "ads": ["a", "b", "c"], "at": time.time() - 3600}],
           "variants": [{"key": k, "status": "queued"} for k in "abc"]}
    VA._save(pkg)
    monkeypatch.setattr(tenancy, "all_tenants", lambda: [tenancy.current()])
    assert FA.sweep_stuck() >= 1
    p2 = VA.get("boss", pid)
    assert p2["status"] == "failed_refunded" and all(h.get("settled") for h in p2["holds"])
    assert (credits.balance().get("reserved") or 0) < (held or 1)
    assert FA.sweep_stuck() == 0   # idempotent


def test_members_cannot_self_complete_or_buy(env, monkeypatch):
    from fastapi import HTTPException
    from operator_ai import api_credits as AC
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    class Rq: headers = {"host": "127.0.0.1"}
    assert tenancy.is_client()
    with pytest.raises(HTTPException) as e: AC.test_complete("ord_x", Rq(), {"username": "boss"})
    assert e.value.status_code == 403
    for fn, body in ((AC.topup, {"pack": "pack_1k"}), (AC.subscribe, {"plan": "starter"})):
        with pytest.raises(HTTPException) as e: fn(Rq(), body, {"username": "boss"})
        assert e.value.status_code == 403 and "open soon" in e.value.detail


def test_owner_cannot_test_complete_on_public_host():
    from operator_ai import api_credits
    class R:
        headers = {"host": "mbangai.com"}
    assert api_credits._public_host(R())
    R.headers = {"host": "mbang-ai.onrender.com"}; assert api_credits._public_host(R())
    R.headers = {"host": "127.0.0.1:8000"}; assert not api_credits._public_host(R())


def test_security_quick_wins(c):
    assert c.get("/api/corpus").status_code == 401
    r = c.get("/", headers={"accept": "text/html"})
    for h in ("referrer-policy", "permissions-policy"): assert h in r.headers, h
    assert "x-frame-options" in r.headers or "frame-ancestors" in r.headers.get("content-security-policy", "")
    r = c.get("/pricing?x=1", headers={"host": "mbang-ai.onrender.com"}, follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://mbangai.com/pricing?x=1"
    assert c.get("/health", headers={"host": "mbang-ai.onrender.com"}).status_code == 200
    for path in ("/ready", "/readyz", "/healthz"):
        pr = c.get(path, headers={"host": "mbang-ai.onrender.com"}, follow_redirects=False)
        assert pr.status_code != 301, path


def test_api_me_has_no_session_token(monkeypatch):
    from operator_ai import auth
    monkeypatch.setattr(auth, "current", lambda r: {"username": "boss", "role": "owner", "session": "SECRET-SESSION", "token": "T"})
    j = A.me(None)
    assert j["user"]["username"] == "boss" and "session" not in j["user"] and "token" not in j["user"] and "SECRET-SESSION" not in json.dumps(j)
