#!/usr/bin/env bash
# Pick up new/changed Kajabi batches every 10 min (idempotent; unchanged files are skipped). Ingest only: it never promotes
# a snapshot to the live app (run scripts/kb_build.py for that). Stop with: pkill -f kb_watch_kajabi.sh
cd "$(dirname "$0")/.."
while true; do
  PYTHONPATH=. .venv/bin/python scripts/kb_ingest_kajabi.py | sed "s/^/$(date '+%F %T') /" >> data/logs/kb_kajabi.log 2>&1
  sleep 600
done
