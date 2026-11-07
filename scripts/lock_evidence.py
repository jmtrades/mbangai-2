"""Interprocess evidence for the Windows fcntl shim (.venv/Lib/site-packages/fcntl.py).
Scenarios: contention (two processes, LOCK_EX), non-blocking failure (LOCK_NB -> BlockingIOError), unlock hands over,
process death releases the lock, restart re-acquires. Every lock holder is a SEPARATE OS process."""
import os, subprocess, sys, tempfile, time, json

PY = sys.executable
LOCKFILE = os.path.join(tempfile.gettempdir(), "opai_lock_evidence.lock")
CHILD = r'''
import fcntl, os, sys, time, json
mode, hold = sys.argv[1], float(sys.argv[2])
f = open(sys.argv[3], "a+b"); fd = f.fileno()
t0 = time.time()
try:
    fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if mode == "nb" else 0))
    got = True
except BlockingIOError as e:
    got = False
print(json.dumps({"pid": os.getpid(), "got": got, "wait_s": round(time.time() - t0, 2)}), flush=True)
if got:
    if hold < 0:                       # hold forever: parent kills us (process death)
        while True: time.sleep(0.1)
    time.sleep(hold)
    if mode == "unlock": fcntl.flock(fd, fcntl.LOCK_UN); print(json.dumps({"pid": os.getpid(), "unlocked": True, "at": round(time.time() - t0, 2)}), flush=True); time.sleep(hold)
'''
def child(mode, hold, out=None):
    return subprocess.Popen([PY, "-c", CHILD, mode, str(hold), LOCKFILE], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
def line(p, timeout=20):
    import select
    t = time.time();
    while time.time() - t < timeout:
        l = p.stdout.readline()
        if l: return json.loads(l)
    raise TimeoutError
results = {}
# 1) contention + non-blocking failure: holder keeps lock 2s; a second process with LOCK_NB must fail at once
h = child("block", 2.0); r1 = line(h); assert r1["got"]
nb = child("nb", 0); r2 = line(nb); nb.wait()
results["nonblocking_contention"] = {"holder": r1, "second_process_nb": r2, "expected": "got=False, wait<0.5s"}
# 2) blocking waiter is held until the holder exits (lock released on process exit), then acquires
w = child("block", 0.2); t = time.time(); r3 = line(w); w.wait(); h.wait()
results["blocking_waits_for_release_on_exit"] = {"waiter": r3, "expected": "got=True after ~1.5-2s wait"}
# 3) explicit unlock hands over while the holder process is still alive
h2 = child("unlock", 1.5); r4 = line(h2); w2 = child("block", 0.1); r5 = line(w2); r6 = line(h2); w2.wait(); h2.wait()
results["unlock_hands_over_while_holder_alive"] = {"holder": r4, "holder_unlock": r6, "waiter": r5, "expected": "waiter got=True, wait ~1.5s, before holder exits"}
# 4) process death (killed, no unlock call) releases the lock; a restarted process acquires it
h3 = child("block", -1); r7 = line(h3); nb2 = child("nb", 0); r8 = line(nb2); nb2.wait()
h3.kill(); h3.wait(); time.sleep(0.3)
restart = child("nb", 0.2); r9 = line(restart); restart.wait()
results["process_death_releases_then_restart_acquires"] = {"holder": r7, "nb_while_held": r8, "after_kill_restart_nb": r9, "expected": "nb_while_held got=False; after kill got=True"}
# 5) same-process re-lock is a no-op (flock semantics) and LOCK_UN then re-lock works
import fcntl as F
f = open(LOCKFILE, "a+b"); F.flock(f, F.LOCK_EX); F.flock(f, F.LOCK_EX); F.flock(f, F.LOCK_UN); F.flock(f, F.LOCK_EX | F.LOCK_NB); F.flock(f, F.LOCK_UN); f.close()
results["same_process_relock_noop_and_unlock"] = "ok"
print(json.dumps(results, indent=1))
ok = (not r2["got"] and r2["wait_s"] < 0.5 and r3["got"] and r3["wait_s"] > 1.0 and r5["got"] and r5["wait_s"] > 1.0 and r5["wait_s"] < 3.0
      and not r8["got"] and r9["got"])
print("LOCK EVIDENCE:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
