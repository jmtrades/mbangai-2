"""monday.com area: GraphQL mutations are write-gated, use variables (no string-built queries), and surface GraphQL errors."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("monday", {"token": "mo_secret"}, live=True, area="monday")


def test_create_item_waits_then_posts_with_variables(net):
    net.on("POST", "api.monday.com/v2", {"data": {"create_item": {"id": "123"}}})
    with tenancy.use(_t()):
        a = hub.propose("monday", "create_item", {"board_id": "456", "name": "Sam \"VIP\"", "column_values": {"status": {"label": "New"}}}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["item_id"] == "123"
    c = net.calls[0]
    assert c["url"] == "https://api.monday.com/v2" and c["headers"]["Authorization"] == "mo_secret"
    assert "create_item" in c["json"]["query"] and "Sam" not in c["json"]["query"]
    assert c["json"]["variables"] == {"board": "456", "name": "Sam \"VIP\"", "cols": json.dumps({"status": {"label": "New"}})}
    assert "mo_secret" not in json.dumps(d)


def test_graphql_error_fails_and_boards_is_read(net):
    net.on("POST", "api.monday.com/v2", {"data": {"boards": [{"id": "1", "name": "Leads"}]}}, {"errors": [{"message": "Item not found"}]})
    with tenancy.use(_t()):
        b = hub.propose("monday", "list_boards", {}, OWNER)
        bad_id = hub.decide(hub.propose("monday", "add_update", {"item_id": "x1", "text": "hi"}, OWNER)["id"], "approved", OWNER)
        err = hub.decide(hub.propose("monday", "add_update", {"item_id": "99", "text": "hi"}, OWNER)["id"], "approved", OWNER)
    assert b["status"] == "done" and b["result"]["boards"] == [{"id": "1", "name": "Leads"}]
    assert bad_id["status"] == "failed" and err["status"] == "failed" and "Item not found" in json.dumps(err)


def test_change_columns_uses_variables(net):
    net.on("POST", "api.monday.com/v2", {"data": {"change_multiple_column_values": {"id": "123"}}})
    with tenancy.use(_t()):
        a = hub.propose("monday", "change_columns", {"board_id": "456", "item_id": "123", "column_values": {"status": {"label": "Done"}}}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
        empty = hub.decide(hub.propose("monday", "change_columns", {"board_id": "456", "item_id": "123"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["item_id"] == "123" and empty["status"] == "failed"
    assert net.calls[0]["json"]["variables"] == {"board": "456", "item": "123", "cols": json.dumps({"status": {"label": "Done"}})}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("monday", "create_item", {"board_id": "1", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
