#!/usr/bin/env bash
# Keeps Operator AI up on port 8850: rebuilds .venv from requirements.lock if missing, re-adds its own cron entry if cron
# was wiped, health-checks every 20s and restarts on failure, backs up the data dir every 6h.
# Usage: scripts/ensure_running.sh   (starts this once; cron re-runs it every minute)
cd "$(dirname "$0")/.."
# Third-party public KB material is ON (Junior, 21 Oct 13:10); labelled licence_pending. Export OPERATOR_KB_THIRD_PARTY_PUBLIC=0 to switch off.
export OPERATOR_KB_THIRD_PARTY_PUBLIC="${OPERATOR_KB_THIRD_PARTY_PUBLIC:-1}"
PORT="${OPERATOR_PORT:-8850}"; LOG=data/logs; mkdir -p "$LOG"
exec 8>data/watchdog.lock; flock -n 8 || exit 0          # one watchdog only
echo $$ > data/watchdog.pid
last_backup=0; n=0
while true; do
  (( n++ % 15 == 0 )) && scripts/ensure_running.sh --cron-only     # every ~5 min: cron entry still there?
  if ! curl -fsS -m 8 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    if ss -ltn "sport = :$PORT" | grep -q LISTEN && ! pgrep -f "operator_ai.app:app --host 127.0.0.1 --port $PORT" >/dev/null; then
      echo "$(date -Is) port $PORT held by another process; not touching it" >> "$LOG/watchdog.log"; sleep 60; continue
    fi
    scripts/ensure_venv.sh >> "$LOG/watchdog.log" 2>&1 || { sleep 60; continue; }
    pkill -f "operator_ai.app:app --host 127.0.0.1 --port $PORT" 2>/dev/null; sleep 1
    echo "$(date -Is) (re)starting on $PORT" >> "$LOG/watchdog.log"
    OPERATOR_PORT=$PORT OPERATOR_KB_THIRD_PARTY_PUBLIC="${OPERATOR_KB_THIRD_PARTY_PUBLIC:-1}" nohup scripts/run.sh >> "$LOG/server.log" 2>&1 &
    for i in $(seq 1 30); do sleep 2; curl -fsS -m 3 "http://127.0.0.1:$PORT/ready" >/dev/null 2>&1 && break; done
  fi
  now=$(date +%s)
  if (( now - last_backup > 21600 )); then scripts/backup.sh >> "$LOG/backup.log" 2>&1; last_backup=$now; fi
  sleep 20
done
