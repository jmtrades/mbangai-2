"""Pipedrive area: calls go to the stored api_domain; create/update are write-gated; a non-Pipedrive domain is refused."""
import json
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import pipedrive as pd
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

DOM = "https://acme.pipedrive.com"


def _t(dom=DOM): return tenant("pipedrive", {"token": "pd_secret", "api_domain": dom}, live=True, area="pipedrive")


def test_create_deal_posts_to_company_domain(net):
    net.on("POST", "acme.pipedrive.com/api/v1/deals", {"data": {"id": 42}})
    with tenancy.use(_t()):
        a = hub.propose("pipedrive", "create", {"kind": "deal", "title": "Sam's Bakery website", "value": 2500, "currency": "usd", "person_id": 7}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"kind": "deal", "id": 42}
    c = net.calls[0]
    assert c["url"] == f"{DOM}/api/v1/deals" and c["headers"]["Authorization"] == "Bearer pd_secret"
    assert c["json"] == {"title": "Sam's Bakery website", "value": 2500.0, "currency": "USD", "person_id": 7} and "pd_secret" not in json.dumps(d)


def test_person_update_and_domain_guard(net):
    net.on("POST", "/api/v1/persons", {"data": {"id": 7}})
    net.on("PUT", "/api/v1/activities/9", {"data": {"id": 9}})
    with tenancy.use(_t()):
        pe = hub.decide(hub.propose("pipedrive", "create", {"kind": "person", "name": "Sam", "email": "sam@example.com"}, OWNER)["id"], "approved", OWNER)
        up = hub.decide(hub.propose("pipedrive", "update", {"kind": "activity", "id": "9", "subject": "Call back", "due_date": "2026-11-20"}, OWNER)["id"], "approved", OWNER)
        bad = hub.decide(hub.propose("pipedrive", "create", {"kind": "lead_magnet", "name": "x"}, OWNER)["id"], "approved", OWNER)
    assert pe["status"] == "done" and up["status"] == "done" and bad["status"] == "failed"
    assert net.calls[0]["json"] == {"name": "Sam", "email": [{"value": "sam@example.com", "primary": True, "label": "work"}]}
    n = len(net.calls)
    with tenancy.use(_t(dom="https://evil.example.com")):
        ev = hub.propose("pipedrive", "find", {"term": "Sam"}, OWNER)
    assert ev["status"] == "failed" and len(net.calls) == n
    assert pd.domain_ok("https://x.pipedrive.com") and not pd.domain_ok("https://pipedrive.com.evil.io") and not pd.domain_ok("http://x.pipedrive.com")


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("pipedrive", "create", {"kind": "organization", "name": "Acme"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
