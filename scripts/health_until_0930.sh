#!/bin/bash
# 30-min health check until 09:30 UK (box clock is Europe/London). Logs only; restarts :8850 via the watchdog's own restart path if down.
LOG=/workspace/strategy/MBANG_PITCH/health_log.txt
[ "$(date +%H%M)" \> "0930" ] && exit 0
a=$(curl -s -o /dev/null -m 15 -w "%{http_code}" http://127.0.0.1:8850/)
b=$(curl -s -o /dev/null -m 15 -w "%{http_code}" http://127.0.0.1:8860/)
c=$(curl -s -o /dev/null -m 20 -H "ngrok-skip-browser-warning: 1" -w "%{http_code}" https://charging-snowy-corny.ngrok-free.dev/)
[ "$a" != "200" ] && OPERATOR_PORT=8850 /workspace/operator-ai/scripts/ensure_running.sh >/dev/null 2>&1
echo "$(date '+%Y-%m-%d %H:%M %Z') 8850=$a 8860=$b public=$c" >> $LOG
