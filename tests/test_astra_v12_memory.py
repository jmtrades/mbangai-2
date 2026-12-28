from operator_ai import agent_deep_research, chat_capture, whose_fact, member_memory, agent, client_memory
from operator_ai.areas import clients
from tests.audit596_kit import client, model_off, turn

LAUNCH = "I'm launching a new DEMO fitness coaching offer at £1,800/mo targeting busy founders in London, and I hate pushy sales scripts."
ASK = "What is the current price of my DEMO fitness coaching offer?"


def test_private():
    assert not agent_deep_research.needs_web(ASK)
    assert whose_fact.figures("99€ per month")[0][1] == 99
    assert "#1" in member_memory.plain_title("What is my #1 bottleneck")
    assert not clients._entity_add("Save this DEMO goal to my memory: reach £85k/mo by Q4 2027")
    assert clients._entity_add("Add new DEMO Northstar Mindset Coaching fictional demo no website")
    assert len(chat_capture.facts("I'm launching a £1,800/mo fitness offer for London founders and I hate pushy scripts — write me 3 cold emails")) == 4
    assert not chat_capture.facts("If I were launching my price would be £42")


def test_launch(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        _, m = turn(c, LAUNCH)
        assert "£1,800" in m["text"], m["text"]
        name = c.get("/api/me").json()["user"]["username"]
        assert len(chat_capture.current(name)) >= 3
        turn(c, "Actually I raised my DEMO fitness coaching offer price from £1,800/mo to £2,200/mo.")
        _, m = turn(c, ASK)
        assert "£2,200/mo" in m["text"], m["text"]
        block = member_memory.context_for(name, "Write me 3 ad hooks")["block"]
        for word in ("fitness coaching", "busy founders", "£2,200", "pushy"):
            assert word in block
        turn(c, "Save this DEMO goal to my memory: reach £85k/mo by Q4 2027")
        assert "85k" in str(member_memory.list_(name, ["goal"]))
        assert not any("85k" in x["name"] for x in client_memory.list_clients(name))
    finally:
        c.__exit__(None,None,None)


def test_client_capture():
    from types import SimpleNamespace
    user = {"username":"demo-isolation","role":"owner"}
    cl,_ = client_memory.add(user, "DEMO Fitness", research=False)
    tid = agent.new_thread(user, "DEMO scoped")
    agent.set_for(tid,user,cl["id"])
    chat_capture.capture(SimpleNamespace(tid=tid),user,"Our monthly Google Ads budget is £4,500 and our offer is fitness coaching.",cl["id"])
    assert "£4,500" in chat_capture.recall(user,"What is their budget?",cl["id"])
    assert "fitness coaching" in chat_capture.recall(user,"What do they sell?",cl["id"])
    assert not chat_capture.current(user["username"])
    assert tid not in [r["id"] for r in agent.list_threads(user)]
