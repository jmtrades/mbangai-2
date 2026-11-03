"""Shared real-AI eval spend ledger (all lanes) + the $75 HARD STOP, enforced in code.
Ledger: /workspace/launch-e2e/eval_spend.jsonl (one line per paid model call, written under flock). Cap: $75 total across lanes
(OPERATOR_EVAL_SPEND_CAP_USD). Importing this module (evals.core always does) arms enforcement in the current process:
  - if the tree has operator_ai/eval_spend.py + llm._eval_gate (coach1 and later), operator_ai.llm itself records every call and refuses
    paid calls at the cap (that also covers staging SERVERS started with OPERATOR_EVAL_SPEND_LEDGER set);
  - otherwise (older trees, e.g. master before coach1) install() wraps operator_ai.llm in-process: chat/stream/vision check the cap first
    (raise llm.LLMError at the cap) and llm._add_usage records each call's tokens into the same ledger.
evals.core additionally checks before every scenario of a PAID=True module and stops the run ("SPEND CAP STOP").
CLI:  python -m evals.spend            -> totals by lane / model and remaining budget."""
import os, json, collections, functools
os.environ.setdefault("OPERATOR_EVAL_SPEND_LEDGER", "/workspace/launch-e2e/eval_spend.jsonl")
os.environ.setdefault("OPERATOR_EVAL_SPEND_CAP_USD", "75")
from evals.ledger import usd, record, check, total, cap, lane, path, on, CapReached, PRICES   # noqa: F401

_INSTALLED = {"mode": None}

def install(llm=None):
    """Arm the cap + recording on operator_ai.llm in this process (idempotent). Returns 'native' | 'hook' | 'no-llm'."""
    if llm is None and _INSTALLED["mode"]: return _INSTALLED["mode"]
    if llm is None:
        try:
            from operator_ai import llm
        except Exception:
            _INSTALLED["mode"] = "no-llm"; return "no-llm"
    if hasattr(llm, "_eval_gate"):
        _INSTALLED["mode"] = "native"; return "native"   # operator_ai.eval_spend records + gates (same ledger file, same cap env)
    def gate():
        try: check()
        except CapReached as e: raise llm.LLMError(str(e)) from None
    def gated(fn):
        @functools.wraps(fn)
        def w(*a, **k):
            stub = getattr(llm, "_stub_on", lambda: False)()
            if not stub: gate()
            return fn(*a, **k)
        w._eval_gated = True
        return w
    for name in ("chat", "stream", "vision"):
        f = getattr(llm, name, None)
        if f and not getattr(f, "_eval_gated", False): setattr(llm, name, gated(f))
    au = getattr(llm, "_add_usage", None)
    if au and not getattr(au, "_eval_gated", False):
        def add(u, *a, **k):
            r = au(u, *a, **k)
            try:
                if not getattr(llm, "_stub_on", lambda: False)(): record(u, getattr(getattr(llm, "config", None), "LLM_MODEL", "default"), "hook")
            except Exception: pass
            return r
        add._eval_gated = True; llm._add_usage = add
    _INSTALLED["mode"] = "hook"; return "hook"

def require_ledger():
    if not on(): raise SystemExit("PAID eval module needs OPERATOR_EVAL_SPEND_LEDGER (source evals/env.sh)")
    if os.environ.get("OPERATOR_EVAL_LANE", "unknown") == "unknown": raise SystemExit("set OPERATOR_EVAL_LANE=<your lane> for paid evals")
    install()

def remaining(): return max(0.0, cap() - total())

def summary():
    by_lane, by_model, n = collections.Counter(), collections.Counter(), 0
    if os.path.exists(path()):
        for ln in open(path(), encoding="utf-8"):
            try: r = json.loads(ln)
            except Exception: continue
            by_lane[r.get("lane")] += r.get("usd", 0); by_model[r.get("model")] += r.get("usd", 0); n += 1
    return {"ledger": path(), "calls": n, "total_usd": round(sum(by_lane.values()), 4), "cap_usd": cap(), "remaining_usd": round(remaining(), 4),
            "by_lane": {k: round(v, 4) for k, v in by_lane.items()}, "by_model": {k: round(v, 4) for k, v in by_model.items()}}

if __name__ == "__main__": print(json.dumps(summary(), indent=1))
