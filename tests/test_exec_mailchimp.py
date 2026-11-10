"""Mailchimp area: calls go to the connection's data centre; draft is write-gated, send is send-gated; consent decides status."""
import hashlib, json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(dc="us6"): return tenant("mailchimp", {"token": "mc_secret", "dc": dc}, live=True, area="mailchimp")


def test_create_campaign_then_send_hits_dc(net):
    net.on("POST", "us6.api.mailchimp.com/3.0/campaigns/c0ffee12/actions/send", Resp204())
    net.on("POST", "us6.api.mailchimp.com/3.0/campaigns", {"id": "c0ffee12", "web_id": 9})
    net.on("PUT", "us6.api.mailchimp.com/3.0/campaigns/c0ffee12/content", {"html": "ok"})
    with tenancy.use(_t()):
        a = hub.propose("mailchimp", "create_campaign", {"list_id": "abc123", "subject": "November offer", "from_name": "MBang AI demo",
                                                         "reply_to": "hello@example.com", "html": "<p>Hi</p>"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "done" and d["result"]["campaign_id"] == "c0ffee12"
        s = hub.propose("mailchimp", "send_campaign", {"campaign_id": "c0ffee12"}, OWNER)
        assert s["status"] == "awaiting"
        sd = hub.decide(s["id"], "approved", OWNER)
    assert sd["status"] == "done"
    c = net.calls[0]
    assert c["url"] == "https://us6.api.mailchimp.com/3.0/campaigns" and c["headers"]["Authorization"] == "Bearer mc_secret"
    assert c["json"]["recipients"] == {"list_id": "abc123"} and c["json"]["settings"]["subject_line"] == "November offer"
    assert net.calls[1]["method"] == "PUT" and net.calls[1]["json"] == {"html": "<p>Hi</p>"}
    assert net.calls[-1]["method"] == "POST" and net.calls[-1]["url"].endswith("/campaigns/c0ffee12/actions/send")
    assert "mc_secret" not in json.dumps(sd)


def test_member_consent_decides_status_and_bad_dc_refused(net):
    h = hashlib.md5(b"sam@example.com").hexdigest()
    net.on("PUT", f"/3.0/lists/abc123/members/{h}", {"id": h, "status": "pending"})
    with tenancy.use(_t()):
        m = hub.decide(hub.propose("mailchimp", "upsert_member", {"list_id": "abc123", "email": "Sam@Example.com"}, OWNER)["id"], "approved", OWNER)
    assert m["status"] == "done" and net.calls[0]["json"]["status_if_new"] == "pending"
    with tenancy.use(_t()):
        hub.decide(hub.propose("mailchimp", "upsert_member", {"list_id": "abc123", "email": "sam@example.com", "consent": True}, OWNER)["id"], "approved", OWNER)
    assert net.calls[-1]["json"]["status_if_new"] == "subscribed"
    n = len(net.calls)
    with tenancy.use(_t(dc="evil.example.com/x")):
        bad = hub.propose("mailchimp", "list_audiences", {}, OWNER)                 # a read runs at once
    assert bad["status"] == "failed" and len(net.calls) == n


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("mailchimp", "send_campaign", {"campaign_id": "abc"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls


def Resp204():
    from tests.exec_fakes import Resp
    return Resp(204, None)
