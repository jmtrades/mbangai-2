"""Single leader across app worker processes (ent-v1 multi-process).

With N uvicorn workers on one data dir, background loops (job queue, chat schedules, goal ticker, worker scheduler) must run in
exactly ONE process, or a schedule fires twice (duplicate in-app deliveries, approval replays). The leader holds an exclusive
fcntl lock on DATA_DIR/run/leader.lock for its whole life. The OS frees it the moment that process dies, and a follower that
retries (every LEADER_RETRY_S) takes over and starts the loops then. Nothing else is shared, so there is no split-brain: a lock
held means a live leader.
"""
import fcntl, os, threading, time
from . import config

RETRY_S = float(os.environ.get("OPERATOR_LEADER_RETRY_S", "10"))
FALLBACK_S = float(os.environ.get("OPERATOR_WEB_FALLBACK_S", "90"))
_state = {"fd": None, "started": False, "role": "follower"}
_lk = threading.Lock()
# scale1: OPERATOR_ROLE=web -> this process only serves HTTP and NEVER takes the leader lock (no job workers, schedules or tickers in
# it); the background loops run in a separate `python -m operator_ai.jobworker` process (role "jobs"). "all" (default) = old behaviour.
def process_role(): return os.environ.get("OPERATOR_ROLE", "all").strip().lower() or "all"

def lock_path():
    d = config.DATA_DIR / "run"; d.mkdir(parents=True, exist_ok=True); return d / "leader.lock"

def try_acquire(force=False):
    """True if this process is (now) the leader. A web-role process never takes it (force=True only for the dead-job-worker fallback)."""
    if process_role() == "web" and not force: return False
    with _lk:
        if _state["fd"] is not None: return True
        fd = os.open(str(lock_path()), os.O_RDWR | os.O_CREAT, 0o600)
        try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: os.close(fd); return False
        os.ftruncate(fd, 0); os.write(fd, f"{os.getpid()}\n".encode())
        _state["fd"], _state["role"] = fd, "leader"; return True

def is_leader(): return _state["fd"] is not None
def role(): return _state["role"]

def release():
    """Tests / clean shutdown only."""
    with _lk:
        if _state["fd"] is not None:
            try: fcntl.flock(_state["fd"], fcntl.LOCK_UN); os.close(_state["fd"])
            except OSError: pass
        _state.update(fd=None, started=False, role="follower")

def _stopped():
    """The background loops were told to stop (operator_ai/shutdown.py): the next startup in this process runs start() again."""
    with _lk: _state["started"] = False

def when_leader(start):
    """Run start() once, in this process only if it holds the leader lock. A follower keeps retrying in the background and runs
    start() if the leader goes away. Returns True if started now."""
    def go():
        with _lk:
            if _state["started"]: return
            _state["started"] = True
        start()
    from . import shutdown
    shutdown.on_stop(_stopped)
    if process_role() == "web":   # scale1: the job worker process runs these
        _state["role"] = "web"
        def fallback():   # nothing may be lost: if NO process holds the lock for FALLBACK_S (job worker down), a web worker steps in
            gone = None
            while True:
                time.sleep(RETRY_S)
                if lock_held(): gone = None; continue
                gone = gone or time.time()
                if time.time() - gone >= FALLBACK_S and try_acquire(force=True):
                    print(f"leader: no job worker for {FALLBACK_S:.0f}s; web worker {os.getpid()} runs the background loops", flush=True)
                    go(); return
        threading.Thread(target=fallback, daemon=True, name="leader-fallback").start()
        return False
    if os.environ.get("OPERATOR_LEADER", "auto") == "off":   # single-process mode (default deploy): always the leader
        _state["role"] = "leader"; go(); return True
    if try_acquire(): go(); return True
    def wait():
        while not try_acquire(): time.sleep(RETRY_S)
        go()
    threading.Thread(target=wait, daemon=True, name="leader-wait").start()
    return False

# ---- leader heartbeat (audit fix): the owner command centre alert must reflect the LEADER's job workers, whichever worker
# answers the request. The leader writes DATA_DIR/run/leader_hb.json every HB_S; any process reads it via cluster(). ----
HB_S = float(os.environ.get("OPERATOR_LEADER_HB_S", "15"))
HB_STALE_S = float(os.environ.get("OPERATOR_LEADER_HB_STALE_S", "60"))
def hb_path(): return config.DATA_DIR / "run" / "leader_hb.json"
def write_heartbeat(job_workers):
    import json
    p = hb_path(); p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"pid": os.getpid(), "job_workers": int(job_workers), "at": time.time()}))
    os.chmod(tmp, 0o600); os.replace(tmp, p)
def start_heartbeat(count_fn):
    """Leader only: keep leader_hb.json fresh with count_fn() (jobs.alive)."""
    from . import shutdown
    def beat():
        while True:
            try: write_heartbeat(count_fn())
            except Exception: pass
            if shutdown.wait(HB_S): return   # the app is shutting down
    try: write_heartbeat(count_fn())
    except Exception: pass
    threading.Thread(target=beat, daemon=True, name="leader-hb").start()
def lock_held():
    """True if some process holds the leader lock (this one included). Never takes the lock for longer than the probe."""
    if is_leader() or os.environ.get("OPERATOR_LEADER", "auto") == "off" and _state["role"] == "leader": return True
    try: fd = os.open(str(lock_path()), os.O_RDONLY | os.O_CREAT, 0o600)
    except OSError: return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd); return True
    fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd); return False
def cluster():
    """{'leader_held', 'leader_pid', 'hb_age_s', 'leader_job_workers', 'ok'} as seen from any worker."""
    import json
    out = {"leader_held": lock_held(), "leader_pid": None, "hb_age_s": None, "leader_job_workers": None}
    try:
        hb = json.loads(hb_path().read_text()); out.update(leader_pid=hb.get("pid"), leader_job_workers=hb.get("job_workers"),
                                                          hb_age_s=round(time.time() - float(hb.get("at", 0)), 1))
    except Exception: pass
    out["ok"] = bool(out["leader_held"] and out["hb_age_s"] is not None and out["hb_age_s"] <= HB_STALE_S and (out["leader_job_workers"] or 0) > 0)
    return out
