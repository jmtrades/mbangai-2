#!/usr/bin/env bash
# Snapshot the data dir (SQLite via .backup for consistency), keep the newest 20.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups; ts=$(date +%Y%m%d_%H%M%S); tmp=$(mktemp -d)
.venv/bin/python - "$tmp" <<'PY'
import sqlite3, sys, os
src = "data/operator.db"
if os.path.exists(src):
    a = sqlite3.connect(src); b = sqlite3.connect(os.path.join(sys.argv[1], "operator.db")); a.backup(b); b.close(); a.close()
PY
tar czf "backups/data_$ts.tgz" -C "$tmp" . && rm -rf "$tmp"
ls -1t backups/data_*.tgz | tail -n +21 | xargs -r rm --
echo "$(date -Is) backup backups/data_$ts.tgz"
