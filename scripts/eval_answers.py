"""Answer-quality eval only (needs the AI): Student Coach on every gold + not-covered question, LLM judge for groundedness.
Usage: PYTHONPATH=. .venv/bin/python scripts/eval_answers.py TAG   -> stored in eval_runs (trend in Command Centre / Evals)."""
import json, sys
from operator_ai import evaluation, index, db
db.init(); index.get_index(); evaluation.init()
tag = sys.argv[1] if len(sys.argv) > 1 else "coach"
met, d = evaluation.answer_eval(); evaluation.save("answers", tag, met, d)
print(tag, json.dumps(met))
json.dump({"tag": tag, "metrics": met, "details": d}, open(f"docs/eval_answers_{tag}.json", "w"), indent=1)
