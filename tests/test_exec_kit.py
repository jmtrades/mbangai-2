"""Kit area: subscriber create and broadcast draft are write-gated (draft has no send time); send is send-gated."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("kit", {"token": "kit_secret"}, live=True, area="kit")


def test_subscriber_create_and_broadcast_draft_then_send(net):
    net.on("POST", "api.kit.com/v4/subscribers", {"subscriber": {"id": 5, "state": "active"}})
    net.on("POST", "api.kit.com/v4/broadcasts", {"broadcast": {"id": 77}})
    net.on("PUT", "api.kit.com/v4/broadcasts/77", {"broadcast": {"id": 77, "send_at": "2026-11-10T12:00:00Z"}})
    net.on("GET", "api.kit.com/v4/subscribers/5", {"subscriber": {"id": 5, "state": "active"}})   # Phase H: read back before "done"
    net.on("GET", "api.kit.com/v4/broadcasts/77", {"broadcast": {"id": 77, "send_at": None}}, {"broadcast": {"id": 77, "send_at": "2026-11-10T12:00:00Z"}})   # first the draft, then the scheduled one
    with tenancy.use(_t()):
        a = hub.propose("kit", "upsert_subscriber", {"email": "sam@example.com", "first_name": "Sam"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        sb = hub.decide(a["id"], "approved", OWNER)
        br = hub.decide(hub.propose("kit", "create_broadcast", {"subject": "News", "content": "<p>Hi</p>", "tag_id": "12"}, OWNER)["id"], "approved", OWNER)
        s = hub.propose("kit", "send_broadcast", {"broadcast_id": "77"}, OWNER); assert s["status"] == "awaiting"
        sd = hub.decide(s["id"], "approved", OWNER)
    assert sb["result"] == {"subscriber_id": 5, "state": "active", "confirmed": True} and br["result"]["broadcast_id"] == 77 and sd["status"] == "done"
    assert sb["status"] == "done" and br["status"] == "done" and sb["result"]["confirmed"] is True and br["result"]["confirmed"] is True and sd["result"]["confirmed"] is True
    V4 = "https://api.kit.com/v4"   # each write is followed by exactly one read-back of the same thing; nothing is sent twice
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{V4}/subscribers"), ("GET", f"{V4}/subscribers/5"), ("POST", f"{V4}/broadcasts"), ("GET", f"{V4}/broadcasts/77"),
                                                            ("PUT", f"{V4}/broadcasts/77"), ("GET", f"{V4}/broadcasts/77")]
    w = [x for x in net.calls if x["method"] != "GET"]; assert len(w) == 3   # the three writes, in the order they were asked for
    assert w[0]["json"] == {"email_address": "sam@example.com", "first_name": "Sam"} and w[0]["headers"]["Authorization"] == "Bearer kit_secret"
    draft = w[1]["json"]
    assert draft["send_at"] is None and draft["public"] is False and draft["subscriber_filter"] == [{"all": [{"type": "tag", "ids": [12]}]}]
    assert w[2]["method"] == "PUT" and w[2]["json"]["send_at"].endswith("Z")
    assert "kit_secret" not in json.dumps(sd)


def test_tag_needs_numeric_id(net):
    net.on("POST", "/v4/tags/12/subscribers", {"subscriber": {"id": 5}})
    net.on("GET", "/v4/subscribers/5/tags", {"tags": [{"id": 12, "name": "Lead"}]})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        bad = hub.decide(hub.propose("kit", "tag_subscriber", {"tag_id": "x", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("kit", "tag_subscriber", {"tag_id": "12", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
    assert bad["status"] == "failed" and ok["status"] == "done" and net.calls[-2]["json"] == {"email_address": "sam@example.com"}
    assert ok["result"] == {"subscriber_id": 5, "tag_id": "12", "confirmed": True} and ok["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.kit.com/v4/tags/12/subscribers"), ("GET", "https://api.kit.com/v4/subscribers/5/tags")]   # the write is the call just before the read; the bad id sent nothing


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("kit", "send_broadcast", {"broadcast_id": "1"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
