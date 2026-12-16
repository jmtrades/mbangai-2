"""Salesforce area: calls go to the stored instance_url with a pinned API version; writes gated; bad instance refused."""
import json
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import salesforce as sf
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

INST = "https://acme.my.salesforce.com"


def _t(inst=INST): return tenant("salesforce", {"token": "sf_secret", "instance_url": inst}, live=True, area="salesforce")


def test_create_contact_posts_to_instance(net):
    net.on("POST", f"acme.my.salesforce.com/services/data/{sf.API_VERSION_DEFAULT}/sobjects/Contact/", {"id": "003ABCDEFGHIJKLMNO", "success": True})
    net.on("GET", f"acme.my.salesforce.com/services/data/{sf.API_VERSION_DEFAULT}/sobjects/Contact/003ABCDEFGHIJKLMNO", {"Id": "003ABCDEFGHIJKLMNO"})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("salesforce", "create_record", {"object": "Contact", "fields": {"LastName": "Lee", "Email": "sam@example.com"}}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"object": "Contact", "id": "003ABCDEFGHIJKLMNO", "success": True, "confirmed": True, "link": f"{INST}/003ABCDEFGHIJKLMNO"}
    assert d["result"]["confirmed"] is True
    S = f"{INST}/services/data/{sf.API_VERSION_DEFAULT}/sobjects/Contact/"
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", S), ("GET", S + "003ABCDEFGHIJKLMNO")]
    c = net.calls[0]
    assert c["url"] == f"{INST}/services/data/{sf.API_VERSION_DEFAULT}/sobjects/Contact/" and c["headers"]["Authorization"] == "Bearer sf_secret"
    assert c["json"] == {"LastName": "Lee", "Email": "sam@example.com"} and "sf_secret" not in json.dumps(d)


def test_guards_objects_ids_soql_and_instance(net):
    net.on("PATCH", "/sobjects/Lead/00Q000000000001", {})
    net.on("GET", "/sobjects/Lead/00Q000000000001", {"Id": "00Q000000000001AAA"})   # Phase H: read back before "done" (Salesforce answers with the 18-character id)
    net.on("POST", "/actions/custom/flow/Send_Welcome", [{"isSuccess": True, "outputValues": {"ok": 1}}])
    with tenancy.use(_t()):
        bad_obj = hub.decide(hub.propose("salesforce", "create_record", {"object": "User", "fields": {"x": 1}}, OWNER)["id"], "approved", OWNER)
        bad_q = hub.propose("salesforce", "query", {"soql": "DELETE FROM Contact"}, OWNER)
        up = hub.decide(hub.propose("salesforce", "update_record", {"object": "Lead", "record_id": "00Q000000000001", "fields": {"Status": "Working"}}, OWNER)["id"], "approved", OWNER)
        fl = hub.propose("salesforce", "run_flow", {"flow": "Send_Welcome", "inputs": {"contactId": "003x"}}, OWNER); assert fl["status"] == "awaiting"
        fd = hub.decide(fl["id"], "approved", OWNER)
    assert bad_obj["status"] == "failed" and bad_q["status"] == "failed" and up["status"] == "done"
    assert fd["status"] == "done" and fd["result"]["success"] is True
    assert up["result"] == {"object": "Lead", "id": "00Q000000000001", "updated": True, "confirmed": True, "link": f"{INST}/00Q000000000001AAA"} and up["result"]["confirmed"] is True
    assert "confirmed" not in fd["result"]   # a Flow run has nothing to read back, so nothing is claimed
    assert [(x["method"], x["url"].split("/services/data/")[1].split("/", 1)[1]) for x in net.calls] == [("PATCH", "sobjects/Lead/00Q000000000001"), ("GET", "sobjects/Lead/00Q000000000001"),
                                                                                                         ("POST", "actions/custom/flow/Send_Welcome")]
    assert [x for x in net.calls if "/flow/" in x["url"]][0]["json"] == {"inputs": [{"contactId": "003x"}]}
    n = len(net.calls)
    with tenancy.use(_t(inst="https://evil.example.com")):
        ev = hub.propose("salesforce", "query", {"soql": "SELECT Id FROM Contact"}, OWNER)
    assert ev["status"] == "failed" and len(net.calls) == n
    assert sf.instance_ok("https://x.my.salesforce.com") and not sf.instance_ok("https://salesforce.com.evil.io") and not sf.instance_ok("http://x.my.salesforce.com")


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("salesforce", "create_record", {"object": "Lead", "fields": {"LastName": "x", "Company": "y"}}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
