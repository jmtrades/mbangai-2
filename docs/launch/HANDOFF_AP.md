# Handoff (current): session 9, OPERATOR_AI_PARITY prompt (2026-11-25 afternoon, Europe/London = GMT)

- Queue: CLAUDE_OPERATOR_AI_PARITY_PROMPT.md (repo root, uncommitted), order T0 -> T1 + T1b -> M1 -> A1 (T2-T7) -> T8/T9 -> U1 -> V1 -> T10,
  then back to REBUILD_MASTER v4 (see "v4 still owed" below). Start check 16:24 GMT: /health 2a0f1ff1, /readyz 200, /ready 200.
- BRANCH: parity work is on `parity-20261125` (cut from windows-local-setup 67849aa4), pushed, NEVER merged to master by Claude: the
  parity file (rule 8 + CLAUDE_CODE_LANE.md) says Operator AI Builder verifies before any merge. windows-local-setup stays v4-only so
  the 00:00-06:00 fast-forward of master carries v4 B1-B5/N-5..N-9 and nothing from parity.
- The parity file was written against 0bda87a0 (7 Nov, 428 commits behind). Its "today" facts are stale; its inputs
  (/workspace/review/jeremy-ai/JEREMY_AI_FEATURE_INVENTORY.md, testrun/SUMMARY.md) are NOT on this machine. Baseline = our own gate.
- T0 SKIPPED as already done: leader-lock test no longer hangs (test_audit_fixes2 releases the leader, holder sleeps 30 s, readline in a
  thread with join(20)); tests write load_test output to tmp (OPERATOR_LOAD_OUT). Baseline reds = the list in the session 8 section.
- T1 DONE in code (sandbox only, nothing live): operator_ai/whop_billing.py (Standard Webhooks verify, idempotent on webhook-id,
  payment_events.provider, orders, member_billing, sweep at period end, simulate), operator_ai/members.py (grant / revoke; console's
  Stripe/mock path now calls it), routes POST /api/payments/whop/webhook, GET /api/billing/whop/config, POST .../order, GET .../return,
  POST .../analytics, GET /billing/checkout, GET /billing/return, POST /api/owner/members/simulate-whop; settings BOX_ONLY
  live_whop_enabled + live_whop_approval; console.members() shows provider/plan/billing_status/renews_at and the Whop status line;
  web/src/components/WhopCheckout.tsx + web/src/door/BillingReturn.tsx + web/src/whop-elements.d.ts (type shim).
  Tests: tests/test_whop_billing.py (26).
- T1 OPEN: (1) `npm install @whop/elements-react @whop/elements` needs Ramsey's OK (standing rule: ask before installs); until then
  the component is typed by the shim and NOT mounted, and /billing/checkout shows price + terms + sandbox banner with an honest
  "card entry opens once the checkout element is installed" line. (2) CSP frame-src/script-src for the Whop domains: the docs name
  only cdn.whop.com; add once the element is mounted and the iframe host is seen. (3) Key derivation: verify() uses the full ws_
  string as raw bytes (docs: "don't strip the prefix, don't base64-encode"); confirm with one real sandbox event. (4) Payload field
  names for email / plan / period end are read tolerantly from several candidates (docs schema pages were cut off): confirm on a
  sandbox event. (5) Console.tsx columns + the simulate button are not in the UI yet (API only). (6) No vitest in web/: the
  onComplete rule is a Python source test.
- Parity status from the survey (file:line detail was in the session, key gaps here):
  - T1b PARTIAL: have refresh-before-use (oauth_connect.fresh, 300 s), in-process single-flight, invalid_grant -> revoked, 3-try
    back-off -> refresh_failed, exec_hub.conn_block. MISSING: the 7-state machine (connections.STATES has 5 other names), last_ok_at /
    last_check_at / fail_streak / error_code, scheduled refresh worker (24 h) + cross-process lock + refresh token saved first,
    6-hourly liveness (connections.test is on demand only), Meta debug_token + expiry warnings, Meta 190 -> needs_reconnect, banner on
    Home/Integrations (server has /api/oauth/inventory notices; no web code reads them), providers GA / HubSpot OAuth / Zoom / Fathom /
    Fireflies / Whop key+webhook-secret fields, honesty copy, token-grep test over logs/audit/meta_calls. Hook point: ops_worker.tick_here part().
  - M1 PARTIAL: approval + spend_guard + audit + meta_calls strong. MISSING: SCOPES has 11 not the 6; granted scopes not stored for
    Meta; no scope refusal; no OPERATOR_META_SANDBOX_ONLY / DEMO-name check (meta_ads.select auto-allowlists); lifecycle kinds beyond
    launch/scale/pause/resume/delete (targeting, lifetime budget, bid, schedule, placements, creative swap, duplicate, archive) as
    meta_ads approval kinds; readback after every write + `unverified`; budget-pacing rule; owner-configurable thresholds.
  - A1 PARTIAL: agents/common.next_slots still reached from outreach_loop.py:268/631 and goals.py:835-852; no placeholder test; no
    cross-agent citation contract test; six demo scenarios missing. Booking engine itself is real (areas/booking, live/gcal, member_booking).
  - T2 MISSING (no ReviewResult); video_links.py can pull Loom audio with yt-dlp when OPERATOR_YTDLP is set (conflicts with "never
    scrape Loom"). T3 PARTIAL (prompt library done; generator, private skills, gap rows missing; member text hides [S#] by design).
    T4 PARTIAL (no A/B/C grade; booking approval/cancel done). T5 PARTIAL (checklist has 6 steps not 3; 7 profile sections; no
    Approve / Not now card; no 7-mail sequence). T6 MISSING (no check-in engine). T7 mostly MISSING.
  - T8 PARTIAL (weekly_report Monday 08:00 London, no Meta numbers, no PDF, demo rows dropped not badged; Sheets mock done).
    T9 mostly MISSING in owner_command.py (403 for members done). U1 PARTIAL (no nav cap / one-primary lint; 19 views have > 1 primary).
    V1 PARTIAL (reconnect, barge-in, consent, fixture harness done; no websocket, no timer, MemberCall transcript not saved to chat).
    T10 mostly MISSING.
  - RULE 5 CONFLICT for Ramsey/Junior: operator_ai/voice_clone.py + the Clone tab in VoiceAgent.tsx (owner voice, consent-gated)
    exist; the parity file says no cloned voice of any real person. Not touched.
- v4 still owed (unchanged from session 8): in the 00:00-06:00 window, rollback tag rollback/2a0f1ff1-<date-time>, fast-forward master
  to windows-local-setup, push, /health sha + /readyz + /ready + LT-62 smoke. Then P0-08 + card-aware go-ahead, P0-09 rest, P0-11, N-1, ...

# Handoff: session 8, REBUILD_MASTER v4 step 2 blockers (2026-11-25, Europe/London = GMT)

- Queue: CLAUDE_REBUILD_MASTER_v4_20261125.md (uncommitted; saved to docs/launch/_private/, now in .gitignore). Start check 05:48 GMT:
  /health 2a0f1ff1 (= origin/master), /readyz 200, /ready 200 (3.2 s cold). No half-done item. Skipped as live/verified: AG-1,
  AG-10a, AG-16, AG-17, AG-19, AG-31, AG-32, AG-36, P0-02/AG-33, P0-03 receipt (PART 0.4 list).
- NOT DEPLOYED: v4 says deploy only 00:00-06:00 London (P0-10 owner decision); the work was gated after 06:00, so it is on
  windows-local-setup only (CI runs; Render deploys master). Next session deploys it in the window first (RESUME_AP session 8).
- B1 P0-01: live saved the go-ahead reply without its "That's already done" opening (the whole-reply pass dedupes stock phrases), so
  the next go-ahead saw no deliverables and rebuilt. Now the reply's meta has goahead_ref + deliverables_ref; the look-back reads meta.
  Test test_B1_six_goaheads_one_build (6 go-aheads through run_turn, opening line stripped as on live).
- B2 SW-1: FAIL_LIMIT_USER default 8 (was 100): 8 fails per username, any IP, then 429 + Retry-After. Lock message no longer says
  "this device". The log prints once per worker which header gave client_ip ("client_ip source: ...") — check Render logs.
- B3 P0-07: /ready, /readyz, /api/health serve the cache at any age; a refresh stuck > 60 s no longer blocks the next; caches warm
  at boot on Render. B4 SW-2: all-blocked tool steps (status blocked/needs_fix/not_connected) cost 0; Google Ads asks for the link.
- B5 AG-30: script asks ("30-second video ad script") go to methodlab ad_script (new cold_30 kind), never creative render.
- N-5 quote ignores email domains; N-7 ledger "Build: <deliverable title>"; N-8 rules out only words after the negation, names the
  dropped step; N-9 practice webhook token under practice_verify_token (older vaults read the same way), member field Not set.
- Tests corrected (asserted replaced behaviour): test_SW1 other-visitor case, test_agentic_fixes room test, test_launch_final_security
  F-014 test + message, test_ship_fixes_20261115 ip_a/ip_b (all B2); test_connection_lifecycle fields_set, test_chain_e2e token (N-9).
- Gate: B group 194 related files alone + N group 72, clean env. Reds all baseline: audit_fixes2 x2 (Windows chmod, no flock),
  grokparity2 publish, parity_v5 x2, readiness_candidate, watchdog_policy x2 (N-1), dr_gaps x11. Secret scan 0. Lint equal to base.
- Signed-in live checks: UNTESTED (not deployed; no QA login). Owner: P0-10 still open (deploy window until storage moves).

- Queue: CLAUDE_ONE_PROMPT_20261125.md (uncommitted). Start check: /health d15112ae, /readyz 200, /ready 200 (3.2 s cold), no half-done
  item in the tree. Skipped as already live: AG-1, AG-10a, AG-16, AG-17, AG-19 charging, AG-31, P0-05 (verified by the verifier).
- Push 1 (96b80820, rollback/d15112ae-20261125-0140, live 01:51 GMT): SW-1. Cause: on Render the edge does not always pass
  CF-Connecting-IP, so client_ip fell to the last X-Forwarded-For hop (the edge, different per request) and the pair lock never filled.
  client_ip now trusts True-Client-IP after CF-Connecting-IP (Render only); login_fails.db read/write errors go to ops_alerts.
  LT-62 PASS on live (throwaway username qa-test-sw1-*, 8x401 then 429, Retry-After 897).
- Push 2 (7d4eadd4, rollback/96b80820-20261125-0155, live 02:06 GMT after ~2 min of 502 = P0-10): P0-02 + P0-03 receipt.
  chat_quote names the render (cap + ad copy + render) for a picture/video ask and 2 browser minutes for a site/profile ask; the turn's
  charge box carries that quote (usage.turn_budget); a render past it is not started and its price is said (0 charged); browser holds
  are capped to what is left; the chat part is charged at most what side spends left; a render is on the turn receipt at once and
  creative_jobs.reconcile_turn moves the receipt to the job's real cost. Signed-in live check: UNTESTED (no QA member login).
- Gate reds this session, all equal at d15112ae (wt_d151) or flaky and green on rerun: audit_fixes2 x2 (0o600 on Windows, backup
  catch-up), watchdog_policy x2 (N-1), robustness timeout (N-1), acceptance_b S9 + S11, creative_gate, grokparity2 publish,
  acceptance_a (S4 at base / S5 at head, both pass on rerun), cm_add_c87_ub u02 (red at base, green on rerun).
- Push 3 (26afd53e, rollback/7d4eadd4-20261125-0451, live 05:01:11 GMT; 502 04:59:30-05:01:11): SW-2 (a reply ending at a connect
  state or pre-flight block costs 0, label "Not connected or blocked, so nothing ran: not charged"), P0-01 completion (every plain
  go-ahead phrasing, also after an earlier "already done" reply; no bold in that reply), P0-07 (/ready, /readyz, /api/health
  stale-while-revalidate, refresh in a background thread in the caller's context, 60 s hard limit; stale leader still checked on
  every /ready). Live: /ready 0.22-0.27 s, /readyz 0.12 s after 20 s gaps (PASS on live); /api/health first call after boot 3.6 s,
  then 0.2 s. SW-2 / P0-01 signed-in checks UNTESTED (no QA member login).
- Owner item (P0-10): Render can't do zero-downtime deploys for a service with a persistent disk; every deploy has ~100 s of 502.
  Options: deploy at quiet hours and accept the window, or move state off the disk. Code can shorten boot, not remove the gap.
- Open from PART 1: P0-08 + the card-aware go-ahead, P0-09, P0-11, N-1, then P1 with SW-3..SW-12. P0-02 not covered yet: the
  upload-analysis charge on a photo upload turn, and research run as a usage.billed action (its own quote): check on live.
- Tests corrected: none.

# Handoff: session 6, LAUNCH_MASTER P0a + P0b (2026-11-24)

- Queue: CLAUDE_LAUNCH_MASTER_20261124.md (repo root, uncommitted) is the one queue (P0 -> P6, section 7 push plan). Its PART Z
  (= 08_partZ.md, SW-1..SW-22, LT-61..LT-69) goes after P0 and before P2 (i.e. alongside P1). Not started: SW-1 is the blocker to do first
  after P0 (login throttle: 14 wrong passwords, no 429 on live; check buyer.client_ip behind the proxy + the swallowed login_fails.db write).
- Push 1 (45065aba, rollback/c7d44aec-20261124-2318): P0-01 (go-ahead after a copy build returns its links at 0; _already_built reads the
  chat's last finished assistant turn's deliverables) + P0-05 (no-charge label names the reason; "credit cap" stop only when something
  chargeable ran). Live 23:29 GMT.
- Push 2 (3c3b5076, rollback/45065aba-20261124-2329): P0-03 export part (history.csv shows a hold as debit / given back / in progress),
  P0-04 (copy credits from the job's own charge box), P0-06 (/ready cache served only while the worker source is fresh).
- Tests corrected: test_addendum_g_agent::test_credit_cap_and_step_cap_stop_the_loop asserted "credit cap" on a turn where every step
  failed (0 charged); now asserts "nothing was charged" there and "credit cap" when a step succeeded (AG-39).
- Open from P0: P0-02 (turn cap must cover render/upload holds, or the quote names each tool cost; the receipt for background renders),
  P0-03 receipt part (meta.credits for renders that finish after the turn), P0-07 (cold /ready 5.1 s on live after this deploy),
  P0-08, P0-09, P0-10 (switchover: ~1.5 min of no answer 23:27:25-23:28:58), P0-11, P0-12 watch.
- Gate reds this session were all baseline: creative_gate, grokparity2 publish, acceptance_b S11 (order), audit_fixes2 x2, readiness_candidate.
- Not checked live (no QA member login): every signed-in chat/ledger flow in P0-01/03/04/05.

# Handoff (current): session 5, push 2: corrections C-08..C-24 + DFY A1a + A2 trust fixes (2026-11-24)

- Commits: C-18/C-20/C-21, C-14/C-16/C-22, C-08/C-09/C-11/C-19 (+ hook variant), C-23 (f140 public routes), C-01 (owner grant health line
  GET /api/owner/credit-grants/health + RUNBOOK "Launch credits for new members"), C-12 (chat page builds = priced funnel_build /
  webinar_build, quoted first), C-24 (/readyz + /api/health async, cached), DFY A1a (AG-1, AG-19, AG-26, AG-27, AG-10 parallel posts),
  DFY A2 AG-16 (empty message 400) + AG-17 (low-balance warning is an in-app notice, not an approval draft), DFY A1b AG-10 (a bare
  go-ahead after a finished build in the same chat returns its link, no rebuild, 0 credits), A2 AG-31 (onboarding numbers + no stock tone).
- AG-32 decision: the five routes are member-scoped by design (owner/personality and owner/connections read the member's own workspace
  values via CLIENT_ALLOW; owner/judgement reads the member's own Autopilot rules (L-09); ops/retention/onboarding-sequence and
  ops/sop/workflows are member features, Depends(MEMBER)). No secrets or platform data. Left as is.
- Tests corrected (assert replaced behaviour): test_L01_control_free_at_zero (C-03: a vague goal from identity_q.is_free_text must return
  200 at 0 credits; every other text still 402), test_launch_final_section_a (lines 24/28/29) and test_ship_fixes_20261115 (line 185):
  C-21 wording "isn't available ... Nothing was charged" replaces "coming soon".
- Corrections status: C-01..C-24 done except C-13 (landing numbers = DFY A2 / MASTER_FINAL P-09, done there) and C-25 (Junior: legal).
  C-23 demo_split + CSP: pass alone at every commit here; load-only reds, in NEXT_PASS.
- DFY status: A1a + A1b AG-10 rebuild shipped. Open from A1: creative_jobs per-job copy credits (NEXT_PASS); AG-13 0-credit path rides
  with P-08 checkout test mode in A2. A2 open: PART 4 4c..4f (P-04..P-12), AG-9, NEW-56, NEW-16, NEW-45. AG-16/17/31/32 done.
- Not tested on live (no QA member login, no owner login): every signed-in chat flow in this push (C-02/C-03/C-11/C-12, AG-1/AG-19 on a
  real failed browse), email HTML rendering, OAuth callbacks, full funnel/webinar builds, images/video, owner console, paid checkout.
- Junior/owner actions (unchanged): publish pb-2026-11-23a; create the launch grant (RUNBOOK click path; the health line says when a
  new member is covered); legal pages (C-25).

# Handoff: session 5, corrections group C1 + C-02 (2026-11-24)

- Pushed 6c4136ca + ec11aa21 (+ this docs commit): CLAUDE_CORRECTIONS_3a6585c7 / _1181be36 items C-02..C-07, C-10, C-15 (B-2 chat price =
  quote cap, vague goal asks one free question, no "AI unavailable" text, /ready signed in, member data kept, board-pack single-flight,
  identity fixed answer, no mock labels in member JSON). Rollback tag rollback/1181be36-20261124-1820.
- Tests corrected: test_L02_no_fallback_outbound (`"runs": 0`: an outbound run that the filter blocks reports 0 runs). test_L01 conflicts
  with C-03 (a vague goal is now free at 0 credits); its correction ships in the next push (94bb3ee0).
- Gate (603 files, 6 parallel, wt at ec11aa21): every red is either in the session-4 baseline, red at 3bd166dd too (dr_gaps 11, creative_gate,
  image_includes_evals 2, p9_item21 runner/fixture in image, parity_v5 2, readiness_candidate, release_prep runbook migrations), load-only
  (A02, honesty1, acceptance_a, release_prep hydrated store: pass alone), or fixed in the next push (L01, f140 /subprocessors).
- Stacked and gated next: C-18/C-20/C-21, C-14/C-16/C-22, C-08/C-09/C-11/C-19, C-23, C-01 (owner grant health line + RUNBOOK click).
- C-13 (landing numbers) = DFY A2 / MASTER_FINAL P-09: done there, not twice. C-12 (chat build price from the book), C-24 (speed) open.

# Handoff: session 4 end (2026-11-23, ~80% context)

- Live 1181be36: push H + 1a (3a6585c7) and PART 4 groups 4a+4b. Rollback tags rollback/062cbe0b-20261123-1745, rollback/3a6585c7-20261123-1829.
  Live checks: /health sha, /readyz 200 (5/5), /ready 200, live_lockdown_check 0 GAPs, /api/owner/credit-grants/templates 401 signed out.
- Owner actions now possible (Junior / verifier, NOT Claude): publish pb-2026-11-23a from the owner price-book screen; create the
  "Free monthly allowance" grant from Credits > Launch credits (template button; confirm shows worst-case USD a month).
- Note: until pb-2026-11-23a is published, the live book is still pb-2026-11-11c (open sign-up 200, warnings 25/10, no included coaching).
- Where to resume: docs/launch/RESUME_AP.md (next = PART 4 group 4c).

# Handoff: push H + 1a gate (2026-11-23, session 4)

- Gate: the 63 files red in the parallel run were rerun alone at 07413b60 (600 s each, ../alone_07413b60.txt): 35 still red. Those 35 alone
  at 062cbe0b (../alone_base_062cbe0b.txt): 21 failing tests were head-only, all from L-07/L-08/L-09; everything else is equal at base
  (baseline: cm_add_c87_ub u02, db_conn_cache, demo_split owner markers, grokparity2 publish, f140 /subprocessors, launch_final_security
  CSP on "/", live_proof, parity_v5 (2), release_prep (2), uploads_scan, v1 backup, watchdog (2), web_a11y bundles, acceptance_b S9,
  audit_fixes2 (2), backup_restore; test_robustness times out at 600 s at both).
- Code fix: L-09's 200 "honest note" aliases for platform-owner console routes (/api/owner/brief, /api/owner/command/log, /api/owner/members,
  /api/live/accountability, /api/live/onboarding, /api/evals, /api/beyond/links) are removed: members get the server-side 403 again (security
  tests require it). The web never asks for them in a member workspace (runtime guards). /api/autopilot/rules/{id}/reset added to
  live_ops.DEV_REVIEWED_ALLOWED.
- Tests corrected (asserted replaced behaviour or followed a redirect): test_L09_member_ui_no_403 (owner-only calls must have their runtime
  guard in source and still get 401/403/404 from the server), test_L07 (does not follow an /api/* redirect into the web bundle),
  test_ship_fixes_20261115 voice status (L-09: GET 200 "not available", start 403), test_agent_meta + test_meta_run_ads (L-07: member card
  in plain words; platform owner still gets env names), test_connect_security + test_connection_lifecycle (run with connect.* switched
  visible: they test plumbing for when unhidden), test_api_exec (L-08: google_ads card not listed to a member; area endpoint still gives
  the setup card). test_L41 unused import removed.

# Handoff: MASTER_FINAL on top of 062cbe0b (2026-11-23, session 3)

- Queue: CLAUDE_MASTER_FINAL_20261123.md replaces LAUNCH_TODAY, FULL_AUTONOMY v1/v2 and MASTER_ALL (MASTER_FINAL wins where they overlap).
  Summary in my words: five stages in strict order (1 launch blockers incl. sign-up F-1..F-5 and PART 4 pricing; 2 webinar/ad quality
  rebuild + majors; 3 minors; 4 full autonomy; 5 final proof), one bounded pass per stage, new findings go to docs/launch/NEXT_PASS.md,
  fix-or-hide for every member feature, full-suite no-regression gate and live smoke after every push.
- Stage 1 push group 1a (F-1..F-5): PASS in code at ef79a1fd, not pushed. F-1: absolute https mail links on the canonical host
  (config.CANONICAL_PUBLIC_URL), real anchors, real sends refused without an https base. F-2 not reproduced. F-3 FormData submit + exact
  server storage (over-length refused). F-4 step labels. F-5 mail_hint.
- Tests corrected this session (they asserted replaced behaviour or lacked a precondition): test_signup_mail_provider fixture and
  test_launch_readiness "everything set" now set OPERATOR_PUBLIC_URL=https://mbangai.com (F-1); test_master_final_platform_b3 voice test
  follows L-09 (GET 200 not available; start/turn 403).
- Push H (L-01..L-09 + L-41 grant) still unpushed; gate in progress. Where to resume: docs/launch/RESUME_AP.md.

# Handoff (current): LAUNCH_TODAY on top of 062cbe0b (2026-11-23)

- Live: 062cbe0b (push G). Queue now: CLAUDE_LAUNCH_TODAY_062cbe0b_20261123.md (top priority, Tier 1 -> 2 -> 3), then
  CLAUDE_FULL_AUTONOMY_v2_20261123.md (replaces the old 062cbe0b file, ignore that one; only what LAUNCH_TODAY didn't cover), then CLAUDE_MASTER_ALL_e2faa77a_20261123.md where it stopped
  (Step 1 after NEW-14; NEW-15 = L-01, NEW-13 = L-03, NEW-17 = L-02, NEW-10 = L-06 are covered by LAUNCH_TODAY, so skip them there).
- FULL_AUTONOMY Part A maps one-to-one onto LAUNCH_TODAY L items (A-01 = L-01, A-02 = L-03, A-03 = L-06, A-04 = L-02, A-05 = L-04, A-06 = L-07,
  A-07 = L-08, A-08 = L-09, A-09 = L-34, A-10/A-11 = L-32, A-12 = L-33, A-13 = L-35, A-14 = L-40, A-16 = L-31). Do Part A only where LAUNCH_TODAY
  left something open; A-15 (standing approval for sends) is not in LAUNCH_TODAY.
- A second session ("CLAUDE_FULL_AUTONOMY task queue") wrote A-01 and A-02 into this checkout earlier on 23 Nov; it is idle. Its work was verified
  and committed here (L-01, L-03). One writer only from here on.

## Done in this checkout (committed, not yet pushed unless the push log below says so)
| Item | Status | Tests |
|---|---|---|
| L-01 controls free at 0 (chat, coach box, /api/mbang/ask; status reads free) | PASS in code | test_L01_control_free_at_zero, test_A01_* |
| L-02 no fallback text in deliverables / queue; never-contacted follow-up refused; old rows quarantined + refunded at startup | PASS in code | test_L02_no_fallback_outbound |
| L-41 option B launch credit grants (owner-only, registry data, no env flip) | PASS in code; Junior picks A/B | test_L41_credit_grants |
| L-03 board pack GET free, POST generate priced once | PASS in code | test_A02_board_pack_view_free_generate_priced |
| L-04 charge <= shown cap; question-back turns free; Credits shows the chat cap | PASS in code | test_L04_charge_le_shown |
| L-05 Studio outreach = followup_message kind/price | PASS in code | test_L05_studio_outreach_kind |
| L-06 / L-31 jobs only for areas named to run; only visible types; no blocked jobs left (needs "Connect Meta") | PASS in code | test_L06_no_unrequested_jobs, lb09 tests (corrected) |
| L-07 member surface clean: member_surface.py middleware (member workspaces only) + source fixes (coach plan steps, ledger "Not charged: balance was empty", /api/config without model state, Workspace/Console copy, AI error text without provider name, no OPERATOR_VIKTOR_WIPE flag) | PASS in code | test_L07_member_surface_clean (every member GET route) |
| L-08 connections: old Meta Ads link 303s to Meta sign-in; /api/oauth/callback/meta works; Google, Calendly, HighLevel, TikTok hidden from members (member_features connect.*) so never listed, start = plain 404; members see only connected / available | PASS in code; live check owed | test_L08_oauth_visible_ones_work |
| L-09 no 403 boxes: /api/video-links, /api/sending, /api/autopilot in CLIENT_ALLOW; /api/autopilot/rules (own workspace) replaces /api/owner/judgement in AutopilotRules; /api/voice/agent answers 200 "not available yet"; owner-console GETs a member UI may ask for answer the honest note (200) | PASS in code | test_L09_member_ui_no_403 (calls generated from member-reachable web views) |

Tests corrected for L-07/L-08 (they asserted what the spec replaces): test_oauth_connect (env names now checked owner-side via oc.missing, and
never in a member body), test_api_meta status card (no env names to a member), test_credits (ledger wording), test_phase4_connectors and
test_launch_final_a4_connectors (member start of a hidden/rejected provider is a 404 "not offered", not 409 "coming soon"; the Calendly flow test
now switches Calendly visible first), test_launch_day_audit (hidden Sheets row not listed), test_addendum_g_data_a11y (Google start = 404 for members).

L-08 redirect URIs for Junior (unchanged at the providers; the unified pattern also works): Meta https://mbangai.com/api/assistant/meta/oauth/callback
(and now /api/oauth/callback/meta), every other provider https://mbangai.com/api/oauth/callback/<provider> or the pretty /oauth/<slug>/callback already
registered. Old paths were NOT turned into redirects: the token exchange must send the same redirect_uri the provider has on file, so moving them needs
Junior to register the new URI first. To unhide a connector: set FEATURES["connect.<p>"]["visible"] = True in operator_ai/member_features.py once its
start + callback pass on live with a test user.

acceptance_b: one scenario fails in a full-file run (Scenario 9 at e963a498, Scenario 11 now), and each passes when run alone, at 062cbe0b too:
order-dependent, see the base full-file run in AGENT_LOG.

Tests corrected because they asserted the wrong behaviour: test_master_f630_lb09_autopilot_start.py and test_master_f630_lb09_onboarding_start.py
(asserted ads + outreach + funnel blocked jobs); test_A01 negative list no longer lists "is autopilot running?" (now a free status read).

## Hidden at launch (operator_ai/member_features.py) and what unhides each
- Autopilot funnel, outreach, organic jobs: their readers (FULL_AUTONOMY A-10). Webinar job: reader proven on live. Standing spend: Junior (d4).

## Junior decisions still open
- L-41: option A (Stripe live, needs MBang's Stripe activation) and/or B (create a grant on the owner Credits screen; suggested 3,000 for new members,
  30 days). Grant label says "Launch credits: N (until date)": the member-output scrub replaces the brand name, so "from MBang" was dropped.
- Billing v1 vs v2: grant expiry is enforced only on billing v2 (lots). If production is still v1, a grant does not expire by itself.

## Gate notes (this machine)
- No pytest-xdist; the full suite runs one process per file (scratchpad gate.sh) in a separate worktree (C:/Users/ramse/mbangai/wt_gate).
- Set PYTHONUTF8=1 (as run_local.ps1 does); without it test_coaching and test_fix4_answers fail on Windows encoding, not on code.

---

# Handoff (current): push E on top of e2faa77a (2026-11-23)

- Live: 06d39be6 (push E). Base sha for push F: 06d39be6. Rollback tags: pre-all-e2faa77a (push E), pre-all-06d39be6 (push F).
- Push F = MASTER_ALL Step 0 JI gaps: JI-04 scheduled refresh of Suggested leads (ops_worker, 0 credits, no sends), JI-05 rule values read by the brain
  (spike, max step, pause standing, read-back tolerance), JI-06 analytics prune on the schedule, JI-07 Settings tick-box consent, JI-09/JI-10 checks.
  JI-05 values with no code path yet (vsl/funnel/outreach/email/sms/crm/acct/retry/ads.g) are read when their AP connectors are built (Step 8).
- Push E = JI batch JI-01..11 + WIRING_TEST_ACCOUNTS sections 2/3 + LB-07 part 2 (reserved credits, research-goal estimate and hold cap).
- Queue from now on: CLAUDE_MASTER_ALL_e2faa77a_20261123.md (replaces the old queue; it wins where it overlaps).
  - WHERE I STOPPED IN MASTER_ALL: Step 0 done (push F). Step 1: NEW-08, NEW-09 (parts 1-3), NEW-14 done and tested, UNCOMMITTED = push G. Next: NEW-15, NEW-13, NEW-17, NEW-10, then Step 2.
  - Prepared, not pushed: tests/test_AP08_meta_reader.py (RED at e2faa77a, 4 failed) + scratchpad patch p_ap08.py (MASTER_ALL Step 8 AP-08).
- Session lock: .claude_session.lock (untracked) while this session writes.

---

# Handoff: corrections, autopilot and master files, plus the JI batch (2026-11-23)

The session "Corrections and master file deployment" owns `operator-ai`. Ramsey's answers, in his own words: "This one owns it", "This session", "This session does it". The "Junior items prompt tasks" session has stopped and must not write here. One writer only.

## Live
- `origin/master` = `e2faa77a` (push D). `/health` shows that sha and `/readyz` returns 200.
- Rollback tags:
  - `pre-ap-de654c37`: the base for push D.
  - `pre-master-f630-20261123c` = d108d5db: the base for push C.
- **Push C (`de654c37`):**
  - Corrections d108d5db 1–7.
  - LB-08: PARTIAL (only ads "creative" drafts use the real builder, `ad_pack.save`).
  - LB-09: PASS in code (chat, the Start card and onboarding).
  - `test_acceptance_b` thread-join fixture.
- **Push D (`e2faa77a`):**
  - AP-20: per-day Meta insights and `derived()`.
  - AP-04 (part): real Meta warnings.
  - AP-19: webinar reader fix.
  - AP-07: stop one job, pause / resume / stop all, chat controls.

## Where I stopped in each file
- **CLAUDE_CORRECTIONS_d108d5db.md:** done (push C).
- **CLAUDE_AUTOPILOT_TRAINING_d108d5db.md:**
  - Done:
    - §1: done (= LB-08 partial, LB-09).
    - §2: AP-07 done; AP-04 part done; AP-01/02/03/05/06 not checked line by line.
    - §3.0 AP-20: done for Meta.
    - AP-19: only the `get` → `load` bug is fixed.
  - Next:
    - §3.1, from AP-08 (the rest of Meta: `learning_stage_info`, `ad_review_feedback`, `/copies`), then AP-09 Google and AP-10 TikTok (neither exists), then AP-11 to AP-18.
    - §3.2: `NOT_BUILT` must become `{}`.
      - funnel: needs `funnel_events` (AP-17). Coordinate with JI-06 analytics (`operator_ai/analytics.py`).
      - outreach: inbox connector / GHL.
      - organic: IG insights.
    - §4 onward.
  - Point 6 of AP-20 (results from the CRM and calendar, joined by UTM or ad id) is LEFT.
- **CLAUDE_MASTER_COMPLETE_f630ce8f.md:** not resumed since push B. Next:
  1. The rest of LB-07: the "Reserved" display, and the research-goal hold ≤ the estimate.
  2. §3.B LB-10.
  3. LB-05 and onward.
  - LB-08 builders still left: show-up reminders, openers, posts, titles, page versions. There's an xfail(strict) test for these in `tests/test_master_f630_lb08_real_builders.py`.

## JI batch (CLAUDE_JUNIOR_ITEMS_PROMPT.md, untracked: never commit it)
JI-01 to JI-11 are applied in the working tree and **uncommitted**. All 11 `tests/test_ji*.py` files pass.

Files touched:
- operator_ai: legal, lead_search, goals, lead_followups, app, api_member_areas, operator_brain (`is_spike`), public_edge, agent_ops, footage_import, oauth_connect, readiness, member_sender, launch_readiness, mfa, office, review_input.
- New modules: `analytics.py`, `judgement.py`, `judgement_defaults.py`, `video_links.py`.
- Other: docs/*, `requirements.lock` (+yt-dlp==2026.10.26), `tests/conftest.py` (autouse `readiness.DNS` fake and a default `SENDGRID_EVENT_PUBLIC_KEY`), web (`Leads.tsx`, `OwnerCredits.tsx`, `MetaCards.tsx`, `Autopilot.tsx` with the `AutopilotRules` mount, `AutopilotRules.tsx`, `SiteVisits.tsx`).

**Related-suite failures to fix before pushing.** Only 44 of the 122 files in listrel.txt have run. The logs are in `C:\Users\ramse\AppData\Local\Temp\claude\5edb371b5aa68e97\22652353-4fa5-4a79-a9d1-234873316145\scratchpad\runrel\`. Failure counts per file:

| Test file | Failed |
|---|---|
| build_d1_platform_send | 16 |
| corrections_d108_new06_goal_leads | 2 |
| corrections_d108_new07_optout_wired | 1 |
| addendum_g data_a11y | 3 |
| addendum_g sales | 1 |
| addendum_g security_ops | 1 |
| autonomy_acceptance | 1 |
| acceptance_a | 1 |
| acceptance_b | 1 |
| cm_add_c87_push3 | 1 |
| ent_multiprocess | 1 |

Causes found so far, both from the new safe defaults, which are correct and stay:
- **JI-10 (platform mail is BLOCKED until ready).** `build_d1_platform_send` gets "Sending from MBang AI isn't set up on this server yet". `readiness.platform_mail_domain` needs:
  - `MS.KEY_ENV`;
  - DKIM s1/s2 CNAMEs and return-path for the *sender* domain;
  - `SENDGRID_EVENT_PUBLIC_KEY`;
  - `MS.OWNER_FLAG`.

  That test uses the sender `hello@mail.example-platform.co.uk`, so the conftest DNS fake probably doesn't answer for that domain. Fix the test fixtures so the preconditions hold (key env, DNS records for its domain). Don't loosen the gate.
- **JI-04 (found leads are only "suggested" until approved; `lead_search.auto_add()` defaults to False).** new06 and new07 expect inserted leads. In those tests, either `monkeypatch.setattr(lead_search, "auto_add", lambda: True)` (the goal path) or approve the suggested lead (end to end). No assertion is loosened.
- The other failures haven't been triaged. Read each log first.

**Incomplete or weaker than spec.** As reported by the JI session; check before logging:
- **JI-04:**
  - There is no scheduled lead refresh, so the "refresh inserts suggested" requirement is covered only by a static test.
  - Not every brain or Autopilot query is checked for excluding `status='suggested'`. Only `goals.tool_openers`, `lead_followups.open_leads` and `/api/leads` exclude it.
- **JI-05:** only `is_spike` (`ap.j.spike`) reads a value. The other 19 are stored and editable but nothing reads them. They are defaults pending Junior (NJ-AP-10).
- **JI-06:** the daily salt is in memory, so a restart splits that day's unique counts. Check that the 24 h hash drop and the 13-month prune actually run on a schedule.
- **JI-07:** consent is chat-only, with no UI checkbox. PARTIAL.
- **JI-09:** `docs/APP_REVIEW/META.md` isn't checked.
- **JI-10:** check that the item renders on the owner readiness screen.
- **JI-01:** delete the no-op line `rep(...) if ... else None` near `_processors` in `legal.py`.

**To ship the JI batch:**
1. Fix the failures above.
2. Run the rest of listrel.txt one file per process: 600 s cap, `PYTHONUTF8=1`, `.venv/Scripts/python.exe`. Kill any task that runs over 30 minutes.
3. `npm run verify`.
4. `scripts/secret_scan.py --cached` must report 0 findings.
5. ruff F821,F823,F811,E9,B006: the baseline is 8.
6. Tag `pre-ji-e2faa77a`.
7. Write one AGENT_LOG entry by JI id, with the red lines from `ji_red.txt` in the JI scratchpad.
8. Stage specific files only. Never stage: the prompt files, `C/`, the `views/current` deletion, or `data/knowledge_store`.
9. Push `HEAD:master` (fast-forward).
10. Wait up to 15 minutes for `/health` to show the new sha and `/readyz` to return 200.

## Windows notes
- Write LF only, with binary IO, and check for `\n`. Bash heredocs turn `\b` into the byte 0x08, so write patch scripts with the Write tool.
- Never use `git stash`.
- A scratch worktree `wt_head` is still registered and locked. Windows wouldn't delete it; leave it.
- `test_fix3_funnel` and `test_fix4_answers` fail on Windows cp1252 unless you run with `PYTHONUTF8=1`. They pass on Linux.

## Junior-only (not done, not for Claude)
- NJ-1, NJ-2, NJ-d4, NJ-4, NJ-25/26, NJ-R1, NJ-LIA.
- NJ-AP-1 to NJ-AP-4: test accounts (Meta BM test ad account, IG/FB test page, GHL sub-account, Google + Calendly).
- NJ-AP-10: approve the JI-05 judgement defaults.
- The `STANDING_SPEND` d4 switch.
