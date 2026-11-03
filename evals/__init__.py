"""Reusable scenario-eval harness (coach1). See /workspace/launch-e2e/EVALS.md.
core.py      generic runner (JSONL checkpoint + resume, low concurrency) and report
checks.py    deterministic checks shared by every area (names, impersonation, fabricated proof, quotes, refs, copying)
<area>/      scenarios.py (generator), tier_a.py / tier_b.py / tier_c.py (run_one + score per tier)"""
