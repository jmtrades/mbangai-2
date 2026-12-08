"""Live check on b03ed11a (8 Dec 2026): chat and the member's connected Notion / Airtable.

2  Questions about the member's OWN tool that never reached it: "list the titles of the pages in my connected Notion" asked what
   they meant; "what's in my Notion workspace?", "can you see my Notion?" and "what's in my Airtable?" got a paid model answer
   saying it could not access the tool. They now go to that tool.
3  The tool forgot its own question: "add a row to my Airtable" asked "Which table in CRM?", and the reply (which names no tool) was
   routed as a new message, to the in-app pipeline or an outreach build. The very next message of that chat now goes back to the
   tool, joined to the first ask. A cancel, a new question or a message for another tool is not an answer.
Every route is checked through the whole chat router. CONTROLLED: no network, no AI."""
import contextlib
import json

import pytest

from operator_ai import agent, agent_integrations as AI, exec_hub as hub, llm, tenancy, threads
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_k8_integrations_chat import T, _live

TID = 7701
ASK = "add a row to my Airtable for John Smith"


@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


def _call(text, tid=None):
    p, _how = agent.plan(text, tid, OWNER)
    return (p.get("calls") or [{}])[0]


# ------------------------------------------------------------------------------------------------ 2: phrasings that missed the tool
@pytest.mark.parametrize("text,aid", [
    ("list the titles of the pages in my connected Notion", "notion"),
    ("what pages are in my Notion?", "notion"),
    ("what's in my Notion workspace?", "notion"),
    ("can you see my Notion?", "notion"),
    ("what's in my Airtable?", "airtable"),
    ("show me what's in our Airtable base", "airtable"),
])
def test_question_about_own_tool_goes_to_that_tool(net, text, aid):
    with tenancy.use(tenant(practice=False)):
        hub.load_areas()
        c = _call(text)
    assert c.get("tool") == "area_do" and c.get("area") == aid, (text, c)


@pytest.mark.parametrize("text", [
    "write a caption about Notion",
    "what is Notion?",
    "is Airtable better than Notion?",
    "give me ideas for my Notion template business",
])
def test_talk_about_a_product_is_not_sent_to_the_tool(net, text):
    with tenancy.use(tenant(practice=False)):
        hub.load_areas()
        c = _call(text)
    assert c.get("tool") != "area_do", (text, c)


# ------------------------------------------------------------------------------------------------ 3: the tool remembers its question
@contextlib.contextmanager
def _ws(net):
    """A workspace with Airtable connected and live (one base, CRM) and the chat tables the router reads for a real chat id."""
    _airtable(net)
    with tenancy.use(_live("airtable")):
        threads.init()
        yield


def _airtable(net):
    net.on("GET", "/meta/bases", {"bases": [{"id": "appMBANGTEST0001", "name": "CRM", "permissionLevel": "create"}]})


def _do(text, call, tid=TID):
    from operator_ai import agent_exec as X
    ts = T(text, tid)
    r = X.TOOLS["area_do"](ts, 1, call, OWNER)
    return ts, r


def _asked(net):
    """The first ask, through the router and the tool: it ends on 'Which table in CRM?'."""
    c = _call(ASK, TID)
    assert c.get("tool") == "area_do" and c.get("area") == "airtable", c
    ts, r = _do(ASK, c)
    assert r["status"] == "ask" and "Which table in CRM" in ts.said[-1], (r, ts.said)
    return ts


@pytest.mark.parametrize("reply", ["Leads", "the Leads table", "add John Smith john@example.com to the Leads table", "add a row to the CRM base, table Leads"])
def test_reply_to_which_table_goes_back_to_airtable(net, reply):
    with _ws(net):
        _asked(net)
        c = _call(reply, TID)
        assert c.get("tool") == "area_do" and c.get("area") == "airtable" and c.get("carry") == ASK, (reply, c)
        ts, r = _do(reply, c)
        assert ts.user_text == reply   # the turn's own text is put back
        # the table is now known, so the next thing it needs is the row's name: never the pipeline, never a build
        assert r["status"] == "ask" and "called" in ts.said[-1] and r.get("area") == "airtable", (r, ts.said)


def test_two_answers_in_a_row_make_the_row(net):
    with _ws(net):
        _asked(net)
        _do("Leads", _call("Leads", TID))
        c = _call("John Smith", TID)
        assert c.get("tool") == "area_do" and c.get("area") == "airtable", c
        ts, r = _do("John Smith", c)
    a = ts.cards("ex_action")[0]["action"]
    assert r["op"] == "create_records" and a["area"] == "airtable" and a["status"] == "awaiting", r
    assert "Leads" in a["summary"]["text"] and "John Smith" in json.dumps(a), a


def test_only_the_very_next_message_is_the_answer(net):
    with _ws(net):
        _asked(net)
        assert _call("what should I post on Instagram today?", TID).get("tool") != "area_do"
        assert AI.ask_get(TID) is None
        assert _call("Leads", TID).get("area") != "airtable"


@pytest.mark.parametrize("reply", ["never mind", "cancel that", "no thanks", "ok thanks", "yes","add it to my Notion instead", "write me a caption for the launch"])
def test_a_cancel_or_a_different_ask_is_not_the_answer(net, reply):
    with _ws(net):
        _asked(net)
        c = _call(reply, TID)
    assert not (c.get("tool") == "area_do" and c.get("area") == "airtable"), (reply, c)


def test_after_the_menu_only_a_request_comes_back(net):
    """'What's in my Asana?' shows what it can do there; small talk after it is not a request, 'list the workspaces' is.
    (Airtable and Notion now answer that question with a real read, so the menu is checked on a tool that has no such read.)"""
    with tenancy.use(_live("asana")):
        threads.init()
        for reply, back in (("lovely weather today", False), ("list the workspaces", True)):
            ts, r = _do("what's in my Asana?", {"tool": "area_do", "area": "asana"})
            assert r["status"] == "menu", r
            c = _call(reply, TID)
            assert (c.get("tool") == "area_do" and c.get("area") == "asana") is back, (reply, c)


def test_another_chat_does_not_get_the_question(net):
    with _ws(net):
        _asked(net)
        assert _call("Leads", TID + 1).get("area") != "airtable"
        assert AI.ask_get(TID) is not None


def test_an_old_question_is_dropped(net, monkeypatch):
    with _ws(net):
        _asked(net)
        real = AI.time.time
        monkeypatch.setattr(AI.time, "time", lambda: real() + AI.ASK_TTL_S + 5)
        assert AI.ask_get(TID) is None and _call("Leads", TID).get("area") != "airtable"
