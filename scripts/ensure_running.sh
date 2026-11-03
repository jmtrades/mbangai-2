#!/usr/bin/env bash
# Idempotent "make it be up": cron entry present, watchdog running. Called from cron every minute and by the watchdog itself.
# Only ever ADDS our own tagged cron line; never edits or removes anyone else's entries.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
PORT="${OPERATOR_PORT:-8850}"; CRONTAB="${OPERATOR_CRONTAB_CMD:-crontab}"; SFX=""; [ "$PORT" != 8850 ] && SFX="_$PORT"; TAG="# operator-ai watchdog${SFX:+ $PORT}"
LINE="* * * * * OPERATOR_PORT=$PORT $ROOT/scripts/ensure_running.sh >/dev/null 2>&1 $TAG"
if [ "${OPERATOR_NO_CRON:-0}" != 1 ] && command -v "${CRONTAB%% *}" >/dev/null; then
  cur=$($CRONTAB -l 2>/dev/null || true)
  if ! grep -qF "$TAG" <<<"$cur"; then
    { [ -n "$cur" ] && printf '%s\n' "$cur"; echo "$LINE"; } | $CRONTAB - && echo "$(date -Is) cron entry (re)installed" >> data/logs/watchdog.log 2>/dev/null
  fi
  pgrep -x cron >/dev/null || pgrep -x crond >/dev/null || echo "$(date -Is) note: cron daemon not running" >> data/logs/watchdog.log 2>/dev/null
fi
[ "${1:-}" = "--cron-only" ] && exit 0
mkdir -p data/logs
# hardening2: a watchdog that is frozen (stopped, state T) or a zombie still answers kill -0; replace it so the port is watched again
WPID="$(cat data/watchdog$SFX.pid 2>/dev/null || true)"
if [ -n "$WPID" ] && [ -r "/proc/$WPID/stat" ]; then
  WST="$(sed -E 's/^.*\) ([A-Za-z]).*$/\1/' "/proc/$WPID/stat" 2>/dev/null)"
  if [ "$WST" = T ] || [ "$WST" = t ] || [ "$WST" = Z ]; then
    kill -9 "$WPID" 2>/dev/null; sleep 1; echo "$(date -Is) watchdog $WPID was frozen/defunct (state $WST); replaced" >> data/logs/watchdog.log
  fi
fi
if ! { [ -f data/watchdog$SFX.pid ] && kill -0 "$(cat data/watchdog$SFX.pid)" 2>/dev/null && ! grep -qE '^State:\s+[TtZ]' "/proc/$(cat data/watchdog$SFX.pid)/status" 2>/dev/null; }; then
  OPERATOR_PORT=$PORT nohup scripts/watchdog.sh >/dev/null 2>&1 &
  echo "$(date -Is) watchdog started" >> data/logs/watchdog.log
fi
