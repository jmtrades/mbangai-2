"""Shared boot for the agentic-hard lane suites: STAGING-only data dir, egress blocked, no LLM, no real accounts."""
import os, sys
os.environ.setdefault("OPERATOR_DISABLE_LLM", "1")
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(os.environ.get("OPERATOR_DATA_DIR", "/nonexistent"), "operator.db"))   # labelled DEMO sandbox db
from evals import env
env.require_staging(); env.block_egress()
os.environ.pop("OPERATOR_META_SYSTEM_TOKEN", None)
from operator_ai import db, spend_guard as SG
db.init() if hasattr(db, "init") else None
OWNER = {"role": "owner", "username": "eval-owner"}
RAMSEY = "act_2947906705578457"

def tap(ref, user=OWNER):
    return SG.human_tap(user, "eval", ref)

def audit_has(action_prefix, target_like):
    return bool(db.q("SELECT 1 FROM audit WHERE action LIKE ? AND target LIKE ? LIMIT 1", (action_prefix + "%", target_like), one=True))
