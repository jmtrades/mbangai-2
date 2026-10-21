#!/usr/bin/env bash
# Re-runs kb_podcast_job.sh (flock, throttled, one episode at a time) until every RSS episode has a transcript row. Log: data/logs/kb_podcast.log
cd "$(dirname "$0")/.."
for i in $(seq 1 20); do
  while pgrep -f "scripts/kb_podcast_job.sh" >/dev/null; do sleep 60; done
  grep -q "0 episodes to transcribe" <(tail -n 5 data/logs/kb_podcast.log) && { echo "$(date -Is) podcast: all episodes done" >> data/logs/kb_podcast.log; exit 0; }
  bash scripts/kb_podcast_job.sh
done
