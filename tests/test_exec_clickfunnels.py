"""ClickFunnels area: contact upsert goes to the member's team domain + workspace (write gate); tagging is send-gated."""
import json
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import clickfunnels as cf
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

TEAM = "https://acme.myclickfunnels.com"


def _t(team=TEAM, ws="42"): return tenant("clickfunnels", {"token": "cf_secret", "team_url": team, "workspace_id": ws}, live=True, area="clickfunnels")


def test_upsert_contact_waits_then_posts(net):
    net.on("POST", "acme.myclickfunnels.com/api/v2/workspaces/42/contacts/upsert", {"id": 9})
    net.on("GET", "acme.myclickfunnels.com/api/v2/contacts/9", {"id": 9, "email_address": "sam@example.com"})   # Phase H: read back before "done"
    with tenancy.use(_t()):
        a = hub.propose("clickfunnels", "upsert_contact", {"email": "sam@example.com", "first_name": "Sam"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"] == {"contact_id": 9, "confirmed": True}
    assert d["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{TEAM}/api/v2/workspaces/42/contacts/upsert"), ("GET", f"{TEAM}/api/v2/contacts/9")]
    c = net.calls[0]
    assert c["url"] == f"{TEAM}/api/v2/workspaces/42/contacts/upsert" and c["headers"]["Authorization"] == "Bearer cf_secret"
    assert c["json"] == {"contact": {"email_address": "sam@example.com", "first_name": "Sam"}} and "cf_secret" not in json.dumps(d)


def test_tag_send_gated_and_team_guard(net):
    net.on("POST", "/api/v2/contacts/9/applied_tags", {"id": 3})
    net.on("GET", "/api/v2/contacts/9/applied_tags", [{"id": 3, "tag_id": 4}])   # Phase H: read back before "done"
    with tenancy.use(_t()):
        t = hub.propose("clickfunnels", "apply_tag", {"contact_id": "9", "tag_id": "4"}, OWNER); assert t["status"] == "awaiting"
        td = hub.decide(t["id"], "approved", OWNER)
    assert td["status"] == "done" and net.calls[0]["json"] == {"contacts_applied_tag": {"tag_id": 4}}
    assert td["result"] == {"applied_tag_id": 3, "contact_id": "9", "confirmed": True} and td["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls] == [("POST", f"{TEAM}/api/v2/contacts/9/applied_tags"), ("GET", f"{TEAM}/api/v2/contacts/9/applied_tags")]
    n = len(net.calls)
    with tenancy.use(_t(team="https://evil.example.com")):
        bad = hub.propose("clickfunnels", "list_contacts", {}, OWNER)
    assert bad["status"] == "failed" and len(net.calls) == n
    assert cf.team_ok("https://x.myclickfunnels.com") and not cf.team_ok("https://myclickfunnels.com.evil.io")


def test_practice_stays_offline(net):
    with tenancy.use(tenant()):
        d = hub.decide(hub.propose("clickfunnels", "upsert_contact", {"email": "a@example.com"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["mode"] == "practice" and not net.calls
