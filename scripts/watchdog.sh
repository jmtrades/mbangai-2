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
#  - hardening3, frozen worker (SIGSTOP, wedged event loop): 2 consecutive misses of a short check (FAST_TIMEOUT, 3s apart) while the
#    process used NO CPU in between (or is in state T) -> restart now (~10-25s). A busy process (CPU moving) keeps the slow policy above.
#  - hardening3, time jump (host/VM pause): a check or sleep that took far longer than it should is not counted; misses only count
#    again after one clean check (or JUMP_HOLD s), so a paused host never triggers restarts on resume.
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
INTERVAL="${OPERATOR_WD_INTERVAL:-10}"; CHECK_TIMEOUT="${OPERATOR_WD_TIMEOUT:-15}"; FAILS_TO_RESTART="${OPERATOR_WD_FAILS:-4}"
FAST_TIMEOUT="${OPERATOR_WD_FAST_TIMEOUT:-5}"; JUMP_S="${OPERATOR_WD_JUMP:-20}"; JUMP_HOLD="${OPERATOR_WD_JUMP_HOLD:-90}"
STARTUP_WAIT="${OPERATOR_WD_STARTUP:-180}"; GRACE="${OPERATOR_WD_GRACE:-60}"
SFX=""; [ "$PORT" != 8850 ] && SFX="_$PORT"                # extra app workers (scripts/workers.sh) get their own watchdog
exec 8>data/watchdog$SFX.lock; flock -n 8 || exit 0          # one watchdog per port
echo $$ > data/watchdog$SFX.pid
last_backup=0; n=0; fails=0; grace_until=0; restarts=(); need_clean_until=0; hard=0
PAT="operator_ai.app:app --host 127.0.0.1 --port $PORT"
log() { echo "$(date -Is) $*" >> "$LOG/watchdog.log"; }
# "<state> <utime+stime ticks>" of the worker, from /proc (fields after the ")" so a comm with spaces can't shift them)
pstat() { local p; p=$(pgrep -of "$PAT") || return 1; sed 's/.*) //' "/proc/$p/stat" 2>/dev/null | awk '{print $1, $12+$13}'; }
probe() { curl -fsS -m "$1" "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; }
# hardening3: called after one missed short check. Waits 3s, checks again; frozen (returns 0) = second miss too AND the worker used
# no CPU across the two misses, or is stopped (state T). A worker in disk wait (D) or burning CPU is busy, not frozen: slow policy.
FROZEN_WHY=""
frozen_check() {
  local a b t0 t1
  a=$(pstat) || return 1; t0=$(date +%s)
  sleep 3
  probe "$FAST_TIMEOUT" && return 2
  b=$(pstat) || return 1; t1=$(date +%s)
  (( t1 - t0 > FAST_TIMEOUT + 3 + JUMP_S )) && { log "time jump during frozen check ($((t1 - t0))s); waiting for one clean check"; need_clean_until=$(( t1 + JUMP_HOLD )); return 3; }
  case "${b%% *}" in T|t) FROZEN_WHY="stopped (state ${b%% *})"; return 0;; D) return 1;; esac
  [[ "${a#* }" == "${b#* }" ]] && { FROZEN_WHY="no CPU used in $((t1 - t0))s (state ${b%% *})"; return 0; }
  return 1
}
while true; do
  (( n++ % 15 == 0 )) && { scripts/ensure_running.sh --cron-only; scripts/rotate_logs.sh >/dev/null 2>&1; }   # every ~5 min
  now=$(date +%s)
  if ! pgrep -f "$PAT" >/dev/null; then
    # hardening2: a just-killed worker's socket can linger for a few seconds while the kernel tears down its connections; wait for
    # it instead of backing off 60s (that made a kill -9 under load take ~67s to recover).
    for _ in $(seq 1 15); do ss -ltn "sport = :$PORT" | grep -q LISTEN || break; sleep 1; done
    if ss -ltn "sport = :$PORT" | grep -q LISTEN; then log "port $PORT held by another process; not touching it"; sleep 15; continue; fi
    reason="process not running"; fails=$FAILS_TO_RESTART
  elif probe "$FAST_TIMEOUT"; then
    (( fails > 0 )) && log "health back after $fails slow check(s); no restart"
    (( need_clean_until > 0 )) && log "clean check after a time jump; counting misses again"
    fails=0; reason=""; need_clean_until=0
  elif (( now < grace_until )); then
    reason=""                                                    # still warming up after a restart
  elif (( $(date +%s) - now > FAST_TIMEOUT + JUMP_S )); then
    log "time jump during a health check ($(( $(date +%s) - now ))s); waiting for one clean check"
    need_clean_until=$(( $(date +%s) + JUMP_HOLD )); fails=0; reason=""
  elif (( now < need_clean_until )); then
    reason=""                                                    # just resumed from a host pause: one clean check first
  elif frozen_check; then
    reason="frozen: 2 missed checks in a row, $FROZEN_WHY"; fails=$FAILS_TO_RESTART; hard=1
  elif (( $? >= 2 )) || probe "$CHECK_TIMEOUT"; then
    fails=0; reason=""                                           # answered on the recheck / slow but alive / host paused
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
    # a frozen worker (stopped / wedged loop) can't act on SIGTERM, so waiting 10s for it only delays recovery: kill -9 at once
    (( hard )) || { pkill -f "$PAT" 2>/dev/null; for i in $(seq 1 10); do pgrep -f "$PAT" >/dev/null || break; sleep 1; done; }; hard=0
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
  t_sleep=$(date +%s)
  for _s in $(seq 1 $(( (INTERVAL + 4) / 5 ))); do sleep 5; pgrep -f "$PAT" >/dev/null || break; done
  # hardening3: the sleep took far longer than asked -> the host was paused; don't count the next misses until one clean check
  if (( $(date +%s) - t_sleep > INTERVAL + JUMP_S )); then
    log "time jump: slept $(( $(date +%s) - t_sleep ))s instead of ~${INTERVAL}s; waiting for one clean check"
    need_clean_until=$(( $(date +%s) + JUMP_HOLD )); fails=0
  fi
done
