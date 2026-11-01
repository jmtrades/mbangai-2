#!/usr/bin/env bash
# Restore the databases from a backup tarball made by scripts/backup.sh (operator.db and any tenants/*.db in it).
# Every DB it replaces is kept first as <name>.pre_restore_<ts>. Stop the server first on a live system.
# Usage: scripts/restore.sh backups/data_YYYYMMDD_HHMMSS_NNN.tgz [--check]   (--check: list + integrity-check only, change nothing)
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"
PY="${OPERATOR_PY:-$ROOT/.venv/bin/python}"; [ -x "$PY" ] || PY=python3
[ -f "${1:-}" ] || { echo "no such backup: ${1:-}"; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT; tar xzf "$1" -C "$tmp"
[ -f "$tmp/operator.db" ] || { echo "backup has no operator.db"; exit 1; }
"$PY" - "$tmp" <<'PY' || { echo "integrity check FAILED; nothing restored"; exit 1; }
import sqlite3, sys, glob, os
bad = 0
for p in sorted(glob.glob(os.path.join(sys.argv[1], "**", "*.db"), recursive=True)):
    r = sqlite3.connect(p).execute("PRAGMA integrity_check").fetchone()[0]
    print(f"  {os.path.relpath(p, sys.argv[1])}: {r}"); bad += r != "ok"
sys.exit(1 if bad else 0)
PY
[ "${2:-}" = "--check" ] && { echo "check only: nothing restored"; exit 0; }
ts=$(date +%Y%m%d_%H%M%S)
( cd "$tmp" && find . -name '*.db' ) | while read -r rel; do
  rel="${rel#./}"; mkdir -p "$DATA/$(dirname "$rel")"
  [ -f "$DATA/$rel" ] && cp "$DATA/$rel" "$DATA/$rel.pre_restore_$ts"
  rm -f "$DATA/$rel-wal" "$DATA/$rel-shm"
  cp "$tmp/$rel" "$DATA/$rel"
done
# warm start: put the cached search index back if this backup recorded one and the data dir lacks it (else it rebuilds on first start)
ix=$("$PY" -c 'import json,sys; print((json.load(open(sys.argv[1])).get("kb_index") or {}).get("newest") or "")' "$tmp/MANIFEST.json" 2>/dev/null || true)
src="$(dirname "$1")/index_cache/$ix"
if [ -n "$ix" ] && [ -f "$src" ] && [ ! -f "$DATA/$ix" ]; then cp "$src" "$DATA/$ix.part" && mv "$DATA/$ix.part" "$DATA/$ix" && echo "  search index restored from cache ($ix)"; fi
echo "$(date -Is) restored $1 -> $DATA"
