"""CORRECTIONS 3a6585c7 C-07 / 1181be36 (NEW-44): two parallel POST /api/office/board-pack/generate {} (no idempotency_key) both ran and
charged 2 x 45 credits on live. Server-side single-flight per member when the client sends no key: the second request gets the pack the
first one made, charged 0. The web's key keeps working. CONTROLLED: no network, no AI (the pack body is stubbed)."""
import threading
import time

import pytest


@pytest.fixture()
def env(monkeypatch, tmp_path):
    from operator_ai import office_chat, credits
    calls = {"n": 0, "charged": 0}

    def fake_pack(user):
        calls["n"] += 1; time.sleep(0.4)
        return {"ai": True, "markdown": f"# pack {calls['n']}", "facts": {"tiles": [], "demo": False}, "month": "Nov"}
    monkeypatch.setattr(office_chat, "board_pack", fake_pack)
    monkeypatch.setattr(credits, "require", lambda *a, **k: None)
    monkeypatch.setattr(credits, "_charged", lambda: True)
    bal = {"b": 1000.0}
    monkeypatch.setattr(credits, "balance", lambda: {"balance": bal["b"]})

    class Billed:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a):
            bal["b"] -= 45; calls["charged"] += 45
    from operator_ai import usage
    monkeypatch.setattr(usage, "billed", Billed)
    office_chat._bp_init(); __import__("operator_ai.db", fromlist=["x"]).x("DELETE FROM board_packs WHERE username='qa-c07'")
    return calls


def test_C07_two_concurrent_without_key_charge_once(env):
    from operator_ai import office_chat
    u = {"username": "qa-c07"}; out = []
    ts = [threading.Thread(target=lambda: out.append(office_chat.generate_board(u, ""))) for _ in range(2)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert env["n"] == 1 and env["charged"] == 45, env
    assert sorted(o[1] for o in out) == [0, 45], out
    assert any(o[2] for o in out)   # the second one is a replay


def test_C07_with_key_still_replays(env):
    from operator_ai import office_chat
    u = {"username": "qa-c07"}
    a = office_chat.generate_board(u, "key-c07-1"); time.sleep(0.01)
    b = office_chat.generate_board(u, "key-c07-1")
    assert a[1] == 45 and b[1] == 0 and b[2] is True and env["n"] == 1
