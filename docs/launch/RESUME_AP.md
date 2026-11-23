# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` (top section) and the last AGENT_LOG entry. Live is still 062cbe0b: nothing after it is pushed.

## Queue (Ramsey, 23 Nov 2026 evening)
`CLAUDE_MASTER_FINAL_20261123.md` (repo root, uncommitted, 242 kB: read it in sections) is now the ONE queue. It replaces LAUNCH_TODAY,
FULL_AUTONOMY v1/v2 and MASTER_ALL; where they overlap MASTER_FINAL wins. Work it in its own order (its section 1.0), skip what is already
live and say so.

## Where it stopped (23 Nov, end of session 3, ~80% context)
Local commits on windows-local-setup, NOT pushed (oldest first):
- 9f6d822e L-01/A-01, ad96fd35 L-02, 4d102524 L-41 (grant mechanism, option B), e963a498 L-03/A-02, 8522dd32 L-04, bbd2eb3c L-05,
  540175fc L-06/L-31 (jobs part), 09abb51a L-07/L-08/L-09, 3 HANDOFF commits (= "push H", from LAUNCH_TODAY).
  A-01/A-02 are the v1 autonomy session's work, kept because their tests pass (test_A01_*, test_A02_*, test_L01_*: 13/13 on 23 Nov).
- 8b6237f2 static guard: 2 new ruff findings from push H removed (control_intent duplicate "the", office_chat unused import).
- 72646818 push H gate fixes: LaunchGrants table overflow wrapper; test_master_final_platform_b3 voice test corrected to L-09's 200.
- ef79a1fd MASTER_FINAL push group 1a: F-1..F-5 PASS in code (test_F1_signup_mail_links 8, test_F2_F5_signup_copy 7; related 27 files
  green; web verify ok). F-2 = not reproduced (copy already exact). Live checks S17-S19 UNTESTED (need the push + a controlled test inbox;
  Gmail web/iOS/Android rendering is the verifier's).

## Next, in order
1. Finish the gate for push H + 1a. A parallel per-file run at fbaa8b86 was started (scratchpad gate.sh, 7 jobs) writing
   C:/Users/ramse/mbangai/gate_fbaa8b86.txt (or .part.* files if it was cut off). In parallel it showed MANY more reds than the earlier
   sequential partial run (../gate_e963a498.txt), mostly slow files: suspect load / shared-state contention, not regressions.
   UPDATE: it finished (597 files); 63 files had reds, listed in C:/Users/ramse/mbangai/gate_fbaa8b86_red_files.txt (use it as the
   gate.sh file list: `gate.sh <wt> <out> 1 <list>` runs them one at a time).
   Re-run every red file ALONE at the newest commit (worktree ../wt_gate: `git -C ../wt_gate checkout --detach <sha>`), then the
   still-red ones alone at ../wt_base (062cbe0b). Equal red at base = baseline (L-34 / environment); red only at head = regression, fix it.
   Known baseline reds: test_parity_v5 GHL adapter, test_audit_fixes2 (2), test_backup_restore (1); test_acceptance_b scenario is a flake.
   Also rerun with the newest commit: ruff F811/B033/B006/F841/F401 must show 0 new vs base (base 221 findings), web `npm run verify`.
2. Push: rollback tag `rollback/062cbe0b-<yyyymmdd-hhmm>` on 062cbe0b, push the tag, push windows-local-setup and master (ff only).
   /health = new sha, /readyz and /ready 200 (10 signed out); live checks for F-1..F-5 (S18/S19 as far as possible without a real inbox)
   and L-01..L-09. AGENT_LOG entry (note A-01/A-02 kept, the corrected tests listed in HANDOFF).
3. MASTER_FINAL push group 1b, remaining in order: PART 4 with L-41 (section 4.2 monthly recurrence + included coaching counter,
   4.3 70/90% warnings, 4.4 tiers/packs shown, 4.6 landing numbers from the price book, PRICE_BOOK_DRAFT_20261123, tests P-01..P-12),
   then check L-01..L-09 against MASTER_FINAL's wording (L-01 wants 200 control phrasings, L-02 wants outbound_filter + migration of old
   fallback rows), then L-32, L-11, L-12, L-19, L-20, L-31 (orphan drafts), L-37, L-34. Then the Stage 1 close checklist (section 1.5).
   Property suites: `hypothesis` is NOT installed; ask Ramsey before installing, or use seeded generators in agentic_evals/.
   `codespell` is not installed either (F-2 uses a known-typo + doubled-word scan instead).
- Held: tests/test_AP08_meta_reader.py (untracked, RED by design) for L-32 / AP-08.

Same rules: failing test first, never loosen an assertion (a corrected test is named in HANDOFF); Junior's CLAUDE_*.md / .txt prompts never
committed; no git stash; don't touch data/knowledge_store (views/current shows " D": expected); Stripe TEST only; no env flips (hide in code);
never the real ad account or the real GHL location (sandbox only); synthetic "QA TEST" data only; no force-push; no secrets; LF line endings
(edit with binary IO, check staged blobs for CRLF with Python); one writer.
