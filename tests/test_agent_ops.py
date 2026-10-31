"""agent8: the chat does the job (CRM write, report now, check-in schedule, scaling maths, planner routing, video length)."""
import os, tempfile
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import agent_ops as O, agent_schedules as AS, scaling_plan as SP, inhouse_ad as I, agent_plus as AP

OWNER = {"username": "t_owner", "role": "owner"}
STUDENT = {"username": "t_stu", "role": "student"}

def route(t, u=OWNER):
    r = O.fast(t, "t1", u); return r[0]["calls"][0]["tool"] if r else None

def test_routes():
    assert route("Add Sarah Jones to my pipeline as a booked call for Thursday, she's interested in the 12-week programme") == "crm"
    assert route("Add Sarah Jones to my pipeline", STUDENT) is None
    assert route("Give me my weekly performance report") == "report_now"
    assert route("Every Monday at 9am give me my weekly report") is None
    assert route("Get me 10 clients this month") == "plan_goal"
    assert route("Set up my whole business") == "plan_goal"
    assert route("Review my VSL https://www.loom.com/share/abc123") == "video_review"
    assert route("Write me a VSL script") is None
    assert route("Add a testimonial section to my landing page") is None

def test_fast_plan_uses_ops_first():
    assert AP.fast_plan("Give me my weekly performance report", "t1", OWNER)[0]["calls"][0]["tool"] == "report_now"

def test_crm_parse():
    p = O.parse_crm("Add Sarah Jones to my pipeline as a booked call for Thursday at 3pm, she's interested in the 12-week programme")
    assert p["name"] == "Sarah Jones" and p["stage"] == "booked" and p["when"].weekday() == 3 and p["when"].hour == 15
    assert "12-week" in p["note"]
    assert O.parse_crm("Move Tom Hart to won in the CRM")["stage"] == "won"

def test_crm_write_mock():
    r = O.crm_write(OWNER, "Sarah Jones", "booked", "interested", None)
    assert r["mode"] == "mock" and r["stage"] == "Call booked" and r["contact_id"]
    r2 = O.crm_write(OWNER, "Sarah Jones", "won")
    assert r2["existing"] and r2["contact_id"] == r["contact_id"]
    from operator_ai.adapters import ghl
    opp = [o for o in ghl.adapter().opportunities() if o.get("contactId") == r["contact_id"]]
    assert opp and opp[0]["pipelineStageId"] == "stg_won"

def test_checkin_title():
    p = AS.parse("Set up a weekly accountability check-in for my students every Friday at 5pm")
    assert p["title"] == "Student accountability check-in" and p["kind"] == "prompt" and p["dow"] == 4 and p["hour"] == 17
    assert AS.parse("Every Monday show me my scaling plan")["kind"] == "scaling"

def test_scaling_sales():
    n = SP.parse("12 clients a month, 25% close rate, 40 calls a month, price £2000")
    assert n["sales"] == 12 and n["revenue"] == 24000 and n["goal_assumed"]
    pl = SP.compute(n); assert any("goal" in a for a in pl["assumed"])

def test_want_secs():
    assert I.want_secs("make a 10 second video ad") == 10
    assert I.want_secs("a 90-second ad") == 30 and I.want_secs("video ad") == 12

def test_plan_maths():
    m = O._maths(10); assert m["calls"] == 40 and m["booked"] == 58
    pl = O.build_plan("Get me 10 clients this month", OWNER)
    assert pl["kind"] == "clients" and [s["key"] for s in pl["steps"]][0] == "maths"
    assert O.build_plan("Set up my whole business", OWNER)["kind"] == "business"
