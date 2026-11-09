# MBang AI (Operator AI codebase) build evidence matrix (packages 00-61)

Maintained by Claude Code during the Windows build session that started 2026-11-07 (Europe/London). One row per package in
`CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md`. Evidence levels follow the handoff: **BUILT** (code/artifact exists, not exercised live),
**CONTROLLED** (fixture/local tests pass; boundaries stated), **REAL VERIFIED** (permitted real execution with authenticated
readback for the exact pin), **BLOCKED** (dependency, authority, failing test or missing proof). "Partial" rows are the audit's
starting classification, kept until a row is accepted. Nothing here authorises sends, spend, merge or deployment.

Legend for the Files column: paths under `operator_ai/`; tests under `tests/`. Commands: see "Commands" at the end.

| Pkg | Title | Stage | Level | Changed files (this session) | Proving tests | Blockers / open items |
|---|---|---|---|---|---|---|
| 00 | Pin and source-freshness verification | A | CONTROLLED | `.gitattributes`, `knowledge_store.get_flags`, `agentpc/apps.log_tail`, `scripts/knowledge_dataset.py` | corpus/ledger/LFS hash checks (session log), `knowledge_store verify` deep | Windows: `views/current` is a junction, not a symlink (git shows it deleted); mirror/replica paths absent on this box; `integrity.json` mirror-pack discrepancy unresolved |
| 01 | Corpus integrity and authorship | A | CONTROLLED | `knowledge_store.py` (tag evidence classes: byline / signature record / book digest / influences; `audit_authorship`, CLI `audit-authorship`, read-only) | `test_knowledge_store_authorship.py` (16) | Store not re-synced (forbidden): stored tag for `usp_creation.txt` stays until the owner re-syncs; audit shows exactly that one drift. Headers = attribution only, not rights |
| 02 | SOP faithfulness AND member personalization | A | BUILT / CONTROLLED | NEW `sop_ledger.py` (23 workflows: ordered steps, typed constraints with regex + conditional predicates, conditions, exceptions, explicit contradictions with alternatives, refusals, 816 internal anchors verified on the view; `applies/adapt/check`) | `test_sop_ledger.py` (14) | `check()` is a regex/number heuristic, not semantic; wiring into generators (mbang/24/25/13/10) is the consumers' step |
| 03 | Coaching, uncertainty and source-free output | B | CONTROLLED | NEW `meaning_guard.py` (protected clauses, strip_pointers, preserve/preserve_final with hold/soften, restores only outright deletions); `agents/coach.py` (refs optional, no partial downgrade, guard on final answer, new prompts), `voice_agent.py`, `agent.safe`, `mbang._clean` | `test_meaning_guard.py` (25 incl. the worker288 RED), `test_fix7_member_cites.py` (citation-gate assertions replaced) + coaching/agent sets | Streamed deltas guarded only at final publish; `mbang._clean(ads=True)` unguarded (ad compliance); no real-AI run; other suites asserting visible refs (e.g. test_speed) may need the policy update |
| 04 | ICP, avatar and client-fit research | C | CONTROLLED | NEW `positioning.py` (provenance facts, refusal of login/internal URLs, CPO profile with awareness and C/P/O order, unknown financials asked not invented, bridge check), `mbang.py` icp/offer hook | `test_icp_offer_fidelity.py` (11) | No live research; profile UI lacks the extra fields |
| 05 | Offer, USP, mechanism and pricing reasoning | C | CONTROLLED | `positioning.py` (offer draft from actual delivery, verified proof only, approved vs proposed price, no phantom reductions, archetype/resource-tier feasible actions, VSL/USP validation, facts guard incl. medical retention leap) | `test_icp_offer_fidelity.py` | Real member data not exercised |
| 06 | Reverse-engineered financial model | C | CONTROLLED | `scaling_plan.py`, `funnel_math.py`, `advice_math.py` (validation, ceilings, currency/period, labelled scenarios, cash view, full-cost gating, `check_source_arithmetic`) | `test_financial_model.py` (39) + existing | close>show is a warning not an error; questionnaire card labels still show £ (UI) |
| 07 | Bottleneck diagnosis and profitable-ad exception | C | CONTROLLED | `diagnostic.py` (unknowns, confidence, basis=rules, profitable note constant, ratio row via cohort_economics) | `test_diagnostic_fidelity.py` (7), `test_diagnostic_critique.py` (12; one old ratio-alone=scale assertion replaced) | No live AI prescription; economics inputs not yet in UI forms |
| 08 | Prospect discovery and qualification shortlist | C | CONTROLLED | `prospect_finder.py` (identity dedupe, facts with URL/timestamp/limitation, refusals before fetch, fit evidence per ICP field, literal public contacts only, research mode writes nothing), `prospect_scan.py` (stale snapshot flag, timestamp mangling fixed) | `test_prospect_evidence.py` (11) + 54 existing | Live accuracy Builder-owned; web_tools.find_prospects still defaults save=True (not owned) |
| 09 | Warm-introduction/Cuban Link/referral workflow | C | CONTROLLED | NEW `referrals.py` (member-entered relationships, second degree only via named contact, intro drafts never impersonate, staged with evidence, fee only with written terms + cleared funds), `growth_systems` referral routing | `test_referrals.py` (7) | No real intro sends |
| 10 | Personalized cold video/Loom pitch | C | BUILT | NEW `cold_pitch.py` (artifact + grounding ledger, blocked when nothing inspected, verified proof only, consented member video only), `critique.py` (single_strategy, permissioned_cta rules), `delivery_steps.py` | `test_cold_pitch.py` (10) | Recording/rendering/sending not implemented or verified (Builder-owned); no live prospect page test |
| 11 | Inbound lead scoring and routing | C | CONTROLLED | `agents/sales.py` (one qualification normaliser), `chain.py` (raw answers + asked list, booked only when confirmed), `member_lead.py` (member questions, negation) | `test_lead_qualification.py` (72), `test_chain_e2e.py` (5) | Policy: unknown/contradictory core fields hold a lead at warm; mark_outcome needs a confirmed booking; no live Meta traffic |
| 12 | Real calendar availability and booking | C | CONTROLLED | NEW `booking_state.py` (requested/confirmed/rescheduled/cancelled/unknown, DST, ICS truth, account binding), `areas/booking.py` (recheck, collision, unknown POST hold, readback, cancel/reschedule ops), `live/gcal.py` | `test_booking_state.py` (12), `test_exec_booking.py` (+10), `test_calendar_live.py` (+1) | Real Google event/readback proof Builder-owned; vslfunnel request wording to adopt `booking_state.wording` (Package 13) |
| 13 | Pre-call nurture, confirmation and show-rate stack | D | CONTROLLED | `vslfunnel.py` (booking_truth from booking_state: request vs confirmed on page/drafts/ICS/CRM/inbox; request branch no longer says booked; explicit pixel EVENT_MATRIX), NEW `reminder_ladder.py` (real or BLOCKED confirmation assets, attendee-tz ladder, past-due skipped, cancel/move stop or redraft, suppression before each step, consented personal video only, no show-rate promises) | `test_reminder_ladder.py` (8), `test_vslfunnel.py` (7, previously failing test fixed) | Calendar-embed self-reported booking still treated as confirmed without a booking_state record; real delivery/attendance Builder-owned |
| 14 | Value-led follow-up, cleaner role and reactivation | D | CONTROLLED | `lead_followups.py` (real-asset drafts or HELD, any-age pending blocks, lifecycle table, suppression everywhere, unknown prior send held), `growth_systems.py` (cleaner assignment with ownership/commission transfer, reactivation sweep, progress) | `test_followup_lifecycle.py` (10), `test_lead_followups.py` (one empty-chaser assumption replaced) | No route/chat command for cleaner functions yet; delivery readback in production Builder-owned |
| 15 | Segmented email/SMS/WhatsApp lifecycle | D | CONTROLLED | NEW `lifecycle.py` (15-dimension segments with evidence, member-specific plans, origin reminder only with sales team, consent/suppression incl. transactional, preferences, recipient-zone quiet hours, durable atomic step claims, A2P/jurisdiction requirements, stored-only SMS = unavailable, meaning-preserving spam filter), `channels_ext.capability`, `email_send` hooks | `test_lifecycle_segments.py` (16), `test_exec_email.py` | Real SMS/WhatsApp/email delivery, A2P approval and inbox readback Builder-owned |
| 16 | Rev-share terms, attribution and settlement | D | BUILT | NEW `rev_share.py` (versioned terms, same-period retainer credit, settlement statement, regulated-sector block, affiliate binding/ledger) | `test_rev_share.py` (15) | Standalone library; not yet wired to owner-approval cards or Package 17 invoices; nothing executed |
| 17 | Invoices, recurring payment links and cash readback | B | CONTROLLED | `areas/stripe_pay.py` (payment_link gate write + owner only; invoice sent/paid/settled from readback; Idempotency-Key per xid-step; readback_invoice) | `test_exec_stripe.py` (old immediate-DONE assertions replaced), `test_outgoing_binding.py` | Real Stripe readback Builder-owned |
| 18 | No-code signup, activation, sessions and revocation | B | CONTROLLED / BLOCKED (real mail) | `buyer.py` (start/verify, reset-by-link, owner signups list/revoke, suspend ends sessions), `tenancy.py` (pending_signups), NEW `signup_mail.py` (off/dev/provider), `app.py` (reset bypass), `web/src/components/buyer.tsx` | `test_signup_nocode.py` (16), `test_launch_signup.py` (7), `test_signup_mail_provider.py` (17, fake SendGrid and SMTP) | SendGrid and SMTP providers exist behind settings and default to off; accepted is never delivered and no bounce or delivery feed is wired; no real sender domain, mailbox or provider checked; public door bundle `web/src/door/Door.tsx` still shows invite-only forms (Package 47 to port); real mailbox/link/browser proof Builder-owned |
| 19 | Member/client onboarding and phased roadmap | C | CONTROLLED | `member_onboard.py` (missing list, done gate on all required intake, build_roadmap with owners/BLOCKED phases, no dates), `agents/onboarding.py` (non-generic fallback, milestone/welcome dedupe, kickoff = requested) | `test_onboarding_roadmap.py` (8), `test_ux1_onboard.py` (7) | Policy: done now needs avatar + 90-day goal too; UI does not render roadmap/missing yet (Package 47) |
| 20 | Durable member and per-client memory | C | CONTROLLED | `member_memory.py` (provenance, versions, tombstones, caps, secret refusal, context_for), `client_memory.py`, `agent_memory.py` | `test_memory_durability.py` (11) + 18 existing | Generators not yet switched to `context_for` ids (owners of agent.py/coach.py); SECRETISH now refuses 32+ char tokens in auto-saved summaries (intended) |
| 21 | Ad/copy/VSL scripting and creative diversification | D | CONTROLLED | NEW `creative_brief.py` (evidenced buying reasons, one-reason variants, awareness levels, presentation_refresh vs new_reason, resource-based cadence with source-inconsistency caveat, approval before native write), `hook_lab.claim_scan`, `ad_playbook.script` continuity | `test_creative_diversification.py` (32) | Not wired to chat tools (agent_methodlab/mbang not owned); cadence thresholds are heuristics to confirm; ad_compliance flags 'vacancy' as employment term |
| 22 | Media review, actual creative generation and cuts | D | CONTROLLED | `video_ads.py` (capabilities, modalities + evidence, review limits, BLOCKED media, verify-before-done, tenant binding, rights revocation; Windows ffmpeg fixes), `agent_video.py`, `creative_cut.py`, `creative_gate.py`, `media_video.py` | `test_media_review_truth.py` (9), `test_video_ads*.py`, `test_creative_cut.py` (13F+3E -> all pass with local ffmpeg) | Real provider output and visual judgement Builder-owned |
| 23 | Cross-platform ad analytics and evidence-based fixes | D | CONTROLLED | `ads_analysis.py` (per-source attribution semantics, data_state disconnected/empty/partial/real/demo, tenant+account identity on every row, profitable-ad protection, MIN_SAMPLE suppression, proposals only), `areas/ads_fix.py` (account/campaign binding in every mode, readback before write, all ops gated) | `test_ads_analysis_evidence.py` (17) + `test_ads_analysis.py` (one pause assertion replaced by the profitable-exception assertion) | Live Meta/Google/TikTok access Builder-owned; Google/TikTok live currency labelled unknown, not fetched |
| 24 | Faithful Thunder Dome campaign construction | D | CONTROLLED / BLOCKED (native audiences) | NEW `ad_strategies.py` (typed manifests, validate -> BLOCKED on unsupported/unverified capability, compile to Graph payloads all outgoing+approval), `meta_ads.py` (spec_from_manifest, exclusions in targeting, CBO support, strategy table, policy-aware fatigue), `agents/ads_ops.py` | `test_ad_strategies.py` (30), `test_meta_run_ads.py` (40) | 3-second-view custom-audience rule JSON unverified (wire_shape_verified False); launches without exclusion audiences stay PAUSED (publish-first STOP); special_ad_categories must be a reviewed input |
| 25 | Hammer Them/Venus Fly Trap/Forester retargeting (+25-F, 25-H, 25-V/R, Harvester) | D | CONTROLLED / BLOCKED (native) | `ad_strategies.py` builders: forester (bins, same audience, watch events), hammer (CBO cohort, expansion off, own exclusions, pillars, no sales CTA, longform, 6-email plan), venus (ordering, 3 categories, 10s goal), harvester (windows, purchase overrides) | `test_ad_strategies.py` | PracticeGraph cannot simulate CBO (meta_graph.py needs campaign-level budget); crosspost/365-day retention are capability flags |
| 26 | Scaling, creative fatigue and budget allocation (+26-C cyclic) | D | CONTROLLED | `ad_strategies.py` (portfolio >100% rejected, budget_change caps/duration/learning/profit/cash, kill_check protects profitable low CTR, refuse_prohibited, cyclic ladder + learning diagnosis without false Schedule), `meta_ads.verdict(policy)` | `test_ad_strategies.py` | Real account effect Builder-owned |
| 27 | Personalized hosted VSL/call funnels | D | CONTROLLED | `vslfunnel.py` (sop_ledger fidelity on page + script, plain price, no inflated stack, one CTA; QA gate fails generic/phantom proof/phantom video; proof slot verified/unverified/empty; real-or-not-recorded video; shared qualification normaliser with unknowns stored; Hydra form-first that never gates on watching; mobile a11y checks; only approved watch page indexed); money-sentence fix lives in `sites.py` (Package 55) | `test_vsl_funnel_complete.py` (10) + vslfunnel/reminder tests | Real 360px browser, video provider, booking readback and pixel delivery Builder-owned; intake-card proof still auto-confirmed |
| 28 | Personalized webinar build/run/replay (+28-C/W) | D | CONTROLLED | `webinarrun.py` (conditional promises: live Q&A only when live+staffed, duration from config, SMS variants, idempotent drafts, cancel/revoke/opt-out suppression, honest per-viewer offer deadline, objection-informed pop-up, automation gate, on-demand never LIVE, portable labels), `webinar_system.py` (classic/cold/warm templates, recurring manifest counting real occurrences, cohort flags, tz clarification, versioned rollover), `webinar_chain.py` | `test_webinar_states.py` (14) + 3 existing files now fully green (were 9F/2E on Windows) | No hosting/browser/SMS/provider verification; cross-process enqueue idempotency relies on DB check (no unique index) |
| 29 | Book/challenge funnels and offer ascension | D | CONTROLLED | NEW `challenge.py` (fit gate, topic, pricing without countdown resets, atomic payment->ticket, room rules with removal, DST-safe reminder drafts, owner-named rehearsed roles, day rules, real files, deposit = collected + receivable, cohort observed vs projection, source discrepancies), NEW `book_funnel.py` (applicable creative brief, truthful delivery states with readback, ascension after delivery) | `test_challenge.py` (26), `test_book_funnel.py` (9) | Real payment/calendar/email/hosting not wired; multi-process not tested |
| 30 | Client fulfilment and task execution | D | CONTROLLED | NEW `fulfilment_state.py` (tenant-bound tasks; done only with artifact + readback; failures block with reasons; SOP/resource-aware order; defaults labelled), `agents/fulfilment.py` (packs labelled plan/draft, default metrics labelled) | `test_fulfilment_state.py` (6), `test_v2.py` (+1) | No live integration readbacks |
| 31 | Reporting, KPIs, financial exports and EOD cadence | E | CONTROLLED | NEW `reporting.py` (provenance per number, no record never 0, labelled denominators, collected vs contracted, DST-safe local periods, rolling 90/monthly reset, weighted KPIs, EOD completeness, gated idempotent Sheets export refused after unknown outcome) | `test_reporting_truth.py` (8) | Not yet pulling live CRM/booking tables automatically; no real Sheets run |
| 32 | Retention star, renewals, upsells and win-back | E | BUILT | NEW `retention.py` (taught 5-pillar star from recorded evidence, unknown never pass/fail, client-fit exception, touchpoints as owner proposals, drafts queue only), `beyond.py` (`community_health` separated; `retention_star` alias deprecated) | `test_retention_star.py` (9) | No HTTP routes yet (api_v3 owner); real client data not exercised |
| 33 | Hiring, scorecards, capacity and team management | E | BUILT | `hiring.py` (traceable scorecards with ranked outcomes, negation-aware quoted scoring, wider protected-trait validator, earnings claims flagged, consent-gated video references, batch shortlist), NEW `team_ops.py` (hiring need from capacity model, drafts-only job posts/outreach/decisions, ramp-aware review workflow) | `test_hiring_lifecycle.py` (12), `test_hiring.py` | No UI/route wiring; nothing posted or hired |
| 34 | Sales-call review and coaching loop | E | CONTROLLED | `convo_audit.py` v2 (answered-only coverage, asked_unanswered, budget states, speaker basis, opt-out suppression, why-then-ask next message from member profile, verbatim quote check, basis rules), `call_review.py` (consent negatives incl. wrong tenant/call, transcript checks, rep override, negation-preserving summary, model quotes verified), `deep_review.py`, `api_methodlab.py` (/prompts 500 fixed), `agent_methodlab.py` (UnboundLocalError fixed) | `test_convo_audit_fidelity.py` (~40), `test_method_lab.py` (3 previously failing now pass; buyer 403 asserted), `test_deep_review.py` | Product decision: buyers get 403 on /api/methodlab (CLIENT_ALLOW); tone/gesture judgement needs consented media + model; vocabulary rule-based English |
| 35 | Objection drills and spaced repetition | E | CONTROLLED | `beyond.py` (member-bound drill cards with migration, due-respected recalls, mastery after 3 spaced correct recalls, truthful model/voice labels, gated role-play) | `test_objection_drills.py` (6), `test_beyond.py` | /api/beyond/drills routes still use the shared owner deck (route owner to pass member) |
| 36 | Content calendar, repurposing and social publishing | E | CONTROLLED | NEW `content_engine.py` (objection-driven pillars, owned/licensed assets only, BLOCKED for missing rights, resource-based cadence, article-before-link), `areas/social_schedule.py` (publish blocked on cancel/revoked/generation change) | `test_content_engine.py` (6), `test_exec_social_schedule.py` (+3) | Real publication Builder-owned |
| 37 | Owner command centre and operational visibility | E | CONTROLLED | `owner_command.py` (as_of/stale on every tile, freshness label, approvals/blockers reconciliation against tables, finance/capacity unknown, providers summary never green when partial, artifact hrefs + route, owner-only role, no message bodies/private memory) | `test_owner_command_truth.py` (9), `test_owner_command.py` (order-dilution isolation fix) | UI (OwnerCommand.tsx) still renders removed request/response fields (Package 47); per-member provider state not computed; evals/l48_areas.py searched message text |
| 38 | Durable multi-agent planning and action orchestration | B | CONTROLLED | `goals.py` (TOOL_META, atomic claims, unknown-outcome holds, owner resolve_unknown, cancel expires approvals, actor/tenant/plan-hash binding, atomic queued->running), `api_goals.py` (resolve_unknown route) | `test_goals_durability.py` (15), `test_goals.py` (18) | Single-process threads simulate workers; distributed exactly-once and real provider POST are Builder-owned; queue_ads crash-before-record cannot be reconciled (meta_actions has no step id) -> honest unknown |
| 39 | Per-member native computer/browser | E | CONTROLLED / BLOCKED (Linux sandbox) | `agentpc/sandbox.py` (four-state capability flags, platform detection, reparse-point-safe paths incl. junctions, cancellation that kills the launcher, secret-free job spec), `egress.py` (pure decide with per-job allow-list + token), `runner.py`, `tools.py`, `apps.py`, `api_agentpc.py` (capabilities, cancel), `browser_service.capabilities` | `test_agentpc_isolation.py` (24), `test_agentpc.py` (portable escape test), `test_agentichard_agentpc.py` (stale per-item-skip assertion replaced by the enforced whole-step refusal) | Windows: process isolation, resource limits, egress proxy, read-only browser unsupported; interactive browser and native desktop unsupported everywhere; Linux sandbox needs staging run (AGENTPC_REAL=1); job token not yet wired into browse_job.py |
| 40 | Voice conversations and native voice tools | E | CONTROLLED (typed-turn only) / BLOCKED (audio) | `voice.py` (capability flags: typed available, audio unsupported/unverified, real-time unsupported; source-free spoken text; bound call sessions; atomic durable minutes quota), `voice_clone.py` (consent bound to sample hash and the member's own name; provider deletion only after readback) | `test_voice_binding.py` (12) | Real audio in/out, latency and provider deletion readback Builder-owned; no HTTP routes added |
| 41 | All outgoing approvals, receipts and no-replay safety | B | CONTROLLED | `exec_hub.py` (gate `write`, owner_only/validate/readback hooks, binding fingerprint + session, unknown outcome, reconcile GET-only), `action_safety.py` (stale/unknown idempotency), `areas/email_send.py` (atomic step claims, real receipts or none), `agent_exec.py`, `app.py` (idem hold), `auth.py` (session on user), `api_exec.py` (reconcile route), `ExecCards.tsx` | `test_outgoing_binding.py` (23) + stripe/sheets/email/api_exec/spend_guard/agentichard sets (98 total) | Real provider receipts Builder-owned; payment links have no readback (unknown stays unknown); purchased/booked suppression hook has no registrant yet |
| 42 | Paid xAI evaluation readiness and authoritative ledger | B | BUILT / BLOCKED (activation) | NEW `ai_ledger.py`, `ai_pricing.json`; `llm.py` reserve/commit/unknown hooks (enforce only with OPERATOR_AI_LEDGER=1) | `test_ai_ledger.py` (15) | HELD by construction until a human writes the activation record (candidate/model/provider/pricing/rubric); pricing figures are placeholders for Builder to confirm; no rubric executor; no paid call made |
| 43 | Public production, backups/restores and 700-user capacity | F | BUILT / BLOCKED (release gates) | NEW `scripts/load_probe.py` (2xx-only success, transactions, achieved concurrency, hidden-cap failure), `load700.py`/`load_test.py` fixed, NEW `ks_hydration_check.py` (ledger/pin/view/8 LFS hashes), NEW `state_backup.py` + backup/restore wrappers (manifested, verified, staged restore with rollback, store pin pointer), deploy/ env-driven paths + read-only store mount + hydration gate, NEW `docs/RELEASE_RUNBOOK.md` (migrations since base, rollback, restore rehearsal, alerts, retention, costed 700-member plan NOT executed); `readiness.py` REAL_OK now needs a fresh, non-mock, same-generation connection test and an ACTIVE ledger when enforced | `test_release_prep.py` (29), `test_readiness.py` (+2) | NOT deployed. Builder-owned: server/DNS/TLS, mail SPF/DKIM/DMARC, vault key escrow, off-site backups, RTO/RPO, alerts, exact-pin reruns, ledger activation, Junior approval of pilot/load; 23 legacy scripts and config.py/knowledge_store.py still default to /workspace paths (listed) |
| 44 | Actual Grok Bot product embedding/API parity | E | CONTROLLED / BLOCKED (rights) | NEW `grok_parity.py` (honest inventory: 11 available native features with file:line evidence, embedding rights/API/terms unverified, parity unsupported; endpoints actually used; member statement names the native equivalent), `docs/GROK_PARITY_STATUS.md`; mandatory-citation promises removed from member UI strings (App, Coach, Home, DayOne, Capabilities) | `test_grok_parity_honesty.py` (11) | Embedding rights, product API/SDK and commercial terms require Builder verification; classic UI static/index.html still has citation promises (listed) |
| 45 | Accountability, check-ins and escalation | C | CONTROLLED | `agents/accountability.py` (atomic per-window coach-task dedupe, nudge once-claims, corrected check-ins close tasks, stage/resource-aware next steps, contactability) | `test_accountability_dedupe.py` (13), `test_v2.py` (one every-sweep assertion replaced) | Closing on corrected check-in happens at next sweep (app.py not wired); `risk_window_days` not in settings defaults; test_agentichard_agentpc never-contact batch test is a guard.py behaviour, not accountability |
| 46 | Member-owned integrations and connection lifecycle | C | CONTROLLED | `connections.py` (generation, state, capability, identity, notices, inventory), `oauth_connect.py` (tenant/user/cid-bound single-use state, redirect allow-list, scope-expansion refusal, identity readback, single-flight bounded refresh, invalid_grant -> revoked), `api_oauth.py` (inventory, notices) | `test_connection_lifecycle.py` (13) + 17 existing | Real consent/refresh/revocation and exec_hub wiring of `check_generation/live_values` Builder/41-owned |
| 47 | Enterprise UI, mobile and accessible member journey | E | CONTROLLED | `web/src/door/Door.tsx` (email-first signup/verify/reset-by-link), 4 check rules fixed (no exemptions), `lib/a11y.ts` dialog focus trap + Escape wired into 5 surfaces, accessible names, no div-onClick, AA contrast tokens, truthful approval-card states (requested/confirmed/unknown/expired/practice, mail-not-configured), legacy login labels | `test_web_a11y_static.py` (20); `npm run build` + `npm run check` both exit 0; door at 360px checked in local preview | No screen-reader/public-browser run; signed-in screens checked statically; OwnerCommand.tsx still reads removed request/response fields (Package 37 follow-up); signal colour darkened for AA |
| 48 | Qualified conversion/pixel conditioning and staged cyclic campaigns | D | CONTROLLED | `vslfunnel.EVENT_MATRIX/pixel_events` (Lead only for qualified route Q; Schedule only for confirmed), `ad_strategies.cyclic_ladder` (typed event ladder, near-threshold vs far-short diagnosis, no false Schedule) | `test_reminder_ladder.py::test_event_matrix...`, `test_ad_strategies.py` cyclic tests | Policy change: raw/unqualified submits no longer fire Lead; no provider pixel write activated; internal all-lead CPL vs platform qualified CPL labelling in reports is Package 31's |
| 49 | Operational capacity/growth mapping beyond revenue math | C | CONTROLLED | NEW `capacity_model.py`; `hiring.capacity_need` adapter | `test_capacity_model.py` (10) | Proposal-only (no hire/fire/pay fields); no UI wiring yet (Package 33/37); fixtures are labelled DEMO figures |
| 50 | Ethical profile funnel, positioning and market-awareness loop | D | CONTROLLED | NEW `profile_funnel.py` (authority validator against evidenced proof, industry/sophistication content plans, untrusted market observations with URL/time/uncertainty, structural lessons only, engagement never authorises a DM, assumptions as test hypotheses) | `test_profile_funnel.py` (9) | No fetching/route wiring |
| 51 | Thinking-time facilitation, priority and time-blocked execution | C | BUILT | NEW `thinking_time.py` (constraint-based questions, bottleneck with uncertainty, impact/speed ranking, one-question session, proposal-only time blocks, 7%-of-1M correction, internal provenance), `office.py` (day plan blocks; portable date labels) | `test_thinking_time.py` (10), office tests | No live calendar/commitment source; proposals only |
| 52 | Lead magnets, audience-triggered value and verified fulfilment | D | CONTROLLED | NEW `lead_magnet.py` (value ladder from real assets, BLOCKED when asset unverified, affirmative opt-in and exact keyword capture with dedupe, withdrawal cancels fulfilment, honest saved-to-leads without an approved path, delivery readback separate, cadence validator) | `test_lead_magnet.py` (9) | No platform webhook; re-opt-in after withdrawal stays suppressed (policy question) |
| 53 | Sales-team operating cadence, enablement and delegation QA | E | BUILT | NEW `team_cadence.py` (complete-or-returned handoffs, member-specific cadence proposals, evidence-only progression, commission ownership from recorded transfers, workload-based setter/closer split, safe outbound cap, cycle-aware enablement review never dismissal, owner decides) | `test_team_cadence.py` (18) | Not wired to UI; outbound cap is a literal in beyond.setter_league; keyword guards are rules not tone proof |
| 54 | Cohort economics, minimum ROAS and cash-flow scale readiness | C | CONTROLLED | NEW `cohort_economics.py` (CohortModel, minimum_roas, flag_source_inconsistency, scale_readiness, portfolio_allocation, compare_cohorts) | `test_cohort_economics.py` (8) | Source arithmetic (133,333 / 2.67x) flagged, corpus untouched; UI inputs pending |
| 55 | Ethical local SEO and service-area page workflow | E | BUILT | NEW `local_seo.py` (member-fact briefs, typed per-tenant drafts, sanitised HTML, doorway/duplicate detection, fake address/review/ranking refusals, robots/canonical/sitemap only behind publish gate), `autofunnel.bundle` gate-bound indexing, `sites.copy_for` member-aware money policy (Package 27 fix: member price kept, conditional AI money sentence kept with [price]) | `test_local_seo.py` (9), `test_sites.py` (now 4/4) | No crawl/rank measurement (proposal only); no chat/API entry for service facts; sites.edit still refuses member money edits (decision pending) |
| 56 | Customer service, billing/refund triage and recovery | E | CONTROLLED | `support.py` (typed category/severity/scope, staffed-hours SLA with honest unavailable states, escalation), NEW `refund_triage.py` (durable state machine, terms-based eligibility, cancellation first, owner approval, executor interface only, readback != executor, reconciliation, redaction) | `test_refund_triage.py` (13), `test_support_v1.py` (6), `test_refund_executor.py` (25, fake Stripe that honours idempotency keys) | NEW `refund_executor.py` and a Stripe `refund` op: final approval card, preflight, stable key, native receipt, reconcile. No real Stripe account touched, test or live; Stripe only; screen entries added but not viewed; medical scrub is keyword-based |
| 57 | Controlled experiments and causal measurement | D | CONTROLLED | NEW `experiments.py` (typed single-factor or labelled multivariate plans, read-only evaluate with inconclusive cases, observational comparisons never produce winners, peeking/multiple comparison flags, guardrails), hook tests hold copy fixed | `test_experiments.py` (22); vacuous `or True` in test_video_ads replaced | Provider-native split-test evidence Builder-owned; 6 other `or True` assertions in non-owned tests listed for follow-up |
| 58 | Ecommerce catalogue, truthful checkout and recovery | D | CONTROLLED | NEW `ecommerce.py` (typed catalogue manifest, provider status unverified until readback, HMAC-bound events, page view never an order, eligible-non-buyer recovery with windows, complementary proposals, copy validator, DEMO fixture) | `test_ecommerce.py` (15) | Not wired to stripe_pay/sites/meta_ads; no real catalogue-feed provider verified |
| 59 | Actual community/group support and moderation | E | BUILT / BLOCKED (native) | NEW `community_ops.py` (capability manifest, platform choice, promise check, permissions/opt-outs, moderation preview with written-rule evidence, dedupe, cancel), `beyond.skool_engine` promise filtering, `api_v3.live_onb_queue` promises_to_confirm | `test_community_ops.py` (10), `test_community_live.py` (25, fake Telegram and Slack) | NEW `areas/community_live.py`: capability probe and approval-gated post for one connected Telegram or Slack group, off behind box switches. No real group touched. Group creation, moderation actions and member lists have no path to run; WhatsApp groups, Skool and others are reported unsupported; Builder connector verification still required |
| 60 | Non-clinical reflection, leadership and accountable practice | E | BUILT | NEW `practice_plan.py` (consented member-chosen observable skill, bounded rehearsal, evidence only member-supplied, unknown vs zero, pause vs non-compliance, opt-out, 11 guardrails, source notes on rejected prescriptions, meaning-guarded publish) | `test_practice_plan.py` (33) | Not wired to routes/UI; guardrails are regex screens; pilot needs Builder+Junior approval |
| 61 | Faithful cross-platform funnel/CRM migration | D | CONTROLLED | NEW `migration.py` (bound plan, validator incl. secret-like values, dry_run with no silent loss, imported triggers disabled by default, pinned approval, apply = outgoing action list with idempotent resume), adapters capability flags (mock/DEMO) | `test_migration_plan.py` (19), `test_hubspot_live_export.py` (16, fake HubSpot) | NEW `adapters/hubspot_live.py`: GET-only export into the snapshot shape, off behind a box switch; a cut-short export is refused and kinds not read are named. No real HubSpot account read; no GHL import execution (apply is still an action list); HubSpot writes don't exist; Builder credentials + Junior authority required |

## Audit register G01-G75
The separate G01-G75 audit register was not supplied to this session (searched `C:\Users\ramse\mbangai` and the repository).
Dispositions are therefore mapped to the specification's own findings (the eight "Highest-priority findings", the per-package
gaps and the final SOP-completion contracts). This evidence-link limitation is recorded here as the handoff requires.

## Commands
- Backend tests: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\<file>` with `PYTHONUTF8=1`,
  `OPERATOR_KS_NO_FLAGS=1`, `OPERATOR_KNOWLEDGE_STORE=<repo>\data\knowledge_store` (full suite: six parallel shards, see AGENT_LOG).
- Frontend: `cd web && npm run build` (production build + door assets); `npm run check` (design/naming rules).
- Store: `.venv\Scripts\python.exe -m operator_ai.knowledge_store verify` (writes `integrity.json`/`integrity.log` under the store root).

## Final verification (2026-11-08, branch windows-local-setup, base 0bda87a0)
- Package rows 01-61: 43 CONTROLLED; 8 BUILT; 1 BUILT/CONTROLLED (02); 3 BUILT/BLOCKED (42 activation, 43 release gates,
  59 native); 6 CONTROLLED/BLOCKED (18 real mail, 24 native audiences, 25 native, 39 Linux sandbox, 40 audio, 44 rights). Row 00 CONTROLLED.
  No row is REAL VERIFIED: no live provider, mail, ad account, payment, voice audio or public browser run was authorised or made.
- Per-file isolated pytest (scripts/pytest_per_file.py, 8 workers), final tree c7bb7f5a: 265 files, 4,069 passed, 54 failed,
  1 error, 31 skipped, 1 deselected, no timeouts. Same script on base 0bda87a0: 207 files, 2,977 passed, 103 failed, 7 errors,
  28 skipped, 1 deselected, and 6 files hit the 1,500 s cap (test_v2, test_parity_v3/v4/v5, test_perfect_inputs, test_translate),
  so base totals undercount. Failing ids: 110 at base, 54 final, 57 fixed, 1 new id (test_signup_nocode logout, passes 16/16 alone
  and in the rerun; load-dependent flake). Remaining 54 are Windows environment (mirror/symlink/chmod/bash/cron/venv/path) or
  pre-existing product expectations listed in AGENT_LOG. Robustness commit 1e679b06 rerun: 14 affected files, 1 failure
  (test_build1, pre-existing). Raw summaries: docs/baselines/2026-11-08-final/.
- Frontend: npm run build exit 0 (23 door assets); npm run check exit 0 (111 files).

## Current disposition after the integration and full-vision passes (candidate 8e058a6d, 2026-11-08)

The rows above are kept as the history of the first build pass. This table is the current state. Levels: BUILT, CONTROLLED,
REAL VERIFIED, BLOCKED (definitions at the top). No row is REAL VERIFIED: no live account, send, spend, publication, provider
call or public deployment was authorised in this session. Blocker classes: **W** = internal wiring/implementation still ours
(open engineering, not Builder's); **C** = controlled-test/environment limit on this Windows machine; **E** = external access or
authority (credentials, nominated accounts, paid activation, DNS/TLS, Linux host); **V** = independent verification (Builder,
real device, screen reader, legal/rights review). Final-pin test totals are in the "Final-pin results" section below.

| Pkg | Level now | Added in these passes (beyond the rows above) | Remaining blockers (class) |
|---|---|---|---|
| 00 | CONTROLLED | Raw-byte receipt (`scripts/ks_receipt.py`), aggregate manifest b8953404 reproduced, 11,098 = 11,096 + 2 control files, junction documented (docs/KNOWLEDGE_STORE_RECEIPT.md), fcntl shim in repo | Mirror/replica absent here (E); ext4 immutable flags (C) |
| 01 | CONTROLLED | Per-source authorship evidence classes in the procedure ledger (no sole-authorship claims) | `mastering_vsls` in SIGNED_BY_MBANG without a byline: decision (V) |
| 02 | CONTROLLED | Procedure ledger: 129 records, 969 procedures, 27 arithmetic checks; `sop_ledger.faithful_check` provenance (server-side) used by VSL fidelity | Ledger structure fields keyword-extracted, many `unconfirmed`; semantic confirmation per procedure (W) |
| 03 | CONTROLLED | `StreamGuard` before emission on every stream/say/retry/publisher/ad path; a stop keeps the guarded partial text | `_wrap` structural rewrites and agent_general/agent_plus post-stream redaction still emit `final_text` (W); real-model streaming (E) |
| 04 | CONTROLLED | Positioning/ICP routes, chat tool, Growth kit screen | Live research (E) |
| 05 | CONTROLLED | Positioning/USP routes and screen; goal-engine price conflict question | Real member data (V) |
| 06 | CONTROLLED | `money.py` Decimal; the four source corrections as tested functions | `advice_math`/`scaling_plan` display arithmetic partly float (W) |
| 07 | CONTROLLED | Exact diagnostic with unit-consistency checks | None internal |
| 08 | CONTROLLED | (unchanged this pass) | Live prospect search (E) |
| 09 | CONTROLLED | Referral routes, chat tool, screen | Real intro sends (E) |
| 10 | CONTROLLED | Cold pitch routes (member-scoped, gated queue) | Real Loom/video (E) |
| 11 | CONTROLLED | Normaliser: Decimal amounts, ranges/refusals, negation-safe intents, business-defined phrases | None internal |
| 12 | CONTROLLED | Bookings pending until signed webhook/authenticated readback; `recorded_local`/`owner_reported` states; no invented slots in a real workspace | Live calendar availability/booking (E); lead-inbox label still "Booked" for owner-set times (W) |
| 13 | CONTROLLED | Ladder/ICS/pixels follow journey truth; Calendly signed webhook and readback | Real delivery/attendance (E) |
| 14 | CONTROLLED | Flows engine for follow-up/reactivation | Real sends (E) |
| 15 | CONTROLLED | Flows pre-step consent/suppression/quiet-hours/legal checks; channel replies re-check connection stamps | Real email/SMS/WhatsApp, A2P (E) |
| 16 | CONTROLLED | Rev-share routes/screens, versioned terms, uncleared funds held, terms before payment, prohibited vendor | Real payments/settlement (E) |
| 17 | CONTROLLED | Generation/account re-check at approval, execution and every live call | Real Stripe/Sheets (E) |
| 18 | CONTROLLED / BLOCKED (real mail) | Signup mail template names MBang AI | Real mail delivery and link journey (E) |
| 19 | CONTROLLED | (unchanged) | None internal |
| 20 | CONTROLLED | Member rules and memory in every generation path, per-member scoping, offline replay scoped; goal intake corrections supersede | None internal |
| 21 | CONTROLLED | Ad copy restrictions kept by `ad_guard`; creative brief routes | Real provider output (E) |
| 22 | CONTROLLED | Media/video/voice-clone calls behind the mandatory spend gate | Real provider generation (E) |
| 23 | CONTROLLED | `zero`/`delayed` analytics states; no cross-currency/window ratio | Real ad accounts (E) |
| 24 | CONTROLLED / BLOCKED (native) | Typed Thunder Dome manifest, exact ABO split, exclusion blocking, readback verification, exec_hub proposals only | Native 3-second exclusion audiences with live readback (E) |
| 25 | CONTROLLED / BLOCKED (native) | Hammer/Forester/Venus/Harvester manifests with evidence transitions | Native events/audiences live (E) |
| 26 | CONTROLLED | Exact +20% scaling, warm frequency is not cold fatigue | Real accounts (E) |
| 27 | CONTROLLED | Page lifecycle recorded up to approved_publication; never "public" without an external readback | Public hosting/DNS/TLS (E) |
| 28 | CONTROLLED | Variants, promise terms (Q&A only with confirmed staff), reschedule, late registrants, suppression, durable claims | Zoom/YouTube hosting explicitly unsupported (E); real broadcast (E) |
| 29 | CONTROLLED | Decimal deposits/minor units; goal engine Scenario B entitlements | Real payments (E) |
| 30 | CONTROLLED | Fulfilment routes and screen | Live integrations (E) |
| 31 | CONTROLLED | Reporting routes, EOD worker, exact sums, freshness/missing-data status | Live CRM/booking feeds (E) |
| 32 | CONTROLLED | Retention routes, daily worker | Real sends (E) |
| 33 | CONTROLLED | Hiring/team routes and screens; exact capacity; no automatic decisions | None internal |
| 34 | CONTROLLED | (unchanged) | Real recordings with consent (E) |
| 35 | CONTROLLED | Per-member drill decks with migration and rollback | None internal |
| 36 | CONTROLLED | Content calendar routes and screen | Real publication (E) |
| 37 | CONTROLLED | Command centre reads the real response, freshness shown, unknown never 0 | None internal |
| 38 | CONTROLLED | Goal engine: intake, versioned plans, effect ledger, reconcilers, signed events; Scenarios A and B; task_events progress | SystemAdapter has no live calendar read / CRM write (E) |
| 39 | CONTROLLED (browser) / BUILT (Linux desktop) / BLOCKED | 16-state member computer, viewer tokens, Origin checks, takeover/hand-back, privacy masking, real Edge fixtures; typed progress in chat | Linux desktop runtime on the Linux host (E/V); sticky routing for multi-worker live sessions (W); WebSocket transport dependency (E) |
| 40 | CONTROLLED (fixture) + local engine verified on this machine / BLOCKED | Push-to-talk audio: WAV transport, Windows System.Speech STT/TTS, barge-in, quota, retention | Real microphone/speaker journey (V); provider audio and consented clone voicing (E) |
| 41 | CONTROLLED | Re-checks everywhere incl. channel replies; flow cards owner-only; identical re-save keeps the generation | None internal |
| 42 | BUILT/CONTROLLED / BLOCKED (activation) | Mandatory gate on every chargeable path; Decimal ledger; evaluation runner (dry-run) | Builder: verify pricing, `ai_ledger init`, activation record (E) |
| 43 | CONTROLLED / BLOCKED (release gates) | Production guard, seeders refuse on real DBs, readiness candidate/config/capabilities, full-store backup + rehearsal, no replay after restore, deploy_prereqs, capacity model, local probe | Linux deployment, real-store full backup, representative 700-member load (E/V); `db.py` `demo` column DEFAULT 1 needs a reviewed migration (W) |
| 44 | CONTROLLED / BLOCKED (rights) | Honest native name | Grok embedding rights/API/terms (E) |
| 45 | CONTROLLED | (unchanged) | None internal |
| 46 | CONTROLLED | Identical re-save keeps the generation; a credential change bumps it | Real OAuth providers (E) |
| 47 | CONTROLLED | Brand "MBang AI" with rendered inspection; ops, flows, goals, computer and audio screens; 360px checks | Screen-reader run (V) |
| 48 | CONTROLLED | Journey tracking matrix (consent, binding, objective, dedupe) | Ad senders do not yet call `journey.tracking_decision` (W) |
| 49 | CONTROLLED | Exact capacity ceilings; a new offer does not inherit a close rate | None internal |
| 50 | CONTROLLED | Profile funnel routes | None internal |
| 51 | CONTROLLED | Thinking-time routes and screen | None internal |
| 52 | CONTROLLED | Lead-magnet routes; flows keyword triggers | Delivery needs a hosting readback (E) |
| 53 | CONTROLLED | Team cadence routes and screen | None internal |
| 54 | CONTROLLED | Exact cohort economics | None internal |
| 55 | CONTROLLED | Local SEO routes, owner-only publish gate | Crawl/rank measurement (E) |
| 56 | CONTROLLED | Refund routes and screens; checkout refund reconciliation | Real payments (E) |
| 57 | CONTROLLED | Experiment routes and screen | Provider split tests (E) |
| 58 | CONTROLLED | Checkout disclosure in minor units, order states, refund reconciliation | Real checkout/payment (E) |
| 59 | BUILT / BLOCKED (native) | Community routes (drafts gated) | Native community platforms (E) |
| 60 | CONTROLLED | Private practice-plan routes and screen | None internal |
| 61 | CONTROLLED | Migration routes, dry-run, apply refused without clearance | Real HubSpot/GHL accounts (E) |

Cross-cutting (addendum): automation flows (s11) CONTROLLED; production isolation (s17) CONTROLLED; brand (s1) CONTROLLED;
procedure ledger (s5) CONTROLLED with unconfirmed fields; closed-loop goals (s19) CONTROLLED.

### Open internal engineering (class W, owned by Claude Code, not Builder)
1. PARTLY DONE 2026-11-08: every procedure reviewed (see Production-completion pass results); linking procedures to code and acceptance is open. Earlier wording: 3,097 fields read `unconfirmed` across 969 procedures (trigger 838, success evidence 790, decisions 755, member inputs 714); confirming them means reading 3.86 MB of primary text, so it waits for the user's go-ahead on the cost.
2. DONE 2026-11-08. General, quick and wrap-up clean-ups run per segment through the stream `post=` hook, before text is shown. Two whole-text passes remain in `_wrap`, for text from earlier steps of the same turn only (bare links, member wording). A dropped mechanism or video-limit line is now said after the wrap-up instead of being rewritten into it.
3. DONE 2026-11-08. `advice_math` and `scaling_plan` work in Decimal; JSON field types are unchanged.
4. DONE 2026-11-08. An owner-set time reads "Time arranged"; only a calendar confirmation reads "Booked", whatever the dropdown sends. Older rows are shown truthfully and not rewritten. Follow-ups still stop for an arranged time.
5. DONE 2026-11-08 for the only ad sender in the repo (funnel `<img>` pixel). Tags need the visitor's opt-in (cookie, off by default, revocable), a published page and the bound pixel; Lead and Schedule pass `journey.tracking_decision`. A call booking no longer fires CompleteRegistration. Webinar registration still fires no conversion of its own. No server-side conversions sender exists yet; a future one must call the same gate.
6. DONE 2026-11-08 for new databases. Existing ones: `scripts/migrate_demo_default.py`, not run. Adapter fixture tables (`ac_*`, `cf_*`, `crm_*`, `ghl_*`, `hs_*`, `ad*`, `call_review`, `outreach_loop`, `users`) keep DEFAULT 1 and were not reviewed in this item.
7. DONE 2026-11-08 in code, unverified on a real multi-process host. With `OPERATOR_WORKER_URL` set per process, a request for a session another live process holds is forwarded there; otherwise an honest 503. Sessions cannot be moved between hosts.
Optional: chat phrases to `goal_engine.intake`; `webinar_system.create(template, variant)`; `db.decide` dispatch for flow cards.

### Live acceptance matrix (REAL VERIFIED stays blocked until these exist under separate permission)
Each external capability needs a nominated owner-controlled account, actor, scopes, payload/recipient/resource bounds, approval
identity, candidate hash, cost ceiling, test procedure, native receipt, readback, revocation and rollback. Builder coordinates;
Junior and the business partner authorise. Capabilities: xAI chat/stream/vision/image/video (after pricing verification and
ledger activation, inside the $40 total including the $15 smoke slice); Higgsfield jobs; ElevenLabs clone; email (SendGrid) and
Gmail; SMS/WhatsApp (A2P); Telegram/Slack replies; Calendly/Google Calendar availability, booking and webhook; GHL/HubSpot CRM
writes and migration; Stripe payment links/invoices/readback; Google Sheets export; Meta/Google/TikTok ad objects, audiences,
uploads and activation; social publishing; site/VSL/webinar public hosting, DNS and TLS; Zoom/YouTube (currently unsupported);
Linux member desktop runtime; real-microphone voice; 700-member representative load; mirror/replica restore drill.

## Master prompt residuals, first batch

Controlled tests only; levels unchanged and no row is REAL VERIFIED. Focused runs only: **no full integrated or per-file run on this code.**
- P38/P43: a database replaced at the same path now gets its tables back in the running process. Fixed in goal_engine, task_events, usage, automation, office, agent client ids, browser sessions and the sandbox job log (`db.prepared`). tests/test_schema_after_db_replaced.py failed first for that reason, now 20 passed.
- s17: the tenant-isolation crawl digest includes `fl_cursors` again and still shows workspace A unchanged, with the flows worker paused for the crawl. New test: a tick writes cursors only in its own workspace. What the worker does on its timer during the crawl is covered by that test, not by the digest.
- P42: hold denies text, stream, vision, xAI image, xAI video, Higgsfield, speech to text (2 callers), text to speech and voice clone with no provider request; also a retry after a hold placed mid-call, an unknown charge staying held and reconcilable, and racing threads (tests/test_ledger_hold_callers.py, 14 passed). Demo path checked only for no request.

Second batch, same limits. P43: store paths follow the checkout and a blank setting means unset instead of the current directory; other /workspace defaults are source-sync or optional features, listed in deploy/.env.template, not moved. P25/P37-adjacent ops: cancelled lifecycle steps stay readable over HTTP (the assertion that pinned the 404 was replaced by stronger ones). Observability: errors.jsonl and the owner's error page drop server paths, keys, addresses and long tokens, including lines already on disk. Procedure ledger: committed ledger.json was one line behind its generator; regenerated, no procedure changed.

## Provider gaps integrated run (389f3894)

Integrated run at `389f3894`, 3 shards, 39 minutes: 5,024 passed, 25 failed, 1 error, 31 skipped (logs: docs/baselines/2026-11-09-provider-gaps). Previous run at `7ee81236`: 4,866 passed, 25 failed, 2 errors, 35 skipped. Levels unchanged; nothing is REAL VERIFIED and no Linux run was done.

- Six tests from the previous list no longer fail. Nineteen failing tests carry over and weren't re-examined here.
- Two OpsMigration screen tests were a regression from the community routes: a trailing comment hid `/community/post` from the test's route parser. Fixed after the run; the file and its neighbours passed in a focused run, not a full one.
- `test_coaching::test_api_roles_demo_labels_and_no_internal_names` is a real, open finding and reproduces alone: `/api/coaching` sends logged-in users each citation's absolute server path (`app._with_paths`), which `/api/source` then accepts. The helper is old; citations matching on this box follows the store path commit `a69cf2a6`, which is inferred and not bisected. Not fixed.
- `test_signup_nocode::test_logout_ends_the_server_side_session` failed once with an expired-link 403. It passed alone and with the three files before it in its shard. It ran before the new provider tests in that shard. Cause unknown; not dismissed.
- `test_reliability` cron and venv tests were errors before and now fail too, with WinError 193 (a shell script started directly on Windows). Windows-specific by that error; needs the Linux run to confirm.

## Citation path fix (after a7c1b3bc)

Replaces the "Not fixed" note on `test_coaching` in the section above. CONTROLLED only. Nothing is REAL VERIFIED and no Linux run was done.

- Coaching, critique and diagnostic citations now carry the document's `doc_id`, not its absolute server path. `/api/source` takes `doc` and refuses anything else, including an allow-listed path. The allow-list and licence handling are unchanged.
- `GET /api/runs/{id}` removes `path` and `_path` from citations on read, so runs saved earlier are covered. Evidence keeps its path inside the process because `attribution.origin_of` classifies by it.
- The classic screen opens citations by `doc_id`. The new React interface has no `/api/source` call. The classic screen was not opened in a browser.
- Focused run: `test_source_refs` (new) with coaching, diagnostic, core, buyer isolation, public proxy, webinar chain and attribution files: 122 passed, 1 skipped. `test_coaching::test_api_roles_demo_labels_and_no_internal_names` passes, unchanged. No full rerun.
- Not covered: other places a citation can leave the process were not audited route by route. Funnel grounding was fixed afterwards (below). Owner screens such as live data and store status also show paths; they aren't citations and were left alone.

- Funnel grounding: `autofunnel.ground` gave owners the absolute path, which reached the VSL funnel manifest and the domain funnel response. Owner citations now show a store-relative name, or the file name for a file outside the store view. CONTROLLED: `test_source_refs`, domains and VSL funnel files, 46 passed. Saved manifests are not rewritten: 1 saved site manifests on this box checked, 0 hold an old absolute path.

## Master prompt run (see docs/MASTER_PROMPT_CHECKPOINTS.md)

P40: push-to-talk stays; hands-free voice and video calls added. CONTROLLED on a fixture and stand-ins. The local Windows engine was timed on real synthesised speech, without a model step. BLOCKED for real devices and Linux engines. Full run at `84b72843`, Windows, 3 shards: 5,181 passed, 21 failed, 1 error, 31 skipped, 19 xfailed; no new failure ids, 22 older ids not re-examined (docs/baselines/final-candidate). Levels elsewhere unchanged; nothing is REAL VERIFIED. Scenario evidence: `tests/test_acceptance_a.py`, `tests/test_acceptance_b.py`, `tests/test_member_calls.py`.

## Isolation, hold and journey update (2026-11-09)

Integrated run at `7ee81236`, 3 shards: 4,866 passed, 25 failed, 2 errors, 35 skipped, 0 deselected, 0 timeouts (logs: docs/baselines/2026-11-08-production-pass is the earlier pin; this one is docs/baselines/2026-11-09-isolation). Shared-only failures fell from 68 to 3; those were fixed afterwards in tests only and rerun in a small group, not in a full run. No per-file full run since `fe04f19d`. Levels unchanged; no row is REAL VERIFIED. P18: public signup was blocked at the door, fixed. P38: one goal walked through the UI to the adapter boundary with nothing connected, and through real adapter code with fake providers (docs/MEMBER_JOURNEY_2026-11-09.md). P42: hold now denies spending.

## Production-completion pass results (candidate fe04f19df01161a0f7fc86b4a52ee225f00046c3, 2026-11-08)

Junior's Prompt A only; Prompts B and C were not run. No level below changes and **no row is REAL VERIFIED**. Reconciliation of every package: docs/RESIDUAL_CROSSWALK.md. State before edits: docs/STATE_RECORD_2026-11-08.md. Raw logs: docs/baselines/2026-11-08-production-pass/.

| Measure | Per file (8 parallel) | Integrated (4 shards, files share a process) |
|---|---|---|
| Test files | 308 | 308 |
| Passed | 4,856 | 4,775 (counted from progress marks; the double `-q` removed pytest's summary line) |
| Failed + errors | 22 + 2 | 90 + 19 marks, 92 distinct listed ids |
| Skipped | 35 | 34 |
| Deselected / timed out | 0 / 0 | 0 / 0 |
| `npm run build` / `check` | exit 0 / exit 0 | |

Per-file failures are the set classified one by one in docs/TEST_RUN_CLASSIFICATION_fdb1e55a.md, minus the fixed hardening3 race; no new id. New skip: the POSIX-only process-group kill in test_voice_linux_adapter.
**The integrated run is not clean:** 68 ids fail only when files share a process (a sample of the errors points to shared module state and demo data; an earlier shard run in this session listed 107 failure lines with a different shard count, so it isn't comparable like for like). Update: all 68 are classified in docs/SHARED_FAILURES_CLASSIFICATION.md (1 real defect, fixed after this pin with targeted tests only; 67 labelled pollution, 47 of those inferred, not reproduced), and interoperability across the whole app is still not established by these totals. No Linux run exists.
Also seen in the integrated logs: repeated `no such table: ge_goals` tracebacks from the goal ticker, caught and printed. `goal_engine.init` remembers a database by path, so a file replaced at the same path while the process lives keeps a stale memo. Seen with test databases; low risk in production because a restore stops the process, not fixed at this pin.
Store after the last change: ledger chain ok, 16,622 lines, head 01ece7ae, 11,751 blobs with 0 mismatches, 8 LFS payloads ok, no committed store change since base.

Changes by package in this pass (levels unchanged):
- P02/s5 W1: 129 sources, 969 procedures read against the bodies; 4,542 explicit (quote re-verified), 2,179 inferred, 95 contradictory, 20 degraded, 78 unavailable, 2,037 not applicable, 1,708 unknown; 29 procedures have no body support; 967 refused tactics. Model review, not independent. **No procedure is linked to code or an acceptance test yet.** See docs/procedure_ledger/REVIEW_FINDINGS.md.
- P01: `mastering_vsls` has no byline in the body (line 29's name is an example); marked unconfirmed, owner decision open.
- P14 cleaner routes; P19 roadmap rendered on the onboarding screen (neither viewed in a browser); P48 webinar registration fires CompleteRegistration through the gate; P47 consent banner screenshots actually viewed at 375 px, light theme only (no keyboard or screen-reader pass).
- P38/s19: chat outcome requests reach `goal_engine.intake`; SystemAdapter reads Google freeBusy and GHL through connection stamps, one approved CRM write. Fake-transport tests only.
- s11: flow cards apply at decision time through `db.decide`. Node executors against real adapters were not audited.
- P28: template/variant on create; Zoom and YouTube provider interface behind all gates; still reports unsupported, nothing created.
- P40: Linux adapter exercised against stand-ins only. P39: W7 unchanged; desktop still not under the sandbox launcher.
- P43: backup coverage, vault key refusal plus readiness reason, weekly DR units (disabled), archive encryption, multi-process units, redacted request log, counters, config digest. Never run on Linux. Migration still NOT RUN; real databases inventoried read-only (every target table empty).
- P42: ledger HELD and unchanged; docs/BUDGET_RECONCILIATION.md. `ai_ledger.hold()` found to be informational; doc corrected, gate unchanged, decision open.
- Tests: 28 weak assertions replaced, 0 product defects from them. 11 /workspace hard-coded paths remain listed in docs/ASSERTION_AND_PATH_REVIEW.md, 3 fixed.

## Wiring-pass results (candidate fdb1e55a10440364d11e3273a4a58aef47af6d48, 2026-11-08)

Same method as the final pin below: frozen `git archive` snapshot, one pytest process per file, 8 in parallel. Raw logs: docs/baselines/2026-11-08-wiring-pass/.

| Measure | Result |
|---|---|
| Test files | 298 |
| Passed | 4,673 |
| Failed | 23 |
| Errors | 2 |
| Skipped | 34 |
| Deselected | 0 |
| Timed out | 0 |
| Wall time | 1,272 s |
| `npm run build` | exit 0 |
| `npm run check` | exit 0 |

The failing ids are the 8e058a6d set (documented in docs/TEST_EXCLUSIONS_WINDOWS.md), with one swap: `test_hardening3::test_start_recovery_leaves_a_live_processes_claim_alone`
(fixed earlier) is gone and `test_hardening3::test_reaped_jobs_late_result_is_dropped_and_effects_run_once` appeared intermittently, from the same leftover-worker race.
That test got the same test-only fix after this pin (assertions unchanged; 6 consecutive full-file runs: 16 passed). In-repo checks at the pin: test_release_prep runbook list, test_brand_surfaces and test_vsl_funnel_complete pass.
Tests changed on purpose in this pass, because the rule changed: pixel tags now need a published page and the visitor's opt-in, and a call booking no longer fires CompleteRegistration
(test_vslfunnel, test_reminder_ladder, test_booking_pending, test_vsl_funnel_complete); the video-limit line is said after the wrap-up (test_grokparity2); multi_worker is `unverified`, not `unsupported` (test_browser_handoff).
New test files: test_tracking_consent, test_browser_worker_routing, test_migrate_demo_default, test_wiring_money_and_stream.
The consent banner was checked by measurement at 375 px (117 px tall, two equal 44 px buttons, no sideways scroll); the screenshot itself could not be viewed in this session.

## Final-pin results (candidate 8e058a6dbfd8830332d4e2bd07583fcc18d22f07, 2026-11-08)

Run on a frozen `git archive` snapshot of the candidate (junctions to the repo's .venv, data/knowledge_store and
web/node_modules), one pytest process per test file, 8 in parallel, 1,500 s cap per file
(`scripts/pytest_per_file.py`). Environment: Windows 11 Home 10.0.26200, Python 3.13.17, pytest 9.1.1, Node v24.14.1,
npm 11.11.0; `PYTHONUTF8=1 OPERATOR_KS_NO_FLAGS=1 OPERATOR_KNOWLEDGE_STORE=<snapshot>/data/knowledge_store
OPERATOR_EMB_DIR=<repo>/data` (read-only embedding/model cache; without it, search tests rebuild 4,295 embeddings on the CPU
and time out, which is why the earlier base-snapshot run had 6 timeouts); conftest gives each process a temp data dir and
OPERATOR_DISABLE_LLM=1. Raw logs: docs/baselines/2026-11-08-final-pin/.

| Measure | Result |
|---|---|
| Test files | 294 |
| Passed | 4,649 |
| Failed | 23 |
| Errors | 2 |
| Skipped | 34 (reasons listed per test in the raw logs; e.g. no Linux desktop, no Chrome at /usr/bin, member-computer venv absent, Caddy absent, spec/git absent in the snapshot) |
| Deselected | 0 |
| Timed out | 0 |
| Wall time | 1,134 s |
| `npm run build` | exit 0 (23 door assets) |
| `npm run check` | exit 0 (124 source files) |

Every failing id is a documented Windows-environment exclusion (docs/TEST_EXCLUSIONS_WINDOWS.md, sections A-D: POSIX mode
bits, symlink privilege, bash/cron/flock scripts, Linux production paths, POSIX venv layout, Windows file-replace semantics,
the venv launcher pid, missing poppler) or a snapshot-only effect that passes in the repository at the same commit
(evidence pointers and real-store hydration). One load-sensitive test defect found in this run
(`test_hardening3` start recovery, pid reuse) was fixed after the pin as a test-only change and passes 4/4 full-file runs.

Comparison (not like-for-like; different file sets): first-pass per-file run at c7bb7f5a: 265 files, 4,069 passed, 54 failed,
1 error. Integration run at e7770a99 (snapshot without the embedding cache): 278 files, 4,129 passed, 53 failed, 2 errors,
11 timed-out files. Base 0bda87a0 (snapshot without the cache): 207 files, 2,977 passed, 103 failed, 7 errors, 6 timed out.

Corpus and store after the last change: fresh raw-byte receipt and primary manifest in docs/baselines/2026-11-08-final-pin/
(ks_receipt.json/.txt, primary_manifest.txt).

## Final completion run (2026-11-09)

Pin `8db95f010ee9960c338dc971b436e679aad216fc`, tree `c84a2767285a27668d2c662614380ef65e3ec967`. Windows only, 3 shards, about 67 minutes: **5,246 passed, 16 failed, 1 error, 31 skipped, 3 xfailed.** Logs and ids: `docs/baselines/final-completion-8db95f01`. Levels are unchanged by this run: nothing is REAL VERIFIED. Row changes: `docs/RESIDUAL_CROSSWALK.md`, last section. Handoff: `docs/FINAL_HANDOFF_2026-11-09.md`.
