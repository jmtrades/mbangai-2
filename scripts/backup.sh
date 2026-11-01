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
dbs = [os.path.join(data, "operator.db")] + sorted(glob.glob(os.path.join(data, "tenants", "**", "*.db"), recursive=True)) + sorted(glob.glob(os.path.join(data, "domains", "*.db")))
n = 0
for src in dbs:
    if not os.path.exists(src): continue
    dst = os.path.join(out, os.path.relpath(src, data)); os.makedirs(os.path.dirname(dst), exist_ok=True)
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True); b = sqlite3.connect(dst); a.backup(b); b.close(); a.close(); n += 1
print(f"{n} database(s)", file=sys.stderr)
import shutil
keep = ["sites", "deliverable_files", "agent_uploads", "uploads", "video_ads", "invites", "playbooks", "schedules", "agent_memory", "kb", "catalog",
        "creatives/live_jobs.json", "creatives/queue.json"]   # domains-v1: + agent_memory, kb sources, uploads, catalog (see docs/DATA_LAYER.md)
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
# read-only course corpora: a copy travels in every archive (the originals are never written)
import hashlib, json, time
tx = os.environ.get("OPERATOR_TRANSCRIPTS", "/workspace/course/transcripts"); sp = os.environ.get("OPERATOR_SOPS", "/workspace/sops")
for name, src in (("course_transcripts", tx), ("sops", sp)):
    if os.path.isdir(src): shutil.copytree(src, os.path.join(out, "_corpus", name), ignore=skip)
# manifest: what is in this archive + checksums, so verify/restore can prove it
man = {"created": time.time(), "databases": {}, "file_sets": keep, "corpus": {}}
for p in glob.glob(os.path.join(out, "**", "*.db"), recursive=True):
    man["databases"][os.path.relpath(p, out)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
for name in ("course_transcripts", "sops"):
    root = os.path.join(out, "_corpus", name); fs = sorted(glob.glob(os.path.join(root, "**", "*"), recursive=True)) if os.path.isdir(root) else []
    man["corpus"][name] = len([x for x in fs if os.path.isfile(x)])
idx = sorted(glob.glob(os.path.join(data, "index_*.pkl")), key=os.path.getmtime)
man["kb_index"] = {"newest": os.path.basename(idx[-1]) if idx else None, "note": "derived; rebuilt from course + SOPs + kb sources, not archived"}
open(os.path.join(out, "MANIFEST.json"), "w").write(json.dumps(man, indent=1))
PY
tar czf "$BK/data_$ts.tgz" -C "$tmp" . && rm -rf "$tmp"
"$PY" "$ROOT/scripts/backup_retention.py" "$BK" || ls -1t "$BK"/data_*.tgz | tail -n +21 | xargs -r rm --   # GFS retention (docs/DATA_LAYER.md); old keep-20 rule as fallback
echo "$(date -Is) backup $BK/data_$ts.tgz"
