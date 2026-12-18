"""hardening3: closes the last gaps. Executor-hub queue cards are owner-only; a per-workspace ad hold has its own message; a hung
chat step gives its run slot back with an honest note; a job reaped from a hung thread can never apply its result twice; a chat
send retried after a worker restart (same client message id) is never posted twice, and the proxy answers a dead worker with
clean 503 JSON; the watchdog catches a frozen worker in under 30s without restarting through a host pause."""
import asyncio, json, os, re, subprocess, threading, time, uuid
import httpx, pytest
from pathlib import Path
from operator_ai import db, jobs, public_proxy as pp
from operator_ai import spend_guard as SG

OWNER = {"role": "owner", "username": "boss"}
ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ 1. ex-* (outgoing / spend / account) cards are owner-only
def test_owner_only_kinds():
    for k in ("ex-email-send", "ex-google-ads-budget", "ex-stripe-refund", "ex-ghl-contact", "meta-budget", "ads-change", "calendar-invite"):
        assert SG.owner_only_kind(k), k
    for k in ("dm", "email", "content", "", None):
        assert not SG.owner_only_kind(k), k

def _client(role):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def test_coach_cannot_approve_an_executor_card_over_http():
    from operator_ai import seed; db.init(); seed.seed()
    coach = _client("coach")
    qid = db.enqueue(None, "executor", "ex-email-send", "email (practice)", "demo@example.test", "DEMO subject", "DEMO body", meta={"xid": "x-demo"}, demo=True)
    r = coach.post(f"/api/queue/{qid}/decide", json={"decision": "approved"})
    assert r.status_code == 403 and "owner" in r.json()["detail"].lower(), r.text

@pytest.mark.real_guard
def test_ex_card_needs_the_owners_own_tap_in_db_decide():
    db.init()
    qid = db.enqueue(None, "executor", "ex-email-send", "email (practice)", "demo@example.test", "DEMO", "DEMO body", meta={"xid": "x-none"}, demo=True)
    with pytest.raises(PermissionError): db.decide(qid, "approved", "boss")                          # code / agent: no person's tap
    with SG.human_tap({"username": "c", "role": "coach"}, "queue", f"queue:{qid}"):
        with pytest.raises(PermissionError): db.decide(qid, "approved", "c")                          # a person, but not the owner
    with SG.human_tap(OWNER, "queue", f"queue:{qid + 999}"):
        with pytest.raises(PermissionError): db.decide(qid, "approved", "boss")                       # a tap on another card
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "pending"
    assert db.decide(qid, "rejected", "c")["status"] == "rejected"                                    # turning it down is always fine

def test_both_decide_routes_check_owner_only_kind():
    for f in ("operator_ai/app.py", "operator_ai/tenant_app.py"):
        s = (ROOT / f).read_text()
        assert "_SG.owner_only_kind(item[\"kind\"]) and u[\"role\"] != \"owner\"" in s, f

# ------------------------------------------------------------------ 2. per-workspace hold has its own message
@pytest.fixture
def clean_cfg():
    from operator_ai import config
    p = os.path.join(config.DATA_DIR, "ad_safety.json")
    def rm():
        try: os.remove(p)
        except OSError: pass
    rm(); SG._CFG.update(mt=None, v=None); yield; rm(); SG._CFG.update(mt=None, v=None)

def test_member_hold_message_is_not_the_platform_one(clean_cfg):
    from operator_ai import tenancy
    t = f"h3{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "DEMO Hold Co", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        SG.set_config("owner", tenant=t, tenant_frozen=True)
        with pytest.raises(SG.Blocked) as e: SG.register("meta", "h3-1", "launch", {"x": 1}, risk="spend", amount_after=5, delta=5, by="t")
        assert e.value.kind == "frozen" and "your workspace" in str(e.value) and "across" not in str(e.value)
        SG.set_config("owner", tenant=t, tenant_frozen=False); SG.set_config("owner", frozen_all=True)
        with pytest.raises(SG.Blocked) as e2: SG.register("meta", "h3-2", "launch", {"x": 2}, risk="spend", amount_after=5, delta=5, by="t")
        assert e2.value.kind == "frozen" and str(e2.value) == SG._m("frozen") and str(e2.value) != SG._m("frozen_member")
        SG.set_config("owner", frozen_all=False)

# ------------------------------------------------------------------ 3. a hung step gives its slot back, honestly
class _FakeTurn:
    def __init__(self): self._lock = threading.Lock(); self.text = "Working on it"; self.events = []; self.t0 = time.time() - 1000; self.last_ev = time.time() - 1000; self.done = False; self.persisted = None
    def persist(self, st): self.persisted = st
    def wake(self): pass

def test_silent_turn_is_stopped_and_its_slot_released(monkeypatch):
    from operator_ai import agent
    ft = _FakeTurn(); monkeypatch.setattr(agent, "live", lambda mid: ft if mid == 4242 else None)
    free0 = agent._RUN_SEM._value
    assert agent._RUN_SEM.acquire(blocking=False)
    with agent._RUN_WSL: agent._RUN_WS["h3ws"] = agent._RUN_WS.get("h3ws", 0) + 1
    lease = agent._Lease(4242, "h3ws"); lease.got_sem()
    with agent._LEASE_L: agent._LEASES[4242] = lease
    try:
        assert agent._stall_sweep() == 1
        assert agent._RUN_SEM._value == free0 and "h3ws" not in agent._RUN_WS                   # slot and workspace share are back
        assert ft.done and ft.persisted == "stopped" and "stopped responding" in ft.text and "nothing was sent or spent" in ft.text
        assert ft.events[-1]["t"] == "stopped" and ft.events[-1]["stalled"]
        assert not lease.release() and agent._RUN_SEM._value == free0                           # released exactly once
        assert agent._stall_sweep() == 0
    finally:
        with agent._LEASE_L: agent._LEASES.pop(4242, None)

def test_busy_or_declared_quiet_turn_is_left_alone(monkeypatch):
    from operator_ai import agent
    ft = _FakeTurn(); ft.last_ev = time.time(); monkeypatch.setattr(agent, "live", lambda mid: ft)
    lease = agent._Lease(4343, "h3b")
    with agent._LEASE_L: agent._LEASES[4343] = lease
    try:
        assert agent._stall_sweep() == 0
        ft.last_ev = time.time() - 10_000; ft.quiet_until = time.time() + 60
        assert agent._stall_sweep() == 0 and not ft.done
    finally:
        with agent._LEASE_L: agent._LEASES.pop(4343, None)
    assert agent.STALL_S <= 300 and agent.STALL_S < agent.TURN_MAX_S

# ------------------------------------------------------------------ 5. a reaped job never runs (or lands) twice
def test_reaped_jobs_late_result_is_dropped_and_effects_run_once():
    """Same test-isolation race as the start-recovery test below: a leftover worker can claim the requeued job first. Assertions unchanged."""
    was = jobs.alive()
    if was: jobs.stop()
    try: _reaped_case()
    finally:
        if was: jobs.start(was)

def _reaped_case():
    jobs.init(); seen = []
    gate = threading.Event(); go = threading.Event()
    def slow(p):
        gate.set(); go.wait(10)
        if jobs.effect_once(f"h3-send:{p['n']}"): seen.append("first-run")
        return {"by": "old run"}
    jobs.HANDLERS["h3_slow"] = slow
    jid = jobs.enqueue("h3_slow", {"n": 1}, f"h3-slow-{uuid.uuid4().hex[:6]}", max_attempts=3)
    j = jobs._claim("w-old"); assert j and j["id"] == jid and j["claim"]
    def run():
        tok = jobs._CUR.set({"id": j["id"], "claim": j["claim"]})
        try:
            res = jobs.HANDLERS[j["kind"]](json.loads(j["payload"]))
            run.n = jobs._write("UPDATE jobs SET status='done', result=?, finished=?, claim=NULL WHERE id=? AND claim=?", (json.dumps(res), time.time(), j["id"], j["claim"]))
        finally: jobs._CUR.reset(tok)
    th = threading.Thread(target=run); th.start(); gate.wait(5)
    assert jobs._recover(time.time(), stale_before=time.time() + 1) == 1                        # hung thread reaped
    r = db.q("SELECT status, claim FROM jobs WHERE id=?", (jid,), one=True); assert r["status"] == "queued" and r["claim"] is None
    j2 = jobs._claim("w-new"); assert j2["id"] == jid
    tok = jobs._CUR.set({"id": j2["id"], "claim": j2["claim"]})
    try:
        assert jobs.effect_once("h3-send:1") and jobs.still_mine()
        seen.append("new-run")
        assert jobs._write("UPDATE jobs SET status='done', result=?, finished=?, claim=NULL WHERE id=? AND claim=?", ('{"by":"new run"}', time.time(), jid, j2["claim"])) == 1
    finally: jobs._CUR.reset(tok)
    go.set(); th.join(10)
    assert run.n == 0 and seen == ["new-run"]                                                  # old thread: effect skipped, result dropped
    assert json.loads(db.q("SELECT result FROM jobs WHERE id=?", (jid,), one=True)["result"]) == {"by": "new run"}

def test_start_recovery_leaves_a_live_processes_claim_alone():
    """Job workers started by an earlier test's app would claim the requeued job before the assertion (a test-isolation
    race, seen in a full-file run): pause them for this test and restore them after. The assertion is unchanged."""
    was = jobs.alive()
    if was: jobs.stop()
    try: _recovery_case()
    finally:
        if was: jobs.start(was)

def _recovery_case():
    jobs.init()
    a = jobs.enqueue("h3_x", {}, f"h3-live-{uuid.uuid4().hex[:6]}"); b = jobs.enqueue("h3_x", {}, f"h3-dead-{uuid.uuid4().hex[:6]}")
    p = subprocess.Popen(["sleep", "0"]); p.wait()
    db.x("UPDATE jobs SET status='running', started=?, attempts=1, claim=? WHERE id=?", (time.time(), f"{jobs.PROC}:w0:aa", a))
    # the dead worker's recorded start token can never match a live process: reading _pstart(p.pid) after it exited could
    # pick up a NEW process that already reused the pid (fast on Windows under load) and make the dead claim look alive
    db.x("UPDATE jobs SET status='running', started=?, attempts=1, claim=? WHERE id=?", (time.time(), f"{p.pid}:exited-before-claim:w0:bb", b))
    jobs._recover(time.time())
    st = {r["id"]: r["status"] for r in db.q("SELECT id,status FROM jobs WHERE id IN (?,?)", (a, b))}
    assert st == {a: "running", b: "queued"}
    db.x("UPDATE jobs SET status='done', claim=NULL WHERE id IN (?,?)", (a, b))

# ------------------------------------------------------------------ 6. a retried chat send is never posted twice
def test_same_client_id_is_one_send(monkeypatch):
    from tests.test_parity_v3 import client, _no_ai
    _no_ai(monkeypatch); c = client("owner")
    cid = "h3" + uuid.uuid4().hex[:20]
    r1 = c.post("/api/mbang/agent/threads", json={"text": "DEMO hello", "client_id": cid}); assert r1.status_code == 200, r1.text
    r2 = c.post("/api/mbang/agent/threads", json={"text": "DEMO hello", "client_id": cid}); assert r2.status_code == 200, r2.text
    assert r2.json()["replayed"] and r2.json()["id"] == r1.json()["id"] and r2.json()["message_id"] == r1.json()["message_id"]
    tid = r1.json()["id"]
    for _ in range(200):
        m = c.get(f"/api/mbang/agent/threads/{tid}/messages/{r1.json()['message_id']}").json()
        if (m.get("meta") or {}).get("status") != "running": break
        time.sleep(0.05)
    cid2 = "h3" + uuid.uuid4().hex[:20]
    a = c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": "DEMO again", "client_id": cid2}); assert a.status_code == 200, a.text
    b = c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": "DEMO again", "client_id": cid2}); assert b.status_code == 200, b.text
    assert b.json()["replayed"] and b.json()["message_id"] == a.json()["message_id"]
    users = [x for x in db_messages(c, tid) if x["role"] == "user"]
    assert [x["text"] for x in users].count("DEMO again") == 1 and [x["text"] for x in users].count("DEMO hello") == 1
    assert c.post("/api/mbang/agent/threads", json={"text": "DEMO bad", "client_id": "x"}).status_code == 200   # malformed id: ignored, plain send

def db_messages(c, tid):
    j = c.get(f"/api/mbang/agent/threads/{tid}").json()
    return j.get("messages") or j.get("items") or []

def test_retry_after_the_worker_died_reruns_the_reply_without_a_second_message(monkeypatch):
    from operator_ai import agent
    db.init(); agent.threads.init() if hasattr(agent, "threads") else None
    u = {"username": "h3-cid", "role": "owner"}
    tid = agent.new_thread(u); cid = "h3dead" + uuid.uuid4().hex[:10]
    assert agent.cid_claim(u, cid, tid) and not agent.cid_claim(u, cid, tid)
    now = time.time()
    db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid, "user", "DEMO q", "{}", now))
    p = subprocess.Popen(["sleep", "0"]); p.wait()
    dead = f"{p.pid}:never-matches-a-live-process"   # reading the start token after exit could pick up a live process that reused the pid
    aid = db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid, "assistant", "", json.dumps({"status": "running", "w": dead}), now))
    # a finished turn from an earlier chat is still on this worker's live bus under the same message id (ids restart per database; the bus
    # keeps finished turns for BUS_KEEP_S). It is not this reply: the dead worker's stamp decides (full-suite failure on b789e869).
    old = agent.Turn(tid, aid, u); old.done = True; old.done_at = time.time()
    monkeypatch.setattr(agent, "_BUS", {old.bk: old})
    assert agent.live(aid) is old
    got = agent.cid_resume(u, cid)
    assert got == (tid, None, True) and not db.q("SELECT 1 FROM messages WHERE id=?", (aid,), one=True)   # dead empty reply removed; rerun, no 2nd message
    aid2 = db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid, "assistant", "Done.", json.dumps({"status": "done"}), now + 1))
    assert agent.cid_resume(u, cid) == (tid, aid2, False)

# ------------------------------------------------------------------ 6. proxy: clean 503 JSON; a chat send with a client id is retried
class _DiesMidRequest(httpx.AsyncBaseTransport):
    def __init__(self): self.seen = []
    async def handle_async_request(self, request): self.seen.append((request.method, request.url.path)); raise httpx.ReadError("worker killed mid-request")

def _echo_app(seen):
    async def app(scope, receive, send):
        body = b""
        while True:
            m = await receive(); body += m.get("body", b"")
            if not m.get("more_body"): break
        seen.append((scope["method"], scope["path"]))
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"id": 7, "message_id": 9}'})
    return app

def _proxy(monkeypatch, healthy=True):
    seen = []
    w0 = httpx.AsyncClient(transport=httpx.ASGITransport(app=_echo_app(seen)) if healthy else _DiesMidRequest(), base_url="http://w0")
    dying = _DiesMidRequest(); w1 = httpx.AsyncClient(transport=dying, base_url="http://w1")
    monkeypatch.setattr(pp, "client", w0); monkeypatch.setattr(pp, "_EXTRA", [w1])
    monkeypatch.setitem(pp._hc, "fails", __import__("collections").defaultdict(int))
    async def signed_in(token): return {"username": "h3-demo"}
    monkeypatch.setattr(pp, "_real_session", signed_in)
    tok = next(f"T.t{i}.x" for i in range(200) if pp.worker_index(f"T.t{i}.x", 2) == 1)
    async def go(path, body):
        pp._hc["down"] = set()
        t = httpx.AsyncClient(transport=httpx.ASGITransport(app=pp.app, client=("127.0.0.1", 1)), base_url="http://pub")
        return await t.post(path, content=json.dumps(body), headers={"x-session": tok, "content-type": "application/json"})
    return go, seen, dying

def test_proxy_resends_a_chat_send_with_a_client_id_on_a_healthy_worker(monkeypatch):
    go, seen, dying = _proxy(monkeypatch)
    r = asyncio.run(go("/api/mbang/agent/threads/5/messages", {"text": "hi", "client_id": "abcd1234efgh"}))
    assert r.status_code == 200 and ("POST", "/api/mbang/agent/threads/5/messages") in seen and len(dying.seen) == 1

def test_proxy_other_writes_get_a_clean_503_and_are_not_resent(monkeypatch):
    go, seen, dying = _proxy(monkeypatch)
    for path, body in (("/api/mbang/agent/threads/5/messages", {"text": "hi"}), ("/api/queue/3/decide", {"decision": "approved", "client_id": "abcd1234efgh"})):
        dying.seen.clear(); seen.clear()
        r = asyncio.run(go(path, body))
        assert r.status_code == 503 and r.headers["content-type"].startswith("application/json") and seen == []
        j = r.json(); assert j["retry"] is False and j["code"] == "restarting" and "may not have gone through" in j["detail"]

def test_proxy_chat_send_when_every_worker_dies_says_retry(monkeypatch):
    go, seen, dying = _proxy(monkeypatch, healthy=False)
    r = asyncio.run(go("/api/mbang/agent/threads", {"text": "hi", "client_id": "abcd1234efgh"}))
    assert r.status_code == 503 and r.json()["retry"] is True and r.headers.get("retry-after") == "2"

def test_ui_sends_a_client_id_and_retries_only_restart_errors():
    api = (ROOT / "web/src/lib/api.ts").read_text(); ag = (ROOT / "web/src/views/Agent.tsx").read_text()
    assert "export async function sendOnce" in api and "st === 503" in api and "i >= 3" in api
    assert 'retryKey.current?.request === request ? retryKey.current.id : newClientId()' in ag
    assert ag.count("sendOnce<") == 2 and ag.count(", body, retryNotice)") == 2
    assert "attachments, client_id," in ag and "retryKey.current = null" in ag
    assert "We lost the connection. Your draft is safe." in ag
    assert 'language.t("Dismiss notice")' in ag and 'setDraft(current => current || t)' in ag

# ------------------------------------------------------------------ 4. watchdog: frozen < 30s, no restart through a host pause
def test_watchdog_frozen_detection_budget_and_pause_hold():
    w = (ROOT / "scripts" / "watchdog.sh").read_text()
    subprocess.run(["bash", "-n", str(ROOT / "scripts" / "watchdog.sh")], check=True)
    num = lambda n: int(re.search(r'\b' + n + r'="\$\{\w+:-(\d+)\}"', w).group(1))
    interval, fast = num("INTERVAL"), num("FAST_TIMEOUT")
    assert interval + fast + 3 + fast < 30                                                      # worst case: miss, 3s, miss -> restart
    assert "frozen_check" in w and "need_clean_until" in w and "JUMP_HOLD" in w
    assert "seq 1 15" in w and "sleep 15; continue" in w                                         # hardening2 behaviour kept
