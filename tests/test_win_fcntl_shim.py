"""The Windows fcntl stand-in that tests and the server import must be the reviewed copy in tools/win_fcntl."""
import hashlib, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.skipif(sys.platform != "win32", reason="POSIX systems use the standard library fcntl module")
def test_imported_fcntl_is_the_reviewed_repo_copy():
    import fcntl
    got = hashlib.sha256(Path(fcntl.__file__).read_bytes()).hexdigest()
    want = hashlib.sha256((ROOT / "tools" / "win_fcntl" / "fcntl.py").read_bytes()).hexdigest()
    assert got == want, f"{fcntl.__file__} differs from tools/win_fcntl/fcntl.py; run scripts/install_win_fcntl.py"

@pytest.mark.skipif(sys.platform != "win32", reason="POSIX systems use the standard library fcntl module")
def test_nonblocking_contention_raises_and_unlock_frees(tmp_path):
    import fcntl, os, subprocess
    p = tmp_path / "l.lock"; p.write_bytes(b"x")
    fd = os.open(str(p), os.O_RDWR); fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        code = "import fcntl,os,sys\nfd=os.open(sys.argv[1],os.O_RDWR)\ntry:\n fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB); print('got')\nexcept BlockingIOError: print('busy')"
        r = subprocess.run([sys.executable, "-c", code, str(p)], capture_output=True, text=True, timeout=30)
        assert r.stdout.strip() == "busy"
        fcntl.flock(fd, fcntl.LOCK_UN)
        r = subprocess.run([sys.executable, "-c", code, str(p)], capture_output=True, text=True, timeout=30)
        assert r.stdout.strip() == "got"
    finally: os.close(fd)
