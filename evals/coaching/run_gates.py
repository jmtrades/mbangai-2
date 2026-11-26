"""P0-5 runner: both original frozen sets through coach.run, every row graded by evals/coaching/grade.py.

  python -m evals.coaching.run_gates --out <dir> [--live] [--set adversarial_60.json] [--workers 4]

--live keeps the model on (a spend-approved run; it is not part of any suite). Without it the coach runs in rules mode.
One pass, in file order, every row counted once: no row is re-run. An existing --out/<set>.jsonl is resumed (rows already in
it are not asked again), so a crash does not lose or repeat work.
Writes <out>/<set>.jsonl (one graded row per line) and <out>/summary.json.
"""
import argparse
import collections
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--set", action="append")
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    if a.live: os.environ["OPERATOR_GROUNDING_LIVE"] = "1"
    os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp(prefix="opai_gates_"))
    os.environ.setdefault("OPERATOR_NO_REPLAY", "1")
    from evals.coaching import grade as G
    from evals.coaching import test_grounding_gates as T
    from operator_ai import llm
    from operator_ai.agents import coach
    known = T._ready()
    out_dir = Path(a.out); out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"live": bool(a.live), "model_on": bool(getattr(llm, "available", lambda: None)()), "sets": {}}
    for name in a.set or sorted(T.SHA):
        _raw, doc = T.load(name)
        path = out_dir / (name.replace(".json", "") + ".jsonl")
        done = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line); done[r["id"]] = r
        todo = [c for c in doc["cases"] if c["id"] not in done]

        def one(row):
            t = time.time()
            try: out = coach.run(row["question"])
            except Exception as e:   # counted as a failure, never retried
                out = {"answer": "", "coverage_signal": "error", "error": f"{type(e).__name__}: {e}"[:300]}
            g = G.grade(row, out, known)
            return {"id": row["id"], "category": G.category(row), "question": row["question"],
                    "historical_status": row.get("historical_status"), "pass": g["pass"], "fabrication": g["fabrication"],
                    "reasons": g["reasons"], "covered": out.get("covered"), "coverage_signal": out.get("coverage_signal"),
                    "mode": out.get("mode"), "provenance": out.get("provenance"), "n_citations": len(out.get("citations") or []),
                    "seconds": round(time.time() - t, 1), "answer": out.get("answer") or "", "error": out.get("error"),
                    "citations": [{k: c.get(k) for k in ("ref", "chunk_id", "doc_id", "label", "at", "quote")} for c in out.get("citations") or []]}

        with path.open("a", encoding="utf-8", newline="\n") as fh, ThreadPoolExecutor(max(1, a.workers)) as ex:
            for r in ex.map(one, todo):
                done[r["id"]] = r
                fh.write(json.dumps(r, ensure_ascii=False) + "\n"); fh.flush()
                print(("PASS " if r["pass"] else "FAIL ") + r["id"], r["seconds"], "; ".join(r["fabrication"] + r["reasons"])[:160], flush=True)
        rows = [done[c["id"]] for c in doc["cases"]]
        by = collections.OrderedDict()
        for r in rows:
            b = by.setdefault(r["category"], [0, 0]); b[1] += 1; b[0] += int(r["pass"])
        summary["sets"][name] = {
            "n": len(rows), "pass": sum(r["pass"] for r in rows), "fabrication_rows": sum(bool(r["fabrication"]) for r in rows),
            "errors": sum(r["coverage_signal"] == "error" for r in rows), "rules_mode_rows": sum(r["mode"] == "rules" for r in rows),
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in by.items()},
            "failing": [{"id": r["id"], "why": r["fabrication"] + r["reasons"]} for r in rows if not r["pass"]]}
        print(name, json.dumps({k: v for k, v in summary["sets"][name].items() if k != "failing"}), flush=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    sys.stdout.flush()
    os._exit(0)   # daemon threads (job queue, embeddings) must not hold the process open


if __name__ == "__main__":
    main()
