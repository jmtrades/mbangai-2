#!/usr/bin/python3 -I
"""MBang AI Computer: root launcher for ONE sandboxed job (installed root-owned to /opt/mbang-agentpc/apc_run.py, run via sudo -n).

Reads a JSON spec on stdin, prints ONE JSON result line on stdout. Layers, outermost first:
  1. cgroup v2: /sys/fs/cgroup/mbang-agentpc (global ceiling for ALL agent jobs) / job-<id> (cpu.max, memory.max, swap 0, pids.max);
     timeout or runaway -> cgroup.kill (every process in the job dies, including daemonised ones).
  2. A private tmpfs of disk_mb as the member's home: a HARD disk quota (writes past it fail with ENOSPC), its pages are charged to
     the job's memory cgroup. The member's saved files are copied in before and copied back after (regular files and folders only:
     symlinks, devices, fifos and sockets are dropped, so nothing in the store can ever point outside it).
  3. setuid to the unprivileged system user `mbagent` (no sudo, no groups, no login), no_new_privs, rlimits (fsize, core 0, nofile).
  4. bubblewrap: new user/pid/net/ipc/uts/cgroup namespaces, nested user namespaces disabled, all capabilities dropped, clean env,
     read-only /usr + the sandbox's own Python, private /tmp, and NOTHING else from the host: no /workspace, /home, /var/lib, /proc of
     the host, /run, docker/tailscale sockets, app data or env secrets. Network: none at all ('none'), or ('proxy') a single unix
     socket to the app's guarded egress proxy (public sites on 80/443 only), bridged to 127.0.0.1:3128 inside the sandbox.
"""
import json, os, re, resource, shutil, signal, stat, subprocess, sys, threading, time, pwd

BASES = ("/var/lib/mbang-agentpc", "/var/lib/mbang-agentpc-stage")
CG = "/sys/fs/cgroup/mbang-agentpc"
OPT = "/opt/mbang-agentpc"
USER = "mbagent"
GLOBAL = {"memory.max": str(3 * 1024 ** 3), "pids.max": "1024", "cpu.max": "400000 100000"}   # all agent jobs together: 3 GB, 1024 pids, 4 cores
OUT_CAP = 200_000

def die(msg, code=2):
    print(json.dumps({"ok": False, "error": msg})); sys.exit(code)

def wr(p, v):
    with open(p, "w") as f: f.write(v)

def rd(p):
    try:
        with open(p) as f: return f.read()
    except OSError: return ""

def setup_cgroup(job, cpu, mem_mb, pids):
    if not os.path.isdir(CG):
        os.mkdir(CG)
    try: wr(f"{CG}/cgroup.subtree_control", "+cpu +memory +pids")
    except OSError: pass
    for k, v in GLOBAL.items():
        try:
            if rd(f"{CG}/{k}").strip() != v: wr(f"{CG}/{k}", v)
        except OSError: pass
    d = f"{CG}/job-{job}"; os.mkdir(d)
    wr(f"{d}/memory.max", str(int(mem_mb) * 1024 * 1024))
    try: wr(f"{d}/memory.swap.max", "0")
    except OSError: pass
    wr(f"{d}/pids.max", str(int(pids)))
    wr(f"{d}/cpu.max", f"{int(float(cpu) * 100000)} 100000")
    return d

def kill_cgroup(d):
    try: wr(f"{d}/cgroup.kill", "1")
    except OSError: pass
    for _ in range(50):
        if not rd(f"{d}/cgroup.procs").strip(): break
        time.sleep(0.1)

def copy_tree(src, dst, uid, gid, cap_bytes, follow_ok=False):
    """Regular files + dirs only, never follows symlinks. Returns (files, bytes, skipped)."""
    n = total = skipped = 0
    for root, dirs, files in os.walk(src, followlinks=False):
        rel = os.path.relpath(root, src)
        tdir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(tdir, exist_ok=True); os.chown(tdir, uid, gid); os.chmod(tdir, 0o700)
        for dn in list(dirs):
            if os.path.islink(os.path.join(root, dn)): dirs.remove(dn); skipped += 1
        for fn in files:
            sp = os.path.join(root, fn)
            try: st = os.lstat(sp)
            except OSError: skipped += 1; continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1 and not follow_ok: skipped += 1; continue
            if total + st.st_size > cap_bytes: skipped += 1; continue
            fd = os.open(sp, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                tp = os.path.join(tdir, fn)
                out = os.open(tp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                try:
                    while True:
                        b = os.read(fd, 1 << 20)
                        if not b: break
                        os.write(out, b)
                finally: os.close(out)
                os.chown(tp, uid, gid); total += st.st_size; n += 1
            finally: os.close(fd)
    return n, total, skipped

def janitor(base):
    """Remove job mounts and cgroups older than 20 minutes (a crashed launcher). Running jobs are never touched."""
    now = time.time(); cleared = []
    mroot = os.path.join(base, "mnt")
    for d in (os.listdir(mroot) if os.path.isdir(mroot) else []):
        p = os.path.join(mroot, d)
        if re.fullmatch(r"job-[a-f0-9]{8,40}", d) and now - os.lstat(p).st_mtime > 1200:
            cg = f"{CG}/{d}"
            if os.path.isdir(cg): kill_cgroup(cg)
            subprocess.run(["umount", "-l", p]); 
            try: os.rmdir(p)
            except OSError: pass
            cleared.append(d)
    for d in (os.listdir(CG) if os.path.isdir(CG) else []):
        cg = f"{CG}/{d}"
        if re.fullmatch(r"job-[a-f0-9]{8,40}", d) and os.path.isdir(cg) and now - os.stat(cg).st_mtime > 1200 and not os.path.isdir(os.path.join(mroot, d)):
            kill_cgroup(cg)
            try: os.rmdir(cg); cleared.append(d)
            except OSError: pass
    print(json.dumps({"ok": True, "cleared": cleared}))

def main():
    if os.geteuid() != 0: die("launcher must run as root")
    try: spec = json.loads(sys.stdin.read(200_000))
    except Exception: die("bad spec")
    base = spec.get("base")
    if base not in BASES: die("base not allowed")
    if spec.get("janitor"): return janitor(base)
    member = str(spec.get("member") or "")
    if not re.fullmatch(r"[a-f0-9]{16,64}", member): die("bad member key")
    job = str(spec.get("job") or "")
    if not re.fullmatch(r"[a-f0-9]{8,40}", job): die("bad job id")
    argv = spec.get("argv")
    if not (isinstance(argv, list) and argv and all(isinstance(a, str) and "\x00" not in a for a in argv)) or len(argv) > 64: die("bad argv")
    cpu = min(max(float(spec.get("cpu", 1)), 0.1), 2.0)
    mem = min(max(int(spec.get("mem_mb", 768)), 128), 2048)
    pids = min(max(int(spec.get("pids", 128)), 16), 512)
    disk = min(max(int(spec.get("disk_mb", 200)), 16), 2048)
    tmo = min(max(int(spec.get("timeout_s", 120)), 1), 900)
    net = spec.get("net", "none")
    mode = spec.get("mode", "home")   # home: member files rw + persisted | fresh: empty home, out/ merged into store/<outdir>
    persist = bool(spec.get("persist", True))
    store = os.path.join(base, "members", member, "files")
    os.makedirs(store, exist_ok=True)
    sst = os.lstat(os.path.join(base, "members"))
    if os.path.islink(store) or os.path.islink(os.path.join(base, "members", member)): die("store is a symlink")
    owner_uid, owner_gid = sst.st_uid, sst.st_gid
    for p in (os.path.join(base, "members", member), store):
        os.chown(p, owner_uid, owner_gid); os.chmod(p, 0o700)
    pw = pwd.getpwnam(USER); auid, agid = pw.pw_uid, pw.pw_gid
    mnt = os.path.join(base, "mnt", "job-" + job)
    os.makedirs(os.path.join(base, "mnt"), mode=0o711, exist_ok=True); os.chmod(os.path.join(base, "mnt"), 0o711)
    os.mkdir(mnt, 0o700)
    subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={disk}m,nr_inodes=20000,mode=0700,uid={auid},gid={agid},nosuid,nodev", "tmpfs", mnt], check=True)
    cg = None; res = {"ok": True, "job": job}
    try:
        if mode == "home": copy_tree(store, mnt, auid, agid, disk * 1024 * 1024)
        else: os.makedirs(os.path.join(mnt, "out"), exist_ok=True); os.chown(os.path.join(mnt, "out"), auid, agid)
        sock = spec.get("proxy_sock")
        if net == "proxy":
            if not (isinstance(sock, str) and re.fullmatch(re.escape(base) + r"/run/px-[a-f0-9]{8,40}\.sock", sock) and stat.S_ISSOCK(os.lstat(sock).st_mode)): die("bad proxy socket")
        bw = ["/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
              "--hostname", "mbang-computer", "--uid", "1000", "--gid", "1000",
              "--ro-bind", "/usr", "/usr", "--tmpfs", "/usr/local", "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin", "--symlink", "usr/lib", "/lib",
              "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev", "--size", str(64 * 1024 * 1024), "--tmpfs", "/tmp",
              "--dir", "/etc", "--ro-bind", f"{OPT}/etc/passwd", "/etc/passwd", "--ro-bind", f"{OPT}/etc/group", "/etc/group",
              "--ro-bind", f"{OPT}/etc/hosts", "/etc/hosts", "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
              "--ro-bind-try", "/etc/ssl", "/etc/ssl", "--ro-bind-try", "/etc/ca-certificates", "/etc/ca-certificates",
              "--ro-bind-try", "/etc/fonts", "/etc/fonts", "--ro-bind-try", "/etc/alternatives", "/etc/alternatives",
              "--ro-bind-try", "/etc/localtime", "/etc/localtime", "--ro-bind-try", "/etc/mime.types", "/etc/mime.types",
              "--ro-bind", f"{OPT}/venv", "/opt/venv", "--ro-bind", f"{OPT}/lib", "/opt/apc",
              "--ro-bind-try", "/opt/google/chrome", "/opt/google/chrome",
              "--bind", mnt, "/home/agent", "--chdir", "/home/agent",
              "--setenv", "HOME", "/home/agent" if mode == "home" else "/tmp", "--setenv", "PATH", "/opt/venv/bin:/usr/bin:/bin",
              "--setenv", "LANG", "C.UTF-8", "--setenv", "MPLBACKEND", "Agg", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
              "--setenv", "USER", "agent", "--setenv", "TERM", "dumb"]
        if net == "proxy": bw += ["--dir", "/run/apc", "--bind", sock, "/run/apc/proxy.sock", "--setenv", "APC_PROXY", "1"]
        bw += ["--"] + argv
        cg = setup_cgroup(job, cpu, mem, pids)
        r_fd, w_fd = os.pipe()
        def pre():
            os.close(r_fd)
            wr(f"{cg}/cgroup.procs", str(os.getpid()))
            resource.setrlimit(resource.RLIMIT_FSIZE, (disk * 1024 * 1024, disk * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512))
            os.setgroups([]); os.setgid(agid); os.setuid(auid)
            import ctypes; ctypes.CDLL(None).prctl(38, 1, 0, 0, 0)   # PR_SET_NO_NEW_PRIVS
        t0 = time.time()
        p = subprocess.Popen(bw, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=pre, close_fds=True, pass_fds=(), cwd="/")
        os.close(w_fd); os.close(r_fd)
        bufs = {"out": b"", "err": b""}
        def pump(f, k):
            while True:
                b = f.read(65536)
                if not b: break
                if len(bufs[k]) < OUT_CAP: bufs[k] += b[:OUT_CAP - len(bufs[k])]
        th = [threading.Thread(target=pump, args=(p.stdout, "out"), daemon=True), threading.Thread(target=pump, args=(p.stderr, "err"), daemon=True)]
        for t in th: t.start()
        timed_out = False
        try: p.wait(timeout=tmo)
        except subprocess.TimeoutExpired:
            timed_out = True; kill_cgroup(cg)
            try: p.wait(timeout=10)
            except subprocess.TimeoutExpired: p.kill()
        kill_cgroup(cg)
        for t in th: t.join(timeout=3)
        ev = dict(l.split() for l in rd(f"{cg}/memory.events").splitlines() if l.strip())
        cs = dict(l.split() for l in rd(f"{cg}/cpu.stat").splitlines() if l.strip())
        pev = dict(l.split() for l in rd(f"{cg}/pids.events").splitlines() if l.strip())
        res.update({"exit": p.returncode, "timed_out": timed_out, "secs": round(time.time() - t0, 2),
                    "stdout": bufs["out"].decode("utf-8", "replace"), "stderr": bufs["err"].decode("utf-8", "replace"),
                    "oom_killed": int(ev.get("oom_kill", 0)) > 0, "mem_peak_mb": round(int(rd(f"{cg}/memory.peak").strip() or 0) / 1048576, 1),
                    "cpu_secs": round(int(cs.get("usage_usec", 0)) / 1e6, 2), "pids_limited": int(pev.get("max", 0)) > 0})
        if mode == "home" and persist:
            tmp = store + ".new"; shutil.rmtree(tmp, ignore_errors=True); os.mkdir(tmp, 0o700); os.chown(tmp, owner_uid, owner_gid)
            n, total, skipped = copy_tree(mnt, tmp, owner_uid, owner_gid, disk * 1024 * 1024)
            old = store + ".old"; shutil.rmtree(old, ignore_errors=True)
            os.rename(store, old); os.rename(tmp, store); shutil.rmtree(old, ignore_errors=True)
            res["saved"] = {"files": n, "bytes": total, "skipped": skipped}
        elif mode == "fresh":
            outdir = str(spec.get("outdir") or "browser")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", outdir): outdir = "browser"
            dst = os.path.join(store, outdir); os.makedirs(dst, exist_ok=True); os.chown(dst, owner_uid, owner_gid)
            used = sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(store) for f in fs)
            n, total, skipped = copy_tree(os.path.join(mnt, "out"), dst, owner_uid, owner_gid, max(0, disk * 1024 * 1024 - used))
            res["saved"] = {"files": n, "bytes": total, "skipped": skipped}
    finally:
        if cg:
            kill_cgroup(cg)
            for _ in range(30):
                try: os.rmdir(cg); break
                except OSError: time.sleep(0.1)
        subprocess.run(["umount", "-l", mnt]); 
        try: os.rmdir(mnt)
        except OSError: pass
    print(json.dumps(res))

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(3))
    main()
