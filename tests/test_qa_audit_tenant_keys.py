"""Client audit (Dec 2026), security finding 1: per-thread stores held in the process must be keyed by workspace too.

Thread and message ids restart at 1 in every workspace database. `_ASK` (the open "one question back" of a build) and `_FOR` (the
"Build for" choice) were keyed by the bare thread id, so member B's thread 5 picked up member A's open question, and the request
text behind it, when both ran on the same worker. The run-lease table had the same shape, and the stall monitor could not find a
member's turn at all because its thread has no workspace bound."""
import threading, time


def _as_ws(monkeypatch, agent, wid):
    monkeypatch.setattr(agent.tenancy, "current", lambda: ({"id": wid} if wid else None))


def test_open_question_does_not_cross_workspaces(monkeypatch):
    from operator_ai import agent, settings
    store = {}
    monkeypatch.setattr(settings, "put", lambda k, v, by=None: store.__setitem__((agent._bk(0)[0], k), v))
    monkeypatch.setattr(settings, "get", lambda k, default=None: store.get((agent._bk(0)[0], k), default))
    agent._ASK.clear()
    _as_ws(monkeypatch, agent, "ws-a")
    agent._ask_set(5, {"field": "offer", "skill": "funnel", "request": "build my funnel for the SECRET-A offer", "at": time.time()})
    assert agent._ask_get(5)["request"].endswith("SECRET-A offer")
    _as_ws(monkeypatch, agent, "ws-b")
    assert agent._ask_get(5) is None                       # same thread number, other workspace: nothing
    agent._ask_clear(5)                                    # and clearing B's thread 5 leaves A's question alone
    _as_ws(monkeypatch, agent, "ws-a")
    assert agent._ask_get(5)["field"] == "offer"
    agent._ask_clear(5)
    assert agent._ask_get(5) is None
    assert all(isinstance(k, tuple) for k in agent._ASK) or not agent._ASK


def test_build_for_choice_does_not_cross_workspaces(monkeypatch):
    from operator_ai import agent, client_memory as CM
    monkeypatch.setattr(agent, "_for_store", lambda tid, cid: None)
    monkeypatch.setattr(agent, "_for_read", lambda tid: None)          # the shared store is per workspace already; this is the in-process copy
    monkeypatch.setattr(CM, "get", lambda user, cid: {"id": cid, "name": "Client " + cid})
    agent._FOR.clear()
    _as_ws(monkeypatch, agent, "ws-a")
    assert agent.set_for(7, {"username": "a"}, "c1")["id"] == "c1"
    assert agent.for_client(7, {"username": "a"}) == "c1"
    _as_ws(monkeypatch, agent, "ws-b")
    assert agent.for_client(7, {"username": "b"}) is None
    _as_ws(monkeypatch, agent, "ws-a")
    assert agent.for_client(7, {"username": "a"}) == "c1"
    agent._FOR.clear()


class _FakeTurn:
    def __init__(self): self._lock = threading.Lock(); self.text = "Working"; self.events = []; self.t0 = time.time() - 1000; self.last_ev = time.time() - 1000; self.done = False; self.persisted = None
    def persist(self, st): self.persisted = st
    def wake(self): pass


def test_stall_monitor_reaches_a_member_turn_without_a_bound_workspace(monkeypatch):
    """The monitor thread has no workspace bound, so live(mid) finds nothing there; the lease carries its turn instead. Two workspaces'
    equal message ids hold separate leases."""
    from operator_ai import agent
    monkeypatch.setattr(agent, "live", lambda mid: None)
    a, b = _FakeTurn(), _FakeTurn(); b.last_ev = time.time()
    la, lb = agent._Lease(9, "qa-ws-a"), agent._Lease(9, "qa-ws-b"); la.turn, lb.turn = a, b
    with agent._RUN_WSL:
        agent._RUN_WS["qa-ws-a"] = agent._RUN_WS.get("qa-ws-a", 0) + 1; agent._RUN_WS["qa-ws-b"] = agent._RUN_WS.get("qa-ws-b", 0) + 1
    with agent._LEASE_L: agent._LEASES[("qa-ws-a", 9)] = la; agent._LEASES[("qa-ws-b", 9)] = lb
    try:
        assert agent._stall_sweep() == 1
        assert a.done and a.persisted == "stopped" and not b.done
        assert "qa-ws-a" not in agent._RUN_WS and agent._RUN_WS.get("qa-ws-b") == 1
    finally:
        with agent._LEASE_L: agent._LEASES.pop(("qa-ws-a", 9), None); agent._LEASES.pop(("qa-ws-b", 9), None)
        lb.release()


def test_the_planner_cannot_confirm_its_own_cost_quote():
    """Security 2b: "confirmed" skips the "Start?" card of a 1,100-credit page build and of a research run. Only server code sets it."""
    from operator_ai import agent
    p = agent._normalise_plan({"action": "tools", "calls": [
        {"tool": "site_build", "kind": "funnel", "confirmed": True, "request": "build my funnel"},
        {"tool": "deep_research", "target": "acme.com", "confirmed": True},
        {"tool": "scaling_plan", "answered": True, "carry": {"revenue": 1}, "needs_details": True}]})
    for c in p["calls"]:
        assert not ({"confirmed", "answered", "carry", "needs_details"} & set(c)), c
    assert p["calls"][0]["request"] == "build my funnel" and p["calls"][1]["target"] == "acme.com"
