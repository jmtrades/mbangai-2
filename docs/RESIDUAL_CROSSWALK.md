# Residual crosswalk: packages P00-P61 and the addendum cross-cutting contracts

Reconciliation companion to `docs/BUILD_EVIDENCE_MATRIX.md` (which stays the evidence matrix). Drafted by Claude Code on
2026-11-08 against branch `windows-local-setup`, HEAD `ce9851ce`, read-only: every module, route, screen, worker and test named
below was located with grep in this checkout. Nothing here was executed, inspected in a browser, or re-tested. This document is
reconciliation, not inspection, and it upgrades no row.

How to read it:

- **"None internal" in the matrix means "no known internal gap reported". It never means "validated complete".** Every row below
  keeps that reading; a row whose matrix blocker reads "None internal" still has every acceptance dimension open until someone
  other than the author exercises it.
- **No row is REAL VERIFIED.** The live-acceptance dimension is "not done" on every row: no live account, send, spend,
  publication, provider call, real device or public deployment was authorised in the build session (matrix, "Current
  disposition"). This is stated once here and repeated per row only as "live: not done".
- The G01-G75 audit register was never supplied to the build session or to this drafting pass (matrix section "Audit register
  G01-G75"). Its findings are not invented here; dispositions map to the specification's own findings only.
- "Reported history" = the matrix's historical row (first table), its "Current disposition" row, and the "Open internal
  engineering" W list, which is current as of 2026-11-08: W2-W7 done, W1 open (3,097 procedure-ledger fields `unconfirmed`).
- "Observed" = what grep found: module file(s), the route a member or owner reaches (`@router` in `operator_ai/*.py`,
  `app.include_router` in `operator_ai/app.py`), the UI screen (`web/src/views`, `web/src/components`, `web/src/door`), the
  worker/scheduler (`ops_worker.tick`, `goals.start_ticker`, `agent_schedules.start`, `api_flows` startup worker, `exec_hub.tick`),
  and the chat tool (`chat_ops_tools.TOOLS`, `agent.py`). "No caller found by grep" is written where that is the case; it is not
  a claim that no caller exists.
- "Remaining" is split into six dimensions: **impl** (implementation present), **caller** (caller integrated), **controlled**
  (controlled acceptance on this Windows box), **platform** (Linux host, real device), **live** (external live acceptance),
  **release** (operational release). "open" means no evidence found; "matrix: CONTROLLED" means the matrix reports fixture tests
  passing, which is the only controlled evidence this document relies on.
- "Proof now" = test files under `tests/` whose text references the module (grep); counts in parentheses are the matrix's.
- Owners: **CC** = Claude Code (internal engineering); **B** = Builder (independent verification, Linux host); **J** = Junior /
  business partner (accounts, money, rights, merge); **user** = local installs on this machine.

Shared facts used by many rows (found once, not repeated):

- `operator_ai/app.py` registers every router (lines 402-467), starts `agent_schedules.start()`, `goals.start_ticker()` and
  `_start_ops_worker()` on the leader (lines 53-55, 193-202), and installs `live_ops.install_production_guard(app)` last (line 1224).
- `operator_ai/api_ops.py` (prefix `/api/ops`, roles `ops_owner`/`ops_lead`/`ops_member`, contract in `docs/API_OPS_CONTRACT.md`)
  is the router for the modules the first build pass left standalone; `ops_features.py` is its service layer and `ops_store.py`
  its persistence. `ops_worker.tick_here` runs `lifecycle.tick`, `_eod`, `_retention`, `_practice` per workspace every 5 minutes.
- `operator_ai/chat_ops_tools.py` registers 13 chat tools into `agent.TOOLS` (`agent.py` line 1890): `ops_practice_plan`,
  `ops_thinking_time`, `ops_positioning`, `ops_creative_brief`, `ops_referrals`, `ops_content_calendar`, `ops_lead_magnets`,
  `ops_sop`, `ops_refunds`, `ops_rev_share`, `ops_experiments`, `ops_team_plan`, `ops_retention`.
- UI entry points for `/api/ops` (`web/src/App.tsx` lines 95-166): `OpsMine.tsx` (My practice), `OpsTeam.tsx` (Hiring and team),
  `OpsGrowth.tsx` (Leads, referrals, content), `OpsClients.tsx` (Client operations), `OpsMoney.tsx` (Revenue and refunds),
  `OpsMigration.tsx` (Migration and community). `ASK_API` in the web code is `/api/mbang`.
- Outgoing steps never execute in these modules: they return a `Gate` and create one approval-queue row, or go through
  `exec_hub.propose`. `exec_hub.AREA_MODULES` (line 59) lists the 16 executor areas reachable at `/api/mbang/exec` (`api_exec.py`,
  `ExecCards.tsx`).
- Windows test exclusions (POSIX mode bits, symlink privilege, bash/cron/flock, Linux paths, poppler) are enumerated in
  `docs/TEST_EXCLUSIONS_WINDOWS.md`; they bound "controlled" for every row that touches files, processes or deployment.
- Store and secrets paths (`data/knowledge_store`, `data/secrets`) were not read for this document.

---

## P00 Pin and source-freshness verification

- Reported history: CONTROLLED (both tables). Blockers: mirror/replica absent on this box (E); ext4 immutable flags (C);
  `views/current` is an NTFS junction here, not a symlink (`docs/CANDIDATE_STATE.md`).
- Observed: `operator_ai/knowledge_store.py` (`verify` CLI, `get_flags`), `scripts/ks_receipt.py`, `scripts/ks_hydration_check.py`,
  `scripts/ks_restore_lf.py`, `scripts/ks_restore_from_git.py`. Caller: operator CLI only (`python -m operator_ai.knowledge_store
  verify`); no member route or screen, which is by design. Receipt: `docs/KNOWLEDGE_STORE_RECEIPT.md`.
- Source/owner constraints: exact pin and aggregate manifest `b8953404...` must be reproduced; store is read-only; re-sync is the owner's.
- Remaining: impl present; caller n/a (CLI); controlled: matrix CONTROLLED (receipt reproduced); platform: open (ext4 flags,
  mirror/replica restore drill on Linux); live: not done; release: open (hydration gate on the deployment host).
- Proof now: `test_knowledge_store.py`, `test_knowledge_store_authorship.py`, `test_release_prep.py`, `test_backup_restore_full.py`,
  `test_procedure_ledger.py`.
- Authority: B (Linux host, mirror/replica); J (store ownership); CC for any script defect.

## P01 Corpus integrity and authorship

- Reported history: CONTROLLED. Open: `mastering_vsls` in SIGNED_BY_MBANG without a byline is a decision (V); stored tag for
  `usp_creation.txt` stays until the owner re-syncs; headers are attribution, not rights.
- Observed: `knowledge_store.audit_authorship` and CLI `audit-authorship` (read-only); authorship evidence classes in
  `docs/procedure_ledger/SUMMARY.md` (no record carries `authenticated_sole_authorship`). Caller: CLI only; no route or screen.
- Source/owner constraints: no sole-authorship claim may be made; commercial rights and redistribution unknown for every record.
- Remaining: impl present; caller n/a; controlled: matrix CONTROLLED (16 tests); platform n/a; live: not done; release: open
  (rights review before any member-facing attribution text changes).
- Proof now: `test_knowledge_store_authorship.py` (16), `test_procedure_ledger.py`.
- Authority: J (rights, the `mastering_vsls` decision, re-sync); CC for audit code.

## P02 SOP faithfulness and member personalization

- Reported history: BUILT / CONTROLLED, then CONTROLLED. Open: ledger structure fields keyword-extracted, many `unconfirmed` (W1 open).
- Observed: `operator_ai/sop_ledger.py` (23 workflows; `faithful_check`). Routes: `/api/ops/sop/workflows`, `/{wf}`, `/{wf}/adapt`,
  `/{wf}/check` (`api_ops.py` 415-421). Chat tool `ops_sop`. Consumers: `vslfunnel.py` line 1444 (`sop_ledger.faithful_check`),
  `book_funnel.py`, `challenge.py`, `ops_features.py`. UI screen: none found by grep for `/api/ops/sop` in `web/src`.
- Source/owner constraints: steps, constraints and contradictions must come from the 129 primary bodies; `check()` is a regex/number
  heuristic, not semantic (history row).
- Remaining: impl present; caller: routes + chat + funnel QA integrated, no screen; controlled: matrix CONTROLLED (14 tests);
  platform n/a; live: not done; release: W1 (3,097 unconfirmed fields; 3.86 MB of primary text to read, waits on the user's cost
  go-ahead).
- Proof now: `test_sop_ledger.py` (14), `test_procedure_ledger.py`, `test_vsl_funnel_complete.py`.
- Authority: CC (W1 after the user's go-ahead); J (whether semantic confirmation is worth the cost).

## P03 Coaching, uncertainty and source-free output

- Reported history: CONTROLLED. W2 done 2026-11-08 (per-segment clean-ups through the stream `post=` hook; two whole-text passes
  remain in `_wrap` for earlier-step text). Open: real-model streaming (E).
- Observed: `operator_ai/meaning_guard.py` (`StreamGuard`, `preserve_final`). Callers: `agent.py` line 315 (`_mg.StreamGuard` for every
  say/stream), `agents/coach.py`, `mbang.py`, `voice.py`, `voice_agent.py`, `voice_audio.py`, `flows.py`, `lifecycle.py`, `lead_magnet.py`,
  `practice_plan.py`, `profile_funnel.py`, `member_memory.py`, `challenge.py`, `capmap.py`, `app.py`. Member path: chat
  (`api_agent.py` `/api/mbang/agent/...`, `views/Agent.tsx`, `components/agent.tsx`).
- Source/owner constraints: no invented citations; uncertainty stated; coaching never claims a source it did not read.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (25 + stream tests, conftest `OPERATOR_DISABLE_LLM=1`);
  platform n/a; live: not done (no real-model stream run); release: open.
- Proof now: `test_meaning_guard.py`, `test_meaning_stream.py`, `test_meaning_units.py`, `test_member_memory_context.py`,
  `test_wiring_money_and_stream.py`, `test_fix7_member_cites.py`.
- Authority: J + B (paid model activation under P42 before any real stream); CC for guard defects.

## P04 ICP, avatar and client-fit research

- Reported history: CONTROLLED. Open: live research (E). History: profile UI lacked the extra fields.
- Observed: `operator_ai/positioning.py`. Routes `/api/ops/positioning` GET/POST, `/usp-check` (`api_ops.py` 351-355). Chat tool
  `ops_positioning`; `mbang.py` hooks (`positioning.guidance` line 392, `positioning.finish` line 1035). Screen: `OpsGrowth.tsx`.
- Source/owner constraints: provenance facts only; login/internal URLs refused; unknown financials asked, never invented.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (11); platform n/a; live: not done (no live research);
  release: open.
- Proof now: `test_icp_offer_fidelity.py` (11), `test_api_ops.py`, `test_profile_funnel.py`, `test_ad_research.py`.
- Authority: B (live accuracy); CC.

## P05 Offer, USP, mechanism and pricing reasoning

- Reported history: CONTROLLED. Open: real member data (V).
- Observed: same module and callers as P04 plus the goal engine's price-conflict question (`goal_engine.py`, disposition).
- Source/owner constraints: approved vs proposed price kept apart; verified proof only; no phantom reductions.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED; platform n/a; live: not done; release: open.
- Proof now: `test_icp_offer_fidelity.py`, `test_api_ops.py`.
- Authority: B (independent check on a real member's data, with consent); J (that consent).

## P06 Reverse-engineered financial model

- Reported history: CONTROLLED. W3 done (Decimal in `advice_math`/`scaling_plan`). History: questionnaire card labels still show £ (UI).
- Observed: `scaling_plan.py`, `funnel_math.py`, `advice_math.py`, `money.py`. Callers: `office.py` line 210 (`scaling_plan`, via the
  Office router and `views/Office.tsx`), `mbang.py` line 297 and `agent.py` lines 1308/1921 (`advice_math`). No dedicated route or
  screen for `scaling_plan` found by grep; it is reached through chat and the Office day plan.
- Source/owner constraints: the four source arithmetic corrections stay as tested functions; corpus untouched.
- Remaining: impl present; caller integrated (indirect); controlled: matrix CONTROLLED (39); platform n/a; live: not done;
  release: open. The £-label note from the history row was not re-checked here.
- Proof now: `test_financial_model.py` (39), `test_exact_money.py`, `test_scaling_plan.py`, `test_wiring_money_and_stream.py`,
  `test_fix4_answers.py`, `test_fix5_routes.py`.
- Authority: CC.

## P07 Bottleneck diagnosis and profitable-ad exception

- Reported history: CONTROLLED. Disposition: None internal (= no known internal gap reported).
- Observed: `operator_ai/diagnostic.py`. Routes `POST /api/diagnostic`, `GET /api/diagnostic/demo` (`app.py` 730-735; demo returns
  `live_ops.prefill` when `real()`), `GET /api/live/diagnostic` (`api_v3.py` 457). Screens: `views/Diagnostic.tsx`, `views/Live.tsx`.
  Economics ratio row via `cohort_economics`.
- Source/owner constraints: profitable ad is never killed for low CTR; basis = rules until a model is activated.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (19); platform n/a; live: not done (no live AI
  prescription); release: open. History noted economics inputs not yet in UI forms; not re-checked here.
- Proof now: `test_diagnostic_fidelity.py` (7), `test_diagnostic_critique.py` (12), `test_coaching.py`, `test_ads_analysis_evidence.py`.
- Authority: CC.

## P08 Prospect discovery and qualification shortlist

- Reported history: CONTROLLED; unchanged in the passes. Open: live prospect search (E). History: `web_tools.find_prospects`
  defaults `save=True` (not owned).
- Observed: `prospect_finder.py`, `prospect_scan.py`. Callers: `web_tools.py` line 20 (`_prospects(..., save=True, ...)`, still the
  default), `agent_web.py` (chat), `positioning.py`; `GET /api/live/prospects` (`api_v3.py` 452, `views/Live.tsx`);
  `GET /api/outreach/prospects` (`api_v4.py` 113, practice fixtures).
- Source/owner constraints: literal public contacts only; refusals before fetch; research mode writes nothing.
- Remaining: impl present; caller integrated (chat + Live screen); controlled: matrix CONTROLLED (11 + 54); platform n/a; live: not
  done; release: open (the `save=True` default is unchanged and still unowned).
- Proof now: `test_prospect_evidence.py` (11), `test_prospect_finder.py`, `test_web_chat.py`.
- Authority: B (live accuracy); CC for the default-save decision.

## P09 Warm-introduction / Cuban Link / referral workflow

- Reported history: CONTROLLED. Open: real intro sends (E).
- Observed: `operator_ai/referrals.py`. Routes `/api/ops/referrals` (7: list, contacts, map, terms, terms-agreed, intro, advance;
  `api_ops.py` 311-323). Chat tool `ops_referrals`. Screen `OpsGrowth.tsx`. Also `growth_systems.py` referral routing,
  `member_onboard.py`.
- Source/owner constraints: second degree only via a named contact; drafts never impersonate; fee only with written terms and
  cleared funds.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (7); platform n/a; live: not done; release: open.
- Proof now: `test_referrals.py` (7), `test_api_ops.py`, `test_onboarding_roadmap.py`.
- Authority: J (any real intro is the member's/owner's send).

## P10 Personalized cold video / Loom pitch

- Reported history: BUILT, then CONTROLLED (routes, member-scoped, gated queue). Open: real Loom/video (E); recording/rendering/sending
  not implemented (B).
- Observed: `operator_ai/cold_pitch.py`. Routes `/api/ops/cold-pitch` GET/POST, `/{pid}`, `/{pid}/queue` (`api_ops.py` 361-367).
  Screen `OpsGrowth.tsx`. Consumers `critique.py`, `delivery_steps.py`. No chat tool found by grep.
- Source/owner constraints: blocked when nothing was inspected; verified proof only; consented member video only.
- Remaining: impl present (artifact + grounding ledger; no recorder/renderer); caller integrated (routes + screen); controlled: matrix
  CONTROLLED (10); platform n/a; live: not done; release: open.
- Proof now: `test_cold_pitch.py` (10).
- Authority: B (recording/rendering pipeline); J (sending).

## P11 Inbound lead scoring and routing

- Reported history: CONTROLLED; Decimal/negation-safe normaliser added. Disposition: None internal. Policy: unknown core fields hold at warm.
- Observed: `agents/sales.py`, `chain.py`, `member_lead.py`. Routes `POST /api/chain/webinar`, `GET /api/chain/preview/{name}`
  (`app.py` 776-784), `/api/sales/qualify`, `/api/leads` (`app.py` 1167). Screens `views/Chain.tsx`, `views/Sales.tsx`, `views/Leads.tsx`.
- Source/owner constraints: booked only when confirmed; no live Meta traffic.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (72 + 5); platform n/a; live: not done; release: open.
- Proof now: `test_lead_qualification.py` (72), `test_chain_e2e.py` (5).
- Authority: CC.

## P12 Real calendar availability and booking

- Reported history: CONTROLLED. W4 done (owner-set time reads "Time arranged"). Open: live calendar availability/booking (E).
- Observed: `booking_state.py` (imported by `chain.py`, `challenge.py`, `goal_engine.py`, `journey.py`, `reminder_ladder.py`,
  `vslfunnel.py`), `areas/booking.py`, `areas/calendly.py` (executor areas in `exec_hub.AREA_MODULES`, reached at `/api/mbang/exec`,
  `ExecCards.tsx`), `live/gcal.py`. `vslfunnel.py` line 43 `OWNER_TIME_STATUS = "Time arranged"`; Calendly webhook
  `POST /api/webhooks/vslfunnel/{slug}/calendly` (`vslfunnel.py`). No `/api/booking` or `/api/calendar` path found in `web/src`.
- Source/owner constraints: bookings pending until a signed webhook or authenticated readback; no invented slots in a real workspace.
- Remaining: impl present; caller integrated (executor hub + funnel webhook); controlled: matrix CONTROLLED (12 + 10 + 1); platform
  n/a; live: not done (real Google/Calendly event and readback); release: open.
- Proof now: `test_booking_state.py` (12), `test_booking_pending.py`, `test_exec_booking.py`, `test_calendar_live.py`,
  `test_local_booking_honesty.py`, `test_exec_calendly.py`.
- Authority: B (nominated calendar account, readback proof); J (account).

## P13 Pre-call nurture, confirmation and show-rate stack

- Reported history: CONTROLLED. Open: real delivery/attendance (E). History: calendar-embed self-reported booking treated as
  confirmed without a `booking_state` record (superseded by the pending-until-webhook rule in P12's disposition).
- Observed: `vslfunnel.py` (router, 14 routes; `booking_truth`, `EVENT_MATRIX`, ICS at line 1341), `reminder_ladder.py` (imported only by
  `vslfunnel.py`). Screen `components/VslFunnelCard.tsx`.
- Source/owner constraints: no show-rate promises; consented personal video only; suppression before each step.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (8 + 7); platform n/a; live: not done; release: open.
- Proof now: `test_reminder_ladder.py` (8), `test_vslfunnel.py` (7), `test_vsl_funnel_complete.py`, `test_tracking_consent.py`,
  `test_booking_pending.py`.
- Authority: B (delivery readback); J (email/SMS accounts).

## P14 Value-led follow-up, cleaner role and reactivation

- Reported history: CONTROLLED. Disposition: "Flows engine for follow-up/reactivation"; open: real sends (E). History: "No route/chat
  command for cleaner functions yet".
- Observed: `lead_followups.py` is called from `agent_schedules.py` lines 211-213 (schedule kind `lead_followups` drafts into the
  approval queue) and `agent_plus.py`. `growth_systems.py` has the cleaner functions (`neglected_leads` 297, `assign_cleaner` 314,
  `transfers` 335, `cleaner_leads` 342, `reactivation_sweep` 348, `cleaner_progress` 370) and a router whose 5 routes are
  `/api/growth/followup...` (sequence/CRM/CSV). **Cleaner assignment / reactivation sweep: no caller found by grep** (no route, no
  chat tool, no flow node, no worker references `assign_cleaner` or `reactivation_sweep`). Flows: `flows.py`, `api_flows.py`,
  `views/Flows.tsx` (see s11).
- Source/owner constraints: real-asset drafts or HELD; any-age pending blocks; ownership/commission transfer recorded.
- Remaining: impl present; caller: follow-up drafts integrated (schedules, flows), cleaner functions not integrated; controlled: matrix
  CONTROLLED (10); platform n/a; live: not done; release: open.
- Proof now: `test_followup_lifecycle.py` (10), `test_lead_followups.py`, `test_growth_systems_t215.py`, `test_flows.py`.
- Authority: CC (cleaner caller, if wanted); J (real sends).

## P15 Segmented email / SMS / WhatsApp lifecycle

- Reported history: CONTROLLED. Open: real email/SMS/WhatsApp, A2P approval (E).
- Observed: `operator_ai/lifecycle.py` (`tick` line 421). Routes `/api/ops/lifecycle/plans`, `/plans/{pid}/enroll`,
  `/sequences/{seq_id}/steps`, `/cancel`, `/preferences/{recipient}` GET/PUT (`api_ops.py` 239-251). Worker: `ops_worker.tick_here`
  part `lifecycle`. Flows pre-step checks: `flows.prechecks` (line 1002). Screen `OpsClients.tsx`. Channel capability: `channels_ext`,
  `areas/email_send.py`.
- Source/owner constraints: consent/suppression incl. transactional; recipient-zone quiet hours; stored-only SMS = unavailable.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (16); platform n/a; live: not done (no provider, no A2P);
  release: open.
- Proof now: `test_lifecycle_segments.py` (16), `test_api_ops.py`, `test_flows.py`, `test_exec_email.py`.
- Authority: J (SendGrid/Gmail/SMS accounts, A2P registration); B (inbox readback).

## P16 Rev-share terms, attribution and settlement

- Reported history: BUILT, then CONTROLLED (routes/screens, uncleared funds held, terms before payment). Open: real payments/settlement (E).
- Observed: `operator_ai/rev_share.py`. Routes `/api/ops/rev-share/...` (9; `api_ops.py` 61-77). Chat tool `ops_rev_share`. Screen
  `OpsMoney.tsx`. Invoice step: `ops_features.py` lines 147-160 queue one approval row (`invoice_queued`); it does not call
  `areas/stripe_pay.py` directly (the history row's "not wired to Package 17 invoices" is therefore still literally true: the link is
  the shared approval queue, not a Stripe call).
- Source/owner constraints: same-period retainer credit; regulated-sector block; written terms before any fee.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (15); platform n/a; live: not done; release: open.
- Proof now: `test_rev_share.py` (15), `test_api_ops.py`, `test_exact_money.py`.
- Authority: J (terms, money).

## P17 Invoices, recurring payment links and cash readback

- Reported history: CONTROLLED. Open: real Stripe/Sheets (E). Generation/account re-check at approval, execution and every live call.
- Observed: `areas/stripe_pay.py` (executor area). Reached through `exec_hub` (`generation()` line 127, live gen/account function at
  line 147, binding fingerprint line 193), `api_exec.py` `/api/mbang/exec/...` (10 routes incl. `/actions/{xid}/reconcile`, owner
  only), `ExecCards.tsx`.
- Source/owner constraints: payment link = gate write, owner only; invoice states only from readback; `Idempotency-Key` per step.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED; platform n/a; live: not done (payment links have no
  readback: unknown stays unknown); release: open.
- Proof now: `test_exec_stripe.py`, `test_outgoing_binding.py`, `test_exec_generation_recheck.py`, `test_checkout_truth.py`,
  `test_connect_security.py`.
- Authority: J (Stripe account); B (readback proof).

## P18 No-code signup, activation, sessions and revocation

- Reported history: CONTROLLED / BLOCKED (real mail). Open: real mail delivery and link journey (E).
- Observed: `buyer.py` (router, 33 routes incl. `/api/signup/request`, `/api/signup`, `/api/signup/start`), `tenancy.py`,
  `signup_mail.py` (env `OPERATOR_SIGNUP_MAIL`, default `off`; `provider` mode raises `NotConfigured`, lines 3-24). Screens:
  `web/src/door/Door.tsx` (views signin/signup/join/reset/verify; link token opens verify), `components/buyer.tsx`,
  `views/Members.tsx` (`/api/buyers/...`).
- Source/owner constraints: never claims delivery; sessions end on suspend; reset by link.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (16 + 7); platform: open (public browser run of the door);
  live: not done (no mail provider wired); release: open (SPF/DKIM/DMARC, provider).
- Proof now: `test_signup_nocode.py` (16), `test_launch_signup.py` (7), `test_brand_surfaces.py`, `test_ux1_auth.py`, `test_buyer_isolation.py`.
- Authority: J (mail provider account, domain records); B (mailbox/link proof).

## P19 Member / client onboarding and phased roadmap

- Reported history: CONTROLLED; unchanged in the passes; disposition "None internal". History: "UI does not render roadmap/missing yet
  (Package 47)".
- Observed: `member_onboard.py` (router: `GET/POST /api/tenant/onboard`, lines 258-261; `build_roadmap`), `agents/onboarding.py`.
  Screen `views/Onboarding.tsx` (`/api/onboarding`). Grep of `Onboarding.tsx` for `roadmap` or `missing` found nothing, so the
  history row's UI gap is not evidenced as closed; this is flagged in the summary as a matrix/code discrepancy ("None internal" vs
  an unrendered roadmap).
- Source/owner constraints: done only with every required intake incl. avatar and 90-day goal; no dates; BLOCKED phases named.
- Remaining: impl present; caller: routes integrated, roadmap rendering not evidenced; controlled: matrix CONTROLLED (8 + 7); platform
  n/a; live: not done; release: open.
- Proof now: `test_onboarding_roadmap.py` (8), `test_ux1_onboard.py` (7).
- Authority: CC (confirm or render the roadmap in the UI).

## P20 Durable member and per-client memory

- Reported history: CONTROLLED. Disposition: member rules and memory in every generation path; None internal. History: generators
  not yet switched to `context_for` ids.
- Observed: `member_memory.py`, `client_memory.py`, `agent_memory.py`. `agent_memory.context_for` is called in `agent.py` lines
  1306 and 2393 and `agents/coach.py` line 51 (history gap closed in code). Client memory routes `api_clients.py` `/api/mbang/clients`
  (`views/Fulfilment.tsx` uses `/api/clients`). Member memory reached through chat.
- Source/owner constraints: provenance, versions, tombstones, caps; SECRETISH refuses 32+ char tokens.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (11 + 18); platform n/a; live: not done; release: open.
- Proof now: `test_memory_durability.py` (11), `test_member_memory.py`, `test_member_memory_context.py`, `test_client_memory.py`,
  `test_agent_memory_recall.py`.
- Authority: CC.

## P21 Ad/copy/VSL scripting and creative diversification

- Reported history: CONTROLLED. Open: real provider output (E). History: "Not wired to chat tools"; cadence thresholds heuristic;
  `ad_compliance` flags "vacancy".
- Observed: `creative_brief.py`. Routes `/api/ops/creative-brief` GET/POST (`api_ops.py` 357-359). Chat tool `ops_creative_brief`
  (history gap closed). Screen `OpsGrowth.tsx`. Consumers `ad_playbook.py`, `agent_research_ads.py`, `full_build.py`,
  `delivery_steps.py`, `book_funnel.py`. `hook_lab` via `api_methodlab.py` `/api/methodlab/hooks` and the `agent_methodlab` chat
  tools (`agent.py` 452). Ad copy restrictions kept by `ad_guard` (functions in `mbang.py`, `full_build.py`).
- Source/owner constraints: one buying reason per variant; approval before any native write.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (32); platform n/a; live: not done; release: open
  (cadence thresholds and the "vacancy" term are unconfirmed heuristics).
- Proof now: `test_creative_diversification.py` (32), `test_book_funnel.py`, `test_meaning_stream.py`, `test_method_lab.py`.
- Authority: CC; J (threshold confirmation).

## P22 Media review, actual creative generation and cuts

- Reported history: CONTROLLED. Open: real provider generation (E); media/video/voice-clone calls behind the mandatory spend gate.
- Observed: `video_ads.py`, `agent_video.py`, `creative_cut.py`, `creative_gate.py`, `media_video.py`, `media_providers.py` (all import
  `ai_ledger`). Routes `api_video.py` `/api/mbang/agent/video_ads/...`, `api_agent.py`. Screens `components/VideoAdsCard.tsx`
  (`/agent/video_ads/`), `components/AdGenerator.tsx` (`/creatives/generate`, `/jobs/`, `/live`). Windows ffmpeg fixes in `video_ads.py`.
- Source/owner constraints: BLOCKED media when rights missing; verify-before-done; tenant binding; rights revocation.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (9 + video/cut sets, local ffmpeg); platform: open
  (Linux ffmpeg path); live: not done (Higgsfield/xAI image/video under the ledger); release: open.
- Proof now: `test_media_review_truth.py` (9), `test_video_ads.py`, `test_video_ads_chat.py`, `test_video_ads_tiktok.py`,
  `test_video_ads_live.py`, `test_creative_cut.py`, `test_creative_gate.py`, `test_spend_mandatory.py`, `test_higgsfield_api.py`.
- Authority: J (provider accounts, spend); B (visual judgement).

## P23 Cross-platform ad analytics and evidence-based fixes

- Reported history: CONTROLLED. Open: real ad accounts (E). `zero`/`delayed` states added.
- Observed: `ads_analysis.py`, `areas/ads_fix.py`. Routes `api_ads.py` `/api/mbang/ads-analysis` (5; demo thumbnails are DEV_ONLY).
  Screens `views/AdsOps.tsx`, `views/Actions.tsx` (`/api/ads`). Consumers `office.py`, `client_memory.py`.
- Source/owner constraints: profitable-ad protection; MIN_SAMPLE suppression; proposals only; no cross-currency ratio.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (17 + existing); platform n/a; live: not done; release: open.
- Proof now: `test_ads_analysis.py`, `test_ads_analysis_evidence.py` (17), `test_strategy_manifests.py`.
- Authority: J (Meta/Google/TikTok accounts); B.

## P24 Faithful Thunder Dome campaign construction

- Reported history: CONTROLLED / BLOCKED (native audiences). **Special case: native ad capability blocked.** Open: native 3-second
  exclusion audiences with live readback (E); `wire_shape_verified=False`; launches without exclusion audiences stay PAUSED;
  `special_ad_categories` must be a reviewed input.
- Observed: `ad_strategies.py` (`wire_shape_verified=False` at line 720), `meta_ads.py`, `agents/ads_ops.py`. Routes `api_meta.py`
  `/api/mbang/meta` (15). Screen `components/MetaCards.tsx` (`${ASK_API}/meta`). Every launch is an `exec_hub` proposal.
- Source/owner constraints: exact ABO split; exclusions in targeting; publish-first STOP without exclusions.
- Remaining: impl present (manifest/compile); caller integrated; controlled: matrix CONTROLLED (30 + 40); platform n/a; live: not
  done and blocked (native capability unverified); release: open.
- Proof now: `test_ad_strategies.py` (30), `test_meta_run_ads.py` (40), `test_strategy_manifests.py`, `test_api_meta.py`, `test_meta_live.py`.
- Authority: J (ad account, special-ad-category review); B (rule JSON verification against the Graph API).

## P25 Hammer Them / Venus Fly Trap / Forester retargeting (+25-F, 25-H, 25-V/R, Harvester)

- Reported history: CONTROLLED / BLOCKED (native). **Special case: native ad capability blocked.** Open: native events/audiences live
  (E); PracticeGraph cannot simulate CBO (`meta_graph.py`); crosspost / 365-day retention are capability flags.
- Observed: same modules, routes and screen as P24 (`ad_strategies.py` builders forester/hammer/venus/harvester).
- Source/owner constraints: same audience across bins; expansion off; no sales CTA in Hammer; 10 s goal for Venus.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (fixture graph cannot model CBO); platform n/a; live: not
  done and blocked; release: open.
- Proof now: `test_ad_strategies.py`, `test_meta_run_ads.py`, `test_strategy_manifests.py`.
- Authority: J; B.

## P26 Scaling, creative fatigue and budget allocation (+26-C cyclic)

- Reported history: CONTROLLED. Open: real accounts (E). Exact +20 % scaling; warm frequency is not cold fatigue.
- Observed: `ad_strategies.py` (`budget_change`, `kill_check`, `cyclic_ladder`), `meta_ads.verdict(policy)`. Route/screen as P24.
- Source/owner constraints: portfolio > 100 % rejected; learning-phase and cash caps; profitable low-CTR protected.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED; platform n/a; live: not done; release: open.
- Proof now: `test_ad_strategies.py`, `test_meta_run_ads.py`, `test_exact_money.py`.
- Authority: J; B.

## P27 Personalized hosted VSL / call funnels

- Reported history: CONTROLLED. Open: public hosting/DNS/TLS (E); page lifecycle recorded up to `approved_publication`, never "public"
  without an external readback. History: intake-card proof still auto-confirmed.
- Observed: `vslfunnel.py` (router, 14 routes; `POST .../{slug}/publish` line 2065; `journey.record_approved_publication` line 1642),
  `sites.py` (`published.public_verified = False` line 532; `edit` line 432), `areas/publish_site.py`. Screen `components/VslFunnelCard.tsx`.
  SOP fidelity via `sop_ledger.faithful_check` (P02).
- Source/owner constraints: plain price; one CTA; no inflated stack; only the approved watch page indexed.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (10 + funnel sets); platform: open (real 360 px browser,
  video provider); live: not done; release: open (hosting, DNS, TLS).
- Proof now: `test_vsl_funnel_complete.py` (10), `test_vslfunnel.py`, `test_sites.py`, `test_agentichard_publish.py`, `test_funnel_live.py`.
- Authority: J (domain, hosting); B (public readback).

## P28 Personalized webinar build / run / replay (+28-C/W)

- Reported history: CONTROLLED. **Special case: Zoom/YouTube hosting explicitly unsupported (E)**; real broadcast (E). History:
  cross-process enqueue idempotency relies on a DB check (no unique index).
- Observed: `webinarrun.py` (router, 20 routes under `/s/{slug}/x/...`; the room renders a YouTube embed or a "Join on Zoom" link,
  lines 999-1002, and hosts neither), `webinar_system.py` (router, 17 routes `/w/{eid}/...`; `create(text, user, ..., template=,
  variant=)` line 621), `webinar_chain.py`, `areas/webinar.py`, `agents/webinar_ops.py`. Screens `components/WebinarRunCard.tsx`,
  `views/WebinarOps.tsx` (`/api/webinar`). Registration fires no conversion event of its own (W5 note; see P48).
- Source/owner constraints: live Q&A promised only when live and staffed; on-demand never labelled LIVE; honest per-viewer deadline.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (14 + lifecycle sets); platform: open (browser, SMS);
  live: not done (no broadcast, hosting unsupported); release: open.
- Proof now: `test_webinar_states.py` (14), `test_webinarrun.py`, `test_webinarrun_personal.py`, `test_webinarrun_evals.py`,
  `test_webinar_system.py`, `test_webinar_lifecycle.py`, `test_webinar_task_unique.py`, `test_webinar_chain.py`.
- Authority: J (platform accounts); B.

## P29 Book / challenge funnels and offer ascension

- Reported history: CONTROLLED. Open: real payments (E). Decimal deposits; goal-engine Scenario B entitlements.
- Observed: `challenge.py`, `book_funnel.py`. Routes `/api/ops/book-funnel`, `/book-funnel/copy-check`, `/api/ops/challenge/manifest`,
  `/challenge/manifests`, `/challenge/fit` (`api_ops.py` 369-377). UI screen: none found by grep for these paths in `web/src`. Chat
  tool: none in `chat_ops_tools.TOOLS`; `mbang.py` imports `book_funnel`. Member path today is the API (ops_member role).
- Source/owner constraints: pricing without countdown resets; atomic payment -> ticket; deposit = collected + receivable.
- Remaining: impl present; caller: routes only, no screen; controlled: matrix CONTROLLED (26 + 9), multi-process untested; platform
  n/a; live: not done; release: open.
- Proof now: `test_challenge.py` (26), `test_book_funnel.py` (9).
- Authority: CC (screen, if wanted); J (payments, hosting).

## P30 Client fulfilment and task execution

- Reported history: CONTROLLED. Open: live integrations (E).
- Observed: `fulfilment_state.py`, `agents/fulfilment.py`. Routes `/api/ops/fulfilment/clients/{client}/plan`, `/clients/{client}`,
  `/tasks/{tid}`, `/tasks/{tid}/{action}` (`api_ops.py` 381-387) plus legacy `/api/fulfilment` (`app.py` CLIENT_ALLOW). Screens
  `views/Fulfilment.tsx`, `OpsClients.tsx`.
- Source/owner constraints: done only with artifact + readback; failures block with reasons.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (6 + 1); platform n/a; live: not done; release: open.
- Proof now: `test_fulfilment_state.py` (6), `test_v2.py`.
- Authority: CC; B (live readbacks).

## P31 Reporting, KPIs, financial exports and EOD cadence

- Reported history: CONTROLLED. Open: live CRM/booking feeds (E). Reporting routes, EOD worker, exact sums added.
- Observed: `reporting.py`. Routes `/api/ops/reporting/clients/{client}/measurements` GET/POST, `/report`, `/export` (owner; via
  `exec_hub.propose("sheets", ...)`), `/eod`, `/eod/config` (`api_ops.py` 81-91). Worker `ops_worker._eod` (yesterday's local day once).
  Screen `OpsClients.tsx`. `areas/sheets.py` executor.
- Source/owner constraints: provenance per number; no record never 0; collected vs contracted labelled.
- Remaining: impl present; caller integrated (member entry; not yet pulling live CRM/booking tables); controlled: matrix CONTROLLED (8);
  platform n/a; live: not done (no Sheets run); release: open.
- Proof now: `test_reporting_truth.py` (8), `test_api_ops.py`, `test_exact_money.py`, `test_exec_sheets.py`.
- Authority: J (Sheets account); CC (live table pulls).

## P32 Retention star, renewals, upsells and win-back

- Reported history: BUILT ("No HTTP routes yet"), then CONTROLLED (routes, daily worker). Open: real sends (E).
- Observed: `retention.py`. Routes `PUT /api/ops/retention/clients/{cid}/evidence`, `GET /clients/{cid}`, `POST /clients/{cid}/drafts`,
  `GET /onboarding-sequence` (`api_ops.py` 95-101). Worker `ops_worker._retention`. Chat tool `ops_retention`. Screen `OpsClients.tsx`.
  `beyond.community_health` separated; `GET /api/beyond/star` still exists (`api_v3.py`).
- Source/owner constraints: unknown pillar never pass/fail; touchpoints as owner proposals; drafts queue only.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (9); platform n/a; live: not done; release: open.
- Proof now: `test_retention_star.py` (9), `test_api_ops.py`.
- Authority: J (sends); CC.

## P33 Hiring, scorecards, capacity and team management

- Reported history: BUILT ("No UI/route wiring"), then CONTROLLED (routes and screens; no automatic decisions); None internal.
- Observed: `hiring.py`, `team_ops.py`. Routes `/api/ops/hiring/roles...` (9) and `/api/ops/team/plan` (`api_ops.py` 105-127, owner).
  Chat tool `ops_team_plan`. Screen `OpsTeam.tsx`.
- Source/owner constraints: earnings claims block a job post; protected-trait validator; owner decides every hire.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (12 + existing); platform n/a; live: not done (nothing
  posted or hired); release: open.
- Proof now: `test_hiring_lifecycle.py` (12), `test_hiring.py`, `test_api_ops.py`, `test_content_policy.py`.
- Authority: J (any posting or decision).

## P34 Sales-call review and coaching loop

- Reported history: CONTROLLED; unchanged in the passes. Open: real recordings with consent (E). Product decision: buyers get 403 on
  `/api/methodlab`.
- Observed: `convo_audit.py`, `call_review.py`, `deep_review.py`, `api_methodlab.py` (prefix `/api/methodlab`, 19 routes),
  `agent_methodlab.py` (chat tools, `agent.py` 452). Call routes `api_v3.py` `/api/calls/consent`, `/consent/{cid}/withdraw`,
  `/review`, `/drills/{did}/done`. Screens `views/Calls.tsx`, `components/DeepReview.tsx`. No `web/src` reference to `/api/methodlab`
  found by grep (method lab is chat-reached).
- Source/owner constraints: consent negatives incl. wrong tenant/call; verbatim quote check; tone/gesture needs consented media + model.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (~40 + 3 + deep review); platform n/a; live: not done;
  release: open.
- Proof now: `test_convo_audit_fidelity.py`, `test_method_lab.py`, `test_deep_review.py`, `test_call_json_harden.py`.
- Authority: J (recording consent); B (model-based tone judgement).

## P35 Objection drills and spaced repetition

- Reported history: CONTROLLED. History: `/api/beyond/drills` used the shared owner deck; disposition: per-member decks with
  migration and rollback; None internal.
- Observed: `beyond.py`. Routes `GET /api/beyond/drills` -> `beyond.drills_for(u)`, `POST /api/beyond/drills/{cid}` -> `grade_for(u, ...)`
  (`api_v3.py` 598-601; dependency `OWNER_REAL`). Screens `views/Beyond.tsx`, `views/Coach.tsx`. Call drills also at `/api/calls/drills`.
- Source/owner constraints: mastery after 3 spaced correct recalls; truthful model/voice labels; gated role-play.
- Remaining: impl present; caller integrated (member-bound); controlled: matrix CONTROLLED (6 + beyond); platform n/a; live: not done;
  release: open.
- Proof now: `test_objection_drills.py` (6), `test_drill_per_member.py`, `test_beyond.py`.
- Authority: CC.

## P36 Content calendar, repurposing and social publishing

- Reported history: CONTROLLED. Open: real publication (E).
- Observed: `content_engine.py`. Routes `/api/ops/content/assets` GET/POST, `/calendar`, `/calendars` (`api_ops.py` 327-333). Chat tool
  `ops_content_calendar`. Screen `OpsGrowth.tsx`. Publishing: `areas/social_schedule.py`, `areas/social_meta.py` (executor areas).
- Source/owner constraints: owned/licensed assets only; BLOCKED for missing rights; article before link.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (6 + 3); platform n/a; live: not done; release: open.
- Proof now: `test_content_engine.py` (6), `test_exec_social_schedule.py`, `test_exec_social.py`.
- Authority: J (social accounts).

## P37 Owner command centre and operational visibility

- Reported history: CONTROLLED. History: `OwnerCommand.tsx` read removed fields; disposition: reads the real response, freshness shown,
  unknown never 0; None internal.
- Observed: `owner_command.py` (router `/api/owner/command`, 9 routes; owner-only), `metrics.py` (`error_rate_pct` None + `data_status`).
  Screen `views/OwnerCommand.tsx` (line 170 renders `null` as "no data"; line 363 states request/reply text stays in the member's
  workspace). `views/CommandCentre.tsx` is the older dashboard (`/api/dashboard`, `/api/owner/brief`).
- Source/owner constraints: no message bodies or private memory in the owner view; providers never green when partial.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (9 + fixes); platform n/a; live: not done; release: open
  (per-member provider state not computed, history row).
- Proof now: `test_owner_command.py`, `test_owner_command_truth.py` (9), `test_web_ops_screens.py`.
- Authority: CC.

## P38 Durable multi-agent planning and action orchestration

- Reported history: CONTROLLED. Open: `SystemAdapter` has no live calendar read / CRM write (E). History: single-process threads
  simulate workers; `queue_ads` crash-before-record -> honest unknown.
- Observed: `goals.py` (`tick` 1145 also runs `goal_engine.tick`; `start_ticker` 1165, started from `app.py` 54), `api_goals.py`
  (`/api/mbang/goals`, 20 routes incl. `POST /{rid}/resolve_unknown` line 139), `goal_adapters.py`, `task_events.py`. Screens
  `components/GoalCard.tsx` (`${ASK_API}/goals`), `views/GoalRuns.tsx`, `views/Goals.tsx`.
- Source/owner constraints: atomic claims; unknown-outcome holds; cancel expires approvals.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (15 + 18); platform: open (distributed exactly-once on a
  multi-process host); live: not done; release: open.
- Proof now: `test_goals.py` (18), `test_goals_durability.py` (15), `test_goal_scenarios.py`, `test_task_events.py`, `test_exec_google_ads.py`.
- Authority: B (multi-process host); J (live adapters' accounts).

## P39 Per-member native computer / browser

- Reported history: CONTROLLED (browser) / BUILT (Linux desktop) / BLOCKED. **Special cases: Linux desktop unverified; W7 forwarding done
  in code, unverified on a real multi-process host.** Open: Linux desktop runtime (E/V); sticky routing for multi-worker live sessions
  (W, addressed by W7 as `OPERATOR_WORKER_URL` forwarding with an honest 503 `worker_elsewhere`); WebSocket transport dependency (E);
  job token not yet wired into `browse_job.py` (history).
- Observed: `agentpc/sandbox.py`, `egress.py`, `runner.py`, `tools.py`, `apps.py`, `browser_session.py` (PlaywrightDriver, Edge here),
  `desktop_runtime.py` (`probe` line 45 returns `unsupported` or `unverified`, never `available`), `browser_service.py`. Routes
  `api_browser.py` `/api/browser` (22; 503 `worker_elsewhere` at line 82), `/api/progress/events|tasks|stream`; `api_agentpc.py`
  `/api/agentpc` (15). Screens `views/Computer.tsx`, `components/BrowserPane.tsx`, `components/TaskProgress.tsx`. Runtime doc:
  `docs/MEMBER_COMPUTER_RUNTIME.md` (Builder verification steps in section 8).
- Source/owner constraints: member's own Windows desktop never used; one allow-listed app per desktop session; no recordings.
- Remaining: impl present (browser; desktop driver Linux-only); caller integrated; controlled: matrix CONTROLLED for the browser with
  fixture pages (skips: no Linux desktop, no Chrome at /usr/bin); platform: open (Linux `test_linux_desktop_real`, multi-process
  forwarding, launcher-level namespaces/cgroups for desktop); live: not done; release: open (apt packages, optional `websockets`).
- Proof now: `test_agentpc_isolation.py` (24), `test_agentpc.py`, `test_agentichard_agentpc.py`, `test_member_computer_lifecycle.py`,
  `test_browser_handoff.py`, `test_browser_worker_routing.py`, `test_task_events.py`, `test_egress_dns.py`, `test_browser_service.py`,
  `test_browser_watchdog.py`.
- Authority: B (Linux host run, `AGENTPC_REAL=1`, `OPERATOR_DESKTOP_REAL=1`); CC (`browse_job` token wiring).

## P40 Voice conversations and native voice tools

- Reported history: CONTROLLED (typed) / BLOCKED (audio), then CONTROLLED (fixture) + local engine verified on this machine / BLOCKED.
  **Special case: Linux voice path absent (Windows `System.Speech` only).** Open: real microphone/speaker journey (V); provider audio
  and consented clone voicing (E).
- Observed: `voice.py`, `voice_audio.py` (`SapiAdapter` via `powershell.exe`; `sys.platform != "win32"` -> no engine, capability
  `unsupported`, line 253), `voice_clone.py`, `voice_agent.py`. Routes `api_audio.py` `/api/voice/audio` (12: capabilities, consent,
  sessions, segments, turns, interrupt, cancel, end, delete audio); `api_v5.py` `/api/voice/agent...` (typed). Screens
  `components/VoiceAudio.tsx`, `views/VoiceAgent.tsx` (`/api/voice/clone...`). `docs/CAPACITY_700.md` notes the STT runtime
  (faster-whisper) is missing from `deploy_prereqs`.
- Source/owner constraints: source-free spoken text; clone consent bound to sample hash and the member's own name; provider deletion
  only after readback.
- Remaining: impl present (Windows engine only); caller integrated; controlled: matrix CONTROLLED (12 + audio); platform: open (no
  Linux STT/TTS engine; real device); live: not done (ElevenLabs clone, provider audio); release: open.
- Proof now: `test_voice_binding.py` (12), `test_voice_audio.py`, `test_voice_style.py`.
- Authority: B (Linux engine choice and install, device run); J (provider accounts, clone consent policy).

## P41 All outgoing approvals, receipts and no-replay safety

- Reported history: CONTROLLED. Disposition: re-checks everywhere incl. channel replies; flow cards owner-only; None internal. History:
  payment links have no readback; purchased/booked suppression hook has no registrant.
- Observed: `exec_hub.py` (gate `write`, `tick` 620, `reconcile` 635), `action_safety.py`, `areas/email_send.py`, `agent_exec.py`,
  `auth.py`. Routes `api_exec.py` `/api/mbang/exec/areas...`, `/actions/{xid}`, `/actions/{xid}/reconcile` (owner), `/actions/{xid}/decide`.
  Screen `components/ExecCards.tsx`. Flow-card decisions dispatch through `db.py` line 252 (`flows.on_queue_decision`).
- Source/owner constraints: real receipts or none; unknown outcome held, never retried.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (23 + 98 across executor sets); platform n/a; live: not done
  (no provider receipt); release: open.
- Proof now: `test_outgoing_binding.py` (23), `test_api_exec.py`, `test_agent_exec.py`, `test_exec_email.py`, `test_exec_stripe.py`,
  `test_exec_sheets.py`, `test_exec_ghl.py`, `test_exec_google_ads.py`, `test_exec_tiktok.py`, `test_exec_notify.py`, `test_exec_publish.py`,
  `test_exec_social.py`, `test_exec_booking.py`, `test_exec_calendly.py`, `test_exec_polish.py`, `test_exec_generation_recheck.py`,
  `test_spend_guard.py`, `test_outgoing_paths.py`, `test_agentichard_safety.py`.
- Authority: B (receipts); J (accounts).

## P42 Paid xAI evaluation readiness and authoritative ledger

- Reported history: BUILT / BLOCKED (activation), then BUILT/CONTROLLED / BLOCKED. **Special case: AI ledger HELD; $40 total including
  the $15 smoke slice.** Open: Builder verifies pricing, `ai_ledger init`, activation record (E); pricing figures are placeholders.
- Observed: `ai_ledger.py` (`init_ledger` line 467, CLI `__main__` line 1026), `ai_pricing.json` (xai grok entries), `llm.py` mandatory
  gate (lines 176-199: `ai_ledger.begin/finish/failed`; `ledger_status`, `block_reason`), `ai_eval.py` (dry-run runner), `readiness.py`
  (REAL_OK needs an ACTIVE ledger when enforced). Caller: no member route; owner CLI and the gate inside every chargeable path.
  Enforcement only with `OPERATOR_AI_LEDGER=1` (history row).
- Source/owner constraints: no paid call until a human writes the activation record (candidate/model/provider/pricing/rubric).
- Remaining: impl present; caller integrated (gate); controlled: matrix CONTROLLED (15); platform n/a; live: not done (no paid call
  made; smoke slice not run); release: open (activation record, pricing verification, rubric executor).
- Proof now: `test_ai_ledger.py` (15), `test_spend_mandatory.py`, `test_access_and_budget.py`, `test_exact_money.py`, `test_readiness.py`.
- Authority: J (spend approval, $40 cap); B (pricing verification, `init`, activation record).

## P43 Public production, backups/restores and 700-user capacity

- Reported history: BUILT / BLOCKED (release gates), then CONTROLLED / BLOCKED. **Special case: `scripts/migrate_demo_default.py` exists,
  not run** (W6: new databases default `demo` 0; existing ones wait; adapter fixture tables keep DEFAULT 1, unreviewed). Open: Linux
  deployment, real-store full backup, representative 700-member load (E/V); `db.py` migration review (W). History: 23 legacy scripts
  and `config.py`/`knowledge_store.py` default to `/workspace` paths.
- Observed: `scripts/load_probe.py`, `load700.py`, `ks_hydration_check.py`, `state_backup.py`, `backup.sh`, `backup_catchup.sh`,
  `backup_verify.sh`, `backup_retention.py`, `restore.sh`, `restore_drill.py`, `deploy_prereqs.py`, `migrate_demo_default.py`;
  `readiness.py` (`/healthz`, `/readyz` in `app.py` 575/582), `live_ops.install_production_guard` (`app.py` 1224), `db.py` lines 55-59
  (`demo INTEGER DEFAULT 0`). `docs/RELEASE_RUNBOOK.md`, `docs/CAPACITY_700.md` (local HTTP probe: 200 concurrent PASS, 700 FAIL with
  73 % refused connections on one Windows uvicorn process; nothing AI-shaped exercised), `docs/PRODUCTION_DATA_AUDIT.md`.
- Source/owner constraints: 2xx-only success; no replay after restore; costed 700-member plan NOT executed.
- Remaining: impl present; caller: operator scripts (no member path, by design); controlled: matrix CONTROLLED (29 + readiness),
  bounded by `TEST_EXCLUSIONS_WINDOWS` sections A-C (mode bits, flock, cron, watchdog, venv); platform: open (Linux layout, split DB,
  2+ workers, full-store backup rehearsal, 700-member representative load); live: not done; release: open (server/DNS/TLS, SPF/DKIM/
  DMARC, vault key escrow, off-site backups, RTO/RPO, alerts, migration run, pilot approval).
- Proof now: `test_release_prep.py` (29), `test_readiness.py`, `test_readiness_candidate.py`, `test_production_isolation.py`,
  `test_backup_restore_full.py`, `test_backup_restore.py`, `test_migrate_demo_default.py`, `test_deploy_bundle.py`, `test_ent_multiprocess.py`.
- Authority: B (host, deployment, restore drill, load run); J (pilot/load approval, paid AI share); user (running the migration locally).

## P44 Actual Grok Bot product embedding / API parity

- Reported history: CONTROLLED / BLOCKED (rights). **Special case: Grok embedding rights unverified.** History: classic UI
  `static/index.html` still had citation promises.
- Observed: `grok_parity.py`, `docs/GROK_PARITY_STATUS.md`. Route `GET /api/ops/grok-parity` (owner; `api_ops.py` 423). No UI screen for
  that route found by grep (`grok` appears only in text of `OwnerCommand.tsx`, `VoiceAudio.tsx`). `operator_ai/static/index.html` exists;
  a case-insensitive grep for "citation" / "cites every" / "cited" in it returned nothing, so the history row's note is not reproduced
  by grep (listed in the summary as a code-ahead-of-matrix item, not a gap).
- Source/owner constraints: 11 native features inventoried with file:line evidence; parity "unsupported" until rights/API/terms verified.
- Remaining: impl present; caller integrated (owner route); controlled: matrix CONTROLLED (11; one evidence-pointer test is
  snapshot-only); platform n/a; live: not done; release: blocked on rights (E).
- Proof now: `test_grok_parity_honesty.py` (11), `test_brand_surfaces.py`, `test_web_ops_screens.py`.
- Authority: J (rights, commercial terms); B (API/SDK verification).

## P45 Accountability, check-ins and escalation

- Reported history: CONTROLLED; unchanged; None internal. History: closing on a corrected check-in happens at the next sweep
  (`app.py` not wired); `risk_window_days` not in settings defaults.
- Observed: `agents/accountability.py` (`run` line 204, `close_task` line 65; docstring line 9: the sweep closes the task). Routes
  `POST /api/accountability` (`app.py` 709, launches the sweep), `POST/GET /api/checkin` (`app.py` 1032-1045: inserts, updates
  `last_checkin`, returns `score_one`; no close call, so the history note still holds). Screens `views/Accountability.tsx`,
  `views/Checkin.tsx`, `views/Home.tsx`.
- Source/owner constraints: nudge once per window; stage/resource-aware next steps; contactability respected.
- Remaining: impl present; caller integrated (close at next sweep, not on submit); controlled: matrix CONTROLLED (13 + 1); platform n/a;
  live: not done; release: open.
- Proof now: `test_accountability_dedupe.py` (13), `test_v2.py`.
- Authority: CC.

## P46 Member-owned integrations and connection lifecycle

- Reported history: CONTROLLED. Open: real OAuth providers (E). History: exec_hub wiring of `check_generation/live_values` was
  "Builder/41-owned"; disposition: identical re-save keeps the generation, a credential change bumps it.
- Observed: `connections.py`, `oauth_connect.py`, `api_oauth.py` (`/api/oauth/...`, 6 routes). `exec_hub.py` carries the generation
  stamp (`generation(cid)` line 127; live gen + account hash function at line 147; binding at 193). No functions literally named
  `check_generation` or `live_values` exist in `exec_hub.py`; the names in the history row do not match the code, the behaviour is
  what the disposition describes. Screens `components/ExecCards.tsx` (`/api/oauth/`), `components/connections.tsx`,
  `components/OAuthReturn.tsx`.
- Source/owner constraints: tenant/user/cid-bound single-use state; scope-expansion refusal; `invalid_grant` -> revoked.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (13 + 17); platform n/a; live: not done (no real consent/
  refresh/revocation); release: open.
- Proof now: `test_connection_lifecycle.py` (13), `test_oauth_connect.py`, `test_connect_security.py`, `test_exec_generation_recheck.py`.
- Authority: J (provider apps and accounts); B.

## P47 Enterprise UI, mobile and accessible member journey

- Reported history: CONTROLLED. **Special case: consent banner measured (117 px at 375 px, two 44 px buttons), not viewed.** Open:
  screen-reader run (V). History: signed-in screens checked statically; `OwnerCommand.tsx` follow-up (closed, see P37).
- Observed: `web/src/door/Door.tsx`, `web/src/lib/a11y.ts`, the six Ops screens, `Flows.tsx`, `GoalRuns.tsx`, `Computer.tsx`,
  `VoiceAudio.tsx`; brand strings "MBang AI" (`signup_mail` template, UI). Checks: `npm run build` and `npm run check` exit 0 at the pins.
- Source/owner constraints: brand exactly "MBang AI" (the addendum's "MBank AI" is a typo); AA contrast; no div-onClick.
- Remaining: impl present; caller n/a (it is the caller); controlled: matrix CONTROLLED (20 static rules + build/check); platform: open
  (real phone at 360 px, screen reader, public browser); live: not done; release: open.
- Proof now: `test_web_a11y_static.py` (20), `test_brand_surfaces.py`, `test_web_ops_screens.py`, `test_fix3_setup_a11y.py`,
  `test_fix3_brand.py`, `test_ui_headless.py`.
- Authority: B (device and screen-reader run); CC.

## P48 Qualified conversion / pixel conditioning and staged cyclic campaigns

- Reported history: CONTROLLED. W5 done for the only ad sender in the repo (funnel `<img>` pixel): tags need the visitor's opt-in,
  a published page and the bound pixel; a call booking no longer fires CompleteRegistration. **Special case: webinar registration has
  no conversion event yet; no server-side conversions sender exists.** History: "Ad senders do not yet call `journey.tracking_decision`"
  (closed by W5 for the funnel pixel).
- Observed: `vslfunnel.py` lines 585-656 (`journey.tracking_decision(...)` at 619; `EVENT_MATRIX`/`tracked_events`), `journey.py`
  (`tracking_decision` line 173), `ad_strategies.cyclic_ladder`. `webinarrun.py` builds pages with a pixel CSP entry (line 1117) but
  fires no registration conversion. Caller: the published funnel page (P27) and the member's tracking consent cookie.
- Source/owner constraints: Lead only for the qualified route; Schedule only when confirmed; opt-in off by default, revocable.
- Remaining: impl present (funnel pixel); caller integrated for the funnel; webinar conversion and server-side sender absent;
  controlled: matrix CONTROLLED; platform: open (real browser pixel delivery); live: not done (no provider pixel write activated);
  release: open.
- Proof now: `test_tracking_consent.py`, `test_journey_states.py`, `test_reminder_ladder.py`, `test_ad_strategies.py`, `test_vslfunnel.py`,
  `test_vsl_funnel_complete.py`.
- Authority: CC (webinar event, future server-side sender through the same gate); J (pixel/account).

## P49 Operational capacity / growth mapping beyond revenue math

- Reported history: CONTROLLED. None internal. History: proposal-only; no UI wiring yet (closed by disposition).
- Observed: `capacity_model.py`; `hiring.capacity_need`, `team_ops.py`, `team_cadence.py`. Routes `POST/GET /api/ops/team/capacity`
  (`api_ops.py` 123-125, owner). Chat tool `ops_team_plan`. Screen `OpsTeam.tsx`.
- Source/owner constraints: a new offer does not inherit a close rate; no hire/fire/pay fields; fixtures labelled DEMO.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (10); platform n/a; live: not done; release: open.
- Proof now: `test_capacity_model.py` (10), `test_hiring_lifecycle.py`, `test_team_cadence.py`, `test_exact_money.py`.
- Authority: CC.

## P50 Ethical profile funnel, positioning and market-awareness loop

- Reported history: CONTROLLED. Disposition: profile funnel routes; None internal. History: no fetching/route wiring.
- Observed: `profile_funnel.py`. Routes `/api/ops/profile-funnel/align`, `/authority-check`, `/observations` GET/POST, `/copy-check`,
  `/engagement` (`api_ops.py` 275-285). UI screen: none found by grep for `profile-funnel` in `web/src`. Chat tool: none. Consumer
  `ops_features.py` only. Member path today is the API (ops_member role).
- Source/owner constraints: authority claims only from evidenced proof; engagement never authorises a DM; observations carry URL/time/
  uncertainty.
- Remaining: impl present; caller: routes only, no screen; controlled: matrix CONTROLLED (9); platform n/a; live: not done (no
  fetching); release: open.
- Proof now: `test_profile_funnel.py` (9).
- Authority: CC (screen, if wanted).

## P51 Thinking-time facilitation, priority and time-blocked execution

- Reported history: BUILT, then CONTROLLED (routes and screen); None internal. History: no live calendar/commitment source.
- Observed: `thinking_time.py`; `office.py` day-plan blocks; `provenance.py`. Routes `/api/ops/thinking-time/questions`, `/sessions`
  GET/POST, `/blocks`, `/rank` (`api_ops.py` 403-411). Chat tool `ops_thinking_time`. Screen `OpsMine.tsx`.
- Source/owner constraints: proposals only; 7 %-of-1M correction kept with internal provenance.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (10 + office); platform n/a; live: not done; release: open.
- Proof now: `test_thinking_time.py` (10), office tests (`test_office_chat.py`, `test_viktor_office.py`, `test_member_office_cards.py`).
- Authority: CC.

## P52 Lead magnets, audience-triggered value and verified fulfilment

- Reported history: CONTROLLED. Open: delivery needs a hosting readback (E). History: no platform webhook; re-opt-in after withdrawal
  stays suppressed (policy question).
- Observed: `lead_magnet.py`. Routes `/api/ops/lead-magnets/ladder`, `/assets`, `/weekly-plan`, `/withdraw`, `/captures/{cid}`,
  `/captures/{cid}/fulfil` (owner approval), `/{magnet}`, `/{magnet}/captures`, `/{magnet}/paths` (`api_ops.py` 255-271). Chat tool
  `ops_lead_magnets`. Screen `OpsGrowth.tsx`. Flow keyword triggers in `flows.py`; `lifecycle.py` consumer.
- Source/owner constraints: affirmative opt-in and exact keyword capture; withdrawal cancels fulfilment; BLOCKED when the asset is unverified.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (9); platform n/a; live: not done; release: open (policy
  on re-opt-in).
- Proof now: `test_lead_magnet.py` (9), `test_lifecycle_segments.py`.
- Authority: J (re-opt-in policy, platform webhooks); CC.

## P53 Sales-team operating cadence, enablement and delegation QA

- Reported history: BUILT, then CONTROLLED (routes and screen); None internal. History: outbound cap is a literal in
  `beyond.setter_league`; keyword guards are rules not tone proof.
- Observed: `team_cadence.py`. Routes `/api/ops/team-cadence` GET/POST, `/handoff`, `/progression`, `/split`, `/missed-target`
  (`api_ops.py` 131-141, ops_lead). Screen `OpsTeam.tsx`. No chat tool.
- Source/owner constraints: complete-or-returned handoffs; enablement review never dismissal; owner decides.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (18); platform n/a; live: not done; release: open.
- Proof now: `test_team_cadence.py` (18).
- Authority: CC.

## P54 Cohort economics, minimum ROAS and cash-flow scale readiness

- Reported history: CONTROLLED. None internal. History: source arithmetic (133,333 / 2.67x) flagged, corpus untouched; UI inputs pending.
- Observed: `cohort_economics.py`. Routes `POST /api/ops/cohort-economics/readiness`, `/minimum-roas` (`api_ops.py` 345-347). UI screen:
  none found by grep for `cohort-economics` in `web/src`; no chat tool. Indirect members' path: `diagnostic.py` (ratio row, P07 screen),
  `reporting.py`, `challenge.py` import it.
- Source/owner constraints: source inconsistency flagged, never silently corrected.
- Remaining: impl present; caller: routes + indirect use, no direct screen; controlled: matrix CONTROLLED (8); platform n/a; live: not
  done; release: open.
- Proof now: `test_cohort_economics.py` (8), `test_diagnostic_fidelity.py`, `test_exact_money.py`.
- Authority: CC.

## P55 Ethical local SEO and service-area page workflow

- Reported history: BUILT, then CONTROLLED (routes, owner-only publish gate). Open: crawl/rank measurement (E). History: no chat/API
  entry for service facts; `sites.edit` still refuses member money edits (decision pending).
- Observed: `local_seo.py`. Routes `/api/ops/local-seo/plans` GET/POST, `/plans/{mid}` (`api_ops.py` 289-293). Publish path:
  `autofunnel.py` lines 147-151 (`local_seo.production_policy`, `apply_indexability` behind the gate) -> `sites.py`. UI screen: none
  found by grep for `local-seo` in `web/src`; no chat tool. `sites.edit` (line 432) raises on a refused change; the member-money
  decision was not re-checked here.
- Source/owner constraints: no fake address/review/ranking; doorway/duplicate detection; robots/canonical/sitemap only behind the gate.
- Remaining: impl present; caller: routes + publish gate, no screen; controlled: matrix CONTROLLED (9 + 4); platform n/a; live: not
  done (no crawl/rank); release: open (money-edit decision).
- Proof now: `test_local_seo.py` (9), `test_sites.py`.
- Authority: J (money-edit policy); CC (screen/chat entry, if wanted).

## P56 Customer service, billing / refund triage and recovery

- Reported history: CONTROLLED. Open: real payments (E). History: no HTTP routes for `refund_triage` (closed), no real refund executor,
  keyword-based medical scrub.
- Observed: `support.py` (router `/api/support/...`, 8 routes; `components/support.tsx`, `views/SupportQueue.tsx`), `refund_triage.py`
  (`EXECUTOR_INTERFACE = "refund_executor.v1"` line 55; nothing calls a provider). Routes `/api/ops/refunds` POST/GET, `/{case_id}`,
  `/{case_id}/export`, `/{case_id}/{action}` (`api_ops.py` 150-175). Chat tool `ops_refunds`. Screens `OpsMine.tsx` (own requests),
  `OpsMoney.tsx` (owner/coach). Checkout refund reconciliation with `ecommerce.py` (P58).
- Source/owner constraints: terms-based eligibility; cancellation first; approver is not the proposer; readback is not an executor.
- Remaining: impl present (executor interface only); caller integrated; controlled: matrix CONTROLLED (13 + 6); platform n/a; live:
  not done (no executor wired, no real refund); release: open.
- Proof now: `test_refund_triage.py` (13), `test_support_v1.py` (6), `test_api_ops.py`, `test_checkout_truth.py`.
- Authority: J (refund executor and money); CC (executor adapter when authorised).

## P57 Controlled experiments and causal measurement

- Reported history: CONTROLLED. Open: provider split tests (E). History: six `or True` assertions in non-owned tests listed for follow-up.
- Observed: `experiments.py`. Routes `/api/ops/experiments` GET/POST, `/{xid}`, `/evaluate`, `/cancel`, `/propose` (`api_ops.py` 225-235,
  owner). Chat tool `ops_experiments`. Screen `OpsMoney.tsx`. Consumer `agent_video.py`.
- Source/owner constraints: observational comparisons never produce winners; peeking flagged.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (22); platform n/a; live: not done; release: open (the
  `or True` follow-ups were not re-checked here).
- Proof now: `test_experiments.py` (22), `test_api_ops.py`.
- Authority: CC; B (provider-native split-test evidence).

## P58 Ecommerce catalogue, truthful checkout and recovery

- Reported history: CONTROLLED. Open: real checkout/payment (E). History: not wired to `stripe_pay`/`sites`/`meta_ads`; no catalogue-feed
  provider verified.
- Observed: `ecommerce.py`. Routes `PUT/GET /api/ops/ecommerce/catalogue`, `/copy-check`, `/events`, `/proposals` GET/POST,
  `/proposals/{pid}/submit` (`api_ops.py` 209-221, owner). Screen `OpsMoney.tsx`. Consumers `lifecycle.py`, `ad_strategies.py`.
  Checkout disclosure in minor units; refund reconciliation with P56.
- Source/owner constraints: provider status unverified until readback; page view never an order; HMAC-bound events.
- Remaining: impl present; caller integrated (ops screen; still no direct `stripe_pay`/`sites` wiring found); controlled: matrix
  CONTROLLED (15); platform n/a; live: not done; release: open.
- Proof now: `test_ecommerce.py` (15), `test_checkout_truth.py`, `test_api_ops.py`.
- Authority: J (payment provider, catalogue feed); CC.

## P59 Actual community / group support and moderation

- Reported history: BUILT / BLOCKED (native). Open: native community platforms (E); nothing executed.
- Observed: `community_ops.py`. Routes `GET /api/ops/community/manifest`, `POST /permissions`, `/opt-out`, `/drafts` (gated),
  `/moderation-preview` (`api_ops.py` 391-399, owner). Screen `OpsMigration.tsx`. `api_v3.live_onb_queue` runs
  `community_ops.promise_check` (lines 538-543, `promises_to_confirm`); `beyond.skool_engine` promise filtering.
- Source/owner constraints: capability manifest; written-rule evidence for every moderation preview; no native action.
- Remaining: impl present (drafts/manifest only); caller integrated; controlled: matrix CONTROLLED (10); platform n/a; live: not done
  and blocked (native connector unverified); release: open.
- Proof now: `test_community_ops.py` (10).
- Authority: B (connector verification); J (platform accounts).

## P60 Non-clinical reflection, leadership and accountable practice

- Reported history: BUILT, then CONTROLLED (private routes and screen); None internal. History: guardrails are regex screens; pilot
  needs Builder + Junior approval.
- Observed: `practice_plan.py`. Routes `POST/GET /api/ops/practice-plan`, `POST /practice-plan/{action}` (`api_ops.py` 337-341; own
  records, 404 to everyone else). Chat tool `ops_practice_plan`. Screen `OpsMine.tsx`. Worker `ops_worker._practice` (stale flag).
- Source/owner constraints: member-chosen observable skill with consent; evidence only member-supplied; opt-out; 11 guardrails.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (33); platform n/a; live: not done (no pilot); release:
  open (pilot approval).
- Proof now: `test_practice_plan.py` (33), `test_team_cadence.py`.
- Authority: J + B (pilot approval); CC.

## P61 Faithful cross-platform funnel / CRM migration

- Reported history: CONTROLLED. Open: real HubSpot/GHL accounts (E); apply refused without clearance.
- Observed: `migration.py`. Routes `/api/ops/migration/plans` GET/POST, `/plans/{mid}`, `/dry-run`, `/approve`, `/apply` (`api_ops.py`
  297-307, owner). Screen `OpsMigration.tsx`. Adapters (`adapters/`) carry mock/DEMO capability flags.
- Source/owner constraints: dry run with no silent loss; imported triggers disabled by default; secret-like values refused.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED (19); platform n/a; live: not done; release: open.
- Proof now: `test_migration_plan.py` (19), `test_api_ops.py`.
- Authority: J (credentials and the authority to move a client's data); B.

---

## Addendum cross-cutting contracts

### s1 Brand ("MBang AI")

- Reported history: CONTROLLED (rendered inspection; signup mail template names MBang AI). The addendum's "MBank AI" is a typo
  (user correction, `docs/CANDIDATE_STATE.md`).
- Observed: brand strings across `web/src` and `signup_mail.py`; `docs/BRAND_INVENTORY.md`. Caller: every screen and template.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED; platform: open (rendered on a real device); live: not done;
  release: open.
- Proof now: `test_brand_surfaces.py`, `test_fix3_brand.py`, `test_web_a11y_static.py`.
- Authority: J (brand); CC.

### s5 Procedure ledger

- Reported history: CONTROLLED with unconfirmed fields: 129 records, 969 procedures, 27 arithmetic checks; W1 open (3,097 `unconfirmed`
  fields: trigger 838, success evidence 790, decisions 755, member inputs 714).
- Observed: `docs/procedure_ledger/ledger.json` (2.1 MB) and `SUMMARY.md` generated by `scripts/build_procedure_ledger.py`;
  `operator_ai/procedure_ledger.py` imported by `sop_ledger.py` (so it reaches members through P02's routes/chat/funnel QA).
  `SUMMARY.md` states what is not claimed (no worldwide completeness, no sole authorship, rights unknown, "present" = static evidence).
- Remaining: impl present; caller integrated via `sop_ledger`; controlled: matrix CONTROLLED (static generation and SHA checks);
  platform n/a; live: not done; release: W1 waits on the user's cost go-ahead.
- Proof now: `test_procedure_ledger.py`, `test_sop_ledger.py`.
- Authority: CC (W1 after go-ahead); J (cost).

### s11 Automation flows

- Reported history: CONTROLLED. Optional item in the W list: `db.decide` dispatch for flow cards.
- Observed: `flows.py` (validate, publish/activate requests as owner-only cards, `prechecks`, `run_due` 1328, `tick` 1402, webhook
  `ingest`), `api_flows.py` (`/api/flows`, 24 routes; startup thread `_start_worker`, env `OPERATOR_FLOWS_WORKER`/`_S`, lines 153-158),
  `db.py` lines 252-253 dispatch a queue decision to `flows.on_queue_decision` (the optional item appears implemented). Screen
  `views/Flows.tsx`. Channel replies route through `flows.on_inbound`.
- Remaining: impl present; caller integrated; controlled: matrix CONTROLLED; platform: open (multi-process worker ownership not tested);
  live: not done (no real channel delivery); release: open.
- Proof now: `test_flows.py`, `test_web_a11y_static.py`, `test_goal_scenarios.py`.
- Authority: CC; J (channels).

### s17 Production isolation

- Reported history: CONTROLLED. `docs/PRODUCTION_DATA_AUDIT.md` F-01..F-26; F-17 fixed for new DBs, migration not run; F-18/F-19/F-20
  listed OPEN there.
- Observed: `live_ops.py` (`production()`, `real()`, `no_fakes()`, `DEV_ONLY`, `install_production_guard`), installed in `app.py` line
  1224; `readiness.ready_report`; `seed.py` refuses on real DBs; `scripts/reseed_leads.py` bound to the demo DB. `minis.py` line 99 and
  `channels.py` now write `demo=int(db.is_demo_db())`, so F-18 and F-19 appear fixed in code while the audit document still says OPEN
  (listed in the summary). F-20 (`app.py` `_demo_numbers`) was not re-checked.
- Remaining: impl present; caller integrated (ASGI guard, outermost); controlled: matrix CONTROLLED (`test_no_fake_rows_after_startup_
  and_every_background_tick` etc.); platform: open (production env on the Linux host); live: not done; release: open (migration run,
  F-20, adapter fixture tables' DEFAULT 1 review).
- Proof now: `test_production_isolation.py`, `test_readiness_candidate.py`, `test_realify.py`, `test_migrate_demo_default.py`.
- Authority: CC (F-20, doc refresh); user/B (run the migration on real data after backup).

### s19 Closed-loop goals

- Reported history: CONTROLLED (intake, versioned plans, effect ledger, reconcilers, signed events; Scenarios A and B). Open:
  `SystemAdapter` live calendar read / CRM write (E). Optional: chat phrases to `goal_engine.intake`.
- Observed: `goal_engine.py`; routes `api_goals.py` under `/api/mbang/goals/engine` (`intake`, `answer`, `approve`, `replan`,
  `effects/resolve`, `run`, `{action}`, signed events webhook `POST /events/{tenant}/{gid}`); `goals.tick` runs `goal_engine.tick` every
  5 s on the leader; `task_events.py` progress. Screen `views/GoalRuns.tsx` (`${ASK_API}/goals/engine`). The only caller of
  `goal_engine.intake` found by grep is `api_goals.ge_intake`; no chat-phrase caller (the optional item remains open).
- Remaining: impl present; caller integrated (UI + API; no chat intake); controlled: matrix CONTROLLED; platform: open (multi-process);
  live: not done; release: open.
- Proof now: `test_goal_scenarios.py`, `test_task_events.py`, `test_goals.py`, `test_goals_durability.py`.
- Authority: CC (chat intake, if wanted); J (live adapter accounts).

---

## Summary of what grep found against the matrix

Rows where a named sub-feature has **no caller found by grep**: 1 (P14, the cleaner assignment / reactivation sweep functions in
`growth_systems.py`; the follow-up drafts themselves are called from `agent_schedules`).

Rows whose routes exist but **no UI screen** was found by grep (API and, where noted, chat only): P02 (`/api/ops/sop`, chat tool
exists), P29 (book funnel, challenge), P34 (`/api/methodlab`, chat tools exist), P44 (`/api/ops/grok-parity`), P50 (profile funnel),
P54 (cohort economics; indirect via the diagnostic screen), P55 (local SEO; indirect via the publish gate). P00, P01, P42 and P43 are
operator CLI/script surfaces by design.

Places where the code found differs from a matrix or audit statement (listed, not fixed):

1. P19: disposition "None internal" while the history row's "UI does not render roadmap/missing yet" is not evidenced as closed
   (`web/src/views/Onboarding.tsx` has no `roadmap`/`missing` text by grep).
2. P14: disposition points to the flows engine; the cleaner functions (`assign_cleaner`, `reactivation_sweep`, `cleaner_progress`)
   have no route, chat tool, flow node or worker caller by grep.
3. P44: history row says `static/index.html` still carries citation promises; a case-insensitive grep of
   `operator_ai/static/index.html` for "citation", "cites every", "cited" found nothing (code ahead of the matrix, or a wording the
   grep missed).
4. P46: history row names `check_generation`/`live_values`; `exec_hub.py` has `generation()` and an unnamed-in-the-matrix live
   gen/account function at line 147 instead (naming mismatch, behaviour as the disposition describes).
5. s17 / `docs/PRODUCTION_DATA_AUDIT.md`: F-18 (`minis.py`) and F-19 (`channels.py`) are marked OPEN there but both now write
   `demo=int(db.is_demo_db())`.
6. W list "Optional" items: `webinar_system.create(template, variant)` exists (`webinar_system.py` line 621) and `db.decide` dispatch
   for flow cards exists (`db.py` lines 252-253); only "chat phrases to `goal_engine.intake`" has no caller by grep.
7. Superseded history notes confirmed closed in code (no action): P21 chat tool (`ops_creative_brief`), P32 routes, P33 routes/screen,
   P35 per-member drills (`drills_for(u)`), P37 `OwnerCommand.tsx` null handling, P20 `context_for` in `agent.py`/`coach.py`.

Nothing in this document raises any row's level. Every live-acceptance dimension is "not done"; every platform dimension that needs
the Linux host or a real device is open; every release dimension is open until the gates in `docs/RELEASE_RUNBOOK.md` are passed
under Builder's and Junior's authority.

## Changes after this crosswalk was written (2026-11-08, up to fe04f19d)

Rows above describe HEAD ce9851ce. Closed since: P14 cleaner functions now have routes (no screen); P19 onboarding screen renders the roadmap; s17 F-18/F-19 marked fixed in the audit; chat phrases reach `goal_engine.intake`; flow cards dispatch at decision time (the code already had a poll path, which is what the crosswalk's grep found mid-edit); P28 hosting interface; P38 real adapters; P40 Linux adapter. No row's level changed. docs/BUILD_EVIDENCE_MATRIX.md "Production-completion pass results" is current.


## Changes in the 2026-11-09 completion run

Nothing below is REAL VERIFIED. All of it is CONTROLLED at most, on Windows, with stand-ins.

| ID | Item | Now | Evidence |
|---|---|---|---|
| 2A-1 | Sign out other devices | Built, with a button | `tests/test_internal_gaps.py` |
| 2A-2 | Goal offer send | Built through approvals | `tests/test_acceptance_a.py` |
| 2A-3 | Booking from chosen time | Built | `tests/test_acceptance_a.py` |
| 2A-4 | Qualified answers to CRM | Built through approvals | `tests/test_acceptance_a.py` |
| 2A-5 | Browser fallback | Built, approval and sandbox guarded. No real site visited | `tests/test_acceptance_a.py` |
| 2A-6 | Goal B publish | Built | `tests/test_acceptance_a.py` |
| 2A-7 | Approval content hash | Built: a changed payload voids approval | `tests/test_acceptance_a.py` |
| 2A-8 | Zoom, YouTube | UNSUPPORTED, no claim | `docs/PROVIDER_SCOPE_AND_EXECUTORS.md` |
| 2A-9 | Native send id, delivery | Built | `tests/test_acceptance_b.py` |
| 2A-10 | Shared channel memory | Built | `tests/test_acceptance_b.py` |
| 2A-11 | CRM import executor | Built for GoHighLevel, off by setting. HubSpot stays read-only. `migration_proof` false | `tests/test_acceptance_b.py`, `tests/test_internal_gaps.py` |
| 2A-12 | Inbound email | Built, signed | `tests/test_internal_gaps.py` |
| 2A-13 | Ad cleanup | Built for this workspace's tagged objects, on the practice graph | `tests/test_acceptance_b.py` |
| 2A-14 | Event diagnostics | Built, read only, on the practice graph | `tests/test_acceptance_b.py` |
| 2A-15 | Media revocation stop | Built | `tests/test_acceptance_b.py` |
| 2A-16 | Restore view rebuild | Built, on a fixture store | `tests/test_backup_restore_full.py` |
| 2A-17 | RTO, RPO | Reported by the rehearsal. Fixture only, so production numbers remain unmeasured | `docs/OPS_DECISIONS_AND_DRILLS.md` |
| 2A-18 | 700 mix harness | Model built, free read-only mode. Paid parts not run | `scripts/load_mix.py` |
| 2A-19 | Support queue cap | Fixed: a new ticket can't be hidden | `tests/test_internal_gaps.py` |
| P02, P29, P34, P50, P55 | Member screen | Added on the growth screen: type-checked and built, not opened in a browser | `web/src/views/OpsGrowth.tsx` |
| P54, P44 | Screen | Added on the money screen, same limit | `web/src/views/OpsMoney.tsx` |
| P14 | Cleaner screen | Added on the team screen, same limit | `web/src/views/OpsTeam.tsx` |
| P59 | Community | Post only. Other actions explicitly out of scope, so not complete | `docs/PROVIDER_SCOPE_AND_EXECUTORS.md` |
| Calls | On-call tools | Same chat pipeline. Real media BLOCKED on host, keys and SDK | `tests/test_call_media.py` |
| Scenario 10 | Worker kill | Real process kill and restart, no repeated write | `tests/test_internal_gaps.py` |
| Procedures | Links | Filled for 969 rows; 60 implemented, 515 partial, 41 gap, 160 human only, 59 policy only, 48 rejected, 86 not applicable | `docs/procedure_ledger/LINKS_SUMMARY.md` |
| Refusals | 967 triaged | Model review, not legal review | `docs/procedure_ledger/links/refusal_triage.json` |

Comparison benchmark: `docs/COMPARISON_BENCHMARK.md`. Operations proposals: `docs/OPS_DECISIONS_AND_DRILLS.md`. Migration inventory: `docs/MIGRATION_DRY_RUN_INVENTORY.md`.
