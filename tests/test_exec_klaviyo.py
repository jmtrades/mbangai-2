"""Klaviyo area: revision header on every call; profile upsert + campaign create are write-gated, send is send-gated; consent enforced."""
import json
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import klaviyo as kl
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _t(): return tenant("klaviyo", {"token": "kl_secret"}, live=True, area="klaviyo")


def test_profile_upsert_and_campaign_create_send_revision(net):
    net.on("POST", "a.klaviyo.com/api/profile-import/", {"data": {"id": "01P"}})
    net.on("POST", "a.klaviyo.com/api/campaigns/", {"data": {"id": "01C"}})
    net.on("POST", "a.klaviyo.com/api/campaign-send-jobs/", {"data": {"id": "01C"}})
    net.on("GET", "a.klaviyo.com/api/profiles/01P/", {"data": {"id": "01P"}})   # Phase H: each write is read back before "done"
    net.on("GET", "a.klaviyo.com/api/campaigns/01C/", {"data": {"id": "01C"}})
    net.on("GET", "a.klaviyo.com/api/campaign-send-jobs/01C/", {"data": {"id": "01C"}})
    with tenancy.use(_t()):
        a = hub.propose("klaviyo", "upsert_profile", {"email": "sam@example.com", "first_name": "Sam"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        pr = hub.decide(a["id"], "approved", OWNER)
        cp = hub.decide(hub.propose("klaviyo", "create_campaign", {"name": "Nov", "list_id": "Lst1", "subject": "Hi", "from_email": "hi@example.com", "from_label": "Demo"}, OWNER)["id"], "approved", OWNER)
        s = hub.propose("klaviyo", "send_campaign", {"campaign_id": "01C"}, OWNER); assert s["status"] == "awaiting"
        sd = hub.decide(s["id"], "approved", OWNER)
    assert pr["result"]["profile_id"] == "01P" and cp["result"]["campaign_id"] == "01C" and sd["status"] == "done"
    for c in net.calls: assert c["headers"]["revision"] == kl.REVISION_DEFAULT and c["headers"]["Authorization"] == "Bearer kl_secret"
    assert pr["result"]["confirmed"] is True and cp["result"]["confirmed"] is True and sd["result"]["confirmed"] is True
    assert [(c["method"], c["url"].split("/api/")[1]) for c in net.calls] == [("POST", "profile-import/"), ("GET", "profiles/01P/"), ("POST", "campaigns/"), ("GET", "campaigns/01C/"),
                                                                              ("POST", "campaign-send-jobs/"), ("GET", "campaign-send-jobs/01C/")]   # each write, then its one read-back
    assert net.calls[0]["json"] == {"data": {"type": "profile", "attributes": {"email": "sam@example.com", "first_name": "Sam"}}}
    camp = net.calls[2]["json"]["data"]["attributes"]
    assert camp["audiences"]["included"] == ["Lst1"] and camp["campaign-messages"]["data"][0]["attributes"]["definition"]["content"]["subject"] == "Hi"
    assert net.calls[4]["json"] == {"data": {"type": "campaign-send-job", "id": "01C"}}
    assert "kl_secret" not in json.dumps(sd)


def test_subscribe_requires_consent_and_revision_override(net, monkeypatch):
    monkeypatch.setenv("OPERATOR_KLAVIYO_REVISION", "2099-01-15")
    net.on("POST", "/api/profile-subscription-bulk-create-jobs/", Resp(202))
    with tenancy.use(_t()):
        no = hub.decide(hub.propose("klaviyo", "subscribe", {"list_id": "Lst1", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
        yes = hub.decide(hub.propose("klaviyo", "subscribe", {"list_id": "Lst1", "email": "sam@example.com", "consent": True}, OWNER)["id"], "approved", OWNER)
    assert no["status"] == "failed" and yes["status"] == "done" and len(net.calls) == 1
    body = net.calls[0]["json"]["data"]
    assert body["relationships"]["list"]["data"]["id"] == "Lst1" and net.calls[0]["headers"]["revision"] == "2099-01-15"
    assert body["attributes"]["profiles"]["data"][0]["attributes"]["subscriptions"]["email"]["marketing"]["consent"] == "SUBSCRIBED"


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("klaviyo", "send_campaign", {"campaign_id": "01C"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls


def Resp(code):
    from tests.exec_fakes import Resp as R
    return R(code, None)
