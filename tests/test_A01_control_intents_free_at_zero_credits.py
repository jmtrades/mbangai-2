"""FULL_AUTONOMY A-01 (NEW-15): pause / stop / resume / kill switch are always free.

On 062cbe0b a member at 0 credits typing "pause autopilot" or "stop autopilot" in chat got 402 out_of_credits, so a member who ran
out of credits couldn't stop their own ads or jobs. Control intents now pass the credit gate, run before anything that can cost
money, change the job (and goal) state, cancel what stopped work had queued, and write no charge.
CONTROLLED: a test member workspace drained to 0, no network, no AI."""
import time

import pytest

from operator_ai import control_intent as CI, credits, db, goals, operator_brain as B, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

A = "/api/mbang/agent"
SPEC = {"kind": "sandbox", "currency": "USD",
        "variants": {"v1": {"name": "Hook A", "budget": 50, "days": [{"spend": 50, "results": 0, "clicks": 10, "impressions": 1000}] * 14}}}

POSITIVE = {   # 46 phrasings -> (op, area)
    "pause autopilot": ("pause", None), "Pause Autopilot.": ("pause", None), "please pause autopilot": ("pause", None),
    "pause autopilot now": ("pause", None), "pause my autopilot": ("pause", None), "pause the autopilot please": ("pause", None),
    "pause all my jobs": ("pause", None), "pause everything": ("pause", None), "pause it all": ("pause", None), "pause": ("pause", None),
    "can you pause autopilot?": ("pause", None), "could you pause everything please": ("pause", None), "hold everything": ("pause", None),
    "pause my ads": ("pause", "ads"), "pause my ads job": ("pause", "ads"), "pause all my ads": ("pause", "ads"),
    "pause my follow-ups": ("pause", "outreach"), "freeze autopilot": ("pause", None),
    "stop autopilot": ("stop", None), "STOP AUTOPILOT": ("stop", None), "stop everything": ("stop", None), "Stop everything!": ("stop", None),
    "please stop everything now": ("stop", None), "stop all jobs": ("stop", None), "stop it all": ("stop", None), "stop it": ("stop", None),
    "turn it off": ("stop", None), "turn autopilot off": ("stop", None), "turn off autopilot": ("stop", None), "autopilot off": ("stop", None),
    "turn everything off": ("stop", None), "switch it all off": ("stop", None), "shut it down": ("stop", None), "halt autopilot": ("stop", None),
    "cancel everything": ("stop", None), "cancel all my jobs": ("stop", None), "kill autopilot": ("stop", None),
    "stop my funnel job": ("stop", "funnel"), "stop my webinar jobs": ("stop", "webinar"),
    "resume": ("resume", None), "resume autopilot": ("resume", None), "unpause autopilot": ("resume", None),
    "resume everything please": ("resume", None), "turn autopilot back on": ("resume", None), "autopilot on": ("resume", None),
    "restart my ads job": ("resume", "ads"),
}
KILL = ["kill switch", "hit the kill switch", "emergency stop", "activate the kill switch", "pull the kill switch now"]
NEGATIVE = [
    "how do I stop my ads from fatiguing?", "should I pause my ads on weekends?", "stop my ads from fatiguing", "write me a blog post",
    "when should I pause a campaign?", "what does autopilot do?", "cancel my subscription", "continue", "keep going", "end the webinar early",
    "pause for a second, I need to think about my offer", "why did you pause my ad?", "turn off the lights in my funnel",
    "stop wasting money on ads", "resume writing my sales page", "build a sales page", "more clients", "run my Meta ads",
    "can you stop sending emails at night?", "pause now",
]


def test_parser_recognises_the_control_phrasings():
    assert len(POSITIVE) + len(KILL) >= 40
    for text, (op, area) in POSITIVE.items():
        c = CI.parse(text)
        assert c and (c["op"], c["area"]) == (op, area), (text, c)
        assert CI.is_control(text)
    for text in KILL:
        c = CI.parse(text)
        assert c and c["op"] == "stop" and c["kill"] and c["area"] is None, (text, c)


def test_parser_leaves_questions_and_other_asks_alone():
    for text in NEGATIVE:
        assert CI.parse(text) is None, text
    assert CI.is_control("STOP") and CI.is_control("stop") and CI.parse("STOP") is None   # bare STOP: free, handled by the opt-out path


def _drained(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
        assert credits.empty()
    return c, tid


def _chat(c, text, tid=None):
    r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json={"text": text})
    assert r.status_code == 200, (text, r.status_code, r.text[:300])
    j = r.json(); tid = tid or j["id"]; mid = j["message_id"]
    for _ in range(300):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.1)
    raise AssertionError("turn did not finish")


def _charged(tenant):
    with tenancy.use(tenant):
        return db.q("SELECT COUNT(*) n, COALESCE(SUM(ABS(amount)),0) s FROM credit_ledger WHERE kind NOT IN ('grant','no_charge','adjust') AND ts>?",
                    (_T0[0],), one=True)


_T0 = [0.0]


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)


def test_chat_controls_work_at_zero_credits_and_charge_nothing(app, boss):
    c, ten = _drained(app)
    me = c.get("/api/me").json()
    user = (me.get("user") or me).get("username")
    with tenancy.use(ten):
        B.init(); base = time.time()
        a = B.start(user, "ads", "Meta ads", goal={"target_cpr": 40}, source=SPEC, now=base)
        w = B.start(user, "webinar", "Webinar", goal={}, source={"kind": "sandbox", "variants": {}}, now=base)
        other = B.start("someone_else", "ads", "Their ads", goal={"target_cpr": 40}, source=SPEC, now=base)
        bal0 = credits.balance()["balance"]
    _T0[0] = time.time() - 1
    st = lambda: {B.job(a)["status"], B.job(w)["status"]}

    tid, m = _chat(c, "pause autopilot")
    with tenancy.use(ten): assert st() == {"paused"}, st()
    assert "Paused 2 jobs" in m["text"] and "cost nothing" in m["text"]
    page = {j["id"]: j["status"] for j in c.get("/api/operator/jobs").json()["jobs"]}
    assert page[a] == page[w] == "paused"                                   # the Autopilot page shows it on the next read

    _, m = _chat(c, "resume", tid)
    with tenancy.use(ten): assert "paused" not in st()
    assert "Resumed 2 jobs" in m["text"]

    _, m = _chat(c, "stop autopilot", tid)
    with tenancy.use(ten): assert st() == {"stopped"}
    _, m = _chat(c, "stop everything", tid)                              # already stopped: still a 200, still free, says so
    assert "Nothing to stop" in m["text"] and "cost nothing" in m["text"]
    with tenancy.use(ten):
        assert B.job(other)["status"] == "running"                         # another member's job is never touched
        assert credits.balance()["balance"] == bal0
    assert _charged(ten)["s"] == 0, _charged(ten)


def test_page_controls_work_at_zero_credits(app, boss):
    c, ten = _drained(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    with tenancy.use(ten):
        B.init(); a = B.start(user, "ads", "Meta ads", goal={"target_cpr": 40}, source=SPEC, now=time.time())
    _T0[0] = time.time() - 1
    for op, want in (("pause", "paused"), ("resume", None), ("stop", "stopped")):
        r = c.post(f"/api/operator/all/{op}")
        assert r.status_code == 200, (op, r.status_code, r.text[:200])
        with tenancy.use(ten):
            assert (B.job(a)["status"] == want) if want else B.job(a)["status"] != "paused"
    assert _charged(ten)["s"] == 0


def test_stop_cancels_queued_approvals_and_goal_runs_free(app, boss):
    c, ten = _drained(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    with tenancy.use(ten):
        B.init(); base = time.time() - 6 * B.DAY
        a = B.start(user, "ads", "Meta ads", goal={"target_cpr": 40}, source=SPEC, now=base)
        qid = db.enqueue(None, "operator_brain", "brain-pause", "your ads account", "Hook A", "[APPROVE] pause: Hook A", "TEST DELETE ME waiting for your OK")
        db.x("INSERT INTO brain_decisions(job_id, ts, day, stage, variant, action, queue_id, status, entry) VALUES(?,?,?,?,?,?,?,?,?)",
             (a, time.time(), 5, "act", "v1", "pause", qid, "queued", "TEST DELETE ME queued pause"))   # a pause waiting for the member's OK
        queued = [r["queue_id"] for r in db.q("SELECT queue_id FROM brain_decisions WHERE job_id=? AND queue_id IS NOT NULL", (a,))]
        assert queued and all(db.q("SELECT status FROM queue WHERE id=?", (q,), one=True)["status"] == "pending" for q in queued)
        goals.init()
        rid = "gTESTA01"
        db.x("INSERT INTO goal_runs(id, username, goal, kind, status, thread_id, created, updated) VALUES(?,?,?,?,?,?,?,?)",
             (rid, user, "TEST DELETE ME book 5 calls", "growth", "running", None, time.time(), time.time()))
        db.x("INSERT INTO goal_steps(id, run_id, idx, role, tool, label, status) VALUES(?,?,?,?,?,?,?)", ("sTESTA01", rid, 0, "setter", "outreach", "Send openers", "queued"))
        db.enqueue(None, f"goal:{rid}", "outreach", "email", "TEST DELETE ME lead", "Hi", "TEST DELETE ME opener")
    _T0[0] = time.time() - 1
    _, m = _chat(c, "stop everything")
    with tenancy.use(ten):
        assert B.job(a)["status"] == "stopped"
        assert all(db.q("SELECT status FROM queue WHERE id=?", (q,), one=True)["status"] == "rejected" for q in queued)   # queued sends cancelled
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"] == "stopped"
        assert db.q("SELECT status FROM goal_steps WHERE id='sTESTA01'", one=True)["status"] == "skipped"
        assert not db.q("SELECT 1 FROM queue WHERE agent=? AND status='pending'", (f"goal:{rid}",))
    assert "goal" in m["text"] and "cost nothing" in m["text"]
    assert _charged(ten)["s"] == 0


def test_bare_stop_in_chat_stops_that_chats_goal_free(app, boss):
    c, ten = _drained(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    tid, _ = _chat(c, "pause autopilot")
    with tenancy.use(ten):
        goals.init()
        db.x("INSERT INTO goal_runs(id, username, goal, kind, status, thread_id, created, updated) VALUES(?,?,?,?,?,?,?,?)",
             ("gTESTA01b", user, "TEST DELETE ME goal", "growth", "running", tid, time.time(), time.time()))
    _T0[0] = time.time() - 1
    _, m = _chat(c, "STOP", tid)
    with tenancy.use(ten):
        assert db.q("SELECT status FROM goal_runs WHERE id='gTESTA01b'", one=True)["status"] == "stopped"
    assert _charged(ten)["s"] == 0
