"""Figma area: a comment is send-gated (collaborators are notified); export is a read that returns Figma's image links; a file
link is accepted in place of a key. Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

LINK = "https://www.figma.com/design/AbCdEf1234567890/Funnel?node-id=12-34"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})


def _t(): return tenant("figma", {"token": "fg_user"}, live=True, area="figma")


def test_comment_is_send_gated_and_pins_to_node(net):
    net.on("GET", "api.figma.com/v1/files/AbCdEf1234567890/comments", {"comments": [{"id": "776"}, {"id": "777"}]})   # Phase H: read back before "done"
    net.on("POST", "api.figma.com/v1/files/AbCdEf1234567890/comments", {"id": "777"})
    with tenancy.use(_t()):
        a = hub.propose("figma", "post_comment", {"file_key": LINK, "message": "Swap the hero headline", "node_id": "12-34"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"comment_id": "777", "file_key": "AbCdEf1234567890", "confirmed": True}
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.figma.com/v1/files/AbCdEf1234567890/comments"), ("GET", "https://api.figma.com/v1/files/AbCdEf1234567890/comments")]
    c = net.calls[0]
    assert c["method"] == "POST" and c["headers"]["Authorization"] == "Bearer fg_user" and c["json"]["client_meta"]["node_id"] == "12:34" and "fg_user" not in json.dumps(d)


def test_export_is_read_only(net):
    net.on("GET", "api.figma.com/v1/images/AbCdEf1234567890", {"err": None, "images": {"12:34": "https://figma-alpha-api.s3.amazonaws.com/images/x.png"}})
    with tenancy.use(_t()):
        r = hub.propose("figma", "export_nodes", {"file_key": LINK, "node_ids": ["12:34"], "format": "png"}, OWNER)
    assert r["status"] == "done" and r["result"]["images"]["12:34"].startswith("https://") and net.calls[0]["params"]["ids"] == "12:34"


def test_dev_resource_write_gated(net):
    net.on("GET", "api.figma.com/v1/files/AbCdEf1234567890/dev_resources", {"dev_resources": [{"id": "dr1", "node_id": "12:34"}]})   # Phase H: read back before "done"
    net.on("POST", "api.figma.com/v1/dev_resources", {"links_created": [{"id": "dr1"}], "errors": []})
    with tenancy.use(_t()):
        a = hub.propose("figma", "add_dev_resource", {"file_key": LINK, "node_id": "12:34", "url": "https://mbangai.com/spec"}, OWNER)
        assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["dev_resource_id"] == "dr1" and d["result"]["confirmed"] is True
    assert net.calls[-1]["method"] == "GET" and net.calls[-1]["url"] == "https://api.figma.com/v1/files/AbCdEf1234567890/dev_resources" and net.calls[-1]["params"] == {"node_ids": "12:34"}
    assert len(net.urls("POST")) == 1


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("figma", "post_comment", {"file_key": LINK, "message": "hi"}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
