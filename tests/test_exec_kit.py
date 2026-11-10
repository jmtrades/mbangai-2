"""Kit area: subscriber create and broadcast draft are write-gated (draft has no send time); send is send-gated."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("kit", {"token": "kit_secret"}, live=True, area="kit")


def test_subscriber_create_and_broadcast_draft_then_send(net):
    net.on("POST", "api.kit.com/v4/subscribers", {"subscriber": {"id": 5, "state": "active"}})
    net.on("POST", "api.kit.com/v4/broadcasts", {"broadcast": {"id": 77}})
    net.on("PUT", "api.kit.com/v4/broadcasts/77", {"broadcast": {"id": 77, "send_at": "2026-11-10T12:00:00Z"}})
    with tenancy.use(_t()):
        a = hub.propose("kit", "upsert_subscriber", {"email": "sam@example.com", "first_name": "Sam"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        sb = hub.decide(a["id"], "approved", OWNER)
        br = hub.decide(hub.propose("kit", "create_broadcast", {"subject": "News", "content": "<p>Hi</p>", "tag_id": "12"}, OWNER)["id"], "approved", OWNER)
        s = hub.propose("kit", "send_broadcast", {"broadcast_id": "77"}, OWNER); assert s["status"] == "awaiting"
        sd = hub.decide(s["id"], "approved", OWNER)
    assert sb["result"] == {"subscriber_id": 5, "state": "active"} and br["result"]["broadcast_id"] == 77 and sd["status"] == "done"
    assert net.calls[0]["json"] == {"email_address": "sam@example.com", "first_name": "Sam"} and net.calls[0]["headers"]["Authorization"] == "Bearer kit_secret"
    draft = net.calls[1]["json"]
    assert draft["send_at"] is None and draft["public"] is False and draft["subscriber_filter"] == [{"all": [{"type": "tag", "ids": [12]}]}]
    assert net.calls[2]["method"] == "PUT" and net.calls[2]["json"]["send_at"].endswith("Z")
    assert "kit_secret" not in json.dumps(sd)


def test_tag_needs_numeric_id(net):
    net.on("POST", "/v4/tags/12/subscribers", {"subscriber": {"id": 5}})
    with tenancy.use(_t()):
        bad = hub.decide(hub.propose("kit", "tag_subscriber", {"tag_id": "x", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("kit", "tag_subscriber", {"tag_id": "12", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
    assert bad["status"] == "failed" and ok["status"] == "done" and net.calls[-1]["json"] == {"email_address": "sam@example.com"}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("kit", "send_broadcast", {"broadcast_id": "1"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
