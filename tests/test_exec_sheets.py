"""Sheets: create once (two tabs + headers), remember id, append with USER_ENTERED, incremental actions, missing tab recovery."""
import json
from operator_ai import tenancy, exec_hub as hub, settings
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"client_id": "cid", "client_secret": "cs", "refresh_token": "rt"}

def test_create_then_append(net):
    net.on("POST", "/token", {"access_token": "AT"}); net.on("POST", ":append", {"updates": {}})
    net.on("POST", "sheets.googleapis.com/v4/spreadsheets", {"spreadsheetId": "SS1"})
    t = tenant("sheets", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("sheets", "report", {"tabs": {"Weekly numbers": [["2026-10-31", 3]]}}, OWNER)
        assert a["status"] == "done" and a["result"]["created"] and a["result"]["url"].endswith("/SS1/edit") and settings.get("ex_sheets_id_live") == "SS1"
        net.calls.clear(); b = hub.propose("sheets", "report", {"tabs": {"Weekly numbers": [["2026-11-07", 5]]}}, OWNER)
    assert not b["result"]["created"]
    ap = [c for c in net.calls if ":append" in c["url"]][0]
    assert ap["url"] == "https://sheets.googleapis.com/v4/spreadsheets/SS1/values/'Weekly numbers'!A1:append"
    assert ap["params"] == {"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"} and ap["json"] == {"values": [["2026-11-07", 5]]}
    assert ap["headers"]["Authorization"] == "Bearer AT" and "rt" not in json.dumps(b["result"])

def test_first_run_writes_headers_and_existing_sheet_id(net):
    net.on("POST", "/token", {"access_token": "AT"}); net.on("POST", ":append", {}); t = tenant("sheets", {**CONN, "spreadsheet_id": "MINE"}, live=True)
    with tenancy.use(t): a = hub.propose("sheets", "report", {"tabs": {"Agent actions": [["x", "y"]]}}, OWNER)
    assert a["result"]["spreadsheet_id"] == "MINE" and not a["result"]["created"] and net.calls[1]["json"]["values"] == [["x", "y"]]

def test_missing_tab_is_recreated(net):
    net.on("POST", "/token", {"access_token": "AT"}); net.on("POST", ":append", Resp(400, {"error": {"message": "Unable to parse range"}}), {})
    net.on("POST", ":batchUpdate", {}); t = tenant("sheets", {**CONN, "spreadsheet_id": "MINE"}, live=True)
    with tenancy.use(t): a = hub.propose("sheets", "report", {"tabs": {"Agent actions": [["x"]]}}, OWNER)
    assert a["status"] == "done", a.get("error")
    assert net.calls[2]["json"]["requests"][0]["addSheet"]["properties"]["title"] == "Agent actions" and net.calls[3]["json"]["values"][0][0] == "When (UTC)"

def test_chat_routes_and_practice_incremental(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("export my numbers to google sheets") == "sheets_report" and tool("update my report sheet") == "sheets_report"
    t = tenant()
    with tenancy.use(t):
        hub.propose("stripe_pay", "payment_link", {"name": "Coaching", "amount": 150, "currency": "gbp"}, OWNER)
        t1 = T("export my numbers to google sheets"); X.TOOLS["sheets_report"](t1, 1, {}, OWNER)
        assert "Created your report sheet" in t1.said[-1] and "1 new agent action" in t1.said[-1]
        t2 = T("update my report sheet"); X.TOOLS["sheets_report"](t2, 1, {}, OWNER)
        assert t2.said[-1].startswith("Added") and "1 new agent action" in t2.said[-1]   # only the first export action itself is new
    assert net.calls == []

def test_recurring_goes_to_schedules_not_export():
    from operator_ai import agent_plus as AP, agent_schedules as AS
    r = AP.fast_plan("every monday at 9am update my report sheet", 1, OWNER)
    assert r[0]["calls"][0]["tool"] == "schedule" and AS.parse("every monday at 9am update my report sheet")["prompt"] == "Update my report sheet"
    assert AP.fast_plan("Update my report sheet", 1, OWNER)[0]["calls"][0]["tool"] == "sheets_report"
