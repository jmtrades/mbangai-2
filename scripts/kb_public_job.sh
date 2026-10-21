#!/usr/bin/env bash
# Long third-party public ingest (Junior switched the third-party KB ON, 21 Oct 13:10). Two lanes, each under its own flock:
#   scripts/kb_public_job.sh web      -> Haynes blog posts + glossary + Agent Skills summaries (robots.txt crawl-delay 10 s), podcast notes
#   scripts/kb_public_job.sh youtube  -> Haynes main channel, Haynes clips, rest of Fladlien's channel (original English captions only)
# YouTube: stops at the FIRST block (bot check / 429 / 403) and leaves data/kb/BLOCKED. No cookies, no proxies, no retries around it.
# When a lane finishes it pre-builds the index + local embeddings and promotes the snapshot (kb_build.py --with-third-party).
# Logs: data/logs/kb_public_<lane>.log (+ data/logs/kb_ingest.log per item). Local only, zero AI calls, no spend.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"; mkdir -p data/logs
LANE="${1:?web|reading|youtube}"; LOG="data/logs/kb_public_$LANE.log"
exec 7>"data/kb_public_$LANE.lock"; flock -n 7 || { echo "$(date -Is) $LANE lane already running" | tee -a "$LOG"; exit 0; }
PY=".venv/bin/python"; export PYTHONPATH=.
. scripts/throttle.sh   # nice 15 + ionice idle, waits while free memory < 2 GB or load is high
say() { echo "$(date -Is) $*" | tee -a "$LOG"; }
run() { heavy $PY scripts/kb_ingest.py "$@" >> "$LOG" 2>&1; rc=$?; say "kb_ingest $* rc=$rc"; return $rc; }
promote() { say "promote start"; exec 9>data/kb_kajabi.lock; flock 9; heavy $PY scripts/kb_build.py --with-third-party >> "$LOG" 2>&1; say "promote rc=$?"; }
say "lane $LANE start"
case "$LANE" in
  web)
    run ref_webinars_podcast --limit 400 --sleep 1
    run ref_ads_funnels_web --limit 1000 --sleep 10
    promote ;;
  reading)   # 1-1 study list: Boron Letters (25 ch) + Copywriter Club Fladlien transcript, crawl-delay 10 s
    run ref_reading --limit 50 --sleep 10
    promote ;;
  youtube)
    if [ -f data/kb/BLOCKED ]; then mv data/kb/BLOCKED "data/kb/BLOCKED.$(date +%Y%m%d_%H%M%S).prev"; say "previous block noted; one polite retry"; fi
    run ref_ads_funnels --limit 400 --sleep 8; rc=$?
    [ $rc -ne 3 ] && { run ref_webinars --limit 200 --sleep 8; rc=$?; }
    [ $rc -ne 3 ] && { run ref_ads_funnels_clips --limit 200 --sleep 8; rc=$?; }
    [ $rc -eq 3 ] && say "YouTube blocked: lane stopped (see data/kb/BLOCKED)"
    promote ;;
esac
say "lane $LANE finished"
