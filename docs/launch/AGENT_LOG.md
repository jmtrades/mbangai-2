
## Deploys
| Sha live | Rollback tag (on origin) | Push to master | 502 window (GMT) | Live at | Checks |
|---|---|---|---|---|---|
| 67849aa4 (v4 B1-B5, N-5..N-9) | rollback/2a0f1ff1-20261126-0431 | 26 Nov 2026 04:31 | 04:40:42-04:42:20 | 04:42:31 | /health 67849aa4; /readyz 200 0.19 s; /ready 200 0.20 s (0.34 s after 14 min idle); /api/health 200 0.26 s; LT-62 anonymous 8x401 then 429 |
| NOT LIVE: 15f58089 pushed, Render never switched (live stayed 5b679e4d) | rollback/5b679e4d-20261127-0000 | 27 Nov 2026 00:01 | none seen (polled every 5 s, 00:01-04:57) | never | Ramsey approved the bundle in chat 26 Nov. /health 5b679e4d throughout; /readyz, /ready, /api/health 200 about 0.2 s on the old code. No local cause found (lockfiles + Dockerfile unchanged, image inputs present, web build green, no import-case mismatch). Needs the Render Deploys page / build log. CAUSE (27 Nov, from Render's log + local repro): step 10 `npm run build` exit 1, door-assets.mjs reads operator_ai/brand_rule.json which the web stage never copied; fixed on the branch after 15f58089, not on master. Nothing from this push is PASS on live. |

2026-11-26 Europe/London | Claude Code | session 13: LAUNCH_DAY_MASTER_20261126 Window A on windows-local-setup (NOT deployed)
Start 09:02 GMT: /health 67849aa4, /readyz 200, /ready 200. Merged claude/operator-ai-100 as 55822537.
ce3e84ea: P0-04 (baseline reds by code or self-provisioning; 9 win32 skipif), P0-07 (ruff = 0; 2 real closure bugs in
  creative_jobs / paused_builds resume), P0-08 (index = numpy file, restricted one-time legacy read, .bak kept), P0-09 (CSRF guard:
  origin + double-submit token; web sends it; webhooks exempt), P0-10 (HSTS includeSubDomains default), P0-11 (leader heartbeat
  blip keeps the cached ready), P0-12 (reset link works while locked and marks the device). Next commit: P0-06 workflow.
Gate: each new / touched test file green alone; 26 related files green alone; web verify green; ruff 0; secret scan 0.
  FULL suite at ce3e84ea started (647 files, 4 streams): result not read at handoff. Linux run BLOCKED (no WSL / Docker; CI billing).
Skipped as already done: P0-01, P0-02, P0-03, P0-13. Live checks: none (nothing deployed). Signed-in smoke: UNTESTED, no QA login.
Verdict: nothing is ready for retest on live; Window A is ready to deploy in the window once the full suite is read and clean.

2026-11-26 Europe/London | Claude Code | session 12: CLAUDE_CORRECTIONS_67849aa4 sections 1-2 on windows-local-setup (NOT deployed: the 00:00-06:00 window had closed)
Section 1: NEW-57 (meaning_guard.step_label: the "Left out on purpose" note names the step by a label built from the member's rule,
  never the step's words), NEW-58 (chat_quote.renders_from_script; agent.creative_intent, agent_general.wants, agent_methodlab
  strong / fast / strong_text and chat_quote.asks_render all read it; a render held for its own price now says so instead of "Done."),
  item 3 test_master_final_c16 corrected under R14, item 4: the gate is the FULL suite from this push on.
Section 2: B2 known-device way-through + owner alert (auth.device_known / remember_device, cookie opai_known, listed on /cookies),
  B3 age_s + stale ceiling (app.PROBE_MAX_AGE_S 600 s, PROBE_STALE_GRACE_S 30 s), N-9 marker (practice_token_sha at provisioning).
Tests corrected under R14: tests/test_master_final_c16.py::test_chat_build_relabels_its_row (pinned an old source string) and
  tests/test_N_group_v4.py::test_N8_a_real_conflict_is_named (my own v4 assertion pinned the re-quote that NEW-57 forbids). Deleted: none.
Full suite at 74f8e6e8 (634 files, one per process, 300 s, 4 streams): 22 files red + test_robustness timeout. Each red file re-run
  alone at 67849aa4: all red there too except two that were MINE, fixed in 64acd678:
  - tests/test_ux1_auth.py (the known-device cookie was persistent with "keep me signed in" off; now a browser-session cookie then);
  - tests/test_addendum_g_sales.py g22 (rewritten member answers copied headers through a dict in 5 places, so a second Set-Cookie
    replaced the session cookie; member_surface.rebuilt() keeps every header).
  Load-only (green alone at both shas): test_acceptance_a S4, test_acceptance_b S9.
  Also 64acd678: a password reset / member removal forgets the account's known devices. 1652e6df: the boot probe warm-up never runs
  under pytest (app._boot_warm), Junior's lead on the 5 load-timeout files. In the 4-stream run none of the 5 timed out
  (L04 215 s, acceptance_b 263 s, L07 73 s, SW1 14 s, a5 1.5 s): they are slow under shared disk, not hung.
Rollback tag for the 67849aa4 deploy: it IS on origin (git ls-remote --tags origin "rollback/2a0f1ff1*" -> 2a0f1ff1). The deploy
  record was only on claude/operator-ai-100; it is in the table above now.

2026-11-24 18:20 Europe/London | Claude Code | session 5: corrections group C1 + C-02 (6c4136ca, ec11aa21), rollback/1181be36-20261124-1820
C-02..C-07, C-10, C-15 from CLAUDE_CORRECTIONS_3a6585c7/_1181be36. New tests test_C02..C07, C10, C15 (red at 3bd166dd, green here). Corrected:
  test_L02_no_fallback_outbound ("runs": 0). Gate 603 files x6 parallel: reds are baseline, red at 3bd166dd too, load-only (pass alone), or
  fixed in the next push (L01 vs C-03, f140). test_robustness times out (baseline). Web verify ok. Live checks: see the next line.
Live 18:33 GMT: /health 1b3da393 (~2 min of 502 during the switchover at 18:31-18:33), /readyz 200 (5/5), /ready 200, /healthz 200, /, /pricing,
  /robots.txt, /terms 200; signed out /api/source, /api/config, /api/owner/brief, /api/owner/credit-grants/templates, /api/autopilot/rules 401;
  live_lockdown_check 0 GAPs. NOT checked live (no QA member login): C-02 chat charge vs quote, C-03 vague goal, C-05 /ready signed in, C-10.

2026-11-24 19:42 Europe/London | Claude Code | session 5 push 2: corrections C-08..C-24, C-01, C-12, C-24, DFY A1a, A1b (AG-10 rebuild), A2 AG-16/17/31; rollback/1b3da393-20261124-1942
New tests: test_C18_C20, C22, C16, C14, C11 (50 seeded), C19, C08 (50 seeded), C09, C01, C12, C24, test_A1_no_charge_on_failure,
  test_A1b_AG10, test_A2_AG16, test_A2_AG17, test_A2_AG31 (all red before their fix). Corrected: test_L01_control_free_at_zero (C-03),
  test_launch_final_section_a + test_ship_fixes_20261115 (C-21 wording). Full gate at 3a2891c2 (603 files): reds = baseline / red at
  3bd166dd / load-only; L01 and f140 now green. Later commits gated on their related files (C-24 20 files, A1 43, AG-16 15, go-ahead 31,
  onboarding 8). AG-32 judged intended (member-scoped). New docs/launch/NEXT_PASS.md.
Live 19:53 GMT: /health c7d44aec (502 during the switchover from ~19:44), /readyz 200 5/5 (cached: 0.13-0.2 s after the first), /ready 200,
  /api/health 0.15-0.2 s warm (4.3 s first call after deploy), /healthz, /, /pricing, /terms, /subprocessors 200; POST /api/auth/link/check
  bad token 400 "That link isn't complete"; signed out /api/owner/credit-grants/health + templates, /api/owner/brief, /api/source,
  /api/config 401; live_lockdown_check 0 GAPs. NOT checked live (no QA member / owner login): signed-in chat flows (C-02/03/11/12, AG-1/10/19),
  Door link-check view, connectors list, owner Launch credits health line.

2026-11-24 23:18-23:40 Europe/London | Claude Code | session 6: LAUNCH_MASTER P0a (45065aba, rollback/c7d44aec-20261124-2318) + P0b (3c3b5076, rollback/45065aba-20261124-2329)
P0-01 AG-10b, P0-05 AG-39, P0-03 (export part), P0-04 AG-40, P0-06 AG-35. New tests (red first): test_AG10_goahead_after_copy_build_no_rebuild,
  test_AG39_no_charge_label_matches_reason, test_AG26_render_hold_settles_and_is_on_receipt, test_AG40_copy_credits_per_job_under_parallel_jobs,
  test_AG35_ready_cache_not_served_after_leader_stale. Corrected: test_addendum_g_agent cap test (AG-39). Related files alone, clean env:
  19 + 39 + 21 files; reds all baseline (creative_gate, grokparity2, acceptance_b S11, audit_fixes2 x2, readiness_candidate). Secret scan 0.
Live: 45065aba at 23:29 GMT (no answer 23:27:25-23:28:58), 3c3b5076 at 23:40 GMT (no answer 23:38:35-23:39:53); /health, /readyz,
  /ready (cold 5.1 s then 1.6 s: P0-07 open), /healthz, /, /pricing, /terms 200; signed out /api/config, /api/owner/brief,
  /api/credits/history.csv 401. NOT checked live (no QA member login): go-ahead after copy build, no-charge labels, history.csv holds.

2026-11-25 01:20-02:10 Europe/London (GMT) | Claude Code | session 7: ONE_PROMPT_20261125 PART 1, SW-1 (96b80820) + P0-02/P0-03 receipt (7d4eadd4)
Start: /health d15112ae, /readyz 200, /ready 200 (3.2 s). Skipped as already live: AG-1, AG-10a, AG-16, AG-17, AG-19 charging, AG-31, P0-05.
SW-1: test_SW1_login_throttle (red 3/5 first). client_ip trusts True-Client-IP on Render after CF-Connecting-IP; fails-db errors reported.
  62 related files alone, clean env; reds equal at d15112ae or green on rerun. Live 01:51 GMT; LT-62 PASS on live (8x401, then 429 Retry-After 897).
P0-02 + P0-03 receipt: test_AG33_turn_total_le_quote (red 5/5 first). 85 related files alone; reds all baseline. Live 02:06:29 GMT after
  502 from ~02:04 to 02:06:22 (P0-10). Signed-in checks UNTESTED (no QA member login); signed out chat-quote 401.
Gated, not pushed yet: SW-2 + P0-01 completion (15 related files green), P0-07 (gate running).
Push 3 (26afd53e, rollback/7d4eadd4-20261125-0451): SW-2 + P0-01 completion + P0-07. Gates: 15 + 36 related files alone; reds baseline or
  load-only (acceptance_a S5 passes 3/3 alone at head and base). Live 05:01:11 GMT after 502 from 04:59:30. /ready 0.22-0.27 s, /readyz
  0.12 s after 20 s gaps; /api/health 3.6 s on its first call after boot, then 0.2 s. P0-10: Render disk service, no zero-downtime (owner).
  Stopped here at ~80% context; RESUME_AP.md session 7 has the next steps.

2026-11-25 05:45-06:50 Europe/London (GMT) | Claude Code | session 8: REBUILD_MASTER v4 step 2, B1-B5 (a2614e03) + N-5/7/8/9 (4590cfdc) + 15ad2037
Start: /health 2a0f1ff1, /readyz 200, /ready 200 (3.2 s). v4 saved to docs/launch/_private/ (gitignored).
Red first: test_B1_six_goaheads_one_build, test_SW1 B2 case, test_B3_probes_cached_after_idle, test_B4_preflight_block_costs_0,
  test_B5_script_ask_returns_script, test_N_group_v4. Gates alone, clean env: 194 + 72 related files; reds all baseline.
Pushed windows-local-setup only. NOT deployed: v4 deploy window is 00:00-06:00 London; next session deploys first (RESUME_AP s8).

2026-11-25 19:38-23:10 Europe/London (GMT) | Claude Code | session 10: PASTE_INTO_CLAUDE.md (Operator AI to 100%), W1.1 + W1.8 + W1.2/W1.3 modules (branch claude/operator-ai-100, not master)
Start: /health 200, /readyz 200, /ready 200. Branch cut from windows-local-setup 67849aa4; Whop stays on parity-20261125.
Skipped as done: W0.1 leader-lock hang, load-test output to tmp. Whop (T1) and Meta lifecycle (M1) are out of scope per the new file.
Files: operator_ai/calendar_port.py (new), review_contract.py (new), loom_review.py (new), scripts/gate_no_placeholder.py (new),
  scripts/gate_no_placeholder_allow.txt (new), agents/common.py, outreach_loop.py, goals.py, voice_agent.py, db.py, spend_guard.py,
  app.py (2 routes + calendar-book delivery text), web/src/views/Queue.tsx, PROGRESS_100_PERCENT.md (new).
Tests added (red first): tests/test_calendar_port.py 17, test_gate_no_placeholder.py 14, test_review_contract.py 25, test_loom_review.py 7.
Gate alone, clean env, 133 related files: 130 test files run. Reds caused by this work: 2, both fixed and re-run green (test_outgoing_paths: see Tests corrected; test_demo_split owner-GET marker: /api/calendar/port now says 'practice', not a demo flag). All other reds are baseline: dr_gaps x11, grokparity2 publish, parity_v5 x2, readiness_candidate, robustness TIMEOUT600, acceptance_b S9 (red in earlier baselines), and autonomy_acceptance webinar '24h before' (red on the untouched 67849aa4 worktree too).
Web: tsc -b pass, scripts/check.mjs pass (153 files). Lint: 0 new. No-placeholder gate: PASS (38 allow-list entries).
Mock / demo only: every booking in tests is on the Demo calendar; the Google adapter ran against a fake transport; nothing was sent.
Not done: W0 fresh baseline (paused at 48 of 641), W0.3 socket guard, W1.2 adapters for the 7 review modules, W1.3 wiring, W1.4-W1.7, W2-W8.
Not deployed. master untouched; the v4 fast-forward is still owed (the new file says no deploys: needs Ramsey's word).
Open questions: "MBang" banned in member text vs brand "MBang AI"; v4 deploy vs "no deploys"; voice_clone.py vs "no cloned voice".

2026-11-26 05:45 Europe/London | Claude Code | session 11: v5 G0 deployed (67849aa4, rollback/2a0f1ff1-20261126-0431); G1.3, G1.2, G1.12 (non-owner) on the branch
Deploy 04:31 push, 502 04:40:42-04:42:20, live 04:42:31: /health 67849aa4, /readyz 200 0.19 s, /ready 200 0.20 s (0.34 s after 14 min idle),
  LT-62 anonymous PASS (8x401, 429 Retry-After 896). Signed-in smoke UNTESTED (no QA login).
Branch work (not deployed): socket guard in tests/conftest.py (test_socket_guard 6); one brand rule (brand_rule.json / brand_rule.py),
  name_scrub keeps "MBang AI", web checks share the rule; scripts/gate_names.py (test_gate_names 12, test_brand_rule_v5 35); coaching /
  critique labels neutral for non-owners; eight smaller name leaks fixed at the source. Corrected: test_parity_v3 personality line.
Gate (alone.sh, clean env): 79 related test files alone (47 + 32). Reds, all known baseline: test_acceptance_b S11 (flaky / order), test_parity_v5 x2, test_dr_gaps x11 (Windows). One red was mine and is fixed: test_knowledge_store (the rule file must not live in method_data; it is operator_ai/brand_rule.json). Web verify pass. Lint equal to base. No-placeholder gate pass. Not run: the full suite at this head.

Session 14 (26 Nov, corrections session, sole writer from 15:45 GMT). Found session 13 writing the same branch; Ramsey chose this
session as owner. 77208910 classic page sends the CSRF token (P0-09 gap, red-first source test). Live had moved to 5b679e4d (member
pro renders, another session): merged as e5887a63 (api_mbang.py CRLF -> LF only), lint fix 99e8d4cf. Full suite at 99e8d4cf: 649
files, 8,150 passed, 6 failed, 6 timeouts, 97 skipped, under heavy load from another session; reds re-run alone: 5 baseline / Windows,
6 load or timing, test_acceptance_b flake NOT explained. Branch pushed. No deploy: the bundle (HSTS includeSubDomains, CSRF) waits for
the owner's go. Detail: HANDOFF_AP top.

Session 15 (27 Nov, launch-day session, writer again from about 04:20 GMT by Ramsey's word). Linux run dropped by Ramsey (WSL install
did not complete). 2151de7b, tests only: creative_gate finds ffmpeg, backup_restore passes its interpreter, test_robustness split one
role per file (was about 340 s alone), test_acceptance_b flake explained and isolated (30 s exec-hub timer leaking a suppression read
into the running test), 2 more Windows-only skips (11 in all). Full suite at 2151de7b, 653 files, 4 streams, quiet machine: 8,317
passed, 0 failed, 0 timeouts, 99 skipped, 20 xfailed. Second run (2 streams): same sha, 653 files, 2 streams, finished 06:48 GMT (../mx_out0..1.txt): 8,317 passed, 0 failed, 0 timeouts, 99 skipped, 20 xfailed. Two clean runs in a row; P0-05 is PASS in code on Windows. No deploy by this session. Found at
06:55: master is 15f58089 (session 14b push, Deploys row 2) while live is still 5b679e4d; Render build log needed. Detail: HANDOFF_AP top.

2026-11-30 Europe/London (GMT) | Claude Code | session 15: independent autonomy review of cdf49f73, items 1-4 (branch windows-local-setup, not master)
Start: origin/windows-local-setup db3f5bf5, origin/master 15f58089, live /health 5b679e4d. No other pytest running.
1 Wrong template: operator_ai/goal_jobs.py (new) gives each job its own outcome, strategy, steps, binding, criteria and evaluation, wired to
  meta_ads (spend card only), lead_followups.sweep (drafts), member_onboard.roadmap, member_journey (in-app nudge), fulfilment_state,
  weekly_report. goal_engine._classify: job words win over result words ("booked calls"); two jobs named = one question; a job with no plan
  (VSL, organic content) raises NotBuilt at intake before any row -> HTTP 422 "Not built: ...". An unknown outcome_type is 400.
2 Citations: every plan step carries cites (chunk id, doc id, neutral title, lesson/SOP, programme/library) from the pack the app answers
  from; plan.knowledge names kbpack_<sig>. goal_jobs.verify_citations fails no citation / only artifact refs (flw_...) / an id not in the pack.
  No pack on the machine: knowledge.status "unavailable", cites empty, said in the evaluation. Never builds an index.
3 needs_input: view.question (id, text, example, how to answer) and view.plan = a labelled draft (state draft_needs_input, version 0, steps
  planned), never None. q_event_start text now asks for date, time and time zone with an example. New: q_client, q_ads_budget.
4 Gates unchanged. An ads goal queues ONE meta_ads spend card after plan approval; nothing exists in the ad account until the owner approves
  that card. /api/auth/demo untouched (404).
Tests: tests/test_goal_jobs.py (new) 21 passed, including test_real_pack_* on the REAL pack here (kbpack_44108e279c24, 158,389 chunks,
  opened read-only, every cited id resolves; skips only when data/ has no pack, OPERATOR_REQUIRE_REAL_PACK=1 makes that a failure).
  Changed assertions (plan is a draft, not None, while a question is open): test_goal_scenarios (2), test_acceptance_a (1).
HTTP against a real uvicorn (temp data dir, model off, password sign-in, live pack linked read-only): 32 of 32 checks pass: 2 refusals 422
  with no goal recorded; ads / follow-ups / onboarding / accountability / fulfilment / reporting each planned and run on its own plan;
  webinar needs_input returns one question + an 11-step draft plan; qualification holds at plan approval and survives a restart; 0 sent,
  0 spend cards, 0 live actions; all 68 distinct cited chunk ids resolve in the pack.
NOT done: item 5 (A-REV / A-LOOM / A-PROSPECT with the real model). A key is in secrets.env but data/ai_ledger does not exist on this
  machine and paid calls need Ramsey's word; nothing was spent. Linux blockers (CI billing, LFS payloads, Caddy smoke, agentpc teardown) not
  touched in this session. Local pack sig is 44108e279c24 (the reviewer's box has 39705b8a4cfe; the sig includes file paths).
Honest limits: on an empty workspace most job goals end "incomplete" (no leads, no check-in, intake missing, tasks only planned): that is
  the true state, not a failure of the run. A webinar goal with no host or list still ends "incomplete: no feasible strategy" with plan None.
Not merged, not deployed.

2026-11-30 Europe/London (GMT) | Claude Code | session 16: Linux review of db3f5bf5, items 1-3 (branch windows-local-setup, not master)
Start: origin/windows-local-setup db3f5bf5, origin/master 15f58089. Session 15 was live in the main checkout (item 4, commit 03dc0521),
  so this work was done in ../wt_fix and committed on top of 03dc0521 with a temporary index (no working tree touched).
1 Backup tests: tests/test_backup_restore.py and the Linux-only tests/test_v1.py backup test leaned on the checkout's knowledge store
  (present here, absent on the reviewer's box: "backup refused: no knowledge store ledger"). They now run with their own empty store and
  OPERATOR_BACKUP_ALLOW_NO_KS=1, and restore with --allow-no-ks. scripts/backup.sh and state_backup.py are unchanged: the refusal stays.
  New test_backup_refuses_a_store_with_no_ledger: no allow = exit 1 + the reason, no archive; "0" does not allow; an archive that recorded
  no store is refused by restore and by --check without --allow-no-ks.
2 Deploy smoke: reproduced here (fresh data dir + empty store: /ready 503, index false, workers 12). deploy/smoke_local.sh now brings a
  one-document store of its own (OPERATOR_KNOWLEDGE_STORE=$TMP/ks, one SOP file); with it /ready is true in about 9 s on this machine.
  /ready itself is unchanged (still DB + index + workers). The smoke's backup step records the missing ledger on purpose and first checks
  that a backup without the allow is refused. NOT run here: no caddy and no bash-run .venv/bin on Windows, so test_deploy_smoke_local
  still skips on this machine; the Linux box has to confirm it.
3 Uploads: operator_ai/upload_guard.py (new) is a refusal list holding the EICAR test signature (built from parts: the repo never holds it
  whole). Refused with 400, nothing kept, nothing echoed, on: /api/mbang/agent/uploads (bytes before any write; text read out of a docx or
  PDF, the stored copy removed; streamed video before the probe), /api/uploads, /api/workspace/files, /api/tenant/kb/upload,
  /api/agentpc/files/upload. tests/test_upload_known_bad.py (new) 12 passed. It is NOT antivirus: only listed signatures, no archive
  unpacking beyond the upload parsers. A real scanner (clamd) is not installed or wired.
Related files alone: test_upload_known_bad 12, test_uploads_scan 2, test_backup_restore 3 + 1 skipped (POSIX mode test), test_deploy_bundle 4 +
  1 skipped (caddy), test_agentic_fixes 30, test_gate_names 12 passed.
Mistake to record: at 09:54 this session checked out db3f5bf5 in ../wt_fix 15 s after session 15's gate (regate10, rx_*) had checked out
  03dc0521 there. That gate therefore ran on db3f5bf5 plus this session's uncommitted edits, not on 03dc0521: its rx_* output is not a
  result for any commit.
Item 5 (full Windows suite on the final commit) is reported outside this file so that the gated commit is the final one.
Not merged, not deployed. container-check left on hold (billing).

2026-11-30 Europe/London (GMT) | Claude Code | session 16, part 2: full Windows suite on 0ff24da2 and the three failures it found
Full suite at 0ff24da2 (656 files, one per process, 4 streams): 4 files hit the 300 s cap under load and pass alone (test_addendum_g_reviews_credits 38,
  test_robustness_bodies_student 1, test_robustness_bodies_owner 1, test_L04_charge_le_shown 4 in 254 s); test_cm_add_c87_ub failed once under load, passes alone.
Three failures were real, all from 03dc0521 (session 15 had closed, so fixed here):
1 operator_ai/goal_jobs.py h_ads_spec read the profile with workers.get_profile directly; it now goes through member_context.profile like every generator.
2 tests/test_entry_points_wiring.py expected _classify to answer (None, "both") for two results; it now names the candidates (a list). Test updated.
3 tests/test_schema_after_db_replaced.py expected no plan while a question is open; the view now carries a draft (no version, state draft_needs_input). Test updated:
  after the restore there is still no plan version.
The full suite is run again on this commit; its result is reported outside this file. Not merged, not deployed.

2026-11-30 Europe/London (GMT) | Claude Code | session 17: Linux review of b789e869 (9 items)
Commits: e574692c (items 1-7), b046dead (scripts/e2e_http_goals.py), f962d961 (item 8), then this one.
1 Classifier: "Follow up people who enquired..." and "weekly report of enquiries..." keep their own job; inbound qualification is added only
  when qualifying is named (R_QUAL_JOB) or no other job is. Tests use the reviewer's wording.
2 Citations: every cite is checked against the pack actually opened; a plan names that pack and its signature (course-only pack: a
  fingerprint of its chunk ids, scope course_only). Cites that are not rows of that pack are dropped and counted.
3 Retry after the worker died reruns the reply (a finished turn left on the bus no longer counts as live).
4 Non-owner /api/agentpc/status and /capabilities: same states, no person name, no server path.
5 Video link: the consent question comes before any DNS lookup. Real-model chat NOT tested; nothing spent.
6 test_fixall_clients / test_ui_headless send Origin + X-CSRF-Token + session cookie; a write without the token is asserted 403. CSRF unchanged.
7 test_store_verify_without_mirror pins knowledge_store.MIRROR to a missing temp path.
8 operator_ai/shutdown.py: one stop signal; timer loops, live turns and new outbound lookups stop with the app and start again on the next
  start. Blocked calls came from client research, domain ideas, the Google connection check and a pypi probe in a test; each has an offline
  stand-in in tests/conftest.py. The net-block hook is kept and now names thread and call site. "file:443" and DNS-over-HTTPS were not
  reproduced on this machine (DoH has a stand-in).
9 LFS: no change. ks_hydration_check and test_committed_store_is_hydrated still fail on pointer files until git lfs pull.
Gate finding: earlier Windows gates set HTTPS_PROXY=127.0.0.1:9, so outbound attempts went to loopback and the hook never saw them. Gates now
  run without it (one file per process, 4 streams).
Full suite on f962d961 (657 files): no blocked-network error. test_L04_charge_le_shown and test_addendum_g_reviews_credits hit the 300 s cap
  under load and pass alone (4 in 297 s, 38 in 209 s). test_C18 failed once: the timer's job check wrote 'blocked' over a Stop that landed
  mid-check. Fixed in operator_brain.check (the write applies only while the job is still running or blocked), test added in
  tests/test_operator_brain.py; the three related files pass (21). The full suite was not run again after this one-line fix.
Left as is: with a webinar named, the classifier still drops follow-up / reporting.
Reviewer rerun: python scripts/e2e_http_goals.py --sig 39705b8a4cfe --pack-root <live data dir> --kb-dir <live data dir>/kb
Pushed to windows-local-setup only. Not merged, not deployed. Live stays 5b679e4d.

2026-11-30 Europe/London (GMT) | Claude Code | session 18: real-model review of b789e869 (R1-R13)
Reviewer ran xAI grok-4.20 on b789e869 (123 calls, full live pack). No model call and no spend from this session; every fix is tested offline.
R1 "never send without approval" / "nothing publishes without approval" is a constraint on the job: the clause is taken out before routing
   (agent_exec.task_without_approval_rule, agent.plan), so the follow-up / report / posts job runs. The rule alone gets "yes, that is how it
   works". The auto-send ask still gets the no. New chat tool followups_now: one sweep, drafts only.
R2 Goal classifier: chase / nudge / re-engage / get back to / went quiet / "enquired but didn't" are follow-ups; weekly summary / report of /
   report ... every week are reporting. "Qualify inbound enquiries" stays qualification.
R3 library_licences.allowed(): licensed by absolute prefix here or by the same store-relative path (after views/<view>/), used by
   goal_jobs.cites_for and member_method. A failed citation search is on the plan (knowledge.errors); 0 cites says why (why_uncited).
R4 mbang.render: a draft with no [S#] gets refs only where a retrieved passage states the line (tools.support_citations); with none, the
   document says "No sources cited..." under Sources. mbang.save records sources_count / uncited on every saved document.
R5 provenance: unconfirmed course material reads "Taught in the course (source unconfirmed)"; notes, summaries of outside material and
   public videos read "Reference material (outside source, not a course lesson)". The old label is gone (webinar chain too).
R6 coach.inline_refs: [S#] stay inline by default (owner workspace, programme members); markers with no citation behind them are removed.
   OPERATOR_MEMBER_CITES=0 turns them off. Buyer workspaces and voice keep source-free text. This reverses the Package 03 default.
R7/R8 operator_ai/business_fit.py: business type from the member's own words; onboarding sections and brief for a patient / member / student
   (no logins, list size, conversion rates, contract), agency hand-over lines removed from a consumer onboarding document; audience from
   the member's facts (never "business owners" for a consumer offer); first-person experience claims only from what the member supplied.
   Not verified with the model on: the brief and the deterministic nets are tested, the model's output is not.
R9 An approval rule is not a content rule (meaning_guard.is_approval_rule); the rules-only addendum no longer lists saved rules.
R10 member_context.account_currency / ad_budget_currency: ad budgets in replies and saved ads documents use the account currency (relabel).
R11 No finished creative: chat offers to make the ads and "yes" runs meta_make_run with the original ask; the goal-engine stop names it.
R12 OPERATOR_KNOWLEDGE_STORE set and OPERATOR_KB_DIR not set = read that store's KB view. Explicit OPERATOR_KB_DIR still wins;
    library health carries "why". tests/conftest.py names its own KB dir so the suite does not read the live library.
R13 operator_ai/lfs_check.py: /ready carries lfs{} and is 503 with the reason and "git lfs install && git lfs pull" when payloads are
    pointer files; startup logs it. README, deploy/README, docs/DEPLOYMENT_LINUX give both commands.
Tests: tests/test_realmodel_review_r1_r13.py (64). Three older tests follow the new R6 / R9 contract.
Full suite on edb66ba4 (regate13, one file per process): green. Two reds under load, both pass alone: test_L04_charge_le_shown
    (300 s timeout; 4 passed in 174 s alone) and test_cm_add_c87_ub::test_u02 (stop timing; 5 passed alone). Pushed to
    windows-local-setup only. Not merged, not deployed. R7 / R8 not yet re-run with the model on.

2026-12-01 Europe/London (GMT) | Claude Code | session 19: Junior's independent review of 5f971863 (16 items) (branch windows-local-setup, not master)
Commit 82dd4c07. Tests: tests/test_review_5f971863.py (58; 56 fail on 5f971863, 2 are controls), groups test_item01 .. test_item16.
1  Approval clause joined by "..." is split off; the job verb routes (follow-up sweep, content plan), never the approval FAQ.
2  goal_jobs.match: follow-ups named inside what a report covers is the report, one job.
3  Real-pack citation test takes OPERATOR_REAL_PACK_PATH; a named pack that is missing fails, never skips. Core fix was in edb66ba4.
4  Fulfilment / webinar documents: a resolving source or the visible uncited label (fixed in edb66ba4; tested with the reviewer's titles).
5  Citations carry source_type course | library | third_party and its label, through to saved documents and the Sources list.
   Judgement call: SOPs whose title page names another author are labelled third-party.
6  coach.mark_claims puts [S#] on each sentence a cited passage states. 7 / 8 business_fit: agency hand-over lines removed from a patient
   onboarding; VSL audience from the adapter; "Most X I speak to tell me" reworded. 6, 7, 8 tested at the deterministic nets only.
9 / 10 / 11 already fixed in edb66ba4; tested with the reviewer's wording.
12 showwork.fetch_page and ad_design.site_colours refuse non-http(s) schemes before any lookup or socket call.
13 NOT reproduced: test_demo_split passes here in a shared-process run of every file before it. The five endpoints are the owner answers
   that echoed absolute server paths, so the likely cause is a marker word in the run's temp / data path. They now name files by root
   (operator_ai/server_paths.py). This is an inference until the reviewer's run confirms it; the test now prints what leaked.
14 OPERATOR_KB_PACK_PATH / e2e_http_goals.py --pack-path open one built pack as-is; a signature mismatch stops before the server starts.
15 /ready carries ks_hydration (ok | pointer_files | missing_files); both deploy docs say so. 16 /api/voice/start: consent must be JSON
   true, the 400 names the field, docs/API_VOICE.md; the UI already sends it.
Full suite on 82dd4c07 (regate13, Windows, one file per process, 659 files): 8490 passed, 100 skipped, 20 xfailed, no outbound call.
   Two reds under load, both pass alone: test_L04_charge_le_shown (300 s timeout; 4 passed in 173 s alone) and
   test_acceptance_b::TestScenario10Autonomy::test_two_different_goals... (73 passed when the file is run alone).
   Pushed to windows-local-setup only. Not merged, not deployed. No model call was made; nothing here is a launch claim.
