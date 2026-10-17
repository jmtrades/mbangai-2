"""Answer-quality eval (needs the AI, or a replay cache): Student Coach on gold + not-covered questions, LLM judge for groundedness.
Usage: PYTHONPATH=. .venv/bin/python scripts/eval_answers.py TAG [--no-judge] [--only 3,7,12] [--no-nc]
  Results stored in eval_runs (trend in Command Centre / Evals) and docs/eval_answers_TAG.json.
  Offline iteration at zero AI cost: OPERATOR_LLM_CACHE=data/llm_cache OPERATOR_LLM_CACHE_ONLY=1 ... --no-judge (replays recorded replies)."""
import json, sys
from operator_ai import evaluation, index, db
args = sys.argv[1:]
db.init(); index.get_index(); evaluation.init()
tag = next((a for a in args if not a.startswith("--") and not a[0].isdigit()), "coach")
only = None
if "--only" in args: only = [int(x) for x in args[args.index("--only") + 1].split(",") if x.strip()]
met, d = evaluation.answer_eval(judge="--no-judge" not in args, only=only, nc_on="--no-nc" not in args)
if only is None and "--no-judge" not in args: evaluation.save("answers", tag, met, d)
print(tag, json.dumps(met))
json.dump({"tag": tag, "metrics": met, "details": d}, open(f"docs/eval_answers_{tag}.json", "w"), indent=1)
