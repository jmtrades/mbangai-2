"""Launch package G: dry-run production readiness check. Prints pass / fail / warn for every item and changes nothing
(no writes, no provider calls, env var NAMES only). Exit 0 when ready, 1 when not.

  python scripts/prod_readiness.py            human-readable
  python scripts/prod_readiness.py --json     machine-readable"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    from operator_ai import launch_readiness
    r = launch_readiness.report()
    if "--json" in argv: print(json.dumps(r, indent=2, default=str))
    else:
        print(f"MBang AI production readiness ({r['checked_at']}): {'READY' if r['ready'] else 'NOT READY'} (flipped: no)")
        for i in r["items"]:
            print(f"  [{i['status'].upper():4}] {i['label']}: {i['detail']}  (owner: {i['owner']})")
        print("Gated names (unchanged by the agent): " + ", ".join(f"{k}={v}" for k, v in r["gated_names"].items()))
        if r["blockers"]: print("Blocking: " + "; ".join(r["blockers"]))
    return 0 if r["ready"] else 1


if __name__ == "__main__": sys.exit(main())
