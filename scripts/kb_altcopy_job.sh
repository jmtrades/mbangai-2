#!/usr/bin/env bash
# Caption-gap filler: transcribe public podcast copies of un-captioned YouTube talks (nice 19, ionice idle, 3 threads).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"; mkdir -p data/logs; LOG=data/logs/kb_altcopy.log
exec 7>data/kb_altcopy.lock; flock -n 7 || { echo "$(date -Is) already running" >> "$LOG"; exit 0; }
WPY="${WHISPER_PY:-/workspace/.venv_whisper/bin/python}"
[ -x "$WPY" ] || { echo "$(date -Is) no faster-whisper python; stopped" >> "$LOG"; exit 1; }
. scripts/throttle.sh
echo "$(date -Is) start altcopy transcription" >> "$LOG"; wait_resources 2>>"$LOG"
nice -n 19 ionice -c3 env OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 WHISPER_THREADS=3 "$WPY" scripts/kb_altcopy_transcribe.py "$@" >> "$LOG" 2>&1
echo "$(date -Is) altcopy job finished" >> "$LOG"
