"""Run every tests/test_*.py file in its OWN pytest process (N in parallel) and aggregate totals.

Why: this suite has cross-file state couplings (module globals, shared demo DB path) that make results depend on which
files share a process; e.g. tests/test_fix6.py followed by tests/test_studio.py fails 7 tests at the base commit 0bda87a0
too. Per-file isolation gives an order-independent count; the sharded run (scripts/pytest_shards.py) is reported alongside.
Usage: python scripts/pytest_per_file.py <repo> <outdir> <N> [extra pytest args]
"""
import glob, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

repo, out, n = sys.argv[1], sys.argv[2], int(sys.argv[3]); extra = sys.argv[4:]
os.makedirs(out, exist_ok=True)
files = sorted(glob.glob(os.path.join(repo, "tests", "test_*.py")), key=lambda p: -os.path.getsize(p))
env = dict(os.environ, PYTHONUTF8="1", OPERATOR_KS_NO_FLAGS="1", OPERATOR_KNOWLEDGE_STORE=os.path.join(repo, "data", "knowledge_store"))
py = os.path.join(repo, ".venv", "Scripts", "python.exe") if os.name == "nt" else os.path.join(repo, ".venv", "bin", "python")

def run(f):
    rel = os.path.relpath(f, repo); log = os.path.join(out, os.path.basename(f) + ".txt"); t0 = time.time()
    try:
        r = subprocess.run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfEs", *extra, rel], cwd=repo, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500)
        txt, rc = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        txt, rc = (e.stdout or "") + "\nTIMEOUT after 1500s", "timeout"
    open(log, "w", encoding="utf-8").write(txt)
    counts = {k: 0 for k in ("passed", "failed", "errors", "skipped", "deselected")}
    lines = [l for l in txt.splitlines() if re.match(r"^\d+ (passed|failed|skipped|errors?|deselected)", l.strip())]
    for num, k in re.findall(r"(\d+) (passed|failed|skipped|errors?|deselected)", lines[-1] if lines else ""):
        counts["errors" if k.startswith("error") else k] += int(num)
    fails = re.findall(r"^(?:FAILED|ERROR) (tests\S+)", txt, re.M)
    return {"file": rel, "rc": rc, "secs": round(time.time() - t0), "counts": counts, "fails": fails, "no_summary": not lines}

t0 = time.time()
with ThreadPoolExecutor(n) as ex: res = list(ex.map(run, files))
tot = {k: sum(r["counts"][k] for r in res) for k in ("passed", "failed", "errors", "skipped", "deselected")}
summary = {"files": len(res), "totals": tot, "wall_s": round(time.time() - t0), "no_summary_files": [r["file"] for r in res if r["no_summary"]],
           "failing": sorted(f for r in res for f in r["fails"])}
json.dump({"summary": summary, "per_file": res}, open(os.path.join(out, "summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1))
