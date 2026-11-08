"""Package 42 paid-evaluation runner (CLI). DRY RUN by default: prices the plan from operator_ai/ai_pricing.json, checks it
against the $15 smoke / $40 total ceilings and lists every reason a paid run would be refused. Nothing is sent or reserved.

  python scripts/ai_eval_runner.py [--smoke 5] [--limit N] [--nc 5] [--max-tokens 600] [--out file.json]
  python scripts/ai_eval_runner.py --execute ...   # paid: refused unless the mandatory spend gate is open for the whole plan

--execute is a paid action. It needs, before anything is sent: an initialised, healthy spend ledger; a human activation record
binding this candidate commit, model, pricing version + sha256, this rubric id and the ledger id, with approvals for the smoke-* /
eval-* purposes; VERIFIED pricing for the model; and room for the whole plan's worst-case estimate under every cap. Every step
then runs through llm.chat (reserve -> commit, or UNKNOWN held until reconciled; never retried). Builder and Junior gates apply."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--execute", action="store_true", help="paid run (refused unless the spend gate is open for the whole plan)")
    ap.add_argument("--smoke", type=int, default=5)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--nc", type=int, default=5)
    ap.add_argument("--max-tokens", type=int, default=600)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    from operator_ai import ai_eval
    r = ai_eval.Runner(ai_eval.default_plan(smoke=a.smoke, limit=a.limit, nc=a.nc), max_tokens=a.max_tokens)
    out = r.run(dry_run=not a.execute)
    if not a.execute:
        out = {k: v for k, v in out.items() if k != "steps"} | {"steps_shown": out["steps"][:3]}
    txt = json.dumps(out, indent=1, default=str)
    if a.out: Path(a.out).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if (not a.execute or out.get("ran")) else 2


if __name__ == "__main__":
    sys.exit(main())
