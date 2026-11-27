#!/usr/bin/env python3
"""Restore drill (domains-v1, docs/DATA_LAYER.md): prove the newest (or given) backup actually restores.
  1. unpack the archive into a fresh scratch dir (never the live data dir)
  2. every SQLite DB: PRAGMA integrity_check == ok and sha256 == the archive MANIFEST
  3. course transcripts + SOPs copies present and counts match the manifest
  4. boot the app against the scratch dir (separate process, OPERATOR_DATA_DIR=scratch, LLM disabled) and read through it:
     /api/health, the owner DB's users/leads counts, every funnel's first page (/s/<slug>/...), every registered domain (/d/<domain>/)
  5. write a JSON report next to the archive (restore_drill_<ts>.json) and delete the scratch dir.  Exit 1 on any failure.
Usage: scripts/restore_drill.py [archive.tgz] [--keep] [--no-boot]
  --no-boot: skip step 4 (no second app process; for a small host such as Render, where the in-app upkeep runs it). The report
  says mode "archive" instead of "full", so an archive-only drill is never presented as a booted one."""
import glob, hashlib, json, os, sqlite3, subprocess, sys, tarfile, tempfile, time, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BK = os.environ.get("OPERATOR_BACKUP_DIR", os.path.join(ROOT, "backups"))

class _NoBoot(Exception): pass

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    arc = args[0] if args else max(glob.glob(os.path.join(BK, "data_*.tgz")) or [None], key=lambda f: os.path.getmtime(f) if f else 0)
    if not arc or not os.path.exists(arc): print("no backup archive found"); return 1
    scratch = tempfile.mkdtemp(prefix="restore_drill_"); os.chmod(scratch, 0o700)
    boot = "--no-boot" not in sys.argv
    rep = {"archive": os.path.basename(arc), "started": time.time(), "scratch": scratch, "checks": [], "mode": "full" if boot else "archive"}
    def ok(name, cond, detail=""): rep["checks"].append({"check": name, "ok": bool(cond), "detail": str(detail)[:300]}); return cond
    try:
        with tarfile.open(arc) as t: t.extractall(scratch, filter="data")
        man = {}
        mp = os.path.join(scratch, "MANIFEST.json")
        ok("manifest present", os.path.exists(mp), "archives made before domains-v1 have none")
        if os.path.exists(mp): man = json.load(open(mp))
        kx = (man.get("kb_index") or {})
        if kx.get("cached"):   # warm start: the cached index sits beside the archives, not inside them
            src = os.path.join(os.path.dirname(arc), kx["cached"])
            # B17: no local `import shutil` here: it made `shutil` a local name in main(), so whenever this branch was skipped the
            # finally block raised UnboundLocalError and the drill died WITHOUT writing its report (the report then just aged).
            if ok("kb index cache present", os.path.exists(src), kx["cached"]): shutil.copy2(src, os.path.join(scratch, kx["newest"]))
        dbs = glob.glob(os.path.join(scratch, "**", "*.db"), recursive=True)
        ok("owner db present", os.path.exists(os.path.join(scratch, "operator.db")))
        for p in dbs:
            rel = os.path.relpath(p, scratch)
            r = sqlite3.connect(p).execute("PRAGMA integrity_check").fetchone()[0]
            ok(f"integrity {rel}", r == "ok", r)
            if rel in man.get("databases", {}):
                ok(f"checksum {rel}", hashlib.sha256(open(p, "rb").read()).hexdigest() == man["databases"][rel])
        for name, n in (man.get("corpus") or {}).items():
            root = os.path.join(scratch, "_corpus", name)
            got = len([x for x in glob.glob(os.path.join(root, "**", "*"), recursive=True) if os.path.isfile(x)])
            ok(f"corpus {name}", got == n and n > 0, f"{got}/{n} files")
        c = sqlite3.connect(os.path.join(scratch, "operator.db"))
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "leads") if c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone()}
        c.close(); rep["counts"] = counts
        sites = [os.path.basename(os.path.dirname(f)) for f in glob.glob(os.path.join(scratch, "sites", "*", "site.json"))]
        doms = []
        rp = os.path.join(scratch, "domains", "registry.db")
        if os.path.exists(rp):
            doms = [r[0] for r in sqlite3.connect(rp).execute("SELECT domain FROM domain_registry WHERE status='registered' AND slug IS NOT NULL")]
        # 4. boot the app on the restored data, in its own process (so the drill can't touch the running app's state)
        if not boot: raise _NoBoot()
        probe = r'''
import os, sys, json
from fastapi.testclient import TestClient
from operator_ai import app as A
c = TestClient(A.app, follow_redirects=False); out = {}
out["health"] = c.get("/api/health").status_code
out["sites"] = {s: c.get(f"/s/{s}").status_code for s in json.loads(sys.argv[1])}
out["sites_page"] = {s: c.get(c.get(f"/s/{s}").headers.get("location", f"/s/{s}/x")).status_code for s in json.loads(sys.argv[1])}
out["domains"] = {d: c.get(f"/d/{d}/", ).status_code for d in json.loads(sys.argv[2])}
from operator_ai import data_layer as L
import time as _t; from operator_ai import index as _ix, config as _cf
_s = _ix.signature(); out["kb_index_warm"] = any(p.exists() for p in [_ix.index_path(_s)] + _ix._legacy_paths(_s))
_t0 = _t.time(); out["kb_chunks"] = len(getattr(_ix.get_index(), "chunks", []) or []); out["kb_index_s"] = round(_t.time() - _t0, 1)
r = L.check(kb=False); out["data_layer_ok"] = r["ok"]; out["data_layer_problems"] = r["problems"]
print("DRILL" + json.dumps(out))
'''
        env = {**os.environ, "OPERATOR_DATA_DIR": scratch, "OPERATOR_DISABLE_LLM": "1", "OPERATOR_BACKUP_DIR": os.path.join(scratch, "_bk"),
               "OPERATOR_NO_SCHEDULER": "1", "OPERATOR_PUBLIC_URL": "https://restore-drill.invalid"}
        py = os.path.join(ROOT, ".venv", "bin", "python"); py = py if os.path.exists(py) else sys.executable
        p = subprocess.run([py, "-c", probe, json.dumps(sites[:20]), json.dumps(doms[:20])], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        line = next((l for l in p.stdout.splitlines() if l.startswith("DRILL")), None)
        if ok("app boots on restored data", line, (p.stderr or "")[-300:]):
            o = json.loads(line[5:]); rep["app"] = o
            ok("health 200", o["health"] == 200, o["health"])
            ok("funnels serve", all(v in (200, 307) for v in o["sites"].values()) and all(v == 200 for v in o["sites_page"].values()), o["sites_page"])
            ok("domains serve", all(v in (200, 307) for v in o["domains"].values()), o["domains"])
            ok("data layer check on restored data", o["data_layer_ok"], o["data_layer_problems"])
    except _NoBoot: pass
    except Exception as e:
        ok("drill ran", False, f"{type(e).__name__}: {e}")
    finally:
        rep["finished"] = time.time(); rep["ok"] = all(c["ok"] for c in rep["checks"] if c["check"] != "manifest present") and bool(rep["checks"])
        if "--keep" not in sys.argv: shutil.rmtree(scratch, ignore_errors=True); rep["scratch"] += " (deleted)"
    out = os.path.join(os.path.dirname(os.path.abspath(arc)), f"restore_drill_{time.strftime('%Y%m%d_%H%M%S')}.json")
    with open(out, "w") as f: json.dump(rep, f, indent=1)
    print(f"restore drill {'PASSED' if rep['ok'] else 'FAILED'}: {sum(c['ok'] for c in rep['checks'])}/{len(rep['checks'])} checks, report {out}")
    for c in rep["checks"]:
        if not c["ok"]: print("  FAIL", c["check"], c["detail"])
    return 0 if rep["ok"] else 1

if __name__ == "__main__": sys.exit(main())
