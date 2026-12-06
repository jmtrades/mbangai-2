#!/bin/bash
# usage: qa/scenario_t972u/run.sh <script.py> [args]  -- offline (no network), AI off, temp data dir
cd "$(dirname "$0")/../.."
env -i HOME=/tmp/revhome972 PATH=/workspace/review/venv81/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TZ=Europe/London \
  OPERATOR_DISABLE_LLM=1 OPERATOR_SECRETS_FILE=/tmp/revhome972/no-secrets.env PYTHONDONTWRITEBYTECODE=1 \
  OPERATOR_EMB_MODEL_DIR=/workspace/operator-ai/data/models $EXTRA_ENV \
  unshare -rn sh -c 'ip link set lo up 2>/dev/null; exec "$@"' _ python "$@"
