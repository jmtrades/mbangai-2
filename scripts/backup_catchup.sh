#!/usr/bin/env bash
# Backup + verify that survives missed cron minutes (audit fix, 1 Nov 2026). The box is sometimes paused (VM snapshot/fork: ngrok
# "heartbeat timeout" at 17:12 and 18:07 GMT, and no log line at all for the 18:07 2-hourly or the 17:17 hourly run). cron never
# catches up a minute it was asleep for, so a fixed "7 */2" slot can silently skip. This runs every 10 minutes and only does the
# work when the newest archive in the target dir is older than MAX_AGE_MIN; flock stops two runs overlapping.
#   usage: backup_catchup.sh [MAX_AGE_MIN=120] [--verify]       env OPERATOR_BACKUP_DIR picks the dir (default <root>/backups)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
MAX="${1:-120}"; VERIFY=0; [ "${2:-}" = "--verify" ] && VERIFY=1
BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"; mkdir -p "$BK"
exec 9>"$BK/.backup_catchup.lock"; flock -n 9 || { echo "$(date -Is) catch-up: another run holds the lock, skipping"; exit 0; }
newest=$(ls -1t "$BK"/data_*.tgz 2>/dev/null | head -1)
if [ -n "$newest" ]; then
  age=$(( ( $(date +%s) - $(stat -c %Y "$newest") ) / 60 ))
  [ "$age" -lt "$MAX" ] && exit 0
  echo "$(date -Is) catch-up: newest archive is ${age} min old (limit ${MAX}) -> backing up now"
else echo "$(date -Is) catch-up: no archive in $BK -> backing up now"; fi
OPERATOR_BACKUP_DIR="$BK" nice -n 15 scripts/backup.sh || { echo "$(date -Is) catch-up: backup FAILED"; exit 1; }
[ "$VERIFY" = 1 ] && { OPERATOR_BACKUP_DIR="$BK" scripts/backup_verify.sh || { echo "$(date -Is) catch-up: verify FAILED"; exit 1; }; }
exit 0
