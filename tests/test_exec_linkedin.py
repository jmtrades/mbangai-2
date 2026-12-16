"""LinkedIn areas: a member post is send-gated and authored by the connected person; a Page post without the Page scope fails
with a clear scope error and no call; an expired token without refresh asks for a reconnect; ads budget is spend-gated. Offline."""
import json, time
from operator_ai import tenancy, connections, oauth_connect as oc, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

URN = "urn:li:person:abC12_x"


def _li(): return tenant("linkedin", {"token": "li_secret", "person_urn": URN}, live=True, area="linkedin")
def _ads(): return tenant("linkedin_ads", {"token": "li_ads", "ad_account_id": "500000001"}, live=True, area="linkedin_ads")


def test_member_post_waits_then_posts_as_the_member(net):
    from tests.exec_fakes import Resp
    net.on("POST", "api.linkedin.com/rest/posts", Resp(201, {}, {"X-RestLi-Id": "urn:li:share:7001"}))   # LinkedIn names the new post in this header
    with tenancy.use(_li()):
        a = hub.propose("linkedin", "post", {"text": "Free class Thursday."}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["author"] == URN and d["result"]["post_id"] == "urn:li:share:7001"
    c = net.calls[0]
    assert c["json"]["author"] == URN and c["json"]["commentary"] == "Free class Thursday." and c["json"]["visibility"] == "PUBLIC"
    assert c["headers"]["Authorization"] == "Bearer li_secret" and c["headers"]["LinkedIn-Version"] and c["headers"]["X-Restli-Protocol-Version"] == "2.0.0"
    assert "li_secret" not in json.dumps(d)


def test_page_post_without_the_page_scope_is_a_clear_error(net):
    t = _li()
    with tenancy.use(t):
        connections.set_identity("linkedin", "linkedin", "Sam", True, [], ["openid", "w_member_social"])
        d = hub.decide(hub.propose("linkedin", "post", {"text": "hi", "organization_id": "123"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and "Page" in json.dumps(d) and not net.calls


def test_expired_token_without_refresh_asks_for_reconnect(net):
    with tenancy.use(_li()):
        oc._meta("linkedin", provider="linkedin", expires_at=time.time() - 10)
        d = hub.decide(hub.propose("linkedin", "post", {"text": "hi"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and "expired" in json.dumps(d) and not net.calls


def test_budget_is_spend_gated_partial_update(net):
    net.on("POST", "/rest/adAccounts/500000001/adCampaigns/777", {})
    net.on("GET", "/rest/adAccounts/500000001/adCampaigns/777", {"id": 777, "dailyBudget": {"amount": "50.00", "currencyCode": "GBP"}})   # Phase H: read back before "done"
    with tenancy.use(_ads()):
        a = hub.propose("linkedin_ads", "set_daily_budget", {"campaign_id": "777", "daily_budget": 50, "was": 30, "currency": "gbp"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["confirmed"] is True
    assert [(x["method"], x["url"].split("/rest/")[1]) for x in net.calls] == [("POST", "adAccounts/500000001/adCampaigns/777"), ("GET", "adAccounts/500000001/adCampaigns/777")]
    c = net.calls[0]
    assert c["headers"]["X-RestLi-Method"] == "PARTIAL_UPDATE" and c["json"] == {"patch": {"$set": {"dailyBudget": {"amount": "50.00", "currencyCode": "GBP"}}}}


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        assert hub.decide(hub.propose("linkedin", "post", {"text": "hi"}, OWNER)["id"], "approved", OWNER)["status"] == "done"
        assert hub.propose("linkedin_ads", "list_campaigns", {}, OWNER)["status"] == "done"
    assert not net.calls
