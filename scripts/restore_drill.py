#!/usr/bin/env python3
"""Restore drill (domains-v1, docs/DATA_LAYER.md): prove the newest (or given) backup actually restores.
  1. unpack the archive into a fresh scratch dir (never the live data dir)
  2. every SQLite DB: PRAGMA integrity_check == ok and sha256 == the archive MANIFEST
  3. course transcripts + SOPs copies present and counts match the manifest
  4. boot the app against the scratch dir (separate process, OPERATOR_DATA_DIR=scratch, LLM disabled) and read through it:
     /api/health, the owner DB's users/leads counts, every PUBLISHED funnel's first page (/s/<slug>/... answers 200), every
     registered domain (/d/<domain>/). Drafts, unpublished and archived funnels are checked the other way round: an anonymous
     visitor must get 404 for them ("drafts stay private"), so an unpublished draft in the backup never fails "funnels serve".
  5. write a JSON report next to the archive (restore_drill_<ts>.json) and delete the scratch dir.  Exit 1 on any failure.
Usage: scripts/restore_drill.py [archive.tgz] [--keep] [--no-boot]
  --no-boot: skip step 4 (no second app process; for a small host such as Render, where the in-app upkeep runs it). The report
  says mode "archive" instead of "full", so an archive-only drill is never presented as a booted one."""
import glob, hashlib, json, os, re, sqlite3, subprocess, sys, tarfile, tempfile, time, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BK = os.environ.get("OPERATOR_BACKUP_DIR", os.path.join(ROOT, "backups"))

class _NoBoot(Exception): pass

# Audit 596 item 32: the drill used to ask for EVERY restored funnel anonymously and expect 200. An unpublished draft answers 404 to
# an anonymous visitor on purpose (operator_ai/sites.py draft_gate), so one draft in the backup failed "funnels serve". Published
# funnels are now the only ones expected to serve; everything else must stay private, and that is its own check.
_PAGE_OK = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")

def site_states(data_dir):
    """(published, private) for the funnels under <data_dir>/sites, read from each site.json the same way the app's draft gate does:
    published and not archived -> public; a draft, an unpublished or an archived funnel -> private. `published` is a list of slugs,
    `private` a list of [slug, first page or None]."""
    published, private = [], []
    for f in sorted(glob.glob(os.path.join(str(data_dir), "sites", "*", "site.json"))):
        slug = os.path.basename(os.path.dirname(f))
        try:
            with open(f, encoding="utf-8") as fh: m = json.load(fh)
        except (OSError, ValueError): m = {}
        if not isinstance(m, dict): m = {}
        if m.get("published") and not m.get("archived"): published.append(slug); continue
        pages = m.get("pages") if isinstance(m.get("pages"), list) else []
        page = pages[0] if pages and isinstance(pages[0], str) and _PAGE_OK.match(pages[0]) else None
        private.append([slug, page])
    return published, private

def probe_sites(c, published, private):
    """Anonymous reads through the booted app (`c` is a test client with no session; redirects are not followed).
    sites / sites_page: each published funnel's short link and the page it points at. drafts: every status an anonymous visitor
    gets for a private funnel's short link and first page."""
    out = {"sites": {}, "sites_page": {}, "drafts": {}}
    for s in published:
        r = c.get(f"/s/{s}", follow_redirects=False)
        out["sites"][s] = r.status_code
        out["sites_page"][s] = c.get(r.headers.get("location", f"/s/{s}/x"), follow_redirects=False).status_code
    for s, page in private:
        out["drafts"][s] = [c.get(u, follow_redirects=False).status_code for u in [f"/s/{s}"] + ([f"/s/{s}/{page}"] if page else [])]
    return out

def funnel_checks(o):
    """[(check name, passed, detail)] for the probe's answers: published funnels serve (200), private ones stay private (404)."""
    serve = all(v in (200, 307) for v in o["sites"].values()) and all(v == 200 for v in o["sites_page"].values())
    leaked = {s: v for s, v in (o.get("drafts") or {}).items() if any(x != 404 for x in v)}
    return [("funnels serve", serve, o["sites_page"]),
            ("drafts stay private", not leaked, leaked or f"{len(o.get('drafts') or {})} private funnel(s), all 404 to an anonymous visitor")]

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
        sites, drafts = site_states(scratch)   # published funnels (must serve) / drafts, unpublished and archived ones (must stay private)
        doms = []
        rp = os.path.join(scratch, "domains", "registry.db")
        if os.path.exists(rp):
            doms = [r[0] for r in sqlite3.connect(rp).execute("SELECT domain FROM domain_registry WHERE status='registered' AND slug IS NOT NULL")]
        # 4. boot the app on the restored data, in its own process (so the drill can't touch the running app's state)
        if not boot: raise _NoBoot()
        probe = r'''
import os, sys, json, importlib.util
_sp = importlib.util.spec_from_file_location("restore_drill", sys.argv[4]); RD = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(RD)
from fastapi.testclient import TestClient
from operator_ai import app as A
c = TestClient(A.app, follow_redirects=False); out = {}
out["health"] = c.get("/api/health").status_code
out.update(RD.probe_sites(c, json.loads(sys.argv[1]), json.loads(sys.argv[3])))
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
        env.pop("OPERATOR_DRAFT_PREVIEW_OPEN", None)   # the test-suite switch that opens drafts to everyone must never hide a leaked draft here
        py = os.path.join(ROOT, ".venv", "bin", "python"); py = py if os.path.exists(py) else sys.executable
        p = subprocess.run([py, "-c", probe, json.dumps(sites[:20]), json.dumps(doms[:20]), json.dumps(drafts[:20]), os.path.abspath(__file__)],
                           cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        line = next((l for l in p.stdout.splitlines() if l.startswith("DRILL")), None)
        if ok("app boots on restored data", line, (p.stderr or "")[-300:]):
            o = json.loads(line[5:]); rep["app"] = o
            ok("health 200", o["health"] == 200, o["health"])
            for name, cond, detail in funnel_checks(o): ok(name, cond, detail)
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
