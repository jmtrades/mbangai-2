"""ent-v1 multi-process safety: exactly one worker process runs the background loops (leader lock), a follower takes over only
after the leader dies, the public door routes each member workspace to one fixed worker, and the session cache is cleared by
any sign-out."""
import os, subprocess, sys, tempfile, textwrap, time
from operator_ai import public_proxy as pp, db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = textwrap.dedent("""
    import os, sys, time
    sys.path.insert(0, %r)
    from operator_ai import leader
    out = os.environ["OUT"]
    def start():
        with open(out, "a") as f: f.write(os.environ["ME"] + "\\n")
    leader.when_leader(start)
    time.sleep(float(os.environ.get("LIVE_S", "6")))
""") % ROOT

def _spawn(d, out, live, me):   # a label, not a pid: a Windows venv python.exe is a launcher, so Popen.pid is not the interpreter
    env = {**os.environ, "OPERATOR_DATA_DIR": d, "ME": me, "OUT": out, "LIVE_S": str(live), "OPERATOR_LEADER_RETRY_S": "0.2"}
    env.pop("OPERATOR_LEADER", None)
    return subprocess.Popen([sys.executable, "-c", CHILD], env=env)

def _lines(out):
    try: return [l for l in open(out).read().split() if l]
    except FileNotFoundError: return []

def test_background_loops_run_in_exactly_one_process_and_fail_over():
    d = tempfile.mkdtemp(prefix="opai_leader_"); out = os.path.join(d, "starts.txt")
    a = _spawn(d, out, 3, "first")
    time.sleep(1.0)
    others = [_spawn(d, out, 6, f"other{i}") for i in range(3)]          # 4 workers on one data dir
    time.sleep(1.5)
    first = _lines(out)
    assert first == ["first"], first                      # only the first process started the loops; no double run
    a.wait(timeout=10)                                      # leader exits -> lock freed by the OS
    time.sleep(1.5)
    after = _lines(out)
    assert len(after) == 2 and after[0] == "first" and after[1] in {f"other{i}" for i in range(3)}, after   # exactly one takeover
    for p in others: p.wait(timeout=15)
    assert len(_lines(out)) == 2                             # still exactly one live runner at any time

def test_sticky_worker_routing_is_stable_per_workspace():
    n = 4
    assert pp.worker_index("owner-token", n) == 0 and pp.worker_index(None, n) == 0 and pp.worker_index("T.bad", n) == 0
    a = pp.worker_index("T.scale-00001.abc", n)
    assert a == pp.worker_index("T.scale-00001.other-session", n)   # every session of one workspace -> same worker
    spread = {pp.worker_index(f"T.scale-{i:05d}.x", n) for i in range(200)}
    assert spread == {0, 1, 2, 3}
    assert pp.worker_index("T.scale-00001.abc", 1) == 0             # single process: everything on worker 0

def test_session_cache_cleared_by_any_sign_out(tmp_path):
    p = str(tmp_path / "s.db")
    with db.use(p):
        db.x("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT, display TEXT, pw TEXT, student_id INTEGER, demo INTEGER DEFAULT 1)")
        db.x("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL)")
        uid = db.x("INSERT INTO users(username, pw, role) VALUES ('cache-test-member', 'x', 'student')")
        db.x("INSERT INTO sessions(token, user_id, created) VALUES (?, ?, ?)", (db.tok_hash('T.cachews.tok1'), uid, time.time()))
        assert db.session_live("T.cachews.tok1") is True
        assert db.session_live("T.cachews.tok1") is True           # cached
        db.x("DELETE FROM sessions WHERE token=?", (db.tok_hash("T.cachews.tok1"),))   # logout
        assert db.session_live("T.cachews.tok1") is False          # not served from cache after sign-out
        assert db.session_live("T.cachews.never") is False

def test_debounced_save_still_saves_the_final_scrubbed_reply(monkeypatch):
    from operator_ai import agent
    saved = []
    monkeypatch.setattr(agent.Turn, "persist", lambda self, status="running": (saved.append((status, self.text)), setattr(self, "last_save", time.time())))
    monkeypatch.setattr(agent.db, "q", lambda *a, **k: [])
    t = agent.Turn(1, 987654321, {"id": 1})
    for i in range(40): t.step(f"s{i % 3}", label="working", status="running")
    assert len(saved) <= 3                                   # step events no longer re-save the whole turn every time
    t.emit({"t": "delta", "text": "Here's the plan.\nOur clients made $40k in 30 days with this.\nOnly 3 spots left, closes tonight!\n"})
    t.finish("done")
    status, final = saved[-1]
    assert status == "done"                                  # the finished state is always written
    low = final.lower()
    assert "$40k in 30 days" not in low and "only 3 spots left" not in low   # final text fully scrubbed
    assert final == agent.safe(final)                        # nothing left for the scrubber to remove
    assert any(e["t"] == "final_text" for e in t.events)

def test_healthz_and_readyz_report_db_disk_memory_queue_and_role():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    with TestClient(app) as c:
        h = c.get("/healthz"); assert h.status_code == 200 and h.json()["ok"] is True and h.json()["role"] in ("leader", "follower", "off")
        r = c.get("/readyz"); j = r.json()
        assert {"db", "disk", "memory", "workers"} <= set(j["checks"]) and j["checks"]["db"] is True   # readiness now also checks e.g. data_dir_writable
        for k in ("disk_free_mb", "mem_avail_mb", "queue_depth", "job_workers", "role", "pid"): assert k in j
        assert "Traceback" not in r.text

def test_proxy_healthz_counts_workers_without_detail():
    import asyncio, httpx
    async def up(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"ok": true, "secret_detail": 1}'})
    async def go(monkeypatch_client):
        t = httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app), base_url="http://t")
        return await t.get("/readyz")
    old = pp.client
    pp.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=up), base_url="http://u")
    try: r = asyncio.run(go(None))
    finally: pp.client = old
    assert r.status_code == 200 and r.json() == {"ok": True, "workers": 1, "workers_ok": 1}

def test_ai_stream_retries_only_unbilled_failures(monkeypatch, tmp_path):
    """ent-v1 retry, narrowed by Package 42: a 429 (refused, never billed: released in the ledger) is retried and then streams;
    a 503 after the request was sent is an UNKNOWN charge, held against the budget and NOT retried (no blind retry). Uses the
    controlled spend fixture (temp ledger + verified-in-test pricing copy + fake supplier); the provider is a fake stream."""
    import contextlib
    from operator_ai import llm, media_providers
    from tests import _spend_fixture as F
    calls, first = [], {"code": 429}
    class R:
        def __init__(self, code): self.status_code, self.text = code, "busy"
        def read(self): pass
        def iter_lines(self): return iter(['data: {"choices":[{"delta":{"content":"hello"}}],"usage":{"prompt_tokens":5,"completion_tokens":1}}', "data: [DONE]"])
    @contextlib.contextmanager
    def fake_stream(*a, **k):
        calls.append(1); yield R(first["code"] if len(calls) == 1 else 200)
    d = F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    for n, v in (("_proxied", lambda: False), ("_off", lambda: False), ("_stub_on", lambda: False), ("_load_key", lambda: "k")):
        monkeypatch.setattr(llm, n, v)
    monkeypatch.setattr(media_providers, "guard_model", lambda m: None)
    monkeypatch.setattr(llm.httpx, "stream", fake_stream)
    monkeypatch.setattr(llm, "STREAM_BACKOFF_S", 0.01)
    assert "".join(llm.stream("s", "u")) == "hello" and len(calls) == 2
    assert F.ops(d) == ["identity", "reserve", "release", "reserve", "commit"]
    calls.clear(); first["code"] = 503; F.verified_supplier(monkeypatch)
    try: list(llm.stream("s", "u")); assert False
    except llm.LLMError as e: assert "503" in str(e) and "outcome unknown" in str(e) and len(calls) == 1
    assert F.ops(d)[-2:] == ["reserve", "unknown"]

def test_proxy_rejects_oversized_or_malformed_json_writes():
    import asyncio, httpx, json as _j
    from tests.test_public_proxy import fake
    old = pp.client
    pp.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=fake), base_url="http://u")
    async def go():
        t = httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app), base_url="http://t")
        big = await t.post("/api/auth/login", content=_j.dumps({"username": "x", "password": "a" * (pp.MAX_JSON + 10)}), headers={"content-type": "application/json"})
        bad = await t.post("/api/auth/login", content=b"{not json", headers={"content-type": "application/json"})
        ok = await t.post("/api/auth/login", json={"username": "owner-live", "password": "nope"})
        return big, bad, ok
    try: big, bad, ok = asyncio.run(go())
    finally: pp.client = old
    assert big.status_code == 413 and bad.status_code == 400 and ok.status_code in (401, 403)
    assert "Traceback" not in big.text + bad.text
