"""Launch list P0-07: closures made in a loop must keep the value of THEIR iteration.

Two product sites started a background thread per loop item with a closure that read the loop's context variable late:
creative_jobs.resume_paused and paused_builds.resume_paused. A thread that got going after the loop had moved on ran its job
inside the NEXT item's contextvars.Context (and two threads entering one Context at once is a RuntimeError, so one resume was lost).
These tests start the threads late on purpose (after the loop has finished) and check every job still runs in its own context.
"""
import contextvars
import threading as _real_threading

import pytest

MARK = contextvars.ContextVar("p0_07_mark", default=None)


class _LateThreads:
    """Stands in for the module's `threading`: Thread.start() only queues the target, so the test decides when it runs."""

    def __init__(self):
        self.queued = []
        outer = self

        class Thread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
                self._call = lambda: target(*args, **(kwargs or {}))
                self.name = name

            def start(self):
                outer.queued.append(self)

        self.Thread = Thread

    def __getattr__(self, name):
        return getattr(_real_threading, name)

    def run_all(self):
        for t in list(self.queued):
            t._call()


@pytest.fixture
def late(monkeypatch):
    from operator_ai import credits, db
    monkeypatch.setattr(credits, "balance", lambda *a, **k: {"charged": False})   # not charged: every paused item is affordable
    monkeypatch.setattr(db, "audit", lambda *a, **k: None)
    return _LateThreads()


def test_creative_jobs_resume_runs_each_job_in_its_own_context(monkeypatch, late):
    from operator_ai import creative_jobs as CJ
    jobs = {f"j{i}": {"status": "paused_for_credits", "tenant": "t1", "need_credits": 1, "paused_at": i} for i in (1, 2, 3)}
    seen = []
    monkeypatch.setattr(CJ, "threading", late)
    monkeypatch.setattr(CJ, "_tenant_id", lambda: "t1")
    monkeypatch.setattr(CJ, "_load", lambda: jobs)
    monkeypatch.setattr(CJ, "_set", lambda jid, **kw: MARK.set(jid))   # runs just before the loop copies the context for this job
    monkeypatch.setattr(CJ, "run", lambda jid: seen.append((jid, MARK.get())))
    assert CJ.resume_paused() == ["j1", "j2", "j3"]
    assert [t.name for t in late.queued] == ["resume-j1", "resume-j2", "resume-j3"]
    late.run_all()   # every thread starts only now, after the loop is over
    assert seen == [("j1", "j1"), ("j2", "j2"), ("j3", "j3")]


def test_paused_builds_resume_runs_each_build_in_its_own_context(monkeypatch, late):
    from operator_ai import paused_builds as PB
    rows = [{"id": f"p{i}", "need": 1, "action": "funnel_build"} for i in (1, 2, 3)]
    seen = []

    class _Db:
        @staticmethod
        def q(sql, *a, **k): return rows if "status='paused'" in sql else []
        @staticmethod
        def audit(*a, **k): return None

    monkeypatch.setattr(PB, "threading", late)
    monkeypatch.setattr(PB, "db", _Db)
    monkeypatch.setattr(PB, "_init", lambda: None)
    monkeypatch.setattr(PB, "_requeue_stale", lambda now=None: None)
    monkeypatch.setattr(PB, "_claim", lambda pid: (MARK.set(pid), True)[1])   # runs just before the loop copies the context for this build
    monkeypatch.setattr(PB, "resume_one", lambda pid: seen.append((pid, MARK.get())))
    assert PB.resume_paused(background=True) == ["p1", "p2", "p3"]
    late.run_all()
    assert seen == [("p1", "p1"), ("p2", "p2"), ("p3", "p3")]


def test_two_late_resume_threads_do_not_share_one_context(monkeypatch, late):
    """The visible failure: two real threads that entered the SAME Context at once raised "cannot enter context ... already entered",
    so one paused job never resumed. With one Context per job both run side by side."""
    from operator_ai import creative_jobs as CJ
    jobs = {f"j{i}": {"status": "paused_for_credits", "tenant": "t1", "need_credits": 1, "paused_at": i} for i in (1, 2)}
    both_in = _real_threading.Barrier(2, timeout=10)
    done, errors = [], []

    def run(jid):
        both_in.wait()   # hold this job's Context entered until the other job is inside its own
        done.append(jid)

    monkeypatch.setattr(CJ, "threading", late)
    monkeypatch.setattr(CJ, "_tenant_id", lambda: "t1")
    monkeypatch.setattr(CJ, "_load", lambda: jobs)
    monkeypatch.setattr(CJ, "_set", lambda jid, **kw: None)
    monkeypatch.setattr(CJ, "run", run)
    assert CJ.resume_paused() == ["j1", "j2"]

    def go(t):
        try: t._call()
        except Exception as e:
            errors.append(e); both_in.abort()

    ts = [_real_threading.Thread(target=go, args=(t,), daemon=True) for t in late.queued]
    for t in ts: t.start()
    for t in ts: t.join(20)
    assert not errors, errors
    assert sorted(done) == ["j1", "j2"]
