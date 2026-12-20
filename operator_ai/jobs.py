"""Durable job queue (SQLite) + in-process worker pool.
 - idempotency: every job has a unique idem_key; enqueueing the same key returns the existing job (no duplicate work)
 - retries: failed jobs retry with exponential backoff up to max_attempts; handlers are written to be idempotent
 - concurrency: N worker threads (settings.llm_concurrency); the LLM is the bottleneck, SQLite writes are serialized by db._lock"""
import os
import json, threading, time, traceback, secrets, contextvars
from . import db

SCHEMA = """CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3,
  idem_key TEXT UNIQUE, batch TEXT, result TEXT, error TEXT, created REAL, not_before REAL DEFAULT 0, started REAL, finished REAL, worker TEXT)"""
HANDLERS = {}
# hardening3: every run of a job holds a claim token. Only the current claim may write the job's result, a reaped job's old thread
# finds its claim gone (its late result is dropped, never applied twice), and handlers can fence side effects with still_mine()
# and effect_once(key) (a unique row per side effect, so a re-run never repeats one).
EFFECTS = "CREATE TABLE IF NOT EXISTS job_effects(key TEXT PRIMARY KEY, job_id INTEGER, claim TEXT, at REAL)"
_CUR = contextvars.ContextVar("job_claim", default=None)
def _pstart(pid):
    from .proc_start import pstart   # /proc on Linux (unchanged); GetProcessTimes on Windows, where /proc does not exist
    return pstart(pid)
PROC = f"{os.getpid()}:{_pstart(os.getpid())}"
def _proc_gone(claim):
    """The process that took this claim is gone (pid reused -> different start time). Same box, so /proc answers at once."""
    try:
        pid, st = str(claim).split(":")[:2]
        return _pstart(pid) != st
    except Exception: return True
_workers = []; _stop = threading.Event()

def init():
    db.x(SCHEMA); db.x("CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, not_before)"); db.x("CREATE INDEX IF NOT EXISTS jobs_batch ON jobs(batch)")
    try: db.x("ALTER TABLE jobs ADD COLUMN claim TEXT")
    except Exception: pass   # already there
    db.x(EFFECTS)

def current(): return _CUR.get()
def still_mine():
    """True while this thread's run still holds the job (it wasn't reaped and handed to another worker)."""
    c = _CUR.get()
    if not c: return True
    r = db.q("SELECT claim FROM jobs WHERE id=?", (c["id"],), one=True)
    return bool(r) and r["claim"] == c["claim"]
def effect_once(key):
    """Record a side effect before doing it. False -> some run of this job already did it: skip. Also False if the claim is lost."""
    c = _CUR.get() or {}
    if c and not still_mine(): return False
    try:
        db.x("INSERT INTO job_effects(key,job_id,claim,at) VALUES(?,?,?,?)", (str(key), c.get("id"), c.get("claim"), time.time())); return True
    except Exception: return False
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
    # Empty queues are checked by every worker several times a second. Reuse
    # the thread's connection, never the result of a previous queue read.
    with db.locked_statements() as c:
        r = c.execute("SELECT id FROM jobs WHERE status='queued' AND not_before<=? ORDER BY id LIMIT 1", (time.time(),)).fetchone()
        if not r: return None
        tok = f"{PROC}:{name}:{secrets.token_hex(4)}"
        n = c.execute("UPDATE jobs SET status='running', started=?, attempts=attempts+1, worker=?, claim=? WHERE id=? AND status='queued' AND not_before<=?", (time.time(), name, tok, r["id"], time.time())).rowcount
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
        tok = _CUR.set({"id": j["id"], "claim": j.get("claim"), "key": f"job:{j['id']}"})
        try:
            if not still_mine(): continue   # reaped between claim and start
            res = HANDLERS[j["kind"]](json.loads(j["payload"]))
            if not _write("UPDATE jobs SET status='done', result=?, finished=?, claim=NULL WHERE id=? AND claim=?", (json.dumps(res, default=str)[:4000], time.time(), j["id"], j.get("claim"))):
                print(f"[jobs] job {j['id']} finished after it was reaped; its late result was dropped (claim lost)", flush=True)
        except BaseException as e:   # hardening2: nothing a handler raises (or a locked db afterwards) may kill this worker thread
            if isinstance(e, (KeyboardInterrupt, SystemExit)) and _stop.is_set(): raise
            err = f"{type(e).__name__}: {e}"[:300]
            try:
                if j["attempts"] < j["max_attempts"]:
                    _write("UPDATE jobs SET status='queued', error=?, not_before=?, claim=NULL WHERE id=? AND claim=?", (err, time.time() + 2 ** j["attempts"], j["id"], j.get("claim")))
                else:
                    _write("UPDATE jobs SET status='failed', error=?, finished=?, claim=NULL WHERE id=? AND claim=?", (err, time.time(), j["id"], j.get("claim"))); traceback.print_exc()
            except Exception: traceback.print_exc()   # left 'running': _reap_stale / the next start puts it back on the queue
        finally: _CUR.reset(tok)

STALE_S = float(os.environ.get("OPERATOR_JOB_STALE_S", "2700"))
_last_reap = [0.0]
def _xc(sql, args=()):
    """Run one write and return how many rows it changed (db.x returns lastrowid, which says nothing for an UPDATE)."""
    with db.locked_statements() as c: return c.execute(sql, args).rowcount
def _write(sql, args, tries=6):
    """A short retry for 'database is locked' so a finished job's result is never lost to a busy moment. Returns rows changed."""
    for i in range(tries):
        try: return _xc(sql, args)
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
        _recover(now, stale_before=now - STALE_S)
    except Exception: pass

def _recover(now, stale_before=None):
    """Put 'running' jobs back on the queue whose process is gone, or (stale_before) that ran past STALE_S on a hung thread. The
    claim is cleared in the same statement, so the old run can never write its result or pass still_mine() again."""
    n = 0
    for r in db.q("SELECT id, claim, started, attempts, max_attempts FROM jobs WHERE status='running'"):
        gone = _proc_gone(r["claim"]) if r["claim"] else stale_before is None   # no claim (from before hardening3): at start it is orphaned; later only by age
        if not gone and not (stale_before and (r["started"] or 0) < stale_before): continue
        why = "recovered: its worker process is gone" if gone else "recovered: stuck running (hung thread)"
        if r["attempts"] < r["max_attempts"]:
            n += _xc("UPDATE jobs SET status='queued', error=?, not_before=?, claim=NULL WHERE id=? AND status='running' AND claim IS ?", (why, now, r["id"], r["claim"])) or 0
        else:
            n += _xc("UPDATE jobs SET status='failed', error=?, finished=?, claim=NULL WHERE id=? AND status='running' AND claim IS ?", (why + ", past its attempts", now, r["id"], r["claim"])) or 0
    return n

def start(n):
    init()
    _stop.clear()   # a previous shutdown left the stop flag set; a new start must take jobs again
    _recover(time.time())   # hardening3: only jobs whose process is gone; a live (or paused) old leader's running jobs keep their claim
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
