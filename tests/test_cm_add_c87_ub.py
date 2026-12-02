"""addendum c87a9f85 U-02 (STOP typed during a running turn), U-01/U-10 (member pages at 390/500/1280 px: no horizontal overflow; keyboard
reaches the composer, Send and the approval buttons with a visible focus ring) and U-15 (sandboxed tool page and hosted /s/ page: no
CSP font-src violation). Browser tests use the machine's Chrome through operator_ai.screens and skip when there is none."""
import time

from operator_ai import llm
from tests.test_agent import turn
from tests.test_parity_v3 import client, _no_ai

A = "/api/mbang/agent"


def _slow(monkeypatch):
    def slow(*a, **k):
        for i in range(400): time.sleep(0.05); yield f"word{i} "
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "stream", slow)
    from operator_ai import agent_plus as AP
    monkeypatch.setattr(AP, "retrieve", lambda q: ({"ev": [{"ref": "S1", "title": "t", "file": "f", "lines": "", "quote": "q", "kind": "sop", "method": "",
                                                           "quality": "ok"}], "covered": True}, False))


def _settle(o, tid, mid):
    for _ in range(150):
        ms = o.get(f"{A}/threads/{tid}").json()["messages"]
        m = next((x for x in ms if x["id"] == mid), None)
        if m and m["meta"].get("status") != "running": return ms, m
        time.sleep(0.1)
    return ms, m


def test_u02_typed_stop_during_a_running_turn_stops_it(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, _m = turn(o, "What should I fix first in my business?")
    _slow(monkeypatch)
    mid = o.post(f"{A}/threads/{tid}/messages", json={"text": "What's a good show-up rate?"}).json()["message_id"]
    time.sleep(0.6)
    r = o.post(f"{A}/threads/{tid}/messages", json={"text": "STOP"})
    assert r.status_code == 200, r.text
    ms, m = _settle(o, tid, mid)
    assert m["meta"]["status"] == "stopped" and "word300" not in m["text"]
    # B-03 (2 Dec 2026): STOP is a short turn of its own that replies "Stopped." (agent.post_message, E-04). Waiting only for the stopped
    # turn read that reply while it was still running (3 of 24 local runs). Wait for it too; nothing may be left running afterwards.
    ms, _stop_reply = _settle(o, tid, r.json()["message_id"])
    assert not any(x["meta"].get("status") == "running" for x in ms if x["role"] == "assistant")
    print("STOP_REPLY", [x["text"][:80] for x in ms[-2:]])


def test_u02_square_stop_control_calls_the_stop_route(monkeypatch):
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "Agent.tsx").read_text(encoding="utf-8")
    assert "/messages/${r.id}/stop" in src and "stopRun" in src


# The browser tests (U-01, U-10, U-15) are in tests/test_cm_add_c87_ub_u01_*.py and tests/test_cm_add_c87_ub_browser.py (B-03).
