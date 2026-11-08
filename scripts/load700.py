#!/usr/bin/env python3
"""scale1: 700-member concurrent readiness probe (read-only endpoints). No real AI calls. Package 43 repair: built on
scripts/load_probe.py, so

  * only HTTP 2xx counts as success: status 0 (no response), 3xx, 4xx and 5xx all count as failures (the old probe
    only counted 5xx, so a server answering 401/404 or refusing connections PASSED);
  * all --n workers really run (the old probe silently capped threads at 200 while printing "target concurrency~700");
    achieved concurrency is measured and the run FAILS when it is below the requested level;
  * the result is labelled LOCAL/FIXTURE load: it is not evidence of 700-member AI capacity (docs/RELEASE_RUNBOOK.md).

Usage:
  PYTHONPATH=. python scripts/load700.py [--base http://127.0.0.1:8787] [--n 700] [--seconds 45] [--out qa/load700.json]

Refuses the live ports 8850/8860 unless FORCE=1. Never touches ad accounts. Never sends mail.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import load_probe  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("OPERATOR_BASE", "http://127.0.0.1:8787"))
    ap.add_argument("--n", type=int, default=700)
    ap.add_argument("--seconds", type=float, default=45)
    ap.add_argument("--paths", default="/readyz,/healthz,/api/config")
    ap.add_argument("--min-concurrency-ratio", type=float, default=0.95)
    ap.add_argument("--max-error-rate", type=float, default=0.01)
    ap.add_argument("--p95-limit-ms", type=float, default=20000)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if any(p in a.base for p in (":8850", ":8860")) and not os.environ.get("FORCE"):
        print("refusing: never load-test the live ports (set FORCE=1 for an approved run)"); return 2
    tok = os.environ.get("OPERATOR_LOAD_TOKEN")
    headers = {"Authorization": f"Bearer {tok}"} if tok else None
    paths = [p.strip() for p in a.paths.split(",") if p.strip()]
    print(f"load700: {a.n} workers requested, {a.seconds}s against {a.base} paths={paths}")
    res = load_probe.run_probe(a.base, paths, a.n, seconds=a.seconds, headers=headers, think_s=0.05,
                               min_concurrency_ratio=a.min_concurrency_ratio, max_error_rate=a.max_error_rate, p95_limit_ms=a.p95_limit_ms)
    print(f"workers_started={res['workers_started']}/{a.n} achieved_concurrency={res['achieved_concurrency']} "
          f"requests={res['requests']['total']} 2xx={res['requests']['success_2xx']} failed={res['requests']['failed']} "
          f"tx_failed={res['transactions']['failed']}/{res['transactions']['total']} p50_ms={res['p50_ms']} p95_ms={res['p95_ms']} "
          f"codes={res['status_counts']} elapsed={res['elapsed_s']}s")
    if res["sample_errors"]:
        print("sample errors:", res["sample_errors"][:5])
    print(res["evidence"])
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f: json.dump(res, f, indent=1)
    print("PASS" if res["pass"] else "FAIL: " + "; ".join(res["fail_reasons"]))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
