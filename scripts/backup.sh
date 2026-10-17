#!/usr/bin/env bash
# Snapshot the data dir DB (SQLite online backup for consistency); keep the newest 20.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"; BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"
mkdir -p "$BK"; ts=$(date +%Y%m%d_%H%M%S_%N | cut -c1-19); tmp=$(mktemp -d)
"$ROOT/.venv/bin/python" - "$DATA" "$tmp" <<'PY'
import sqlite3, sys, os
src = os.path.join(sys.argv[1], "operator.db")
if os.path.exists(src):
    a = sqlite3.connect(src); b = sqlite3.connect(os.path.join(sys.argv[2], "operator.db")); a.backup(b); b.close(); a.close()
PY
tar czf "$BK/data_$ts.tgz" -C "$tmp" . && rm -rf "$tmp"
ls -1t "$BK"/data_*.tgz | tail -n +21 | xargs -r rm --
echo "$(date -Is) backup $BK/data_$ts.tgz"
