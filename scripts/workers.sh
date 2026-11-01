#!/usr/bin/env bash
# Multi-worker live mode (ent-v1). Worker 0 = :8850 (scripts/watchdog.sh, takes the leader lock: jobs/schedules run only there
# while it lives). Extra workers :8851, :8852 ... each get their own watchdog + cron line (ensure_running.sh, OPERATOR_PORT=port).
# The locked proxy :8860 routes each member workspace to one fixed worker (sticky), owner/sign-in to worker 0; it reads the list
# from data/public_prod/upstreams at (re)start.
# Followers answer /ready 503 by design (job workers=0, leader only): wait on /readyz.
# Usage: scripts/workers.sh set N    (N=1 back to single process)   |  scripts/workers.sh status
set -uo pipefail
cd "$(dirname "$0")/.."
P=data/public_prod; mkdir -p "$P"
case "${1:-status}" in
  set) N=${2:?N}; UPS="http://127.0.0.1:8850"
       for k in $(seq 1 $((N-1))); do port=$((8850+k)); UPS="$UPS,http://127.0.0.1:$port"
         OPERATOR_PORT=$port scripts/ensure_running.sh >/dev/null 2>&1
         for i in $(seq 1 120); do sleep 2; curl -fsS -m 5 http://127.0.0.1:$port/readyz >/dev/null 2>&1 && { echo "worker :$port ready"; break; }; done
       done
       for port in 8851 8852 8853 8854; do (( port - 8850 < N )) && continue   # stop surplus workers + their watchdogs + cron lines
         [ -f data/watchdog_$port.pid ] && kill "$(cat data/watchdog_$port.pid)" 2>/dev/null; rm -f data/watchdog_$port.pid
         pkill -f "operator_ai.app:app --host 127.0.0.1 --port $port" 2>/dev/null
         crontab -l 2>/dev/null | grep -vF "# operator-ai watchdog $port" | crontab - 2>/dev/null; done
       if [ "$N" -gt 1 ]; then echo "$UPS" > "$P/upstreams"; else rm -f "$P/upstreams"; fi
       pkill -f "uvicorn operator_ai.public_proxy:app --host 127.0.0.1 --port 8860"   # public_prod loop restarts it with the new list
       for i in $(seq 1 60); do sleep 2; curl -fsS -m 5 http://127.0.0.1:8860/health >/dev/null 2>&1 && { echo "proxy :8860 up ($UPS)"; exit 0; }; done
       echo "proxy not back yet"; exit 1 ;;
  status) echo "upstreams: $(cat $P/upstreams 2>/dev/null || echo 'single (8850)')"
       for port in 8850 8851 8852 8853; do pid=$(pgrep -f "operator_ai.app:app --host 127.0.0.1 --port $port" | head -1)
         [ -n "$pid" ] && echo ":$port pid $pid rss $(( $(awk '/VmRSS/{print $2}' /proc/$pid/status) / 1024 ))MB ready=$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:$port/readyz)"; done ;;
esac
