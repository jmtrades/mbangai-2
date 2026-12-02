#!/usr/bin/env bash
# After each new packed Haynes lesson: ingest new/changed packs and promote them into the live Operator AI index.
# Incremental (course + lesson + content hash). Local CPU only; zero AI calls. Read-only on the packs repo.
# Usage: scripts/ingest_haynes.sh [--dry-run] [--no-promote]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
if [ ! -x .venv/bin/python ]; then
  echo "operator-ai .venv is missing; run scripts/ensure_venv.sh first" >&2
  exit 1
fi
exec env PYTHONPATH=. .venv/bin/python -m operator_ai.ingest_haynes "$@"
