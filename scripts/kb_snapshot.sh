#!/usr/bin/env bash
# Permanent KB retention: additive dated snapshot of data/kb (raw docs, manifests, ACTIVE.json, superseded.json).
# Copies only. Never deletes, never prunes, never touches the live KB or index. Skips if content unchanged.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
KB="$ROOT/data/kb"; OUT="${OPERATOR_KB_BACKUP_DIR:-$ROOT/backups/kb}"; mkdir -p "$OUT"
exec 9>"$OUT/.lock"; flock -n 9 || { echo "busy"; exit 0; }
ts=$(date +%Y%m%d_%H%M%S)
# content fingerprint (paths + sizes + file hashes), excludes transient extract dirs
fp=$(cd "$KB" && find . -type f -not -path './youtube_mac/extract/*' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
last=$(tail -n1 "$OUT/SNAPSHOTS.log" 2>/dev/null | awk '{print $3}' || true)
if [ "$fp" = "$last" ]; then echo "$(date -Is) unchanged $fp"; exit 0; fi
f="$OUT/kb_${ts}_${fp}.tgz"
nice -n 15 tar czf "$f.part" -C "$ROOT/data" --exclude='kb/youtube_mac/extract' kb ; mv "$f.part" "$f"
chmod 444 "$f"; sha=$(sha256sum "$f" | cut -c1-64); n=$(tar tzf "$f" | grep -vc '/$')
echo "$ts $(basename "$f") $fp $sha files=$n" >> "$OUT/SNAPSHOTS.log"   # append-only ledger
echo "$(date -Is) snapshot $f files=$n"
# optional second copy outside the box workspace (e.g. persistent agent store); copy-only
if [ -n "${OPERATOR_KB_MIRROR:-}" ]; then mkdir -p "$OPERATOR_KB_MIRROR" && cp -n "$f" "$OPERATOR_KB_MIRROR/" && cp "$OUT/SNAPSHOTS.log" "$OPERATOR_KB_MIRROR/"; echo "mirrored $OPERATOR_KB_MIRROR"; fi
