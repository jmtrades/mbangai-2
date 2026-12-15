"""Airtable area: record create/update are write-gated with the exact API shape; bases list is a read; no token in results."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

BASE_ID = "appABCDEFGH12345"


def _t(): return tenant("airtable", {"token": "at_secret"}, live=True, area="airtable")


def test_create_record_waits_then_posts(net):
    net.on("GET", f"api.airtable.com/v0/{BASE_ID}/Leads?", {"records": [{"id": "rec1", "fields": {"Name": "Sam"}}]})   # Phase H: read back before "done"
    net.on("POST", f"api.airtable.com/v0/{BASE_ID}/Leads", {"records": [{"id": "rec1", "fields": {"Name": "Sam"}}]})
    with tenancy.use(_t()):
        a = hub.propose("airtable", "create_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"Name": "Sam", "Email": "sam@example.com"}]}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["created"] == ["rec1"] and d["result"]["confirmed"] is True
    assert [x["method"] for x in net.calls] == ["POST", "GET"] and net.calls[-1]["url"].startswith(f"https://api.airtable.com/v0/{BASE_ID}/Leads?") and "rec1" in net.calls[-1]["url"]
    c = net.calls[0]
    assert c["method"] == "POST" and c["url"] == f"https://api.airtable.com/v0/{BASE_ID}/Leads" and c["headers"]["Authorization"] == "Bearer at_secret"
    assert c["json"] == {"records": [{"fields": {"Name": "Sam", "Email": "sam@example.com"}}], "typecast": True}
    assert "at_secret" not in json.dumps(d)


def test_update_needs_ids_and_bases_is_a_read(net):
    net.on("GET", f"/v0/{BASE_ID}/Leads?", {"records": [{"id": "rec1"}]})   # Phase H: read back before "done"
    net.on("GET", "/v0/meta/bases", {"bases": [{"id": BASE_ID, "name": "CRM", "permissionLevel": "create"}]})
    net.on("PATCH", f"/v0/{BASE_ID}/Leads", {"records": [{"id": "rec1"}]})
    with tenancy.use(_t()):
        b = hub.propose("airtable", "list_bases", {}, OWNER)
        bad = hub.decide(hub.propose("airtable", "update_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"fields": {"Stage": "Won"}}]}, OWNER)["id"], "approved", OWNER)
        ok = hub.decide(hub.propose("airtable", "update_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"id": "rec1", "fields": {"Stage": "Won"}}]}, OWNER)["id"], "approved", OWNER)
    assert b["status"] == "done" and b["result"]["bases"][0]["name"] == "CRM"
    assert bad["status"] == "failed" and ok["status"] == "done" and ok["result"]["updated"] == ["rec1"] and ok["result"]["confirmed"] is True
    assert len(net.urls("PATCH")) == 1 and net.calls[-1]["method"] == "GET" and "rec1" in net.calls[-1]["url"]
    assert [x for x in net.calls if x["method"] == "PATCH"][0]["json"]["records"] == [{"id": "rec1", "fields": {"Stage": "Won"}}]


def test_upsert_create_table_and_field(net):
    net.on("GET", f"/v0/{BASE_ID}/Leads?", {"records": [{"id": "rec1"}, {"id": "rec9"}]})   # Phase H: read back before "done"
    net.on("GET", f"/v0/meta/bases/{BASE_ID}/tables", {"tables": [{"id": "tblL", "name": "Leads", "fields": [{"id": "fld1", "name": "Score"}]}, {"id": "tbl1", "name": "Deals", "fields": []}]})
    net.on("PATCH", f"/v0/{BASE_ID}/Leads", {"createdRecords": ["rec9"], "updatedRecords": ["rec1"], "records": []})
    net.on("POST", f"/v0/meta/bases/{BASE_ID}/tables/Leads/fields", {"id": "fld1"})
    net.on("POST", f"/v0/meta/bases/{BASE_ID}/tables", {"id": "tbl1"})
    with tenancy.use(_t()):
        a = hub.propose("airtable", "upsert_records", {"base_id": BASE_ID, "table": "Leads", "merge_on": ["Email"], "records": [{"Email": "sam@example.com", "Stage": "Won"}]}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        up = hub.decide(a["id"], "approved", OWNER)
        nomerge = hub.decide(hub.propose("airtable", "upsert_records", {"base_id": BASE_ID, "table": "Leads", "records": [{"Email": "x"}]}, OWNER)["id"], "approved", OWNER)
        tb = hub.decide(hub.propose("airtable", "create_table", {"base_id": BASE_ID, "name": "Deals", "fields": [{"name": "Name"}, {"name": "Amount", "type": "currency", "options": {"precision": 2, "symbol": "$"}}]}, OWNER)["id"], "approved", OWNER)
        fd = hub.decide(hub.propose("airtable", "create_field", {"base_id": BASE_ID, "table": "Leads", "field": {"name": "Score", "type": "number", "options": {"precision": 0}}}, OWNER)["id"], "approved", OWNER)
    assert up["status"] == "done" and up["result"] == {"created": ["rec9"], "updated": ["rec1"], "confirmed": True}
    assert net.calls[1]["method"] == "GET" and "rec9" in net.calls[1]["url"] and "rec1" in net.calls[1]["url"]
    assert tb["status"] == "done" and tb["result"]["confirmed"] is True and fd["status"] == "done" and fd["result"]["confirmed"] is True
    assert [x["method"] for x in net.calls] == ["PATCH", "GET", "POST", "GET", "POST", "GET"]
    assert net.calls[0]["method"] == "PATCH" and net.calls[0]["json"] == {"performUpsert": {"fieldsToMergeOn": ["Email"]}, "records": [{"fields": {"Email": "sam@example.com", "Stage": "Won"}}], "typecast": True}
    assert nomerge["status"] == "failed" and tb["result"]["table_id"] == "tbl1" and fd["result"]["field_id"] == "fld1"
    t = [x for x in net.calls if x["url"].endswith("/tables")][0]["json"]
    assert t["fields"] == [{"name": "Name", "type": "singleLineText"}, {"name": "Amount", "type": "currency", "options": {"precision": 2, "symbol": "$"}}]


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("airtable", "create_records", {"base_id": BASE_ID, "table": "Leads", "fields": {"Name": "Sam"}}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
