"""Package 28: webinar tasks are unique across worker PROCESSES and restarts, enforced by the workspace database (webinar_tasks
PRIMARY KEY + INSERT OR IGNORE claim, compare-and-set takeover of a crashed claim), not by an in-memory lock or set.
The race tests start real separate Python processes (subprocess) against the same temp data dir; nothing is sent (drafts only)."""
import json, os, subprocess, sys, time
from operator_ai import tenancy, db, webinarrun as WR, webinar_system as W
from tests.exec_fakes import tenant

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = r"""
import json, sys, time
sys.path.insert(0, sys.argv[1])
from operator_ai import tenancy, webinarrun as WR, webinar_system as W
t, mode, slug, tok, go = sys.argv[2:7]
with tenancy.use(t):
    W._task_init()
    while time.time() < float(go): time.sleep(0.002)          # every process starts the race at the same instant
    if mode == "draft":
        out = [WR._q({"slug": slug}, {"token": tok}, "webinar-reminder", "email", "demo.reg@example.test", "Tomorrow: DEMO training",
                     "Hi DEMO, the training is tomorrow.", "reminder-24h") for _ in range(3)]
    else:
        out = [W.claim_task(f"race:{slug}:{tok}")[0] for _ in range(3)]
print("RESULT " + json.dumps(out))
"""

def _race(t, mode, slug, tok, n=6, lead=12.0):
    go = time.time() + lead   # long enough for every child to finish importing before the start line
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, ROOT, t, mode, slug, tok, str(go)], cwd=ROOT, env={**os.environ},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(n)]
    outs = []
    for p in procs:
        o, e = p.communicate(timeout=180)
        assert p.returncode == 0, e[-2000:]
        line = [x for x in o.splitlines() if x.startswith("RESULT ")]; assert line, (o[-500:], e[-1500:])
        outs.append(json.loads(line[-1][7:]))
    return outs

def _rows(key):
    return db.q("SELECT id, status FROM queue WHERE meta LIKE ?", (f'%"task_key": {json.dumps(key)}%',))

def test_processes_racing_to_claim_the_same_task_get_exactly_one_winner():
    t = tenant()
    outs = _race(t, "claim", "racewebinar", "tokclaim0000")
    flat = [x for o in outs for x in o]
    assert len(flat) == 18 and flat.count("new") == 1 and set(flat) <= {"new", "busy", "exists"}
    with tenancy.use(t):
        r = db.q("SELECT * FROM webinar_tasks WHERE key=?", ("race:racewebinar:tokclaim0000",), one=True)
        assert r and r["claimed_by"] and not r["done_at"]   # claimed once; never finished here (the claim test makes no draft)

def test_processes_racing_to_draft_the_same_reminder_create_one_draft():
    t = tenant()
    outs = _race(t, "draft", "racewebinar2", "tokdraft0000")
    key = "webinar_run:racewebinar2:tokdraft0000:reminder-24h"
    with tenancy.use(t):
        rows = _rows(key); assert len(rows) == 1 and rows[0]["status"] in ("pending", "blocked_guardrail")
        ids = {x for o in outs for x in o if x is not None}
        assert ids == {rows[0]["id"]}                       # every process that got an answer got THE draft; losers mid-race got None, never a second
        assert db.q("SELECT qid, done_at FROM webinar_tasks WHERE key=?", (key,), one=True)["qid"] == rows[0]["id"]

def test_restart_finds_the_existing_task_instead_of_drafting_again():
    t = tenant(); key = "webinar_run:restartweb:tokrestart00:reminder-24h"
    with tenancy.use(t):   # the worker before the restart drafted it
        q1 = WR._q({"slug": "restartweb"}, {"token": "tokrestart00"}, "webinar-reminder", "email", "demo.reg@example.test", "S", "Hi DEMO", "reminder-24h")
        assert q1
    outs = _race(t, "draft", "restartweb", "tokrestart00", n=2, lead=8.0)   # brand-new processes after the restart: no shared memory with the first
    assert {x for o in outs for x in o} == {q1}
    with tenancy.use(t): assert [r["id"] for r in _rows(key)] == [q1]

def test_crash_after_claim_before_draft_is_taken_over_once():
    t = tenant(); key = "webinar_run:crashweb:tokcrash0000:reminder-24h"
    with tenancy.use(t):
        W._task_init()
        db.x("INSERT INTO webinar_tasks(key, claimed_by, claimed_at) VALUES(?,?,?)", (key, "99999:1", time.time() - W.TASK_STALE - 5))   # the worker died
        assert W.claim_task(key)[0] == "new"                 # stale claim: taken over by compare-and-set
        db.x("UPDATE webinar_tasks SET claimed_at=? WHERE key=?", (time.time() - W.TASK_STALE - 5, key))
        q = WR._q({"slug": "crashweb"}, {"token": "tokcrash0000"}, "webinar-reminder", "email", "demo.reg@example.test", "S", "Hi DEMO", "reminder-24h")
        assert q and len(_rows(key)) == 1
        assert WR._q({"slug": "crashweb"}, {"token": "tokcrash0000"}, "webinar-reminder", "email", "demo.reg@example.test", "S", "Hi DEMO", "reminder-24h") == q

def test_crash_after_draft_before_finish_adopts_the_draft_never_a_second():
    t = tenant(); key = "webinar_run:crash2web:tokcrash2000:reminder-1h"
    with tenancy.use(t):
        W._task_init()
        qid = db.enqueue(None, "webinar_run", "webinar-reminder", "email", "demo.reg@example.test", "S", "Hi DEMO",
                         meta={"webinar_run": "crash2web", "registrant": "tokcrash2000", "template": "reminder-1h", "task_key": key})
        db.x("INSERT INTO webinar_tasks(key, claimed_by, claimed_at) VALUES(?,?,?)", (key, "99999:2", time.time() - W.TASK_STALE - 5))
        assert WR._q({"slug": "crash2web"}, {"token": "tokcrash2000"}, "webinar-reminder", "email", "demo.reg@example.test", "S", "Hi DEMO", "reminder-1h") == qid
        assert len(_rows(key)) == 1 and db.q("SELECT done_at FROM webinar_tasks WHERE key=?", (key,), one=True)["done_at"]

def test_a_live_claim_held_by_another_worker_is_not_stolen():
    t = tenant(); key = "webinar_run:busyweb:tokbusy00000:confirmation"
    with tenancy.use(t):
        W._task_init()
        db.x("INSERT INTO webinar_tasks(key, claimed_by, claimed_at) VALUES(?,?,?)", (key, "99999:3", time.time()))   # another worker, mid-draft
        assert WR._q({"slug": "busyweb"}, {"token": "tokbusy00000"}, "webinar-confirmation", "email", "demo.reg@example.test", "S", "Hi DEMO", "confirmation") is None
        assert _rows(key) == []

def test_noshow_and_registration_drafts_are_claimed_per_person_and_step():
    t = tenant(); u = {"role": "owner", "username": "boss"}
    with tenancy.use(t):
        ev = W.create("run a webinar on booked calls for my offer Client Engine Coaching", u, starts=time.time() - 3 * 3600)
        r = W.register(ev["id"], "Real Reg", "real.reg@example.test")
        n1 = W.queue_person(ev["id"], r, base=""); n2 = W.queue_person(ev["id"], r, base="")     # a retried registration hook
        assert n1 > 0 and n2 == 0
        reminders = db.q("SELECT id FROM queue WHERE agent='webinar_system' AND kind LIKE 'webinar reminder%'")
        assert len(reminders) == n1
        a = W.queue_noshows(ev["id"], base="")
        e2 = W.load(ev["id"]); e2.pop("noshow_done", None); W.save(e2)                         # a restart that lost the done flag
        b = W.queue_noshows(ev["id"], base="")
        assert a > 0 and b == 0 and len(db.q("SELECT id FROM queue WHERE agent='webinar_system' AND kind LIKE 'webinar no-show%'")) == a
