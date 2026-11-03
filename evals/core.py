"""Generic eval runner + report. An area tier module exposes:
    scenarios(n, seed) -> list[dict]   (each has a stable "id")
    run_one(scn) -> dict               (must include "checks": {name: bool}; optional "ms", "cost_usd", "err")
    GATE: dict                         (check-group -> minimum pass rate, used by the report)
Results stream to <out>/<tier>.jsonl, one line per scenario, flushed per line; a rerun skips ids already there (resume)."""
import argparse, importlib, json, os, sys, time, threading, statistics
from concurrent.futures import ThreadPoolExecutor, as_completed

def done_ids(path):
    s = set()
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8"):
            try: s.add(json.loads(ln)["id"])
            except Exception: pass   # a torn last line from a killed run is ignored (and rerun)
    return s

def run(mod, out, n, seed=7, workers=1, limit=None, budget_usd=None, stop_after_fail=None):
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    scns = mod.scenarios(n, seed)
    have = done_ids(out)
    todo = [s for s in scns if s["id"] not in have][: (limit or 10 ** 9)]
    print(f"[{time.strftime('%H:%M:%S')}] {len(scns)} scenarios, {len(have)} done, {len(todo)} to run (workers={workers})", flush=True)
    lock = threading.Lock(); spent = [sum(json.loads(l).get("cost_usd", 0) or 0 for l in open(out)) if os.path.exists(out) else 0.0]
    stop = threading.Event(); k = [0]
    paid = bool(getattr(mod, "PAID", False))
    if paid:
        from evals import spend
        spend.require_ledger()
        print(f"shared eval ledger {spend.path()}: ${spend.total():.3f} of ${spend.cap():.2f} spent (lane {spend.lane()})", flush=True)
    def one(s):
        if stop.is_set(): return None
        if paid:
            try: spend.check()
            except spend.CapReached as e: print(f"SPEND CAP STOP: {e}", flush=True); stop.set(); return None
        t = time.time()
        try: r = mod.run_one(s)
        except Exception as e: r = {"checks": {"no_crash": False}, "err": f"{type(e).__name__}: {str(e)[:300]}"}
        r.setdefault("ms", int((time.time() - t) * 1000))
        rec = {"id": s["id"], "scn": {k2: v for k2, v in s.items() if k2 != "id"}, **r}
        with lock:
            with open(out, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            spent[0] += r.get("cost_usd", 0) or 0; k[0] += 1
            if k[0] % 50 == 0: print(f"[{time.strftime('%H:%M:%S')}] {k[0]}/{len(todo)} spent=${spent[0]:.3f}", flush=True)
            if budget_usd is not None and spent[0] >= budget_usd: print(f"BUDGET STOP at ${spent[0]:.3f}", flush=True); stop.set()
        return rec
    if workers <= 1:
        for s in todo:
            if stop.is_set(): break
            one(s)
    else:
        with ThreadPoolExecutor(workers) as ex:
            for f in as_completed([ex.submit(one, s) for s in todo]): f.result()
    return out

def pct(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else 0

def report(path, gate=None):
    recs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    tot, fails = {}, {}
    scen_pass = 0
    for r in recs:
        ok = all(r.get("checks", {}).values()) and not r.get("err")
        scen_pass += ok
        for c, v in r.get("checks", {}).items():
            t = tot.setdefault(c, [0, 0]); t[0] += bool(v); t[1] += 1
            if not v: fails.setdefault(c, []).append(r["id"])
    ms = [r.get("ms", 0) for r in recs]
    out = {"file": path, "n": len(recs), "scenario_pass": scen_pass, "scenario_pass_rate": round(scen_pass / max(1, len(recs)), 4),
           "checks": {c: {"pass": a, "n": b, "rate": round(a / max(1, b), 4), "fail_ids": fails.get(c, [])[:8]} for c, (a, b) in sorted(tot.items())},
           "ms_p50": pct(ms, 50), "ms_p95": pct(ms, 95), "cost_usd": round(sum(r.get("cost_usd", 0) or 0 for r in recs), 4),
           "errors": sum(1 for r in recs if r.get("err"))}
    if gate:
        g = {}
        for name, (checks, need) in gate.items():
            rs = [all(r.get("checks", {}).get(c, True) for c in checks) for r in recs if any(c in r.get("checks", {}) for c in checks)]
            rate = sum(rs) / max(1, len(rs)); g[name] = {"rate": round(rate, 4), "need": need, "n": len(rs), "ok": bool(rs) and rate >= need}
        out["gate"] = g; out["gate_ok"] = all(v["ok"] for v in g.values())
    return out

def md(rep, title):
    L = [f"### {title}", f"- scenarios: **{rep['n']}**, all-checks pass: **{rep['scenario_pass']}** ({rep['scenario_pass_rate']:.1%}), errors {rep['errors']}, "
         f"p50 {rep['ms_p50']} ms, p95 {rep['ms_p95']} ms" + (f", real-AI cost ${rep['cost_usd']:.3f}" if rep['cost_usd'] else ""), "", "| check | pass | n | rate |", "|---|---|---|---|"]
    L += [f"| {c} | {v['pass']} | {v['n']} | {v['rate']:.1%} |" for c, v in rep["checks"].items()]
    if rep.get("gate"):
        L += ["", "Gate: " + ", ".join(f"{k} {v['rate']:.1%} (need {v['need']:.0%}) {'PASS' if v['ok'] else 'FAIL'}" for k, v in rep["gate"].items())]
    return "\n".join(L)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("module"); ap.add_argument("--out", required=True); ap.add_argument("-n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=7); ap.add_argument("--workers", type=int, default=1); ap.add_argument("--limit", type=int)
    ap.add_argument("--budget-usd", type=float); ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    from evals import spend
    spend.install()   # every eval process: real model calls are recorded in the shared ledger and refused at the $75 cap
    mod = importlib.import_module(a.module)
    if not a.report_only: run(mod, a.out, a.n, a.seed, a.workers, a.limit, a.budget_usd)
    rep = report(a.out, getattr(mod, "GATE", None))
    json.dump(rep, open(a.out.replace(".jsonl", ".report.json"), "w"), indent=1)
    print(md(rep, a.module))

if __name__ == "__main__": main()
