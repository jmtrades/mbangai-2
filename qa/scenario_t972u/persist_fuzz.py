# ruff: noqa: B023
"""t972u: member data survives restarts, repeated / concurrent start-ups (schema migrations re-run) and concurrent writers from several
processes on one SQLite data dir. usage: persist_fuzz.py SEED MEMBERS RESTARTS WRITERS   (orchestrator; runs the phases as subprocesses)
Phases: seed (sign up members, write threads / projects / titles, snapshot) -> RESTARTS x verify (fresh process: start-up, sign in with the
password, every member's threads intact, no table lost rows) -> WRITERS processes start up AT ONCE and write 40 threads each concurrently ->
verify every write landed, then two more restarts + verify."""
import os, sys, json, subprocess, sqlite3, glob, time, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
EPHEMERAL = ("sessions", "oauth_states", "rate", "cache", "_rl", "login_fail", "nonce", "lock", "sqlite_", "lease", "heartbeat", "presence")

def counts(data):
    out = {}
    for f in sorted(glob.glob(os.path.join(data, "**", "*.db"), recursive=True)):
        try:
            c = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=30)
            for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                try: out[f"{os.path.relpath(f, data)}:{t}"] = c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                except sqlite3.Error: pass
            c.close()
        except sqlite3.Error as e: out[f"{f}:ERROR"] = str(e)
    return out

def child(phase, data, seed, arg):
    env = dict(os.environ, T972U_DATA=data)
    r = subprocess.run([sys.executable, __file__, "--phase", phase, data, str(seed), str(arg)], env=env, capture_output=True, text=True, timeout=1800)
    lines = [l for l in r.stdout.splitlines() if l.startswith("{")]
    if r.returncode != 0 or not lines: return {"ok": False, "rc": r.returncode, "err": (r.stderr or "")[-1500:]}
    return json.loads(lines[-1])

def phase_main(phase, data, seed, arg):
    import _env  # noqa: F401  (uses T972U_DATA)
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import buyer, csrf_guard
    c0 = TestClient(app); c0.__enter__()   # start-up: db.init + every module's migrations
    mf = os.path.join(data, "members.json")
    mem = json.load(open(mf)) if os.path.exists(mf) else []
    def wf(u): return os.path.join(data, f"writes_{u}.json")
    def login(u):
        c = TestClient(app); c.__enter__(); csrf_guard.arm_client(c)
        r = c.post("/api/auth/login", json={"username": u, "password": "t972u-password-123"})
        return c, r.status_code
    def titles(c):
        r = c.get("/api/threads"); return sorted(t["title"] for t in r.json()) if r.status_code == 200 else ["HTTP %d" % r.status_code]
    if phase == "seed":
        out = []
        for i in range(int(arg)):
            buyer._RL.clear(); u = f"t972u-p{seed}-{i}"
            c = TestClient(app); c.__enter__()
            r = c.post("/api/signup", json={"invite": buyer.new_invite("t972u", 7, "t972u"), "business": f"Persist {i} Co", "display": f"P{i}",
                                            "username": u, "password": "t972u-password-123", "accept_terms": True})
            if r.status_code != 200: print(json.dumps({"ok": False, "err": r.text[:300]}), flush=True); os._exit(0)
            csrf_guard.arm_client(c)
            for k in range(5):
                tid = c.post("/api/threads", json={"title": f"seed {i}.{k} é🙂"}).json()["id"]
                if k % 2: c.patch(f"/api/threads/{tid}", json={"title": f"renamed {i}.{k}"})
            c.post("/api/projects", json={"name": f"proj{i}"})
            out.append({"u": u, "titles": titles(c)})
        json.dump(out, open(mf, "w"))
        print(json.dumps({"ok": True, "members": len(out)}), flush=True)
    elif phase == "verify":
        bad = []
        for m in mem:
            c, code = login(m["u"])
            if code != 200: bad.append({"u": m["u"], "login": code}); continue
            got = titles(c); extra = json.load(open(wf(m["u"]))) if os.path.exists(wf(m["u"])) else []
            if sorted(m["titles"] + extra) != got:
                bad.append({"u": m["u"], "missing": sorted(set(m["titles"] + extra) - set(got))[:10], "unexpected": sorted(set(got) - set(m["titles"] + extra))[:10]})
        print(json.dumps({"ok": not bad, "checked": len(mem), "bad": bad[:20]}), flush=True)
    elif phase == "writer":
        w = int(arg); m = mem[w % len(mem)]
        c, code = login(m["u"])
        if code != 200: print(json.dumps({"ok": False, "login": code}), flush=True); os._exit(0)
        made, errs = [], []
        for k in range(40):
            t = f"w{w}.{k}"
            try:
                r = c.post("/api/threads", json={"title": t})
                if r.status_code == 200: made.append(t)
                else: errs.append(r.status_code)
            except Exception as e: errs.append(repr(e)[:200])
        prev = json.load(open(wf(m["u"]))) if os.path.exists(wf(m["u"])) else []
        json.dump(prev + made, open(wf(m["u"]), "w"))   # members >= writers, so one writer per member file
        print(json.dumps({"ok": not errs, "made": len(made), "errs": errs[:10]}), flush=True)
    os._exit(0)

if __name__ == "__main__":
    if sys.argv[1] == "--phase":
        sys.path.insert(0, HERE); phase_main(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5])
    SEED, MEMBERS, RESTARTS, WRITERS = map(int, sys.argv[1:5])
    data = tempfile.mkdtemp(prefix="opai_t972u_persist_")
    report = {"seed": SEED, "members": MEMBERS, "restarts": RESTARTS, "writers": WRITERS, "steps": [], "lost_rows": [], "fails": []}
    t0 = time.time()
    r = child("seed", data, SEED, MEMBERS); report["steps"].append(("seed", r))
    if not r.get("ok"): report["fails"].append({"step": "seed", **r})
    base = counts(data)
    def lost(prev, now, step):
        for k, v in prev.items():
            if not any(e in k.lower() for e in EPHEMERAL) and now.get(k, 0) < v:
                report["lost_rows"].append({"step": step, "table": k, "before": v, "after": now.get(k, 0)})
    def verify(step):
        global base
        r = child("verify", data, SEED, 0); report["steps"].append((step, {k: r.get(k) for k in ("ok", "checked", "bad", "err")}))
        if not r.get("ok"): report["fails"].append({"step": step, **r})
        now = counts(data); lost(base, now, step); base = {**base, **now}
    for i in range(RESTARTS): verify(f"restart{i}")
    env = dict(os.environ, T972U_DATA=data)
    procs = [subprocess.Popen([sys.executable, __file__, "--phase", "writer", data, str(SEED), str(w)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for w in range(WRITERS)]   # concurrent start-ups (migrations race) + concurrent writes
    for w, p in enumerate(procs):
        o, e = p.communicate(timeout=1800); lines = [l for l in o.splitlines() if l.startswith("{")]
        r = json.loads(lines[-1]) if lines else {"ok": False, "rc": p.returncode, "err": e[-1500:]}
        report["steps"].append((f"writer{w}", r))
        if not r.get("ok"): report["fails"].append({"step": f"writer{w}", **r})
    verify("final0"); verify("final1")
    report["tables_tracked"] = len(base); report["secs"] = round(time.time() - t0); report["n_fails"] = len(report["fails"]) + len(report["lost_rows"])
    import shutil
    out = os.environ.get("T972U_OUT", "/workspace/review/scenario-hunt-t972u")
    json.dump(report, open(os.path.join(out, f"persist_{SEED}.json"), "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in report.items() if k != "steps"})[:3000])
    shutil.rmtree(data, True)
