"""Per-action automation settings (automation.py): internal kinds can be 'ask' or 'auto'; anything outward (send/post/book/spend/money)
is locked to approval and refuses to be switched. 'Ask me first' really pauses the chat until the owner says go."""
from operator_ai import automation as AU, agent, db, exec_hub as hub
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

def test_view_defaults_and_locks():
    o = client("owner")
    v = o.get("/api/office/automation").json()
    assert {r["id"] for r in v["internal"]} == {"draft", "research", "schedule", "build"}
    assert all(r["mode"] in ("auto", "ask") for r in v["internal"])
    assert {r["id"] for r in v["locked"]} == {"send", "post", "book", "spend", "money"}
    assert all(r["locked"] and r["mode"] == "approval" and "Locked to approval" in r["why"] for r in v["locked"])
    for k in ("send", "post", "book", "spend", "money"):
        r = o.put(f"/api/office/automation/{k}", json={"mode": "auto"}); assert r.status_code == 403, k
    assert o.put("/api/office/automation/nope", json={"mode": "auto"}).status_code == 404
    assert o.put("/api/office/automation/research", json={"mode": "sometimes"}).status_code == 400

def test_every_outward_tool_is_locked_and_never_asks_or_autoruns():
    for tool, kind in AU.TOOL_KIND.items():
        if kind in AU.LOCKED:
            assert AU.mode(kind) == "approval"
            assert AU.needs_ask([{"tool": tool}]) == []          # the approval queue holds these, not the chat
    for aid in list(hub.AREAS):
        assert hub.standing(aid)["on"] is False                  # no standing (automatic) permission anywhere

def test_ask_first_pauses_until_go(monkeypatch):
    _no_ai(monkeypatch); o = client("owner"); ran = []
    def fake_research(turn_, sid, c, user):
        ran.append(c); turn_.step(sid, status="done", label="Researched"); turn_.say("Here's what I found."); return {"tool": "research", "final": True}
    monkeypatch.setitem(agent.TOOLS, "research", fake_research)
    monkeypatch.setattr(agent, "plan", lambda text, tid, user: ({"action": "tools", "calls": [{"tool": "research", "q": text}]}, "rules"))
    try:
        assert o.put("/api/office/automation/research", json={"mode": "ask"}).json()["mode"] == "ask"
        tid, m = turn(o, "Dig into what busy dads struggle with")
        assert ran == [] and "ask me first" in m["text"] and "Nothing has run yet" in m["text"]
        tid, m = turn(o, "Not now", tid)
        assert ran == [] and "dropped" in m["text"]
        tid, m = turn(o, "Dig into what busy dads struggle with", tid); assert ran == []
        tid, m = turn(o, "Go ahead", tid)
        assert len(ran) == 1 and ran[0]["q"] == "Dig into what busy dads struggle with" and "found" in m["text"]
        assert o.put("/api/office/automation/research", json={"mode": "auto"}).json()["mode"] == "auto"
        tid, m = turn(o, "Dig into gym habits", tid); assert len(ran) == 2
        n = 0
        for d in {str(db.DB), str(db.DEMO_DB)}:                  # the demo owner's audit lands in whichever DB that request used
            with db.use(d): n += db.q("SELECT COUNT(*) n FROM audit WHERE action='automation_set' AND target='research'", one=True)["n"]
        assert n >= 2
    finally:
        o.put("/api/office/automation/research", json={"mode": "auto"})
