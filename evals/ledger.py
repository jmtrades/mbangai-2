"""Shared real-AI EVAL spend ledger + hard cap: the harness copy (works on any tree, with or without operator_ai/eval_spend.py).
Every paid model call an eval process makes appends one JSON line {ts, lane, model, prompt_tokens, cached_tokens, completion_tokens,
usd, src, pid} to OPERATOR_EVAL_SPEND_LEDGER under an exclusive flock; check() raises CapReached once the ledger total (ALL lanes)
reaches OPERATOR_EVAL_SPEND_CAP_USD (default 75). Prices: xAI list rates per 1M tokens; the API cost_in_usd_ticks wins when returned."""
import fcntl, json, os, time
PRICES = {"default": (1.25, 0.20, 2.50), "grok-4.20-0309-non-reasoning": (1.25, 0.20, 2.50), "grok-4.20-0309-reasoning": (1.25, 0.20, 2.50),
          "grok-4.3": (1.25, 0.20, 2.50), "grok-4.5": (2.00, 0.50, 6.00), "grok-build-0.1": (1.00, 0.20, 2.00)}
LONG = 200_000

def path(): return os.environ.get("OPERATOR_EVAL_SPEND_LEDGER", "")
def on(): return bool(path())
def cap(): return float(os.environ.get("OPERATOR_EVAL_SPEND_CAP_USD", "75"))
def lane(): return os.environ.get("OPERATOR_EVAL_LANE", "unknown")

class CapReached(RuntimeError): pass

def usd(u, model):
    u = u or {}
    t = u.get("cost_in_usd_ticks")
    if isinstance(t, (int, float)) and t > 0: return t / 1e10
    pi, pc, po = PRICES.get(model, PRICES["default"])
    p = int(u.get("prompt_tokens") or 0); o = int(u.get("completion_tokens") or 0)
    c = int(((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
    if p >= LONG: pi, pc, po = pi * 2, pc * 2, po * 2
    return ((p - c) * pi + c * pc + o * po) / 1e6

def _locked(fn):
    p = path(); os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try: return fn(f)
        finally: fcntl.flock(f, fcntl.LOCK_UN)

def _sum(f):
    f.seek(0); s = 0.0
    for ln in f:
        try: s += float(json.loads(ln).get("usd") or 0)
        except Exception: pass
    return s

def total(lane_name=None):
    if not on() or not os.path.exists(path()): return 0.0
    def fn(f):
        f.seek(0); s = 0.0
        for ln in f:
            try:
                r = json.loads(ln)
                if lane_name is None or r.get("lane") == lane_name: s += float(r.get("usd") or 0)
            except Exception: pass
        return s
    return _locked(fn)

def check():
    """Raise CapReached when the shared ledger is at/over the cap (called before every paid call)."""
    if not on(): return
    t = total()
    if t >= cap(): raise CapReached(f"eval real-AI cap reached: ${t:.2f} of ${cap():.2f}")

def record(u, model, src="llm"):
    if not on(): return 0.0
    cost = usd(u, model)
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "lane": lane(), "model": model, "prompt_tokens": int((u or {}).get("prompt_tokens") or 0),
           "cached_tokens": int(((u or {}).get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
           "completion_tokens": int((u or {}).get("completion_tokens") or 0), "usd": round(cost, 6), "src": src, "pid": os.getpid()}
    _locked(lambda f: (f.seek(0, 2), f.write(json.dumps(rec) + "\n"), f.flush()))
    return cost
