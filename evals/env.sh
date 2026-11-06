# source me:   LANE=<lane> [WT=<your worktree>] source /workspace/operator-ai/evals/env.sh
# WT (default /workspace/operator-ai) supplies operator_ai; evals comes from WT if it has an evals/ dir, else from master's tree.
# STAGING-only environment for in-process evals and eval staging servers. Never points at live data; Meta tokens unset; no schedules.
: "${LANE:?set LANE}"; : "${WT:=/workspace/operator-ai}"; EVALS_HOME=${EVALS_HOME:-/workspace/operator-ai}
export OPERATOR_DATA_DIR=/workspace/stage-$LANE OPERATOR_EMB_DIR=/workspace/stage-$LANE OPERATOR_BACKUP_DIR=/workspace/stage-$LANE/backups
export OPERATOR_KB_DIR=/workspace/operator-ai/data/kb          # read-only; same KB paths as live -> live index signature reused, no rebuild
export OPERATOR_KB_THIRD_PARTY_PUBLIC=1 OPERATOR_AGENT_SCHEDULES=0
export OPERATOR_NO_REPLAY=1   # evals measure fresh answers only
unset OPERATOR_META_SYSTEM_TOKEN OPERATOR_META_ACCESS_TOKEN
export OPERATOR_EVAL_LANE=$LANE
export OPERATOR_EVAL_SPEND_LEDGER=/workspace/launch-e2e/eval_spend.jsonl OPERATOR_EVAL_SPEND_CAP_USD=75   # shared real-AI ledger + hard cap
export PYTHONPATH=$WT:$EVALS_HOME:/workspace/evals-deps   # WT first: your operator_ai wins
PY=/workspace/operator-ai/.venv/bin/python
CAPPED=/workspace/launch-e2e/stability/capped.sh
[ -d "$OPERATOR_DATA_DIR" ] || echo "WARN: $OPERATOR_DATA_DIR missing -> run: $EVALS_HOME/evals/staging.sh copy $LANE"
