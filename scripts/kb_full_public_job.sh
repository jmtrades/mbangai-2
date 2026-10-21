#!/usr/bin/env bash
# 21 Oct "full data" lane (one worker, throttled): Haynes blog->video map, then the rest of the Haynes site (new + missing pages),
# then promote under the shared KB lock. Log: data/logs/kb_full_public.log
cd "$(dirname "$0")/.."; . scripts/throttle.sh; LOG=data/logs/kb_full_public.log
exec 6>data/kb_full_public.lock; flock -n 6 || { echo "$(date -Is) already running" >> "$LOG"; exit 0; }
echo "$(date -Is) start" >> "$LOG"
wait_resources 2>>"$LOG"; PYTHONPATH=. heavy .venv/bin/python scripts/haynes_video_map.py >> "$LOG" 2>&1
wait_resources 2>>"$LOG"; PYTHONPATH=. heavy .venv/bin/python scripts/kb_ingest.py ref_ads_funnels_web --limit 2000 --sleep 10 >> "$LOG" 2>&1
( exec 9>data/kb_kajabi.lock; flock 9; PYTHONPATH=. heavy .venv/bin/python scripts/kb_build.py --with-third-party >> "$LOG" 2>&1 )
echo "$(date -Is) done" >> "$LOG"
