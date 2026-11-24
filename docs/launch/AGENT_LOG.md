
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
