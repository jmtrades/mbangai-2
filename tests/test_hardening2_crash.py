"""hardening2 crash / stall proofing: stuck jobs are recovered, a locked db retries, a failing schedule is deferred (never a hot
loop), a hung chat turn never locks the chat, and the public proxy serves members from a healthy worker when theirs is down."""
import asyncio, sqlite3, time
import httpx
from operator_ai import db, jobs, public_proxy as pp

def test_stuck_running_job_goes_back_on_the_queue_or_fails_after_its_attempts():
    jobs.init()
    a = jobs.enqueue("h2_probe", {}, "h2-stuck-a"); b = jobs.enqueue("h2_probe", {}, "h2-stuck-b", max_attempts=1)
    old = time.time() - jobs.STALE_S - 5
    db.x("UPDATE jobs SET status='running', started=?, attempts=1 WHERE id IN (?,?)", (old, a, b))
    fresh = jobs.enqueue("h2_probe", {}, "h2-fresh"); db.x("UPDATE jobs SET status='running', started=?, attempts=1 WHERE id=?", (time.time(), fresh))
    jobs._last_reap[0] = 0; jobs._reap_stale()
    st = {r["id"]: r["status"] for r in db.q("SELECT id,status FROM jobs WHERE id IN (?,?,?)", (a, b, fresh))}
    assert st == {a: "queued", b: "failed", fresh: "running"}
    db.x("UPDATE jobs SET status='running', started=? WHERE id=?", (old, a)); jobs._reap_stale()   # rate limited: at most once a minute
    assert db.q("SELECT status FROM jobs WHERE id=?", (a,), one=True)["status"] == "running"

def test_locked_db_retries_outside_a_transaction_only():
    class C:
        in_transaction = False
        def __init__(self, fails): self.n, self.fails = 0, fails
        def execute(self, sql, args):
            self.n += 1
            if self.n <= self.fails: raise sqlite3.OperationalError("database is locked")
            return "ok"
    c = C(2); assert db._exec(c, "SELECT 1", ()) == "ok" and c.n == 3
    c = C(9)
    try: db._exec(c, "SELECT 1", ()); assert False
    except sqlite3.OperationalError: assert c.n == 4                  # bounded: gives up after 4 tries
    c = C(1); c.in_transaction = True
    try: db._exec(c, "SELECT 1", ()); assert False
    except sqlite3.OperationalError: assert c.n == 1                  # inside a transaction a retry could half-apply: no retry

def test_worker_survives_a_handler_that_raises(monkeypatch):
    jobs.init(); seen = []
    jobs.HANDLERS["h2_boom"] = lambda p: (_ for _ in ()).throw(RuntimeError("boom"))
    jobs.HANDLERS["h2_ok"] = lambda p: seen.append(1) or {"ok": 1}
    j1 = jobs.enqueue("h2_boom", {}, "h2-boom", max_attempts=1); j2 = jobs.enqueue("h2_ok", {}, "h2-ok")
    jobs.start(1)
    try:
        t = time.time() + 15
        while time.time() < t and db.q("SELECT status FROM jobs WHERE id=?", (j2,), one=True)["status"] != "done": time.sleep(0.1)
    finally: jobs.stop()
    assert db.q("SELECT status FROM jobs WHERE id=?", (j1,), one=True)["status"] == "failed"
    assert db.q("SELECT status FROM jobs WHERE id=?", (j2,), one=True)["status"] == "done" and seen

def _ok_app(tag):
    async def app(scope, receive, send):
        while True:
            m = await receive()
            if not m.get("more_body"): break
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": ('{"user": null, "w": "%s"}' % tag).encode()})
    return app

class _Dead(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request): raise httpx.ConnectError("refused")

def test_proxy_fails_over_from_a_dead_or_frozen_worker(monkeypatch):
    w0 = httpx.AsyncClient(transport=httpx.ASGITransport(app=_ok_app("w0")), base_url="http://w0")
    dead = httpx.AsyncClient(transport=_Dead(), base_url="http://w1")
    monkeypatch.setattr(pp, "client", w0); monkeypatch.setattr(pp, "_EXTRA", [dead])
    monkeypatch.setitem(pp._hc, "down", set()); monkeypatch.setitem(pp._hc, "fails", __import__("collections").defaultdict(int))
    tok = next(f"T.t{i}.x" for i in range(200) if pp.worker_index(f"T.t{i}.x", 2) == 1)
    assert pp._pick(tok)[0] == 1
    pp._hc["down"].add(1); assert pp._pick(tok)[0] == 0                 # frozen worker marked down by the health check -> next healthy one
    pp._hc["down"].clear()
    pp._hc["down"].update({0, 1}); assert pp._pick(tok)[0] == 1          # everything down: still try the member's own worker
    pp._hc["down"].clear()
    async def go():
        r = await pp._real_session(tok)                                 # dead sticky worker -> connect error -> retried on w0
        return r
    asyncio.run(go())
    assert 1 in pp._hc["down"]

def test_health_loop_marks_down_after_two_failures_and_back_up(monkeypatch):
    state = {"ok": False}
    async def h(scope, receive, send):
        await send({"type": "http.response.start", "status": 200 if state["ok"] else 503, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})
    c1 = httpx.AsyncClient(transport=httpx.ASGITransport(app=h), base_url="http://w1")
    monkeypatch.setattr(pp, "client", httpx.AsyncClient(transport=httpx.ASGITransport(app=_ok_app("w0")), base_url="http://w0"))
    monkeypatch.setattr(pp, "_EXTRA", [c1]); monkeypatch.setattr(pp, "HC_EVERY", 0.01)
    monkeypatch.setitem(pp._hc, "down", set()); monkeypatch.setitem(pp._hc, "fails", __import__("collections").defaultdict(int))
    async def go():
        t = asyncio.create_task(pp._hc_loop())
        for _ in range(200):
            await asyncio.sleep(0.01)
            if 1 in pp._hc["down"]: break
        down = 1 in pp._hc["down"] and 0 not in pp._hc["down"]
        state["ok"] = True
        for _ in range(200):
            await asyncio.sleep(0.01)
            if 1 not in pp._hc["down"]: break
        t.cancel(); return down, 1 not in pp._hc["down"]
    assert asyncio.run(go()) == (True, True)

def test_reply_from_a_dead_worker_is_released_at_once_not_after_15_min():
    import json, subprocess
    from operator_ai import agent
    p = subprocess.Popen(["sleep", "0"]); p.wait()                      # a pid that has exited
    dead = f"{p.pid}:{agent._pstart(p.pid) or '1'}"
    r = {"id": 987654, "role": "assistant", "text": "half", "created": time.time()}
    assert agent._orphan(dict(r), {"status": "running", "w": agent.WORKER_ID})["status"] == "running"   # our own live worker: untouched
    assert agent._orphan(dict(r), {"status": "running"})["status"] == "running"                         # no owner recorded: old 15 min rule
    assert agent._owner_gone({"w": dead}) and not agent._owner_gone({"w": agent.WORKER_ID})
    assert agent._owner_gone({"w": f"{__import__('os').getpid()}:999999999"})                            # pid reused by another process

def test_failing_schedule_is_deferred_not_retried_every_tick(monkeypatch, tmp_path):
    from operator_ai import agent_schedules as S
    store = {"u1": [{"id": "s1", "active": True, "next_run": 1.0, "runs": []}]}
    monkeypatch.setattr(S, "items", lambda u: store[u]); monkeypatch.setattr(S, "_save", lambda u, xs: store.__setitem__(u, xs))
    now = time.time(); S._defer("u1", "s1", now, secs=300)
    s = store["u1"][0]; assert s["next_run"] >= now + 299 and s["runs"][-1]["status"] == "error"
    store["u1"][0]["active"] = False; before = dict(store["u1"][0]); S._defer("u1", "s1", now)   # paused schedules stay paused
    assert store["u1"][0]["next_run"] == before["next_run"]

def test_hung_turn_is_unstuck_with_a_plain_note(monkeypatch):
    import json
    from operator_ai import agent
    db.init(); calls = {}
    monkeypatch.setattr(agent, "live", lambda mid: None)
    monkeypatch.setattr(agent.db, "q", lambda sql, a=(), one=False: {"text": "working", "meta": json.dumps({"status": "running"})})
    monkeypatch.setattr(agent.db, "x", lambda sql, a=(): calls.setdefault("x", a))
    agent._unstick(42)
    txt, meta, mid = calls["x"]; m = json.loads(meta)
    assert mid == 42 and m["status"] == "stopped" and m["interrupted"] and "Ask again" in txt


def test_reminders_do_not_wait_for_the_slow_workspace_sweep(monkeypatch):
    """At 300+ members exec_hub's per-workspace sweep took minutes; reminders ran only after it. Now the reminder loop skips the hub
    and the hub has its own loop."""
    from operator_ai import agent_schedules as S, exec_hub
    calls = []
    monkeypatch.setattr(exec_hub, "tick", lambda now=None: calls.append(now) or 0)
    S.tick(hub=False)
    assert calls == []
    S.hub_tick()
    assert calls                      # the hub still runs, on its own loop
    import inspect
    src = inspect.getsource(S.start)
    assert "hub=False" in src and "hub_tick" in src

class _DiesMidRequest(httpx.AsyncBaseTransport):
    def __init__(self): self.seen = []
    async def handle_async_request(self, request): self.seen.append(request.method); raise httpx.ReadError("worker killed mid-request")

def test_proxy_retries_a_read_on_a_healthy_worker_when_its_worker_dies_mid_request_but_not_a_write(monkeypatch):
    w0 = httpx.AsyncClient(transport=httpx.ASGITransport(app=_ok_app("w0")), base_url="http://w0")
    dying = _DiesMidRequest(); w1 = httpx.AsyncClient(transport=dying, base_url="http://w1")
    monkeypatch.setattr(pp, "client", w0); monkeypatch.setattr(pp, "_EXTRA", [w1])
    monkeypatch.setitem(pp._hc, "fails", __import__("collections").defaultdict(int))
    tok = next(f"T.t{i}.x" for i in range(200) if pp.worker_index(f"T.t{i}.x", 2) == 1)
    async def go(method):
        pp._hc["down"] = set()
        t = httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app, client=("127.0.0.1", 1)), base_url="http://pub")
        return await t.request(method, "/preview/", headers={"x-session": tok})
    g = asyncio.run(go("GET"))
    assert g.status_code == 200 and "GET" in dying.seen and 1 in pp._hc["down"]      # read: answered by the healthy worker
    async def signed_in(token): return {"username": "h2-demo"}
    monkeypatch.setattr(pp, "_real_session", signed_in)
    p = asyncio.run(go("POST"))
    assert p.status_code >= 500 and p.status_code != 200 and dying.seen.count("POST") <= 1   # write: never silently re-run elsewhere

def test_watchdog_waits_on_readyz_and_notices_a_crash_during_startup():
    from pathlib import Path
    w = (Path(__file__).resolve().parents[1] / "scripts" / "watchdog.sh").read_text()
    loop = next(l for l in w.splitlines() if "STARTUP_WAIT / 3" in l)
    assert "/readyz" in loop and 'pgrep -f "$PAT"' in loop and '/ready"' not in loop
    assert "seq 1 15" in w and "sleep 15; continue" in w                               # lingering socket after a kill: short wait, no 60s back-off
