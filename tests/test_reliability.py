"""Box-reset survival, tested in a TEMP CLONE (never the live tree, never the real crontab):
- .venv deleted -> watchdog rebuilds it from requirements.lock and brings the app up
- cron wiped -> ensure_running re-adds only its own tagged line, keeps other entries, never duplicates."""
import os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx, pytest

ROOT = Path(__file__).resolve().parent.parent
# master P2-13: every test here runs the bash watchdog scripts (kill / pkill / crontab); on Windows they are skipped with the reason.
pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="needs a POSIX box with bash (ensure_running.sh); runs on the Linux deploy host")

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

@pytest.fixture(scope="module")
def clone():
    d = Path(tempfile.mkdtemp(prefix="opai_clone_"))
    subprocess.run(["git", "clone", "-q", str(ROOT), str(d / "repo")], check=True)
    for f in ["requirements.lock", "scripts/ensure_venv.sh", "scripts/ensure_running.sh", "scripts/watchdog.sh", "scripts/run.sh", "scripts/rotate_logs.sh"]:
        shutil.copy2(ROOT / f, d / "repo" / f)     # test the working-tree versions even before they are committed
    yield d / "repo"
    for pid in (d / "repo/data").glob("watchdog*.pid"):          # watchdog.pid on 8850, watchdog_<port>.pid otherwise
        subprocess.run(["kill", pid.read_text().strip()], check=False)
    subprocess.run(["pkill", "-f", "--", f"{d}/repo/.venv/bin"], check=False)   # the clone's server only
    shutil.rmtree(d, ignore_errors=True)

def _fake_crontab(tmp: Path):
    store = tmp / "crontab.txt"; store.write_text("# someone else's job\n* * * * * /bin/true\n")
    sh = tmp / "fakecron"; sh.write_text(f'#!/bin/sh\nif [ "$1" = "-l" ]; then cat {store}; else cat > {store}; fi\n'); sh.chmod(0o755)
    return sh, store

def test_cron_reinstalled_without_touching_other_entries(tmp_path, clone):
    sh, store = _fake_crontab(tmp_path)
    env = {**os.environ, "OPERATOR_CRONTAB_CMD": str(sh), "OPERATOR_PORT": "65001"}
    run = lambda: subprocess.run([str(clone / "scripts/ensure_running.sh"), "--cron-only"], env=env, check=True)
    run(); t = store.read_text()
    assert "/bin/true" in t and t.count("# operator-ai watchdog") == 1 and "OPERATOR_PORT=65001" in t
    run(); assert store.read_text().count("# operator-ai watchdog") == 1          # idempotent
    store.write_text(""); run()                                                       # cron wiped
    assert store.read_text().count("# operator-ai watchdog") == 1

def _pypi_reachable():
    """The venv rebuild installs from the package index, so this one test needs the network. It is opt-in (OPERATOR_NETWORK_TESTS=1):
    by default nothing here calls out, so the suite's net-block hook never fires for it (Linux review of b789e869, item 8: this probe
    was one of the blocked calls). When opted in, the probe runs in a child process, like the pip install it stands for."""
    if os.environ.get("OPERATOR_NETWORK_TESTS") != "1": return False
    code = "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('https://pypi.org/simple/pip/', timeout=5).status < 500 else 1)"
    try: return subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=20).returncode == 0
    except Exception: return False

# master P2-13: the venv rebuild needs the package index; offline it is skipped with the reason instead of hanging (ensure_venv.sh also
# gives pip a timeout now). The whole module needs a POSIX box (see pytestmark above).
def test_deleted_venv_is_rebuilt_and_app_comes_up(tmp_path, clone):
    if not _pypi_reachable(): pytest.skip("needs the package index: set OPERATOR_NETWORK_TESTS=1 on a box that can reach pypi.org to exercise the venv rebuild")
    port = _port(); os.environ["_OPAI_CLONE_PORT"] = str(port)
    assert not (clone / ".venv").exists()            # a fresh clone has no venv: same as after a box reset
    sh, _ = _fake_crontab(tmp_path)
    env = {**os.environ, "OPERATOR_PORT": str(port), "OPERATOR_CRONTAB_CMD": str(sh), "OPERATOR_DATA_DIR": str(clone / "data"), "OPERATOR_DISABLE_LLM": "1"}
    env.pop("VIRTUAL_ENV", None)
    subprocess.run([str(clone / "scripts/ensure_running.sh")], env=env, check=True)
    t0, ok = time.time(), False
    while time.time() - t0 < 900:
        try:
            ok = httpx.get(f"http://127.0.0.1:{port}/ready", timeout=2).status_code == 200
        except Exception:
            pass
        if ok: break
        time.sleep(3)
    log = (clone / "data/logs/watchdog.log").read_text() if (clone / "data/logs/watchdog.log").exists() else ""
    assert ok, log[-2000:]
    assert ".venv rebuilt OK" in log
    assert (clone / ".venv/.lock.sha256").read_text().strip()
