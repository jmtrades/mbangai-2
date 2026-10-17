#!/usr/bin/env bash
# Start Operator AI in the foreground. Key is loaded by the app at runtime from the secrets file; never echoed.
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${OPERATOR_PORT:-8810}"
exec .venv/bin/uvicorn operator_ai.app:app --host 127.0.0.1 --port "$PORT"
