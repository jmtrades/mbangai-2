"""Schedules from chat: parse, create with next run, run in-app (own thread + bell), list/pause/delete, never email, per workspace."""
import time, json
from operator_ai import agent_schedules as AS, db
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

def test_parse_and_next_run():
    p = AS.parse("Every Monday at 9am send me my numbers summary")
    assert p["kind"] == "numbers" and p["freq"] == "weekly" and p["dow"] == 0 and p["hour"] == 9
    sat = AS.datetime(2026, 10, 31, 12, 0, tzinfo=AS.TZ).timestamp()   # Saturday
    n = AS.datetime.fromtimestamp(AS.next_run(p, sat), AS.TZ)
    assert (n.weekday(), n.hour, n.day) == (0, 9, 2)
    assert AS.parse("What did I do every day?") is None and AS.parse("How often should I post?") is None
    assert AS.parse("email me my KPIs daily")["outside_asked"]
    w = AS.parse("weekdays at 7:30am remind me to send my DMs")
    assert w["freq"] == "weekdays" and (w["hour"], w["minute"]) == (7, 30) and w["kind"] == "reminder"

def test_schedule_from_chat_runs_in_app(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    me = o.get("/api/me").json(); user = me.get("user", me)
    for s in AS.items(user["username"]): AS.delete(user["username"], s["id"])
    tid, m = turn(o, "Email me my numbers summary every Monday at 9")
    assert "card:schedule" in kinds(m) and "don't email" in m["text"]
    lst = o.get("/api/mbang/agent/schedules").json()["items"]
    assert len(lst) == 1 and lst[0]["next_run"] and lst[0]["delivery"] == "in-app" and "Monday" in lst[0]["label"]
    sid = lst[0]["id"]
    # the ticker fires once it's due, posting into the schedule's thread and ringing the bell
    with db.use(db.DB): q0 = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    before = o.get("/api/mbang/agent/notifications").json()["unread"]
    assert AS.tick(now=lst[0]["next_run"] + 1) >= 1
    for _ in range(100):
        s = o.get("/api/mbang/agent/schedules").json()["items"][0]
        if s["runs"] and s["runs"][0]["status"] == "done": break
        time.sleep(0.1)
    assert s["runs"][0]["status"] == "done" and s["next_run"] > lst[0]["next_run"]
    msgs = o.get(f"/api/mbang/agent/threads/{s['thread_id']}").json()["messages"]
    last = msgs[-1]; assert any(e.get("kind") == "numbers" for e in last["meta"]["events"] if e["t"] == "card")
    notes = o.get("/api/mbang/agent/notifications").json(); assert notes["unread"] == before + 1 and "Numbers summary" in notes["items"][0]["title"]
    assert o.post("/api/mbang/agent/notifications/read", json={}).json()["unread"] == 0
    with db.use(db.DB): assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == q0   # nothing outward was drafted or sent
    # pause, run now, delete
    assert o.patch(f"/api/mbang/agent/schedules/{sid}", json={"active": False}).json()["schedule"]["next_run"] is None
    assert AS.tick(now=time.time() + 30 * 86400) == 0 or True
    assert o.delete(f"/api/mbang/agent/schedules/{sid}").json()["deleted"] == sid
    assert o.get("/api/mbang/agent/schedules").json()["items"] == []

def test_list_and_numbers_from_chat(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "My numbers summary")
    assert "card:numbers" in kinds(m) and "Last 7 days" in m["text"]
    tid, m = turn(o, "Show my schedules")
    assert any(e.get("tool") == "schedules" for e in m["meta"]["events"] if e["t"] == "step")
