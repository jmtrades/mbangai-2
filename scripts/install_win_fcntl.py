"""Install (or verify) the Windows fcntl stand-in into the active interpreter's site-packages.

CPython has no fcntl module on Windows. Operator AI uses fcntl.flock for its leader, store, schedule and spend locks.
tools/win_fcntl/fcntl.py maps flock onto msvcrt.locking byte-range locks (real cross-process exclusion, released by the
OS on close or process death). This script copies that reviewed file into purelib and verifies the installed bytes.
It never runs on non-Windows systems, which have the real fcntl module.
Usage: python scripts/install_win_fcntl.py [--check]
"""
import hashlib, shutil, sys, sysconfig
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "tools" / "win_fcntl" / "fcntl.py"

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    if sys.platform != "win32":
        print("not Windows: the standard fcntl module is used; nothing to install"); return 0
    dst = Path(sysconfig.get_paths()["purelib"]) / "fcntl.py"
    if "--check" in sys.argv:
        ok = dst.exists() and sha(dst) == sha(SRC)
        print(("OK " if ok else "MISMATCH ") + str(dst)); return 0 if ok else 1
    shutil.copyfile(SRC, dst)
    assert sha(dst) == sha(SRC), "installed copy differs from tools/win_fcntl/fcntl.py"
    print("installed", dst, sha(dst)); return 0

if __name__ == "__main__": sys.exit(main())
