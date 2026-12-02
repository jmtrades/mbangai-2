"""bot-fix K-9: 'what's on my calendar tomorrow' reads the connected Google Calendar (not connected: the Connect card, nothing invented).
K-10: 'text Jane ...' puts a pending text in the approval queue addressed to her stored number (never sent from chat)."""
import datetime as dt, json
from operator_ai import tenancy, exec_hub as hub, db
from operator_ai.areas import booking as BK
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

CONN = {"client_id": "cid", "client_secret": "csecret", "refresh_token": "rtok", "calendar_id": "primary"}

def _tool(s):
    from operator_ai import agent_plus as AP
    r = AP.fast_plan(s, 1, OWNER); return r[0]["calls"][0]["tool"] if r else None

def _T(text):
    from tests.test_agent_exec import T
    return T(text)

def test_k9_routes():
    assert _tool("What's on my calendar tomorrow?") == "booking_events"
    assert _tool("what meetings do I have on Friday") == "booking_events"
    assert _tool("when am I free this week?") == "booking_slots"

def test_k9_reads_connected_calendar(net):
    from operator_ai import agent_exec as X
    tm = (dt.datetime.now(BK.ZoneInfo("Europe/London")) + dt.timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "AT"})
    net.on("GET", "/calendars/primary/events", {"items": [
        {"summary": "MBANG-TEST discovery call", "start": {"dateTime": tm.isoformat()}, "end": {"dateTime": (tm + dt.timedelta(minutes=30)).isoformat()},
         "attendees": [{"email": "jane@example.invalid"}]},
        {"summary": "Cancelled thing", "status": "cancelled", "start": {"dateTime": tm.isoformat()}, "end": {"dateTime": tm.isoformat()}}]})
    t = tenant("google_calendar", CONN, live=True, area="booking")
    with tenancy.use(t):
        hub.load_areas(); X.register() if hasattr(X, "register") else None
        ts = _T("what's on my calendar tomorrow?"); X.TOOLS["booking_events"](ts, 1, {}, OWNER)
    get = [c for c in net.calls if c["method"] == "GET" and "/events" in c["url"]][0]
    assert get["params"]["singleEvents"] == "true" and get["headers"]["Authorization"] == "Bearer AT"
    assert get["params"]["timeMin"].startswith(tm.date().isoformat())
    said = ts.said[-1]
    assert "1 thing" in said and "10:00-10:30: MBANG-TEST discovery call" in said and "tomorrow" in said and "Cancelled" not in said
    assert "jane@example.invalid" not in json.dumps(ts.events) and ts.cards("ex_table")
    assert not [c for c in net.calls if c["method"] in ("POST",) and "/events" in c["url"]]   # read-only

def test_k9_not_connected_shows_connect_card(net):
    from operator_ai import agent_exec as X
    t = tenant()
    with tenancy.use(t):
        hub.load_areas()
        ts = _T("what's on my calendar tomorrow"); X.TOOLS["booking_events"](ts, 1, {}, OWNER)
    assert ts.cards("ex_connect") and ts.cards("ex_connect")[0]["area"]["id"] == "booking"
    assert "isn't connected" in ts.said[-1] and "Connect" in ts.said[-1] and net.calls == []

def _lead(name, phone, consent=True):
    db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (name, "jane@example.invalid", "test", "", json.dumps({"phone": phone, "sms_consent": consent}), 0, "", "new", 0, 0))

def test_k10_text_jane_makes_pending_draft(net):
    from operator_ai import agent_exec as X
    assert _tool("Text Jane that I'm running 10 minutes late") == "sms_draft"
    assert _tool("text overlays for my reel") != "sms_draft"
    t = tenant()
    with tenancy.use(t):
        hub.load_areas(); _lead("MBANG-TEST Jane", "07700 900123")
        ts = _T("Text Jane that I'm running 10 minutes late"); r = X.TOOLS["sms_draft"](ts, 1, {}, OWNER)
        row = db.q("SELECT * FROM queue WHERE id=?", (r["queue_id"],), one=True)
    assert r["status"] == "queued" and row["status"] == "pending" and row["channel"] == "sms" and row["recipient"] == "+447700900123"
    assert row["body"].startswith("Hi Jane, I'm running 10 minutes late.") and "STOP" in row["body"]
    assert ts.cards("queue") and ts.cards("ex_connect") and "Nothing has been sent" in ts.said[-1]
    assert net.calls == []   # nothing left the box

def test_k10_no_number_asks_and_queues_nothing(net):
    from operator_ai import agent_exec as X
    t = tenant()
    with tenancy.use(t):
        hub.load_areas()
        n0 = len(db.q("SELECT id FROM queue") or [])
        ts = _T("text Sam Unknown that the call moved to 3pm"); r = X.TOOLS["sms_draft"](ts, 1, {}, OWNER)
        n1 = len(db.q("SELECT id FROM queue") or [])
    assert r["status"] == "no_number" and n0 == n1 and "don't have a mobile number" in ts.said[-1] and "Hi Sam, the call moved to 3pm." in ts.said[-1]
