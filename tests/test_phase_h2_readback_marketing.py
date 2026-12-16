"""Phase H, part 2: the read-back contract (tests/_readback_contract.py) for the marketing and booking tools: Klaviyo, Mailchimp,
GoHighLevel, Whop, Typeform, Calendly (and Calendar booking, which has no read-back and says why). All data is fake (DEMO)."""
import hashlib
import pytest

from operator_ai import tenancy, exec_hub as hub
from tests import _readback_contract as C
from tests.exec_fakes import net, tenant  # noqa: F401

MINE = ("klaviyo", "mailchimp", "ghl_full", "whop", "typeform", "calendly", "booking")
EMAIL = "demo.guest@example.invalid"
MH = hashlib.md5(EMAIL.encode()).hexdigest()   # Mailchimp's subscriber hash
MC = {"token": "mc_tok", "dc": "us9"}
GHL = {"private_token": "pit-demo", "location_id": "locDEMO1"}
WHOP = {"token": "wh_tok", "company_id": "biz_DEMO000001"}
EV = "https://api.calendly.com/scheduled_events/EVDEMO1"
HOOK = "https://hooks.example.invalid/demo"

CASES = [
    # ---- Klaviyo
    dict(area="klaviyo", op="upsert_profile", conn={"token": "kl_tok"}, payload={"email": EMAIL, "first_name": "DEMO"},
         res={"profile_id": "01DEMOPROF"}, get="/api/profiles/01DEMOPROF/", found={"data": {"id": "01DEMOPROF"}}, other={"data": {"id": "zzz"}}),
    dict(area="klaviyo", op="create_campaign", conn={"token": "kl_tok"}, payload={"name": "DEMO campaign", "list_id": "LstDEMO"},
         res={"campaign_id": "01DEMOCAMP", "status": "draft"}, get="/api/campaigns/01DEMOCAMP/", found={"data": {"id": "01DEMOCAMP"}}, other={"data": {"id": "zzz"}}),
    dict(area="klaviyo", op="send_campaign", conn={"token": "kl_tok"}, payload={"campaign_id": "01DEMOCAMP"},
         res={"campaign_id": "01DEMOCAMP", "status": "queued"}, get="/api/campaign-send-jobs/01DEMOCAMP/", found={"data": {"id": "01DEMOCAMP", "attributes": {"status": "queued"}}}, other={"data": {"id": "zzz"}}),
    dict(area="klaviyo", op="pause_flow", conn={"token": "kl_tok"}, payload={"flow_id": "FLDEMO1", "status": "draft"},
         res={"flow_id": "FLDEMO1", "status": "draft"}, get="/api/flows/FLDEMO1/", found={"data": {"id": "FLDEMO1", "attributes": {"status": "draft"}}},
         other={"data": {"id": "FLDEMO1", "attributes": {"status": "live"}}}),
    dict(area="klaviyo", op="set_flow_live", conn={"token": "kl_tok"}, payload={"flow_id": "FLDEMO1"},
         res={"flow_id": "FLDEMO1", "status": "live"}, get="/api/flows/FLDEMO1/", found={"data": {"id": "FLDEMO1", "attributes": {"status": "live"}}},
         other={"data": {"id": "FLDEMO1", "attributes": {"status": "draft"}}}),
    # ---- Mailchimp
    dict(area="mailchimp", op="upsert_member", conn=MC, payload={"list_id": "demo01", "email": EMAIL},
         res={"id": MH, "status": "pending"}, get=f"/3.0/lists/demo01/members/{MH}", found={"id": MH, "status": "pending"}, other={"id": "zzz"}),
    dict(area="mailchimp", op="create_campaign", conn=MC, payload={"list_id": "demo01", "subject": "DEMO subject"},
         res={"campaign_id": "demo02c", "web_id": 1, "status": "draft"}, get="/3.0/campaigns/demo02c", found={"id": "demo02c", "status": "save"}, other={"id": "zzz"}),
    dict(area="mailchimp", op="send_campaign", conn=MC, payload={"campaign_id": "demo02c"},
         res={"campaign_id": "demo02c", "status": "sending"}, get="/3.0/campaigns/demo02c", found={"id": "demo02c", "status": "sending"}, other={"id": "zzz", "status": "sending"},
         lag={"id": "demo02c", "status": "save"}),
    dict(area="mailchimp", op="tag_member", conn=MC, payload={"list_id": "demo01", "email": EMAIL, "tags": ["DEMO vip"], "remove_tags": ["DEMO old"]},
         res={"email": EMAIL, "added": ["DEMO vip"], "removed": ["DEMO old"]}, get=f"/3.0/lists/demo01/members/{MH}/tags",
         found={"tags": [{"id": 1, "name": "DEMO vip"}]}, other={"tags": [{"id": 2, "name": "DEMO old"}]}),
    dict(area="mailchimp", op="pause_automation", conn=MC, payload={"workflow_id": "demoaut1"},
         res={"workflow_id": "demoaut1", "status": "paused"}, get="/3.0/automations/demoaut1", found={"id": "demoaut1", "status": "paused"}, other={"id": "zzz", "status": "paused"},
         lag={"id": "demoaut1", "status": "sending"}),
    dict(area="mailchimp", op="start_automation", conn=MC, payload={"workflow_id": "demoaut1"},
         res={"workflow_id": "demoaut1", "status": "sending"}, get="/3.0/automations/demoaut1", found={"id": "demoaut1", "status": "sending"}, other={"id": "zzz", "status": "sending"},
         lag={"id": "demoaut1", "status": "paused"}),
    # ---- GoHighLevel (run inside a client workspace with the one GoHighLevel card saved, so the location checks see a stored location)
    dict(area="ghl_full", op="upsert_contact", conn=GHL, payload={"email": EMAIL, "firstName": "DEMO"},
         res={"contact_id": "ctDEMO1", "new": True, "tags": []}, get="/contacts/ctDEMO1", found={"contact": {"id": "ctDEMO1"}}, other={"contact": {"id": "zzz"}}),
    dict(area="ghl_full", op="tag", conn=GHL, payload={"contact_id": "ctDEMO1", "tags": ["DEMO Lead"]},
         res={"tagged": ["DEMO Lead"]}, get="/contacts/ctDEMO1", found={"contact": {"id": "ctDEMO1", "tags": ["demo lead"]}}, other={"contact": {"id": "ctDEMO1", "tags": ["other"]}}),
    dict(area="ghl_full", op="opportunity", tag=":create", conn=GHL, payload={"pipeline_id": "plDEMO1", "stage_id": "stDEMO1", "contact_id": "ctDEMO1", "name": "DEMO deal"},
         res={"opportunity_id": "opDEMO1"}, get="/opportunities/opDEMO1", found={"opportunity": {"id": "opDEMO1", "pipelineStageId": "stDEMO1"}}, other={"opportunity": {"id": "zzz", "pipelineStageId": "stDEMO1"}}),
    dict(area="ghl_full", op="opportunity", tag=":move", conn=GHL, payload={"opportunity_id": "opDEMO1", "stage_id": "stDEMO2"},
         res={"moved": "opDEMO1", "stage_id": "stDEMO2"}, get="/opportunities/opDEMO1", found={"opportunity": {"id": "opDEMO1", "pipelineStageId": "stDEMO2"}},
         other={"opportunity": {"id": "zzz", "pipelineStageId": "stDEMO2"}}),   # the right deal in the old stage is "accepted, not double-checked", never "unknown"
    dict(area="ghl_full", op="add_task", conn=GHL, payload={"contact_id": "ctDEMO1", "title": "DEMO task"},
         res={"task_id": "tkDEMO1", "due": "2026-12-16T09:00:00Z"}, get="/contacts/ctDEMO1/tasks/tkDEMO1", found={"task": {"id": "tkDEMO1"}}, other={"task": {"id": "zzz"}}),
    dict(area="ghl_full", op="note", conn=GHL, payload={"contact_id": "ctDEMO1", "body": "DEMO note"},
         res={"note_id": "ntDEMO1"}, get="/contacts/ctDEMO1/notes/ntDEMO1", found={"note": {"id": "ntDEMO1"}}, other={"note": {"id": "zzz"}}),
    # ---- Whop
    dict(area="whop", op="create_product", conn=WHOP, payload={"title": "DEMO product"},
         res={"product_id": "prod_DEMO000001", "title": "DEMO product", "visibility": "hidden"}, get="/api/v1/products/prod_DEMO000001", found={"id": "prod_DEMO000001"}, other={"id": "prod_zzz"}),
    dict(area="whop", op="create_checkout", conn=WHOP, payload={"product_id": "prod_DEMO000001", "price": 49},
         res={"checkout_id": "ch_DEMO000001", "purchase_url": "https://whop.com/checkout/ch_DEMO000001/", "plan_id": "plan_DEMO00001"}, get="/api/v1/checkout_configurations/ch_DEMO000001",
         found={"id": "ch_DEMO000001", "purchase_url": "https://whop.com/checkout/ch_DEMO000001/"}, link="https://whop.com/checkout/ch_DEMO000001/", other={"id": "ch_zzz"}),
    dict(area="whop", op="cancel_membership", conn=WHOP, payload={"membership_id": "mem_DEMO000001"},
         res={"membership_id": "mem_DEMO000001", "status": "active", "cancel_at_period_end": True}, get="/api/v1/memberships/mem_DEMO000001",
         found={"id": "mem_DEMO000001", "status": "active", "cancel_at_period_end": True}, other={"id": "mem_DEMO000001", "status": "active", "cancel_at_period_end": False}),
    # ---- Typeform
    dict(area="typeform", op="create_form", conn={"token": "tf_tok"}, payload={"title": "DEMO form", "fields": [{"title": "DEMO question"}]},
         res={"form_id": "DEMOf1", "url": "https://example.typeform.com/to/DEMOf1"}, get="/forms/DEMOf1",
         found={"id": "DEMOf1", "_links": {"display": "https://example.typeform.com/to/DEMOf1"}}, link="https://example.typeform.com/to/DEMOf1", other={"id": "zzz"}),
    dict(area="typeform", op="add_fields", conn={"token": "tf_tok"}, payload={"form_id": "DEMOf1", "fields": [{"title": "DEMO question"}]},
         res={"form_id": "DEMOf1", "fields": 3}, get="/forms/DEMOf1", found={"id": "DEMOf1", "fields": [{}, {}, {}]}, other={"id": "DEMOf1", "fields": [{}, {}]}),
    dict(area="typeform", op="register_webhook", conn={"token": "tf_tok"}, payload={"form_id": "DEMOf1", "url": HOOK, "tag": "mbang"},
         res={"form_id": "DEMOf1", "tag": "mbang", "enabled": True}, get="/forms/DEMOf1/webhooks/mbang", found={"tag": "mbang", "url": HOOK, "enabled": True},
         other={"tag": "mbang", "url": "https://hooks.example.invalid/other", "enabled": True}),
    # ---- Calendly
    dict(area="calendly", op="cancel_booking", conn={"token": "ca_tok"}, payload={"email": EMAIL},
         res={"cancelled": EV, "email": EMAIL}, get="/scheduled_events/EVDEMO1", found={"resource": {"uri": EV, "status": "canceled"}}, other={"resource": {"uri": EV, "status": "active"}}),
    dict(area="calendly", op="mark_no_show", conn={"token": "ca_tok"}, payload={"email": EMAIL},
         res={"no_show": EMAIL, "event": EV}, get="/scheduled_events/EVDEMO1/invitees",
         found={"collection": [{"email": EMAIL, "no_show": {"uri": "https://api.calendly.com/invitee_no_shows/NSDEMO1"}}]}, other={"collection": [{"email": EMAIL, "no_show": None}]}),
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['area']}.{c['op']}{c.get('tag', '')}")
def test_read_back_contract(net, case):  # noqa: F811
    if case["area"] == "ghl_full":
        with tenancy.use(tenant("ghl", dict(GHL), area="ghl_full")): C.run(net, case)
    else: C.run(net, case)


def test_every_op_has_a_read_back_or_says_why_not():
    hub.load_areas()
    for aid in MINE:
        for op, o in hub.AREAS[aid]["ops"].items():
            has, why = callable(o.get("verify")), o.get("no_verify")
            if not o.get("gate"):   # an op with no gate never carries a reason; the two ungated GoHighLevel CRM writes still read back
                assert not why and (not has or (aid, op) in {("ghl_full", "upsert_contact"), ("ghl_full", "opportunity")}), (aid, op)
                continue
            assert has != bool(why), f"{aid}.{op} needs exactly one of verify / no_verify"
            if why: assert isinstance(why, str) and len(why) > 20 and chr(8212) not in why, (aid, op)


@pytest.mark.parametrize("case", [c for c in CASES if c.get("lag")], ids=lambda c: f"{c['area']}.{c['op']}")
def test_mailchimp_right_id_but_status_not_flipped_yet_is_accepted_not_unknown(net, case):  # noqa: F811
    """Mailchimp can lag: the read shows the right campaign / automation with the old status. That is 'accepted, not double-checked'
    (confirmed False), never 'unknown' and never 'done and checked'. Only a wrong or missing id is held as unknown."""
    net.on("GET", case["get"], case["lag"])
    out = C._confirm(case)
    assert out.get("confirmed") is False and "link" not in out
    for k, v in case["res"].items(): assert out.get(k) == v
    assert net.calls and all(c["method"] == "GET" for c in net.calls) and len(net.calls) == 1
    net.routes.clear(); net.on("GET", case["get"], case["other"])
    with pytest.raises(hub.ExError) as e: C._confirm(case)
    assert e.value.kind == "unknown"


def test_every_read_back_has_a_case():
    hub.load_areas()
    want = {(aid, op) for aid in MINE for op, o in hub.AREAS[aid]["ops"].items() if callable(o.get("verify"))}
    assert want == {(c["area"], c["op"]) for c in CASES}


def test_calendar_booking_keeps_its_own_readback_for_a_timed_out_create():
    hub.load_areas()
    o = hub.AREAS["booking"]["ops"]["book"]
    assert callable(o.get("readback")) and not o.get("verify") and o.get("no_verify")
