#!/usr/bin/env bash
# Health check for a hosted install. Exit 0 = healthy. Used by the systemd timer and the Docker HEALTHCHECK.
#   deploy/healthcheck.sh            liveness  (/health: cheap, no DB/AI)
#   deploy/healthcheck.sh --ready    readiness (/ready: DB + index + workers)
#   deploy/healthcheck.sh --restart  liveness; after OPERATOR_WD_FAILS (4) consecutive failures, restart the service
set -uo pipefail
BASE="${OPERATOR_HEALTH_BASE:-http://127.0.0.1:${OPERATOR_PORT:-8850}}"; T="${OPERATOR_WD_TIMEOUT:-15}"
STATE="${OPERATOR_HEALTH_STATE:-/tmp/operator-ai-health.fails}"; FAILS="${OPERATOR_WD_FAILS:-4}"
if [ "${1:-}" = "--ready" ]; then
  out=$(curl -fsS -m "$T" "$BASE/ready") && grep -Eq '"ready"[[:space:]]*:[[:space:]]*true' <<<"$out" && { echo "ready"; exit 0; }
  echo "not ready"; exit 1
fi
if curl -fsS -m "$T" "$BASE/health" >/dev/null; then echo 0 > "$STATE"; echo "healthy"; exit 0; fi
n=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$STATE"
echo "no /health answer in ${T}s ($n/$FAILS)"
if [ "${1:-}" = "--restart" ] && [ "$n" -ge "$FAILS" ]; then
  echo 0 > "$STATE"; echo "restarting operator-ai.service"; systemctl restart operator-ai.service
fi
exit 1
