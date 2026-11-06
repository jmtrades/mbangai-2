#!/usr/bin/env bash
# Start Operator AI in the foreground. Key is loaded by the app at runtime from the secrets file; never echoed.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077   # audit fix: new DBs, logs and data files are owner-only (0600 files / 0700 dirs)
PORT="${OPERATOR_PORT:-8850}"
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"   # scale1: 2 glibc arenas, not 8 x cores; freed heap goes back to the OS (4 Nov 8.5 GB leader)
# scale1: deploy/scale.env may set OPERATOR_ROLE=web (HTTP only; background loops in scripts/jobworker.sh). Absent = old single-tier behaviour.
if [ -f deploy/scale.env ]; then set -a; . deploy/scale.env; set +a; fi
exec .venv/bin/uvicorn operator_ai.app:app --host 127.0.0.1 --port "$PORT"
