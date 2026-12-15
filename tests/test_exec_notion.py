"""Notion area: create page / database row and append are write-gated; exact API calls with Notion-Version; no token in results."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

PAGE = "0123456789abcdef0123456789abcdef"


def _t(): return tenant("notion", {"token": "ntn_secret"}, live=True, area="notion")


def test_create_page_waits_then_posts_pages(net):
    net.on("GET", "api.notion.com/v1/pages/P1", {"object": "page", "id": "P1", "url": "https://www.notion.so/p1"})   # Phase H: read back before "done"
    net.on("POST", "api.notion.com/v1/pages", {"id": "P1", "url": "https://www.notion.so/p1"})
    with tenancy.use(_t()):
        a = hub.propose("notion", "create_page", {"page_id": "Plan-" + PAGE, "title": "Week 1 plan", "text": "Goal one\n\nGoal two"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["page_id"] == "P1" and d["result"]["confirmed"] is True and d["result"]["link"] == "https://www.notion.so/p1"
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.notion.com/v1/pages"), ("GET", "https://api.notion.com/v1/pages/P1")]
    assert net.calls[-1]["headers"]["Notion-Version"]
    c = [x for x in net.calls if x["url"].endswith("/v1/pages")][0]
    assert c["headers"]["Authorization"] == "Bearer ntn_secret" and c["headers"]["Notion-Version"]
    assert c["json"]["parent"] == {"page_id": PAGE} and c["json"]["properties"]["title"]["title"][0]["text"]["content"] == "Week 1 plan"
    assert [b["paragraph"]["rich_text"][0]["text"]["content"] for b in c["json"]["children"]] == ["Goal one", "Goal two"]
    assert "ntn_secret" not in json.dumps(d)


def test_database_row_and_query(net):
    net.on("GET", "api.notion.com/v1/pages/R1", {"object": "page", "id": "R1"})   # Phase H: read back before "done"
    net.on("POST", "api.notion.com/v1/pages", {"id": "R1"})
    net.on("POST", f"/v1/databases/{PAGE}/query", {"results": [{"id": "R1", "url": "u"}], "has_more": False})
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("notion", "create_page", {"database_id": PAGE, "title": "Sam Lee", "title_property": "Lead",
                                                             "properties": {"Stage": {"select": {"name": "New"}}}}, OWNER)["id"], "approved", OWNER)
        q = hub.propose("notion", "query_database", {"database_id": PAGE}, OWNER)
    assert d["status"] == "done" and q["status"] == "done" and q["result"]["rows"] == [{"id": "R1", "url": "u"}]
    assert d["result"]["confirmed"] is True and net.urls("GET") == ["https://api.notion.com/v1/pages/R1"]
    body = [x for x in net.calls if x["url"].endswith("/v1/pages")][0]["json"]
    assert body["parent"] == {"database_id": PAGE} and body["properties"]["Lead"]["title"][0]["text"]["content"] == "Sam Lee"
    assert body["properties"]["Stage"] == {"select": {"name": "New"}}


def test_bad_id_fails_without_a_call_and_practice_stays_offline(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("notion", "create_page", {"page_id": "short", "title": "X"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("notion", "append", {"page_id": PAGE, "text": "hello"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
