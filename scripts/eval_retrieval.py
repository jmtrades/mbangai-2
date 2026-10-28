"""Usage: .venv/bin/python scripts/eval_retrieval.py [--no-llm] [--answers] [--audits] [--tag NAME]
Stores every suite result in the eval_runs table (shown in Command Centre) and docs/eval_latest.json."""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from operator_ai import evaluation, index, db
db.init(); index.get_index(); evaluation.init()
tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else ""
out = {}
modes = ["bm25", "dense", "hybrid_local"] + ([] if "--no-llm" in sys.argv else ["hybrid_llm"])
for m in modes:
    met, rows = evaluation.retrieval_eval(m); evaluation.save("retrieval", m + (f":{tag}" if tag else ""), met, rows); out[m] = met
    print(f"{m:13s} {met}")
    for r in rows:
        if not r["hit@5"]: print("   MISS@5:", r["q"][:70], r["top"][:3])
if "--answers" in sys.argv:
    met, d = evaluation.answer_eval(); evaluation.save("answers", tag or "coach", met, d); out["answers"] = met; print("answers", met)
if "--audits" in sys.argv:
    met, d = evaluation.audit_eval(); evaluation.save("audits", tag or "reviewer", met, d); out["audits"] = met; print("audits", met)
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "docs", "eval_latest.json"), "w"), indent=1)
