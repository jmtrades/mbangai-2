#!/usr/bin/env bash
# Full application-state backup (Package 43; logic in scripts/state_backup.py, archive format operator-ai-backup/2):
#   every SQLite DB (DATA/*.db, tenants/**, domains/*, online backup while the app runs) with its schema versions,
#   tenants/ and the member-content file sets, the AI ledger, the encrypted vault files (vault.bin; the vault KEYS only
#   when OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1), and the knowledge store REFERENCE (ledger head seq+hash, ledger sha256,
#   view commit, LFS payload list, committed git pin) - never the store's content and never other secrets.
#   MANIFEST.json carries sha256 + size of every file. Archives are created 0600. GFS retention (docs/DATA_LAYER.md).
# Paths come from the environment, with documented defaults (no deployment path is assumed):
#   OPERATOR_DATA_DIR        default <repo>/data
#   OPERATOR_BACKUP_DIR      default <repo>/backups
#   OPERATOR_KNOWLEDGE_STORE default <repo>/data/knowledge_store   (backup refuses without it unless OPERATOR_BACKUP_ALLOW_NO_KS=1)
#   OPERATOR_PY              default <repo>/.venv/bin/python, then .venv/Scripts/python.exe, then python3/python
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"; BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"
PY="${OPERATOR_PY:-}"
for c in "$ROOT/.venv/bin/python" "$ROOT/.venv/Scripts/python.exe" python3 python; do
  [ -n "$PY" ] && break; command -v "$c" >/dev/null 2>&1 && "$c" -c '' >/dev/null 2>&1 && PY="$c"
done
mkdir -p "$BK"
arc=$("$PY" "$ROOT/scripts/state_backup.py" backup --data "$DATA" --out "$BK")
"$PY" "$ROOT/scripts/backup_retention.py" "$BK" || ls -1t "$BK"/data_*.tgz | tail -n +21 | xargs -r rm --   # GFS retention; old keep-20 rule as fallback
echo "$(date -Is) backup $arc"
