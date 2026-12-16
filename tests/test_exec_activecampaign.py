"""ActiveCampaign area (paste URL + key): calls go to the vault api_url with Api-Token; key never in results; bad URL refused."""
import json
from operator_ai import tenancy, connections, exec_hub as hub
from operator_ai.areas import activecampaign as ac
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

URL = "https://acme.api-us1.com"


def _t(url=URL): return tenant("activecampaign", {"api_url": url, "api_key": "ac_secret"}, live=True, area="activecampaign")


def test_test_hook_and_contact_create_hit_vault_url(net):
    net.on("GET", "acme.api-us1.com/api/3/users/me", {"user": {"id": "1", "email": "boss@example.com"}})
    net.on("POST", "acme.api-us1.com/api/3/contact/sync", {"contact": {"id": "55"}})
    net.on("GET", "acme.api-us1.com/api/3/contacts/55", {"contact": {"id": "55", "email": "sam@example.com"}})   # Phase H: read back before "done"
    ok, msg = connections.CONN["activecampaign"]["test"]({"api_url": URL, "api_key": "ac_secret"})
    assert ok and "boss@example.com" in msg and net.calls[0]["headers"]["Api-Token"] == "ac_secret"
    with tenancy.use(_t()):
        a = hub.propose("activecampaign", "upsert_contact", {"email": "sam@example.com", "first_name": "Sam"}, OWNER)
        assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"contact_id": "55", "confirmed": True}
    assert d["result"]["confirmed"] is True
    rb = net.calls[-1]; assert rb["method"] == "GET" and rb["url"] == f"{URL}/api/3/contacts/55" and rb["headers"]["Api-Token"] == "ac_secret" and rb["json"] is None
    c = net.calls[-2]; assert c["method"] == "POST" and len(net.calls) == 3   # the test hook, the write, then one read-back: nothing sent twice
    assert c["url"] == f"{URL}/api/3/contact/sync" and c["json"] == {"contact": {"email": "sam@example.com", "firstName": "Sam"}}
    assert "ac_secret" not in json.dumps(d)


def test_enrol_is_send_gated_and_bad_url_refused(net):
    net.on("POST", "/api/3/contactAutomations", {"contactAutomation": {"id": "9"}})
    net.on("GET", "/api/3/contactAutomations/9", {"contactAutomation": {"id": "9", "contact": "55", "automation": "3"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        e = hub.propose("activecampaign", "enrol_automation", {"contact_id": "55", "automation_id": "3"}, OWNER); assert e["status"] == "awaiting"
        ed = hub.decide(e["id"], "approved", OWNER)
    assert ed["status"] == "done" and net.calls[0]["json"] == {"contactAutomation": {"contact": "55", "automation": "3"}}
    assert ed["result"] == {"enrolment_id": "9", "confirmed": True} and ed["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{URL}/api/3/contactAutomations"), ("GET", f"{URL}/api/3/contactAutomations/9")]
    n = len(net.calls)
    with tenancy.use(_t(url="https://evil.example.com")):
        bad = hub.propose("activecampaign", "find_contact", {"email": "sam@example.com"}, OWNER)
    assert bad["status"] == "failed" and len(net.calls) == n
    assert ac.url_ok("https://x.api-us1.com") and ac.url_ok("https://x.activehosted.com") and not ac.url_ok("https://api-us1.com.evil.io") and not ac.url_ok("http://x.api-us1.com")
    assert connections.CONN["activecampaign"]["test"]({"api_url": "https://evil.example.com", "api_key": "k"})[0] is False


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("activecampaign", "upsert_contact", {"email": "a@example.com"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
