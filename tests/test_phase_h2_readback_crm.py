"""Phase H, part 2: the read-back contract (tests/_readback_contract.py) for the CRM and email tools: ActiveCampaign, ClickFunnels,
Close, Keap, Kit, Pipedrive, Salesforce. Every op in those areas must also say which it has: a read-back or a plain reason why not."""
import pytest

from operator_ai import exec_hub as hub
from tests import _readback_contract as C
from tests.exec_fakes import net  # noqa: F401

AC = {"api_url": "https://demo.api-us1.com", "api_key": "ac_demo"}
CF = {"token": "cf_demo", "team_url": "https://demo.myclickfunnels.com", "workspace_id": "42"}
CL = {"token": "cl_demo"}
KP = {"token": "kp_demo"}
KT = {"token": "kit_demo"}
PD = {"token": "pd_demo", "api_domain": "https://demo.pipedrive.com"}
SF = {"token": "sf_demo", "instance_url": "https://demo.my.salesforce.com"}
LEAD = "lead_demo000001"; LEAD_URL = f"https://app.close.com/lead/{LEAD}/"

CASES = [
    # ActiveCampaign
    dict(area="activecampaign", op="upsert_contact", conn=AC, payload={"email": "demo@example.invalid", "first_name": "DEMO"},
         res={"contact_id": "55"}, get="/api/3/contacts/55", found={"contact": {"id": "55", "email": "demo@example.invalid"}}, other={"contact": {"id": "56"}}),
    dict(area="activecampaign", op="add_to_list", conn=AC, payload={"contact_id": "55", "list_id": "3"},
         res={"list_id": "3", "contact_id": "55", "status": "subscribed"}, get="/api/3/contacts/55/contactLists",
         found={"contactLists": [{"list": "2", "contact": "55", "status": "2"}, {"list": "3", "contact": "55", "status": "1"}]},
         other={"contactLists": [{"list": "3", "contact": "55", "status": "2"}, {"list": "4", "contact": "55", "status": "1"}]}),
    dict(area="activecampaign", op="enrol_automation", conn=AC, payload={"contact_id": "55", "automation_id": "7"},
         res={"enrolment_id": "9"}, get="/api/3/contactAutomations/9", found={"contactAutomation": {"id": "9", "contact": "55", "automation": "7"}},
         other={"contactAutomation": {"id": "10"}}),
    # ClickFunnels
    dict(area="clickfunnels", op="upsert_contact", conn=CF, payload={"email": "demo@example.invalid", "first_name": "DEMO"},
         res={"contact_id": 9}, get="demo.myclickfunnels.com/api/v2/contacts/9", found={"id": 9, "email_address": "demo@example.invalid"}, other={"id": 10}),
    dict(area="clickfunnels", op="apply_tag", conn=CF, payload={"contact_id": "9", "tag_id": "7"},
         res={"applied_tag_id": 3, "contact_id": "9"}, get="/api/v2/contacts/9/applied_tags", found=[{"id": 2, "tag_id": 5}, {"id": 3, "tag_id": 7}], other=[{"id": 4, "tag_id": 8}]),
    # Close
    dict(area="close", op="create_lead", conn=CL, payload={"name": "DEMO Bakery"}, res={"lead_id": LEAD, "contact_ids": ["cont_demo000001"]},
         get=f"/api/v1/lead/{LEAD}/", found={"id": LEAD, "name": "DEMO Bakery"}, link=LEAD_URL, other={"id": "lead_demo000002"}),
    dict(area="close", op="update_lead", conn=CL, payload={"lead_id": LEAD, "name": "DEMO Bakery Two", "status_id": "stat_demo000001"}, res={"lead_id": LEAD},
         get=f"/api/v1/lead/{LEAD}/", found={"id": LEAD, "name": "DEMO Bakery Two", "status_id": "stat_demo000001"}, link=LEAD_URL,
         other={"id": LEAD, "name": "DEMO Bakery Two", "status_id": "stat_demo000009"}),   # the right lead, but the status did not change
    dict(area="close", op="create_contact", conn=CL, payload={"lead_id": LEAD, "name": "DEMO Person"}, res={"contact_id": "cont_demo000002"},
         get="/api/v1/contact/cont_demo000002/", found={"id": "cont_demo000002", "lead_id": LEAD}, link=LEAD_URL, other={"id": "cont_demo000003"}),
    dict(area="close", op="create_opportunity", conn=CL, payload={"lead_id": LEAD, "value": 100}, res={"opportunity_id": "oppo_demo000001"},
         get="/api/v1/opportunity/oppo_demo000001/", found={"id": "oppo_demo000001", "lead_id": LEAD}, link=LEAD_URL, other={"id": "oppo_demo000002"}),
    dict(area="close", op="log_call", conn=CL, payload={"lead_id": LEAD, "note": "DEMO call"}, res={"activity_id": "acti_democall01"},
         get="/api/v1/activity/call/acti_democall01/", found={"id": "acti_democall01", "lead_id": LEAD}, link=LEAD_URL, other={"id": "acti_democall02"}),
    dict(area="close", op="add_task", conn=CL, payload={"lead_id": LEAD, "text": "DEMO task"}, res={"task_id": "task_demo000001", "lead_id": LEAD, "url": LEAD_URL},
         get="/api/v1/task/task_demo000001/", found={"id": "task_demo000001", "lead_id": LEAD}, link=LEAD_URL, other={"id": "task_demo000002"}),
    dict(area="close", op="add_note", conn=CL, payload={"lead_id": LEAD, "note": "DEMO note"}, res={"note_id": "acti_demonote01", "lead_id": LEAD, "url": LEAD_URL},
         get="/api/v1/activity/note/acti_demonote01/", found={"id": "acti_demonote01", "lead_id": LEAD}, link=LEAD_URL, other={"id": "acti_demonote02"}),
    dict(area="close", op="send_email", conn=CL, payload={"lead_id": LEAD, "to": ["demo@example.invalid"], "subject": "DEMO", "body": "DEMO"},
         res={"activity_id": "acti_demomail01", "status": "outbox"}, get="/api/v1/activity/email/acti_demomail01/",
         found={"id": "acti_demomail01", "lead_id": LEAD, "status": "outbox"}, link=LEAD_URL, other={"id": "acti_demomail02"}),
    dict(area="close", op="send_sms", conn=CL, payload={"lead_id": LEAD, "to": "+15550000001", "from_number": "+15550000002", "text": "DEMO"},
         res={"activity_id": "acti_demosms001", "status": "outbox"}, get="/api/v1/activity/sms/acti_demosms001/",
         found={"id": "acti_demosms001", "lead_id": LEAD, "status": "outbox"}, link=LEAD_URL, other={"id": "acti_demosms002"}),
    # Keap
    dict(area="keap", op="upsert_contact", conn=KP, payload={"email": "demo@example.invalid", "given_name": "DEMO"}, res={"contact_id": 88},
         get="/crm/rest/v1/contacts/88", found={"id": 88, "given_name": "DEMO"}, other={"id": 89}),
    dict(area="keap", op="apply_tag", conn=KP, payload={"contact_ids": ["88"], "tag_id": "12"}, res={"tagged": 1},
         get="/crm/rest/v1/contacts/88/tags", found={"tags": [{"tag": {"id": 12, "name": "DEMO tag"}}]}, other={"tags": [{"tag": {"id": 13, "name": "DEMO other"}}]}),
    dict(area="keap", op="create_order", conn=KP, payload={"contact_id": "88", "title": "DEMO order"}, res={"order_id": 3},
         get="/crm/rest/v1/orders/3", found={"id": 3, "title": "DEMO order"}, other={"id": 4}),
    dict(area="keap", op="add_task", conn=KP, payload={"contact_id": "88", "title": "DEMO task"}, res={"task_id": 31},
         get="/crm/rest/v1/tasks/31", found={"id": 31, "title": "DEMO task"}, other={"id": 30}),
    dict(area="keap", op="add_note", conn=KP, payload={"contact_id": "88", "body": "DEMO note"}, res={"note_id": 32},
         get="/crm/rest/v1/notes/32", found={"id": 32, "title": "DEMO note"}, other={"id": 33}),
    dict(area="keap", op="create_appointment", conn=KP, payload={"contact_id": "88", "title": "DEMO appointment"}, res={"appointment_id": 4},
         get="/crm/rest/v1/appointments/4", found={"id": 4, "title": "DEMO appointment"}, other={"id": 5}),
    # Kit
    dict(area="kit", op="upsert_subscriber", conn=KT, payload={"email": "demo@example.invalid", "first_name": "DEMO"}, res={"subscriber_id": 5, "state": "active"},
         get="api.kit.com/v4/subscribers/5", found={"subscriber": {"id": 5, "state": "active"}}, other={"subscriber": {"id": 6}}),
    dict(area="kit", op="tag_subscriber", conn=KT, payload={"email": "demo@example.invalid", "tag_id": "12"}, res={"subscriber_id": 5, "tag_id": "12"},
         get="api.kit.com/v4/subscribers/5/tags", found={"tags": [{"id": 12, "name": "DEMO tag"}]}, other={"tags": [{"id": 13, "name": "DEMO other"}]}),
    dict(area="kit", op="create_broadcast", conn=KT, payload={"subject": "DEMO broadcast", "content": "<p>DEMO</p>"}, res={"broadcast_id": 77, "status": "draft"},
         get="api.kit.com/v4/broadcasts/77", found={"broadcast": {"id": 77, "subject": "DEMO broadcast", "send_at": None}}, other={"broadcast": {"id": 78}}),
    dict(area="kit", op="send_broadcast", conn=KT, payload={"broadcast_id": "77"}, res={"broadcast_id": "77", "send_at": "2026-12-15T12:00:00Z"},
         get="api.kit.com/v4/broadcasts/77", found={"broadcast": {"id": 77, "send_at": "2026-12-15T12:00:00Z"}},
         other={"broadcast": {"id": 77, "send_at": None}}),   # the right broadcast, but still a draft with no send time
    # Pipedrive
    dict(area="pipedrive", op="create", conn=PD, payload={"kind": "deal", "title": "DEMO deal", "stage_id": 12}, res={"kind": "deal", "id": 42},
         get="demo.pipedrive.com/api/v1/deals/42", found={"data": {"id": 42, "title": "DEMO deal", "stage_id": 12}}, link="https://demo.pipedrive.com/deal/42",
         other={"data": {"id": 43, "stage_id": 12}}),
    dict(area="pipedrive", op="update", conn=PD, payload={"kind": "deal", "id": "42", "stage_id": "12"}, res={"kind": "deal", "id": 42},
         get="demo.pipedrive.com/api/v1/deals/42", found={"data": {"id": 42, "stage_id": 12}}, link="https://demo.pipedrive.com/deal/42",
         other={"data": {"id": 42, "stage_id": 11}}),   # the right deal, but it did not move
    dict(area="pipedrive", op="add_note", conn=PD, payload={"content": "DEMO note", "deal_id": 42}, res={"kind": "note", "id": 8},
         get="demo.pipedrive.com/api/v1/notes/8", found={"data": {"id": 8, "content": "DEMO note"}}, other={"data": {"id": 9}}),
    dict(area="pipedrive", op="add_task", conn=PD, payload={"subject": "DEMO task", "deal_id": 42}, res={"kind": "activity", "id": 7},
         get="demo.pipedrive.com/api/v1/activities/7", found={"data": {"id": 7, "subject": "DEMO task"}}, other={"data": {"id": 6}}),
    # Salesforce (the read answers with the 18-character id, also for a 15-character one)
    dict(area="salesforce", op="create_record", conn=SF, payload={"object": "Contact", "fields": {"LastName": "DEMO"}},
         res={"object": "Contact", "id": "003DEMO00000000AAA", "success": True}, get="demo.my.salesforce.com/services/data/", found={"Id": "003DEMO00000000AAA"},
         link="https://demo.my.salesforce.com/003DEMO00000000AAA", other={"Id": "003DEMO00000009AAA"}),
    dict(area="salesforce", op="update_record", conn=SF, payload={"object": "Lead", "record_id": "00QDEMO00000001", "fields": {"Company": "DEMO Co"}},
         res={"object": "Lead", "id": "00QDEMO00000001", "updated": True}, get="/sobjects/Lead/00QDEMO00000001", found={"Id": "00QDEMO00000001AAX"},
         link="https://demo.my.salesforce.com/00QDEMO00000001AAX", other={"Id": "00QDEMO00000002AAX"}),
]

AREAS = ("activecampaign", "clickfunnels", "close", "keap", "kit", "pipedrive", "salesforce")


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['area']}.{c['op']}")
def test_read_back_contract(net, case):  # noqa: F811
    C.run(net, case)


def test_every_op_has_a_read_back_or_a_plain_reason_and_every_read_back_has_a_case():
    hub.load_areas()
    covered = {(c["area"], c["op"]) for c in CASES}
    for aid in AREAS:
        for name, o in hub.AREAS[aid]["ops"].items():
            has_v, why = callable(o.get("verify")), o.get("no_verify")
            if not o.get("gate"):   # a pure read: nothing to read back, and no reason needed
                assert not has_v and not why, f"{aid}.{name} only reads; it carries neither"
                continue
            assert has_v != bool(why), f"{aid}.{name} needs exactly one of verify / no_verify"
            if has_v: assert (aid, name) in covered, f"{aid}.{name} has a read-back but no contract case"
            else:
                assert isinstance(why, str) and len(why) > 20 and why.endswith(".") and chr(8212) not in why,(aid, name, why)
            if o.get("gate") is None: assert why, f"{aid}.{name} is a read: it needs no read-back"


def test_salesforce_read_back_asks_for_the_exact_record(net):  # noqa: F811
    case = next(c for c in CASES if c["area"] == "salesforce" and c["op"] == "create_record")
    net.on("GET", "/sobjects/Contact/003DEMO00000000AAA", {"Id": "003DEMO00000000AAA"})
    out = C._confirm(case)
    assert out["confirmed"] is True and [c["method"] for c in net.calls] == ["GET"]
    assert net.calls[0]["url"].endswith("/sobjects/Contact/003DEMO00000000AAA") and net.calls[0]["headers"]["Authorization"] == "Bearer sf_demo"


def test_keap_batch_tag_is_never_called_checked_on_one_contact(net):  # noqa: F811
    """Keap has no single read for a batch: for several contacts the result comes back unchanged (nothing claimed), and nothing is looked up or sent again."""
    case = dict(next(c for c in CASES if c["area"] == "keap" and c["op"] == "apply_tag"), payload={"contact_ids": ["88", "89"], "tag_id": "12"}, res={"tagged": 2})
    net.on("GET", "/contacts/88/tags", {"tags": [{"tag": {"id": 12}}]})
    out = C._confirm(case)
    assert out == {"tagged": 2} and "confirmed" not in out and not net.calls


def test_read_backs_send_the_login_and_stay_on_the_members_own_host(net):  # noqa: F811
    for area, op, host, head in (("activecampaign", "upsert_contact", "https://demo.api-us1.com/api/3/", ("Api-Token", "ac_demo")),
                                 ("clickfunnels", "upsert_contact", "https://demo.myclickfunnels.com/api/v2/", ("Authorization", "Bearer cf_demo")),
                                 ("pipedrive", "create", "https://demo.pipedrive.com/api/v1/", ("Authorization", "Bearer pd_demo")),
                                 ("kit", "upsert_subscriber", "https://api.kit.com/v4/", ("Authorization", "Bearer kit_demo")),
                                 ("keap", "upsert_contact", "https://api.infusionsoft.com/crm/rest/v1/", ("Authorization", "Bearer kp_demo")),
                                 ("close", "create_lead", "https://api.close.com/api/v1/", ("Authorization", "Bearer cl_demo"))):
        case = next(c for c in CASES if c["area"] == area and c["op"] == op)
        net.routes.clear(); del net.calls[:]
        net.on("GET", case["get"], case["found"])
        assert C._confirm(case)["confirmed"] is True
        assert len(net.calls) == 1 and net.calls[0]["url"].startswith(host) and net.calls[0]["headers"][head[0]] == head[1]
