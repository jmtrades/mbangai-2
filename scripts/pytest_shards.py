"""Run the pytest suite as N parallel shards (no pytest-xdist on this box). Usage: run_shards.py <repo> <outdir> <N> [extra pytest args]"""
import glob, os, subprocess, sys, time
repo, out, n = sys.argv[1], sys.argv[2], int(sys.argv[3]); extra = sys.argv[4:]
os.makedirs(out, exist_ok=True)
files = sorted(glob.glob(os.path.join(repo, "tests", "test_*.py")))
# biggest files first, round-robin by size so shards finish at similar times
files.sort(key=lambda p: -os.path.getsize(p))
shards = [[] for _ in range(n)]
for i, f in enumerate(files): shards[i % n].append(os.path.relpath(f, repo))
env = dict(os.environ, PYTHONUTF8="1", OPERATOR_KS_NO_FLAGS="1",
           OPERATOR_KNOWLEDGE_STORE=os.path.join(repo, "data", "knowledge_store"))
py = os.path.join(repo, ".venv", "Scripts", "python.exe")
procs = []; t0 = time.time()
for i, s in enumerate(shards):
    log = open(os.path.join(out, f"shard{i}.txt"), "w", encoding="utf-8")
    log.write("FILES: " + " ".join(s) + "\n"); log.flush()
    procs.append((i, subprocess.Popen([py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfEs", "--durations=15", *extra, *s],
                                      cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT), log))
for i, p, log in procs:
    rc = p.wait(); log.write(f"\nEXIT {rc} after {time.time() - t0:.0f}s\n"); log.close()
    print(f"shard{i} exit {rc} at {time.time() - t0:.0f}s", flush=True)
print("ALL DONE", f"{time.time() - t0:.0f}s")
