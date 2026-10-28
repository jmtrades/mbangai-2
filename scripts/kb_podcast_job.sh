#!/usr/bin/env bash
# Background podcast transcription (public RSS audio -> local CPU transcripts). flock, nice 19, batches of 8 episodes,
# promote after each batch (kb_build.py --with-third-party, under the shared KB build lock). Log: data/logs/kb_podcast.log
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"; mkdir -p data/logs; LOG=data/logs/kb_podcast.log
exec 7>data/kb_podcast.lock; flock -n 7 || { echo "$(date -Is) already running" >> "$LOG"; exit 0; }
WPY="${WHISPER_PY:-/workspace/editor2/.venv/bin/python}"     # an existing venv that has faster-whisper (read-only use)
[ -x "$WPY" ] || { echo "$(date -Is) no faster-whisper python; stopped" >> "$LOG"; exit 1; }
. scripts/throttle.sh   # waits while free memory < 2 GB or load is high; ionice idle
for b in $(seq 1 "${BATCHES:-400}"); do
  wait_resources 2>>"$LOG"
  out=$(nice -n 19 ionice -c3 "$WPY" scripts/kb_podcast_transcribe.py --limit "${PODCAST_BATCH:-6}" 2>&1 | tail -n 3); echo "$(date -Is) batch $b: $out" >> "$LOG"
  ( exec 9>data/kb_kajabi.lock; flock 9; PYTHONPATH=. heavy .venv/bin/python scripts/kb_build.py --with-third-party >> "$LOG" 2>&1 )
  grep -q "0 episodes to transcribe" <<<"$out" && break
done
echo "$(date -Is) podcast job finished" >> "$LOG"
