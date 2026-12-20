"""Pipedrive area: calls go to the stored api_domain; create/update are write-gated; a non-Pipedrive domain is refused."""
import json
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import pipedrive as pd
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

DOM = "https://acme.pipedrive.com"


def _t(dom=DOM): return tenant("pipedrive", {"token": "pd_secret", "api_domain": dom}, live=True, area="pipedrive")


def test_create_deal_posts_to_company_domain(net):
    net.on("POST", "acme.pipedrive.com/api/v2/deals", {"data": {"id": 42}})
    net.on("GET", "acme.pipedrive.com/api/v2/deals/42", {"data": {"id": 42, "title": "Sam's Bakery website"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("pipedrive", "create", {"kind": "deal", "title": "Sam's Bakery website", "value": 2500, "currency": "usd", "person_id": 7}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"kind": "deal", "id": 42, "confirmed": True, "link": f"{DOM}/deal/42"}
    assert d["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{DOM}/api/v2/deals"), ("GET", f"{DOM}/api/v2/deals/42")]
    c = net.calls[0]
    assert c["url"] == f"{DOM}/api/v2/deals" and c["headers"]["Authorization"] == "Bearer pd_secret"
    assert c["json"] == {"title": "Sam's Bakery website", "value": 2500.0, "currency": "USD", "person_id": 7} and "pd_secret" not in json.dumps(d)


def test_person_update_and_domain_guard(net):
    net.on("POST", "/api/v2/persons", {"data": {"id": 7}})
    net.on("PATCH", "/api/v2/activities/9", {"data": {"id": 9}})
    net.on("GET", "/api/v2/persons/7", {"data": {"id": 7, "name": "Sam"}}); net.on("GET", "/api/v2/activities/9", {"data": {"id": 9, "subject": "Call back"}})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        pe = hub.decide(hub.propose("pipedrive", "create", {"kind": "person", "name": "Sam", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
        up = hub.decide(hub.propose("pipedrive", "update", {"kind": "activity", "id": "9", "subject": "Call back", "due_date": "2026-11-20"}, OWNER)["id"], "approved", OWNER)
        bad = hub.decide(hub.propose("pipedrive", "create", {"kind": "lead_magnet", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert pe["status"] == "done" and up["status"] == "done" and bad["status"] == "failed"
    assert net.calls[0]["json"] == {"name": "Sam", "emails": [{"value": "sam@example.com", "primary": True, "label": "work"}]}
    assert pe["result"] == {"kind": "person", "id": 7, "confirmed": True, "link": f"{DOM}/person/7"} and up["result"] == {"kind": "activity", "id": 9, "confirmed": True}
    assert pe["result"]["confirmed"] is True and up["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{DOM}/api/v2/persons"), ("GET", f"{DOM}/api/v2/persons/7"), ("PATCH", f"{DOM}/api/v2/activities/9"), ("GET", f"{DOM}/api/v2/activities/9")]
    n = len(net.calls)
    with tenancy.use(_t(dom="https://evil.example.com")):
        ev = hub.propose("pipedrive", "find", {"term": "Sam"}, OWNER)
    assert ev["status"] == "failed" and len(net.calls) == n
    assert pd.domain_ok("https://x.pipedrive.com") and not pd.domain_ok("https://pipedrive.com.evil.io") and not pd.domain_ok("http://x.pipedrive.com")


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("pipedrive", "create", {"kind": "organization", "name": "Acme"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls


def test_v2_contact_and_activity_contract():
    # https://developers.pipedrive.com/docs/api/v1/Persons and /Activities
    assert pd._body("person", {"phone":"5550100"})["phones"][0]["primary"] is True
    task = pd._body("activity", {"person_id":42, "done":"false"})
    assert task == {"done":False, "participants":[{"person_id":42,"primary":True}]}
    assert not pd.domain_ok("https://demo.pipedrive.com?query=x")
    assert pd._base({"mode":"practice"}, "note").endswith("/api/v1")
    assert pd._base({"mode":"practice"}, "activity").endswith("/api/v2")
