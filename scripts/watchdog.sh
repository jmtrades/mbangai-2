#!/usr/bin/env bash
# Keeps Operator AI up: health-check every 20s, restart on failure; backs up data dir every 6h.
# Usage: nohup scripts/watchdog.sh >/dev/null 2>&1 &
cd "$(dirname "$0")/.."
PORT="${OPERATOR_PORT:-8810}"; LOG=data/logs; mkdir -p "$LOG"
echo $$ > data/watchdog.pid
last_backup=0
while true; do
  if ! curl -fsS -m 8 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    if ss -ltn "sport = :$PORT" | grep -q LISTEN && ! pgrep -f "operator_ai.app:app --host 127.0.0.1 --port $PORT" >/dev/null; then
      echo "$(date -Is) port $PORT held by another process; not touching it" >> "$LOG/watchdog.log"; sleep 60; continue
    fi
    pkill -f "operator_ai.app:app --host 127.0.0.1 --port $PORT" 2>/dev/null; sleep 1
    echo "$(date -Is) (re)starting on $PORT" >> "$LOG/watchdog.log"
    OPERATOR_PORT=$PORT nohup scripts/run.sh >> "$LOG/server.log" 2>&1 &
    sleep 8
  fi
  now=$(date +%s)
  if (( now - last_backup > 21600 )); then scripts/backup.sh >> "$LOG/backup.log" 2>&1; last_backup=$now; fi
  sleep 20
done
