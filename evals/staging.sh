#!/usr/bin/env bash
# Per-lane STAGING data dir for evals.   evals/staging.sh copy <lane> | purge <lane> | path <lane>
#   copy : lean copy of LIVE data -> /workspace/stage-<lane> (chmod 700: it holds vault secrets). Reads live read-only (sqlite online
#          backup). No backups/creatives/logs/public_prod/knowledge_store; only index/embedding files touched in the last 2 days
#          (copied, never hardlinked: embeddings are rewritten in place). The knowledge store view + KB are read from live, read-only.
#   purge: delete the staging dir (do this when the lane's evals are done).
set -euo pipefail
cmd=${1:?copy|purge|path}; lane=${2:?lane}; [[ $lane =~ ^[a-z0-9-]{2,24}$ ]] || { echo "bad lane"; exit 2; }
S=/workspace/stage-$lane; LIVE=/workspace/operator-ai/data
case $cmd in
  path) echo $S ;;
  purge) [[ $S == /workspace/stage-* && $S != $LIVE ]] && rm -rf -- "$S" && echo "purged $S" ;;
  copy)
    rm -rf -- "$S"; mkdir -p "$S"; chmod 700 "$S"; cd $LIVE
    tar -C . --exclude=./backups --exclude=./creatives --exclude=./public_prod --exclude=./logs --exclude=./run --exclude=./knowledge_store \
      --exclude='./*.pkl' --exclude='./*.npy' --exclude='*.db' --exclude='*.db-wal' --exclude='*.db-shm' -cf - . | nice tar -C "$S" -xf -
    find . -maxdepth 1 \( -name '*.pkl' -o -name '*.npy' \) -mtime -2 -exec cp --preserve=timestamps {} "$S"/ \;
    find . -name '*.db' -not -path './backups/*' -not -path './knowledge_store/*' | while read -r f; do mkdir -p "$S/$(dirname "$f")"
      /workspace/operator-ai/.venv/bin/python -c "import sqlite3,sys; s=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" "$f" "$S/$f"; done
    mkdir -p "$S/backups" "$S/logs"; du -sh "$S" ;;
  *) echo "usage: $0 copy|purge|path <lane>"; exit 2 ;;
esac
