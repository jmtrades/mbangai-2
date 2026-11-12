"""Section 17: production is real, empty when necessary, and never shows fixtures as customer data.

* every seed / reset / sample / simulate / practice route is classified, and in production (OPERATOR_ENV=production) each
  dev-only one answers 403 before any handler runs (anonymous, real owner and member sessions alike);
* outside production the same routes still reach their handlers (the pitch demo keeps working);
* after startup and after one run of every background tick, no fictional row exists in the real owner database or in two
  member workspaces (two tenants, two business contexts, owner + coach actors in the owner workspace);
* seeders refuse in production even when called directly; metrics and the business pulse expose missing-data status
  (unknown is never shown as 0); owner views refuse non-owner roles server side.
Run this file on its own (it switches the process to split-database mode like tests/test_demo_split.py)."""
import json, os, re, sqlite3, subprocess, sys, time, uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PW = "prod-iso-test-password-1"
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|\(example\)", re.I)
AUDIT_WORDS = re.compile(r"seed|reset|sample|simulate|practice|demo|burst|mock|fake|fixture", re.I)


@pytest.fixture(scope="module")
def env():
    from operator_ai import db, auth, live_ops
    prev = db.DEMO_DB
    db.DEMO_DB = Path(db.DB).with_name("demo_prod_iso.db")
    from operator_ai.app import app
    live_ops.install_production_guard(app)       # idempotent; app.py installs it once the section-17 patch is applied (wiring test below)
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        for u, role in (("prod-owner", "owner"), ("prod-coach", "coach")):
            try: auth.create_user(u, role, role.title(), pw=PW, demo=False)
            except Exception: pass
    clients = {}
    for u in ("prod-owner", "prod-coach"):
        c = TestClient(app); c.__enter__()
        assert c.post("/api/auth/login", json={"username": u, "password": PW}).status_code == 200
        clients[u] = c
    members = []
    from operator_ai import buyer
    for biz in ("Dental Growth Studio", "Roofing Leads Co"):     # two tenants, two materially different businesses
        buyer._RL.clear(); k = uuid.uuid4().hex[:6]
        c = TestClient(app); c.__enter__()
        r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"{biz} {k}", "display": "Boss",
                                        "username": f"prod-iso-{k}", "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        members.append((c, r.json()["tenant"]["id"]))
    yield {"app": app, "owner": clients["prod-owner"], "coach": clients["prod-coach"], "members": members}
    db.DEMO_DB = prev


def _routes(app):
    from tests._routes import all_routes
    out = []
    for r in all_routes(app):
        for m in sorted(getattr(r, "methods", None) or []):
            if m in ("HEAD", "OPTIONS"): continue
            out.append((m, r.path))
    return out


def _concrete(path):
    return re.sub(r"\{[^}]+\}", "1", path)


def test_every_audit_word_route_is_classified(env):
    """A new demo/seed/sample/simulate/practice route fails this test until it is put on DEV_ONLY or reviewed as real."""
    from operator_ai import live_ops
    os.environ["OPERATOR_ENV"] = "production"
    try:
        unclassified = []
        for m, p in _routes(env["app"]):
            if not AUDIT_WORDS.search(p) or p.startswith(("/assets", "/static")): continue
            if live_ops.production_refusal(m, _concrete(p)) or p in live_ops.DEV_REVIEWED_ALLOWED: continue
            unclassified.append(f"{m} {p}")
    finally:
        os.environ.pop("OPERATOR_ENV", None)
    assert unclassified == [], "classify these routes in live_ops.DEV_ONLY or DEV_REVIEWED_ALLOWED: " + ", ".join(unclassified)


def test_dev_only_routes_are_refused_in_production_for_every_caller(env, monkeypatch):
    from operator_ai import live_ops
    monkeypatch.setenv("OPERATOR_ENV", "production")
    dev = [(m, _concrete(p)) for m, p in _routes(env["app"]) if live_ops.production_refusal(m, _concrete(p))]
    assert len(dev) >= 14, dev       # every DEV_ONLY family is actually mounted on the app
    anon = TestClient(env["app"])
    callers = {"anonymous": anon, "owner": env["owner"], "coach": env["coach"], "member": env["members"][0][0]}
    for name, c in callers.items():
        for m, p in dev:
            r = c.request(m, p, json={})
            assert r.status_code == 403, (name, m, p, r.status_code, r.text[:200])
            j = r.json(); assert j["production"] is True and j["route_class"] == "dev_only" and "production" in j["detail"]


def test_dev_routes_still_reach_handlers_outside_production(env, monkeypatch):
    monkeypatch.delenv("OPERATOR_ENV", raising=False)
    c = TestClient(env["app"])
    r = c.post("/api/auth/demo", json={"role": "owner"})
    assert r.status_code == 200 and r.json() == {"ok": True} and r.cookies.get("opai_session"), r.text   # served by its handler (demo sign-in), not the guard
    assert c.get("/api/me").json()["user"]["role"] == "owner"
    assert c.post("/api/payments/mock/webhook", content=b"{}").json().get("route_class") != "dev_only"


def test_real_and_no_fakes_follow_production(monkeypatch, tmp_path):
    from operator_ai import db, live_ops
    single = tmp_path / "single.db"
    monkeypatch.setattr(db, "DB", single); monkeypatch.setattr(db, "DEMO_DB", single)   # legacy single-file layout
    with db.use(single):
        monkeypatch.delenv("OPERATOR_ENV", raising=False)
        assert live_ops.real() is False and live_ops.no_fakes() is False      # legacy test mode keeps its labelled fixtures
        monkeypatch.setenv("OPERATOR_ENV", "production")
        assert live_ops.real() is True and live_ops.no_fakes() is True        # production: never fixtures, even in one file


def test_seeders_refuse_in_production_even_when_called_directly(env, monkeypatch, tmp_path):
    from operator_ai import db, seed, demo_story, live_ops, demo_ai
    monkeypatch.setenv("OPERATOR_ENV", "production")
    demo = Path(db.DEMO_DB)
    with db.use(demo):
        n0 = db.q("SELECT COUNT(*) n FROM students", one=True)["n"]
        assert seed.seed(force=True) is False
        assert db.q("SELECT COUNT(*) n FROM students", one=True)["n"] == n0
        with pytest.raises(live_ops.ProductionRefused): demo_story.clean_story("prod-owner")
        with pytest.raises(live_ops.ProductionRefused): demo_story.seed_story_questions()
        assert demo_ai.on() is False
    with db.use(db.DB):
        monkeypatch.delenv("OPERATOR_ENV", raising=False)
        assert seed.seed(force=True) is False                                 # a real database is never seeded, production or not
        with pytest.raises(live_ops.ProductionRefused): demo_story.clean_story("prod-owner")
    for script in ("reseed_leads.py", "sample_tenant.py", "reset_builder_demo.py"):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / script)], cwd=str(ROOT), capture_output=True, text=True, timeout=180,
                           env={**os.environ, "OPERATOR_ENV": "production", "OPERATOR_DATA_DIR": str(tmp_path / "d"), "PYTHONPATH": str(ROOT),
                                "OPERATOR_DISABLE_LLM": "1"})
        assert r.returncode != 0 and "OPERATOR_ENV=production" in (r.stdout + r.stderr), (script, r.stdout[-300:], r.stderr[-300:])
    assert not (tmp_path / "d" / "demo.db").exists() or sqlite3.connect(tmp_path / "d" / "demo.db").execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE name='leads'").fetchone()[0] == 0


def _fake_rows(path):
    """Rows marked fictional (demo=1) or carrying a fixture marker in any text column, per table."""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True); out = {}
    try:
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            cols = [r[1] for r in c.execute(f"PRAGMA table_info('{t}')")]
            if t in ("audit", "settings", "runs", "_schema_version"): continue   # history/config, not displayed customer data
            n = 0
            if "demo" in cols: n += c.execute(f"SELECT COUNT(*) FROM '{t}' WHERE demo=1").fetchone()[0]
            for col in cols:
                try:
                    for (v,) in c.execute(f"SELECT \"{col}\" FROM '{t}' WHERE typeof(\"{col}\")='text' LIMIT 2000"):
                        if MARK.search(v or ""): n += 1
                except sqlite3.Error:
                    pass
            if n: out[t] = n
    finally:
        c.close()
    return out


def test_no_fake_rows_after_startup_and_every_background_tick(env, monkeypatch):
    from operator_ai import db, tenancy, workers, agent_schedules, goals, ops_worker, exec_hub, seed
    monkeypatch.setenv("OPERATOR_ENV", "production")
    with TestClient(env["app"]):                    # a second startup in production mode
        pass
    now = time.time()
    with db.use(db.DB):
        seed.seed()
        workers.tick(); exec_hub.tick(now)
    agent_schedules.tick(now); goals.tick(now); ops_worker.tick(now)
    for _, tid in env["members"]:
        with tenancy.use(tid):
            workers.tick(); exec_hub.tick(now)
    for m in ("/api/office/today", "/api/office/pulse", "/api/dashboard", "/api/workspace"):   # reads that used to seed samples lazily
        for c, _ in env["members"]: c.get(m)
        env["owner"].get(m)
    assert _fake_rows(db.DB) == {}
    for _, tid in env["members"]:
        p = tenancy.db_path(tenancy.get(tid))
        assert _fake_rows(p) == {}, (tid, _fake_rows(p))


def test_metrics_expose_missing_data_status_never_zero(tmp_path, monkeypatch):
    from collections import deque
    from operator_ai import metrics, config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(metrics, "_q", deque(maxlen=20000))      # this test process's own earlier requests are not "no data"
    a = metrics.aggregate()
    assert a["requests_5m"] == 0 and a["error_rate_pct"] is None and a["data_status"] == "no_data"
    s = metrics.system({"disk_free_mb": 9000, "mem_avail_mb": None, "queue_depth": None, "job_workers": 1, "role": "leader"})
    f = s["freshness"]
    assert f["error_rate_pct"]["status"] == "no_data" and f["mem_avail_mb"]["status"] == "missing" and f["queue_depth"]["status"] == "missing"
    assert f["disk_free_mb"]["status"] == "ok" and f["disk_free_mb"]["as_of"] and "filesystem" in f["disk_free_mb"]["source"]
    assert s["tiles"]["error_rate_pct"] is None and s["tiles"]["queue_depth"] is None


def test_pulse_tile_is_unknown_when_its_source_is_missing(tmp_path):
    from operator_ai import db, office
    p = tmp_path / "empty.db"; sqlite3.connect(p).close()
    with db.use(p):
        assert office._n_known("SELECT COUNT(*) n FROM leads") is None            # no table: unknown, not 0
        w = office._work_section({"username": "x"})
        t = office._tile("New leads", w["leads"], "last 7 days", "leads table")
    assert w["leads"] is None and t["value"] == "unknown" and t["data_status"] == "missing" and t["source"] == "leads table" and t["as_of"]


def test_owner_views_enforce_role_and_scope_server_side(env):
    for path in ("/api/owner/command", "/api/owner/command/system", "/api/owner/command/log"):
        assert env["owner"].get(path).status_code == 200, path
        assert env["coach"].get(path).status_code == 403, path                   # same workspace, other actor: refused server side
        for c, _ in env["members"]: assert env and c.get(path).status_code in (401, 403), path   # member workspaces: never
    assert TestClient(env["app"]).get("/api/owner/command").status_code == 401


def test_app_py_installs_the_guard_and_skips_demo_seeding_in_production():
    """Wiring (app.py is owned by the integrator): fails until the section-17 app.py patch is applied."""
    src = (ROOT / "operator_ai" / "app.py").read_text(encoding="utf-8")
    assert "install_production_guard(app)" in src
    assert re.search(r"if _lo0\.production\(\)(?: or [^:]*public_host\(\))?: pass", src)
    assert "ready_report(" in src and "health_report(" in src
