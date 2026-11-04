"""Host side of the member computer: who owns which sandbox, quotas, the global queue, and the launcher call.

Isolation itself lives in the root launcher (sbin/apc_run.py, installed to /opt/mbang-agentpc): bubblewrap + the unprivileged
`mbagent` user + cgroup v2 limits + a tmpfs disk quota + no network (or the guarded egress proxy for browser jobs).
Here: member key = sha256(tenant:username) so two members never share a store; a cross-process slot queue (flock files, the app
runs several workers) caps how many jobs run at once on the box; one job at a time per member; daily task/compute quotas;
every job is metered. Files are read and served from the member's store directly (owned by the app user, symlinks never exist there)."""
from __future__ import annotations
import contextlib, fcntl, hashlib, json, os, re, secrets, shutil, subprocess, threading, time
from pathlib import Path
from .. import config, db

LAUNCHER = "/opt/mbang-agentpc/apc_run.py"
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

def base() -> str:
    return os.environ.get("OPERATOR_AGENTPC_BASE") or "/var/lib/mbang-agentpc"

def available() -> bool:
    return os.path.exists(LAUNCHER) and shutil.which("sudo") is not None and os.path.isdir(os.path.join(base(), "members"))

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

def store(key) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16,64}", key): raise ComputerError("bad member key")
    p = Path(base()) / "members" / key / "files"
    p.mkdir(parents=True, exist_ok=True, mode=0o700); os.chmod(p.parent, 0o700); os.chmod(p, 0o700)
    return p

def safe_path(key, rel) -> Path:
    """A path inside the member's store; refuses .., absolute paths and symlinks anywhere on the way."""
    root = store(key).resolve()
    rel = str(rel or "").strip().lstrip("/")
    if not rel or "\x00" in rel or any(part in ("..",) for part in Path(rel).parts): raise ComputerError("bad file path")
    p = root / rel
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        if cur.is_symlink(): raise ComputerError("bad file path")
    if not str(p.resolve()).startswith(str(root) + os.sep): raise ComputerError("bad file path")
    return p

def list_files(key, limit=500):
    root = store(key); out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and not os.path.islink(os.path.join(dp, d)))
        for f in sorted(fns):
            fp = os.path.join(dp, f)
            if os.path.islink(fp) or not os.path.isfile(fp): continue
            st = os.stat(fp); out.append({"path": os.path.relpath(fp, root), "bytes": st.st_size, "mtime": int(st.st_mtime)})
            if len(out) >= limit: return out
    return out

def usage_bytes(key):
    return sum(f["bytes"] for f in list_files(key, 5000))

def wipe(key):
    root = store(key)
    for c in root.iterdir():
        if c.is_dir() and not c.is_symlink(): shutil.rmtree(c)
        else: c.unlink()
    ver = root.parent / "versions"   # agentichard E6: a wipe removes kept old versions too
    if ver.is_dir() and not ver.is_symlink(): shutil.rmtree(ver)
    pub = root.parent / "published"   # grokparity-v1: wiping the computer takes its preview links down too
    if pub.is_dir() and not pub.is_symlink(): shutil.rmtree(pub)
    try:   # grokparity2-v1: ...and stops and deletes its running apps
        from . import apps
        apps.remove_member(key)
    except Exception: pass

# ---------------- daily quotas + run log (owner DB, one table for all members: the owner sees the whole box)
_ready = set(); _rl = threading.Lock()
def _init():
    p = str(_owner_db())
    if p in _ready: return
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

# ---------------- global queue (cross-process): N slot files, a job holds one flock for its whole run; one job per member
def _rundir():
    d = Path(base()) / "run"; (d / "slots").mkdir(parents=True, exist_ok=True); return d

def running():
    n = 0
    for f in (_rundir() / "slots").glob("slot-*"):
        try:
            with open(f, "a+") as h:
                try: fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(h, fcntl.LOCK_UN)
                except BlockingIOError: n += 1
        except OSError: pass
    return n

@contextlib.contextmanager
def slot(key, cfg, on_wait=None):
    rd = _rundir(); n = int(cfg["agentpc_max_concurrent"]); deadline = time.time() + cfg["agentpc_queue_wait_s"]
    mh = open(rd / "slots" / f"member-{key}", "a+")
    try:
        while True:
            try: fcntl.flock(mh, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() > deadline: raise Busy("Your computer is still busy with another step. Try again in a minute.")
                time.sleep(0.5)
        waited = False
        while True:
            for i in range(n):
                h = open(rd / "slots" / f"slot-{i}", "a+")
                try: fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError: h.close(); continue
                try: yield {"slot": i, "waited": waited}
                finally: fcntl.flock(h, fcntl.LOCK_UN); h.close()
                return
            if time.time() > deadline: raise Busy("Every member computer on this server is busy right now. Try again in a few minutes.")
            if on_wait and not waited: on_wait()
            waited = True; time.sleep(0.7)
    finally:
        try: fcntl.flock(mh, fcntl.LOCK_UN)
        except OSError: pass
        mh.close()

@contextlib.contextmanager
def member_lock(key, wait_s=120):
    """Host-side writes into a member's store (uploads, tool writes) never overlap a job's copy-back."""
    mh = open(_rundir() / "slots" / f"member-{key}", "a+"); t = time.time() + wait_s
    try:
        while True:
            try: fcntl.flock(mh, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() > t: raise Busy("Your computer is busy; try again in a moment.")
                time.sleep(0.3)
        yield
    finally:
        try: fcntl.flock(mh, fcntl.LOCK_UN)
        except OSError: pass
        mh.close()

# ---------------- run one job
def run_job(key, argv, *, kind="code", net="none", mode="home", outdir=None, timeout_s=None, tenant="", username="", task="", on_wait=None, cfg=None):
    cfg = cfg or settings()
    if not cfg["agentpc_enabled"]: raise ComputerError("The member computer is switched off by the owner.")
    if not available(): raise ComputerError("The member computer isn't installed on this server (deploy/agentpc_install.sh).")
    store(key)
    browser = kind == "browser"
    spec = {"base": base(), "member": key, "job": secrets.token_hex(8), "argv": [str(a) for a in argv][:64],
            "cpu": cfg["agentpc_cpu"], "mem_mb": cfg["agentpc_browser_mem_mb"] if browser else cfg["agentpc_mem_mb"],
            "pids": max(cfg["agentpc_pids"], 256) if browser else cfg["agentpc_pids"], "disk_mb": cfg["agentpc_disk_mb"],
            "timeout_s": min(int(timeout_s or cfg["agentpc_step_timeout_s"]), int(cfg["agentpc_step_timeout_s"]) * (2 if browser else 1)),
            "net": "none", "mode": mode, "persist": cfg["agentpc_persist"]}
    if outdir: spec["outdir"] = outdir
    px = None
    with slot(key, cfg, on_wait) as s:
        try:
            if net == "proxy":
                from .egress import Proxy
                px = Proxy(str(_rundir()), deadline_s=spec["timeout_s"] + 10).__enter__()
                spec["net"] = "proxy"; spec["proxy_sock"] = px.path
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
            try:
                p = subprocess.run(["sudo", "-n", "/usr/bin/python3", "-I", LAUNCHER], input=json.dumps(spec), capture_output=True, text=True,
                                   timeout=spec["timeout_s"] + 60, env=env)
                line = (p.stdout.strip().splitlines() or ["{}"])[-1]
                res = json.loads(line)
            except subprocess.TimeoutExpired:
                res = {"ok": False, "error": "launcher did not answer"}
            except Exception as e:
                res = {"ok": False, "error": f"launcher error: {type(e).__name__}"}
        finally:
            if px:
                res_px = {"hosts": sorted(px.hosts)[:30], "blocked": px.blocked[:30], "bytes": px.bytes}
                px.__exit__(None, None, None)
            else: res_px = None
    if res_px is not None: res["egress"] = res_px
    res["queued"] = s.get("waited", False)
    flags = [f for f in ("timed_out", "oom_killed", "pids_limited") if res.get(f)]
    _init()
    try:
        with db.use(_owner_db()):
            db.x("INSERT INTO agentpc_jobs(ts,day,member,tenant,username,task,kind,secs,cpu_secs,mem_peak_mb,exit,flags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (time.time(), _day(), key, tenant, username, str(task)[:40], kind, float(res.get("secs") or 0), float(res.get("cpu_secs") or 0),
                  float(res.get("mem_peak_mb") or 0), int(res.get("exit") if isinstance(res.get("exit"), int) else -1), ",".join(flags)))
    except Exception: pass
    return res

def janitor():
    """Clear mounts/cgroups left by a crashed launcher (the launcher's own 'janitor' mode does the privileged part)."""
    try:
        p = subprocess.run(["sudo", "-n", "/usr/bin/python3", "-I", LAUNCHER], input=json.dumps({"janitor": True, "base": base()}),
                           capture_output=True, text=True, timeout=60, env={"PATH": "/usr/bin:/bin"})
        return json.loads((p.stdout.strip().splitlines() or ["{}"])[-1])
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
