# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` (top section) and the last AGENT_LOG entries. Confirm https://mbangai.com/health shows the newest pushed sha and /readyz returns 200.

Queue, in order:
1. `CLAUDE_LAUNCH_TODAY_062cbe0b_20261123.md` (top priority). Push H = Tier 1: L-01, L-02, L-41, L-03, L-04, L-05, L-06 done in code (see HANDOFF table);
   next L-07, L-08, L-09, L-32, L-11, L-12, L-19, L-20, L-31 (orphan drafts part), L-37, L-34. Then Push I (Tier 2), Push J (Tier 3).
2. `CLAUDE_FULL_AUTONOMY_062cbe0b_20261123.md`: Part A is covered by the L items (map in HANDOFF); do A-15 and anything an L item left open; then Parts B, C, D.
3. `CLAUDE_MASTER_ALL_e2faa77a_20261123.md` from Step 1 after NEW-14, skipping NEW-15/13/17/10 (= L-01/L-03/L-02/L-06); then Step 2 (LB-01 onward).

Held: tests/test_AP08_meta_reader.py (untracked, RED by design) for L-32 / AP-08.
Gate: full suite per file in ../wt_gate (scratchpad gate.sh), PYTHONUTF8=1; compare reds against a fresh worktree at the live sha (../wt_base).

Same rules: failing test first, never loosen an assertion; rollback tag `rollback/<live short sha>-<yyyymmdd-hhmm>` pushed before the push; Junior's
CLAUDE_*.md / .txt prompts never committed; no git stash; don't touch data/knowledge_store; Stripe TEST only; no env flips (hide in code); never the real
ad account or the real GHL location (sandbox only); synthetic "QA TEST" data only; no force-push; no secrets; one writer (.claude_session.lock).
