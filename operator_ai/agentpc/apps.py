"""Member web apps with a live link (grokparity2-v1).

A member says "build me a working X app": the computer writes a real codebase (Flask/FastAPI/any Python web server + HTML), runs its
tests, zips it, and publish_app gives it a shareable link /p/<token>/ that serves the RUNNING app.

Isolation (see sbin/apc_serve.py): the app runs in its own bubblewrap sandbox as the unprivileged mbagent user with NO network at all;
the only way in is one unix socket the host proxies to. Per app: 0.5 CPU, 256 MB RAM (no swap), 64 processes, 64 MB disk; all apps
together: 1.5 GB / 2 cores / 384 processes inside the agent-computer ceiling, at most OPERATOR_APPS_MAX_RUNNING (4) at once. An app
stops after 10 idle minutes (or 1 hour), and starts again on the next visit (data kept). Visitors' cookies / auth headers never reach
the app and the app can't set cookies; pages are served with a CSP sandbox (opaque origin), so an app can't read or call MBang AI."""
from __future__ import annotations
import glob, json, os, re, secrets, shlex, shutil, subprocess, time
from pathlib import Path
from . import sandbox as sb
try: import fcntl
except ImportError: fcntl = None   # Windows: apps never run here (available() is False); the lock below is only reached on Linux

LAUNCHER = "/opt/mbang-agentpc/apc_serve.py"
TOK = re.compile(r"[A-Za-z0-9]{12,24}")
MAX_FILES, MAX_BYTES = 400, 12 * 1048576
SKIP = ("node_modules", "__pycache__", ".venv", "venv", ".git", ".pytest_cache", "browser", "uploads")

def _env_int(k, d):
    try: return int(os.environ.get(k) or d)
    except ValueError: return d
def max_running(): return max(1, min(_env_int("OPERATOR_APPS_MAX_RUNNING", 4), 8))
def idle_s(): return max(30, min(_env_int("OPERATOR_APPS_IDLE_S", 600), 3600))
def limits(): return {"cpu": 0.5, "mem_mb": 256, "pids": 64, "disk_mb": 64, "idle_s": idle_s(), "max_secs": 3600}

class AppError(Exception): pass

def available(): return sb.platform_supported() and fcntl is not None and os.path.exists(LAUNCHER) and sb.available()
def _run():
    d = Path(sb.base()) / "run" / "apps"
    if not d.is_dir():
        try: d.mkdir(mode=0o711)
        except OSError: pass
    return d
def app_dir(key, tok): return Path(sb.base()) / "members" / key / "apps" / tok

def find(tok):
    """token -> (member key, app dir) or None. Tokens are unguessable; exactly one hit or nothing."""
    if not TOK.fullmatch(tok or ""): return None
    hits = [h for h in glob.glob(os.path.join(sb.base(), "members", "*", "apps", tok)) if not os.path.islink(h)]
    if len(hits) != 1 or not os.path.isdir(os.path.join(hits[0], "src")): return None
    return Path(hits[0]).parent.parent.name, Path(hits[0])

def meta(tok):
    f = find(tok)
    if not f: return None
    try: return json.loads((f[1] / "meta.json").read_text())
    except Exception: return None

def guess_start(src: Path):
    """The start command when the agent didn't give one."""
    for name in ("app.py", "main.py", "server.py", "run.py", "wsgi.py"):
        p = src / name
        if not p.is_file(): continue
        t = p.read_text(errors="replace")[:60000]
        if re.search(r"\bFastAPI\s*\(", t) and not re.search(r"uvicorn\.run\(", t): return ["uvicorn", f"{name[:-3]}:app", "--host", "127.0.0.1", "--port", "8000"]
        return ["python3", name]
    if (src / "index.html").is_file(): return ["python3", "-m", "http.server", "8000", "--bind", "127.0.0.1"]
    return None

def publish(key, d, start=None, title=""):
    """Snapshot <d> from the member's files into apps/<tok>/src. Returns {"tok","url","files","bytes","start","zip"}."""
    root = sb.store(key).resolve()
    d = str(d or "").strip().strip("/") or "."
    src = root if d == "." else sb.safe_path(key, d)
    if not src.is_dir(): raise AppError(f"{d}/ isn't a folder on the computer.")
    files, total = [], 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(x.startswith(".") or x in SKIP for x in rel.parts): continue
        if p.is_symlink(): raise AppError("symlinks can't be published")
        if not p.is_file(): continue
        total += p.stat().st_size; files.append((rel, p))
        if len(files) > MAX_FILES or total > MAX_BYTES: raise AppError(f"That app is too big to host (max {MAX_FILES} files / {MAX_BYTES // 1048576} MB).")
    if not files: raise AppError(f"{d}/ is empty.")
    argv = None
    if start:
        try: argv = shlex.split(str(start))[:32]
        except ValueError: raise AppError("start command doesn't parse")
        if not argv or any(len(a) > 300 for a in argv): raise AppError("bad start command")
        if re.search(r"\b(?:pip|npm|apt|curl|wget|sudo)\b", " ".join(argv)): raise AppError("the start command can't install anything (the app has no internet); everything it needs is already installed")
    argv = argv or guess_start(src)
    if not argv: raise AppError("Couldn't tell how to start it: give start (e.g. \"python3 app.py\") and make the app listen on 127.0.0.1:8000.")
    tok = secrets.token_urlsafe(14).replace("-", "x").replace("_", "y")[:18]
    ad = app_dir(key, tok); dst = ad / "src"; dst.mkdir(parents=True, mode=0o700)
    os.chmod(ad.parent, 0o700); os.chmod(ad, 0o700)
    for rel, p in files:
        q = dst / rel; q.parent.mkdir(parents=True, exist_ok=True, mode=0o700); shutil.copyfile(p, q)
    m = {"tok": tok, "member": key, "dir": d, "start": argv, "title": str(title or d)[:80], "created": time.time(), "files": len(files), "bytes": total}
    (ad / "meta.json").write_text(json.dumps(m))
    # a downloadable zip of the source, in the member's own files
    zname = (re.sub(r"[^\w-]", "_", d if d != "." else "app")[:40] or "app") + ".zip"
    try:
        shutil.make_archive(str(root / zname[:-4]), "zip", str(dst)); m["zip"] = zname
    except Exception: m["zip"] = None
    (ad / "meta.json").write_text(json.dumps(m))
    return {**m, "url": f"/p/{tok}/"}

# ---------------- running
def sock(tok): return _run() / tok / "app.sock"
def log_tail(tok, n=3000):
    p = _run() / tok / "app.log"
    try:   # the sandbox writes this file: never follow a link it might plant
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))   # Windows lacks both flags
        try:
            st = os.fstat(fd)
            if __import__("stat").S_ISREG(st.st_mode):
                os.lseek(fd, max(0, st.st_size - n), 0); return os.read(fd, n).decode("utf-8", "replace")
        finally: os.close(fd)
    except OSError: pass
    try: return str(json.loads((_run() / (tok + ".state")).read_text()).get("log_tail") or "")[-n:]
    except Exception: return ""

def state(tok):
    try: return json.loads((_run() / (tok + ".state")).read_text())
    except Exception: return {}

def alive(tok):
    import socket
    s = sock(tok)
    if not s.exists(): return False
    c = socket.socket(socket.AF_UNIX); c.settimeout(1)
    try: c.connect(str(s)); return True
    except OSError: return False
    finally: c.close()

def _launcher_running(tok):
    st = state(tok)
    return st.get("status") in ("starting", "running") and st.get("pid") and os.path.exists(f"/proc/{st['pid']}")

def running():
    out = []
    for s in _run().glob("*/app.sock"):
        tok = s.parent.name
        if TOK.fullmatch(tok) and alive(tok):
            try: hit = (_run() / (tok + ".hit")).stat().st_mtime
            except OSError: hit = 0
            out.append({"tok": tok, "last_hit": hit})
    return out

def touch(tok):
    h = _run() / (tok + ".hit")
    try:
        if not h.exists() or time.time() - h.stat().st_mtime > 5: h.touch()
    except OSError: pass

def stop(tok):
    if not TOK.fullmatch(tok or ""): return False
    (_run() / (tok + ".stop")).touch(); return True

def ensure(tok, wait_s=25):
    """Make sure the app is running; returns the socket path. Cross-process (several app workers): one starter per app via flock."""
    f = find(tok)
    if not f: raise AppError("not found")
    if alive(tok): touch(tok); return str(sock(tok))
    if not available(): raise AppError("Apps can't run on this server right now.")
    if not sb.settings().get("agentpc_enabled"): raise AppError("off")
    key, ad = f
    lk = open(_run() / (tok + ".lock"), "a+")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if alive(tok): touch(tok); return str(sock(tok))
        if not _launcher_running(tok):
            run = running()
            if len(run) >= max_running():
                old = sorted(run, key=lambda r: r["last_hit"])[0]
                if time.time() - old["last_hit"] < 60: raise AppError("busy")
                stop(old["tok"]); time.sleep(4)
            m = json.loads((ad / "meta.json").read_text())
            try: (_run() / (tok + ".stop")).unlink()
            except OSError: pass
            spec = {"base": sb.base(), "member": key, "app": tok, "argv": m["start"], **limits()}
            p = subprocess.Popen(["sudo", "-n", "/usr/bin/python3", "-I", LAUNCHER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 start_new_session=True, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, close_fds=True)
            p.stdin.write(json.dumps(spec).encode()); p.stdin.close()
            line = p.stdout.readline().decode(errors="replace").strip(); p.stdout.close()
            try: r = json.loads(line or "{}")
            except Exception: r = {"ok": False, "error": "launcher gave no answer"}
            if not r.get("ok"): raise AppError(str(r.get("error") or "couldn't start"))
        t = time.time() + wait_s
        while time.time() < t:
            if alive(tok): touch(tok); return str(sock(tok))
            st = state(tok)
            if st.get("status") == "stopped" and st.get("started", 0) > time.time() - wait_s - 5: raise AppError("crashed")
            time.sleep(0.4)
        raise AppError("starting")
    finally:
        try: fcntl.flock(lk, fcntl.LOCK_UN)
        except OSError: pass
        lk.close()

def request(tok, method="GET", path="/", body=b"", headers=None, timeout=20):
    """Host-side HTTP call to the running app over its unix socket (used by the proxy route and by publish_app's self-test)."""
    import httpx
    s = ensure(tok)
    with httpx.Client(transport=httpx.HTTPTransport(uds=s), timeout=timeout, follow_redirects=False) as c:
        return c.request(method, "http://app" + path, content=body, headers=headers or {})

MAX_PER_MEMBER = 6
def prune_member(key, keep=None):
    """Each member keeps their newest MAX_PER_MEMBER apps; older ones are stopped and removed."""
    d = Path(sb.base()) / "members" / key / "apps"
    if not d.is_dir(): return 0
    items = sorted((a for a in d.iterdir() if TOK.fullmatch(a.name) and a.name != keep), key=lambda a: a.stat().st_mtime, reverse=True)
    n = 0
    for a in items[MAX_PER_MEMBER - 1:]:
        stop(a.name); shutil.rmtree(a, ignore_errors=True); n += 1
    return n

def remove_member(key):
    """Wiping a member's computer stops and deletes their apps."""
    d = Path(sb.base()) / "members" / key / "apps"
    if not d.is_dir() or d.is_symlink(): return 0
    n = 0
    for a in d.iterdir():
        if TOK.fullmatch(a.name):
            stop(a.name); n += 1
    time.sleep(4 if n else 0)
    shutil.rmtree(d, ignore_errors=True)
    return n
