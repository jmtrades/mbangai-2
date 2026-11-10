"""Dropbox area: upload/share are write-gated; upload never overwrites (mode add + autorename); paths refuse '..'."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("dropbox", {"token": "db_secret"}, live=True, area="dropbox")


def test_upload_waits_then_posts_without_overwrite(net):
    net.on("POST", "content.dropboxapi.com/2/files/upload", {"path_display": "/Clients/Sam/notes.txt", "id": "id:1"})
    with tenancy.use(_t()):
        a = hub.propose("dropbox", "upload", {"path": "/Clients/Sam/notes.txt", "content": "Call recap"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["path"] == "/Clients/Sam/notes.txt"
    c = net.calls[0]
    assert c["headers"]["Authorization"] == "Bearer db_secret" and c["data"] == b"Call recap"
    assert json.loads(c["headers"]["Dropbox-API-Arg"]) == {"path": "/Clients/Sam/notes.txt", "mode": "add", "autorename": True, "mute": False}
    assert "db_secret" not in json.dumps(d)


def test_paths_validated_list_is_read_and_share_is_viewer(net):
    net.on("POST", "/2/files/list_folder", {"entries": [{".tag": "file", "name": "a.txt", "path_display": "/a.txt"}]})
    net.on("POST", "/2/sharing/create_shared_link_with_settings", {"url": "https://www.dropbox.com/s/x"})
    with tenancy.use(_t()):
        ls = hub.propose("dropbox", "list_folder", {}, OWNER)
        bad = hub.decide(hub.propose("dropbox", "upload", {"path": "/a/../b.txt", "content": "x"}, OWNER)["id"], "approved", OWNER)
        sh = hub.decide(hub.propose("dropbox", "share_link", {"path": "/a.txt"}, OWNER)["id"], "approved", OWNER)
    assert ls["status"] == "done" and ls["result"]["entries"][0]["name"] == "a.txt"
    assert [x for x in net.calls if x["url"].endswith("/list_folder")][0]["json"]["path"] == ""
    assert bad["status"] == "failed" and sh["status"] == "done" and sh["result"]["url"].startswith("https://www.dropbox.com/")
    assert [x for x in net.calls if "shared_link" in x["url"]][0]["json"]["settings"]["access"] == "viewer"


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("dropbox", "upload", {"path": "/x.txt", "content": "x"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
