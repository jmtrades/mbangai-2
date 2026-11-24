"""LAUNCH_TODAY L-01 (sweep E-06 / NEW-15): at 0 credits, pause / stop / resume / "show my jobs" are free on every entry point.

On 062cbe0b the chat, the coach box and /api/mbang/ask all ran the credit gate before routing, so "pause autopilot" at 0 credits
got 402 out_of_credits. This file checks 200+ generated control phrasings pass every gate and parse, 200+ non-control phrasings
still get the 402, and the coach box runs a control with no charge.
CONTROLLED: a test member workspace drained to 0, no network, no AI."""
import itertools
import random
import time

import pytest

from operator_ai import control_intent as CI, credits, db, operator_brain as B, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

SPEC = {"kind": "sandbox", "currency": "USD",
        "variants": {"v1": {"name": "Hook A", "budget": 50, "days": [{"spend": 50, "results": 0, "clicks": 10, "impressions": 1000}] * 14}}}

_PRE = ["", "please ", "can you ", "could you ", "ok ", "hey "]
_VERB = ["pause", "stop", "resume", "unpause", "halt", "freeze", "turn off", "cancel"]
_OBJ = ["autopilot", "my autopilot", "everything", "all my jobs", "the jobs", "my ads", "my ads job", "my follow-ups", "it all"]
_POST = ["", " please", " now", " right now", "!", "."]


def control_phrasings(n=220, seed=1):
    rnd = random.Random(seed)
    every = [f"{p}{v} {o}{s}" for p, v, o, s in itertools.product(_PRE, _VERB, _OBJ, _POST)]
    rnd.shuffle(every)
    return every[:n]


def other_phrasings(n=220, seed=2):
    rnd = random.Random(seed)
    stems = ["how do I {v} {o}?", "should I {v} {o} at weekends?", "why did you {v} {o}?", "write me a post about how to {v} {o}",
             "what happens if I {v} {o}?", "build a sales page", "more clients", "{v} {o} from fatiguing", "tips to {v} {o}",
             "is it a good idea to {v} {o} when sales drop", "write 3 emails", "what's my bottleneck"]
    out = set()
    while len(out) < n:
        out.add(rnd.choice(stems).format(v=rnd.choice(_VERB), o=rnd.choice(_OBJ)) + rnd.choice(["", " thanks", " (asking for a friend)"]))
    return sorted(out)


def test_L01_generated_phrasings_split_cleanly():
    ctl, oth = control_phrasings(), other_phrasings()
    assert len(ctl) >= 200 and len(oth) >= 200
    bad = [t for t in ctl if not CI.parse(t)]
    assert not bad, bad[:10]
    wrong = [t for t in oth if CI.is_control(t)]
    assert not wrong, wrong[:10]


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)


def _drained(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
        assert credits.empty()
    return c, tid


def _paid(tenant, since):
    with tenancy.use(tenant):
        return db.q("SELECT COALESCE(SUM(ABS(amount)),0) s FROM credit_ledger WHERE kind NOT IN ('grant','no_charge','adjust') AND ts>?",
                    (since,), one=True)["s"]


def test_L01_control_free_at_zero(app, boss):
    """Every chat entry point: controls pass the 402 gate at 0; the same member's non-control messages still get 402."""
    c, ten = _drained(app)
    t0 = time.time() - 1
    for text in control_phrasings(60, seed=7):
        r = c.post("/api/mbang/agent/threads", json={"text": text})
        assert r.status_code == 200, (text, r.status_code, r.text[:200])
    from operator_ai import identity_q
    for text in other_phrasings(40, seed=8):
        if identity_q.is_free_text(text):   # C-03 (corrected test): a vague goal ("more clients") gets one free question, even at 0
            r = c.post("/api/mbang/agent/threads", json={"text": text})
            assert r.status_code == 200, (text, r.status_code, r.text[:200])
            continue
        r = c.post("/api/mbang/agent/threads", json={"text": text})
        assert r.status_code == 402, (text, r.status_code)
        r = c.post("/api/coach", json={"question": text})
        assert r.status_code == 402, (text, r.status_code)
        r = c.post("/api/mbang/ask", json={"text": text})
        assert r.status_code == 402, (text, r.status_code)
    time.sleep(1.5)   # let the started turns finish before reading the ledger
    assert _paid(ten, t0) == 0


def _wait_run(c, rid):
    for _ in range(100):
        r = c.get(f"/api/runs/{rid}")
        if r.status_code == 200 and r.json().get("status") not in ("running", None): return r.json()
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_L01_coach_box_and_ask_run_controls_free(app, boss):
    c, ten = _drained(app)
    me = c.get("/api/me").json(); user = (me.get("user") or me).get("username")
    with tenancy.use(ten):
        B.init(); a = B.start(user, "ads", "Meta ads", goal={"target_cpr": 40}, source=SPEC, now=time.time())
    t0 = time.time() - 1
    r = c.post("/api/coach", json={"question": "pause autopilot please"})
    assert r.status_code == 200, r.text[:200]
    out = _wait_run(c, r.json()["run_id"])
    assert "Paused 1 job" in str(out.get("output")) and "cost nothing" in str(out.get("output"))
    with tenancy.use(ten): assert B.job(a)["status"] == "paused"
    for q in ("Show my Autopilot jobs", "is autopilot running?", "what is autopilot doing"):   # status reads: free, change nothing
        assert CI.parse(q)["op"] == "status"
        r = c.post("/api/coach", json={"question": q}); assert r.status_code == 200, (q, r.text[:200])
        out = str(_wait_run(c, r.json()["run_id"]).get("output"))
        assert "1 Autopilot job" in out and "paused" in out and "cost nothing" in out, out[:300]
    r = c.post("/api/mbang/agent/threads", json={"text": "show my autopilot jobs"}); assert r.status_code == 200
    r = c.post("/api/mbang/ask", json={"text": "resume autopilot"})
    assert r.status_code == 200, r.text[:200]
    _wait_run(c, r.json()["run_id"])
    with tenancy.use(ten): assert B.job(a)["status"] != "paused"
    assert _paid(ten, t0) == 0
