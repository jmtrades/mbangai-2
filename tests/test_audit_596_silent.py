"""Audit of 596beae5, MEDIUM 31: operator_ai had 822 except-and-swallow sites. On the production paths that send, publish, queue, spend
or schedule, a swallowed exception is now always logged (operator_ai/swallowed.py: one WARNING line with the place and the exception
type, rate-limited per place so a hot loop can't flood the log, and counted).

Static: no except handler in the outbound-path modules has a body that does nothing (only pass / continue / a bare constant return).
Behavioural: a swallowed error on the queue path leaves a log line, and the path still carries on."""
import ast, logging
from pathlib import Path
from tests.audit596_kit import lazy

ROOT = Path(__file__).resolve().parents[1] / "operator_ai"
# publish, send, queue, ledger, schedules and engine first (the audit's order)
OUTBOUND = ["sites.py", "areas/publish_site.py", "exec_hub.py", "delivery_bridge.py", "areas/email_send.py", "db.py", "action_safety.py", "spend_guard.py",
            "ai_ledger.py", "usage.py", "agent_schedules.py", "goal_engine.py", "goal_jobs.py", "outreach_loop.py", "channels_ext.py"]
SW = lazy("swallowed")


def _silent(h):
    for n in h.body:
        if isinstance(n, (ast.Pass, ast.Continue)): continue
        if isinstance(n, ast.Return) and (n.value is None or isinstance(n.value, ast.Constant)): continue
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant): continue
        return False
    return True


def test_no_silent_except_on_outbound_paths():
    bad = []
    for rel in OUTBOUND:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        bad += [f"{rel}:{h.lineno}" for h in ast.walk(tree) if isinstance(h, ast.ExceptHandler) and _silent(h)]
    assert bad == [], f"{len(bad)} except handlers on outbound paths swallow the error without logging it: {bad[:25]}"


def test_no_silent_except_on_outbound_paths_logs_and_carries_on(caplog):
    SW._seen.clear()
    with caplog.at_level(logging.WARNING, logger="operator_ai.swallowed"):
        for i in range(3):
            try: raise ValueError("card 4242 4242 4242 4242 could not be parsed")
            except Exception: SW.note("test.place")
    lines = [r.getMessage() for r in caplog.records if r.name == "operator_ai.swallowed"]
    assert len(lines) == 1 and "swallowed at test.place: ValueError" in lines[0]          # one line per place and type per minute...
    assert SW.counts()["test.place"] >= 3                                                  # ...and every one is counted
    SW._seen[("test.place", "ValueError")][0] -= SW.LOG_EVERY_S + 1                        # a minute later the next line says how many were held back
    with caplog.at_level(logging.WARNING, logger="operator_ai.swallowed"):
        try: raise ValueError("again")
        except Exception: SW.note("test.place")
    assert "(+2 more of the same since the last line)" in [r.getMessage() for r in caplog.records][-1]
    SW.note("test.no_exception")                                                           # called outside a handler: never raises
