#!/usr/bin/env bash
# scale1: keep ONE background job worker (python -m operator_ai.jobworker) running; restart it if it exits. Logs to data/logs/jobworker.log.
# Usage: scripts/jobworker.sh start|stop|status
set -uo pipefail
cd "$(dirname "$0")/.."
umask 077
PIDF=data/run/jobworker_sup.pid; LOG=data/logs/jobworker.log; mkdir -p data/run data/logs
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"
case "${1:-status}" in
  start)
    if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "jobworker supervisor already running ($(cat "$PIDF"))"; exit 0; fi
    nohup bash -c 'echo $$ > '"$PIDF"'; trap "kill \$child 2>/dev/null; exit 0" TERM; while true; do .venv/bin/python -m operator_ai.jobworker & child=$!; wait $child; echo "$(date "+%F %T") jobworker exited rc=$?; restart in 3s"; sleep 3; done' >> "$LOG" 2>&1 < /dev/null &
    sleep 1; echo "jobworker supervisor started ($(cat "$PIDF" 2>/dev/null))";;
  stop)
    [ -f "$PIDF" ] && kill -TERM "$(cat "$PIDF")" 2>/dev/null && echo "stopped supervisor $(cat "$PIDF")"; rm -f "$PIDF";;
  status)
    if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "running (supervisor $(cat "$PIDF"))"; else echo "not running"; fi;;
esac
