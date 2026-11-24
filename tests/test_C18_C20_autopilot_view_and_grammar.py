"""CORRECTIONS C-18 (NEW-53): Autopilot still listed 28 old stopped jobs ("I can't run this part yet: the ... reader isn't built"), made
before L-06. Stopped jobs of a job type members can't run are left out of the default list (count given; ?all=1 shows them).
C-20 (NEW-55): "none of your ads job are in a state..." -> "ads jobs are"; "show my Autopilot jobs" with none running says how many are
stopped. CONTROLLED: no network, no AI."""
import time

from operator_ai import db, operator_brain as B, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


class T:
    def __init__(self): self.said = []
    def say(self, s): self.said.append(s)
    def emit(self, *a, **k): pass


def test_C18_default_view_hides_old_stopped_unbuilt_jobs(app, boss):
    c, tid = owner(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    with tenancy.use(tid):
        B.init(); now = time.time()
        old = B.start(user, "funnel", "Follow-up and show-up", goal={}, source={"from": "chat"}, now=now)
        B.stop(old, user, now)
    jobs = c.get("/api/operator/jobs").json()
    assert all(j["id"] != old for j in jobs["jobs"]), jobs
    assert jobs.get("hidden_stopped", 0) >= 1
    assert any(j["id"] == old for j in c.get("/api/operator/jobs?all=1").json()["jobs"])


def test_C20_grammar_and_stopped_count(app, boss):
    c, tid = owner(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    with tenancy.use(tid):
        B.init()
        db.x("UPDATE brain_jobs SET status='stopped' WHERE member=?", (user,))
        t = T(); B.control_turn(t, "pause my ads", {"username": user})
        assert "ads job are" not in t.said[-1]
        t = T(); B.control_turn(t, "show my Autopilot jobs", {"username": user})
        n = db.q("SELECT COUNT(*) n FROM brain_jobs WHERE member=? AND status='stopped'", (user,), one=True)["n"]
        if n: assert "stopped" in t.said[-1], t.said
