#!/usr/bin/env bash
# Start Operator AI in the foreground. Key is loaded by the app at runtime from the secrets file; never echoed.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077   # audit fix: new DBs, logs and data files are owner-only (0600 files / 0700 dirs)
PORT="${OPERATOR_PORT:-8850}"
exec .venv/bin/uvicorn operator_ai.app:app --host 127.0.0.1 --port "$PORT"
