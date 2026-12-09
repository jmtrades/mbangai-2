"""8 Dec 2026 (ship after b03ed11a), item 4: the first board-pack request after a start was slow (tests/test_A02, "GET is free and
instant", went over 0.5 s on a busy machine). The one-time work it paid for is done at start now:

  - the lazy imports and their regex compiles, the price book and credit rules      first_request_warm.warm_process(), startup hook
  - database set-up: the users.last_seen column (it was added by the member's first signed-in request, an ALTER TABLE that also
    made every open connection re-read the schema)                                   auth.init(): workspace creation and start
  - the credit tables and the expired-hold sweep of each member workspace           first_request_warm.warm_workspaces(), background

tests/test_A02 is unchanged and stays the timing check. These check the pieces. CONTROLLED: test workspaces, no network, no AI."""
import sqlite3
import sys

from operator_ai import auth, credits, db, first_request_warm as W, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


def test_warm_process_imports_what_the_first_request_used_to_import_and_runs_once():
    W._STATE["process"] = None
    out = W.warm_process()
    assert out["modules"] == len(W.MODULES) and "again" not in out, out
    for m in ("whitelabel", "voice_net", "attribution", "sample_scope", "office_chat"):      # the five the first board-pack GET imported
        assert "operator_ai." + m in sys.modules, m
    again = W.warm_process()
    assert again.get("again") is True and again["modules"] == out["modules"]
    assert W.status()["process"]["modules"] == len(W.MODULES)


def test_a_failing_step_never_stops_the_start(monkeypatch):
    W._STATE["process"] = None
    monkeypatch.setattr(W, "_prices", lambda: 1 / 0)
    monkeypatch.setattr(W, "MODULES", W.MODULES + ("no_such_module_TEST",))
    out = W.warm_process()
    assert out["modules"] == len(W.MODULES) - 1
    W._STATE["process"] = None


def test_the_startup_hook_runs_it_and_no_thread_starts_under_pytest(app):
    assert W.status()["process"] and W.status()["process"]["modules"] >= len(W.MODULES) - 1     # the app fixture started the app
    assert W.start_background() is False                                                        # Render only, never in tests
    src = open(sys.modules["operator_ai.app"].__file__, encoding="utf-8").read()
    assert "_frw.warm_process(); _frw.start_background()" in src


def test_last_seen_column_exists_before_the_first_request(app, boss):
    """Database set-up is done when the workspace is created: the first signed-in request changes no schema."""
    c, ten = owner(app)
    with tenancy.use(ten):
        cols = [r["name"] for r in db.q("PRAGMA table_info(users)")]
        assert "last_seen" in cols and "last_login" in cols, cols
        seen = []
        real = db.conn
        def traced():
            k = real(); k.set_trace_callback(lambda s: seen.append(s)); return k
        db.conn, was = traced, real
        try:
            db.close_cached() if hasattr(db, "close_cached") else None
            r = c.get("/api/office/board-pack")
        finally:
            db.conn = was
    assert r.status_code == 200
    assert not [s for s in seen if s.lstrip().upper().startswith("ALTER TABLE")], [s for s in seen if "ALTER" in s.upper()]


def test_an_older_workspace_gets_the_column_at_start_not_in_a_request(tmp_path, monkeypatch):
    """A users table made before last_seen existed: auth.init() (run for every workspace at start) adds it; the request-time
    fallback in _touch_seen is left for a database this has not reached."""
    p = tmp_path / "old.db"
    k = sqlite3.connect(p)
    k.execute("CREATE TABLE users(username TEXT PRIMARY KEY, display TEXT, pw_hash TEXT, role TEXT NOT NULL DEFAULT 'member', created REAL)")
    k.commit(); k.close()
    with db.use(p):
        assert "last_seen" not in [r["name"] for r in db.q("PRAGMA table_info(users)")]
        auth.init()
        cols = [r["name"] for r in db.q("PRAGMA table_info(users)")]
        assert "last_seen" in cols and "last_login" in cols, cols
        auth.init()                                                     # again: nothing to add, no error
        assert [r["name"] for r in db.q("PRAGMA table_info(users)")].count("last_seen") == 1


def test_warm_workspaces_reads_existing_wallets_and_creates_none(app, boss, monkeypatch):
    c, ten = owner(app)
    with tenancy.use(ten):
        credits._init()
        had = db.q("SELECT COUNT(*) n FROM credit_wallet", one=True)["n"]
        led = db.q("SELECT COUNT(*) n FROM credit_ledger", one=True)["n"]
    out = W.warm_workspaces(pause=0)
    assert out["workspaces"] >= 1 and out["wallets_read"] <= out["workspaces"], out
    with tenancy.use(ten):
        assert db.q("SELECT COUNT(*) n FROM credit_wallet", one=True)["n"] == had      # no wallet made by the warm-up
        assert db.q("SELECT COUNT(*) n FROM credit_ledger", one=True)["n"] == led      # nothing charged or granted
