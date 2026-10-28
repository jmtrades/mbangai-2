#!/usr/bin/env bash
# Background KB ingestion: first batch per creator (webinar/funnel topics first), then the rest at a slower pace.
# Stops at the first block (exit 3) and leaves data/kb/BLOCKED. Local only: subtitles + public pages, no AI calls.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=".venv/bin/python"; export PYTHONPATH=.
. scripts/throttle.sh
run() { heavy $PY scripts/kb_ingest.py "$@"; rc=$?; if [ $rc -eq 3 ]; then echo "blocked; job stopped"; exit 3; fi; }
# batch 1
run owner_public --limit 60 --sleep 5
run ref_webinars --limit 10 --sleep 4
run ref_ads_funnels --limit 40 --sleep 4
run ref_ads_funnels_web --limit 30 --sleep 10
# batch 2 (continuation, slower)
if [ "${KB_CONTINUE:-1}" = "1" ]; then
  run ref_webinars --limit 200 --sleep 8
  run ref_ads_funnels --limit 300 --sleep 8
  run ref_ads_funnels_web --limit 120 --sleep 10
fi
echo "kb ingest job finished $(date '+%F %T')"
