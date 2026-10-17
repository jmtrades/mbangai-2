#!/usr/bin/env bash
# Restore operator.db from a backup tarball. Keeps the current DB as operator.db.pre_restore_<ts>.
# Usage: scripts/restore.sh backups/data_YYYYMMDD_HHMMSS.tgz   (stop the server first for a live system)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"
[ -f "$1" ] || { echo "no such backup: $1"; exit 1; }
tmp=$(mktemp -d); tar xzf "$1" -C "$tmp"
[ -f "$tmp/operator.db" ] || { echo "backup has no operator.db"; exit 1; }
[ -f "$DATA/operator.db" ] && cp "$DATA/operator.db" "$DATA/operator.db.pre_restore_$(date +%Y%m%d_%H%M%S)"
cp "$tmp/operator.db" "$DATA/operator.db"; rm -rf "$tmp"
echo "$(date -Is) restored $1 -> $DATA/operator.db"
