#!/usr/bin/env bash
# Backup + optional off-server copy. Runs scripts/backup.sh, then copies the newest archive to $OPERATOR_OFFSITE_BACKUP
# (rclone remote:path if it contains ':' and rclone is installed, else rsync). Nothing is copied when the variable is empty.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
"$ROOT/scripts/backup.sh"
DEST="${OPERATOR_OFFSITE_BACKUP:-}"; [ -z "$DEST" ] && exit 0
BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"; f=$(ls -1t "$BK"/data_*.tgz | head -1)
if command -v rclone >/dev/null; then rclone copy "$f" "$DEST"; else rsync -a "$f" "$DEST/"; fi
echo "$(date -Is) off-server copy of $(basename "$f") done"
