#!/usr/bin/env bash
# Clean export of this repo into the private push repo as ONE new commit on main.
# It applies the source changes since the last exported source commit (recorded as a "Source-Commit:" trailer) onto the export repo,
# so the hand-made scrubs already in the export (fictional emails/ids, README) are kept. Private, course and third-party files never
# go: they are excluded by path below, then checked again by content. Secrets are scanned with gitleaks AND trufflehog; the push
# only happens with --push and only when both scanners are clean.
# Usage: scripts/export_clean.sh [--push]
set -euo pipefail
SRC=$(cd "$(dirname "$0")/.." && pwd); DST=${EXPORT_DST:-/workspace/operator-ai-push}; TOOLS=${SCAN_TOOLS:-/home/box/tools/scan}
EXCLUDE=(data backups prospects screens research/sources 'research/haynes*' 'research/jeremy*' qa/screens qa/click qa/test_logs 'qa/*.json' 'qa/*.log' 'qa/*.txt' docs/jeremy_ai_refs pitch/preview
         'docs/eval_answers*' 'pitch/mbang_demo*' docs/VOICE_PROFILE.md docs/VOICE_EVAL.md
         operator_ai/voice_private.py scripts/voice_mine.py scripts/voice_eval.py)
cd "$SRC"; HEAD=$(git rev-parse --short HEAD)
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "source has uncommitted changes; commit first"; exit 1; }
BASE=$(git -C "$DST" log -1 --format=%B | sed -n 's/^Source-Commit: //p'); BASE=${BASE:-6db2270}
[ "$(git rev-parse "$BASE")" != "$(git rev-parse HEAD)" ] || { echo "nothing new since $BASE"; exit 0; }
[ -z "$(git -C "$DST" status --porcelain)" ] || { echo "export repo is dirty"; exit 1; }
# README.md in the export is hand-written for outside readers (no private paths); it is never patched from source.
# To update it, pass EXPORT_README=<file>: it is copied in and goes through the same content checks and scans.
SPEC=(. ":(exclude)README.md"); for e in "${EXCLUDE[@]}"; do SPEC+=(":(exclude,glob)$e" ":(exclude,glob)$e/**"); done
git diff --binary "$BASE" HEAD -- "${SPEC[@]}" > /tmp/export.patch
echo "patch: $(git diff --stat "$BASE" HEAD -- "${SPEC[@]}" | tail -1)"
cd "$DST"; git apply --3way --index /tmp/export.patch
[ -n "${EXPORT_README:-}" ] && { cp "$EXPORT_README" README.md; git add README.md; }
# content checks: excluded paths, the owner's real addresses / ad account, the owner password, course transcript ids
for e in "${EXCLUDE[@]}"; do if git ls-files -- ":(glob)$e" ":(glob)$e/**" | grep -q .; then echo "excluded path present: $e"; exit 1; fi; done
PAT="$SRC/data/export_private_patterns.txt"   # private identifiers (owner's real addresses, ad account), one regex per line; never exported
if [ -s "$PAT" ] && git grep -qIiE -f "$PAT" -- .; then echo "private identifier found in:"; git grep -lIiE -f "$PAT" -- .; exit 1; fi
for f in "$SRC/data/live_owner_password.txt" "$SRC/data/demo_password"; do
  [ -s "$f" ] && git grep -qIF -f "$f" -- . && { echo "a password value from $(basename "$f") is in the export"; exit 1; }; done
if git grep -nIE "\b[a-z0-9]{10}\.txt:[0-9]+" -- docs operator_ai >/dev/null; then echo "transcript line reference found"; git grep -lIE "\b[a-z0-9]{10}\.txt:[0-9]+" -- docs operator_ai; exit 1; fi
git -c user.name="Operator AI export" -c user.email="export@localhost" commit -q -m "${EXPORT_MSG:-Export: source changes up to $HEAD}" -m "Source-Commit: $HEAD"
echo "committed $(git rev-parse --short HEAD) on $(git branch --show-current)"
"$TOOLS/gitleaks" git --no-banner --redact -v . > /tmp/gitleaks.txt 2>&1 && GL=0 || GL=$?
"$TOOLS/trufflehog" git "file://$DST" --no-update --fail --json > /tmp/trufflehog.json 2>/tmp/trufflehog.err && TH=0 || TH=$?
"$TOOLS/trufflehog" filesystem "$DST" --no-update --fail --json --exclude-paths=<(printf '\\.git/\nnode_modules/\n') >> /tmp/trufflehog.json 2>>/tmp/trufflehog.err && TF=0 || TF=$?
echo "gitleaks rc=$GL ($(grep -c '^Finding' /tmp/gitleaks.txt || true) findings); trufflehog git rc=$TH, filesystem rc=$TF ($(grep -c . /tmp/trufflehog.json || true) findings)"
if [ "${1:-}" = "--push" ]; then
  [ "$GL$TH$TF" = "000" ] || { echo "NOT pushed: a scanner is not clean"; exit 2; }
  git push origin main && echo "pushed to $(git remote get-url origin)"
fi
