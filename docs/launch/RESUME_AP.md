# Resume prompt

## Session 15b (27 Nov 2026, about 10:00 GMT): RENDER BUILD CAUSE FOUND AND FIXED ON THE BRANCH
- 15f58089 failed at `npm run build`: door-assets.mjs reads operator_ai/brand_rule.json, absent from the Docker web stage. Fixed in
  deploy/Dockerfile + tests/test_docker_web_stage_inputs.py (HANDOFF_AP top). master is still 15f58089; live 5b679e4d.
- Ramsey: tell him before ANY master push; no deploy until Junior or he says so (a NEW go). Then window + tag + live_check as below.

## Session 15 (27 Nov 2026, 04:15 GMT on): WHERE I STOPPED
- Writer: the launch-day session again (Ramsey, 27 Nov about 04:20 GMT). `git fetch` and `git log -5` first.
- Branch windows-local-setup @ 2151de7b + docs commits, pushed. Live = 5b679e4d but origin/master = 15f58089 (session 14b below:
  pushed 00:01 GMT 27 Nov on Ramsey's "Deploy tonight", Render never switched). Get the Render build log for 15f58089 FIRST.
- Full suite at 2151de7b: 653 files, 8,317 passed, 0 failed, 0 timeouts, 99 skipped, 20 xfailed (HANDOFF_AP top). Second run (2
  streams): same sha, 653 files, 2 streams, finished 06:48 GMT (../mx_out0..1.txt): 8,317 passed, 0 failed, 0 timeouts, 99 skipped, 20 xfailed. Two clean runs in a row; P0-05 is PASS in code on Windows.
- Linux run dropped by Ramsey. WSL half-installed (restart pending); not needed unless he asks again.
- Next window (00:00-05:45 London), once Render is understood: fast-forward master to the gated head (rollback tag
  rollback/5b679e4d-20261127-0000 is already on origin), then `bash ../live_check.sh <sha>`. HSTS subdomain check not recorded as done.
- NEXT: Window B from P0-14 in LAUNCH_DAY_MASTER_PROMPT_20261126.txt (P0-22 QA logins early), then corrections leftovers (session 14).
- Gate: `bash ../regate4.sh` (4 streams) / `../regate5.sh` (2 streams); edit the sha. One file: `bash ../one.sh tests/<file>.py`.
  Never write backslashes through a bash heredoc; write helper scripts with the Write tool.

## Session 14b (27 Nov 2026, 00:00-05:00 GMT): DEPLOY PUSHED, NOT LIVE
- Ramsey said "Deploy tonight". Tag rollback/5b679e4d-20261127-0000 pushed, master fast-forwarded to 15f58089 at 00:01 GMT.
- Render never switched: /health still 5b679e4d at 04:57 GMT, no 502 at any point. No local cause found. Ask Ramsey for the
  Render Deploys status / build log of 15f58089 FIRST. Do not push master again outside 00:00-05:45 London.
- When 15f58089 (or a fix on top) is live: `bash ../live_check.sh <sha>` and fill in the Deploys row in AGENT_LOG.

## Session 14 (26 Nov 2026, 15:45 GMT on): WHERE I STOPPED
- One writer again: this (corrections) session owns operator-ai. Before anything else run `git fetch` and check `git log -5`,
  origin/master and https://mbangai.com/health: other sessions have pushed to this branch and to master twice today.
- Branch windows-local-setup @ 99e8d4cf + docs commit, pushed. Live = master = 5b679e4d (merged into the branch as e5887a63).
- Full suite at 99e8d4cf read and triaged (HANDOFF_AP top). Open: test_acceptance_b flake, 97 skips to justify, Linux run.
- NOT deployed. The deploy needs Ramsey / Junior's go for the bundle (HSTS includeSubDomains + CSRF + launch-day P0s). If given, in
  00:00-05:45 London only: tag rollback/5b679e4d-<ts>, fast-forward master, live checks listed in HANDOFF_AP top, Deploys row.
- Then: corrections leftovers (NEW-28, /api/health age, known-device gaps), then v5 G1.12 rest and G1.4 onward.
- Gate: `bash ../regate3.sh` (edit the sha; ../wt_fix, lists rebuilt each run, output ../kx_out0..3.txt). Run it only when no other
  session is running tests; re-run every red alone with `bash ../one_at.sh /c/Users/ramse/mbangai/wt_fix tests/<file>.py`.

## Session 13 (26 Nov 2026, 09:00 GMT on): WHERE I STOPPED
- Queue: LAUNCH_DAY_MASTER_PROMPT_20261126.txt (repo root, uncommitted; copy in docs/launch/_private/). It replaces the older queues.
- Branch windows-local-setup @ ce3e84ea (+ docs / CI commit). claude/operator-ai-100 is merged in. Live is still 67849aa4.
- Window A code is done in ce3e84ea (P0-04, 07, 08, 09, 10, 11, 12; P0-01..03 and P0-13 were already done). Detail: HANDOFF_AP top
  and the Phase 0 table at the top of PROGRESS_100_PERCENT.md.
- RUNNING when I stopped: FULL suite at ce3e84ea in ../wt_fix (lists ../hx_p0..3.txt, output ../hx_out0..3.txt, logs ../hx_logs).
- NEXT, in order: (1) read ../hx_out*.txt; re-run each red alone, then alone at 67849aa4 (`GIT_LFS_SKIP_SMUDGE=1 git checkout -q
  --detach 67849aa4` in ../wt_fix, copy web/dist in first) to sort mine from baseline; fix mine. (2) Second full run with 2 streams
  (P0-05). (3) In 00:00-05:45 London only: section 8 of the launch file (tag rollback/67849aa4-<ts>, fast-forward master, /health
  sha, /readyz, /ready with age_s, LT-62 smoke, `curl -sI https://mbangai.com | grep -i strict`, cross-site POST = 403), then the
  section 10 report. (4) Window B from P0-14; P0-22 (QA logins) early because it unblocks every signed-in live check.
- Linux run is BLOCKED (no WSL / Docker; CI refused for billing): ask Ramsey before installing either.
- Run one test file with the gate env: `bash ../one.sh tests/<file>.py`. Never write backslashes through a bash heredoc here.

## Session 12 (26 Nov 2026, 06:30 GMT on): WHERE I STOPPED
- Queue: CLAUDE_CORRECTIONS_67849aa4.md (repo root, uncommitted) FIRST, then v5 (docs/launch/_private/PASTE_INTO_CLAUDE_v5.md).
- Branch for the corrections: `windows-local-setup` @ 74f8e6e8 + this docs commit (LOCAL, not pushed; live is still 67849aa4). The
  main checkout is on windows-local-setup; the v5 branch `claude/operator-ai-100` @ efb6683d does NOT have these fixes yet.
- Done in 74f8e6e8 (green alone): section 1 items 1-3 (NEW-57, NEW-58, c16 test); section 2 B2 known-device way-through + owner
  alert, B3 age_s + stale ceiling, N-9 marker, Deploys table. Detail and "where I stopped in each file": HANDOFF_AP.md top.
- RUNNING when I stopped: the FULL suite at 74f8e6e8 in worktree ../wt_fix, 634 files, 4 streams, 300 s cap
  (`bash ../alone300.sh`; lists ../fx_p0..3.txt, output ../fx_out0..3.txt, logs of every non-zero file in ../fx_logs with a stack
  dump at 240 s). "ALONE DONE" at the end of each output means finished. If a stream died, re-run only its missing files.
- NEXT, in order: (1) triage every red in ../fx_out*.txt against the baseline (../b5_out0.txt, ../b5_out1.txt at ffb2b2f8, 321 of
  643 files; known: test_demo_split, test_ji07_ytdlp_gate, test_parity_v5, dr_gaps x11 Windows, audit_fixes2 x2 Windows,
  backup_restore Windows) and fix any that are mine. (2) Push windows-local-setup (branch only). (3) master ONLY 00:00-06:00
  Europe/London: push tag rollback/67849aa4-<date-time> first, fast-forward master, then /health sha, /readyz, /ready (age_s
  present), LT-62 smoke; add the row to the AGENT_LOG "Deploys" table. (4) Section 2 leftovers: the 5 files that time out under
  parallel load (stack dumps in ../fx_logs for L04, L07, SW1, a5_hosted, acceptance_b), NEW-28, forget_devices on password reset.
  (5) Merge windows-local-setup into claude/operator-ai-100, then v5: finish the baseline (the files of ../b5_p0.txt / ../b5_p1.txt
  not in the outputs, in ../wt_100base), re-run reds alone, full suite at head with the socket guard, G1.12 rest, G1.4 onward.
- Owner decisions from Junior (26 Nov): /privacy and /subprocessors may name vendors (keep the allow-list); owner-only source-admin
  pages may show outside authors' names (members, staff, client viewers never); window deploys are approved for green, gated v5 groups.
- Worktrees: ../wt_fix (this gate; remove when done), ../wt_100base (baseline at ffb2b2f8, paused at 321 files).
- Never use an inline heredoc for text with backslashes on this machine (they are halved): use Edit / Write.
## Session 11 (26 Nov 2026, 04:30-05:45 GMT): WHERE I STOPPED
- Queue: docs/launch/_private/PASTE_INTO_CLAUDE_v5.md (v5; read its sections 1-5, then PROGRESS_100_PERCENT.md "Next action").
  Branch `claude/operator-ai-100` (pushed). Live 67849aa4. Deploy owed: NO (v4 is live). The v5 branch is not deployed and must not be
  deployed without Ramsey's word ("branch pushes only").
- Done: G0 (v4 deploy + live checks, LT-62 PASS), G1.3 socket guard, G1.2 coaching name leak, G1.12 for non-owner roles (brand rule,
  scrubber, web checks, name gate at 0 hits for anonymous / student / setter / closer / coach).
- NEXT, in order: (1) G1.1: read ../b5_out0.txt + ../b5_out1.txt (baseline at ffb2b2f8; resume with the missing files if no
  "ALONE DONE"), re-run every red alone, T0 row each, fix; then one full run at the head with the socket guard on. (2) G1.12 rest:
  owner-role names (34 hits; "Junior" in about 40 files, tests pin some), member-workspace + client-viewer users in the sweep, bundle
  pass, scrub.ts. (3) G1.4, G1.5, G1.6, G1.10, then G1.7-G1.9, G1.11, G1.13, then G2.
- Worktree ../wt_100base (detached at ffb2b2f8) is in use by the baseline; remove it with `git worktree remove` when done.
- Fast loop `bash ../t1.sh tests/test_x.py`; gate `bash ../alone.sh <worktree> <out> <abs list> [logdir]`. Don't run a gate beside the
  baseline: "did not finish" reds appear under load.
- Never use an inline heredoc for text with backslashes on this machine (they are halved): use Edit / Write or a script file.

# Resume prompt

## Session 10 (25 Nov 2026, 19:38 GMT on): WHERE I STOPPED
- ONE queue now: PASTE_INTO_CLAUDE.md (repo root, uncommitted). Branch `claude/operator-ai-100` (push the branch after each group;
  never master / main; no deploys). `git switch claude/operator-ai-100` first. No stash.
- Read PROGRESS_100_PERCENT.md: its "Next action" line is where to start. HANDOFF_AP top has the detail.
- Done: W1.1 calendar port, W1.8 no-placeholder gate, W1.2 contract module, W1.3 Loom review module (63 new tests).
- NEXT, in order: (1) resume the W0 baseline (641 files, 48 done; see HANDOFF) and fix every red with a T0 triage row; W0.3 socket guard
  in tests/conftest.py. (2) W1.2 adapters: the seven review modules return / embed a ReviewResult. (3) W1.3 wiring (chat + uploads + STT
  hook; drop the yt-dlp Loom pull). (4) W1.4 check-in engine. (5) W1.5, W1.6, W1.7. Then W2 ... W8.
- v4 deploy APPROVED by Ramsey in chat at 21:14 GMT 25 Nov ("Yes, deploy v4") for the 26 Nov 00:00-06:00 London window; it was outside
  the window when he said it, so it was NOT done. In the window: rollback tag rollback/2a0f1ff1-<date-time>, push windows-local-setup
  (67849aa4) to master as a fast-forward, then /health sha, /readyz, /ready, LT-62 smoke. Confirm with Ramsey if it is a later night.
- Still owed from v4 (needs Ramsey's OK against the file's "no deploys"): the 00:00-06:00 fast-forward of master to windows-local-setup.
- Fast loop: `bash ../t1.sh tests/test_x.py` (clean env). Gate: `bash ../alone.sh <worktree> <out> <abs list>`; never run the gate and a
  baseline at once (the machine saturates: ~2 min per file).

# Resume prompt

## Session 8 (25 Nov 2026, 05:45-06:50 GMT): WHERE I STOPPED
- Queue: CLAUDE_REBUILD_MASTER_v4_20261125.md (repo root, uncommitted; copy at docs/launch/_private/REBUILD_MASTER.md, gitignored).
  It replaces ONE_PROMPT and every older queue. READ ME FIRST step 2 order. Rule: DEPLOY ONLY 00:00-06:00 Europe/London (P0-10).
- Done and gated, on windows-local-setup (CI only), NOT on master / NOT live yet: a2614e03 B1 (P0-01 go-ahead meta ref), B2 (SW-1
  username lock at 9th try), B3 (P0-07 probes cached at any age + boot warm-up), B4 (SW-2 pre-flight blocks free, Google Ads asks for
  the link), B5 (AG-30 script asks write a timed script); 4590cfdc N-5, N-7, N-8, N-9 (= LT-176 / P0-09 verify-token part); 15ad2037
  test correction.
- FIRST THING NEXT SESSION, inside 00:00-06:00 London only: rollback tag rollback/2a0f1ff1-<date-time>, fast-forward master to
  windows-local-setup, push master, then /health = new sha, /readyz, /ready, live smoke (LT-62 anon: 8x401 then 429 for one
  throwaway username from two clients; /ready after a 5+ min idle < 0.5 s). Outside that window: keep working, push the branch only.
- NEXT items, in order: P0-08 + card-aware go-ahead (vslfunnel intake card "Use defaults" must build the carded product or say
  "this needs 1,100; you have N"), P0-09 rest (strip internal refs like "esbupucpql:545-615" from /api/ops/retention/onboarding-sequence),
  P0-11, N-1, then P0-N5, P0-04, P0-12, P0-13, P1-01, P0-SEC, PART Z SW-3..SW-12, then READ ME FIRST step 3 (critic).
- Gate method unchanged (alone.sh, clean env). Worktree ../wt_v4 (branch v4-next) exists; remove it when done (`git worktree remove`).
- CRITIC: not built yet (step 3).

## Session 7 (25 Nov 2026, from 01:20 GMT): WHERE I STOPPED
- Queue: CLAUDE_ONE_PROMPT_20261125.md (repo root, uncommitted; replaces the older queue files). PART 1 section 4 order, then PART 2
  (launch master) from P0-02 on, PART Z after P0 and before P2.
- Shipped this session (all live): SW-1 (96b80820, LT-62 PASS on live), P0-02 + P0-03 receipt (7d4eadd4), SW-2 + P0-01 completion +
  P0-07 (26afd53e, live 05:01 GMT; /ready 0.22-0.27 s and /readyz 0.12 s after 20 s gaps on live).
- Last live sha: 26afd53e (+ this docs commit). Working tree clean apart from the uncommitted prompt files and knowledge_store " D".
- NEXT, in order: P0-08 (one ask, one product, one quote) together with the card-aware go-ahead ("Use defaults" on the 1,100 funnel
  card, then "go ahead", must act on that card: build the funnel or say "this needs 1,100; you have N"), P0-09, P0-11, N-1 (watchdog
  waits, robustness < 300 s), then P1 with SW-3..SW-12 and LT-61..LT-66.
- P0-10 finding: the service has a persistent disk (/data), and Render can't do zero-downtime deploys for disk-backed services (the
  old instance stops before the new one boots). Measured gaps: 02:04-02:06:22 and 04:59:30-05:01:11 GMT (~100 s). Code can only shorten
  boot (profile ks_hydration_check + startup); removing the gap needs an owner decision (accept a short window at quiet hours, or move
  state off the disk). Listed in HANDOFF as an owner item. Also: warm /api/health at startup (its first call after boot took 3.6 s).
- Not done in P0-02: upload-analysis charges (the "+30" on a photo upload turn) are not yet inside the turn budget; research via
  usage.billed actions has its own quote. Check both on live.

## Session 6 (24 Nov 2026, late): WHERE I STOPPED
- Queue: CLAUDE_LAUNCH_MASTER_20261124.md section 7, with 08_partZ.md items after P0, before P2.
- Live: 3c3b5076 (if /health shows it). Done: P0-01, P0-05, P0-04, P0-06, P0-03 (export part only).
- NEXT, in order: P0-02 (+ P0-03 receipt part), then P0c (P0-07 cold health < 1 s, P0-10 health path/graceful shutdown; owner sets
  Render health-check/zero-downtime), P0d (P0-08, P0-09), P0e (P0-11 clean-env reds), then SW-1 (blocker), then P1a.. with Part Z.
- Gate method unchanged (alone.sh below). Lists used this session are rebuilt by grep on touched modules.

# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` (top section) and the last AGENT_LOG entry.

## Session 5 (24 Nov 2026)
- Order: CLAUDE_CORRECTIONS_1181be36 + _3a6585c7 (C-01..C-24; C-25 Junior-only), then CLAUDE_DONE_FOR_YOU_AUTOPILOT_20261124.md §6.2
  from push A1 (read §1, §1Q, §2 first; DFY wins over MASTER_FINAL where they overlap), then MASTER_FINAL PART 4 4c onward.
- Corrections: all done (C-13 rides with DFY A2 / P-09; C-25 Junior). DFY: A1a shipped. NEXT, in order:
  1. A1 leftover: creative_jobs per-job copy credits (not the balance drop); see NEXT_PASS.
  2. A2 = MASTER_FINAL PART 4 4c..4f (see "PART 4 status" below: P-04/P-05, P-06/P-07, P-08/P-09(=C-13)/P-10, P-12) + AG-9, AG-13,
     NEW-56, NEW-16, NEW-45 (DFY §5.1, §5.3). Then B1.. per DFY §6.2 (§1Q quality engine first).
- DFY file: §6.2 push table at ~line 2638; §5.1 AG list at ~2155; §5.3 PART 4 at ~2433.
- WHERE I STOPPED (session 5 end, 24 Nov ~20:00 GMT, live c7d44aec):
  - CLAUDE_CORRECTIONS_1181be36.md / _3a6585c7.md: finished (C-13 moves to A2/P-09, C-25 Junior).
  - CLAUDE_DONE_FOR_YOU_AUTOPILOT_20261124.md: §6.2 row A1 done (bar the copy-credits item in NEXT_PASS); row A2 started (AG-16, 17, 31, 32
    done); next = A2's PART 4 work (§5.3 at ~2433), AG-9, AG-13, NEW-56, NEW-16, NEW-45. §1Q / §2 read only in outline.
  - CLAUDE_MASTER_FINAL_20261123.md: PART 4 4c not started (P-04 first). After PART 4: the MASTER_FINAL order below.
  - The last local commit (AGENT_LOG live lines + this section) is not pushed: ship it with the next push.

## Live (24 Nov 2026, session 5): 1b3da393 (push 1); push 2 (rollback/1b3da393-20261124-1942) adds the C group, C-12, C-24, A1a, A1b AG-10, A2 AG-16/17/31.

## Live (23 Nov 2026, session 4)
- Push H + group 1a shipped as 3a6585c7 (rollback tag rollback/062cbe0b-20261123-1745). PART 4 groups 4a+4b shipped as 1181be36
  (rollback tag rollback/3a6585c7-*). Check /health before starting: it should show 1181be36 or later.

## Queue
`CLAUDE_MASTER_FINAL_20261123.md` (repo root, uncommitted, 242 kB: read it in sections) is the ONE queue. PART 4 is at lines ~698-887.

## PART 4 status
- DONE 4a: PRICE_BOOK_DRAFT_20261123 (pb-2026-11-23a, NOT published: Junior/verifier publish it from the owner screen),
  price_book.margin_table() + worst_credit_usd(). Tests P-01, P-11 = tests/test_pb_20261123a.py.
- DONE 4b: monthly recurring grants (credit_grants recurrence, credit_grant_cycles, applies_to programme_members, TEMPLATES
  "free_monthly_allowance", exposure worst_case_usd, GET /api/owner/credit-grants/templates, LaunchGrants.tsx repeats + template).
  Tests P-02, P-03 = tests/test_pb_grant_monthly.py.
- NEXT, in order (push after each group passes; don't stack):
  4c P-04 included coaching counter (price book included_actions, checked in credits.require(); 0 charged under the cap, ledger
     "included", quote says "Included: N of M left this month"; free_open key for non-programme free members) + P-05 control/reads free
     at 0 (mostly L-01; add the Autopilot read/diagnose + kill switch cases).
  4d P-06 warnings at 70%/90% used (banner once per cycle, 90% banner + one email, idempotent per member/cycle/threshold, never an
     approval card; current code has low_balance_pcts + credit_wallet.warned_cycle) + P-07 upgrade suggestions (4.4 triggers only).
  4e P-08 checkout test mode only; P-09 landing numbers from the book (scripts/export_price_book.py + prerender-door.mjs, no literal
     numbers in web/src/door/Landing.tsx; copy in 4.6); P-10 /pricing matches the book.
  4f P-12 property suite with hypothesis (installed in .venv: hypothesis 6.122.3, approved by Ramsey; add it to the dev/test
     requirements file, not requirements.lock for prod).
  Then MASTER_FINAL order: L-01..L-09 vs MASTER_FINAL wording (L-01 200 phrasings, L-02 outbound_filter + migration), L-32, L-11, L-12,
  L-19, L-20, L-31 orphan drafts, L-37, L-34, then Stage 1 close checklist (section 1.5).

## Gate method (this machine)
- scratchpad alone.sh (copy below) runs each file alone, sequential, 600 s cap, clean env with OPERATOR_KNOWLEDGE_STORE pointed at the
  main checkout. The parallel gate.sh WITHOUT that env made test_core / test_v2 / kb files fail (corpus 0): don't use it.
- Per group: run the new tests + every test file that imports the touched modules, alone; web `npm run verify` (it bans the brand name
  in UI code); ruff F811/B033/B006/F841/F401/F821/E9 on touched files; scripts/secret_scan.py --cached; staged blobs LF.
- Known baseline reds (equal at 062cbe0b): see HANDOFF_AP top. test_robustness times out at 600 s at base too.
- Some working-tree files are CRLF while the index is LF (630 files; git doesn't show them modified). When editing one, normalise to LF.
- Python open(path, "wb") on a test file once failed with Errno 22 (lock); the Edit tool worked.

alone.sh (copy at C:/Users/ramse/mbangai/alone.sh): `bash alone.sh <worktree> <outfile> <abs filelist> [logdir]` (the list path must be absolute: the script cd's first).

Same rules: failing test first, never loosen an assertion (a corrected test is named in HANDOFF); Junior's CLAUDE_*.md / .txt prompts never
committed; no git stash; don't touch data/knowledge_store (views/current shows " D": expected); Stripe TEST only; no env flips (hide in code);
never the real ad account or the real GHL location (sandbox only); synthetic "QA TEST" data only; no force-push; no secrets; LF line endings;
one writer. Rollback tag before each push.
