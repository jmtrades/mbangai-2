#!/usr/bin/python3 -I
"""MBang AI Computer: root launcher for ONE sandboxed member web app (grokparity2-v1). Installed root-owned to
/opt/mbang-agentpc/apc_serve.py and run via sudo -n, like apc_run.py (same isolation), but long-lived:

  * code comes from the published snapshot <base>/members/<m>/apps/<tok>/src (copied in, never bind-mounted);
  * bubblewrap with NO network at all (own netns, loopback only). The app listens on 127.0.0.1:$PORT inside; the in-sandbox bridge
    (/opt/apc/serve_bridge.py) exposes it as ONE unix socket <base>/run/apps/<tok>/app.sock, which is the only way in. Nothing in the
    sandbox can reach the live app, other members, the host, the internet or any secret;
  * cgroup v2 under the agent-computer ceiling: mbang-agentpc/apps (all apps together) / app-<tok> (cpu, memory, swap 0, pids);
    tmpfs home (hard disk quota); rlimits; unprivileged mbagent user; no_new_privs;
  * stops when idle (no request for idle_s: the host touches <base>/run/apps/<tok>.hit), at max_secs, when <tok>.stop appears, or when
    the app exits. On stop the app's files (e.g. its SQLite data) are copied back into the snapshot so data survives a restart.
Prints ONE JSON line when the sandbox has started (or failed), then keeps supervising; state goes to <base>/run/apps/<tok>.state."""
import json, os, re, resource, shutil, signal, stat, subprocess, sys, time, pwd

BASES = ("/var/lib/mbang-agentpc", "/var/lib/mbang-agentpc-stage")
CG = "/sys/fs/cgroup/mbang-agentpc"
APPS_CG = CG + "/apps"
APPS_LIMIT = {"memory.max": str(1536 * 1024 ** 2), "pids.max": "384", "cpu.max": "200000 100000"}   # all member apps together: 1.5 GB, 2 cores
MAX_APPS = 8
OPT = "/opt/mbang-agentpc"
USER = "mbagent"
TOK = re.compile(r"[A-Za-z0-9]{12,24}")

def wr(p, v):
    with open(p, "w") as f: f.write(v)
def rd(p):
    try:
        with open(p) as f: return f.read()
    except OSError: return ""

def out(d):
    try: print(json.dumps(d), flush=True)
    except Exception: pass

def kill_cg(d):
    try: wr(f"{d}/cgroup.kill", "1")
    except OSError: pass
    for _ in range(50):
        if not rd(f"{d}/cgroup.procs").strip(): break
        time.sleep(0.1)

def copy_tree(src, dst, uid, gid, cap):
    n = total = 0
    for root, dirs, files in os.walk(src, followlinks=False):
        rel = os.path.relpath(root, src); tdir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(tdir, exist_ok=True); os.chown(tdir, uid, gid); os.chmod(tdir, 0o700)
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d)) and d not in ("__pycache__", ".pytest_cache")]
        for fn in files:
            sp = os.path.join(root, fn)
            try: st = os.lstat(sp)
            except OSError: continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1 or total + st.st_size > cap: continue
            fd = os.open(sp, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                tp = os.path.join(tdir, fn); o = os.open(tp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                try:
                    while True:
                        b = os.read(fd, 1 << 20)
                        if not b: break
                        os.write(o, b)
                finally: os.close(o)
                os.chown(tp, uid, gid); total += st.st_size; n += 1
            finally: os.close(fd)
    return n, total

def main():
    if os.geteuid() != 0: return out({"ok": False, "error": "launcher must run as root"})
    try: spec = json.loads(sys.stdin.read(100_000))
    except Exception: return out({"ok": False, "error": "bad spec"})
    base = spec.get("base")
    if base not in BASES: return out({"ok": False, "error": "base not allowed"})
    member, tok = str(spec.get("member") or ""), str(spec.get("app") or "")
    if not re.fullmatch(r"[a-f0-9]{16,64}", member) or not TOK.fullmatch(tok): return out({"ok": False, "error": "bad member/app id"})
    argv = spec.get("argv")
    if not (isinstance(argv, list) and argv and len(argv) <= 32 and all(isinstance(a, str) and "\x00" not in a and len(a) < 400 for a in argv)):
        return out({"ok": False, "error": "bad argv"})
    cpu = min(max(float(spec.get("cpu", 0.5)), 0.1), 1.0)
    mem = min(max(int(spec.get("mem_mb", 256)), 96), 768)
    pids = min(max(int(spec.get("pids", 64)), 16), 128)
    disk = min(max(int(spec.get("disk_mb", 64)), 16), 256)
    idle = min(max(int(spec.get("idle_s", 600)), 30), 3600)
    life = min(max(int(spec.get("max_secs", 3600)), 60), 4 * 3600)
    mdir = os.path.join(base, "members", member)
    src = os.path.join(mdir, "apps", tok, "src")
    for p in (mdir, os.path.join(mdir, "apps"), os.path.join(mdir, "apps", tok), src):
        if os.path.islink(p) or not os.path.isdir(p): return out({"ok": False, "error": "no such app"})
    own = os.lstat(os.path.join(base, "members")); ouid, ogid = own.st_uid, own.st_gid
    pw = pwd.getpwnam(USER); auid, agid = pw.pw_uid, pw.pw_gid
    adir = os.path.join(base, "run", "apps"); os.makedirs(adir, exist_ok=True); os.chown(adir, ouid, ogid); os.chmod(adir, 0o711)
    rdir = os.path.join(adir, tok); statef = os.path.join(adir, tok + ".state")
    hitf, stopf = os.path.join(adir, tok + ".hit"), os.path.join(adir, tok + ".stop")
    if not os.path.isdir(CG):
        os.mkdir(CG)
    try: wr(f"{CG}/cgroup.subtree_control", "+cpu +memory +pids")
    except OSError: pass
    if not os.path.isdir(APPS_CG): os.mkdir(APPS_CG)
    for k, v in APPS_LIMIT.items():
        try:
            if rd(f"{APPS_CG}/{k}").strip() != v: wr(f"{APPS_CG}/{k}", v)
        except OSError: pass
    try: wr(f"{APPS_CG}/cgroup.subtree_control", "+cpu +memory +pids")
    except OSError: pass
    cg = f"{APPS_CG}/app-{tok}"
    if os.path.isdir(cg):
        if rd(f"{cg}/cgroup.procs").strip(): return out({"ok": False, "error": "already running"})
        try: os.rmdir(cg)
        except OSError: return out({"ok": False, "error": "already running"})
    if sum(1 for d in os.listdir(APPS_CG) if d.startswith("app-")) >= MAX_APPS: return out({"ok": False, "error": "too many apps running"})
    shutil.rmtree(rdir, ignore_errors=True); os.mkdir(rdir, 0o755); os.chown(rdir, auid, agid); os.chmod(rdir, 0o755)
    for f in (stopf,):
        try: os.unlink(f)
        except OSError: pass
    mnt = os.path.join(base, "mnt", "app-" + tok)
    os.makedirs(os.path.join(base, "mnt"), mode=0o711, exist_ok=True)
    if os.path.ismount(mnt): subprocess.run(["umount", "-l", mnt])
    os.makedirs(mnt, 0o700, exist_ok=True)
    subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={disk}m,nr_inodes=8000,mode=0700,uid={auid},gid={agid},nosuid,nodev", "tmpfs", mnt], check=True)
    st = {"ok": True, "app": tok, "started": time.time(), "pid": os.getpid(), "status": "starting"}
    p = None; reason = "exit"
    try:
        copy_tree(src, mnt, auid, agid, disk * 1024 * 1024)
        port = "8000"
        bw = ["/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
              "--hostname", "mbang-app", "--uid", "1000", "--gid", "1000",
              "--ro-bind", "/usr", "/usr", "--tmpfs", "/usr/local", "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin", "--symlink", "usr/lib", "/lib",
              "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev", "--size", str(32 * 1024 * 1024), "--tmpfs", "/tmp",
              "--dir", "/etc", "--ro-bind", f"{OPT}/etc/passwd", "/etc/passwd", "--ro-bind", f"{OPT}/etc/group", "/etc/group",
              "--ro-bind", f"{OPT}/etc/hosts", "/etc/hosts", "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
              "--ro-bind-try", "/etc/localtime", "/etc/localtime", "--ro-bind-try", "/etc/mime.types", "/etc/mime.types",
              "--ro-bind", f"{OPT}/venv", "/opt/venv", "--ro-bind", f"{OPT}/lib", "/opt/apc",
              "--bind", mnt, "/home/agent", "--bind", rdir, "/run/apc", "--chdir", "/home/agent",
              "--setenv", "HOME", "/home/agent", "--setenv", "PATH", "/opt/venv/bin:/usr/bin:/bin", "--setenv", "LANG", "C.UTF-8",
              "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "--setenv", "PYTHONUNBUFFERED", "1", "--setenv", "USER", "agent", "--setenv", "TERM", "dumb",
              "--setenv", "PORT", port, "--setenv", "HOST", "127.0.0.1", "--setenv", "APP_ROOT_PATH", f"/p/{tok}",
              "--", "/opt/venv/bin/python3", "-I", "/opt/apc/serve_bridge.py", port] + argv
        os.mkdir(cg)
        wr(f"{cg}/memory.max", str(mem * 1024 * 1024))
        try: wr(f"{cg}/memory.swap.max", "0")
        except OSError: pass
        wr(f"{cg}/pids.max", str(pids)); wr(f"{cg}/cpu.max", f"{int(cpu * 100000)} 100000")
        def pre():
            wr(f"{cg}/cgroup.procs", str(os.getpid()))
            resource.setrlimit(resource.RLIMIT_FSIZE, (disk * 1024 * 1024,) * 2); resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
            os.setsid(); os.setgroups([]); os.setgid(agid); os.setuid(auid)
            import ctypes; ctypes.CDLL(None).prctl(38, 1, 0, 0, 0)
        p = subprocess.Popen(bw, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=pre, close_fds=True, cwd="/")
        st.update(status="running"); wr(statef, json.dumps(st)); os.chmod(statef, 0o644)
        out({"ok": True, "app": tok, "pid": os.getpid()})
        try: sys.stdout.close(); os.close(1)
        except Exception: pass
        t0 = time.time()
        try: os.utime(hitf, None)
        except OSError: wr(hitf, ""); os.chown(hitf, ouid, ogid)
        while True:
            try: p.wait(timeout=3); reason = "exit"; break
            except subprocess.TimeoutExpired: pass
            now = time.time()
            if os.path.exists(stopf): reason = "stopped"; break
            try: last = os.stat(hitf).st_mtime
            except OSError: last = t0
            if now - max(last, t0) > idle: reason = "idle"; break
            if now - t0 > life: reason = "max_time"; break
        st["exit"] = p.poll()
    except Exception as e:
        st["error"] = type(e).__name__; reason = "error"
        out({"ok": False, "error": f"start failed: {type(e).__name__}"})
    finally:
        kill_cg(cg) if os.path.isdir(cg) else None
        if p:
            try: p.wait(timeout=5)
            except Exception: pass
        ev = dict(l.split() for l in rd(f"{cg}/memory.events").splitlines() if l.strip()) if os.path.isdir(cg) else {}
        st["oom_killed"] = int(ev.get("oom_kill", 0)) > 0
        try:   # keep the app's own data (SQLite etc.) for next start; logs stay readable for the member
            tmp = src + ".new"; shutil.rmtree(tmp, ignore_errors=True); os.mkdir(tmp, 0o700); os.chown(tmp, ouid, ogid)
            copy_tree(mnt, tmp, ouid, ogid, disk * 1024 * 1024)
            old = src + ".old"; shutil.rmtree(old, ignore_errors=True); os.rename(src, old); os.rename(tmp, src); shutil.rmtree(old, ignore_errors=True)
        except Exception: pass
        try:
            lg = os.path.join(rdir, "app.log")
            fd = os.open(lg, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                fs = os.fstat(fd)
                if stat.S_ISREG(fs.st_mode) and fs.st_nlink == 1:
                    os.lseek(fd, max(0, fs.st_size - 4000), 0); st["log_tail"] = os.read(fd, 4000).decode("utf-8", "replace")
            finally: os.close(fd)
        except Exception: pass
        for _ in range(30):
            try: os.rmdir(cg); break
            except FileNotFoundError: break
            except OSError: time.sleep(0.1)
        subprocess.run(["umount", "-l", mnt])
        try: os.rmdir(mnt)
        except OSError: pass
        shutil.rmtree(rdir, ignore_errors=True)
        st.update(status="stopped", reason=reason, ended=time.time())
        try: wr(statef, json.dumps(st)); os.chmod(statef, 0o644)
        except Exception: pass

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(3))
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    main()
