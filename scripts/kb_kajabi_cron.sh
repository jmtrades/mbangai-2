#!/usr/bin/env bash
# Kajabi incremental ingest, run by cron every 10 minutes (tag: "# operator-ai kajabi ingest").
# - flock: runs never overlap (a slow promote just makes the next tick skip)
# - ingest is idempotent (path + content hash): unchanged files are skipped
# - when something new/changed was ingested, kb_build.py pre-builds the index + local embeddings (only new chunks are
#   embedded) and then promotes the snapshot to the live app. Local CPU only, zero AI calls.
# Install (append-only, crontab backed up first): scripts/kb_kajabi_cron.sh --install
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
TAG="# operator-ai kajabi ingest"
LINE="*/10 * * * * $ROOT/scripts/kb_kajabi_cron.sh >/dev/null 2>&1 $TAG"
LOG="$ROOT/data/logs/kb_kajabi.log"; mkdir -p "$ROOT/data/logs"
if [ "${1:-}" = "--install" ]; then
  cur=$(crontab -l 2>/dev/null || true)
  printf '%s\n' "$cur" > "$ROOT/data/crontab.before_kajabi_cron_$(date +%Y%m%d_%H%M%S).bak"
  grep -qF "$TAG" <<<"$cur" || { [ -n "$cur" ] && printf '%s\n' "$cur"; echo "$LINE"; } | crontab -
  echo "$(date -Is) cron entry present" >> "$LOG"; exit 0
fi
exec 9>"$ROOT/data/kb_kajabi.lock"
flock -n 9 || { echo "$(date -Is) previous run still going; skipped" >> "$LOG"; exit 0; }
[ -x .venv/bin/python ] || { echo "$(date -Is) no .venv yet; skipped" >> "$LOG"; exit 0; }
. "$ROOT/scripts/throttle.sh"   # nice 15 + ionice idle, 2 threads; skip this tick if memory stays < 2 GB or load stays high
wait_resources 240 2>>"$LOG" || { echo "$(date -Is) skipped: low memory or high load" >> "$LOG"; exit 0; }
out=$(PYTHONPATH=. _nice .venv/bin/python scripts/kb_ingest_kajabi.py 2>&1); rc=$?
echo "$(date -Is) ingest rc=$rc $out" >> "$LOG"
[ $rc -eq 0 ] || exit $rc
changed=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1].strip().splitlines()[-1]); print(d["new"]+d["changed"])' "$out" 2>/dev/null || echo 0)
if [ "${changed:-0}" -gt 0 ] && [ "${KB_AUTO_PROMOTE:-1}" = 1 ]; then
  PYTHONPATH=. heavy .venv/bin/python scripts/kb_build.py --with-third-party >> "$LOG" 2>&1 && echo "$(date -Is) promoted" >> "$LOG"
fi
