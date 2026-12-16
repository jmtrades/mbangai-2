"""Vimeo area: an upload is a write-gated pull upload that starts private; making it public is send-gated; delete change-gated.
Offline (exec_fakes)."""
import json
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})


def _t(): return tenant("vimeo", {"token": "vm_user"}, live=True, area="vimeo")


def test_upload_is_private_pull_upload(net):
    net.on("GET", "api.vimeo.com/videos/76543", {"uri": "/videos/76543", "link": "https://vimeo.com/76543", "privacy": {"view": "nobody"}})   # Phase H: read back before "done"
    net.on("POST", "api.vimeo.com/me/videos", {"uri": "/videos/76543", "link": "https://vimeo.com/76543", "upload": {"status": "in_progress"}})
    with tenancy.use(_t()):
        a = hub.propose("vimeo", "upload_video", {"url": "https://cdn.example.com/vsl.mp4", "title": "VSL v2"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["video_id"] == "76543" and d["result"]["privacy"] == "nobody"
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://vimeo.com/76543"
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.vimeo.com/me/videos"), ("GET", "https://api.vimeo.com/videos/76543")]
    c = net.calls[0]
    assert c["method"] == "POST" and c["headers"]["Authorization"] == "Bearer vm_user" and c["json"]["upload"] == {"approach": "pull", "link": "https://cdn.example.com/vsl.mp4"}
    assert c["json"]["privacy"] == {"view": "nobody"} and "vm_user" not in json.dumps(d)


def test_publish_is_send_gated(net):
    net.on("GET", "api.vimeo.com/videos/76543", {"uri": "/videos/76543", "link": "https://vimeo.com/76543", "privacy": {"view": "anybody"}})   # Phase H: read back before "done"
    net.on("PATCH", "api.vimeo.com/videos/76543", {})
    with tenancy.use(_t()):
        a = hub.propose("vimeo", "publish_video", {"video_id": "76543"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[0]["json"] == {"privacy": {"view": "anybody"}}
    assert d["result"] == {"video_id": "76543", "privacy": "anybody", "confirmed": True, "link": "https://vimeo.com/76543"}
    assert [(x["method"], x["url"]) for x in net.calls] == [("PATCH", "https://api.vimeo.com/videos/76543"), ("GET", "https://api.vimeo.com/videos/76543")]


def test_http_link_refused_before_any_call(net):
    with tenancy.use(_t()):
        d = hub.decide(hub.propose("vimeo", "upload_video", {"url": "http://insecure.example.com/a.mp4"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("vimeo", "upload_video", {"url": "https://cdn.example.com/a.mp4"}, OWNER)["id"], "approved", OWNER)["status"] == "done"
    assert not net.calls
