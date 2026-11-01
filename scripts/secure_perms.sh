#!/usr/bin/env bash
# Owner-only permissions on the app's data (audit fix, 1 Nov 2026): every directory under data/ and backups/ -> 0700, every SQLite
# file (*.db, *.db-wal, *.db-shm, *.sqlite*) -> 0600. Only touches files owned by the current user; idempotent; prints a summary.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
me=$(id -u); nd=0; nf=0
for top in data backups; do
  [ -d "$top" ] || continue
  nd=$((nd + $(find "$top" -xdev -type d -uid "$me" ! -perm 0700 -print -exec chmod 0700 {} + | wc -l)))
  nf=$((nf + $(find "$top" -xdev -type f -uid "$me" \( -name '*.db' -o -name '*.db-wal' -o -name '*.db-shm' -o -name '*.sqlite*' \) ! -perm 0600 -print -exec chmod 0600 {} + | wc -l)))
done
left=$(find data backups -xdev \( -type d ! -perm 0700 -o -type f \( -name '*.db' -o -name '*.db-wal' -o -name '*.db-shm' \) ! -perm 0600 \) 2>/dev/null | wc -l)
echo "secure_perms: $nd dir(s) -> 0700, $nf db file(s) -> 0600, $left still open (not ours)"
