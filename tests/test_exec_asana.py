"""Asana area: task/comment are write-gated with Asana's {"data": ...} envelope; workspaces list is a read."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("asana", {"token": "as_secret"}, live=True, area="asana")


def test_create_task_waits_then_posts(net):
    net.on("GET", "app.asana.com/api/1.0/tasks/55", {"data": {"gid": "55", "permalink_url": "https://app.asana.com/0/1/55"}})   # Phase H: read back before "done"
    net.on("POST", "app.asana.com/api/1.0/tasks", {"data": {"gid": "55", "permalink_url": "https://app.asana.com/0/1/55"}})
    with tenancy.use(_t()):
        a = hub.propose("asana", "create_task", {"project_id": "1201", "name": "Send proposal", "notes": "For Sam", "due_on": "2026-11-20"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["task_id"] == "55" and d["result"]["confirmed"] is True and d["result"]["link"] == "https://app.asana.com/0/1/55"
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


def test_update_task_and_create_project(net):
    net.on("GET", "/api/1.0/tasks/55", {"data": {"gid": "55", "completed": True, "permalink_url": "https://app.asana.com/0/1/55"}})   # Phase H: read back before "done"
    net.on("GET", "/api/1.0/projects/88", {"data": {"gid": "88", "permalink_url": "https://app.asana.com/0/88"}})
    net.on("PUT", "/api/1.0/tasks/55", {"data": {"gid": "55", "completed": True}})
    net.on("POST", "/api/1.0/projects", {"data": {"gid": "88", "permalink_url": "https://app.asana.com/0/88"}})
    with tenancy.use(_t()):
        a = hub.propose("asana", "update_task", {"task_id": "55", "completed": True, "due_on": "2026-11-21"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        up = hub.decide(a["id"], "approved", OWNER)
        pr = hub.decide(hub.propose("asana", "create_project", {"workspace_id": "9", "name": "Onboarding"}, OWNER)["id"], "approved", OWNER)
        nows = hub.decide(hub.propose("asana", "create_project", {"name": "x"}, OWNER)["id"], "approved", OWNER)
    assert up["status"] == "done" and up["result"] == {"task_id": "55", "completed": True, "confirmed": True, "link": "https://app.asana.com/0/1/55"}
    assert net.calls[0]["method"] == "PUT" and net.calls[0]["json"] == {"data": {"due_on": "2026-11-21", "completed": True}}
    assert pr["status"] == "done" and pr["result"]["project_id"] == "88" and nows["status"] == "failed"
    assert pr["result"]["confirmed"] is True and pr["result"]["link"] == "https://app.asana.com/0/88"
    assert [(c["method"], c["url"].rsplit("/api/1.0", 1)[-1]) for c in net.calls] == [("PUT", "/tasks/55"), ("GET", "/tasks/55"), ("POST", "/projects"), ("GET", "/projects/88")]
    assert [x for x in net.calls if x["url"].endswith("/projects")][0]["json"] == {"data": {"name": "Onboarding", "workspace": "9"}}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("asana", "create_task", {"project_id": "1", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
