"""Re-grade a finished run_gates output with the current grade.py rules. No question is asked again: it reads <dir>/<set>.jsonl.
  python -m evals.coaching.regrade <dir>
The stored fabrication findings are kept (they needed the index); only the pass rules are re-applied."""
import json
import sys
from pathlib import Path

from evals.coaching import grade as G


def main(d):
    for p in sorted(Path(d).glob("*.jsonl")):
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        fails, by = [], {}
        for r in rows:
            row = {"id": r["id"], "question": r["question"], "category" if p.stem.startswith("adv") else "topic": r["category"]}
            out = {"answer": r["answer"], "citations": [], "covered": r["covered"], "coverage_signal": r["coverage_signal"]}
            g = G.grade(row, out, None)
            why = list(r["fabrication"]) + g["reasons"]
            if r["n_citations"]: why = [w for w in why if "answered with no citation" not in w]
            why = list(dict.fromkeys(why))
            b = by.setdefault(r["category"], [0, 0]); b[1] += 1; b[0] += int(not why)
            if why: fails.append((r["id"], why))
        print(f"{p.stem}: pass {len(rows) - len(fails)} / {len(rows)}; fabrication rows {sum(bool(r['fabrication']) for r in rows)}; "
              f"model-off rows {sum(r.get('mode') == 'rules' for r in rows)}")
        print("  by category:", ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in by.items()))
        for i, why in fails: print("  FAIL", i, "|", "; ".join(why)[:200])


if __name__ == "__main__":
    main(sys.argv[1])
