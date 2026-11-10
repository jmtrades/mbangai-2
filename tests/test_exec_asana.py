"""Asana area: task/comment are write-gated with Asana's {"data": ...} envelope; workspaces list is a read."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("asana", {"token": "as_secret"}, live=True, area="asana")


def test_create_task_waits_then_posts(net):
    net.on("POST", "app.asana.com/api/1.0/tasks", {"data": {"gid": "55", "permalink_url": "https://app.asana.com/0/1/55"}})
    with tenancy.use(_t()):
        a = hub.propose("asana", "create_task", {"project_id": "1201", "name": "Send proposal", "notes": "For Sam", "due_on": "2026-11-20"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["task_id"] == "55"
    c = net.calls[0]
    assert c["url"] == "https://app.asana.com/api/1.0/tasks" and c["headers"]["Authorization"] == "Bearer as_secret"
    assert c["json"] == {"data": {"name": "Send proposal", "projects": ["1201"], "notes": "For Sam", "due_on": "2026-11-20"}}
    assert "as_secret" not in json.dumps(d)


def test_comment_needs_numeric_id_and_workspaces_read(net):
    net.on("GET", "/api/1.0/workspaces", {"data": [{"gid": "9", "name": "Agency"}]})
    net.on("POST", "/api/1.0/tasks/55/stories", {"data": {"gid": "77"}})
    with tenancy.use(_t()):
        w = hub.propose("asana", "list_workspaces", {}, OWNER)
        bad = hub.decide(hub.propose("asana", "comment", {"task_id": "abc", "text": "hi"}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("asana", "comment", {"task_id": "55", "text": "Done"}, OWNER)["id"], "approved", OWNER)
    assert w["status"] == "done" and w["result"]["workspaces"] == [{"gid": "9", "name": "Agency"}]
    assert bad["status"] == "failed" and ok["status"] == "done" and ok["result"]["comment_id"] == "77"
    assert [x for x in net.calls if x["method"] == "POST"][0]["json"] == {"data": {"text": "Done"}}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("asana", "create_task", {"project_id": "1", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
