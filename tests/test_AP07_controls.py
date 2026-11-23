"""CLAUDE_AUTOPILOT_TRAINING_d108d5db AP-07 (section 2.6): pause, resume and STOP work per job and for all jobs, from the page (routes)
and from chat ("pause autopilot", "resume autopilot", "stop my ads job"). Stop leaves the platform objects as they are and only stops
future checks: a stopped job is never checked again and no write reaches the account. Another member's jobs are never touched."""
import pytest

from operator_ai import db, office, operator_brain as B

DAY = B.DAY
SPEC = {"kind": "sandbox", "currency": "USD",
        "variants": {"v1": {"name": "Hook A", "budget": 50, "days": [{"spend": 50, "results": 0, "clicks": 10, "impressions": 1000}] * 14}}}


class T:
    def __init__(self): self.events, self.text = [], ""
    def emit(self, ev): self.events.append(ev); return ev
    def step(self, sid, **kw): return self.emit({"t": "step", "id": sid, **kw})
    def say(self, t, pace=True): self.text += t + "\n"


@pytest.fixture()
def owner():
    from tests.test_v2 import client
    c = client("owner"); B.init(); return c


def _jobs(member="owner_demo", base=1_800_000_000.0):
    a = B.start(member, "ads", "Meta ads", goal={"target_cpr": 40}, source=SPEC, now=base)
    w = B.start(member, "webinar", "Webinar", goal={}, source={"kind": "sandbox", "variants": {}}, now=base)
    return a, w


def _chat(text, user):
    t = T(); r = office.chat_turn(t, text, user, 1); return r, t


def test_stop_one_job_from_the_page_ends_future_checks(owner):
    a, w = _jobs()
    r = owner.post(f"/api/operator/jobs/{a}/stop")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "stopped" and "left as they are" in r.json()["timeline"][-1]["text"]
    assert B.check(a, 1_800_000_000.0 + 5 * DAY) == []                       # never checked again
    assert B.tick_due(1_800_000_000.0 + 5 * DAY) >= 0 and B.job(a)["status"] == "stopped"
    assert not db.q("SELECT 1 FROM brain_sandbox WHERE job_id=?", (a,))       # nothing changed on the account
    assert B.job(w)["status"] == "running"
    assert owner.post(f"/api/operator/jobs/{a}/resume").status_code == 409    # stopped is final; start a new job instead


def test_pause_resume_and_stop_all_from_the_page(owner):
    a, w = _jobs()
    other = B.start("someone_else", "ads", "Their ads", goal={"target_cpr": 40}, source=SPEC, now=1_800_000_000.0)
    def mine(*st): return {r["id"] for r in db.q("SELECT id, status FROM brain_jobs WHERE member='owner_demo'") if r["status"] in st}
    live = mine("running", "blocked", "needs_member")
    r = owner.post("/api/operator/all/pause").json()
    assert {j["id"] for j in r["jobs"]} == live and {a, w} <= live and r["changed"] == len(live)
    assert {B.job(a)["status"], B.job(w)["status"]} == {"paused"} and B.job(other)["status"] == "running"
    assert {j["id"] for j in owner.post("/api/operator/all/resume").json()["jobs"]} == live
    assert {B.job(a)["status"], B.job(w)["status"]} <= {"running", "blocked", "needs_member"}
    assert {a, w} <= {j["id"] for j in owner.post("/api/operator/all/stop").json()["jobs"]}
    assert {B.job(a)["status"], B.job(w)["status"]} == {"stopped"} and B.job(other)["status"] == "running"
    assert owner.post("/api/operator/all/explode").status_code == 404


def test_chat_controls(owner):
    a, w = _jobs()
    user = dict(db.q("SELECT * FROM users WHERE username='owner_demo'", one=True))
    r, t = _chat("pause autopilot", user)
    assert r is True and "paused" in t.text.lower() and {B.job(a)["status"], B.job(w)["status"]} == {"paused"}
    r, t = _chat("resume autopilot", user)
    assert r is True and B.job(a)["status"] != "paused"
    r, t = _chat("stop my ads job", user)
    assert r is True and B.job(a)["status"] == "stopped" and B.job(w)["status"] != "stopped"
    assert "left as they are" in t.text
    r, t = _chat("stop my funnel job", user)
    assert r is True and "no funnel job" in t.text.lower()
    # ordinary sentences are not controls
    for s in ("how do I stop my ads from fatiguing?", "should I pause my ads on weekends?"):
        r, _ = _chat(s, user)
        assert r is not True or B.job(w)["status"] != "stopped"
    assert B.job(w)["status"] != "stopped"
