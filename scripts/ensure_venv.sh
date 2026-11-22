#!/usr/bin/env bash
# Make sure .venv exists and matches requirements.lock; rebuild it from the lock if missing, broken or stale.
# Cheap when healthy: compares the lock hash stamped into .venv and does one import check.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
LOCK=requirements.lock; STAMP=.venv/.lock.sha256; LOG="${OPERATOR_LOG_DIR:-$ROOT/data/logs}"; mkdir -p "$LOG"
want=$(sha256sum "$LOCK" | cut -d' ' -f1)
healthy() { [ -x .venv/bin/python ] && [ "$(cat "$STAMP" 2>/dev/null)" = "$want" ] && .venv/bin/python -c "import fastapi, uvicorn, httpx, fastembed, numpy" 2>/dev/null; }
healthy && exit 0
exec 9>"$ROOT/.venv.build.lock"; flock -n 9 || { echo "venv build already running"; exit 1; }
healthy && exit 0
echo "$(date -Is) rebuilding .venv from $LOCK" | tee -a "$LOG/watchdog.log"
PY=$(command -v python3.13 || command -v python3)
# build in place (venv scripts hard-code their path); keep the old one to roll back to if the install fails
rm -rf .venv.old; [ -d .venv ] && mv .venv .venv.old
export PIP_DEFAULT_TIMEOUT="${PIP_DEFAULT_TIMEOUT:-30}" PIP_RETRIES="${PIP_RETRIES:-2}"   # master P2-13: no network = fail in minutes, not hang
if "$PY" -m venv .venv && .venv/bin/pip install -q --upgrade pip >> "$LOG/venv_build.log" 2>&1 \
   && .venv/bin/pip install -q -r "$LOCK" >> "$LOG/venv_build.log" 2>&1 && .venv/bin/python -c "import fastapi, uvicorn, httpx, fastembed, numpy"; then
  echo "$want" > "$STAMP"; rm -rf .venv.old; echo "$(date -Is) .venv rebuilt OK" | tee -a "$LOG/watchdog.log"; exit 0
fi
rm -rf .venv; [ -d .venv.old ] && mv .venv.old .venv
echo "$(date -Is) .venv rebuild FAILED (see venv_build.log)" | tee -a "$LOG/watchdog.log"; exit 1
