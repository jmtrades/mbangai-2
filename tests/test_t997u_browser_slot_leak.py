"""t997u (8 Dec 2026): web tasks sat in the queue ("every browser is busy, you're number 1 in line") while nobody was using a browser.

Root causes, each proven here with a controlled driver (no Chrome, no network, no model):
  1. a launch that timed out left its thread running, so a late Chrome stayed open with no session holding it;
  2. a browser stuck inside a page call was never killed when its session ended;
  3. a launch error that wasn't a BrowserError left the session 'starting' for its whole 30 minutes;
  4. a task whose agent thread was gone stayed 'running' (holding a browser) until its time limit;
  5. a web task whose set-up failed after the browser opened was never ended;
  6. a memory wait was reported to the member as "every browser is busy".
And the proof Junior asked for: 10 web tasks back to back, each one starts straight away and no slot is left held."""
import threading, time
from pathlib import Path

import pytest

from operator_ai import browser_service as bs
from operator_ai.agentpc import browser_session as BS, web_agent as WA


class Drv:
    """A stand-in browser: one page, nothing to press."""
    live = 0
    def __init__(self, profile):
        self.profile = Path(profile); self.u = "about:blank"; self.closed = False; Drv.live += 1
    def url(self): return self.u
    def goto(self, url): BS.guard(url); self.u = url; return url
    def detect(self): return []
    def observe(self): return {"url": BS._safe_url_for_log(self.u), "title": "Fixture", "text": "Fixture page", "fields": [], "controls": []}
    def masked_png(self): return b"\x89PNG\r\n\x1a\nFAKE"
    def student_jpeg(self): return b"\xff\xd8\xffFAKE"
    def alive(self): return not self.closed
    def seal_now(self): pass
    def close(self):
        if not self.closed: self.closed = True; Drv.live -= 1
    def __getattr__(self, name):   # any other driver call a step makes: harmless no-op
        if name.startswith("__"): raise AttributeError(name)
        return lambda *a, **k: None


PW = "slot-leak-test-pw-1"

@pytest.fixture(scope="module")
def web():
    from fastapi.testclient import TestClient
    from operator_ai import auth, db
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        for name, role in (("sl-member", "student"), ("sl-owner", "owner")):
            auth.create_user(name, role, name, pw=PW, demo=False)
    cs = {}
    for name in ("sl-member", "sl-owner"):
        c = TestClient(app); c.__enter__()
        r = c.post("/api/auth/login", json={"username": name, "password": PW}); assert r.status_code == 200, r.text
        cs[name] = c
    cs["anon"] = TestClient(app)
    yield cs


@pytest.fixture()
def mgr(tmp_path, monkeypatch, web):
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(BS.MANAGER, "driver_factory", Drv)
    monkeypatch.setattr(BS, "free_mb", lambda: 4096)
    monkeypatch.setattr(BS, "peer_live", lambda now=None: 0)
    monkeypatch.setattr(WA, "_meter", lambda goal: None)
    BS.MANAGER.reset(); WA._Q.clear(); Drv.live = 0
    yield BS.MANAGER
    BS.MANAGER.reset(); WA._Q.clear()


def _done(turn, d):   # the scripted planner: the page is open, so the task is finished
    return {"do": "done", "summary": "Read the page."}


def _wait_terminal(s, t=20):
    end = time.time() + t
    while time.time() < end:
        if s.state in BS.TERMINAL: return s.state
        time.sleep(0.02)
    raise AssertionError(f"task never ended: {s.state} ({s.reason})")


def _closed(t=5):
    """The state turns terminal a moment before the browser's close() returns; wait for the close itself."""
    end = time.time() + t
    while time.time() < end and Drv.live: time.sleep(0.01)
    return Drv.live == 0


def test_ten_web_tasks_back_to_back_all_start_and_free_their_slot(mgr, tmp_path):
    states = []
    for i in range(10):
        kind, s = WA.submit({"username": "tess"}, "owner", f"read page {i}", "https://fixture.example/start", decide=_done, root=tmp_path, vision=False)
        assert kind == "started", f"task {i + 1} was {kind}: a slot from an earlier task is still held"
        states.append(_wait_terminal(s))
        assert BS.live_count() == 0 and _closed(), f"task {i + 1} left a browser open"
        assert BS.capacity()["ok"]
    assert len(states) == 10 and not WA._Q
    assert WA.slots()["holders"] == [] and WA.slots()["in_use"] == 0


def test_ten_members_at_once_never_exceed_the_cap_and_all_finish(mgr, tmp_path):
    out = []
    for i in range(10):
        out.append(WA.submit({"username": f"m{i}"}, "owner", "read", "https://fixture.example/start", decide=_done, root=tmp_path, vision=False))
        assert BS.live_count() <= BS.MAX_LIVE
    end = time.time() + 30
    while time.time() < end and (WA._Q or BS.live_count()):
        WA.pump_once(); time.sleep(0.05)
    assert not WA._Q and BS.live_count() == 0 and _closed()
    assert BS.capacity()["ok"]


def test_a_launch_error_of_any_kind_ends_the_session(mgr, tmp_path):
    def boom(profile): raise RuntimeError("chrome exploded")
    mgr.driver_factory = boom
    with pytest.raises(BS.BrowserError):
        mgr.start({"username": "tess"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    assert [s.state for s in mgr.all()] == ["failed"]
    mgr.driver_factory = Drv   # and the member is not told "still working": the next task starts
    s = mgr.start({"username": "tess"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    assert s.state == "running"


def test_a_session_stuck_starting_is_ended_by_the_clock(mgr, tmp_path):
    s = mgr.start({"username": "tess"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    with s.lock: s.state = "starting"; d, s.driver = s.driver, None
    d.close()
    s.created = time.time() - BS.START_MAX_S - 1
    mgr._tick(s)
    assert s.state == "failed" and s.reason == "start_timeout"
    assert "didn't start in time" in BS._why(s.reason)


def test_a_running_task_with_no_agent_is_ended_and_its_browser_closed(mgr, tmp_path):
    s = mgr.start({"username": "tess"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    assert BS.live_count() == 1
    s.agent_idle_at = time.time() - BS.AGENT_IDLE_S - 1; s.since = s.agent_idle_at   # its agent thread left a while ago; state still 'running'
    mgr._tick(s)
    assert s.state == "failed" and s.reason == "agent_stalled"
    assert BS.live_count() == 0 and _closed()


def test_a_task_just_resumed_is_not_called_stalled(mgr, tmp_path):
    s = mgr.start({"username": "tess"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    s.agent_idle_at = time.time() - 3600; s.since = time.time()   # the agent paused an hour ago; the member handed back just now
    mgr._tick(s)
    assert s.state == "running"
    with s.run_lock:   # an agent is driving: never stalled, however old the marks are
        s.since = time.time() - 3600
        mgr._tick(s)
    assert s.state == "running"


def test_web_task_setup_failure_after_the_browser_opened_frees_the_slot(mgr, tmp_path, monkeypatch):
    monkeypatch.setattr(WA, "make_planner", lambda decide, run: (_ for _ in ()).throw(RuntimeError("planner set-up failed")))
    with pytest.raises(RuntimeError):
        WA.submit({"username": "tess"}, "owner", "read", "https://fixture.example/start", decide=_done, root=tmp_path, vision=False)
    assert BS.live_count() == 0 and _closed()
    assert all(s.state in BS.TERMINAL for s in mgr.all())


def test_a_memory_wait_is_not_called_busy(mgr, tmp_path, monkeypatch):
    monkeypatch.setattr(BS, "free_mb", lambda: 10)
    kind, pos = WA.submit({"username": "tess"}, "owner", "read", "https://fixture.example/start", decide=_done, root=tmp_path, vision=False)
    assert (kind, pos) == ("queued", 1)
    assert WA.queue_reason("owner", "tess") == "low_memory"
    sl = WA.slots()
    assert sl["waiting"][0]["why"] == "low_memory" and sl["in_use"] == 0 and sl["can_start"] is False
    monkeypatch.setattr(BS, "free_mb", lambda: 4096)   # memory is back: the queued task starts on the next pump
    s = WA.pump_once()
    assert s is not None and not WA._Q
    _wait_terminal(s)
    assert BS.live_count() == 0


def test_a_launch_that_times_out_tells_its_thread_to_stop(monkeypatch):
    gate = threading.Event(); killed = []
    def slow_loop(self):
        gate.wait(10)   # the launch is still going when the caller gives up
        self._ready.set()
        self.loop_saw_stop = self._q.get(timeout=5) is None   # production loop: None = close the browser and leave
    monkeypatch.setattr(BS.PlaywrightDriver, "_loop", slow_loop)
    monkeypatch.setattr(BS.PlaywrightDriver, "_kill", lambda self: killed.append(self.tag))
    box = {}
    orig = BS.PlaywrightDriver.__init__
    def init(self, *a, **k):
        box["d"] = self; orig(self, *a, **k)
    monkeypatch.setattr(BS.PlaywrightDriver, "__init__", init)
    with pytest.raises(BS.DriverUnavailable):
        BS.PlaywrightDriver(Path("."), start_timeout=0.05)
    d = box["d"]
    assert d.closed and killed == [d.tag] and d.tag.startswith("opai-member=")
    gate.set(); d._th.join(5)
    assert d.loop_saw_stop is True


def test_close_kills_a_browser_that_is_stuck(monkeypatch):
    killed = []; stuck = threading.Event()
    def loop(self):
        self._ready.set(); stuck.wait(10)   # inside a page call that never returns
    monkeypatch.setattr(BS.PlaywrightDriver, "_loop", loop)
    monkeypatch.setattr(BS.PlaywrightDriver, "_kill", lambda self: killed.append(self.tag))
    d = BS.PlaywrightDriver(Path("."))
    class T:   # join returns at once, thread still alive
        def join(self, t=None): pass
        def is_alive(self): return True
    real, d._th = d._th, T()
    d.close()
    assert killed == [d.tag]
    stuck.set(); real.join(5)


def test_owner_sees_the_slots_and_a_member_does_not(web, mgr, tmp_path):
    s = mgr.start({"username": "sl-member"}, "owner", start_url="https://fixture.example/start", plan=[], root=tmp_path, run=False)
    assert web["anon"].get("/api/owner/browser/slots").status_code == 401
    assert web["sl-member"].get("/api/owner/browser/slots").status_code == 403
    r = web["sl-owner"].get("/api/owner/browser/slots"); assert r.status_code == 200, r.text
    j = r.json()
    assert j["in_use"] == 1 and j["max"] == BS.MAX_LIVE and j["waiting"] == []
    assert j["holders"][0]["member"] == "sl-member" and j["holders"][0]["session"] == s.id and j["holders"][0]["state"] == "running"
