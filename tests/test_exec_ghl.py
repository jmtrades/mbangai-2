"""GHL executor: LeadConnector v2 shapes + Version header. Sandbox run S9/S12: on the LIVE account an internal CRM write waits for
one tap, anything that reaches a person always does, and the contact is read (and must exist) before a card is made."""
C1 = {"contact": {"id": "C1", "firstName": "Sam", "email": "sam@example.com"}}
C2 = {"contact": {"id": "C2", "firstName": "Ada", "email": "ada@example.com"}}
import json, pytest
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"token": "pit-secret", "location_id": "LOC1"}

def test_upsert_live_waits_for_one_tap_then_has_the_real_shape(net):
    net.on("POST", "/contacts/upsert", {"new": True, "contact": {"id": "C9"}}); t = tenant("ghl_full", CONN, live=True)
    net.on("GET", "/contacts/C9", {"contact": {"id": "C9"}})   # Phase H: read back before "done"
    with tenancy.use(t):
        a = hub.propose("ghl_full", "upsert_contact", {"email": "sam@example.com", "tags": ["lead"]}, OWNER)
        assert a["status"] == "awaiting" and a["summary"]["gate"] == "write" and net.calls == []      # S9: an internal CRM change on the live account is one tap
        a = hub.decide(a["id"], "approved", OWNER)
    assert a["status"] == "done" and a["result"]["contact_id"] == "C9" and a["result"]["confirmed"] is True
    assert [(x["method"], x["url"]) for x in net.calls[1:]] == [("GET", "https://services.leadconnectorhq.com/contacts/C9")]
    c = net.calls[0]; assert c["url"] == "https://services.leadconnectorhq.com/contacts/upsert"
    assert c["headers"]["Authorization"] == "Bearer pit-secret" and c["headers"]["Version"] == "2021-07-28"
    assert c["json"] == {"locationId": "LOC1", "email": "sam@example.com", "tags": ["lead"]} and "pit-secret" not in json.dumps(a)

def test_enroll_gated_finds_published_workflow(net):
    net.on("GET", "/workflows/", {"workflows": [{"id": "W0", "name": "Nurture (old)", "status": "draft"}, {"id": "W1", "name": "New Lead Nurture", "status": "published"}]})
    net.on("POST", "/workflow/W1", {"succeded": True}); net.on("GET", "/contacts/C1", C1); net.on("GET", "/contacts/C2", C2); t = tenant("ghl_full", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("ghl_full", "enroll", {"contact_ids": ["C1", "C2"], "workflow_name": "new lead nurture"}, OWNER)
        assert a["status"] == "awaiting" and not net.urls("POST")          # the contacts were read (S12); nothing was written or enrolled
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["result"] == {"workflow": "New Lead Nurture", "enrolled": 2}
    posts = [c for c in net.calls if c["method"] == "POST"]
    assert [c["url"].split(".com")[1] for c in posts] == ["/contacts/C1/workflow/W1", "/contacts/C2/workflow/W1"] and posts[0]["json"]["eventStartTime"]

def test_enroll_unknown_workflow_lists_published(net):
    net.on("GET", "/workflows/", {"workflows": [{"id": "W1", "name": "New Lead Nurture", "status": "published"}]}); net.on("GET", "/contacts/C1", C1); t = tenant("ghl_full", CONN, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("ghl_full", "enroll", {"contact_ids": ["C1"], "workflow_name": "webinar"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and d["error"]["kind"] == "not_found" and "New Lead Nurture" in d["error"]["fix"]

def test_sms_gets_opt_out_and_appointment_shape(net):
    net.on("POST", "/conversations/messages", {"messageId": "M1"}); net.on("POST", "/calendars/events/appointments", {"id": "AP1"})
    # sandbox run S3/S12: the contact and the calendar are read (and must exist) before a card is made, so the card can name them
    net.on("GET", "/free-slots", {"2026-11-03": {"slots": ["2026-11-03T10:00:00+00:00"]}})     # before "/calendars/": the fake matches the first route whose text is in the URL
    net.on("GET", "/contacts/C1", {"contact": {"id": "C1", "firstName": "Sam", "email": "sam@example.com"}}); net.on("GET", "/calendars/", {"calendars": [{"id": "CAL", "name": "Calls"}]})
    t = tenant("ghl_full", CONN, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("ghl_full", "message", {"contact_id": "C1", "message": "Hi Sam, your call is confirmed."}, OWNER)["id"], "approved", OWNER)
        b = hub.decide(hub.propose("ghl_full", "book", {"contact_id": "C1", "calendar_id": "CAL", "start": "2026-11-03T10:00:00+00:00", "minutes": 30}, OWNER)["id"], "approved", OWNER)
    posts = [c for c in net.calls if c["method"] == "POST"]
    assert d["result"]["message_id"] == "M1" and posts[0]["json"]["message"].endswith("Reply STOP to opt out.") and posts[0]["json"]["type"] == "SMS"
    assert b["result"]["appointment_id"] == "AP1" and posts[1]["json"]["endTime"] == "2026-11-03T10:30:00+00:00" and posts[1]["json"]["locationId"] == "LOC1"
    assert posts[1]["json"]["toNotify"] is True     # S3: a member's own workspace notifies unless told otherwise, and the flag is always sent

def test_pipeline_rows_and_401(net):
    net.on("GET", "/opportunities/pipelines", {"pipelines": [{"id": "P", "name": "Sales", "stages": [{"id": "s1", "name": "New"}, {"id": "s2", "name": "Won"}]}]})
    net.on("GET", "/opportunities/search", {"opportunities": [{"pipelineStageId": "s1", "monetaryValue": 100}, {"pipelineStageId": "s1", "monetaryValue": 50}]})
    t = tenant("ghl_full", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("ghl_full", "pipeline", {}, OWNER)
        assert [(r["stage"], r["deals"], r["value"]) for r in a["result"]["rows"]] == [("New", 2, 150.0), ("Won", 0, 0)]
        net.routes.clear(); net.on("POST", "/contacts/upsert", Resp(401, {"message": "Invalid JWT"}))
        e = hub.propose("ghl_full", "upsert_contact", {"email": "x@example.com"}, OWNER)
        e = hub.decide(e["id"], "approved", OWNER)                               # S9: the live upsert is one tap; the 401 shows when it runs
    assert e["status"] == "failed" and e["error"]["kind"] == "auth" and e["error"]["retry"] is False

def test_coach_cannot_approve_message(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("ghl_full", "message", {"contact_id": "C1", "message": "hi"}, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("add sam@example.com to ghl tagged lead") == "ghl_add"
    assert tool("how's my ghl pipeline looking") == "ghl_pipeline"
    assert tool("add sam@example.com to the new lead nurture workflow in GHL") == "ghl_enroll"
    t = tenant()
    with tenancy.use(t):
        ta = T("add sam@example.com and jo@example.org to ghl tagged lead"); X.TOOLS["ghl_add"](ta, 1, {}, OWNER)
        assert "Added 2 of 2" in ta.said[-1] and ta.cards("ex_action")[0]["action"]["payload"]["tags"] == ["lead"]
        tp = T("how's my ghl pipeline"); X.TOOLS["ghl_pipeline"](tp, 1, {}, OWNER); assert "New lead" in tp.said[-1]
        te = T("add sam@example.com to the new lead nurture workflow in GHL"); X.TOOLS["ghl_enroll"](te, 1, {}, OWNER)
        a = te.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting" and a["payload"]["workflow_name"] == "new lead nurture"
        d = hub.decide(a["id"], "approved", OWNER); assert d["result"]["workflow"] == "Demo: New lead nurture"
    assert net.calls == []
