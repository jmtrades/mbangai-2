#!/usr/bin/env bash
# Weekly DR: a --ks full archive in $OPERATOR_BACKUP_DIR/dr, a rehearsal into an isolated directory, the report kept beside the archive.
# Exit non-zero when the backup or the rehearsal fails. "full disaster recovery proven" in the report also needs the mirror reachable.
# Encrypts the archive after a passed rehearsal when OPERATOR_BACKUP_KEY_FILE is set; otherwise it stays plain, mode 0600.
# Does not copy off the host and does not write the restore_drill_*.json report the command centre alert reads (scripts/restore_drill.py does).
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
PY="${OPERATOR_PY:-$ROOT/.venv/bin/python}"
DATA="${OPERATOR_DATA_DIR:?set OPERATOR_DATA_DIR}"; BK="${OPERATOR_BACKUP_DIR:?set OPERATOR_BACKUP_DIR}"
KEEP="${OPERATOR_DR_KEEP:-4}"; [ "$KEEP" -ge 1 ] 2>/dev/null || KEEP=4
DR="$BK/dr"; WORK="$DR/tmp"
mkdir -p "$WORK"
# the staged copies are as large as the archive: they must not land in a small /tmp, and the rehearsal holds a full copy of the data
export TMPDIR="$WORK"
trap 'rm -rf "$WORK"' EXIT

ARC="$("$PY" scripts/state_backup.py backup --data "$DATA" --out "$DR" --ks full)"
echo "$(date -Is) full backup: $(basename "$ARC")"
RH="$(mktemp -d "$WORK/rehearse.XXXXXX")/rh"
rc=0; "$PY" scripts/state_backup.py rehearse "$ARC" --dest "$RH" || rc=$?
if [ -f "$RH/rehearsal.json" ]; then cp "$RH/rehearsal.json" "$DR/rehearsal_$(basename "$ARC" .tgz).json"; fi
if [ "$rc" -ne 0 ]; then echo "$(date -Is) rehearsal FAILED (exit $rc); archive kept: $(basename "$ARC")"; exit "$rc"; fi

if [ -n "${OPERATOR_BACKUP_KEY_FILE:-}" ]; then
  "$PY" scripts/state_backup.py encrypt "$ARC" --key-file "$OPERATOR_BACKUP_KEY_FILE" >/dev/null
  rm -f "$ARC"; echo "$(date -Is) encrypted: $(basename "$ARC").enc"
else
  echo "$(date -Is) not encrypted: OPERATOR_BACKUP_KEY_FILE is not set"
fi

# newest first, never the newest: only this script's own archives in its own directory
ls -1t "$DR"/data_*.tgz "$DR"/data_*.tgz.enc 2>/dev/null | tail -n +"$((KEEP + 1))" | while IFS= read -r old; do rm -f "$old"; echo "pruned $(basename "$old")"; done || true
echo "$(date -Is) weekly DR done"
