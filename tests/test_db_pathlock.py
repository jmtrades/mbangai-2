"""Scale: db._lock is per database file. Two workspaces never wait on each other; one workspace stays serialised."""
import threading, time
from operator_ai import db

def _hold(p, secs, ev):
    with db.use(p):
        with db._lock: ev.set(); time.sleep(secs)

def test_other_db_not_blocked_same_db_blocked(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    ev = threading.Event(); t = threading.Thread(target=_hold, args=(a, 0.6, ev)); t.start(); ev.wait(2)
    t0 = time.time()
    with db.use(b):
        with db._lock: pass
    assert time.time() - t0 < 0.2                     # different workspace: no wait
    t0 = time.time()
    with db.use(a):
        with db._lock: pass
    assert time.time() - t0 > 0.3                     # same workspace: waits its turn
    t.join()

def test_queries_still_work_and_nest_by_path(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    for p in (a, b):
        with db.use(p): db.x("CREATE TABLE t(v)"); db.x("INSERT INTO t VALUES(1)")
    with db.use(a):
        with db._lock:
            with db.use(b): assert db.q("SELECT v FROM t") == [{"v": 1}]   # holding a's lock never blocks b
