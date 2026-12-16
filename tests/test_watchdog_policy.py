"""Watchdog restart policy (25 Oct hardening), tested in a temp dir with stub scripts and a fake server, never the live app:
- a slow-but-alive server is NOT restarted on one missed check; it is restarted only after N consecutive misses
- a server that answers again resets the count
- a dead process is restarted at once
- log rotation keeps gzipped copies and truncates in place."""
import os, shutil, socket, subprocess, sys, time, gzip
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# scripts/watchdog.sh is the Linux box supervisor: it reads worker state and CPU ticks from /proc, finds and stops the worker with
# pgrep / pkill, takes its lock with flock, and these tests stop its process group with os.killpg. None of that exists on Windows.
POSIX_SUPERVISOR = pytest.mark.skipif(sys.platform == "win32", reason="watchdog.sh needs /proc, pgrep/pkill, flock and process groups (Linux box supervisor); not available on Windows")
FAKE = r'''
import sys, time, os, http.server
port = int(sys.argv[sys.argv.index("--port") + 1]); slow = os.path.exists(os.environ["SLOW_FLAG"])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if slow or os.path.exists(os.environ["SLOW_FLAG"] + ".now"):            # slow but BUSY (CPU moving): the slow policy
            t = time.time()
            while time.time() - t < 5: pass
        if os.path.exists(os.environ["SLOW_FLAG"] + ".hang"): time.sleep(30)    # wedged: no answer, no CPU (hardening3 fast path)
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
# With a wedged handler the next probe must sit in the listen queue. A threaded
# server spends CPU dispatching that probe and can look busy to the supervisor.
server = http.server.HTTPServer if os.environ.get("FAKE_IDLE_WORKER") == "1" else http.server.ThreadingHTTPServer
server(("127.0.0.1", port), H).serve_forever()
'''

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def _setup(tmp):
    d = tmp / "app"; (d / "scripts").mkdir(parents=True); (d / "data/logs").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/watchdog.sh", d / "scripts/watchdog.sh")
    (d / "fake.py").write_text(FAKE)
    for n, body in {"ensure_running.sh": "exit 0", "ensure_venv.sh": "exit 0", "backup.sh": "exit 0", "rotate_logs.sh": "exit 0",
                    "run.sh": f'cd "$(dirname "$0")/.."; exec {sys.executable} fake.py operator_ai.app:app --host 127.0.0.1 --port "$OPERATOR_PORT"'}.items():
        f = d / "scripts" / n; f.write_text("#!/usr/bin/env bash\n" + body + "\n"); f.chmod(0o755)
    return d

def _wait(cond, t=40):
    t0 = time.time()
    while time.time() - t0 < t:
        if cond(): return True
        time.sleep(0.5)
    return False

@POSIX_SUPERVISOR
def test_slow_server_needs_consecutive_misses_and_dead_process_restarts_at_once(tmp_path):
    d = _setup(tmp_path); port = _port(); flag = tmp_path / "slow"
    env = {**os.environ, "OPERATOR_PORT": str(port), "SLOW_FLAG": str(flag), "OPERATOR_WD_INTERVAL": "1", "OPERATOR_WD_TIMEOUT": "1",
           "OPERATOR_WD_FAILS": "3", "OPERATOR_WD_STARTUP": "9", "OPERATOR_WD_GRACE": "0", "OPERATOR_WD_FAST_TIMEOUT": "1"}
    log = d / "data/logs/watchdog.log"; read = lambda: log.read_text() if log.exists() else ""
    wd = subprocess.Popen(["bash", str(d / "scripts/watchdog.sh")], env=env, cwd=d, start_new_session=True)
    try:
        assert _wait(lambda: "(re)starting" in read()), read()                    # nothing running -> started at once
        assert "process not running" in read()
        assert _wait(lambda: subprocess.run(["curl", "-fsS", "-m", "2", f"http://127.0.0.1:{port}/health"], capture_output=True).returncode == 0)
        n0 = read().count("(re)starting")
        Path(str(flag) + ".now").write_text("1")                                   # server alive but slow
        assert _wait(lambda: "slow:" in read() and "(1/3)" in read())
        assert read().count("(re)starting") == n0                                  # one miss: no restart
        os.remove(str(flag) + ".now")                                              # recovers before the 3rd miss?
        assert _wait(lambda: "health back after" in read() or read().count("(re)starting") > n0)
        Path(str(flag) + ".now").write_text("1")
        assert _wait(lambda: read().count("(re)starting") > n0, 60), read()        # stays slow: restarted after 3 misses
        assert "(3/3)" in read() or "no /health answer" in read()
        os.remove(str(flag) + ".now")
        n1 = read().count("(re)starting"); time.sleep(3)
        subprocess.run(["pkill", "-f", f"fake.py operator_ai.app:app --host 127.0.0.1 --port {port}"])
        assert _wait(lambda: read().count("(re)starting") > n1), read()           # killed -> restarted promptly
    finally:
        os.killpg(wd.pid, 15)
        subprocess.run(["pkill", "-f", f"fake.py operator_ai.app:app --host 127.0.0.1 --port {port}"])

@POSIX_SUPERVISOR
def test_wedged_idle_server_is_restarted_after_two_quick_misses(tmp_path):
    """hardening3: a worker that stops answering AND uses no CPU (wedged loop / SIGSTOP) is restarted on 2 quick misses, not 4 slow ones."""
    d = _setup(tmp_path); port = _port(); flag = tmp_path / "slow"
    env = {**os.environ, "OPERATOR_PORT": str(port), "SLOW_FLAG": str(flag), "OPERATOR_WD_INTERVAL": "1", "OPERATOR_WD_TIMEOUT": "1",
           "FAKE_IDLE_WORKER": "1", "OPERATOR_WD_FAILS": "4", "OPERATOR_WD_STARTUP": "9", "OPERATOR_WD_GRACE": "0", "OPERATOR_WD_FAST_TIMEOUT": "1"}
    log = d / "data/logs/watchdog.log"; read = lambda: log.read_text() if log.exists() else ""
    wd = subprocess.Popen(["bash", str(d / "scripts/watchdog.sh")], env=env, cwd=d, start_new_session=True)
    try:
        assert _wait(lambda: subprocess.run(["curl", "-fsS", "-m", "2", f"http://127.0.0.1:{port}/health"], capture_output=True).returncode == 0)
        time.sleep(6)                                                              # let the watchdog finish its /readyz start-up wait
        n0 = read().count("(re)starting"); Path(str(flag) + ".hang").write_text("1"); t0 = time.time()
        assert _wait(lambda: read().count("(re)starting") > n0, 30), read()
        assert "frozen: 2 missed checks" in read() and "slow:" not in read() and time.time() - t0 < 25
    finally:
        os.killpg(wd.pid, 15)
        subprocess.run(["pkill", "-f", f"fake.py operator_ai.app:app --host 127.0.0.1 --port {port}"])

def test_rotate_logs_keeps_gzipped_copies_and_truncates(tmp_path):
    d = tmp_path / "app"; (d / "scripts").mkdir(parents=True); (d / "data/logs").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/rotate_logs.sh", d / "scripts/rotate_logs.sh")
    big = d / "data/logs/server.log"; small = d / "data/logs/other.log"
    small.write_text("tiny\n")
    for i in range(3):
        big.write_bytes(b"x" * (2 * 1024 * 1024) + str(i).encode())
        subprocess.run(["bash", str(d / "scripts/rotate_logs.sh"), "1", "2"], check=True,
                       env=dict(os.environ, OPERATOR_DATA_DIR=str(d / "data")))   # hosted layout: logs under $OPERATOR_DATA_DIR
        assert big.stat().st_size == 0
    assert sorted(p.name for p in (d / "data/logs").iterdir()) == ["other.log", "server.log", "server.log.1.gz", "server.log.2.gz"]
    assert gzip.open(d / "data/logs/server.log.1.gz").read().endswith(b"2") and small.read_text() == "tiny\n"
