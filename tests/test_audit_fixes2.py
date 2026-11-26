"""Audit fixes (1 Nov 2026): shared sign-in limiter, leader-aware worker alert, memory reply lists items, member-workspace
queue keeps DEMO rows, owner-only file modes, catch-up backup, frontend session-loss redirect."""
import os, subprocess, sys, time
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]


def test_login_limiter_is_shared_across_processes():
    from operator_ai import auth
    auth._FAILS.clear()
    code = ("from operator_ai import auth\n"
            "for _ in range(auth.FAIL_LIMIT): auth.note_failure('192.0.2.5', 'sharedvictim')\n")
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ}, check=True, timeout=120)   # "another worker"
    assert auth.throttled("192.0.2.5", "sharedvictim") > 0          # this worker sees the other worker's failures (same device + name, F-014)
    assert auth.throttled("192.0.2.5", "someoneelse") == 0
    auth.clear_failures("192.0.2.5", "sharedvictim")
    assert auth.throttled("192.0.2.5", "sharedvictim") == 0
    db = Path(os.environ["OPERATOR_DATA_DIR"]) / "run" / "login_fails.db"
    assert db.exists()
    auth._FAILS.clear()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes: os.chmod(0o600) cannot make a file owner-only on Windows (stat reports 0o666)")
def test_login_limiter_file_is_owner_only():
    """Split out of test_login_limiter_is_shared_across_processes (same assertion) so the shared-limiter check also runs on Windows."""
    from operator_ai import auth
    auth._FAILS.clear()
    auth.note_failure("192.0.2.6", "modevictim")
    db = Path(os.environ["OPERATOR_DATA_DIR"]) / "run" / "login_fails.db"
    assert db.exists() and (db.stat().st_mode & 0o777) == 0o600
    auth.clear_failures("192.0.2.6", "modevictim"); auth._FAILS.clear()


def test_worker_alert_reads_leader_heartbeat_not_answering_worker():
    from operator_ai import leader, metrics
    leader.write_heartbeat(12)
    c = leader.cluster(); assert c["leader_job_workers"] == 12 and c["hb_age_s"] < 5
    base = {"queue_depth": 0, "job_workers": 0, "disk_free_mb": 99999, "mem_avail_mb": 99999, "role": "follower"}
    ok = metrics.system({**base, "cluster": {**c, "leader_held": True}})
    assert not [a for a in ok["alerts"] if a["key"] == "workers"]
    dead = metrics.system({**base, "cluster": {**c, "leader_held": True, "leader_job_workers": 0}})
    assert [a for a in dead["alerts"] if a["key"] == "workers"]      # follower answering: leader's pool is dead -> red
    gone = metrics.system({**base, "cluster": {**c, "leader_held": False}})
    assert any("No leader" in a["text"] for a in gone["alerts"])
    stale = metrics.system({**base, "cluster": {**c, "leader_held": True, "hb_age_s": 400}})
    assert any("heartbeat" in a["text"] for a in stale["alerts"])


def test_lock_probe_does_not_steal_a_held_lock():
    """A separate process holds the leader lock; lock_held() must report it without taking it, and report free after the
    holder dies. The pytest process may itself be the leader (the app starts in-process), which would make the holder's
    blocking LOCK_EX wait forever, so this test releases the in-process leader first and restores it afterwards. The read
    of the holder's 'held' line has a timeout so a regression fails instead of hanging the suite."""
    import threading
    from operator_ai import leader
    was_leader = leader.is_leader()
    if was_leader: leader.release()
    holder = None
    try:
        assert leader.is_leader() is False
        leader.lock_path().touch()
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl,os,sys,time\nfd=os.open(sys.argv[1],os.O_RDWR)\nfcntl.flock(fd,fcntl.LOCK_EX)\nprint('held',flush=True)\ntime.sleep(30)", str(leader.lock_path())],
                                  stdout=subprocess.PIPE, text=True)
        line = []
        t = threading.Thread(target=lambda: line.append(holder.stdout.readline().strip()), daemon=True); t.start(); t.join(20)
        assert line == ["held"], "holder process never acquired the leader lock within 20 s"
        assert leader.lock_held() is True                      # held by another process: reported, not stolen
        assert leader.lock_held() is True                      # the probe itself released nothing it did not take
        holder.kill(); holder.wait(10)
        deadline = time.time() + 10
        while leader.lock_held() and time.time() < deadline: time.sleep(0.1)   # the OS releases a dead process's lock
        assert leader.lock_held() is False
    finally:
        if holder and holder.poll() is None: holder.kill(); holder.wait(10)
        if was_leader: assert leader.try_acquire() is True


def test_memory_recall_reply_lists_the_items():
    src = (ROOT / "operator_ai" / "agent.py").read_text()
    assert "(listed above)" not in src
    assert '"\\n".join("- " + str(x).strip() for x in it[-12:])' in src


def test_member_workspace_db_is_detected_for_demo_queue_rows():
    from operator_ai import db
    tok = db._CUR.set(str(Path(os.environ["OPERATOR_DATA_DIR"]) / "tenants" / "demo-x" / "tenant.db"))
    try: assert db.is_tenant_db()
    finally: db._CUR.reset(tok)
    assert not db.is_tenant_db() or "/tenants/" in str(db.path())
    app = (ROOT / "operator_ai" / "app.py").read_text()
    assert 'if live_ops.real() and not db.is_tenant_db(): where.append("COALESCE(demo,0)=0")' in app


def test_run_sh_sets_owner_only_umask_and_perms_script_exists():
    assert "umask 077" in (ROOT / "scripts" / "run.sh").read_text()
    assert os.access(ROOT / "scripts" / "secure_perms.sh", os.X_OK)


@pytest.mark.skipif(sys.platform == "win32", reason="scripts/backup_catchup.sh takes its lock with flock(1) (util-linux); Git Bash on Windows has no flock, so the script always reports the lock as held")
def test_backup_catchup_runs_only_when_stale(tmp_path):
    bk = tmp_path / "bk"; bk.mkdir()
    fresh = bk / "data_20990101_000000_000.tgz"; fresh.write_bytes(b"x")
    # Package 43 (34eefed6): state_backup refuses a data dir with no operator.db, and needs the knowledge-store pointer unless
    # OPERATOR_BACKUP_ALLOW_NO_KS=1. The fixture now gives it a real (tiny) data dir instead of whatever the suite's env points at.
    import sqlite3
    data = tmp_path / "data"; data.mkdir(); c = sqlite3.connect(data / "operator.db"); c.execute("CREATE TABLE t(x)"); c.commit(); c.close()
    env = {**os.environ, "OPERATOR_BACKUP_DIR": str(bk), "OPERATOR_DATA_DIR": str(data), "OPERATOR_BACKUP_ALLOW_NO_KS": "1"}
    r = subprocess.run(["bash", str(ROOT / "scripts" / "backup_catchup.sh"), "120"], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "backing up" not in r.stdout       # fresh archive -> nothing to do
    old = time.time() - 3 * 3600; os.utime(fresh, (old, old))
    r = subprocess.run(["bash", str(ROOT / "scripts" / "backup_catchup.sh"), "120", "--verify"], env=env,
                       capture_output=True, text=True, timeout=600)
    assert "backing up now" in r.stdout and r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert len(list(bk.glob("data_*.tgz"))) >= 2


def test_frontend_drops_to_sign_in_on_session_loss():
    api = (ROOT / "web" / "src" / "lib" / "api.ts").read_text(); app = (ROOT / "web" / "src" / "App.tsx").read_text()
    assert "export const sessionSignal" in api and "if (isSessionLoss(r.status, r.url)) sessionSignal.fire();" in api
    assert "sessionSignal.sub(() => setMe((m) => (m ? null : m)))" in app
