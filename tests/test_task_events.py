"""Addendum section 10: durable typed progress for chat (operator_ai/task_events.py), its routes (api_browser.py /api/progress/*),
emission from goal runs (operator_ai/goals.py) and the chat client's merge/dedupe model (web/src/components/taskProgressModel.ts,
executed here through the repo's own TypeScript compiler under Node).

Two tenants, two members in one tenant, two different business contexts (a fitness-coach clients goal and a webinar research goal).
Network is mocked; nothing is sent."""
import json, os, shutil, subprocess, time
from pathlib import Path
import pytest
from operator_ai import auth, db, task_events as te
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ ordering, dedupe, isolation
def test_seq_is_monotonic_per_member_and_isolated_by_tenant_and_member():
    seen = {}
    for t, m in (("acme-t", "ana"), ("acme-t", "ben"), ("beta-t", "ana")):
        seen[(t, m)] = [te.emit("milestone", task_id=f"task-{m}", member=m, tenant=t, summary=f"Opened page {i}")["seq"] for i in range(3)]
    for k, xs in seen.items(): assert xs == sorted(xs) and len(set(xs)) == 3, k
    a = te.events("acme-t", "ana"); b = te.events("acme-t", "ben"); c = te.events("beta-t", "ana")
    assert {e["member"] for e in a} == {"ana"} and {e["tenant"] for e in a} == {"acme-t"}
    assert not ({e["dedupe"] for e in a} & {e["dedupe"] for e in b}) and not ({e["dedupe"] for e in a} & {e["dedupe"] for e in c})
    assert te.events("acme-t", "ana", after=a[-1]["seq"]) == []


def test_duplicate_delivery_is_one_event():
    e1 = te.emit("milestone", task_id="dup-task", member="dupe-user", tenant="t1", summary="Opened the form", dedupe="k1")
    e2 = te.emit("milestone", task_id="dup-task", member="dupe-user", tenant="t1", summary="Opened the form", dedupe="k1")
    assert e1["duplicate"] is False and e2["duplicate"] is True and e1["seq"] == e2["seq"]
    assert len(te.events("t1", "dupe-user", task_id="dup-task")) == 1


def test_out_of_order_events_never_move_state_backwards():
    te.emit("milestone", task_id="ooo", member="ooo-user", tenant="t1", summary="Step 5 running", source_seq=5)
    te.emit("blocker", task_id="ooo", member="ooo-user", tenant="t1", summary="Old pause notice", source_seq=3)   # arrives late
    p = te.tasks("t1", "ooo-user")[0]
    assert p["phase"] == "executing" and p["last_summary"] == "Step 5 running"
    assert [e["summary"] for e in te.events("t1", "ooo-user")] == ["Step 5 running", "Old pause notice"]   # history keeps both, in arrival order


def test_final_state_is_sticky_and_late_effects_still_count():
    k = dict(task_id="fin", member="fin-user", tenant="t1")
    te.emit("action_started", summary="Submitting the order form", action_id="a1", **k)
    te.emit("canceled", summary="Cancelled by you.", **k)
    te.emit("milestone", summary="Submitted: order form (not confirmed)", action_id="a1", effect="submitted", **k)   # the step returned after the cancel
    te.emit("heartbeat", summary="", **k)
    p = te.tasks("t1", "fin-user")[0]
    assert p["final"] and p["final_kind"] == "canceled" and p["display"]["label"] == "Cancelled"
    assert p["effects"]["a1"]["effect"] == "submitted"
    assert "Submitted but not confirmed" in p["display"]["effects_note"] and "order form" in p["display"]["effects_note"]


def test_cancel_with_nothing_submitted_says_so():
    k = dict(task_id="c0", member="c0-user", tenant="t1")
    te.emit("approval_requested", summary="Waiting for your go-ahead before: Pay invoice", **k)
    te.emit("canceled", summary="Cancelled by you.", **k)
    assert te.tasks("t1", "c0-user")[0]["display"]["effects_note"] == "Nothing had been submitted."


# ------------------------------------------------------------------ evidence rule + safe text
@pytest.mark.parametrize("text", ["Email sent to the list", "Post published", "Call booked for Tuesday", "Task finished", "Video watched", "All done"])
def test_completion_words_need_verified_evidence(text):
    with pytest.raises(te.TaskEventError): te.emit("milestone", task_id="ev", member="ev-user", tenant="t1", summary=text)
    with pytest.raises(te.TaskEventError): te.emit("outcome_verified", task_id="ev", member="ev-user", tenant="t1", summary=text)   # no evidence
    e = te.emit("outcome_verified", task_id="ev", member="ev-user", tenant="t1", summary=text, evidence={"check": "expect_text", "expected": "Thanks"})
    assert e["evidence"] == {"check": "expect_text", "expected": "Thanks"}


@pytest.mark.parametrize("text", ["Nothing was sent", "Drafts wait for approval before anything is sent", "Not booked yet: waiting for a reply",
                                  "It won't be published until you approve"])
def test_negated_or_conditional_completion_words_are_fine(text):
    assert te.emit("milestone", task_id="neg", member="neg-user", tenant="t1", summary=text)["summary"] == text


def test_secrets_auth_frames_and_reasoning_never_stored():
    e = te.emit("observation", task_id="sec", member="sec-user", tenant="t1",
                summary="Typed password: DEMO-pw-123 and code 424242 at https://site.example/login?token=abc#frag with key sk-abcdefghijklmnopqrst",
                evidence={"url": "https://site.example/x?session=zzz", "password": "DEMO-pw-123", "screenshot": "iVBORw0", "reasoning": "I think...", "cookie": "a=b", "step": 3})
    blob = json.dumps(te.events("t1", "sec-user")) + json.dumps(te.tasks("t1", "sec-user"))
    for bad in ("DEMO-pw-123", "424242", "token=abc", "#frag", "sk-abcdefghijklmnopqrst", "session=zzz", "iVBORw0", "I think", "a=b"):
        assert bad not in blob, bad
    assert e["evidence"] == {"url": "https://site.example/x", "step": 3}
    with pytest.raises(te.TaskEventError): te.emit("chain_of_thought", task_id="x", member="m", tenant="t1", summary="x")


# ------------------------------------------------------------------ liveness: a dead worker never reads "still working"
def test_heartbeat_expiry_goes_stale_then_unknown_once_then_recovers():
    k = dict(task_id="hb", member="hb-user", tenant="t1")
    te.emit("action_started", summary="Researching the market", **k)
    p = te.tasks("t1", "hb-user")[0]
    assert p["display"]["working"] and not p["display"]["stale"]
    now = time.time() + te.HB_TTL_S + 5
    p = te.tasks("t1", "hb-user", now=now, reconcile=False)[0]
    assert p["display"]["stale"] and not p["display"]["working"] and p["display"]["label"] == "No recent activity"
    later = time.time() + te.HB_TTL_S * te.STALE_UNKNOWN_FACTOR + 5
    assert te.reconcile_stale("t1", "hb-user", now=later) == 1
    assert te.reconcile_stale("t1", "hb-user", now=later) == 0                # once, not every poll
    p = te.tasks("t1", "hb-user", now=later)[0]
    assert p["phase"] == "unknown" and p["display"]["label"] == "Outcome unknown" and not p["display"]["working"] and not p["final"]
    assert te.events("t1", "hb-user")[-1]["kind"] == "outcome_unknown"
    te.emit("milestone", summary="Back: continuing with step 3", **k)       # a worker that comes back moves it on with a real event
    assert te.tasks("t1", "hb-user")[0]["display"]["working"]


def test_waiting_tasks_do_not_go_stale():
    te.emit("intervention_needed", task_id="w", member="w-user", tenant="t1", summary="The site asks for a sign-in")
    p = te.tasks("t1", "w-user", now=time.time() + 10_000)[0]
    assert not p["display"]["stale"] and p["display"]["label"] == "Needs you"


# ------------------------------------------------------------------ routes: own events only, reconnect without duplicates, SSE
PW = "task-events-test-pw-1"

@pytest.fixture(scope="module")
def web():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        for name, role in (("te-ana", "student"), ("te-ben", "student"), ("te-own", "owner")):
            auth.create_user(name, role, name, pw=PW, demo=False)
    cs = {}
    for name in ("te-ana", "te-ben", "te-own"):
        c = TestClient(app); c.__enter__()
        assert c.post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
        c.headers["Origin"] = "http://testserver"; cs[name] = c
    cs["anon"] = TestClient(app)
    yield cs


def test_progress_routes_scope_reconnect_and_stream(web):
    A, B, O = web["te-ana"], web["te-ben"], web["te-own"]
    with db.use(db.DB):
        for i in range(3): te.emit("milestone", task_id="route-task", member="te-ana", tenant="owner", summary=f"Ana step {i}", dedupe=f"r{i}")
        te.emit("milestone", task_id="route-task", member="te-ben", tenant="owner", summary="Ben step", dedupe="rb")
    assert web["anon"].get("/api/progress/events").status_code == 401
    ev = A.get("/api/progress/events").json()
    assert [e["summary"] for e in ev["events"]][-3:] == ["Ana step 0", "Ana step 1", "Ana step 2"] and all(e["member"] == "te-ana" for e in ev["events"])
    assert all(e["member"] == "te-ben" for e in B.get("/api/progress/events").json()["events"])
    assert not any(e["member"] == "te-ana" for e in O.get("/api/progress/events").json()["events"])   # the owner doesn't read a member's feed
    last = ev["events"][1]["seq"]
    again = A.get(f"/api/progress/events?after={last}").json()["events"]          # a reconnecting client gets only what it hasn't seen
    assert [e["summary"] for e in again] == ["Ana step 2"]
    with db.use(db.DB): te.emit("milestone", task_id="route-task", member="te-ana", tenant="owner", summary="Ana step 0", dedupe="r0")   # redelivery
    assert A.get(f"/api/progress/events?after={ev['last_seq']}").json()["events"] == []
    r = A.get(f"/api/progress/stream?after={last}&max_s=1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ids = [int(l[4:]) for l in r.text.splitlines() if l.startswith("id: ")]
    assert ids == [ev["events"][2]["seq"]]
    r = A.get("/api/progress/stream?max_s=1", headers={"Last-Event-ID": str(ev["events"][2]["seq"])})
    assert [l for l in r.text.splitlines() if l.startswith("id: ")] == []
    t = A.get("/api/progress/tasks").json()["tasks"]
    assert any(x["task_id"] == "route-task" and x["display"]["label"] == "Working" for x in t)


# ------------------------------------------------------------------ emission from goal runs (two different businesses)
@pytest.fixture()
def goal_mocks(monkeypatch):
    from operator_ai import goals, prospect_scan
    rows = [{"name": f"Coach {i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}", "niche": "fitness", "followers": "12k",
             "offer": "12-week programme", "fit": f"runs a free challenge #{i}"} for i in range(3)]
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [{"title": f"R {q}", "url": f"https://ex.org/{abs(hash(q)) % 999}", "snippet": "s"}])
    monkeypatch.setattr(prospect_scan, "match", lambda t, n=12: (rows[:n], "2026-10-30"))
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    def _no_browser(name, user, **a): raise RuntimeError("no browser in tests")
    monkeypatch.setattr(goals, "_web", _no_browser)
    from tests.test_goals_durability import stub_lead_search
    stub_lead_search(monkeypatch)   # P1-12: a client tenant needs the search API for prospects
    goals._INFLIGHT.clear()


def test_goal_runs_emit_grounded_progress_in_two_business_contexts(goal_mocks):
    from operator_ai import goals, tenancy, threads
    from operator_ai.agentpc import sandbox as sb
    from tests.exec_fakes import tenant, OWNER
    t = tenant()
    with tenancy.use(t):
        threads.init()
        a = goals.drive(goals.start(OWNER, "Get me 3 booked calls from fitness coaches")["id"])
        b = goals.drive(goals.start(OWNER, "Research the market for my online webinar course for bakers and report back")["id"])
        tid, me = sb.who(), OWNER["username"]
        ea = te.events(tid, me, task_id=f"goal:{a['id']}"); eb = te.events(tid, me, task_id=f"goal:{b['id']}")
        assert ea[0]["kind"] == "action_started" and "fitness coaches" in ea[0]["summary"]
        assert eb[0]["kind"] == "action_started" and "bakers" in eb[0]["summary"]
        assert {e["action_id"] for e in ea if e["action_id"]} <= {s["id"] for s in a["steps"]}
        # the clients goal waits for approval: the chat says so, and never claims anything went out
        assert a["status"] == "waiting_approval" and any(e["kind"] == "approval_requested" for e in ea)
        assert any(e["kind"] == "approval_requested" and "approval queue" in e["summary"] for e in ea)
        assert not any(e["kind"] == "outcome_verified" for e in ea)
        for e in ea + eb: assert not te.claims_unevidenced(e["summary"]) or e["kind"] == "outcome_verified", e
        # cancel -> honest final state in the projection
        goals.control(a["id"], "cancel", OWNER)
        pa = [p for p in te.tasks(tid, me) if p["task_id"] == f"goal:{a['id']}"][0]
        assert pa["final"] and pa["display"]["label"] == "Cancelled"
        if b["status"] == "done":
            pb = [p for p in te.tasks(tid, me) if p["task_id"] == f"goal:{b['id']}"][0]
            assert pb["final_kind"] == "outcome_verified" and te.events(tid, me, task_id=f"goal:{b['id']}")[-1]["evidence"]["steps_done"] >= 1
        n_before = len(te.events(tid, me, limit=500))
        goals.drive(a["id"])                                                          # driving a cancelled run again adds nothing
        assert len(te.events(tid, me, limit=500)) == n_before


# ------------------------------------------------------------------ the chat client's merge/dedupe/render model (real TS, under Node)
def _node():
    n = shutil.which("node")
    if not n: pytest.skip("node is not installed on this host (needed to run the chat client's TypeScript model)")
    if not (ROOT / "web" / "node_modules" / "typescript").is_dir(): pytest.skip("web/node_modules/typescript is missing (npm install not run)")
    return n


def test_chat_progress_client_contract(tmp_path):
    node = _node()
    script = tmp_path / "run.cjs"
    script.write_text(r"""
const ts = require(process.argv[2] + '/web/node_modules/typescript');
const fs = require('fs');
const src = fs.readFileSync(process.argv[2] + '/web/src/components/taskProgressModel.ts', 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const m = { exports: {} }; new Function('module', 'exports', 'require', js)(m, m.exports, require);
const M = m.exports;
const ev = (seq, kind, extra) => Object.assign({ seq, task_id: 't1', kind, summary: kind + ' ' + seq, final: false, recorded: 1000 + seq, occurred: 1000 + seq }, extra || {});
let st = M.emptyProgress();
st = M.mergeEvents(st, [ev(1, 'action_started'), ev(2, 'milestone'), ev(3, 'heartbeat')]);
const a = st.events.map(e => e.seq);
st = M.mergeEvents(st, [ev(2, 'milestone'), ev(1, 'action_started')]);          // duplicate redelivery after reconnect
const b = st.events.map(e => e.seq);
st = M.mergeEvents(st, [ev(5, 'milestone'), ev(4, 'observation')]);             // out of order
const c = st.events.map(e => e.seq);
const view = M.taskView({ task_id: 't1', title: 'DEMO', final: true, final_kind: 'canceled', phase: 'stopped',
  display: { label: 'Cancelled', stale: false, final: true, working: false, effects_note: 'Submitted but not confirmed (check before trying again): Pay.' } }, st.events, 2000);
const stale = M.taskView({ task_id: 't2', title: 'X', final: false, phase: 'executing', heartbeat: 1000, hb_ttl: 45,
  display: { label: 'Working', stale: false, final: false, working: true, effects_note: '' } }, [], 1100);
const lines = M.visibleLines(st.events).map(e => e.kind);
process.stdout.write(JSON.stringify({ a, b, c, last: st.lastSeq, view, stale, lines }));
""", encoding="utf-8")
    r = subprocess.run([node, str(script), str(ROOT)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["a"] == [1, 2] and out["b"] == [1, 2] and out["c"] == [1, 2, 4, 5] and out["last"] == 5   # heartbeats aren't lines; no duplicates
    assert out["view"]["label"] == "Cancelled" and not out["view"]["working"] and "not confirmed" in out["view"]["note"]
    assert out["stale"]["label"] == "No recent activity" and out["stale"]["working"] is False   # client clock check when polls stop arriving
    assert "heartbeat" not in out["lines"]
