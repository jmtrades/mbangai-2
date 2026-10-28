#!/usr/bin/env bash
# Size-based log rotation for data/logs (copy-truncate: the server keeps its append-mode handle). Keeps N gzipped copies.
# Usage: scripts/rotate_logs.sh [max_mb=20] [keep=5]     (the watchdog runs it every ~5 min)
set -uo pipefail
cd "$(dirname "$0")/.."
MAX=$(( ${1:-${OPERATOR_LOG_MAX_MB:-20}} * 1024 * 1024 )); KEEP="${2:-${OPERATOR_LOG_KEEP:-5}}"
for f in "${OPERATOR_DATA_DIR:-data}"/logs/*.log; do
  [ -f "$f" ] || continue
  sz=$(stat -c %s "$f"); (( sz > MAX )) || continue
  for ((i=KEEP-1; i>=1; i--)); do [ -f "$f.$i.gz" ] && mv -f "$f.$i.gz" "$f.$((i+1)).gz"; done
  rm -f "$f.$((KEEP+1)).gz" 2>/dev/null
  cp "$f" "$f.1" && : > "$f" && gzip -f "$f.1" && echo "$(date -Is) rotated $f ($((sz/1048576)) MB)"
done
