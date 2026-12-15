"""ClickUp area: task/comment/update/list writes are write-gated with the exact API shape; workspaces list is a read."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("clickup", {"token": "pk_secret"}, live=True, area="clickup")


def test_create_task_waits_then_posts(net):
    net.on("GET", "api.clickup.com/api/v2/task/t1", {"id": "t1", "url": "https://app.clickup.com/t/t1"})   # Phase H: read back before "done"
    net.on("POST", "api.clickup.com/api/v2/list/901/task", {"id": "t1", "url": "https://app.clickup.com/t/t1"})
    with tenancy.use(_t()):
        a = hub.propose("clickup", "create_task", {"list_id": "901", "name": "Call Sam back", "description": "Re: proposal", "priority": 2}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["task_id"] == "t1" and d["result"]["confirmed"] is True and d["result"]["link"] == "https://app.clickup.com/t/t1"
    c = net.calls[0]
    assert c["method"] == "POST" and c["url"] == "https://api.clickup.com/api/v2/list/901/task" and c["headers"]["Authorization"] == "Bearer pk_secret"
    assert c["json"] == {"name": "Call Sam back", "markdown_description": "Re: proposal", "priority": 2}
    assert "pk_secret" not in json.dumps(d)


def test_comment_validation_and_workspaces_read(net):
    net.on("GET", "/api/v2/team", {"teams": [{"id": "9", "name": "Agency"}]})
    net.on("GET", "/api/v2/task/abc123/comment", {"comments": [{"id": "76"}, {"id": "77"}]})   # Phase H: read back before "done"
    net.on("POST", "/api/v2/task/abc123/comment", {"id": 77})
    with tenancy.use(_t()):
        w = hub.propose("clickup", "list_workspaces", {}, OWNER)
        bad = hub.decide(hub.propose("clickup", "comment", {"task_id": "../x", "text": "hi"}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("clickup", "comment", {"task_id": "abc123", "text": "Done"}, OWNER)["id"], "approved", OWNER)
    assert w["status"] == "done" and w["result"]["workspaces"] == [{"id": "9", "name": "Agency"}]
    assert bad["status"] == "failed" and ok["status"] == "done" and ok["result"]["comment_id"] == 77 and ok["result"]["confirmed"] is True
    assert [x for x in net.calls if x["method"] == "POST"][0]["json"] == {"comment_text": "Done", "notify_all": False}
    assert len(net.urls("POST")) == 1 and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"] == "https://api.clickup.com/api/v2/task/abc123/comment"


def test_update_task_status_assignees_and_create_list(net):
    net.on("GET", "/api/v2/task/abc123", {"id": "abc123", "status": {"status": "complete"}, "url": "https://app.clickup.com/t/abc123"})   # Phase H: read back before "done"
    net.on("GET", "/api/v2/list/L1", {"id": "L1", "name": "Onboarding"})
    net.on("PUT", "/api/v2/task/abc123", {"id": "abc123", "status": {"status": "complete"}})
    net.on("POST", "/api/v2/space/55/list", {"id": "L1"})
    with tenancy.use(_t()):
        a = hub.propose("clickup", "update_task", {"task_id": "abc123", "status": "complete", "assign": [7], "unassign": [8]}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        up = hub.decide(a["id"], "approved", OWNER)
        empty = hub.decide(hub.propose("clickup", "update_task", {"task_id": "abc123"}, OWNER)["id"], "approved", OWNER)
        ls = hub.decide(hub.propose("clickup", "create_list", {"space_id": "55", "name": "Onboarding"}, OWNER)["id"], "approved", OWNER)
    assert up["status"] == "done" and up["result"] == {"task_id": "abc123", "status": "complete", "confirmed": True, "link": "https://app.clickup.com/t/abc123"}
    assert net.calls[0]["method"] == "PUT" and net.calls[0]["json"] == {"status": "complete", "assignees": {"add": [7], "rem": [8]}}
    assert empty["status"] == "failed" and ls["status"] == "done" and ls["result"]["list_id"] == "L1" and ls["result"]["confirmed"] is True
    assert [(c["method"], c["url"].rsplit("/api/v2", 1)[-1]) for c in net.calls] == [("PUT", "/task/abc123"), ("GET", "/task/abc123"), ("POST", "/space/55/list"), ("GET", "/list/L1")]


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("clickup", "create_task", {"list_id": "901", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
