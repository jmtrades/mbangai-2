"""Live check on b03ed11a (8 Dec 2026), problem 1: chat could add to the member's Notion and Airtable but could not look in either.

New READ actions only (no gate, nothing written, nothing deleted), on permissions the member already granted at Connect:
  Notion    search         titles and links of the pages shared with the integration, optionally by title words
  Airtable  list_tables    the tables of a base            (schema.bases:read)
            list_records   rows of a table, optionally only those holding some words   (data.records:read)
Each is checked through the whole chat router and the tool, with the provider faked. CONTROLLED: no network, no AI."""
import contextlib

import pytest

from operator_ai import agent, agent_integrations as AI, exec_hub as hub, llm, oauth_connect, tenancy, threads
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_k8_integrations_chat import T, _live

TID = 7801


@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


@contextlib.contextmanager
def _ws(cid):
    with tenancy.use(_live(cid)):
        threads.init()
        yield


def _ask(text, aid, tid=TID):
    """The message through the router, then the tool it chose."""
    from operator_ai import agent_exec as X
    p, _how = agent.plan(text, tid, OWNER)
    c = (p.get("calls") or [{}])[0]
    assert c.get("tool") == "area_do" and c.get("area") == aid, (text, c)
    ts = T(text, tid)
    return ts, X.TOOLS["area_do"](ts, 1, c, OWNER)


def _page(title, pid="11111111222233334444555555555555"):
    return {"object": "page", "id": pid, "url": f"https://www.notion.so/{pid}", "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}}}


# ------------------------------------------------------------------------------------------------ the permissions are already there
def test_no_new_permission_is_needed():
    sc = oauth_connect.PROV["airtable"]["scopes"]
    assert "data.records:read" in sc and "schema.bases:read" in sc
    assert "scopes" not in oauth_connect.PROV["notion"]   # Notion: read content is a capability of the integration, not a scope


def test_the_new_actions_are_reads_and_nothing_else_was_added():
    hub.load_areas()
    for aid, ops in (("notion", ("search", "read_page")), ("airtable", ("list_tables", "list_records"))):
        for op in ops: assert hub.AREAS[aid]["ops"][op].get("gate") is None, (aid, op)
    assert set(hub.AREAS["notion"]["ops"]) == {"create_page", "append", "query_database", "search", "read_page"}
    assert set(hub.AREAS["airtable"]["ops"]) == {"list_bases", "list_tables", "list_records", "create_records", "update_records", "upsert_records", "create_table", "create_field"}


# ------------------------------------------------------------------------------------------------ what is being looked for
@pytest.mark.parametrize("text,name,want", [
    ("search my Notion for pages about webinar and list their titles", "notion", "webinar"),
    ("find the launch plan in Notion", "notion", "launch plan"),
    ("pull the launch plan from my Notion", "notion", "launch plan"),
    ("search our Notion workspace for the onboarding checklist", "notion", "onboarding checklist"),
    ("look in my Notion for \"Q1 offer\"", "notion", "Q1 offer"),
    ("what pages are in my Notion?", "notion", ""),
    ("list the titles of the pages in my connected Notion", "notion", ""),
    ("what's in my Notion workspace?", "notion", ""),
    ("can you see my Notion?", "notion", ""),
    ("search my Airtable for John", "air ?table", "John"),
    ("show me the leads in my Airtable", "air ?table", ""),
    ("what's in my Airtable?", "air ?table", ""),
])
def test_the_words_looked_for(text, name, want):
    assert AI._find_words(text, name) == want, text


# ------------------------------------------------------------------------------------------------ Notion
@pytest.mark.parametrize("text,query", [
    ("what pages are in my Notion?", None),
    ("list the titles of the pages in my connected Notion", None),
    ("search my Notion for pages about webinar and list their titles", "webinar"),
    ("find the onboarding checklist in Notion", "onboarding checklist"),
    ("find the launch plan in my Notion", "launch plan"),   # 8 Dec: "pull the launch plan" now reads the page (test_notion_page_reads.py)
])
def test_notion_pages_are_listed(net, text, query):
    net.on("POST", "/v1/search", {"results": [_page("Webinar launch plan"), {"object": "database", "id": "d" * 32, "url": "https://www.notion.so/db", "title": [{"plain_text": "Content calendar"}]}], "has_more": False})
    with _ws("notion"):
        ts, r = _ask(text, "notion")
    assert r["status"] == "done" and r["op"] == "search", r
    sent = [c for c in net.calls if "/v1/search" in c["url"]]
    assert len(sent) == 1 and sent[0]["json"].get("query") == query, sent
    assert [c["method"] for c in net.calls if "notion.com" in c["url"]] == ["POST"] and all(c["url"].endswith("/v1/search") for c in net.calls)   # the search only: no write
    rows = ts.cards("ex_table")[0]["rows"] if ts.cards("ex_table") else []
    said = ts.said[-1]
    assert "Webinar launch plan" in said and "Content calendar" in said and "Nothing was changed" in said, said
    assert not rows or rows[0]["title"] == "Webinar launch plan"
    assert not ts.cards("ex_action")   # a read: no approval card, nothing waiting


def test_notion_nothing_shared_says_how_to_share(net):
    net.on("POST", "/v1/search", {"results": [], "has_more": False})
    with _ws("notion"):
        ts, r = _ask("what's in my Notion workspace?", "notion")
    assert r["status"] == "done" and "Nothing in Notion" in ts.said[-1] and "Share" in ts.said[-1], ts.said


def test_notion_add_a_page_is_still_the_write_path(net):
    with _ws("notion"):
        ts, r = _ask("Add a page called 'MBANG-TEST plan' to my Notion under https://www.notion.so/Plan-11111111222233334444555555555555", "notion")
    assert r["op"] == "create_page" and ts.cards("ex_action")[0]["action"]["status"] == "awaiting" and net.calls == []


# ------------------------------------------------------------------------------------------------ Airtable
def _airtable(net, tables=("Leads",)):
    net.on("GET", "/meta/bases/appMBANGTEST0001/tables", {"tables": [{"id": f"tbl{i}", "name": n, "fields": [{"id": "f1", "name": "Name"}, {"id": "f2", "name": "Email"}]} for i, n in enumerate(tables)]})
    net.on("GET", "/meta/bases", {"bases": [{"id": "appMBANGTEST0001", "name": "CRM", "permissionLevel": "create"}]})
    net.on("GET", "/appMBANGTEST0001/", {"records": [{"id": "rec1", "fields": {"Name": "John Smith", "Email": "john@example.invalid", "Tags": ["warm", "uk"]}},
                                                      {"id": "rec2", "fields": {"Name": "Ada Jones", "Email": "ada@example.invalid"}}]})


def _only_reads(net):
    assert net.calls and all(c["method"] == "GET" for c in net.calls), [(c["method"], c["url"]) for c in net.calls]


def test_airtable_whats_in_it_lists_the_tables(net):
    _airtable(net, ("Leads", "Clients"))
    with _ws("airtable"):
        ts, r = _ask("what's in my Airtable?", "airtable")
    assert r["status"] == "done" and r["op"] == "list_tables" and "Leads" in ts.said[-1] and "Clients" in ts.said[-1], (r, ts.said)
    _only_reads(net)


def test_airtable_rows_of_a_named_table(net):
    _airtable(net, ("Leads", "Clients"))
    with _ws("airtable"):
        ts, r = _ask("show me the Leads table in my Airtable", "airtable")
    assert r["status"] == "done" and r["op"] == "list_records", r
    assert any("/appMBANGTEST0001/Leads?" in u for u in net.urls("GET")), net.urls()
    rows = ts.cards("ex_table")[0]["rows"]
    assert [x["Name"] for x in rows] == ["John Smith", "Ada Jones"] and rows[0]["Tags"] == "warm, uk"
    assert "2 row(s)" in ts.said[-1] and "Nothing was changed" in ts.said[-1]
    _only_reads(net)


def test_airtable_search_uses_the_only_table_and_keeps_matching_rows(net):
    _airtable(net)
    with _ws("airtable"):
        ts, r = _ask("search my Airtable for John", "airtable")
    assert r["status"] == "done" and r["op"] == "list_records", (r, ts.said)
    assert [x["Name"] for x in ts.cards("ex_table")[0]["rows"]] == ["John Smith"] and "john" in ts.said[-1].lower()
    _only_reads(net)


def test_airtable_search_asks_which_table_and_takes_the_answer(net):
    _airtable(net, ("Leads", "Clients"))
    with _ws("airtable"):
        ts, r = _ask("search my Airtable for John", "airtable")
        assert r["status"] == "ask" and "Which table" in ts.said[-1], (r, ts.said)
        ts, r = _ask("Leads", "airtable")
    assert r["status"] == "done" and r["op"] == "list_records" and [x["Name"] for x in ts.cards("ex_table")[0]["rows"]] == ["John Smith"], (r, ts.said)
    assert any("/appMBANGTEST0001/Leads?" in u for u in net.urls("GET"))
    _only_reads(net)


def test_airtable_bases_and_add_a_row_are_unchanged(net):
    _airtable(net)
    with _ws("airtable"):
        ts, r = _ask("list my Airtable bases", "airtable")
        assert r["op"] == "list_bases" and "CRM" in ts.said[-1]
        ts, r = _ask("Add a row called 'MBANG-TEST lead' to table Leads in my Airtable", "airtable")
    assert r["op"] == "create_records" and ts.cards("ex_action")[0]["action"]["status"] == "awaiting"
    _only_reads(net)   # the row waits for the owner's tap: nothing was written


def test_practice_mode_never_calls_the_provider(net):
    from tests.exec_fakes import tenant
    from operator_ai import agent_exec as X
    with tenancy.use(tenant(practice=True)):
        for aid, text in (("notion", "what pages are in my Notion?"), ("airtable", "show me the rows in my Airtable")):
            ts = T(text, TID); r = X.TOOLS["area_do"](ts, 1, {"area": aid}, OWNER)
            assert r["status"] == "done", (aid, r, ts.said)
    assert net.calls == []
