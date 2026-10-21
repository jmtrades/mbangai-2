#!/usr/bin/env bash
# One-off clean rebuild + promote after a content-policy change (throttled, under the shared KB build lock).
cd /workspace/operator-ai
. scripts/throttle.sh
exec 9>data/kb_kajabi.lock; flock 9
echo "$(date -Is) exclusion rebuild (batch_18 part 2) start" >> data/logs/kb_exclusion.log
PYTHONPATH=. heavy .venv/bin/python scripts/kb_build.py --with-third-party >> data/logs/kb_exclusion.log 2>&1
echo "$(date -Is) exclusion rebuild (batch_18 part 2) rc=$?" >> data/logs/kb_exclusion.log
