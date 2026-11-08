#!/usr/bin/env bash
# Verified, all-or-nothing restore of an archive made by scripts/backup.sh (Package 43; logic in scripts/state_backup.py).
# Before touching anything it verifies: MANIFEST present (format operator-ai-backup/2), sha256 + size of EVERY file, no
# missing or extra files, PRAGMA integrity_check on every DB, and that the current knowledge store contains the backup's
# ledger head (same seq, same hash). It refuses legacy archives without per-file hashes, and refuses when the target holds
# databases the archive does not know about. Replaced files are kept as <name>.pre_restore_<ts>. Stop the server first.
# Usage: scripts/restore.sh ARCHIVE.tgz [--check] [--keep-extra] [--allow-ks-mismatch] [--allow-no-ks]
#   --check: verify + list schema versions only, change nothing
# Env: OPERATOR_DATA_DIR (default <repo>/data), OPERATOR_KNOWLEDGE_STORE (default <repo>/data/knowledge_store), OPERATOR_PY.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"
PY="${OPERATOR_PY:-}"
for c in "$ROOT/.venv/bin/python" "$ROOT/.venv/Scripts/python.exe" python3 python; do
  [ -n "$PY" ] && break; command -v "$c" >/dev/null 2>&1 && "$c" -c '' >/dev/null 2>&1 && PY="$c"
done
[ -f "${1:-}" ] || { echo "no such backup: ${1:-}"; exit 1; }
arc="$1"; shift
exec "$PY" "$ROOT/scripts/state_backup.py" restore "$arc" --data "$DATA" "$@"
