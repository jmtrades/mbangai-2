# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` (top section) and the last AGENT_LOG entries. Live is still 062cbe0b: nothing from LAUNCH_TODAY is pushed yet.

## Where it stopped (23 Nov, end of session 2)
- Local commits on windows-local-setup, not pushed: 9f6d822e L-01/A-01, ad96fd35 L-02, 4d102524 L-41, e963a498 L-03/A-02 (the v1 autonomy
  session's A-02 work, committed on purpose as its own commit), 8522dd32 L-04, bbd2eb3c L-05, 540175fc L-06/L-31, 09abb51a L-07/L-08/L-09.
- CLAUDE_LAUNCH_TODAY_062cbe0b_20261123.md: Tier 1 done in code through L-09 (+ L-41, + the jobs part of L-31). NEXT: L-32, then L-11, L-12,
  L-19, L-20, L-31 (orphan "drafts" with no deliverable), L-37, L-34. Then Push I (Tier 2), Push J (Tier 3).
- Push H is NOT done. Do it first:
  1. Gate at the newest commit: worktree ../wt_gate (`git -C ../wt_gate checkout --detach <sha>`), run scratchpad gate.sh (per file, PYTHONUTF8=1,
     OPERATOR_DISABLE_LLM=1, OPERATOR_SECRETS_FILE=/nonexistent); it takes hours (589 files): run it in the background.
     A partial gate at e963a498 (../gate_e963a498.txt) had reds in test_acceptance_b (one scenario, order-dependent: passes alone, also at
     062cbe0b), test_audit_fixes2 (login limiter across processes, backup catch-up) and test_backup_restore (subprocess). Compare each red with
     ../wt_base (062cbe0b): equal at base = baseline red (L-34 owns the environment reds), not a regression.
     Already checked: test_acceptance_b full file passes at 09abb51a (72/72) and at 062cbe0b, so its earlier red is a flake;
     test_parity_v5::test_ghl_live_adapter_against_fake_transport is red at 062cbe0b too (needs OPERATOR_TEST_GHL_LOCATION_ID): baseline.
  2. web `npm run verify`; ruff F811/B033/B006/F841/F401 on changed files = 0 new.
  3. Rollback tag `rollback/062cbe0b-<yyyymmdd-hhmm>` on 062cbe0b, push the tag, then push windows-local-setup and master (fast-forward only).
  4. Check https://mbangai.com/health shows the new sha, /readyz and /ready 200; then the LAUNCH_TODAY "check on live" lines for L-01..L-09.
  5. AGENT_LOG entry: say A-02 came from the v1 autonomy session and was committed on purpose (e963a498); list the corrected tests (HANDOFF).
- CLAUDE_FULL_AUTONOMY_v2_20261123.md (replaces CLAUDE_FULL_AUTONOMY_062cbe0b, which is to be ignored, per Ramsey 23 Nov): not started.
  Skip anything LAUNCH_TODAY already covered. Only old-file work done: A-01 and A-02 (by the v1 autonomy session, committed as 9f6d822e and
  e963a498); check those two against v2 and redo only what v2 changes. The Part A to L-item map in HANDOFF was made from the old file:
  re-check it against v2 before relying on it.
- CLAUDE_MASTER_ALL_e2faa77a_20261123.md: not resumed. Pick up at Step 1 after NEW-14, skipping NEW-15/13/17/10 (= L-01/L-03/L-02/L-06).
- Held: tests/test_AP08_meta_reader.py (untracked, RED by design) for L-32 / AP-08.
- .claude_session.lock was written by the v1 autonomy session; it is idle. Keep or remove; it is not committed.

Same rules: failing test first, never loosen an assertion (a corrected test is named in HANDOFF); Junior's CLAUDE_*.md / .txt prompts never
committed; no git stash; don't touch data/knowledge_store (views/current shows " D": expected); Stripe TEST only; no env flips (hide in code);
never the real ad account or the real GHL location (sandbox only); synthetic "QA TEST" data only; no force-push; no secrets; LF line endings
(check the staged diff for CRLF with Python, `grep -c $''` miscounts in Git Bash); one writer.
