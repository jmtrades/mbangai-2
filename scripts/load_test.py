"""Load test against the running app (default http://127.0.0.1:8850). Signs in as the DEMO owner, then hammers
/health, /api/dashboard (2,000-student risk scoring) and /api/search (hybrid retrieval, no LLM). Writes docs/load_test_latest.json.

Package 43 repair (built on scripts/load_probe.py): only HTTP 2xx is a success (status 0 / 3xx / 4xx / 5xx are failures, so a
failed demo sign-in now FAILS the run instead of producing a page of fast 401s); the requested concurrency is proven by a
start barrier plus the measured peak in flight (the old httpx client had a hidden 100-connection pool cap); every phase and the
whole run carry pass/fail_reasons. The result is LOCAL/FIXTURE load, never 700-member AI capacity evidence."""
import json, os, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import load_probe  # noqa: E402

BASE = os.environ.get("OPERATOR_URL", "http://127.0.0.1:8850")
OUT = os.environ.get("OPERATOR_LOAD_OUT", os.path.join("docs", "load_test_latest.json"))
QS = ["thunder dome rules", "how to fix no-shows", "opt-in rate webinar", "speed to lead setter", "hammer them impressions per lead", "cold video pitch subject line"]


def demo_cookie(base):
    """DEMO owner session cookie, or raise: a run without a session would only measure 401s."""
    req = urllib.request.Request(base.rstrip("/") + "/api/auth/demo", data=json.dumps({"role": "owner"}).encode(), method="POST",
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        if not load_probe.is_success(r.status): raise RuntimeError(f"demo sign-in returned {r.status}")
        cookies = [h.split(";", 1)[0] for k, h in r.headers.items() if k.lower() == "set-cookie"]
    if not cookies: raise RuntimeError("demo sign-in set no cookie")
    return "; ".join(cookies)


def main():
    try:
        hdr = {"cookie": demo_cookie(BASE)}
    except Exception as e:
        out = {"ts": time.time(), "base": BASE, "pass": False, "fail_reasons": [f"demo sign-in failed: {type(e).__name__}: {e}"[:300]],
               "evidence": load_probe.EVIDENCE_LABEL}
        print(json.dumps(out, indent=1)); return 1
    phases = {
        "health": (["/health"], 100, 2000),
        "dashboard": (["/api/dashboard"], 10, 100),
        "search": ([f"/api/search?q={urllib.parse.quote(q)}" for q in QS], 20, 50),   # 50 tx x 6 queries = 300 requests
    }
    out = {"ts": time.time(), "base": BASE, "evidence": load_probe.EVIDENCE_LABEL}
    for name, (paths, conc, total) in phases.items():
        r = load_probe.run_probe(BASE, paths, conc, total_transactions=total, headers=hdr, timeout=60, min_concurrency_ratio=0.9)
        out[name] = {k: r[k] for k in ("requested_concurrency", "workers_started", "achieved_concurrency", "concurrency_reached", "hidden_cap_detected",
                                       "requests", "status_counts", "transactions", "error_rate", "rps", "p50_ms", "p95_ms", "max_ms", "pass", "fail_reasons")}
        out[name]["n"] = r["requests"]["total"]; out[name]["errors"] = r["requests"]["failed"]
    out["pass"] = all(out[n]["pass"] for n in phases)
    out["fail_reasons"] = [f"{n}: {x}" for n in phases for x in out[n]["fail_reasons"]]
    print(json.dumps(out, indent=1))
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f: json.dump(out, f, indent=1)
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
