"""Check the request path on isolated, fictional chat databases."""
import sqlite3

import pytest

from operator_ai import db, threads


def test_prepared_history_and_consent_reads_issue_no_ddl(tmp_path, monkeypatch):
    with db.use(tmp_path / "DEMO.sqlite"):
        threads.init()
        tid = db.x("INSERT INTO threads(username, title) VALUES('DEMO', 'Appointment')")
        threads.set_pending_consent(tid, "https://example.invalid/consent")
        writes = []
        reads = []
        q = db.q
        x = db.x

        def read(sql, *args, **kw):
            reads.append(sql)
            return q(sql, *args, **kw)

        def write(sql, *args, **kw):
            writes.append(sql)
            return x(sql, *args, **kw)

        monkeypatch.setattr(db, "q", read)
        monkeypatch.setattr(db, "x", write)
        threads.init()
        assert len(reads) == 1
        assert threads.pending_consent(tid) == "https://example.invalid/consent"
        assert not writes


def test_chat_setup_rechecks_same_path_after_partial_restore(tmp_path):
    with db.use(tmp_path / "DEMO.sqlite"):
        threads.init()
        db.x("INSERT INTO threads(id,username,title) VALUES(7,'DEMO','Retained')")
        db.x("DROP INDEX message_thread_order")
        db.x("DROP TABLE uploads")
        threads.init()
        assert db.q("SELECT * FROM uploads") == []
        assert "message_thread_order" in {r["name"] for r in db.q("PRAGMA index_list(messages)")}
        assert db.q("SELECT title FROM threads WHERE id=7", one=True)["title"] == "Retained"
        # A restored database can have all the indexes without the recording consent columns.
        for name in ("pending_url", "awaiting_consent", "test"):
            db.x(f"ALTER TABLE threads DROP COLUMN {name}")
            threads.init()
            assert name in {r["name"] for r in db.q("PRAGMA table_info(threads)")}
        assert threads.pending_consent(7) is None
        assert db.q("SELECT title FROM threads WHERE id=7", one=True)["title"] == "Retained"


def test_chat_setup_handles_a_legacy_partial_schema(tmp_path):
    path = tmp_path / "DEMO-legacy.sqlite"
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE threads (id INTEGER PRIMARY KEY, title TEXT)")
        con.execute("INSERT INTO threads VALUES(1,'DEMO')")
    con.close()
    with db.use(path):
        threads.init()
        threads.init()
        assert db.q("SELECT title FROM threads", one=True)["title"] == "DEMO"
        assert not db.q("PRAGMA index_list(threads)")
        assert threads.pending_consent(1) is None


def test_internal_connector_keys_do_not_scan_every_saved_contact(monkeypatch):
    import asyncio
    import json
    from types import SimpleNamespace
    from starlette.responses import StreamingResponse
    from operator_ai import app, member_surface as surface, tenancy

    def forbidden():
        raise AssertionError("a connector capability must not fetch saved contact and profile text")

    monkeypatch.setattr(surface, "own_values", forbidden)
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    monkeypatch.setattr(surface, "_member", lambda: True)
    payload = {"features": ["assistant", "crm_ghl", "ghl_full", "highlights"], "user": {"display": "DEMO"}}

    async def respond(req):
        return StreamingResponse(iter([json.dumps(payload).encode()]), media_type="application/json")

    req = SimpleNamespace(url=SimpleNamespace(path="/api/me"))
    response = asyncio.run(surface.middleware(req, respond))
    assert json.loads(app._member_body(response.body)) == payload


def test_real_crm_copy_still_protected_and_sanitised(monkeypatch):
    import json
    from operator_ai import app, member_surface as surface, tenancy
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    protected = "DEMO GHL Company"
    monkeypatch.setattr(surface, "own_values", lambda: {protected})
    raw = json.dumps({"features": ["crm_ghl"], "name": protected, "message": "Connect GHL now."})
    assert surface.TRIGGER.search(raw)
    body = surface._body(raw.encode(), raw, "application/json", True)
    out = json.loads(app._member_body(body))
    assert out["features"] == ["crm_ghl"]
    assert out["name"] == protected
    assert "GHL" not in out["message"] and "CRM" in out["message"]


def test_bootstrap_and_probe_routes_keep_dependencies_before_feature_routers():
    from operator_ai import app as api, workspace_limits
    from fastapi.routing import APIRoute

    expected = {
        "/api/me": (api.me, {"GET"}),
        "/health": (api.health, {"GET", "HEAD"}),
        "/healthz": (api.healthz, {"GET", "HEAD"}),
        "/ready": (api.ready_route, {"GET", "HEAD"}),
    }
    seen = set()
    for index, route in enumerate(api.app.routes):
        path = getattr(route, "path", None)
        if path not in expected:
            continue
        assert index < 16
        assert path not in seen
        seen.add(path)
        endpoint, methods = expected[path]
        assert isinstance(route, APIRoute)
        assert route.endpoint is endpoint
        assert route.methods == methods
        assert any(dep.call is workspace_limits.guard for dep in route.dependant.dependencies)
    assert seen == set(expected)


@pytest.mark.parametrize(("src", "target"), [
    ("/api/assistant", "/api/mbang"),
    ("/api/assistant/agent/threads", "/api/mbang/agent/threads"),
    ("/api/goals/1", "/api/mbang/goals/1"),
    ("/api/goals", "/api/mbang/goals"),
    ("/api/assistant-more", "/api/assistant-more"),
    ("/api//me", "/api/me"),
])
def test_alias_and_latency_forward_headers_stream_and_disconnect(monkeypatch, src, target):
    import asyncio
    from operator_ai import app, metrics

    calls = []
    monkeypatch.setattr(metrics, "record", lambda status, ms: calls.append((status, ms)))

    async def check():
        sent = []
        headers = [(b"x-demo-test", b"one"), (b"x-demo-test", b"two")]
        data = [
            {"type": "http.response.start", "status": 200, "headers": headers},
            {"type": "http.response.body", "body": b"one", "more_body": True},
            {"type": "http.response.body", "body": b"two"},
        ]

        async def inner(scope, receive, send):
            assert scope["path"] == target
            assert scope["raw_path"] == target.encode()
            assert scope["query_string"] == b"anything=1"
            assert not calls
            await send(data[0])
            assert len(calls) == 1 and calls[0][0] == 200 and calls[0][1] >= 0
            assert sent == data[:1]
            await send(data[1])
            assert sent == data[:2]
            await send(data[2])
            assert (await receive())["type"] == "http.disconnect"

        async def capture(message):
            sent.append(message)

        async def receive():
            return {"type": "http.disconnect"}

        stack = app._AssistAlias(app._FirstResponseMetrics(inner))
        await stack({"type": "http", "path": src, "raw_path": src.encode(), "query_string": b"anything=1"},
                    receive, capture)
        assert sent == data
        assert len(calls) == 1

    asyncio.run(check())


def test_timing_does_not_change_failures_or_non_http_requests(monkeypatch):
    import asyncio
    from operator_ai import app, metrics

    counts = []
    monkeypatch.setattr(metrics, "record", lambda status, ms: counts.append(status))

    async def inner(scope, receive, send):
        if scope["type"] != "http":
            assert scope["path"] == "/api/assistant"
            return "untouched"
        raise ValueError("DEMO sentinel")

    stack = app._AssistAlias(app._FirstResponseMetrics(inner))
    for kind in ("lifespan", "websocket"):
        assert asyncio.run(stack({"type": kind, "path": "/api/assistant"}, None, None)) == "untouched"
    with pytest.raises(ValueError, match="sentinel"):
        asyncio.run(stack({"type": "http", "path": "/static/asset"}, None, None))
    assert counts == []
    with pytest.raises(ValueError, match="sentinel"):
        asyncio.run(stack({"type": "http", "path": "/api/me"}, None, None))
    assert counts == [500]
