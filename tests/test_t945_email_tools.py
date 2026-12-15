"""t945 (b): email tools. Mailchimp tags + automations, Klaviyo flows, Kit tags + sequences. Tagging and pausing are internal setup (no
tap); anything that starts emailing people (start an automation, add someone to one, a journey trigger, a flow going live, adding to a
sequence) waits for the member's tap. CONTROLLED: providers are fakes (tests/exec_fakes.FakeNet); not proven against real accounts."""
import hashlib
import pytest
from operator_ai import tenancy, exec_hub as hub, op_planner as OP
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

pytestmark = pytest.mark.setup_runs_now
MC = "https://us21.api.mailchimp.com/3.0"


def _mc(): return tenant("mailchimp", {"token": "mc_secret", "dc": "us21"}, live=True, area="mailchimp")
def _kv(): return tenant("klaviyo", {"token": "kv_secret"}, live=True, area="klaviyo")
def _kit(): return tenant("kit", {"token": "kit_secret"}, live=True, area="kit")


def test_gates():
    hub.load_areas()
    for aid, op in [("mailchimp", "tag_member"), ("mailchimp", "pause_automation"), ("klaviyo", "pause_flow"), ("kit", "create_tag"), ("kit", "untag_subscriber")]:
        assert hub.effective_gate(aid, op) is None, (aid, op)
    for aid, op in [("mailchimp", "start_automation"), ("mailchimp", "add_to_automation"), ("mailchimp", "trigger_journey"),
                    ("klaviyo", "set_flow_live"), ("kit", "add_to_sequence")]:
        assert hub.effective_gate(aid, op) == "send", (aid, op)


def test_mailchimp_tag_runs_now_and_automation_start_waits(net):
    h = hashlib.md5(b"sam@example.com").hexdigest()
    net.on("POST", f"/lists/abc123/members/{h}/tags", {})
    net.on("GET", f"/lists/abc123/members/{h}/tags", {"tags": [{"id": 1, "name": "vip"}]})   # Phase H: read back before "done"
    with tenancy.use(_mc()):
        t = hub.propose("mailchimp", "tag_member", {"list_id": "abc123", "email": "Sam@example.com", "tags": ["vip"], "remove_tags": ["cold"]}, OWNER)
        s = hub.propose("mailchimp", "start_automation", {"workflow_id": "wf1"}, OWNER)
        q = hub.propose("mailchimp", "add_to_automation", {"workflow_id": "wf1", "email_id": "em1", "email": "sam@example.com"}, OWNER)
    assert t["status"] == "done" and t["result"]["added"] == ["vip"] and t["result"]["confirmed"] is True
    assert [c["json"] for c in net.calls if c["method"] != "GET"] == [{"tags": [{"name": "vip", "status": "active"}, {"name": "cold", "status": "inactive"}]}]
    assert [(c["method"], c["url"]) for c in net.calls] == [("POST", f"{MC}/lists/abc123/members/{h}/tags"), ("GET", f"{MC}/lists/abc123/members/{h}/tags")]
    assert s["status"] == "awaiting" and q["status"] == "awaiting" and len(net.calls) == 2   # the one write and its one read-back; the two sends made no call


def test_mailchimp_pause_automation_and_list(net):
    net.on("POST", "/automations/wf1/actions/pause-all-emails", {})
    net.on("GET", "/automations/wf1", {"id": "wf1", "status": "paused"})   # Phase H: read back before "done" (registered before the broader list route)
    net.on("GET", "/automations", {"automations": [{"id": "wf1", "status": "sending", "settings": {"title": "Welcome"}, "emails_sent": 4, "recipients": {"list_id": "abc123"}}]})
    with tenancy.use(_mc()):
        p = hub.propose("mailchimp", "pause_automation", {"workflow_id": "wf1"}, OWNER)
        l = hub.propose("mailchimp", "list_automations", {}, OWNER)
    assert p["status"] == "done" and net.calls[0]["url"] == MC + "/automations/wf1/actions/pause-all-emails"
    assert p["result"]["confirmed"] is True and (net.calls[1]["method"], net.calls[1]["url"]) == ("GET", MC + "/automations/wf1")
    assert l["result"]["automations"][0] == {"id": "wf1", "title": "Welcome", "status": "sending", "emails_sent": 4, "list_id": "abc123"}


def test_klaviyo_flow_pause_now_live_waits(net):
    net.on("PATCH", "/api/flows/FLOW1/", {"data": {"id": "FLOW1", "attributes": {"status": "draft"}}})
    net.on("GET", "/api/flows/FLOW1/", {"data": {"id": "FLOW1", "attributes": {"status": "draft"}}})   # Phase H: read back before "done"
    with tenancy.use(_kv()):
        p = hub.propose("klaviyo", "pause_flow", {"flow_id": "FLOW1"}, OWNER)
        g = hub.propose("klaviyo", "set_flow_live", {"flow_id": "FLOW1"}, OWNER)
        bad = hub.propose("klaviyo", "pause_flow", {"flow_id": "FLOW1", "status": "live"}, OWNER)
    assert p["status"] == "done" and net.calls[0]["json"] == {"data": {"type": "flow", "id": "FLOW1", "attributes": {"status": "draft"}}}
    assert p["result"]["confirmed"] is True and [(c["method"], c["url"]) for c in net.calls] == [("PATCH", "https://a.klaviyo.com/api/flows/FLOW1/"), ("GET", "https://a.klaviyo.com/api/flows/FLOW1/")]
    assert g["status"] == "awaiting" and bad["status"] == "failed" and len(net.calls) == 2   # the one write and its one read-back; nothing else went out


def test_kit_tag_create_untag_and_sequence(net):
    net.on("POST", "api.kit.com/v4/tags", {"tag": {"id": 77, "name": "Webinar"}})
    net.on("GET", "api.kit.com/v4/subscribers", {"subscribers": [{"id": 5}]}); net.on("DELETE", "/v4/tags/77/subscribers/5", {})
    with tenancy.use(_kit()):
        c = hub.propose("kit", "create_tag", {"name": "Webinar"}, OWNER)
        u = hub.propose("kit", "untag_subscriber", {"tag_id": "77", "email": "sam@example.com"}, OWNER)
        s = hub.propose("kit", "add_to_sequence", {"sequence_id": "12", "email": "sam@example.com"}, OWNER)
    assert c["status"] == "done" and c["result"]["tag_id"] == 77
    assert u["status"] == "done" and u["result"]["subscriber_id"] == 5 and net.urls("DELETE") == ["https://api.kit.com/v4/tags/77/subscribers/5"]
    assert s["status"] == "awaiting"


def test_practice_never_calls_out(net):
    with tenancy.use(tenant()):
        for aid, op, p in [("mailchimp", "list_automations", {}), ("klaviyo", "list_flows", {}), ("kit", "list_sequences", {})]:
            a = hub.propose(aid, op, p, OWNER); assert a["status"] == "done" and a["mode"] == "practice", (aid, a)
    assert not net.calls


def test_planner_sees_the_new_params():
    assert {"list_id", "email", "tags", "remove_tags", "tag"} <= set(OP.params("mailchimp", "tag_member"))
    assert {"workflow_id", "email_id", "email"} <= set(OP.params("mailchimp", "add_to_automation"))
    assert "flow_id" in OP.params("klaviyo", "set_flow_live") and {"sequence_id", "email"} <= set(OP.params("kit", "add_to_sequence"))
    cat = {c["op"]: c for c in OP.catalog("kit")}
    assert cat["add_to_sequence"]["needs_tap"] and not cat["create_tag"]["needs_tap"]
