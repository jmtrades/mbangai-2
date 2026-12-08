"""Live check on b03ed11a (8 Dec 2026): two messages got the 120-credit live-web dialog that should never have.

1  An off-topic question ("What is the weather forecast on Mars this week?") is answered by the free off-topic redirect before any
   route runs, so it is never quoted or confirmed as a web search.
2  A request about the member's OWN connected tool ("search my Notion for pages about webinar…") is that tool's read, not a web
   search: no web quote, and the router sends it to the connector, not to web research.
A question ABOUT a product, or one that asks for the web by name, is still a web search with the dialog. CONTROLLED: no network, no AI."""
import pytest

from operator_ai import agent_deep_research as adr, chat_quote, cost_confirm, llm, off_topic
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_live_fixes_3_web_quote import ws, _set_balance  # noqa: F401

MARS = "What is the weather forecast on Mars this week?"
NOTION = "search my Notion for pages about webinar and list their titles"
META = "Search the web: what changed in Meta's ad policies for coaching and business-opportunity offers in the last month?"

OWN_TOOL = [
    NOTION,
    "find the launch plan in Notion",
    "search my Airtable for John",
    "look up the Leads table in my Airtable",
    "search our Notion workspace for the onboarding checklist",
]
STILL_WEB = [
    META,
    "What's the latest OpenAI news this week?",
    "search the web for Notion alternatives",
    "google Airtable pricing",
    "What did Notion announce today?",
]


# ------------------------------------------------------------------------------------------------ 1: off-topic
def test_off_topic_question_is_not_quoted_as_a_web_search(ws):
    assert off_topic.is_off_topic(MARS)
    q = chat_quote.quote(MARS)
    assert not q.get("web") and q["credits_max"] == chat_quote._cap(), q


def test_off_topic_question_gets_no_cost_dialog(ws):
    _set_balance(1000)
    assert chat_quote.confirm_web(MARS) is None


def test_off_topic_question_is_not_refused_for_a_short_balance(ws):
    """Before the fix a member with under 120 credits was told to top up for a question that costs nothing."""
    _set_balance(50)
    assert chat_quote.confirm_web(MARS) is None


# ------------------------------------------------------------------------------------------------ 2: the member's own connected tool
@pytest.mark.parametrize("text", OWN_TOOL)
def test_own_connected_tool_is_not_a_web_search(text):
    assert adr.own_tool(text) and not adr.needs_web(text), text


@pytest.mark.parametrize("text", OWN_TOOL)
def test_own_connected_tool_gets_no_cost_dialog(ws, text):
    _set_balance(1000)
    q = chat_quote.quote(text)
    assert not q.get("web"), q
    assert chat_quote.confirm_web(text) is None


@pytest.mark.parametrize("text,aid", [(NOTION, "notion"), ("search my Airtable for John", "airtable")])
def test_router_sends_a_search_of_a_connected_tool_to_that_tool(net, monkeypatch, text, aid):
    """The whole chat router, not the connector route alone: it used to answer with web research."""
    from operator_ai import agent, exec_hub as hub, tenancy
    monkeypatch.setattr(llm, "available", lambda: False)
    with tenancy.use(tenant(practice=False)):
        hub.load_areas()
        p, _how = agent.plan(text, None, OWNER)
    calls = p.get("calls") or []
    assert calls and calls[0].get("tool") == "area_do" and calls[0].get("area") == aid, p


# ------------------------------------------------------------------------------------------------ a real web ask still asks first
@pytest.mark.parametrize("text", STILL_WEB)
def test_real_web_questions_are_still_web_searches(text):
    assert not adr.own_tool(text) and adr.needs_web(text), text


def test_real_web_question_still_gets_the_dialog(ws):
    _set_balance(1000)
    with pytest.raises(cost_confirm.ConfirmCost) as e:
        chat_quote.confirm_web(META)
    b = e.value.body()
    assert b["code"] == "confirm_cost" and b["credits"] == 120 and b["balance_after"] == 880, b
