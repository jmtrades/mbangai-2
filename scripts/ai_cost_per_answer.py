"""FINAL B1: the real cost per member AI call from THIS disk's spend ledger (read-only: no model call, writes nothing).
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/ai_cost_per_answer.py --day 2026-11-18
  (--day defaults to every day; --purpose chat by default, "all" for every purpose)
Prints calls, tokens (from each commit's usage), actual USD, USD per call and per 1,000 tokens, then what a member answer costs
at the measured rate (an answer is usually 1-2 calls: the route and the written answer)."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--day", default=""); ap.add_argument("--purpose", default="chat")
    a = ap.parse_args(argv)
    from operator_ai import ai_ledger as L
    rows = [r for r in L._state().values() if (not a.day or str(r.get("ts") or "")[:10] == a.day)
            and (a.purpose == "all" or str(r.get("purpose")) in ((a.purpose,) if a.purpose != "chat" else ("chat", "stream", "vision")))]
    calls = len(rows); usd = sum(L._counted(r) for r in rows); tok = 0
    for r in rows:
        u = r.get("usage") or {}
        tok += int(u.get("prompt_tokens") or 0) + int(u.get("completion_tokens") or 0)
    per_call = usd / calls if calls else 0.0
    out = {"day": a.day or "all", "purpose": a.purpose, "calls": calls, "tokens": tok, "usd": round(usd, 4),
           "usd_per_call": round(per_call, 5), "usd_per_1k_tokens": round(usd / tok * 1000, 5) if tok else None,
           "usd_per_answer_1_call": round(per_call, 5), "usd_per_answer_2_calls": round(2 * per_call, 5)}
    print(json.dumps(out, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
