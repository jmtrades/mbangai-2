# MBang AI launch day → 100%: progress log
Queue: docs/launch/_private/LAUNCH_DAY_MASTER_20261126.md (gitignored copy of LAUNCH_DAY_MASTER_PROMPT_20261126.txt; never committed). It sits on top of v5 and the 67849aa4 corrections.
Branch: windows-local-setup (claude/operator-ai-100 merged in at 55822537). Last update: 2026-11-26 session 13.
Live: 67849aa4 (unchanged; nothing deployed in session 13). Not pushed to master. First allowed window: 27 Nov 00:00-05:45 London.
Next action: read ../hx_out0..3.txt (FULL suite at ce3e84ea, 647 files, 4 streams, started 26 Nov session 13; "ALONE DONE" x4 = finished), re-run every red alone at 67849aa4 to sort mine from baseline, fix mine, then deploy Window A in the window by section 8 of the launch file.

## Phase 0 (soft-launch cut line): one row per item
"PASS in code" = its tests are green when the file is run alone. Nothing below is PASS on live: nothing is deployed.
| Item | Status | Tests | Notes |
|---|---|---|---|
| P0-01 note repeats the banned step | PASS in code (74f8e6e8) | test_member_memory_context, test_meaning_stream, test_N_group_v4 | skipped this session: already done |
| P0-02 render from a supplied script | PASS in code (74f8e6e8) | test_B5 | skipped: already done |
| P0-03 test pinned old source text | PASS in code (74f8e6e8) | test_master_final_c16 | skipped: already done; listed under Tests corrected |
| P0-04 older reds | PASS in code (2151de7b): full suite 653 files, 8,317 passed, 0 failed, 0 timeouts, 99 skipped | ../lx_out0..3.txt | Windows only. 11 Windows-only skipif; Linux run dropped by Ramsey 27 Nov, so those 11 run nowhere |
| P0-05 5 files slow under load | 4-stream run clean at 2151de7b (no timeout; test_robustness split per role); 2-stream run: see HANDOFF_AP top | ../lx_out*, ../mx_out* | open until the 2-stream result is read |
| P0-06 CI | code done (workflow: one file per process, 300 s cap, web verify job, lint job) | - | never run: BLOCKED-OWNER GitHub billing |
| P0-07 lint | PASS in code (ce3e84ea) | test_p0_07_loop_closures (3) | ruff command = 0; 2 real closure bugs fixed |
| P0-08 pickle index | PASS in code (ce3e84ea) | test_p0_08_index_no_pickle (27) | live box migrates only if it has a pickle and no pack |
| P0-09 CSRF | PASS in code (ce3e84ea) | test_p0_09_csrf (42) | open tabs from before the deploy must refresh once |
| P0-10 HSTS includeSubDomains | PASS in code (ce3e84ea) | test_master_final_platform_b3 | Junior: confirm every subdomain serves HTTPS |
| P0-11 stale health | PASS in code (B3 in 74f8e6e8; leader blip in ce3e84ea) | test_B3_probes_cached_after_idle, test_p0_11_ready_leader_blip (10) | |
| P0-12 lockout as a weapon | PASS in code (74f8e6e8, 64acd678, ce3e84ea) | test_B2_lockout_known_device, test_p0_12_locked_email_link (6) | |
| P0-13 rollback tag | done | git ls-remote: rollback/2a0f1ff1-20261126-0431 | skipped: the tag was already on origin |
| P0-14 .. P0-20 (Window B) | todo | | |
| P0-21 unmerged branch | merged (55822537); G2.1 / G2.2 wiring still todo | test_review_contract, test_loom_review | |
| P0-22 .. P0-27 (Window C) | todo | | P0-22 QA logins first |
| P0-28 key rotation support, P0-29 backups + restore drill | todo (code parts) | | |
| P0-30 two-IP login limit on live | verifier | test_B2 green | |
| Phases 1-7 | todo | | old G rows below are mapped by the table in section 2 of the launch file |

## Older log (v5 groups; kept as "mapped to Px")
Branch: claude/operator-ai-100 (cut from windows-local-setup 67849aa4; Whop work stays parked on parity-20261125)
Started: 2026-11-25 19:38 Europe/London   Last update: 2026-11-26 05:40
Queue: docs/launch/_private/PASTE_INTO_CLAUDE_v5.md (gitignored copy of PASTE_INTO_CLAUDE_v5_CONTINUATION.md; never committed). It replaces PASTE_INTO_CLAUDE.md.
Live: 67849aa4 (deployed 26 Nov 04:42 GMT; /health checked 04:57 GMT)
Current group/task: G1 (G1.1 baseline at ffb2b2f8 running; G1.3 and G1.12 code done, waiting for a full run at the new head)
Next action: read ../b5_out0.txt and ../b5_out1.txt (full baseline at ffb2b2f8, started 26 Nov 04:33; resume it with the files missing from both if "ALONE DONE" is absent), give every red a T0 row, re-run each red alone, then run the full suite once more at the branch head (socket guard active) and fix whatever the guard flags; after that G1.12 owner-side names (40 files say "Junior"), then G1.4.

## Group status
| Group | % | Status | Last gate result | Live check after deploy |
|---|---|---|---|---|
| G0 deploy v4 | 100 | done | v4 gate (session 8) | PASS: /health 67849aa4, /readyz 200 0.19 s, /ready 200 0.20 s and 0.34 s after a 14 min idle, LT-62 8x401 then 429 (Retry-After 896). Signed-in checks UNTESTED: no QA login |
| G1 launch blockers | 15 | in progress | focused gate for G1.3 + G1.12: see Full-suite runs | not deployed (branch only) |
| G2 agentic core | 10 | W1.1, W1.8 done; W1.2 contract and W1.3 module only | group 1 gate, session 10 | - |
| G3 course packs | 0 | todo | - | - |
| G4 autonomy | 0 | todo | - | - |
| G5 connections | 0 | todo | - | - |
| G6 marketing assets | 0 | todo | - | - |
| G7 UI | 0 | todo | - | - |
| G8 voice | 0 | todo | - | - |
| G9 owner centre | 0 | todo | - | - |
| G10 competitor map | 0 | todo | - | - |
| G11 students | 0 | todo | - | - |
| G12 final gates | 0 | todo | - | - |

Old W rows: W0 = G1.1-G1.3, W1.2/W1.3 = G2.1/G2.2, W1.4-W1.7 = G2.3-G2.6, W2 = G10, W3 = G5, W4/W5 = G7, W6 = G8, W7 = G9, W8 = G12.

## Task ledger
| Task | Status | Tests (ids) | Files changed | Notes |
|---|---|---|---|---|
| G0 deploy 67849aa4 | done | live checks above | - | see Deploys |
| G1.1 baseline + every red green | doing | - | - | Full run of 643 files at ffb2b2f8 in ../wt_100base (two streams, ../b5_p0.txt / b5_p1.txt, output ../b5_out0.txt / b5_out1.txt, logs ../b5_logs). At 05:25: 124 files, 1 red file (test_access_and_budget: load only, 8 passed alone in 36 s). test_credits_concurrency passes alone (no double spend at this head) |
| G1.2 coaching name leak | done (non-owner roles) | tests/test_gate_names.py::test_non_owner_sweep_is_clean, tests/test_coaching.py (11) | operator_ai/brand_rule.py (member_text / member_obj), app.py (/api/coaching, /api/critique) | A student saw "MBang programme, ..." labels and a coach saw the course platform's name in titles and file folders. Non-owners now read "Programme, ..." and neutral titles |
| G1.3 socket guard | done (code); full run at head still owed | tests/test_socket_guard.py (6) | tests/conftest.py | Blocks socket.connect / connect_ex / create_connection and asyncio create_connection to any non-loopback host; a swallowed attempt still fails the test at teardown. Not yet done: tracked-file writes to the temp dir, shared-state fixes (test_schedules, test_lead_followups, acceptance_b S9) |
| G1.4 one ask one product one quote | todo | | | |
| G1.5 member routes: no platform data | todo | | | |
| G1.6 tenant isolation in connection forms | todo | | | |
| G1.7 health and switchover | todo (B3 part verified on live) | | | 502 window of the 26 Nov deploy: 04:40:42-04:42:20 (10 s polling) |
| G1.8 timing-sensitive files | todo | | | |
| G1.9 honest charges and status | todo | | | |
| G1.10 afford and buy | todo | | | |
| G1.11 SW-3..SW-12 | todo | | | |
| G1.12 brand + name gate | doing | tests/test_brand_rule_v5.py (35), tests/test_gate_names.py (12) | operator_ai/brand_rule.json, operator_ai/brand_rule.py, name_scrub.py, console.py, api_v3.py, app.py, api_mbang.py, api_v5.py, voice_agent.py, channels_ext.py, live/twilio.py, web/scripts/check.mjs, web/scripts/door-assets.mjs, web/src/views/Leads.tsx, scripts/gate_names.py, scripts/gate_names_allow.txt | Done: one shared rule; scrubber keeps "MBang AI", removes the person, fixes the misspelt brand; web checks read the same file; gate over every GET + fixture POSTs for anonymous, student, setter, closer, coach = 0 hits. NOT done: owner role (34 distinct hits: source-admin pages name the outside authors, and about 40 files say "Junior" in owner copy), member / client-viewer workspace users in the sweep, public page renders from sites / minis / vslfunnel beyond the routes, the web/dist bundle pass, web/src/lib/scrub.ts extension |
| G1.13 provider policy + readiness under tests | todo (read the baseline first) | | | |
| W1.1 calendar port | done (gated, pushed) | tests/test_calendar_port.py (17) | see session 10 | |
| W1.8 no-placeholder gate | done | tests/test_gate_no_placeholder.py (14) | | 38 allow-list entries |
| G2.1 review contract (was W1.2) | doing | tests/test_review_contract.py (25) | operator_ai/review_contract.py | the 7 review modules do not return it yet |
| G2.2 Loom review (was W1.3) | doing | tests/test_loom_review.py (7) | operator_ai/loom_review.py | not wired; STT hook missing; yt-dlp Loom pull must go |

## T0 triage table (one row per baseline failure)
Known reds from the session 8-10 gates; the fresh baseline (b5_out*) replaces this list when it finishes.
| Test id | Root cause | Fix type (code / stale test / Windows-only skip with Linux pass) | Commit |
|---|---|---|---|
| test_audit_fixes2::test_login_limiter_is_shared_across_processes | Windows: no flock / chmod 0o600 | todo | |
| test_audit_fixes2::test_backup_catchup_runs_only_when_stale | Windows only | todo | |
| test_grokparity2::test_publish_validation | OSError WinError (path) | todo | |
| test_parity_v5 x2 | todo: read | todo | |
| test_readiness_candidate::test_candidate_is_the_git_sha_of_the_running_checkout | todo: read | todo | |
| test_watchdog_policy x2, test_robustness | slow waits (N-1) | todo (G1.8) | |
| test_dr_gaps x11 | Linux desktop binaries absent on Windows | todo | |
| test_autonomy_acceptance webinar '24h before' | time-of-day dependent | todo: frozen clock (decision 10) | |
| test_acceptance_b::TestScenario9Content | order / shared state | todo | |
| test_access_and_budget x4 (b5 run) | load only: "run did not finish" while the web build and a gate ran beside the baseline; 8 passed alone | none needed; re-check in the next full run | |
| test_outgoing_paths::test_direct_senders_only_called_from_approval_hooks | new caller of .create_event (calendar_port) | stale test + code | session 10 |
| test_parity_v3::test_owner_console_kb_personality_members_queries_alerts | pinned a student reading the owner's display name "The MBang team" | stale test (v5 decision 1): a non-owner reads the product name | this session |

## Decisions (choices made without asking)
1. Branch: claude/operator-ai-100 from windows-local-setup, not from parity-20261125.
2. Push: Ramsey's session message wins over the old file's "never push": the branch is pushed after each group.
3. W1.1: the existing Google booking engine is kept; calendar_port is the single slot source and approval path.
4. Demo calendar busy blocks are seeded in code. 5. Slots are offered at least 12 hours out.
6. v5 decisions 1-10 (brand "MBang AI"; Whop, Meta lifecycle and external verifications out of scope; nav at most 9; deploys in the window only; Stripe test; stock voice; booking on approval; course packs internal; frozen clock for timing tests) are taken as given.
7. Ramsey's message of 26 Nov ("branch pushes only for that work") is narrower than v5 decision 4 and section 5.1c: v5 work is NOT deployed to master by me. Only the v4 deploy (G0) was done, on his explicit approval. Deploying the branch needs his word.
8. Socket guard: a blocked call raises RuntimeError and is also recorded, and the test fails at teardown, because product code often swallows network errors.
9. Name gate scope for "done": non-owner roles first (hard test). Owner-role hits are listed, not allow-listed.
10. A non-owner reads the owner display name only when it passes the brand rule; otherwise the product name stands in (console.member_owner_name).
11. /api/me sends the neutral feature id "assistant" instead of the internal one; the app already maps it back (App.tsx load).

## Conflicts with rules (what was not built and why)
- R5 vs privacy law: /privacy and /subprocessors name each sub-processor (the AI, voice, render and email vendors). A sub-processor list has to name them, so both pages are on the name gate's allow-list with that reason. For Junior: confirm, or say how the list should read.
- R5 vs the owner's source admin: owner-only pages (/api/owner/kb, /api/kb, /api/owner/attribution/sources, /api/live/logins) show who each library source is by name, and the owner setting show_source_names exists for exactly this. R5 says owner routes are not exempt from people names. Not changed yet; for Junior: should the owner still see source authors' names?
- /openapi.json is reachable on a local dev host and lists internal docstrings; it is 404 on mbangai.com. On the allow-list with that reason.

## Deploys
| Time (London) | Rollback tag | Sha | Checks |
|---|---|---|---|
| 26 Nov 2026 04:31 push, live 04:42:31 | rollback/2a0f1ff1-20261126-0431 | 67849aa4 (v4 B1-B5, N-5..N-9) | 502 from 04:40:42 to 04:42:20; /health 67849aa4; /readyz 200 0.19 s; /ready 200 0.20 s, 0.34 s after 14 min idle; /api/health 200 0.26 s; LT-62 anonymous PASS (8x401, then 429 Retry-After 896, throwaway username); signed-in smoke UNTESTED: no QA login |

## Full-suite runs (timestamp, summary line, log path)
- 2026-11-25 20:20 baseline at 67849aa4: paused at 48 of 641 files.
- 2026-11-25 group 1 gate: 130 related files alone; only baseline reds.
- 2026-11-26 04:33 baseline at ffb2b2f8, 643 files, two streams: running (../b5_out0.txt, ../b5_out1.txt).
- 2026-11-26 05:30 focused gate for G1.3 + G1.12, 47 related files alone: see HANDOFF_AP top.
