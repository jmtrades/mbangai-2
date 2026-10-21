#!/usr/bin/env bash
# Mac YouTube captions lane (operator_ai/youtube_mac.py), run by cron every 10 minutes (tag: "# operator-ai youtube mac ingest").
# The Mac routine drops tarballs into /workspace/refs/youtube_mac/ at 19:30, 21:30 and 23:30 UK; the next tick after a drop is
# stable picks it up. flock: never overlaps. Throttled: nice 15 + ionice idle, 2 threads, skips the tick while free memory < 2 GB.
# Never contacts YouTube. Install (append-only, crontab backed up first): scripts/kb_youtube_mac_cron.sh --install
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
TAG="# operator-ai youtube mac ingest"
LINE="*/10 * * * * $ROOT/scripts/kb_youtube_mac_cron.sh >/dev/null 2>&1 $TAG"
LOG="$ROOT/data/logs/kb_youtube_mac.log"; mkdir -p "$ROOT/data/logs"
if [ "${1:-}" = "--install" ]; then
  cur=$(crontab -l 2>/dev/null || true)
  printf '%s\n' "$cur" > "$ROOT/data/crontab.before_youtube_mac_cron_$(date +%Y%m%d_%H%M%S).bak"
  grep -qF "$TAG" <<<"$cur" || { [ -n "$cur" ] && printf '%s\n' "$cur"; echo "$LINE"; } | crontab -
  echo "$(date -Is) cron entry present" >> "$LOG"; exit 0
fi
exec 9>"$ROOT/data/kb_youtube_mac.lock"
flock -n 9 || { echo "$(date -Is) previous run still going; skipped" >> "$LOG"; exit 0; }
[ -x .venv/bin/python ] || { echo "$(date -Is) no .venv yet; skipped" >> "$LOG"; exit 0; }
. "$ROOT/scripts/throttle.sh"
wait_resources 240 2>>"$LOG" || { echo "$(date -Is) skipped: low memory or high load" >> "$LOG"; exit 0; }
PYTHONPATH=. _nice .venv/bin/python scripts/kb_youtube_mac.py >/dev/null 2>>"$LOG"
