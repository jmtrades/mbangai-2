"""S0 item 3: one message, one tap, one charge, for every costly builder (extends tests/test_launch_final_f141_chat_charge.py).

Webinar and VSL funnel builds (paused_builds 'confirm' card -> Go ahead -> usage.billed hold keyed by the card id), the in-house ad set
(ad_set_render, paused_builds.DIRECT), footage ads (footage_ads.start hold) and Higgsfield jobs (higgsfield.approve): double taps,
retries, a worker restart mid-build and a chat reconnect each leave exactly one ledger charge. A failed build leaves none.
Real billing v2 ledger in a TEST DELETE ME workspace; the builders themselves are faked (no AI, no network, no renders)."""
import contextvars, threading, uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, agent, threads, paused_builds

PW = "correct-horse-battery-1"
USER = {"username": "boss", "role": "owner"}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"oc{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "One Charge Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet(); threads.init(); db.init()
        credits.grant(5000, by="test", why="TEST DELETE ME")
        yield t


def _fake_builder(monkeypatch, action, fail=False):
    calls = []
    mod, fn = paused_builds.BUILDERS[action]
    import importlib
    m = importlib.import_module(mod)
    def build(user, answers, thread_id=None, **extra):
        calls.append(answers)
        if fail: raise RuntimeError("builder crashed")
        return {"slug": f"t-{len(calls)}"}
    monkeypatch.setattr(m, fn, build)
    return calls


def _taps(fn, *args, n=3, **kw):
    """n simultaneous taps, each in its own thread carrying this workspace's context (as the request threads do)."""
    ts = [threading.Thread(target=contextvars.copy_context().run, args=(fn, *args), kwargs=kw) for _ in range(n)]
    for t in ts: t.start()
    for t in ts: t.join(30)


ANS = {"topic": "TEST DELETE ME piano method", "who": "adult beginners"}


@pytest.mark.parametrize("action", ["webinar_build", "funnel_build"])
def test_double_ask_and_double_tap_build_once_charge_once(ws, monkeypatch, action):
    calls = _fake_builder(monkeypatch, action)
    need = float(credits.cost(action, 1)); assert need >= 100   # big enough to need the confirm card
    b0 = float(credits.balance()["balance"])
    a = paused_builds.request_confirm(action, USER, ANS, thread_id="7")
    b = paused_builds.request_confirm(action, USER, ANS, thread_id="7")     # the same message sent twice / a retried goal step
    assert a["id"] == b["id"] and a["status"] == "awaiting_confirm"
    assert float(credits.balance()["balance"]) == pytest.approx(b0)         # nothing held before Go ahead
    _taps(paused_builds.confirm, a["id"], USER, background=False)
    paused_builds.confirm(a["id"], USER, background=False)                   # a late fourth tap
    assert len(calls) == 1 and paused_builds.get(a["id"])["status"] == "done"
    assert float(credits.balance()["balance"]) == pytest.approx(b0 - need)


@pytest.mark.parametrize("action", ["webinar_build", "funnel_build"])
def test_retry_of_a_finished_build_with_the_same_card_never_charges_twice(ws, monkeypatch, action):
    """A worker that died after the build finished but before the row said 'done' runs it again under the same card id."""
    _fake_builder(monkeypatch, action)
    need = float(credits.cost(action, 1)); b0 = float(credits.balance()["balance"])
    pid = paused_builds.request_confirm(action, USER, ANS)["id"]
    paused_builds.billed_build(action, USER, ANS, job_id=pid)
    paused_builds.billed_build(action, USER, ANS, job_id=pid)
    assert float(credits.balance()["balance"]) == pytest.approx(b0 - need)


@pytest.mark.parametrize("action", ["webinar_build", "funnel_build"])
def test_a_build_that_fails_charges_nothing(ws, monkeypatch, action):
    _fake_builder(monkeypatch, action, fail=True)
    b0 = float(credits.balance()["balance"])
    pid = paused_builds.request_confirm(action, USER, ANS)["id"]
    assert paused_builds.confirm(pid, USER, background=False)["status"] == "failed"
    assert float(credits.balance()["balance"]) == pytest.approx(b0)
    assert not db.q("SELECT id FROM credit_holds WHERE status='held'")


@pytest.mark.parametrize("action", ["webinar_build", "funnel_build"])
def test_worker_restart_mid_build_resumes_once_and_charges_once(ws, monkeypatch, action):
    """The process died while the build ran (row stuck at 'resuming', hold still held). After the stale window the next resume pass
    builds it once more under the same hold; a second pass (or a second process) does nothing."""
    calls = _fake_builder(monkeypatch, action)
    need = float(credits.cost(action, 1)); b0 = float(credits.balance()["balance"])
    pid = paused_builds.request_confirm(action, USER, ANS)["id"]
    db.x("UPDATE paused_builds SET status='paused' WHERE id=?", (pid,))
    assert paused_builds._claim(pid)
    credits.reserve_action(action, 1, job_id=pid, detail="webinar build")   # the dead worker's hold
    assert paused_builds.resume_paused(background=False) == []               # still fresh: never run twice at once
    db.x("UPDATE paused_builds SET resumed=? WHERE id=?", (1.0, pid))          # claimed long ago
    assert paused_builds.resume_paused(background=False) == [pid]
    assert paused_builds.resume_paused(background=False) == []
    assert len(calls) == 1 and paused_builds.get(pid)["status"] == "done"
    assert float(credits.balance()["balance"]) == pytest.approx(b0 - need)


def test_ad_set_render_double_tap_runs_once(ws, monkeypatch):
    ran = []
    monkeypatch.setattr(agent, "run_confirmed_ad_set", lambda user, answers, thread_id=None, **k: ran.append(1) or {"slug": None})
    a = paused_builds.request_confirm("ad_set_render", USER, {"did": "d1"}, need=240)
    assert paused_builds.request_confirm("ad_set_render", USER, {"did": "d1"}, need=240)["id"] == a["id"]
    _taps(paused_builds.confirm, a["id"], USER, background=False)
    assert ran == [1] and paused_builds.get(a["id"])["status"] == "done"


def test_footage_ads_double_tap_holds_once(ws, monkeypatch):
    from operator_ai import footage_ads as F, video_ads as VA, cost_confirm
    store = {"p1": {"id": "p1", "status": "awaiting_confirm", "variants": [{"key": k, "status": "queued"} for k in ("a", "b")]}}
    import copy, time
    def get(user, pid):
        time.sleep(0.05); return copy.deepcopy(store.get(pid))   # a slow read: both taps read before either saves
    monkeypatch.setattr(F, "renders_enabled", lambda: True)
    monkeypatch.setattr(VA, "get", get)
    monkeypatch.setattr(VA, "_save", lambda pkg: store.__setitem__(pkg["id"], copy.deepcopy(pkg)))
    started = []
    monkeypatch.setattr(VA, "start_render", lambda user, pid: started.append(pid))
    monkeypatch.setattr(F, "clean_options", lambda user, pkg, opts: {})
    monkeypatch.setattr(cost_confirm, "require", lambda *a, **k: 0)
    _taps(F.start, USER, "p1")
    holds = db.q("SELECT id FROM credit_holds WHERE status='held' AND action=?", (F.ACTION,))
    assert len(holds) == 1 and started == ["p1"], (holds, started)


def test_higgsfield_double_tap_submits_once(ws, monkeypatch, tmp_path):
    from operator_ai import higgsfield as H
    monkeypatch.setattr(H, "_dir", lambda: tmp_path)
    sent = []
    import time
    def call(method, path, body=None, idem=None, sleep=None, attempts=4):
        time.sleep(0.05); sent.append(idem); return {"request_id": f"r{len(sent)}"}
    monkeypatch.setattr(H, "_call", call)
    card = {"id": "c1", "state": "awaiting_approval", "member": "boss", "tenant": H._tenant(), "purpose": "ad", "model": "m",
            "count": 1, "estimate_usd": 0.1, "bodies": [{"prompt": "TEST DELETE ME"}], "created": 1.0}
    H._write("cards.json", {"c1": card})
    monkeypatch.setattr(H.HM, "path", lambda m: "/m")
    errs = []
    def tap():
        try: H.approve("c1", "boss", sleep=lambda s: None)
        except H.HFError as e: errs.append(e.state)
    _taps(tap)
    assert len(sent) == 1 and H._read("cards.json", {})["c1"]["state"] == "approved", (sent, errs)


def test_chat_double_send_while_running_runs_and_charges_once(ws, monkeypatch):
    """A double tap on Send (or a reconnecting browser re-sending) while the first turn runs is refused: one run, one ledger row."""
    gate, ran = threading.Event(), []
    def run_turn(tid, mid, user, text):
        turn = agent.live(mid) or agent.Turn(tid, mid, user); turn.user_text = text
        ran.append(mid); gate.wait(20); usage.record_llm({"total_tokens": 1500}); turn.finish("done"); return turn
    monkeypatch.setattr(agent, "run_turn", run_turn)
    tid = threads.create(USER, source=agent.SOURCE)
    mid = agent.post(tid, USER, "build my webinar funnel")
    with pytest.raises(ValueError, match="Still working"):
        agent.post(tid, USER, "build my webinar funnel")
    gate.set()
    for th in threading.enumerate():
        if th.name == f"agent-{mid}": th.join(30)
    rows = [r for r in credits.history(500, member=False) if float(r["amount"]) < 0 and f"message {mid})" in (r["detail"] or "")]
    assert ran == [mid] and len(rows) == 1, (ran, rows)

