"""DEMO AI pass for the v5 screens (voice coach, agent workspace).

The demo tenant has no AI budget of its own, so without this every demo answer is a rules-only quote. Same rule as the builder
(departments.ai_status): use the owner's EXISTING approved budget on the real DB (settings.ai_token_budget, never changed here),
capped per day, with a hard wall-clock deadline, and switched off with OPERATOR_VOICE_DEMO_AI=0. Nothing is sent anywhere: the
model only drafts text that is still cited, screened and queued for approval as before."""
import os, threading, time
from . import db

VOICE_DEMO_DAILY_CALLS = int(os.environ.get("OPERATOR_VOICE_DEMO_CALLS", "150")); VOICE_AI_DEADLINE = 9.0
_vcalls = {"day": "", "n": 0}; _vl = threading.Lock()
def on():
    from . import llm, settings
    if not db.is_demo_db() or os.environ.get("OPERATOR_VOICE_DEMO_AI", "1") == "0": return False
    from . import live_ops
    if live_ops.production(): return False   # no DEMO AI pass on the owner's budget in production
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("OPERATOR_VOICE_DEMO_AI") != "force": return False   # tests never spend
    try:
        with db.use(db.DB):
            if int(settings.get("ai_token_budget", 0) or 0) <= 0 or not llm.real_available(): return False
            if llm.spend_block_reason(): return False   # Package 42: no DEMO AI pass while paid spend is blocked (reason: llm.status())
    except Exception:
        return False
    day = time.strftime("%Y-%m-%d")
    return (_vcalls["n"] if _vcalls["day"] == day else 0) < VOICE_DEMO_DAILY_CALLS

def call(fn, demo, deadline=None):
    """Run fn() (a model call) directly on the real tenant, or on the demo under the owner's budget with a deadline. Raises on failure."""
    if not demo: return fn()
    with _vl:
        day = time.strftime("%Y-%m-%d")
        if _vcalls["day"] != day: _vcalls.update(day=day, n=0)
        _vcalls["n"] += 1
    box = {}
    def run():
        try:
            with db.use(db.DB): box["r"] = fn()
        except Exception as e: box["e"] = e
    import contextvars   # a fresh, empty context: the real call never inherits the DEMO pass (llm.demo_pass) and so never loops back here
    th = threading.Thread(target=contextvars.Context().run, args=(run,), daemon=True); th.start(); th.join(deadline or VOICE_AI_DEADLINE)
    if th.is_alive(): raise TimeoutError("AI deadline")
    if "e" in box: raise box["e"]
    return box["r"]


def gate():
    """(use_ai, demo_ai) for the current tenant."""
    from . import llm
    if llm.available(): return True, False
    d = on(); return d, d
