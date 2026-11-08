#!/usr/bin/env python3
"""Load-probe engine shared by scripts/load_test.py and scripts/load700.py (Package 43).

What it guarantees (the old probes did not):
  * Only HTTP 2xx is a success. Status 0 (connection refused / reset / timeout), 3xx (not followed), 4xx and 5xx are
    failures, and a transaction (one pass over the path list) succeeds only when EVERY step returned 2xx and no step's
    JSON body said {"ok": false}.
  * It proves the requested concurrency was actually reached. Every worker must check in at a start barrier, and the
    peak number of requests in flight at the same moment is measured. If fewer workers start than were requested
    (a hidden worker cap such as the old min(n, 200)) or the peak stays below the requested level, the run FAILS and says so.
  * It labels itself: a run against a local fixture or rules-only endpoints is LOCAL/FIXTURE load, never 700-member AI
    capacity evidence (that needs representative AI paths and an approved paid budget; see docs/RELEASE_RUNBOOK.md).

Stdlib only (threads + urllib), no outgoing calls except to the base URL you pass.

CLI:  python scripts/load_probe.py --base http://127.0.0.1:8787 --concurrency 50 --seconds 20 --paths /health,/ready [--out f.json]
Exit 0 = PASS, 1 = FAIL, 2 = could not run.
"""
import argparse, json, math, os, statistics, sys, threading, time, urllib.error, urllib.request

EVIDENCE_LABEL = ("LOCAL/FIXTURE LOAD: HTTP probe of the given endpoints only. Not 700-member AI capacity evidence "
                  "(no representative AI paths, no provider quotas, no paid budget).")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None          # a 3xx is reported as itself, never silently followed


_OPENER = urllib.request.build_opener(_NoRedirect)


def is_success(status):
    """The one success rule: 2xx only. 0 (no response), 1xx, 3xx, 4xx and 5xx are all failures."""
    return isinstance(status, int) and 200 <= status <= 299


def _body_says_failed(body):
    """A 2xx whose JSON body is {"ok": false, ...} is a failed transaction step (the app reports a handled failure)."""
    if not body or body[:1] not in (b"{",):
        return False
    try:
        d = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return False
    return isinstance(d, dict) and d.get("ok") is False


def one_request(url, timeout=15, headers=None, method="GET", data=None):
    """Returns (latency_s, status, error_or_None, failed_body_flag). status 0 means no HTTP response at all."""
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": "load-probe/2", **(headers or {})})
        with _OPENER.open(req, timeout=timeout) as r:
            body = r.read(65536)
            return time.perf_counter() - t0, r.status, None, _body_says_failed(body)
    except urllib.error.HTTPError as e:
        return time.perf_counter() - t0, e.code, f"HTTP {e.code}", False
    except Exception as e:  # refused, reset, timeout, DNS ...: no HTTP status
        return time.perf_counter() - t0, 0, f"{type(e).__name__}: {e}"[:200], False


def _pct(sorted_vals, f):
    if not sorted_vals:
        return None
    return sorted_vals[min(len(sorted_vals) - 1, max(0, int(math.ceil(f * len(sorted_vals))) - 1))]


def run_probe(base, paths, concurrency, *, seconds=None, iterations=None, total_transactions=None, timeout=15, headers=None,
              min_concurrency_ratio=1.0, max_error_rate=0.01, p95_limit_ms=None, think_s=0.0, barrier_timeout=60.0,
              _worker_limit=None):
    """Run `concurrency` workers; each repeats the `paths` sequence (one transaction) until `seconds` elapse, it has done
    `iterations` transactions, or the shared `total_transactions` budget is used up (at least one stop rule is required).

    `_worker_limit` exists only to reproduce the old hidden-cap bug in tests (it starts fewer workers than requested); a
    real run never sets it, and if it is set the run must FAIL.
    """
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    if seconds is None and iterations is None and total_transactions is None:
        raise ValueError("give seconds, iterations or total_transactions")
    paths = [p for p in paths if p]
    if not paths:
        raise ValueError("no paths")
    base = base.rstrip("/")
    n_workers = concurrency if _worker_limit is None else min(concurrency, _worker_limit)

    lock = threading.Lock()
    st = {"in_flight": 0, "peak": 0, "started": 0, "budget": total_transactions, "crashed": 0}
    lat_ms, status_counts, sample_errors = [], {}, []
    tx = {"total": 0, "ok": 0, "failed": 0}
    req_n = {"total": 0, "success_2xx": 0, "failed": 0, "body_ok_false": 0}
    deadline = {"t": None, "t0": None}

    def _go():                                   # runs once, when every started worker has checked in
        deadline["t0"] = time.perf_counter()
        if seconds is not None:
            deadline["t"] = deadline["t0"] + seconds
    barrier = threading.Barrier(n_workers, action=_go)

    def take_budget():
        with lock:
            if st["budget"] is None:
                return True
            if st["budget"] <= 0:
                return False
            st["budget"] -= 1
            return True

    def worker(i):
        try:
            with lock:
                st["started"] += 1
            try:
                barrier.wait(timeout=barrier_timeout)
            except threading.BrokenBarrierError:
                return
            done = 0
            while True:
                if iterations is not None and done >= iterations:
                    break
                if deadline["t"] is not None and time.perf_counter() >= deadline["t"]:
                    break
                if not take_budget():
                    break
                tx_ok = True
                for p in paths:
                    with lock:
                        st["in_flight"] += 1
                        if st["in_flight"] > st["peak"]:
                            st["peak"] = st["in_flight"]
                    try:
                        el, code, err, body_failed = one_request(base + p, timeout=timeout, headers=headers)
                    finally:
                        with lock:
                            st["in_flight"] -= 1
                    ok = is_success(code) and not body_failed
                    with lock:
                        lat_ms.append(el * 1000.0)
                        status_counts[code] = status_counts.get(code, 0) + 1
                        req_n["total"] += 1
                        if is_success(code):
                            req_n["success_2xx"] += 1
                        if body_failed:
                            req_n["body_ok_false"] += 1
                        if not ok:
                            req_n["failed"] += 1
                            if len(sample_errors) < 10:
                                sample_errors.append({"path": p, "status": code, "error": err or ("body ok=false" if body_failed else None)})
                    tx_ok = tx_ok and ok
                with lock:
                    tx["total"] += 1
                    tx["ok" if tx_ok else "failed"] += 1
                done += 1
                if think_s:
                    time.sleep(think_s)
        except Exception:
            with lock:
                st["crashed"] += 1

    threads = []
    for i in range(n_workers):
        t = threading.Thread(target=worker, args=(i,), daemon=True)
        try:
            t.start()
        except RuntimeError:              # the OS refused another thread: that is a cap too, and it fails the run
            break
        threads.append(t)
    if len(threads) < n_workers:
        barrier.abort()
    for t in threads:
        t.join()
    elapsed = (time.perf_counter() - deadline["t0"]) if deadline["t0"] else 0.0

    lat_ms.sort()
    needed = max(1, int(math.ceil(concurrency * min_concurrency_ratio)))
    reasons = []
    hidden_cap = st["started"] < concurrency
    if hidden_cap:
        reasons.append(f"hidden worker cap: only {st['started']} of {concurrency} requested workers started")
    if st["peak"] < needed:
        reasons.append(f"concurrency not reached: peak {st['peak']} in flight < required {needed} (requested {concurrency})")
    if tx["total"] == 0:
        reasons.append("no transactions completed")
    err_rate = (tx["failed"] / tx["total"]) if tx["total"] else 1.0
    if tx["total"] and err_rate > max_error_rate:
        reasons.append(f"failed transactions {tx['failed']}/{tx['total']} = {err_rate:.2%} > allowed {max_error_rate:.2%}")
    p95 = _pct(lat_ms, 0.95)
    if p95_limit_ms is not None and p95 is not None and p95 > p95_limit_ms:
        reasons.append(f"p95 {p95:.0f} ms > limit {p95_limit_ms} ms")
    if st["crashed"]:
        reasons.append(f"{st['crashed']} worker(s) crashed")
    return {
        "evidence": EVIDENCE_LABEL,
        "base": base, "paths": paths,
        "requested_concurrency": concurrency,
        "workers_started": st["started"],
        "achieved_concurrency": st["peak"],
        "required_concurrency": needed,
        "concurrency_reached": (not hidden_cap) and st["peak"] >= needed,
        "hidden_cap_detected": hidden_cap,
        "requests": dict(req_n),
        "status_counts": {str(k): v for k, v in sorted(status_counts.items())},
        "transactions": dict(tx),
        "error_rate": round(err_rate, 4),
        "max_error_rate": max_error_rate,
        "elapsed_s": round(elapsed, 2),
        "rps": round(req_n["total"] / elapsed, 1) if elapsed > 0 else None,
        "p50_ms": round(_pct(lat_ms, 0.5)) if lat_ms else None,
        "p95_ms": round(p95) if p95 is not None else None,
        "max_ms": round(lat_ms[-1]) if lat_ms else None,
        "sample_errors": sample_errors,
        "pass": not reasons,
        "fail_reasons": reasons,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default=os.environ.get("OPERATOR_BASE", "http://127.0.0.1:8787"))
    ap.add_argument("--paths", default="/health")
    ap.add_argument("--concurrency", type=int, default=50)
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--iterations", type=int, default=None)
    ap.add_argument("--total", type=int, default=None, help="shared transaction budget across workers")
    ap.add_argument("--min-concurrency-ratio", type=float, default=1.0)
    ap.add_argument("--max-error-rate", type=float, default=0.01)
    ap.add_argument("--p95-limit-ms", type=float, default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.seconds is None and a.iterations is None and a.total is None:
        a.seconds = 20
    try:
        res = run_probe(a.base, a.paths.split(","), a.concurrency, seconds=a.seconds, iterations=a.iterations, total_transactions=a.total,
                        min_concurrency_ratio=a.min_concurrency_ratio, max_error_rate=a.max_error_rate, p95_limit_ms=a.p95_limit_ms)
    except ValueError as e:
        print(f"load_probe: {e}", file=sys.stderr)
        return 2
    out = json.dumps(res, indent=1)
    print(out)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)
    print("PASS" if res["pass"] else "FAIL: " + "; ".join(res["fail_reasons"]))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
