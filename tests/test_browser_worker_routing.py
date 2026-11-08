"""Several web processes: a /api/browser request for a session another live process holds reaches that process, or gets an honest 503.
The "other process" is a stand-in HTTP server on loopback; no browser runs and nothing leaves this machine."""
import http.server, json, threading, time
import pytest
from fastapi.testclient import TestClient
from operator_ai import auth, db, tenancy
from operator_ai.agentpc import browser_session as bsn
from operator_ai import api_browser as AB


class _Owner(http.server.BaseHTTPRequestHandler):
    seen = []
    def _go(self):
        n = int(self.headers.get("content-length") or 0)
        _Owner.seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": self.rfile.read(n) if n else b""})
        out = json.dumps({"from": "owner"}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    do_GET = do_POST = _go
    def log_message(self, *a): pass


@pytest.fixture()
def owner():
    _Owner.seen = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Owner)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown(); srv.server_close()


@pytest.fixture()
def ctx(monkeypatch):
    from operator_ai.app import app
    u = {"username": "demo-alice", "role": "owner", "id": 1, "demo": 0}
    monkeypatch.setattr(auth, "current", lambda request: u)
    monkeypatch.setattr(AB.sb, "who", lambda: "demo-tenant")
    monkeypatch.setattr(AB.va, "origin_check", lambda r: (True, "ok"))
    db.init(); bsn._db_ensure()
    yield TestClient(app, raise_server_exceptions=True)
    db.x("DELETE FROM browser_sessions WHERE tenant='demo-tenant'")


def _row(sid, worker_url, *, boot="other-process", beat=None, state="running"):
    db.x("INSERT OR REPLACE INTO browser_sessions(id,tenant,username,state,created,updated,boot,heartbeat,runtime,worker_url) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (sid, "demo-tenant", "demo-alice", state, time.time(), time.time(), boot, beat if beat is not None else time.time(), "browser", worker_url))


def test_a_session_held_elsewhere_is_forwarded_with_the_members_own_request(ctx, owner):
    _row("s-1", owner)
    r = ctx.post("/api/browser/sessions/s-1/heartbeat?x=1", json={"lease": "L"}, headers={"X-Browser-Lease": "L", "Cookie": "sid=DEMO"})
    assert r.status_code == 200 and r.json() == {"from": "owner"}
    got = _Owner.seen[-1]
    assert got["method"] == "POST" and got["path"] == "/api/browser/sessions/s-1/heartbeat?x=1" and json.loads(got["body"]) == {"lease": "L"}
    assert got["headers"]["x-browser-lease"] == "L" and "sid=DEMO" in got["headers"]["cookie"] and got["headers"][AB.FORWARD_HEADER] == AB._forward_mark()


def test_reload_and_new_session_go_to_the_owner_not_a_second_browser(ctx, owner):
    _row("s-2", owner)
    assert ctx.get("/api/browser/session").json() == {"from": "owner"}
    assert ctx.post("/api/browser/sessions", json={"url": "https://example.test/"}).json() == {"from": "owner"}
    assert [x["method"] for x in _Owner.seen] == ["GET", "POST"]
    with bsn.MANAGER._lock: assert not [s for s in bsn.MANAGER._s.values() if s.tenant == "demo-tenant"]


def test_unreachable_or_unset_owner_is_a_503_and_the_session_is_left_alone(ctx):
    for url in (None, "http://127.0.0.1:9", "https://public.example.com"):   # no address / nothing listening / never a public host
        _row("s-3", url)
        r = ctx.post("/api/browser/sessions/s-3/heartbeat", json={})
        assert r.status_code == 503 and r.headers["X-Browser-Error"] == "worker_elsewhere" and r.headers["Retry-After"] == "3"
        assert db.q("SELECT state FROM browser_sessions WHERE id='s-3'", one=True)["state"] == "running"


def test_the_mark_stops_a_forwarding_loop_and_cannot_be_guessed(ctx, owner):
    _row("s-4", owner)
    r = ctx.get("/api/browser/sessions/s-4", headers={AB.FORWARD_HEADER: AB._forward_mark()})
    assert r.status_code != 503 and not _Owner.seen and r.json() != {"from": "owner"}   # answered here, not sent on again
    assert ctx.get("/api/browser/sessions/s-4", headers={AB.FORWARD_HEADER: "guess"}).json() == {"from": "owner"}


def test_stale_ended_own_and_other_members_records_are_not_forwarded(ctx, owner):
    m = bsn.MANAGER
    _row("old", owner, beat=time.time() - bsn.ORPHAN_S - 5)
    assert m.owner_elsewhere("demo-tenant", "demo-alice", "old") is None   # that process is gone: reconcile_restart reports it honestly
    _row("done", owner, state="completed")
    assert m.owner_elsewhere("demo-tenant", "demo-alice", "done") is None
    _row("mine", owner, boot=bsn.BOOT)
    assert m.owner_elsewhere("demo-tenant", "demo-alice", "mine") is None
    _row("theirs", owner)
    assert m.owner_elsewhere("demo-tenant", "demo-bob", "theirs") is None and m.owner_elsewhere("other-tenant", "demo-alice", "theirs") is None


def test_a_live_process_never_orphans_anothers_session(ctx, owner):
    _row("s-5", owner)
    bsn.MANAGER.reconcile_restart("demo-tenant", "demo-alice")
    assert db.q("SELECT state FROM browser_sessions WHERE id='s-5'", one=True)["state"] == "running"
