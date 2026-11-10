"""Airtable area: record create/update are write-gated with the exact API shape; bases list is a read; no token in results."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

BASE_ID = "appABCDEFGH12345"


def _t(): return tenant("airtable", {"token": "at_secret"}, live=True, area="airtable")


def test_create_record_waits_then_posts(net):
    net.on("POST", f"api.airtable.com/v0/{BASE_ID}/Leads", {"records": [{"id": "rec1", "fields": {"Name": "Sam"}}]})
    with tenancy.use(_t()):
        a = hub.propose("airtable", "create_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"Name": "Sam", "Email": "sam@example.com"}]}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["created"] == ["rec1"]
    c = net.calls[0]
    assert c["method"] == "POST" and c["url"] == f"https://api.airtable.com/v0/{BASE_ID}/Leads" and c["headers"]["Authorization"] == "Bearer at_secret"
    assert c["json"] == {"records": [{"fields": {"Name": "Sam", "Email": "sam@example.com"}}], "typecast": True}
    assert "at_secret" not in json.dumps(d)


def test_update_needs_ids_and_bases_is_a_read(net):
    net.on("GET", "/v0/meta/bases", {"bases": [{"id": BASE_ID, "name": "CRM", "permissionLevel": "create"}]})
    net.on("PATCH", f"/v0/{BASE_ID}/Leads", {"records": [{"id": "rec1"}]})
    with tenancy.use(_t()):
        b = hub.propose("airtable", "list_bases", {}, OWNER)
        bad = hub.decide(hub.propose("airtable", "update_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"fields": {"Stage": "Won"}}]}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("airtable", "update_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"id": "rec1", "fields": {"Stage": "Won"}}]}, OWNER)["id"], "approved", OWNER)
    assert b["status"] == "done" and b["result"]["bases"][0]["name"] == "CRM"
    assert bad["status"] == "failed" and ok["status"] == "done" and ok["result"]["updated"] == ["rec1"]
    assert [x for x in net.calls if x["method"] == "PATCH"][0]["json"]["records"] == [{"id": "rec1", "fields": {"Stage": "Won"}}]


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("airtable", "create_records", {"base_id": BASE_ID, "table": "Leads", "fields": {"Name": "Sam"}}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
