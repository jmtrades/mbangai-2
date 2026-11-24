"""DFY push A1 (AG-1, AG-19, AG-26): a failed, blocked or empty step costs 0.

Live 1181be36: every chat "read this page" ended "Browser didn't finish" and kept 70 credits (one started browser minute), and a chat turn
whose only tool failed was still charged the chat price (19) while the reply said "nothing was sent or lost". Now a browser session that
read no page releases its whole hold, and a chat turn whose every tool step failed and that made nothing closes its charge box at 0 with a
"No charge" row. CONTROLLED: no network, no browser."""
import pytest

from operator_ai import agent, browser_meter, browser_service, credits


class FakeRun:
    def __init__(self): self.calls = []
    def stop(self, why="done"): self.calls.append(("stop", why)); return 70
    def void(self, why=""): self.calls.append(("void", why)); return 0


def _session(read_ok):
    s = browser_service.Session.__new__(browser_service.Session)
    s._wd = None; s._ctx = s._b = s._pw = None; s.pages = 1; s.read_ok = read_ok; s._meter = FakeRun()
    return s


def test_A1_browser_session_that_read_nothing_costs_zero():
    s = _session(0); m = s._meter
    s._close()
    assert m.calls and m.calls[0][0] == "void", m.calls


def test_A1_browser_session_that_read_a_page_is_billed():
    s = _session(1); m = s._meter
    s._close()
    assert m.calls and m.calls[0] == ("stop", "closed"), m.calls


def test_A1_meter_void_releases_the_whole_hold(monkeypatch):
    released = []
    monkeypatch.setattr(credits, "release", lambda hid, why="": released.append((hid, why)) or 70)
    monkeypatch.setattr(credits, "settle", lambda *a, **k: pytest.fail("a void must not settle (settle bills the started minute)"))
    r = browser_meter.BrowserRun(); r.hold = 42; r.held_minutes = 1; r.t0 = 0.0
    assert r.void("nothing read") == 0 and released == [(42, "nothing read")]
    assert r.stop("closed") == 0   # settled once: a later stop is a no-op


class T:
    """The parts of agent.Turn that _all_steps_failed reads."""
    def __init__(self, statuses, events=(), deliverables=()):
        self._step_status = dict(statuses); self.events = list(events); self.deliverables = list(deliverables); self.text = "Here's what happened."


@pytest.mark.parametrize("statuses,expect", [
    ({"s1": "error"}, True),
    ({"s1": "error", "s2": "error"}, True),
    ({"s1": "error", "s2": "done"}, False),
    ({"s1": "done"}, False),
    ({}, False),
])
def test_A1_turn_with_only_failed_steps_is_free(statuses, expect):
    assert agent._all_steps_failed(T(statuses)) is expect


def test_A1_failed_steps_but_something_made_is_charged():
    t = T({"s1": "error"}, events=[{"t": "card", "kind": "image"}])
    assert agent._all_steps_failed(t) is False
    t = T({"s1": "error"}, deliverables=[{"id": "d1"}])
    assert agent._all_steps_failed(t) is False


@pytest.mark.parametrize("text", [
    "The browser didn't finish, so I couldn't read that page. Ask again in a minute.",
    "No image got made this time.",
    "Instagram isn't connected yet, so I couldn't schedule the posts.",
])
def test_A1_nothing_made_replies_cost_zero(text):
    t = T({}); t.text = text
    assert agent._nothing_made(t) is True


def test_A1_AG27_stalled_turn_costs_zero(monkeypatch):
    """A turn the stall monitor stops ends with the visible note and its charge box closed (0 credits, a "No charge" row)."""
    import threading
    rows = []
    monkeypatch.setattr(credits, "no_charge", lambda why, who=None: rows.append(why))

    class Lease:
        stalled = False
        def release(self): pass

    class FakeTurn:
        def __init__(self):
            self._lock = threading.Lock(); self.text = "Working on it"; self.events = []; self.t0 = 0.0; self.user = {"username": "qa-a1"}
            self.charge_box = {"closed": False}
        def persist(self, s): pass
        def wake(self): pass
    t = FakeTurn()
    monkeypatch.setattr(agent, "live", lambda mid: t)
    agent._stall(1, Lease())
    assert t.charge_box["closed"] is True and rows and "not charged" in rows[0], (t.charge_box, rows)
    assert "stopped" in t.text


def test_A1_AG26_browser_minutes_kept_inside_a_turn_are_on_its_receipt(monkeypatch):
    from operator_ai import usage
    monkeypatch.setattr(credits, "settle", lambda hid, qty, provider_cost_usd=None, detail="": 70.0)
    monkeypatch.setattr(usage, "record", lambda *a, **k: None)
    box = {"closed": False}
    tok = usage._ONE.set(box)
    try:
        r = browser_meter.BrowserRun(); r.hold = 9; r.held_minutes = 3; r.t0 = 0.0; r.clock = lambda: 30.0
        assert r.stop("closed") == 70.0
    finally:
        usage._ONE.reset(tok)
    assert box.get("extra_spent") == 70.0, box


def test_A1_AG10_identical_parallel_chat_posts_run_once(monkeypatch):
    """Two identical chat posts from the same member within seconds (double-click, two tabs): one turn runs, the second is refused
    before anything is saved or charged."""
    started = []
    monkeypatch.setattr(agent, "_single_flight_clock", lambda: 1000.0)
    agent._RECENT_POSTS.clear()
    u = {"username": "qa-a1-sf"}
    assert agent._single_flight(u, 11, "Find me 15 gym owners in Manchester") is None
    agent._single_flight_mark(u, 11, "Find me 15 gym owners in Manchester", 501)
    monkeypatch.setattr(agent, "live", lambda mid: type("L", (), {"done": False})())
    msg = agent._single_flight(u, 12, "  find me 15 gym owners in manchester ")
    assert msg and "already" in msg, msg
    assert agent._single_flight(u, 12, "something else entirely") is None
    assert agent._single_flight({"username": "someone-else"}, 13, "Find me 15 gym owners in Manchester") is None
    monkeypatch.setattr(agent, "live", lambda mid: type("L", (), {"done": True})())
    assert agent._single_flight(u, 12, "Find me 15 gym owners in Manchester") is None   # the first one finished: a repeat is a new ask
    assert not started
