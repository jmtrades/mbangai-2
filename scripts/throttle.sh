# Shared throttle for heavy jobs (ingest, embeddings, transcription, screenshots). Source it: `. scripts/throttle.sh`.
# Why: at ~14:12 on 21 Oct the KB job and another agent's transcription pipeline ran out of memory together.
#   wait_resources [max_wait_s]  waits while MemAvailable < THROTTLE_MIN_FREE_MB (2048) or load1 > THROTTLE_MAX_LOAD
#                                (1.5 x CPUs). Returns 1 if max_wait_s (default: forever) passes first, so cron ticks can skip.
#   heavy CMD...                 wait_resources, then run CMD under nice -n 15 + ionice idle, 2 threads, small batches.
THROTTLE_MIN_FREE_MB="${THROTTLE_MIN_FREE_MB:-2048}"
THROTTLE_MAX_LOAD="${THROTTLE_MAX_LOAD:-$(( $(getconf _NPROCESSORS_ONLN 2>/dev/null || nproc --all 2>/dev/null || echo 4) * 3 / 2 ))}"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}" MKL_NUM_THREADS="${MKL_NUM_THREADS:-2}" OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-2}"
export OPERATOR_EMB_THREADS="${OPERATOR_EMB_THREADS:-2}" OPERATOR_EMB_BATCH="${OPERATOR_EMB_BATCH:-16}" ORT_NUM_THREADS="${ORT_NUM_THREADS:-2}"
_free_mb() { awk '/^MemAvailable:/ {print int($2/1024)}' /proc/meminfo; }
_load1() { awk '{print int($1)}' /proc/loadavg; }
wait_resources() {
  local max="${1:-0}" waited=0
  while [ "$(_free_mb)" -lt "$THROTTLE_MIN_FREE_MB" ] || [ "$(_load1)" -gt "$THROTTLE_MAX_LOAD" ]; do
    if [ $((waited % 300)) -eq 0 ]; then echo "$(date -Is) throttle: waiting (free $(_free_mb) MB, load $(_load1), limits ${THROTTLE_MIN_FREE_MB} MB / ${THROTTLE_MAX_LOAD})" >&2; fi
    if [ "$max" -gt 0 ] && [ "$waited" -ge "$max" ]; then return 1; fi
    sleep 30; waited=$((waited + 30))
  done
  return 0
}
_nice() { if command -v ionice >/dev/null 2>&1; then nice -n 15 ionice -c3 "$@"; else nice -n 15 "$@"; fi; }
heavy() { wait_resources; _nice "$@"; }
