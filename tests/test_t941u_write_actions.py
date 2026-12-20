"""t941u (Junior: MBang AI must set things up and actually DO things in every connected account). New policy: internal setup writes in
the member's own tool run without a tap; sends to other people, spend, publishing, money objects still wait. Plus CRM tasks/notes,
the reconnect-for-new-permissions refusal, narrowed Google scopes and the general "do this in <tool>" planner.
CONTROLLED: every provider is a fake (tests/exec_fakes.FakeNet). Nothing here proves a real provider accepts these calls."""
import json
import pytest
from operator_ai import tenancy, connections, exec_hub as hub, op_planner as OP, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

pytestmark = pytest.mark.setup_runs_now


def _close(): return tenant("close", {"token": "cl_secret"}, live=True, area="close")
def _pd(): return tenant("pipedrive", {"token": "pd_secret", "api_domain": "https://acme.pipedrive.com"}, live=True, area="pipedrive")
def _keap(): return tenant("keap", {"token": "kp_secret"}, live=True, area="keap")


def test_internal_setup_runs_now_without_a_tap(net):
    net.on("POST", "api.close.com/api/v1/lead/", {"id": "lead_abc123", "contacts": []})
    net.on("GET", "api.close.com/api/v1/lead/lead_abc123/", {"id": "lead_abc123", "name": "Sam's Bakery"})   # Phase H: read back before "done"
    with tenancy.use(_close()):
        a = hub.propose("close", "create_lead", {"name": "Sam's Bakery"}, OWNER)
    assert a["status"] == "done" and a["summary"]["setup"] is True and a["summary"]["gate"] is None
    assert net.urls("POST") == ["https://api.close.com/api/v1/lead/"]
    assert a["result"]["confirmed"] is True and a["result"]["link"] == "https://app.close.com/lead/lead_abc123/"
    assert [(c["method"], c["url"]) for c in net.calls] == [("POST", "https://api.close.com/api/v1/lead/"), ("GET", "https://api.close.com/api/v1/lead/lead_abc123/")]


def test_sends_still_wait_for_the_tap(net):
    with tenancy.use(_close()):
        e = hub.propose("close", "send_email", {"lead_id": "lead_abc123", "to": ["sam@example.com"], "subject": "Hi", "body": "Following up"}, OWNER)
    assert e["status"] == "awaiting" and not net.calls


def test_money_objects_and_spend_still_tap():
    hub.load_areas()
    assert hub.effective_gate("stripe_pay", "payment_link") == "write"     # money object: tapped
    assert hub.effective_gate("stripe_pay", "refund") == "spend"           # was mislabelled send
    assert hub.effective_gate("stripe_pay", "invoice") == "send"
    assert hub.effective_gate("keap", "create_order") == "write"
    assert hub.effective_gate("quickbooks", "send_invoice") == "send" and hub.effective_gate("quickbooks", "create_customer") is None
    assert hub.effective_gate("google_ads", "budget") == "spend" and hub.effective_gate("tiktok_ads", "launch") == "spend"
    assert hub.effective_gate("vimeo", "delete_video") == "change" and hub.effective_gate("linkedin", "post") == "send"
    for aid, op in [("notion", "create_page"), ("airtable", "create_records"), ("asana", "create_task"), ("clickup", "create_task"),
                    ("monday", "create_item"), ("mailchimp", "upsert_member"), ("kit", "create_broadcast"), ("typeform", "create_form"),
                    ("pipedrive", "add_task"), ("close", "add_note"), ("keap", "add_task"), ("salesforce", "create_record")]:
        assert hub.effective_gate(aid, op) is None, (aid, op)
    for aid, op in [("mailchimp", "send_campaign"), ("kit", "send_broadcast"), ("klaviyo", "send_campaign"), ("close", "send_sms")]:
        assert hub.effective_gate(aid, op) == "send", (aid, op)


def test_highlevel_note_and_task_are_internal_enrol_and_message_reach_people():
    hub.load_areas()
    assert hub.effective_gate("ghl_full", "note", {"contact_id": "c1", "body": "x"}, "live") is None
    assert hub.effective_gate("ghl_full", "add_task", {"contact_id": "c1", "title": "x"}, "live") is None
    assert hub.effective_gate("ghl_full", "enroll", {"contact_ids": ["c1"]}, "live") == "send"
    assert hub.effective_gate("ghl_full", "message", {"contact_id": "c1"}, "live") == "send"


def test_close_task_and_note_shapes(net):
    net.on("POST", "/api/v1/task/", {"id": "task_1"}); net.on("POST", "/api/v1/activity/note/", {"id": "acti_n1"})
    net.on("GET", "/api/v1/task/task_1/", {"id": "task_1", "lead_id": "lead_abc123"}); net.on("GET", "/api/v1/activity/note/acti_n1/", {"id": "acti_n1", "lead_id": "lead_abc123"})   # Phase H: read back before "done"
    with tenancy.use(_close()):
        t = hub.propose("close", "add_task", {"lead_id": "lead_abc123", "text": "Call Sam back", "due_date": "2026-12-08"}, OWNER)
        n = hub.propose("close", "add_note", {"lead_id": "lead_abc123", "note": "Asked for pricing"}, OWNER)
        bad = hub.propose("close", "add_task", {"lead_id": "lead_abc123", "text": "x", "due_date": "next week"}, OWNER)
    assert t["status"] == "done" and t["result"]["url"] == "https://app.close.com/lead/lead_abc123/"
    assert [c["json"] for c in net.calls if c["url"].endswith("/task/")] == [{"lead_id": "lead_abc123", "text": "Call Sam back", "date": "2026-12-08"}]
    assert n["status"] == "done" and [c["json"] for c in net.calls if c["url"].endswith("/activity/note/")] == [{"lead_id": "lead_abc123", "note": "Asked for pricing"}]
    assert bad["status"] == "failed"
    assert t["result"]["confirmed"] is True and n["result"]["confirmed"] is True and n["result"]["link"] == "https://app.close.com/lead/lead_abc123/"
    assert [(c["method"], c["url"].split("/api/v1")[1]) for c in net.calls] == [("POST", "/task/"), ("GET", "/task/task_1/"), ("POST", "/activity/note/"), ("GET", "/activity/note/acti_n1/")]


def test_pipedrive_task_note_and_stages(net):
    net.on("POST", "acme.pipedrive.com/api/v2/activities", {"data": {"id": 7}}); net.on("POST", "acme.pipedrive.com/api/v1/notes", {"data": {"id": 8}})
    net.on("GET", "/api/v2/pipelines", {"data": [{"id": 1, "name": "Sales"}]}); net.on("GET", "/api/v2/stages", {"data": [{"id": 11, "name": "Proposal", "pipeline_id": 1}]})
    net.on("GET", "/api/v2/activities/7", {"data": {"id": 7, "subject": "Send proposal"}}); net.on("GET", "/api/v1/notes/8", {"data": {"id": 8}})   # Phase H: read back before "done"
    with tenancy.use(_pd()):
        t = hub.propose("pipedrive", "add_task", {"subject": "Send proposal", "deal_id": 42, "due_date": "2026-12-09"}, OWNER)
        n = hub.propose("pipedrive", "add_note", {"content": "Budget £5k", "deal_id": 42}, OWNER)
        s = hub.propose("pipedrive", "pipelines", {}, OWNER)
    act = [c for c in net.calls if c["url"].endswith("/activities")][0]["json"]
    assert t["status"] == "done" and act == {"subject": "Send proposal", "type": "task", "due_date": "2026-12-09", "deal_id": 42}
    assert n["status"] == "done" and [c for c in net.calls if c["url"].endswith("/notes")][0]["json"] == {"content": "Budget £5k", "deal_id": 42}
    assert s["result"]["stages"] == [{"id": 11, "name": "Proposal", "pipeline": "Sales"}]
    assert t["result"] == {"kind": "activity", "id": 7, "confirmed": True} and n["result"] == {"kind": "note", "id": 8, "confirmed": True} and "confirmed" not in s["result"]
    assert t["result"]["confirmed"] is True and n["result"]["confirmed"] is True
    # Assert the exact API version for every request, including the note-only v1 exception.
    assert [(c["method"], c["url"].split(".pipedrive.com")[1]) for c in net.calls] == [
        ("POST", "/api/v2/activities"), ("GET", "/api/v2/activities/7"),
        ("POST", "/api/v1/notes"), ("GET", "/api/v1/notes/8"),
        ("GET", "/api/v2/pipelines"), ("GET", "/api/v2/stages")]


def test_keap_task_and_note_shapes(net):
    net.on("POST", "/crm/rest/v1/tasks", {"id": 31}); net.on("POST", "/crm/rest/v1/notes", {"id": 32})
    net.on("GET", "/crm/rest/v1/tasks/31", {"id": 31, "title": "Book onboarding"}); net.on("GET", "/crm/rest/v1/notes/32", {"id": 32})   # Phase H: read back before "done"
    with tenancy.use(_keap()):
        t = hub.propose("keap", "add_task", {"contact_id": "12", "title": "Book onboarding", "due_date": "2026-12-10T09:00:00Z"}, OWNER)
        n = hub.propose("keap", "add_note", {"contact_id": "12", "body": "Paid deposit"}, OWNER)
    assert t["status"] == "done" and [c for c in net.calls if c["url"].endswith("/tasks")][0]["json"] == {"title": "Book onboarding", "contact": {"id": 12}, "due_date": "2026-12-10T09:00:00Z"}
    assert n["status"] == "done" and [c for c in net.calls if c["url"].endswith("/notes")][0]["json"]["body"] == "Paid deposit"
    assert t["result"] == {"task_id": 31, "confirmed": True} and n["result"] == {"note_id": 32, "confirmed": True}
    assert t["result"]["confirmed"] is True and n["result"]["confirmed"] is True
    assert [(c["method"], c["url"].split("/rest/v1")[1]) for c in net.calls] == [("POST", "/tasks"), ("GET", "/tasks/31"), ("POST", "/notes"), ("GET", "/notes/32")]


def test_highlevel_task_in_practice_never_calls_out(net):
    with tenancy.use(tenant()):
        a = hub.propose("ghl_full", "add_task", {"contact_id": "ct_1", "title": "Call back"}, OWNER)
    assert a["status"] == "done" and a["mode"] == "practice" and a["result"]["task_id"].startswith("tk_") and not net.calls


def test_reconnect_needed_when_the_stored_grant_lacks_a_new_scope(net):
    with tenancy.use(_pd()):
        connections.set_identity("airtable", "airtable", "me@example.com", True, ["data.records:read"], ["data.records:read"])
        connections.save("airtable", {"token": "at_secret"}, "test"); hub.set_live("airtable", True, OWNER)
        a = hub.propose("airtable", "create_records", {"base_id": "appABCDEFGHIJKLMN", "table": "Leads", "records": [{"fields": {"Name": "x"}}]}, OWNER)
    assert a["status"] == "failed" and a["error"]["kind"] == "reconnect" and "Reconnect Airtable" in a["error"]["message"] and not net.calls


def test_no_identity_record_never_blocks():
    hub.load_areas()
    assert hub.missing_scopes("notion") == [] and hub.missing_scopes("stripe_pay") == []


def test_google_scopes_need_no_security_assessment():
    assert oc.GOOGLE_SCOPES["sheets"] == [oc.G + "drive.file"]
    assert oc.GOOGLE_SCOPES["email_send"] == [oc.G + "gmail.send"]
    assert not any("gmail.metadata" in s or "gmail.readonly" in s for v in oc.GOOGLE_SCOPES.values() for s in v)


def test_gmail_reply_scan_is_off_without_a_read_scope():
    from operator_ai.areas import email_send as ES
    with tenancy.use(tenant()):
        assert ES._gmail_can_read() is True                       # pasted key (no identity record): scanning tries, as before
        connections.set_identity("email_send", "google", "me@example.com", True, [oc.G + "gmail.send"], [oc.G + "gmail.send"])
        assert ES._gmail_can_read() is False                      # our Connect button since t941u: send only
        connections.set_identity("email_send", "google", "me@example.com", True, [oc.G + "gmail.send", oc.G + "gmail.metadata"], [])
        assert ES._gmail_can_read() is True


# ---------------------------------------------------------------- the general planner
def _chat(reply):
    return lambda system, user, **kw: json.dumps(reply)


def test_planner_params_are_read_from_the_run_functions():
    hub.load_areas()
    assert {"lead_id", "text", "due_date"} <= set(OP.params("close", "add_task"))
    assert {"subject", "deal_id", "due_date", "person_id"} <= set(OP.params("pipedrive", "add_task"))
    assert {"base_id", "table", "records"} <= set(OP.params("airtable", "create_records"))


def test_planner_validates_op_params_and_lookup():
    hub.load_areas()
    p = OP.plan("close", "add a task to call Acme back on Monday", chat=_chat({"op": "add_task", "payload": {"text": "Call Acme back", "due_date": "2026-12-07", "evil": 1},
                                                                            "lookup": {"op": "find_leads", "payload": {"query": "Acme"}, "field": "lead_id", "match": "Acme"}, "question": None}))
    assert p["op"] == "add_task" and p["payload"] == {"text": "Call Acme back", "due_date": "2026-12-07"} and p["lookup"]["op"] == "find_leads"
    assert OP.plan("close", "x", chat=_chat({"op": "drop_database", "payload": {}})) is None                     # not an op of this tool
    bad_lk = OP.plan("close", "x", chat=_chat({"op": "add_note", "payload": {}, "lookup": {"op": "send_email", "field": "lead_id"}}))
    assert bad_lk["lookup"] is None                                                                                # a lookup must be a read
    assert OP.plan("close", "x", chat=lambda *a, **k: "not json") is None


def test_pick_and_link():
    rows = [{"id": "lead_1", "name": "Acme Ltd"}, {"id": "lead_2", "name": "Acme Holdings"}, {"id": "lead_3", "name": "Bolt"}]
    assert OP.pick(rows, "bolt")["id"] == "lead_3" and OP.pick(rows, "acme") is None and OP.pick(rows, "Acme Ltd")["id"] == "lead_1"
    assert OP.link_of({"task_id": "t", "url": "https://app.close.com/lead/x/"}) == "https://app.close.com/lead/x/"
    assert OP.link_of({"page": {"url": "javascript:alert(1)"}}) is None


def test_chat_general_path_finds_the_lead_then_adds_the_task_without_a_tap(net, monkeypatch):
    from operator_ai import agent_integrations as AI
    net.on("GET", "api.close.com/api/v1/lead/", {"data": [{"id": "lead_acme01", "display_name": "Acme Ltd", "status_label": "Potential"}]})
    net.on("POST", "/api/v1/task/", {"id": "task_9"})
    net.on("GET", "/api/v1/task/task_9/", {"id": "task_9", "lead_id": "lead_acme01"})   # Phase H: read back before "done"
    monkeypatch.setattr(OP, "plan", lambda aid, text, chat=None: {"op": "add_task", "payload": {"text": "Call Acme back"}, "question": None,
                                                                  "lookup": {"op": "find_leads", "payload": {"query": "Acme"}, "field": "lead_id", "match": "Acme"}})
    said, steps = [], []
    class T:
        tid = None; user_text = "in Close, add a task to call Acme back"
        def say(self, x): said.append(x)
        def step(self, *a, **k): steps.append(k)
        def question(self, q, opts): said.append("Q:" + q)
        def card(self, *a, **k): pass
        def __getattr__(self, n): return lambda *a, **k: None
    with tenancy.use(_close()):
        r = AI.t_area_do(T(), "s1", {"area": "close"}, OWNER)
    task = [c for c in net.calls if c["url"].endswith("/task/")]
    assert r["status"] == "done" and task and task[0]["json"] == {"lead_id": "lead_acme01", "text": "Call Acme back"}
    assert any("done" in s and "app.close.com/lead/lead_acme01" in s for s in said), said
    assert len(task) == 1 and net.urls("POST") == ["https://api.close.com/api/v1/task/"]   # the task is created once
    assert net.calls[-1]["method"] == "GET" and net.calls[-1]["url"] == "https://api.close.com/api/v1/task/task_9/"   # and then read back
