#!/usr/bin/env bash
# Runs the pytest suite ONE FILE AT A TIME (the whole suite in one process OOMs the box: every file loads the KB index).
# Usage: scripts/test_all.sh [files...]  -> per-file summary in qa/test_by_file.txt (full logs in qa/test_logs/), exit 1 if any file fails.
cd "$(dirname "$0")/.."
OUT=qa/test_by_file.txt; mkdir -p qa/test_logs; : > "$OUT"; rc=0
FILES=("$@"); [ ${#FILES[@]} -eq 0 ] && FILES=(tests/test_*.py)
for f in "${FILES[@]}"; do
  start=$(date +%s); log="qa/test_logs/$(basename "$f" .py).log"
  timeout "${OPERATOR_TEST_TIMEOUT:-1500}" .venv/bin/python -m pytest -q -p no:cacheprovider "$f" > "$log" 2>&1
  # pytest's own summary line; a native crash at interpreter exit (onnxruntime threads) can follow it and is not a test result
  res=$(grep -E '^(=+ )?[0-9]+ (passed|failed|error|skipped)|no tests ran|[0-9]+ (passed|failed)' "$log" | tail -n 1 | sed 's/=//g;s/^ *//')
  [ -z "$res" ] && res="NO SUMMARY (crash/timeout, see $log)"
  printf '%-34s %4ss  %s\n' "$(basename "$f")" "$(( $(date +%s) - start ))" "$res" | tee -a "$OUT"
  case "$res" in *failed*|*error*|NO\ SUMMARY*) rc=1;; esac
done
exit $rc
