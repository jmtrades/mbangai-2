"""system-builder: a small, safe code runner for hosts WITHOUT the member computer (Render: no bubblewrap, no sudo, uid 10001).

The member computer (agentpc: bubblewrap + cgroups) is the real sandbox and is always preferred. Where it isn't installed, a build that
needs a calculation still runs, with these limits, outermost first:
  1. its own process and session, a clean environment (no app secrets, no tokens), cwd = a fresh empty work folder, `python -I`;
  2. kernel no-network when the host allows it (`unshare -rn`: a new network namespace with only a downed loopback);
  3. rlimits: CPU seconds, address space (memory), file size, open files, no core dumps; a wall-clock timeout kills the whole session;
  4. a Python audit hook installed before the code runs that refuses: sockets, subprocesses, fork/exec/spawn, signals to other
     processes, ctypes, and any file access outside the work folder (reads of Python's own install are allowed);
  5. one run at a time per server worker (and a small global cap via lock files), so a 2 GB host is never pushed over.
It is a restricted runner, not a virtual machine: it is used only for short calculations and file generation (CSV, JSON, Markdown,
HTML, text). Files written to ./out are returned. Nothing it runs can send, post or spend anything."""
from __future__ import annotations
import contextlib, functools, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

LIMITS = {"cpu_s": 10, "wall_s": 20, "mem_mb": 256, "fsize_mb": 20, "nofile": 64, "out_files": 20, "out_bytes": 5_000_000, "stdout": 20_000}
_LOCAL = threading.BoundedSemaphore(1)
ALLOWED_OUT = (".csv", ".json", ".md", ".txt", ".html", ".tsv", ".svg")

BOOT = r'''
import sys, os
WORK = os.path.realpath(os.getcwd())
RO = tuple(sorted({os.path.realpath(p) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, os.path.dirname(os.__file__), "/usr/share/zoneinfo", "/usr/lib/locale") if p}))
BLOCK_MODS = {"socket", "_socket", "ssl", "_ssl", "ctypes", "_ctypes", "cffi", "multiprocessing", "_multiprocessing", "_posixsubprocess", "subprocess", "pty", "asyncio", "selectors", "select", "http", "urllib", "ftplib", "smtplib", "telnetlib", "xmlrpc", "webbrowser", "_xxsubinterpreters", "_interpreters"}
DENY = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "os.kill", "os.killpg", "os.putenv", "os.unsetenv", "ctypes.", "sys.remote_exec", "pty.", "os.startfile", "resource.setrlimit", "resource.prlimit", "signal.pthread_kill", "sys.addaudithook", "cpython.remote_debugger")
PATHY = {"open": 0, "os.listdir": 0, "os.scandir": 0, "os.chdir": 0, "os.mkdir": 0, "os.remove": 0, "os.rmdir": 0, "os.rename": 0, "os.link": 0, "os.symlink": 0, "os.chmod": 0, "os.chown": 0, "os.truncate": 0, "os.utime": 0, "os.chflags": 0, "os.lchflags": 0, "os.removexattr": 0, "os.setxattr": 0, "os.getxattr": 0, "os.listxattr": 0, "glob.glob": 0, "shutil.copyfile": 0, "shutil.rmtree": 0, "os.walk": 0}
def _inside(p, root): return p == root or p.startswith(root + os.sep)
def _ok(path, write):
    if isinstance(path, int) or path is None: return True
    try: p = os.path.realpath(os.fsdecode(path))
    except Exception: return False
    if _inside(p, WORK): return True
    return (not write) and any(_inside(p, r) for r in RO)
def hook(ev, args):
    if ev == "import":
        if args and str(args[0]).split(".")[0] in BLOCK_MODS: raise ImportError(f"{args[0]} is not available in this runner (no network, no subprocesses)")
        return
    for d in DENY:
        if ev == d or (d.endswith(".") and ev.startswith(d)): raise PermissionError(f"blocked in this runner: {ev}")
    if ev in PATHY:
        write = ev != "os.listdir" and ev != "os.scandir" and ev != "os.walk" and ev != "glob.glob" and ev != "os.getxattr" and ev != "os.listxattr"
        if ev == "open":
            mode = args[1] if len(args) > 1 else "r"; flags = args[2] if len(args) > 2 else 0
            write = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        paths = [a for a in args if isinstance(a, (str, bytes, os.PathLike))][:2] or [args[0] if args else None]
        for a in paths:
            if not _ok(a, write): raise PermissionError(f"blocked in this runner: {ev} outside the work folder")
src = open("main.py").read()
code = compile(src, "main.py", "exec")
os.makedirs("out", exist_ok=True)
sys.addaudithook(hook)
sys.modules.pop("subprocess", None)
g = {"__name__": "__main__"}
exec(code, g)
'''

@functools.lru_cache(maxsize=1)
def netns_ok() -> bool:
    """True when this host lets an unprivileged process make its own network namespace (kernel-level no network)."""
    if os.name == "nt" or not shutil.which("unshare"): return False
    try: return subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=5).returncode == 0
    except Exception: return False

def mode() -> str:
    return "network namespace + audit hook + rlimits" if netns_ok() else "audit hook + rlimits (this host has no network namespaces)"

def _preexec(lim):
    def f():
        import resource
        mb = 1024 * 1024
        for r, v in ((resource.RLIMIT_CPU, (lim["cpu_s"], lim["cpu_s"] + 1)), (resource.RLIMIT_AS, (lim["mem_mb"] * mb,) * 2),
                     (resource.RLIMIT_FSIZE, (lim["fsize_mb"] * mb,) * 2), (resource.RLIMIT_NOFILE, (lim["nofile"],) * 2), (resource.RLIMIT_CORE, (0, 0))):
            with contextlib.suppress(Exception): resource.setrlimit(r, v)
    return f

@contextlib.contextmanager
def _slot(wait_s=30):
    """One run per worker process, and at most two across workers (lock files), so the 2 GB host keeps its headroom."""
    if not _LOCAL.acquire(timeout=wait_s): raise RuntimeError("Another build is running a calculation; try again in a moment.")
    held = None
    try:
        try:
            import fcntl
            from . import config
            d = Path(config.DATA_DIR) / "run"; d.mkdir(parents=True, exist_ok=True)
            end = time.time() + wait_s
            while held is None:
                for i in range(2):
                    h = open(d / f"buildrun-{i}.lock", "w")
                    try: fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB); held = h; break
                    except OSError: h.close()
                if held is None:
                    if time.time() > end: raise RuntimeError("The server is busy running other builds; try again in a moment.")
                    time.sleep(0.25)
        except ImportError: pass
        yield
    finally:
        if held is not None: held.close()
        _LOCAL.release()

def run(code: str, inputs: dict | None = None, limits: dict | None = None) -> dict:
    """Run `code` (Python) with the limits above. inputs: {name: text} written into the work folder first.
    Returns {ok, stdout, stderr, files: [{name, bytes, data}], seconds, mode, error}."""
    lim = dict(LIMITS, **(limits or {}))
    if os.name == "nt": return {"ok": False, "error": "Running code needs a Linux server.", "files": [], "stdout": "", "stderr": "", "mode": "unsupported"}
    work = Path(tempfile.mkdtemp(prefix="mbuild-"))
    t0 = time.time()
    try:
        (work / "main.py").write_text(code or "", encoding="utf-8"); (work / "_boot.py").write_text(BOOT, encoding="utf-8")
        for n, txt in (inputs or {}).items():
            safe = os.path.basename(str(n))[:80]
            if safe and safe not in ("main.py", "_boot.py"): (work / safe).write_text(str(txt)[:2_000_000], encoding="utf-8")
        argv = [sys.executable, "-I", "-X", "utf8", "_boot.py"]
        if netns_ok(): argv = ["unshare", "-rn"] + argv
        env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "MPLCONFIGDIR": str(work), "TMPDIR": str(work)}
        with _slot():
            p = subprocess.Popen(argv, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 preexec_fn=_preexec(lim), start_new_session=True, close_fds=True)
            try: out, err = p.communicate(timeout=lim["wall_s"])
            except subprocess.TimeoutExpired:
                with contextlib.suppress(Exception): os.killpg(p.pid, 9)
                out, err = p.communicate()
                return {"ok": False, "error": f"Stopped after {lim['wall_s']} seconds (time limit).", "stdout": out.decode("utf-8", "replace")[-lim["stdout"]:],
                        "stderr": err.decode("utf-8", "replace")[-4000:], "files": [], "seconds": round(time.time() - t0, 2), "mode": mode()}
        files, total = [], 0
        od = work / "out"
        if od.is_dir():
            for f in sorted(od.iterdir()):
                if len(files) >= lim["out_files"]: break
                if f.is_symlink() or not f.is_file() or f.suffix.lower() not in ALLOWED_OUT: continue
                b = f.read_bytes(); total += len(b)
                if total > lim["out_bytes"]: break
                files.append({"name": f.name[:80], "bytes": len(b), "data": b})
        se = err.decode("utf-8", "replace")
        ok = p.returncode == 0
        why = "" if ok else ("Ran out of memory (limit)." if "MemoryError" in se else "Ran out of CPU time (limit)." if p.returncode in (-24, -9) and time.time() - t0 < lim["wall_s"] else
                             (se.strip().splitlines() or ["The code stopped with an error."])[-1][:300])
        return {"ok": ok, "error": why, "stdout": out.decode("utf-8", "replace")[-lim["stdout"]:], "stderr": se[-4000:], "files": files,
                "seconds": round(time.time() - t0, 2), "mode": mode(), "returncode": p.returncode}
    finally:
        shutil.rmtree(work, ignore_errors=True)
