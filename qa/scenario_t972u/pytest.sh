#!/bin/bash
# offline pytest in the same isolated env the t963u/t966u full runs used
cd "$(dirname "$0")/../.."
env -i HOME=/tmp/revhome972 PATH=/workspace/review/venv81/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TZ=Europe/London \
  OPERATOR_DISABLE_LLM=1 OPERATOR_SECRETS_FILE=/tmp/revhome972/no-secrets.env PYTHONDONTWRITEBYTECODE=1 \
  OPERATOR_EMB_MODEL_DIR=/workspace/operator-ai/data/models \
  unshare -rn sh -c 'ip link set lo up 2>/dev/null; exec "$@"' _ python -m pytest -q -p no:cacheprovider "$@"
