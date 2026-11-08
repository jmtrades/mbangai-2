"""Interprocess exclusion for the `fcntl.flock` calls Operator AI relies on (leader lock, kb pack build lock, knowledge-store
write lock, spend configuration). On Linux this is the kernel's flock; on Windows the venv ships a stand-in module mapping flock
onto msvcrt byte-range locks. Either way these properties must hold ACROSS PROCESSES (a threading-only or no-op shim fails):
contention, non-blocking failure, explicit unlock hand-over, lock release on process death, re-acquisition after restart."""
import json, os, subprocess, sys, tempfile, time
import pytest

fcntl = pytest.importorskip("fcntl")

CHILD = r'''
import fcntl, os, sys, time, json
mode, hold, path = sys.argv[1], float(sys.argv[2]), sys.argv[3]
f = open(path, "a+b"); fd = f.fileno(); t0 = time.time()
try:
    fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if mode == "nb" else 0)); got = True
except BlockingIOError:
    got = False
print(json.dumps({"got": got, "wait_s": round(time.time() - t0, 2)}), flush=True)
if got:
    if hold < 0:
        while True: time.sleep(0.1)          # held until the parent kills this process
    time.sleep(hold)
    if mode == "unlock":
        fcntl.flock(fd, fcntl.LOCK_UN); print(json.dumps({"unlocked": True}), flush=True); time.sleep(hold)
'''

def _child(mode, hold, path):
    return subprocess.Popen([sys.executable, "-c", CHILD, mode, str(hold), path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def _line(p, timeout=20):
    t = time.time()
    while time.time() - t < timeout:
        l = p.stdout.readline()
        if l: return json.loads(l)
    p.kill(); raise TimeoutError("child printed nothing")

@pytest.fixture
def lockfile(tmp_path):
    return str(tmp_path / "x.lock")

def test_second_process_nonblocking_fails_while_first_holds(lockfile):
    h = _child("block", 1.5, lockfile); assert _line(h)["got"]
    try:
        r = _line(nb := _child("nb", 0, lockfile)); nb.wait()
        assert r["got"] is False and r["wait_s"] < 0.5
    finally: h.kill(); h.wait()

def test_blocking_waiter_gets_lock_when_holder_exits(lockfile):
    h = _child("block", 1.2, lockfile); assert _line(h)["got"]
    w = _child("block", 0.1, lockfile); r = _line(w); w.wait(); h.wait()
    assert r["got"] and 0.6 < r["wait_s"] < 10

def test_explicit_unlock_hands_over_while_holder_alive(lockfile):
    h = _child("unlock", 1.0, lockfile); assert _line(h)["got"]
    w = _child("block", 0.1, lockfile); r = _line(w)
    assert r["got"] and 0.5 < r["wait_s"] < 10
    assert _line(h).get("unlocked") is True        # the holder is still alive when the waiter acquires
    w.wait(); h.wait()

def test_process_death_releases_lock_and_restart_reacquires(lockfile):
    h = _child("block", -1, lockfile); assert _line(h)["got"]
    r = _line(nb := _child("nb", 0, lockfile)); nb.wait(); assert r["got"] is False
    h.kill(); h.wait(); time.sleep(0.3)
    r2 = _line(again := _child("nb", 0.1, lockfile)); again.wait()
    assert r2["got"] is True

def test_same_process_relock_is_a_noop_and_unlock_releases(lockfile):
    def other_process_gets_it():
        p = _child("nb", 0, lockfile); r = _line(p); p.wait(); return r["got"]
    f = open(lockfile, "a+b")
    try:
        fcntl.flock(f, fcntl.LOCK_EX); fcntl.flock(f, fcntl.LOCK_EX)        # flock(2): re-locking a held fd is a no-op
        assert other_process_gets_it() is False                             # ... and the lock is still held after the second call
        fcntl.flock(f, fcntl.LOCK_UN)
        assert other_process_gets_it() is True                              # one LOCK_UN releases it (a counted re-lock would not)
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert other_process_gets_it() is False
        fcntl.flock(f, fcntl.LOCK_UN)
        assert other_process_gets_it() is True
    finally: f.close()
