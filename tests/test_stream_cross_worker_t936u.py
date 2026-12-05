"""t936u (A): the live server runs two worker processes and the live event bus is per process. A chat stream that lands on the worker
NOT running the turn used to replay the empty saved row and say "done" at once, so the reply only appeared after a reload. It now tails
the saved row until the turn really finishes."""
import json
import time

from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_live_fixes_2 import member  # noqa: F401

A = "/api/assistant/agent"


def _events(body):
    return [json.loads(l[6:]) for l in body.splitlines() if l.startswith("data: ")]


def test_stream_from_the_other_worker_waits_for_the_real_reply(member, monkeypatch):
    from operator_ai import agent
    c, _tn = member
    real = agent.run_turn

    def slow(*a, **k):   # the turn is still running when the stream opens, like a real model call
        time.sleep(1.5); return real(*a, **k)
    monkeypatch.setattr(agent, "run_turn", slow)
    j = c.post(f"{A}/threads", json={"text": "Give me 3 hook ideas for a gym"}).json()
    tid, mid = j["id"], j["message_id"]
    with agent._BL:   # this request is served by "the other worker": the turn is not on its live bus
        for k in [k for k in agent._BUS if k[1] == mid]: agent._BUS.pop(k)
    t0 = time.time()
    evs = _events(c.get(f"{A}/threads/{tid}/messages/{mid}/stream").text)
    assert time.time() - t0 > 1.0, "stream said done before the turn finished"
    assert evs and evs[-1]["t"] == "done" and evs[-1].get("status") not in (None, "running"), evs[-3:]
    final = [e for e in evs if e["t"] == "final_text"][-1]["text"]
    m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
    assert m["meta"]["status"] != "running" and final.strip() and final == m["text"], (final[:120], m["text"][:120])


def test_stream_of_a_finished_turn_still_replays_once(member):
    c, _tn = member
    j = c.post(f"{A}/threads", json={"text": "Give me 2 hook ideas for a gym"}).json()
    tid, mid = j["id"], j["message_id"]
    for _ in range(300):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": break
        time.sleep(0.1)
    evs = _events(c.get(f"{A}/threads/{tid}/messages/{mid}/stream").text)
    assert evs[-1]["t"] == "done"
