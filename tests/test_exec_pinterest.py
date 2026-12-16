"""Pinterest areas: publishing a pin is send-gated; a daily-cap raise is spend-gated with the increase as the money; reads are open.
Offline (exec_fakes); no Pinterest call outside the fakes."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


def _org(): return tenant("pinterest", {"token": "pn_secret"}, live=True, area="pinterest")
def _ads(acct="549755885175"): return tenant("pinterest_ads", {"token": "pn_ads", "ad_account_id": acct}, live=True, area="pinterest_ads")


def test_pin_waits_then_publishes(net):
    net.on("POST", "api.pinterest.com/v5/pins", {"id": "77"})
    net.on("GET", "api.pinterest.com/v5/pins/77", {"id": "77"})   # Phase H: read back before "done"
    with tenancy.use(_org()):
        a = hub.propose("pinterest", "create_pin", {"board_id": "1001", "image_url": "https://cdn.example.com/a.jpg", "link": "https://acme.example/webinar", "title": "Free class"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"pin_id": "77", "confirmed": True}
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", "https://api.pinterest.com/v5/pins"), ("GET", "https://api.pinterest.com/v5/pins/77")]
    c = net.calls[0]
    assert c["headers"]["Authorization"] == "Bearer pn_secret" and c["json"]["media_source"] == {"source_type": "image_url", "url": "https://cdn.example.com/a.jpg"}
    assert c["json"]["board_id"] == "1001" and "pn_secret" not in json.dumps(d)


def test_bad_pin_inputs_fail_before_any_call(net):
    with tenancy.use(_org()):
        d = hub.decide(hub.propose("pinterest", "create_pin", {"board_id": "x", "image_url": "http://insecure.example/a.jpg"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and not net.calls


def test_boards_read_and_board_create_write_gated(net):
    net.on("GET", "/v5/boards/2", {"id": "2", "name": "Clients"})   # Phase H: the read-back, registered before the broader list route below
    net.on("GET", "/v5/boards", {"items": [{"id": "1", "name": "Wins", "privacy": "PUBLIC"}]})
    net.on("POST", "/v5/boards", {"id": "2", "name": "Clients"})
    with tenancy.use(_org()):
        assert hub.propose("pinterest", "list_boards", {}, OWNER)["result"] == {"boards": [{"id": "1", "name": "Wins", "privacy": "PUBLIC"}]}
        a = hub.propose("pinterest", "create_board", {"name": "Clients"}, OWNER); assert a["status"] == "awaiting"
        assert hub.decide(a["id"], "approved", OWNER)["result"] == {"board_id": "2", "name": "Clients", "confirmed": True}
    assert (net.calls[-1]["method"], net.calls[-1]["url"]) == ("GET", "https://api.pinterest.com/v5/boards/2")


def test_daily_cap_is_spend_gated_in_micro_currency(net):
    net.on("PATCH", "/v5/ad_accounts/549755885175/campaigns", {"items": [{"data": {}}]})
    net.on("GET", "/v5/ad_accounts/549755885175/campaigns/2001", {"id": "2001", "daily_spend_cap": 30_000_000})   # Phase H: read back before "done"
    with tenancy.use(_ads()):
        a = hub.propose("pinterest_ads", "set_daily_cap", {"campaign_id": "2001", "daily_cap": 30, "was": 20}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[0]["json"] == [{"id": "2001", "daily_spend_cap": 30_000_000}]
    assert d["result"]["confirmed"] is True and [x["method"] for x in net.calls] == ["PATCH", "GET"] and net.calls[-1]["url"].endswith("/campaigns/2001")


def test_bad_ad_account_is_a_setup_error(net):
    with tenancy.use(tenant("pinterest_ads", {"token": "pn_ads", "ad_account_id": "abc"}, live=True, area="pinterest_ads")):
        d = hub.propose("pinterest_ads", "list_campaigns", {}, OWNER)
    assert d["status"] == "failed" and not net.calls


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("pinterest", "create_pin", {"board_id": "1001", "image_url": "https://cdn.example.com/a.jpg"}, OWNER)["id"], "approved", OWNER)
        assert d["status"] == "done"
        assert hub.propose("pinterest_ads", "list_campaigns", {}, OWNER)["status"] == "done"
    assert not net.calls
