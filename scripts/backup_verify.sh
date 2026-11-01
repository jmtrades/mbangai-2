#!/usr/bin/env bash
# Verify the newest (or given) backup archive: it unpacks, and every SQLite DB inside passes PRAGMA integrity_check.
# Read-only on the archive; unpacks to a private temp dir that is removed afterwards. Exit 1 on any problem.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"
f="${1:-$(ls -1t "$BK"/data_*.tgz 2>/dev/null | head -1)}"; [ -n "$f" ] && [ -f "$f" ] || { echo "no backup found in $BK"; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
tar xzf "$f" -C "$tmp"
python3 - "$tmp" "$f" <<'PY'
import sqlite3, glob, os, sys
root, name = sys.argv[1], sys.argv[2]; bad = []; n = 0
for p in glob.glob(os.path.join(root, "**", "*.db"), recursive=True):
    n += 1
    try:
        r = sqlite3.connect(f"file:{p}?mode=ro", uri=True).execute("PRAGMA integrity_check").fetchone()[0]
        if r != "ok": bad.append((os.path.relpath(p, root), r))
    except Exception as e: bad.append((os.path.relpath(p, root), str(e)))
if not os.path.exists(os.path.join(root, "operator.db")): bad.append(("operator.db", "missing"))
print(f"{os.path.basename(name)}: {n} database(s), {len(bad)} problem(s)")
for b in bad: print("  BAD", *b)
sys.exit(1 if bad else 0)
PY
