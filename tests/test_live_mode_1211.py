"""t1043u: a connected area is LIVE for owner and member workspaces (demo flag or not); practice only when explicitly chosen."""
import pytest
from operator_ai import exec_hub as H

@pytest.fixture
def area(monkeypatch):
    H.AREAS.setdefault("zz_test_discord", {"label": "Discord", "conn": "discord", "ops": {}, "practice": None, "spend": False,
                                           "mode_fn": None, "hidden": True, "live_needs_test": True})
    store = {}
    monkeypatch.setattr(H.settings, "get", lambda k, d=None: store.get(k, d))
    state = {"connected": True, "test": None, "real": False}
    monkeypatch.setattr(H.connections, "has", lambda c: state["connected"])
    monkeypatch.setattr(H.connections, "last_test", lambda c: state["test"])
    monkeypatch.setattr(H, "_real", lambda: state["real"])
    yield store, state
    H.AREAS.pop("zz_test_discord", None)

@pytest.mark.parametrize("real", [True, False])   # real member/owner workspace, and a workspace without the no-fakes flag
def test_connected_is_live_never_practice(area, real):
    store, state = area; state["real"] = real
    assert H.mode("zz_test_discord") == "live"
    assert "PRACTICE" not in H.mode_label("zz_test_discord")

def test_untested_connection_is_live_failing_test_is_not(area):
    store, state = area
    state["test"] = None; assert H.mode("zz_test_discord") == "live"
    state["test"] = {"ok": False, "message": "401"}; assert H.mode("zz_test_discord") == "setup"
    state["test"] = {"ok": True}; assert H.mode("zz_test_discord") == "live"

def test_switched_off_and_explicit_practice(area):
    store, state = area
    store["ex_live_zz_test_discord"] = False; assert H.mode("zz_test_discord") == "setup"
    store["ex_practice_zz_test_discord"] = True; assert H.mode("zz_test_discord") == "practice"

def test_unconnected(area):
    store, state = area; state["connected"] = False
    state["real"] = True; assert H.mode("zz_test_discord") == "setup"
    state["real"] = False; assert H.mode("zz_test_discord") == "practice"   # demo sample workspace only
