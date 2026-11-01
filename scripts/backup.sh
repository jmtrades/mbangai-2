#!/usr/bin/env bash
# Snapshot the data dir databases (SQLite online backup, consistent while the app runs): operator.db plus every tenant DB
# under tenants/ (registry + per-tenant). Keeps the newest 20. Archives are created 0600 (they hold user data).
# Also copies the small member-content dirs (funnel pages, deliverable files, uploads, video ads, invites, playbooks,
# schedules, render job state, per-tenant kb/schedules). Never any secrets/ dir.
# Not included on purpose: creatives/files (large re-renderable media), demo.db (re-seeded), search caches (rebuilt), secrets (re-enter keys; never copied around).
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
DATA="${OPERATOR_DATA_DIR:-$ROOT/data}"; BK="${OPERATOR_BACKUP_DIR:-$ROOT/backups}"
PY="${OPERATOR_PY:-$ROOT/.venv/bin/python}"; [ -x "$PY" ] || PY=python3
mkdir -p "$BK"; ts=$(date +%Y%m%d_%H%M%S_%N | cut -c1-19); tmp=$(mktemp -d)
"$PY" - "$DATA" "$tmp" <<'PY'
import sqlite3, sys, os, glob
data, out = sys.argv[1], sys.argv[2]
dbs = [os.path.join(data, "operator.db")] + sorted(glob.glob(os.path.join(data, "tenants", "**", "*.db"), recursive=True))
n = 0
for src in dbs:
    if not os.path.exists(src): continue
    dst = os.path.join(out, os.path.relpath(src, data)); os.makedirs(os.path.dirname(dst), exist_ok=True)
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True); b = sqlite3.connect(dst); a.backup(b); b.close(); a.close(); n += 1
print(f"{n} database(s)", file=sys.stderr)
import shutil
keep = ["sites", "deliverable_files", "agent_uploads", "video_ads", "invites", "playbooks", "schedules",
        "creatives/live_jobs.json", "creatives/queue.json"]
keep += [os.path.relpath(d, data) for d in sorted(glob.glob(os.path.join(data, "tenants", "*", "kb")) + glob.glob(os.path.join(data, "tenants", "*", "schedules")))]
skip = shutil.ignore_patterns("secrets", "*.key", "*.pem", "secrets.env")
f = 0
for rel in keep:
    src = os.path.join(data, rel); dst = os.path.join(out, rel)
    if not os.path.exists(src) or os.path.islink(src): continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.isdir(src): shutil.copytree(src, dst, ignore=skip, symlinks=True)
    else: shutil.copy2(src, dst)
    f += 1
print(f"{f} file set(s)", file=sys.stderr)
PY
tar czf "$BK/data_$ts.tgz" -C "$tmp" . && rm -rf "$tmp"
ls -1t "$BK"/data_*.tgz | tail -n +21 | xargs -r rm --
echo "$(date -Is) backup $BK/data_$ts.tgz"
