"""Host side of the member computer: who owns which sandbox, quotas, the global queue, and the launcher call.

Isolation itself lives in the root launcher (sbin/apc_run.py, installed to /opt/mbang-agentpc): bubblewrap + the unprivileged
`mbagent` user + cgroup v2 limits + a tmpfs disk quota + no network (or the guarded egress proxy for browser jobs).
Here: member key = sha256(tenant:username) so two members never share a store; a cross-process slot queue (flock files, the app
runs several workers) caps how many jobs run at once on the box; one job at a time per member; daily task/compute quotas;
every job is metered. Files are read and served from the member's store directly (owned by the app user, symlinks never exist there).

Package 39: every capability is reported honestly per host (capabilities(): available / unsupported / access_blocked / unverified).
The Linux primitives (bubblewrap, sudo -n, cgroup v2, AF_UNIX proxy socket) do not exist on Windows: there the computer reports
`unsupported` and refuses to run jobs instead of raising or pretending. Path checks use os.path.realpath and reject every reparse
point (symlink, junction, mount point) on the way, so a planted link can never lead out of the member's store on any platform."""
from __future__ import annotations
import contextlib, hashlib, importlib.util, json, os, re, secrets, shutil, stat as _stat, subprocess, sys, threading, time
from pathlib import Path
from .. import db

try: import fcntl                     # POSIX; a Windows dev box may carry a site-packages shim, or none at all
except ImportError: fcntl = None
try: import msvcrt                    # Windows byte-range locks (fallback when there is no fcntl at all)
except ImportError: msvcrt = None

LAUNCHER = "/opt/mbang-agentpc/apc_run.py"
CGROUP2 = "/sys/fs/cgroup/cgroup.controllers"
IS_WINDOWS = os.name == "nt"
STATES = ("available", "unsupported", "access_blocked", "unverified")
DEFAULTS = {"agentpc_enabled": True, "agentpc_max_concurrent": 3, "agentpc_cpu": 1.0, "agentpc_mem_mb": 768, "agentpc_browser_mem_mb": 1024,
            "agentpc_pids": 128, "agentpc_disk_mb": 200, "agentpc_step_timeout_s": 120, "agentpc_task_steps": 30, "agentpc_task_minutes": 10,
            "agentpc_daily_tasks": 30, "agentpc_daily_compute_min": 60, "agentpc_persist": True, "agentpc_queue_wait_s": 240}
KEYS = tuple(DEFAULTS)
CLAMP = {"agentpc_max_concurrent": (1, 6), "agentpc_cpu": (0.25, 2), "agentpc_mem_mb": (256, 2048), "agentpc_browser_mem_mb": (512, 2048),
         "agentpc_pids": (32, 512), "agentpc_disk_mb": (32, 2048), "agentpc_step_timeout_s": (10, 600), "agentpc_task_steps": (2, 30),
         "agentpc_task_minutes": (1, 30), "agentpc_daily_tasks": (1, 1000), "agentpc_daily_compute_min": (1, 1440), "agentpc_queue_wait_s": (10, 900)}

class ComputerError(Exception): pass
class Busy(ComputerError): pass
class QuotaHit(ComputerError): pass
class Cancelled(ComputerError): pass
class Unsupported(ComputerError): pass

_BASE_FALLBACK = {}
def base() -> str:
    """Stress test 12 Nov 2026: on Render /var/lib is read-only for the app user, so /api/studio/ads, /api/agentpc/status and
    /api/agentpc/files 500'd with PermissionError. When the default can't be created or written, use the app's own data dir."""
    env = os.environ.get("OPERATOR_AGENTPC_BASE")
    if env: return env
    d = "/var/lib/mbang-agentpc"
    if d in _BASE_FALLBACK: return _BASE_FALLBACK[d]
    try:
        os.makedirs(d, exist_ok=True); ok = os.access(d, os.W_OK)
    except OSError: ok = False
    if not ok:
        from ..config import DATA_DIR
        alt = os.path.join(str(DATA_DIR), "agentpc"); os.makedirs(alt, exist_ok=True); _BASE_FALLBACK[d] = alt; return alt
    _BASE_FALLBACK[d] = d; return d

# ---------------- platform + capability flags (honest, per host)
def platform_name() -> str:
    return "windows" if IS_WINDOWS else "linux" if sys.platform.startswith("linux") else sys.platform

def platform_supported() -> bool:
    """The sandbox launcher needs Linux: bubblewrap namespaces, setuid, cgroup v2, AF_UNIX. Nothing else is a sandbox here."""
    return sys.platform.startswith("linux")

def _sudo_ok() -> bool:
    """sudo -n must answer without a password; otherwise the launcher is access-blocked (installed but not runnable by this user)."""
    if not platform_supported() or shutil.which("sudo") is None: return False
    try: return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5).returncode == 0
    except Exception: return False

def symlink_creation_available() -> bool:
    """Can THIS process create a symlink? (Windows needs a privilege it usually lacks.) Only tests and the flags care; the escape
    check itself never depends on it: it rejects every reparse point it finds and resolves with realpath regardless."""
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as td:
            t = os.path.join(td, "t"); os.mkdir(t); os.symlink(t, os.path.join(td, "l"), target_is_directory=True); return True
    except (OSError, NotImplementedError, AttributeError): return False

_PROBE: dict = {}
def probe(max_age_s=60) -> dict:
    """Raw facts about this host; capabilities() maps them to flags. Tests feed crafted probes to check the Linux mapping anywhere.
    Cached for a minute (sudo -n and the symlink check cost a little) and keyed on the base dir, so a test that moves the base sees its own."""
    import socket
    ck = (base(), LAUNCHER)
    if _PROBE.get("k") == ck and time.time() - _PROBE.get("t", 0) < max_age_s: return dict(_PROBE["v"])
    v = _probe(socket); _PROBE.update({"k": ck, "t": time.time(), "v": v}); return dict(v)

def _probe(socket) -> dict:
    chrome = "/usr/bin/google-chrome"
    try:
        from .. import browser_service as bs
        chrome = bs.CHROME
    except Exception: pass
    return {"platform": platform_name(), "linux": platform_supported(), "bwrap": shutil.which("bwrap") is not None,
            "sudo": shutil.which("sudo") is not None, "sudo_ok": _sudo_ok(), "launcher": os.path.exists(LAUNCHER),
            "cgroup2": os.path.exists(CGROUP2), "members_dir": os.path.isdir(os.path.join(base(), "members")),
            "af_unix": hasattr(socket, "AF_UNIX") and not IS_WINDOWS, "chrome_path": chrome,
            "chrome": Path(chrome).exists(), "playwright": importlib.util.find_spec("playwright") is not None,
            "symlink_create": symlink_creation_available(), "real_verified": os.environ.get("AGENTPC_REAL") == "1"}

def _flag(state, why):
    assert state in STATES
    return {"state": state, "why": why}

def capabilities(p: dict | None = None) -> dict:
    """What this member computer can really do HERE, one honest flag each. Never says 'available' for something unproven: the Linux
    launcher path stays `unverified` until the staging escape test (tests/test_agentpc.py, AGENTPC_REAL=1) has run on the box."""
    p = p or probe()
    out = {"platform": p["platform"]}
    out["sandboxed_files"] = _flag("available", "per-member store under members/<sha256(tenant:user)>/files; realpath + reparse-point checks on every path")
    if not p["linux"]:
        why = f"{p['platform']} lacks the Linux sandbox primitives (bubblewrap namespaces, setuid mbagent, cgroup v2); jobs are refused, never faked"
        out["process_isolation"] = _flag("unsupported", why)
        out["resource_limits"] = _flag("unsupported", "cgroup v2 cpu/memory/pids and the tmpfs disk quota need Linux; the clamped limits are only recorded here")
        out["network_egress_policy"] = _flag("unsupported", "the guarded proxy needs an AF_UNIX socket bound into the sandbox; the host-side allow/deny decision itself is available (egress.decide)")
        out["session_isolation"] = _flag("unsupported", "a fresh browser profile and private tmpfs per job exist only inside the Linux sandbox")
    elif not p["bwrap"] or not p["cgroup2"]:
        miss = ", ".join(n for n, ok in (("bwrap", p["bwrap"]), ("cgroup v2", p["cgroup2"])) if not ok)
        out["process_isolation"] = _flag("unsupported", "missing on this Linux host: " + miss)
        out["resource_limits"] = _flag("unsupported", "missing on this Linux host: " + miss)
        out["network_egress_policy"] = _flag("unverified", "proxy code present; no sandbox to bind it into on this host")
        out["session_isolation"] = _flag("unsupported", "no sandbox on this host")
    elif not p["launcher"] or not p["sudo_ok"] or not p["members_dir"]:
        miss = ", ".join(n for n, ok in ((LAUNCHER, p["launcher"]), ("sudo -n", p["sudo_ok"]), ("members dir under " + base(), p["members_dir"])) if not ok)
        out["process_isolation"] = _flag("access_blocked", "primitives present but not usable by this user: " + miss + " (deploy/agentpc_install.sh)")
        out["resource_limits"] = _flag("access_blocked", "the root launcher applies them and is not runnable here: " + miss)
        out["network_egress_policy"] = _flag("unverified", "proxy code present and AF_UNIX available; not exercised without the launcher")
        out["session_isolation"] = _flag("access_blocked", "fresh profile per job is applied by the launcher, which is not runnable here")
    else:
        real = bool(p.get("real_verified"))
        tail = "" if real else "; run the staging escape test (AGENTPC_REAL=1) to verify on this box"
        out["process_isolation"] = _flag("available" if real else "unverified", "bubblewrap + mbagent + cgroup v2 via the root launcher" + tail)
        out["resource_limits"] = _flag("available" if real else "unverified", "cgroup v2 cpu.max / memory.max / pids.max + tmpfs disk quota per job" + tail)
        out["network_egress_policy"] = _flag("available" if real else "unverified", "no network, or one guarded AF_UNIX proxy (public 80/443 only, per-job budgets, optional allow-list + job token)" + tail)
        out["session_isolation"] = _flag("available" if real else "unverified", "fresh browser profile and private tmpfs per job" + tail)
    out["cancellation"] = _flag("available", "a cancel flag per member is checked before every step and kills a launcher process in flight")
    out["egress_allow_list"] = _flag("available", "host-side decision (egress.decide): deny-list, SSRF guard, optional per-job allow-list and job token")
    out["fetch_readonly"] = _flag("available", "guarded GET without a browser (SSRF guard on every hop, robots honoured, metered)")
    if p["chrome"] and p["playwright"] and p["linux"]:
        out["browser_readonly"] = _flag("unverified", "headless Chrome + Playwright present; read-only (GET/HEAD, no logins, no bot-check bypass); verified only by the chrome-marked tests")
    elif not p["chrome"]:
        out["browser_readonly"] = _flag("unsupported", f"no Chrome at {p.get('chrome_path')} on this host; plain guarded fetch (no JS) is what runs")
    else:
        out["browser_readonly"] = _flag("unsupported", "no usable headless browser on this host; plain guarded fetch (no JS) is what runs")
    out["browser_interactive"] = _flag("unsupported", "by design: no form posts, logins, typing or captcha bypass; a login wall is reported, never crossed")
    out["native_desktop"] = _flag("unsupported", "there is no desktop here: a read-only headless browser is never presented as a native computer")
    out["symlink_creation"] = _flag("available" if p["symlink_create"] else "unsupported", "only matters for tests that plant links; the escape check does not need it")
    try:   # Package 39: the member's supervised browser with human takeover (separate from the read-only reader above)
        from . import browser_session as _bsn
        mb = _bsn.capabilities()["member_browser"]; out["member_browser"] = _flag(mb["state"], mb["why"] + "; logins, codes and CAPTCHAs are handed to the member, never done by the agent")
    except Exception as e:
        out["member_browser"] = _flag("unsupported", f"member browser module unavailable: {type(e).__name__}")
    try:   # addendum s.9: per-member Linux desktop runtime (Xvfb + xdotool + xwd); exact missing binaries when it can't run here
        from . import desktop_runtime as _dr
        dp = _dr.probe(); out["member_desktop"] = _flag(dp["state"], dp["why"])
    except Exception as e:
        out["member_desktop"] = _flag("unsupported", f"desktop runtime module unavailable: {type(e).__name__}")
    return out

_MEMBER_WHY = {"available": "Ready on this server.", "unverified": "Present on this server, not yet verified by the operator.",
               "unsupported": "Not supported on this server.", "access_blocked": "Installed on this server, but not switched on for use yet."}
def member_view(caps: dict) -> dict:
    """The same honest flags for anyone who is not the platform owner: every state is kept, the operator's diagnosis is not. `why` on the
    owner's view names server paths (the launcher under /opt, the data directory, the Chrome binary, install scripts and packages); a
    member has no use for those and they are not theirs to read (names gate, Linux review of b789e869 item 4)."""
    return {k: ({"state": v["state"], "why": _MEMBER_WHY.get(v["state"], "Not available on this server.")} if isinstance(v, dict) and "state" in v else v)
            for k, v in caps.items()}

def available() -> bool:
    """The launcher can be used from here. False on Windows whatever files exist: there is no sandbox to run in."""
    return platform_supported() and os.path.exists(LAUNCHER) and shutil.which("sudo") is not None and os.path.isdir(os.path.join(base(), "members"))

def unavailable_reason() -> str:
    if not platform_supported(): return f"The member computer needs a Linux sandbox; this server runs {platform_name()}, where process isolation is unsupported."
    return "The member computer isn't installed on this server (deploy/agentpc_install.sh)."

# ---------------- owner settings (platform-wide, stored in the OWNER's database whichever workspace is asking)
def _owner_db(): return db.DB
def settings() -> dict:
    out = dict(DEFAULTS)
    try:
        with db.use(_owner_db()):
            from .. import settings as st
            for k in KEYS:
                v = st.get(k, None)
                if v is not None: out[k] = v
    except Exception: pass
    for k, (lo, hi) in CLAMP.items():
        try: out[k] = type(DEFAULTS[k])(min(max(float(out[k]), lo), hi))
        except Exception: out[k] = DEFAULTS[k]
    out["agentpc_enabled"] = bool(out["agentpc_enabled"]); out["agentpc_persist"] = bool(out["agentpc_persist"])
    return out

def put_settings(vals: dict, by="owner") -> dict:
    from .. import settings as st
    with db.use(_owner_db()):
        for k, v in (vals or {}).items():
            if k in KEYS: st.put(k, v, by=by)
    return settings()

# ---------------- identity
def member_key(tenant_id, username) -> str:
    return hashlib.sha256(f"agentpc:{tenant_id or 'owner'}:{username or 'owner'}".encode()).hexdigest()[:32]

def who():
    from .. import tenancy
    t = tenancy.current(); return (t or {}).get("id") or "owner"

def is_reparse(p) -> bool:
    """A symlink on any OS, or a Windows reparse point (junction, mount point, OneDrive placeholder...). os.path.islink misses junctions."""
    try: st = os.lstat(p)
    except OSError: return False
    return _stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & getattr(_stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))

def store(key) -> Path:
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{16,64}", key): raise ComputerError("bad member key")
    p = Path(base()) / "members" / key / "files"
    if is_reparse(p.parent) or is_reparse(p): raise ComputerError("member store is a link; refusing")   # never follow a planted link
    p.mkdir(parents=True, exist_ok=True, mode=0o700); os.chmod(p.parent, 0o700); os.chmod(p, 0o700)
    return p

_WIN_ABS = re.compile(r"^(?:[A-Za-z]:|//)")

def _inside(real: str, root: str) -> bool:
    try: return os.path.commonpath([real, root]) == root and real != root
    except ValueError: return False   # different drives on Windows

def safe_path(key, rel) -> Path:
    """A path inside the member's store; refuses .., absolute paths (POSIX, drive-letter and UNC), NUL bytes, and any symlink / junction /
    reparse point on the way. The final check is os.path.realpath(candidate) inside realpath(store), so even a link this check could not
    classify cannot escape."""
    root = os.path.realpath(store(key))
    s = str(rel or "").strip().replace("\\", "/")
    if not s or "\x00" in s or _WIN_ABS.match(s) or os.path.splitdrive(s)[0]: raise ComputerError("bad file path")
    s = s.lstrip("/")   # leading slash = inside the store, never the host root
    parts = [x for x in s.split("/") if x not in ("", ".")]
    if not parts or any(x == ".." for x in parts): raise ComputerError("bad file path")
    cur = Path(root)
    for part in parts:
        cur = cur / part
        if is_reparse(cur): raise ComputerError("bad file path")
    p = Path(root).joinpath(*parts)
    if not _inside(os.path.realpath(p), root): raise ComputerError("bad file path")
    return p

def list_files(key, limit=500):
    root = store(key); out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and not is_reparse(os.path.join(dp, d)))
        for f in sorted(fns):
            fp = os.path.join(dp, f)
            if is_reparse(fp) or not os.path.isfile(fp): continue
            st = os.stat(fp); out.append({"path": os.path.relpath(fp, root).replace("\\", "/"), "bytes": st.st_size, "mtime": int(st.st_mtime)})
            if len(out) >= limit: return out
    return out

def usage_bytes(key):
    return sum(f["bytes"] for f in list_files(key, 5000))

def wipe(key):
    root = store(key)
    for c in root.iterdir():
        if c.is_dir() and not is_reparse(c): shutil.rmtree(c)
        else: c.unlink()
    ver = root.parent / "versions"   # agentichard E6: a wipe removes kept old versions too
    if ver.is_dir() and not is_reparse(ver): shutil.rmtree(ver)
    pub = root.parent / "published"   # grokparity-v1: wiping the computer takes its preview links down too
    if pub.is_dir() and not is_reparse(pub): shutil.rmtree(pub)
    try:   # grokparity2-v1: ...and stops and deletes its running apps
        from . import apps
        apps.remove_member(key)
    except Exception: pass

# ---------------- daily quotas + run log (owner DB, one table for all members: the owner sees the whole box)
_ready = set(); _rl = threading.Lock()
def _init():
    p = str(_owner_db())
    with db.use(_owner_db()):
        if db.prepared(_ready, "agentpc_jobs"): return
    with _rl, db.use(_owner_db()):
        db.x("CREATE TABLE IF NOT EXISTS agentpc_jobs(id INTEGER PRIMARY KEY, ts REAL, day TEXT, member TEXT, tenant TEXT, username TEXT, "
             "task TEXT, kind TEXT, secs REAL, cpu_secs REAL, mem_peak_mb REAL, exit INTEGER, flags TEXT)")
        db.x("CREATE TABLE IF NOT EXISTS agentpc_tasks(id INTEGER PRIMARY KEY, ts REAL, day TEXT, member TEXT, tenant TEXT, username TEXT, "
             "text TEXT, status TEXT, steps INTEGER, files TEXT, summary TEXT, ended REAL)")
        _ready.add(p)

def _day(): return time.strftime("%Y-%m-%d", time.gmtime())

def today(key):
    _init()
    with db.use(_owner_db()):
        t = db.q("SELECT COUNT(*) n FROM agentpc_tasks WHERE day=? AND member=?", (_day(), key), one=True)
        s = db.q("SELECT COALESCE(SUM(secs),0) s FROM agentpc_jobs WHERE day=? AND member=?", (_day(), key), one=True)
    return {"tasks": int(t["n"]), "compute_min": round(float(s["s"]) / 60, 2)}

def check_quota(key, cfg=None):
    cfg = cfg or settings(); u = today(key)
    if u["tasks"] >= cfg["agentpc_daily_tasks"]:
        raise QuotaHit(f"Your computer has done {u['tasks']} tasks today, which is today's limit. It resets at midnight UTC.")
    if u["compute_min"] >= cfg["agentpc_daily_compute_min"]:
        raise QuotaHit(f"Your computer has used {u['compute_min']:.0f} of {cfg['agentpc_daily_compute_min']} compute minutes today. It resets at midnight UTC.")
    return u

def task_open(key, tenant, username, text):
    _init()
    with db.use(_owner_db()):
        return db.x("INSERT INTO agentpc_tasks(ts,day,member,tenant,username,text,status,steps,files,summary) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (time.time(), _day(), key, tenant, username, text[:2000], "running", 0, "[]", ""))

def task_close(task_id, status, steps, files, summary):
    with db.use(_owner_db()):
        db.x("UPDATE agentpc_tasks SET status=?, steps=?, files=?, summary=?, ended=? WHERE id=?",
             (status, steps, json.dumps(files)[:20000], (summary or "")[:4000], time.time(), task_id))

def tasks(key, n=20):
    _init()
    with db.use(_owner_db()):
        return [dict(r) for r in db.q("SELECT id,ts,text,status,steps,files,summary,ended FROM agentpc_tasks WHERE member=? ORDER BY id DESC LIMIT ?", (key, n))]

def box_stats():
    _init()
    with db.use(_owner_db()):
        r = db.q("SELECT COUNT(*) n, COALESCE(SUM(secs),0) s, COALESCE(MAX(mem_peak_mb),0) m FROM agentpc_jobs WHERE day=?", (_day(),), one=True)
    return {"jobs_today": int(r["n"]), "compute_min_today": round(float(r["s"]) / 60, 1), "max_mem_peak_mb": r["m"], "running": running()}

# ---------------- cancellation (a flag file per member: one task at a time per member, so the flag is that task's)
def _cancel_file(key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{16,64}", key): raise ComputerError("bad member key")
    return _rundir() / f"cancel-{key}"

def request_cancel(key) -> bool:
    """Ask the member's running task to stop. Checked before every step; a launcher process in flight is killed."""
    _cancel_file(key).write_text(str(time.time())); return True

def cancel_requested(key) -> bool:
    """False for anything that is not a member key (nothing can have asked such a task to stop)."""
    try: return _cancel_file(key).exists()
    except ComputerError: return False

def clear_cancel(key):
    try: _cancel_file(key).unlink()
    except OSError: pass

# ---------------- global queue (cross-process): N slot files, a job holds one flock for its whole run; one job per member
def _rundir():
    d = Path(base()) / "run"; (d / "slots").mkdir(parents=True, exist_ok=True); return d

def _lock_nb(h):
    """Exclusive non-blocking lock on an open file: fcntl.flock where it exists, msvcrt byte-range lock otherwise. BlockingIOError = held."""
    if fcntl is not None: fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB); return
    if msvcrt is not None:
        try: h.seek(0); msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1); return
        except OSError as e: raise BlockingIOError(str(e)) from e
    raise Unsupported("file locks are not available on this platform")

def _unlock(h):
    try:
        if fcntl is not None: fcntl.flock(h, fcntl.LOCK_UN)
        elif msvcrt is not None: h.seek(0); msvcrt.locking(h.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError: pass

def running():
    n = 0
    for f in (_rundir() / "slots").glob("slot-*"):
        try:
            with open(f, "a+") as h:
                try: _lock_nb(h); _unlock(h)
                except BlockingIOError: n += 1
        except OSError: pass
    return n

@contextlib.contextmanager
def slot(key, cfg, on_wait=None):
    rd = _rundir(); n = int(cfg["agentpc_max_concurrent"]); deadline = time.time() + cfg["agentpc_queue_wait_s"]
    mh = open(rd / "slots" / f"member-{key}", "a+")
    try:
        while True:
            try: _lock_nb(mh); break
            except BlockingIOError:
                if time.time() > deadline: raise Busy("Your computer is still busy with another step. Try again in a minute.")
                time.sleep(0.5)
        waited = False
        while True:
            for i in range(n):
                h = open(rd / "slots" / f"slot-{i}", "a+")
                try: _lock_nb(h)
                except BlockingIOError: h.close(); continue
                try: yield {"slot": i, "waited": waited}
                finally: _unlock(h); h.close()
                return
            if time.time() > deadline: raise Busy("Every member computer on this server is busy right now. Try again in a few minutes.")
            if on_wait and not waited: on_wait()
            waited = True; time.sleep(0.7)
    finally:
        _unlock(mh); mh.close()

@contextlib.contextmanager
def member_lock(key, wait_s=120):
    """Host-side writes into a member's store (uploads, tool writes) never overlap a job's copy-back."""
    mh = open(_rundir() / "slots" / f"member-{key}", "a+"); t = time.time() + wait_s
    try:
        while True:
            try: _lock_nb(mh); break
            except BlockingIOError:
                if time.time() > t: raise Busy("Your computer is busy; try again in a moment.")
                time.sleep(0.3)
        yield
    finally:
        _unlock(mh); mh.close()

# ---------------- run one job
def job_spec(key, argv, cfg, *, kind="code", mode="home", outdir=None, timeout_s=None) -> dict:
    """The launcher spec: ONLY this member's key, the argv, the clamped resource limits and the mode. No host paths beyond the base,
    no environment, no tokens: nothing of another member and nothing of the app can ride along into the sandbox."""
    browser = kind == "browser"
    spec = {"base": base(), "member": key, "job": secrets.token_hex(8), "argv": [str(a) for a in argv][:64],
            "cpu": cfg["agentpc_cpu"], "mem_mb": cfg["agentpc_browser_mem_mb"] if browser else cfg["agentpc_mem_mb"],
            "pids": max(cfg["agentpc_pids"], 256) if browser else cfg["agentpc_pids"], "disk_mb": cfg["agentpc_disk_mb"],
            "timeout_s": min(int(timeout_s or cfg["agentpc_step_timeout_s"]), int(cfg["agentpc_step_timeout_s"]) * (2 if browser else 1)),
            "net": "none", "mode": mode, "persist": cfg["agentpc_persist"]}
    if outdir: spec["outdir"] = outdir
    return spec

def _launcher_argv():
    return ["sudo", "-n", "/usr/bin/python3", "-I", LAUNCHER]

def _launcher_env():
    """A clean environment for the launcher: never the app's (keys, tokens, OPERATOR_* settings stay on the host side)."""
    if IS_WINDOWS:   # only ever reached by tests that stub the launcher: Python itself needs SystemRoot to start on Windows
        return {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}

def _launch(spec, key, cancel_poll_s=0.2) -> dict:
    """Run the launcher, feeding the spec on stdin; poll the member's cancel flag and kill the launcher when it appears."""
    timeout = spec["timeout_s"] + 60
    try:
        p = subprocess.Popen(_launcher_argv(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_launcher_env())
    except Exception as e:
        return {"ok": False, "error": f"launcher error: {type(e).__name__}"}
    try:
        try: p.stdin.write(json.dumps(spec)); p.stdin.close()
        except OSError: pass
        out, err, t0 = [], [], time.time()
        def _drain(stream, into):
            try: into.append(stream.read())
            except Exception: pass
        ts = [threading.Thread(target=_drain, args=(p.stdout, out), daemon=True), threading.Thread(target=_drain, args=(p.stderr, err), daemon=True)]
        for t in ts: t.start()
        while p.poll() is None:
            if cancel_requested(key):
                p.kill(); p.wait(timeout=10)
                return {"ok": False, "cancelled": True, "error": "cancelled", "secs": round(time.time() - t0, 2)}
            if time.time() - t0 > timeout:
                p.kill(); p.wait(timeout=10)
                return {"ok": False, "error": "launcher did not answer", "timed_out": True, "secs": round(time.time() - t0, 2)}
            time.sleep(cancel_poll_s)
        for t in ts: t.join(timeout=5)
        lines = ((out[0] if out else "") or "").strip().splitlines() or ["{}"]
        try: return json.loads(lines[-1])
        except Exception: return {"ok": False, "error": "launcher gave no answer"}
    finally:
        for s in (p.stdin, p.stdout, p.stderr):
            try: s and s.close()
            except Exception: pass

def run_job(key, argv, *, kind="code", net="none", mode="home", outdir=None, timeout_s=None, tenant="", username="", task="", on_wait=None, cfg=None,
            allow_hosts=None):
    cfg = cfg or settings()
    if not cfg["agentpc_enabled"]: raise ComputerError("The member computer is switched off by the owner.")
    if not available(): raise (Unsupported if not platform_supported() else ComputerError)(unavailable_reason())
    store(key)
    if cancel_requested(key): raise Cancelled("Stopped: this task was cancelled.")
    spec = job_spec(key, argv, cfg, kind=kind, mode=mode, outdir=outdir, timeout_s=timeout_s)
    px = None
    with slot(key, cfg, on_wait) as s:
        try:
            if net == "proxy":
                from .egress import Proxy
                px = Proxy(str(_rundir()), deadline_s=spec["timeout_s"] + 10, allow=allow_hosts, member=key).__enter__()
                spec["net"] = "proxy"; spec["proxy_sock"] = px.path
            res = _launch(spec, key)
        finally:
            if px:
                res_px = {"hosts": sorted(px.hosts)[:30], "blocked": px.blocked[:30], "bytes": px.bytes}
                px.__exit__(None, None, None)
            else: res_px = None
    if res_px is not None: res["egress"] = res_px
    res["queued"] = s.get("waited", False)
    flags = [f for f in ("timed_out", "oom_killed", "pids_limited", "cancelled") if res.get(f)]
    _init()
    try:
        with db.use(_owner_db()):
            db.x("INSERT INTO agentpc_jobs(ts,day,member,tenant,username,task,kind,secs,cpu_secs,mem_peak_mb,exit,flags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (time.time(), _day(), key, tenant, username, str(task)[:40], kind, float(res.get("secs") or 0), float(res.get("cpu_secs") or 0),
                  float(res.get("mem_peak_mb") or 0), int(res.get("exit") if isinstance(res.get("exit"), int) else -1), ",".join(flags)))
    except Exception: pass
    if res.get("cancelled"): raise Cancelled("Stopped: this task was cancelled.")
    return res

def janitor():
    """Clear mounts/cgroups left by a crashed launcher (the launcher's own 'janitor' mode does the privileged part)."""
    if not available(): return {"ok": False, "error": "unsupported" if not platform_supported() else "unavailable"}
    try:
        p = subprocess.run(_launcher_argv(), input=json.dumps({"janitor": True, "base": base()}),
                           capture_output=True, text=True, timeout=60, env=_launcher_env())
        return json.loads((p.stdout.strip().splitlines() or ["{}"])[-1])
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
