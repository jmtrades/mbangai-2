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


def test_a_reused_descriptor_number_does_not_pretend_to_hold_another_files_lock(tmp_path):
    import fcntl, os, subprocess, sys
    target, other = tmp_path / "target", tmp_path / "other"; target.write_text(""); other.write_text("")
    holder = subprocess.Popen([sys.executable, "-c", f"import fcntl,os,time;fd=os.open({str(target)!r},os.O_RDWR);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);print('HELD',flush=True);time.sleep(30)"], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "HELD"
        a = os.open(other, os.O_RDWR); fcntl.flock(a, fcntl.LOCK_EX | fcntl.LOCK_NB); os.close(a)     # closed without unlocking, as a crash path does
        b = os.open(target, os.O_RDWR)
        try:
            assert b == a
            import pytest
            with pytest.raises(OSError): fcntl.flock(b, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally: os.close(b)
    finally: holder.kill(); holder.wait()
