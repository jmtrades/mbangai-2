"""Durable job queue (SQLite) + in-process worker pool.
 - idempotency: every job has a unique idem_key; enqueueing the same key returns the existing job (no duplicate work)
 - retries: failed jobs retry with exponential backoff up to max_attempts; handlers are written to be idempotent
 - concurrency: N worker threads (settings.llm_concurrency); the LLM is the bottleneck, SQLite writes are serialized by db._lock"""
import os
import json, threading, time, traceback
from . import db

SCHEMA = """CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3,
  idem_key TEXT UNIQUE, batch TEXT, result TEXT, error TEXT, created REAL, not_before REAL DEFAULT 0, started REAL, finished REAL, worker TEXT)"""
HANDLERS = {}
_workers = []; _stop = threading.Event()

def init(): db.x(SCHEMA); db.x("CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, not_before)"); db.x("CREATE INDEX IF NOT EXISTS jobs_batch ON jobs(batch)")
def handler(kind):
    def deco(fn): HANDLERS[kind] = fn; return fn
    return deco

def enqueue(kind, payload, idem_key, batch=None, max_attempts=3):
    ex = db.q("SELECT id FROM jobs WHERE idem_key=?", (idem_key,), one=True)
    if ex: return ex["id"]
    try:
        return db.x("INSERT INTO jobs(kind,payload,status,idem_key,batch,created,max_attempts) VALUES(?,?,?,?,?,?,?)", (kind, json.dumps(payload), "queued", idem_key, batch, time.time(), max_attempts))
    except Exception:
        return db.q("SELECT id FROM jobs WHERE idem_key=?", (idem_key,), one=True)["id"]

def _claim(name):
    with db._lock, db.conn() as c:
        r = c.execute("SELECT id FROM jobs WHERE status='queued' AND not_before<=? ORDER BY id LIMIT 1", (time.time(),)).fetchone()
        if not r: return None
        n = c.execute("UPDATE jobs SET status='running', started=?, attempts=attempts+1, worker=? WHERE id=? AND status='queued'", (time.time(), name, r["id"])).rowcount
        return dict(c.execute("SELECT * FROM jobs WHERE id=?", (r["id"],)).fetchone()) if n else None

def _loop(name, _db=None):
    if _db: db.bind(_db)        # job workers serve the database that started them (the demo one in production)
    while not _stop.is_set():
        try: j = _claim(name)
        except Exception:   # ent-v1: a busy/locked db used to kill this worker thread for good; back off and retry instead.
            if _db and not os.path.exists(_db): return   # its database was removed (test teardown, wiped workspace): stop quietly
            _stop.wait(min(5.0, 0.5 * (2 ** min(getattr(_loop, "_fails", 0), 3)))); continue
        if not j:
            _reap_stale(); _stop.wait(0.3); continue
        try:
            res = HANDLERS[j["kind"]](json.loads(j["payload"]))
            _write("UPDATE jobs SET status='done', result=?, finished=? WHERE id=?", (json.dumps(res, default=str)[:4000], time.time(), j["id"]))
        except BaseException as e:   # hardening2: nothing a handler raises (or a locked db afterwards) may kill this worker thread
            if isinstance(e, (KeyboardInterrupt, SystemExit)) and _stop.is_set(): raise
            err = f"{type(e).__name__}: {e}"[:300]
            try:
                if j["attempts"] < j["max_attempts"]:
                    _write("UPDATE jobs SET status='queued', error=?, not_before=? WHERE id=?", (err, time.time() + 2 ** j["attempts"], j["id"]))
                else:
                    _write("UPDATE jobs SET status='failed', error=?, finished=? WHERE id=?", (err, time.time(), j["id"])); traceback.print_exc()
            except Exception: traceback.print_exc()   # left 'running': _reap_stale / the next start puts it back on the queue

STALE_S = float(os.environ.get("OPERATOR_JOB_STALE_S", "2700"))
_last_reap = [0.0]
def _write(sql, args, tries=6):
    """A short retry for 'database is locked' so a finished job's result is never lost to a busy moment."""
    for i in range(tries):
        try: return db.x(sql, args)
        except Exception:
            if i + 1 == tries: raise
            _stop.wait(min(2.0, 0.1 * (2 ** i)))
def _reap_stale():
    """A job 'running' far longer than any handler takes (its worker hung or the process was frozen/killed mid-job) goes back
    on the queue (handlers are idempotent), or is marked failed once it has used its attempts. Never more than once a minute."""
    now = time.time()
    if now - _last_reap[0] < 60: return
    _last_reap[0] = now
    try:
        db.x("UPDATE jobs SET status='queued', error='recovered: stuck running', not_before=? WHERE status='running' AND started<? AND attempts<max_attempts", (now, now - STALE_S))
        db.x("UPDATE jobs SET status='failed', error='stuck running past its attempts', finished=? WHERE status='running' AND started<? AND attempts>=max_attempts", (now, now - STALE_S))
    except Exception: pass

def start(n):
    init()
    db.x("UPDATE jobs SET status='queued' WHERE status='running'")   # recover jobs orphaned by a restart (handlers are idempotent)
    alive = [w for w in _workers if w.is_alive()]
    for i in range(len(alive), n):
        t = threading.Thread(target=_loop, args=(f"w{i}", db.path()), daemon=True); t.start(); _workers.append(t)
    return len([w for w in _workers if w.is_alive()])

def stop(timeout=2.0):
    """perfect-v1: stop the worker threads before interpreter teardown. They used to keep polling a temp DB that atexit had
    already deleted while native libraries unloaded under them (pytest 'terminate called...' exit 134)."""
    _stop.set()
    for w in list(_workers):
        try: w.join(timeout / max(1, len(_workers)))
        except Exception: pass
import atexit as _atexit
_atexit.register(stop)   # LIFO: runs before the earlier-registered temp-dir cleanup in tests/conftest.py

def alive(): return sum(w.is_alive() for w in _workers)
def batch_status(batch):
    rows = db.q("SELECT status, COUNT(*) n FROM jobs WHERE batch=? GROUP BY status", (batch,))
    t = db.q("SELECT MIN(created) a, MAX(finished) b FROM jobs WHERE batch=?", (batch,), one=True)
    return {"counts": {r["status"]: r["n"] for r in rows}, "started": t["a"], "last_finished": t["b"]}
