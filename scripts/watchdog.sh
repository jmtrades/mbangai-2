#!/usr/bin/env bash
# Keeps Operator AI up on port 8850: rebuilds .venv from requirements.lock if missing, re-adds its own cron entry if cron
# was wiped, health-checks every 20s and restarts on failure, rotates logs, backs up the data dir every 6h.
# Usage: scripts/ensure_running.sh   (starts this once; cron re-runs it every minute)
#
# Restart policy (25 Oct hardening, after 6 restarts in 8 min while a transcription held the CPU on 24 Oct):
#  - liveness is the cheap /health (no DB, no index, no AI probe), not /api/health
#  - process gone            -> restart at once
#  - process up but slow     -> restart only after FAILS_TO_RESTART consecutive failed checks (default 4 = ~2 min)
#  - after a restart         -> wait up to STARTUP_WAIT s for /readyz, then a grace period before checks count again
#  - more than 4 restarts in 30 min -> back off (60s, 120s, ... up to 10 min) and log it
cd "$(dirname "$0")/.."
# Third-party public KB material is ON (Junior, 21 Oct 13:10); labelled licence_pending. Export OPERATOR_KB_THIRD_PARTY_PUBLIC=0 to switch off.
export OPERATOR_KB_THIRD_PARTY_PUBLIC="${OPERATOR_KB_THIRD_PARTY_PUBLIC:-1}"
# Real AI images for members are ON (Junior approved, 2 Nov 2026 23:47 UK, ~$0.02/image). Caps: 50/day server-wide, 20/day per member
# (operator_ai/media_providers.py xai_caps). Export OPERATOR_IMAGE_PROVIDER=off to switch off.
export OPERATOR_IMAGE_PROVIDER="${OPERATOR_IMAGE_PROVIDER:-xai}"
# Real AI video for members is ON (Junior approved, 3 Nov 2026 00:54 UK): xAI 1.5-lite clips at 480p (~$0.02/s). Caps: $1/day
# server-wide, 3 clips/day per member (operator_ai/media_video.py); past a cap, the free in-house motion ad. Export OPERATOR_VIDEO_PROVIDER=off to switch off.
export OPERATOR_VIDEO_PROVIDER="${OPERATOR_VIDEO_PROVIDER:-xai}"
export OPERATOR_XAI_VIDEO_DAILY_USD="${OPERATOR_XAI_VIDEO_DAILY_USD:-1}"
export OPERATOR_XAI_VIDEO_MEMBER_DAILY="${OPERATOR_XAI_VIDEO_MEMBER_DAILY:-3}"
PORT="${OPERATOR_PORT:-8850}"; LOG=data/logs; mkdir -p "$LOG"
INTERVAL="${OPERATOR_WD_INTERVAL:-20}"; CHECK_TIMEOUT="${OPERATOR_WD_TIMEOUT:-15}"; FAILS_TO_RESTART="${OPERATOR_WD_FAILS:-4}"
STARTUP_WAIT="${OPERATOR_WD_STARTUP:-180}"; GRACE="${OPERATOR_WD_GRACE:-60}"
SFX=""; [ "$PORT" != 8850 ] && SFX="_$PORT"                # extra app workers (scripts/workers.sh) get their own watchdog
exec 8>data/watchdog$SFX.lock; flock -n 8 || exit 0          # one watchdog per port
echo $$ > data/watchdog$SFX.pid
last_backup=0; n=0; fails=0; grace_until=0; restarts=()
PAT="operator_ai.app:app --host 127.0.0.1 --port $PORT"
log() { echo "$(date -Is) $*" >> "$LOG/watchdog.log"; }
while true; do
  (( n++ % 15 == 0 )) && { scripts/ensure_running.sh --cron-only; scripts/rotate_logs.sh >/dev/null 2>&1; }   # every ~5 min
  now=$(date +%s)
  if ! pgrep -f "$PAT" >/dev/null; then
    # hardening2: a just-killed worker's socket can linger for a few seconds while the kernel tears down its connections; wait for
    # it instead of backing off 60s (that made a kill -9 under load take ~67s to recover).
    for _ in $(seq 1 15); do ss -ltn "sport = :$PORT" | grep -q LISTEN || break; sleep 1; done
    if ss -ltn "sport = :$PORT" | grep -q LISTEN; then log "port $PORT held by another process; not touching it"; sleep 15; continue; fi
    reason="process not running"; fails=$FAILS_TO_RESTART
  elif curl -fsS -m "$CHECK_TIMEOUT" "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    (( fails > 0 )) && log "health back after $fails slow check(s); no restart"
    fails=0; reason=""
  elif (( now < grace_until )); then
    reason=""                                                    # still warming up after a restart
  else
    fails=$((fails + 1)); reason="no /health answer in ${CHECK_TIMEOUT}s ($fails/$FAILS_TO_RESTART)"
    (( fails < FAILS_TO_RESTART )) && log "slow: $reason (load $(cut -d' ' -f1 /proc/loadavg))"
  fi
  if (( fails >= FAILS_TO_RESTART )); then
    recent=(); for t in "${restarts[@]}"; do (( now - t < 1800 )) && recent+=("$t"); done; restarts=("${recent[@]}")
    if (( ${#restarts[@]} >= 4 )); then
      back=$(( 60 * (${#restarts[@]} - 3) )); (( back > 600 )) && back=600
      log "backing off ${back}s: ${#restarts[@]} restarts in the last 30 min"; sleep "$back"
    fi
    scripts/ensure_venv.sh >> "$LOG/watchdog.log" 2>&1 || { sleep 60; continue; }
    pkill -f "$PAT" 2>/dev/null; for i in $(seq 1 10); do pgrep -f "$PAT" >/dev/null || break; sleep 1; done
    pkill -9 -f "$PAT" 2>/dev/null
    log "(re)starting on $PORT: $reason"
    OPERATOR_PORT=$PORT OPERATOR_KB_THIRD_PARTY_PUBLIC="${OPERATOR_KB_THIRD_PARTY_PUBLIC:-1}" nohup scripts/run.sh >> "$LOG/server$SFX.log" 2>&1 8>&- &   # 8>&-: the server must not inherit the watchdog lock (a restarted watchdog could not take it)
    restarts+=("$(date +%s)"); fails=0
    # hardening2: /readyz (followers answer /ready 503 by design, which left a restarted follower's watchdog blind for STARTUP_WAIT s),
    # and stop waiting the moment the new process dies so a crash right after a restart is caught within seconds
    up=0; for i in $(seq 1 $((STARTUP_WAIT / 3))); do sleep 3; curl -fsS -m 5 "http://127.0.0.1:$PORT/readyz" >/dev/null 2>&1 && { up=1; break; }; pgrep -f "$PAT" >/dev/null || break; done
    (( up )) || log "not ready after ${STARTUP_WAIT}s; giving it the grace period"
    grace_until=$(( $(date +%s) + GRACE ))
  fi
  now=$(date +%s)
  if [ -z "$SFX" ] && (( now - last_backup > 21600 )); then scripts/backup.sh >> "$LOG/backup.log" 2>&1; last_backup=$now; fi
  # hardening2: sleep in short slices so a crashed/killed server is noticed within ~5s instead of up to $INTERVAL s
  for _s in $(seq 1 $(( (INTERVAL + 4) / 5 ))); do sleep 5; pgrep -f "$PAT" >/dev/null || break; done
done
