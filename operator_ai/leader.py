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
_state = {"fd": None, "started": False, "role": "follower"}
_lk = threading.Lock()

def lock_path():
    d = config.DATA_DIR / "run"; d.mkdir(parents=True, exist_ok=True); return d / "leader.lock"

def try_acquire():
    """True if this process is (now) the leader."""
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

def when_leader(start):
    """Run start() once, in this process only if it holds the leader lock. A follower keeps retrying in the background and runs
    start() if the leader goes away. Returns True if started now."""
    def go():
        with _lk:
            if _state["started"]: return
            _state["started"] = True
        start()
    if os.environ.get("OPERATOR_LEADER", "auto") == "off":   # single-process mode (default deploy): always the leader
        _state["role"] = "leader"; go(); return True
    if try_acquire(): go(); return True
    def wait():
        while not try_acquire(): time.sleep(RETRY_S)
        go()
    threading.Thread(target=wait, daemon=True, name="leader-wait").start()
    return False
