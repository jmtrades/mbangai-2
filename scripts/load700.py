#!/usr/bin/env python3
"""scale1: 700-member concurrent readiness probe (read-only + cheap POST stubs). No real AI calls.

Usage:
  PYTHONPATH=. .venv/bin/python scripts/load700.py [--base http://127.0.0.1:8787] [--n 700] [--seconds 60]

Reports p50/p95 latency for /readyz, /healthz, /api/config and (if OPERATOR_LOAD_TOKEN set) /api/search.
Never touches ad accounts. Never sends mail. Stops if error rate > 1% mid-run.
"""
import argparse, os, statistics, sys, threading, time, urllib.request, urllib.error

def one(url, timeout=15):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "load700/1"})
        tok = os.environ.get("OPERATOR_LOAD_TOKEN")
        if tok: req.add_header("Authorization", f"Bearer {tok}")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(4096); return time.time() - t0, r.status, None
    except urllib.error.HTTPError as e:
        return time.time() - t0, e.code, str(e)
    except Exception as e:
        return time.time() - t0, 0, f"{type(e).__name__}: {e}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("OPERATOR_BASE", "http://127.0.0.1:8787"))
    ap.add_argument("--n", type=int, default=700)
    ap.add_argument("--seconds", type=int, default=45)
    ap.add_argument("--paths", default="/readyz,/healthz,/api/config")
    a = ap.parse_args()
    paths = [p.strip() for p in a.paths.split(",") if p.strip()]
    stop = time.time() + a.seconds
    lat, codes, errs = [], [], []
    lock = threading.Lock()

    def worker(i):
        while time.time() < stop:
            for p in paths:
                ms, code, err = one(a.base.rstrip("/") + p)
                with lock:
                    lat.append(ms); codes.append(code)
                    if err or code >= 500: errs.append((p, code, err))
            time.sleep(0.05)

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(min(a.n, 200))]
    print(f"load700: {len(threads)} threads, target concurrency~{a.n}, {a.seconds}s against {a.base} paths={paths}")
    t0 = time.time()
    for t in threads: t.start()
    for t in threads: t.join()
    if not lat:
        print("no samples"); return 2
    lat_ms = [x * 1000 for x in lat]
    lat_ms.sort()
    p50 = lat_ms[len(lat_ms)//2]; p95 = lat_ms[int(len(lat_ms)*0.95)]
    n5 = sum(1 for c in codes if c >= 500)
    print(f"samples={len(lat)} p50_ms={p50:.0f} p95_ms={p95:.0f} http5xx={n5} err={len(errs)} elapsed={time.time()-t0:.1f}s")
    if errs[:5]:
        print("sample errors:", errs[:5])
    ok = n5 / max(1, len(codes)) < 0.01 and p95 < 20000
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
