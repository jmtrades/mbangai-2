"""Launch v2 CP-01 (Junior, 12 Nov 16:04): no demo page, no demo sign-in, nothing usable logged out. L1/L5/L6/L7 core checks, offline."""
import json
from fastapi.testclient import TestClient


def _anon():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); c.real_demo_route = True; return c


def test_L1_demo_signin_route_is_gone_for_every_role():
    c = _anon()
    for body in ({"role": r} for r in ("owner", "coach", "setter", "closer", "student")):
        r = c.post("/api/auth/demo", json=body)
        assert r.status_code in (403, 404, 405, 410) and "opai_session" not in r.headers.get("set-cookie", ""), (body, r.status_code)
    assert c.post("/api/auth/demo", json={}).status_code in (403, 404, 405, 410)
    assert c.get("/api/me").json().get("user") is None


def test_L1_demo_code_and_flag_are_deleted():
    from operator_ai import auth
    assert not hasattr(auth, "demo_login") and not hasattr(auth, "DEMO_MODE")


def test_L1_demo_account_cannot_sign_in_on_the_public_host(monkeypatch):
    from operator_ai import auth, db
    monkeypatch.setenv("RENDER", "true")
    with db.use(db.DEMO_DB if db.split() else db.DB):
        db.init(); auth.create_user("demo-lockdown-test", "owner", "TEST demo — DELETE ME", demo=True)
        assert auth.login("demo-lockdown-test", auth.DEMO_PASSWORD) is None


def _pub(monkeypatch):
    monkeypatch.setenv("RENDER", "true"); monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    return _anon()


def test_L5_config_needs_sign_in(monkeypatch):
    assert _pub(monkeypatch).get("/api/config").status_code == 401


def test_L6_public_probes_are_short(monkeypatch):
    c = _pub(monkeypatch)
    for p in ("/health", "/healthz", "/ready", "/readyz", "/api/health"):
        r = c.get(p); body = r.json()
        assert set(body) <= {"ok", "ready", "sha"}, (p, body)
        assert not any(k in json.dumps(body) for k in ("llm", "ledger", "budget", "demo", "tenants", "chunks", "embeddings")), (p, body)


def test_L3_draft_pages_404_anonymously_and_open_for_the_owner(monkeypatch):
    from operator_ai import tenancy, sites, auth, db
    from tests.exec_fakes import tenant, OWNER
    c = _pub(monkeypatch)
    t = tenant()
    with tenancy.use(t):
        m = sites.build("webinar", OWNER, "# TEST Draft Gate — DELETE ME\n\nA plain test page.", "TEST Draft Gate")
        slug = m["slug"] if isinstance(m, dict) else m
        meta = sites._meta(slug); page = meta["pages"][0]
    for p in (f"/s/{slug}/{page}", f"/p/k{slug}/", f"/p/k{slug}/index.html"):
        r = c.get(p, follow_redirects=False)
        assert r.status_code in (401, 404), (p, r.status_code)
    assert c.post(f"/s/{slug}/submit", data={"email": "x@example.invalid"}).status_code in (401, 404)
    # owner signs in to their own workspace -> sees the draft
    tok = c.post("/api/auth/login", json={"username": "boss", "password": "correct-horse-battery-1"})
    if tok.status_code == 200:
        r = c.get(f"/s/{slug}/{page}"); assert r.status_code in (200, 503), r.status_code
    # published -> public; offline -> 404 again
    with tenancy.use(t):
        mm = sites._meta(slug); mm["published"] = {"at": 1, "by": "boss", "where": "hosted", "url": f"/s/{slug}/{page}"}
        (sites.root() / slug / "site.json").write_text(json.dumps(mm))
    anon = _pub(monkeypatch)
    assert anon.get(f"/s/{slug}/{page}").status_code in (200, 503)
    with tenancy.use(t): sites.archive(slug, OWNER, True)
    assert anon.get(f"/s/{slug}/{page}").status_code == 404


def test_L2_no_demo_ui_strings_in_the_member_app():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "web" / "src"
    bad = [str(p) for p in root.rglob("*.tsx") if any(s in p.read_text(encoding="utf-8") for s in ("/api/auth/demo", "Send as a DEMO member", "Try the demo", "Pitch demo"))]
    assert not bad, bad


def test_l1_sample_signin_closed_on_public_host(monkeypatch):
    _pub(monkeypatch)
    from operator_ai.app import app
    c = TestClient(app)
    assert c.get("/api/auth/sample").json() == {"available": False}
    r = c.post("/api/auth/sample", json={"role": "owner"})
    assert r.status_code == 404 and "opai_session" not in r.cookies
