#!/usr/bin/env bash
# Transcribe the 4 public Haynes guest-podcast enclosures (nice 19, ionice idle, 2 threads).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"; mkdir -p data/logs
LOG=data/logs/kb_guest.log
exec 7>data/kb_guest.lock; flock -n 7 || { echo "$(date -Is) already running" >> "$LOG"; exit 0; }
WPY="${WHISPER_PY:-/workspace/.venv_whisper/bin/python}"
[ -x "$WPY" ] || WPY=/workspace/.whisper_venv/bin/python
[ -x "$WPY" ] || { echo "$(date -Is) no faster-whisper python; stopped" >> "$LOG"; exit 1; }
. scripts/throttle.sh
echo "$(date -Is) start guest transcription with $WPY" >> "$LOG"
wait_resources 2>>"$LOG"
out=$(nice -n 19 ionice -c3 env OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 "$WPY" scripts/kb_guest_transcribe.py --limit "${GUEST_LIMIT:-4}" 2>&1)
echo "$out" >> "$LOG"
echo "$(date -Is) guest job finished" >> "$LOG"
echo "$out" | tail -n 20
