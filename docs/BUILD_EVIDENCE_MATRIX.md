# Operator AI build evidence matrix (61 packages)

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
| 02 | SOP faithfulness AND member personalization | A | Partial | | | |
| 03 | Coaching, uncertainty and source-free output | B | Partial | | | |
| 04 | ICP, avatar and client-fit research | C | Partial | | | |
| 05 | Offer, USP, mechanism and pricing reasoning | C | Partial | | | |
| 06 | Reverse-engineered financial model | C | CONTROLLED | `scaling_plan.py`, `funnel_math.py`, `advice_math.py` (validation, ceilings, currency/period, labelled scenarios, cash view, full-cost gating, `check_source_arithmetic`) | `test_financial_model.py` (39) + existing | close>show is a warning not an error; questionnaire card labels still show £ (UI) |
| 07 | Bottleneck diagnosis and profitable-ad exception | C | CONTROLLED | `diagnostic.py` (unknowns, confidence, basis=rules, profitable note constant, ratio row via cohort_economics) | `test_diagnostic_fidelity.py` (7), `test_diagnostic_critique.py` (12; one old ratio-alone=scale assertion replaced) | No live AI prescription; economics inputs not yet in UI forms |
| 08 | Prospect discovery and qualification shortlist | C | CONTROLLED | `prospect_finder.py` (identity dedupe, facts with URL/timestamp/limitation, refusals before fetch, fit evidence per ICP field, literal public contacts only, research mode writes nothing), `prospect_scan.py` (stale snapshot flag, timestamp mangling fixed) | `test_prospect_evidence.py` (11) + 54 existing | Live accuracy Builder-owned; web_tools.find_prospects still defaults save=True (not owned) |
| 09 | Warm-introduction/Cuban Link/referral workflow | C | Partial | | | |
| 10 | Personalized cold video/Loom pitch | C | BUILT | NEW `cold_pitch.py` (artifact + grounding ledger, blocked when nothing inspected, verified proof only, consented member video only), `critique.py` (single_strategy, permissioned_cta rules), `delivery_steps.py` | `test_cold_pitch.py` (10) | Recording/rendering/sending not implemented or verified (Builder-owned); no live prospect page test |
| 11 | Inbound lead scoring and routing | C | CONTROLLED | `agents/sales.py` (one qualification normaliser), `chain.py` (raw answers + asked list, booked only when confirmed), `member_lead.py` (member questions, negation) | `test_lead_qualification.py` (72), `test_chain_e2e.py` (5) | Policy: unknown/contradictory core fields hold a lead at warm; mark_outcome needs a confirmed booking; no live Meta traffic |
| 12 | Real calendar availability and booking | C | CONTROLLED | NEW `booking_state.py` (requested/confirmed/rescheduled/cancelled/unknown, DST, ICS truth, account binding), `areas/booking.py` (recheck, collision, unknown POST hold, readback, cancel/reschedule ops), `live/gcal.py` | `test_booking_state.py` (12), `test_exec_booking.py` (+10), `test_calendar_live.py` (+1) | Real Google event/readback proof Builder-owned; vslfunnel request wording to adopt `booking_state.wording` (Package 13) |
| 13 | Pre-call nurture, confirmation and show-rate stack | D | Partial | | | |
| 14 | Value-led follow-up, cleaner role and reactivation | D | CONTROLLED | `lead_followups.py` (real-asset drafts or HELD, any-age pending blocks, lifecycle table, suppression everywhere, unknown prior send held), `growth_systems.py` (cleaner assignment with ownership/commission transfer, reactivation sweep, progress) | `test_followup_lifecycle.py` (10), `test_lead_followups.py` (one empty-chaser assumption replaced) | No route/chat command for cleaner functions yet; delivery readback in production Builder-owned |
| 15 | Segmented email/SMS/WhatsApp lifecycle | D | Partial | | | |
| 16 | Rev-share terms, attribution and settlement | D | BUILT | NEW `rev_share.py` (versioned terms, same-period retainer credit, settlement statement, regulated-sector block, affiliate binding/ledger) | `test_rev_share.py` (15) | Standalone library; not yet wired to owner-approval cards or Package 17 invoices; nothing executed |
| 17 | Invoices, recurring payment links and cash readback | B | CONTROLLED | `areas/stripe_pay.py` (payment_link gate write + owner only; invoice sent/paid/settled from readback; Idempotency-Key per xid-step; readback_invoice) | `test_exec_stripe.py` (old immediate-DONE assertions replaced), `test_outgoing_binding.py` | Real Stripe readback Builder-owned |
| 18 | No-code signup, activation, sessions and revocation | B | CONTROLLED / BLOCKED (real mail) | `buyer.py` (start/verify, reset-by-link, owner signups list/revoke, suspend ends sessions), `tenancy.py` (pending_signups), NEW `signup_mail.py` (off/dev/provider), `app.py` (reset bypass), `web/src/components/buyer.tsx` | `test_signup_nocode.py` (16), `test_launch_signup.py` (7) | Live mail transport = off (no provider wired; never claims delivery); public door bundle `web/src/door/Door.tsx` still shows invite-only forms (Package 47 to port); real mailbox/link/browser proof Builder-owned |
| 19 | Member/client onboarding and phased roadmap | C | CONTROLLED | `member_onboard.py` (missing list, done gate on all required intake, build_roadmap with owners/BLOCKED phases, no dates), `agents/onboarding.py` (non-generic fallback, milestone/welcome dedupe, kickoff = requested) | `test_onboarding_roadmap.py` (8), `test_ux1_onboard.py` (7) | Policy: done now needs avatar + 90-day goal too; UI does not render roadmap/missing yet (Package 47) |
| 20 | Durable member and per-client memory | C | CONTROLLED | `member_memory.py` (provenance, versions, tombstones, caps, secret refusal, context_for), `client_memory.py`, `agent_memory.py` | `test_memory_durability.py` (11) + 18 existing | Generators not yet switched to `context_for` ids (owners of agent.py/coach.py); SECRETISH now refuses 32+ char tokens in auto-saved summaries (intended) |
| 21 | Ad/copy/VSL scripting and creative diversification | D | CONTROLLED | NEW `creative_brief.py` (evidenced buying reasons, one-reason variants, awareness levels, presentation_refresh vs new_reason, resource-based cadence with source-inconsistency caveat, approval before native write), `hook_lab.claim_scan`, `ad_playbook.script` continuity | `test_creative_diversification.py` (32) | Not wired to chat tools (agent_methodlab/mbang not owned); cadence thresholds are heuristics to confirm; ad_compliance flags 'vacancy' as employment term |
| 22 | Media review, actual creative generation and cuts | D | Partial | | | |
| 23 | Cross-platform ad analytics and evidence-based fixes | D | CONTROLLED | `ads_analysis.py` (per-source attribution semantics, data_state disconnected/empty/partial/real/demo, tenant+account identity on every row, profitable-ad protection, MIN_SAMPLE suppression, proposals only), `areas/ads_fix.py` (account/campaign binding in every mode, readback before write, all ops gated) | `test_ads_analysis_evidence.py` (17) + `test_ads_analysis.py` (one pause assertion replaced by the profitable-exception assertion) | Live Meta/Google/TikTok access Builder-owned; Google/TikTok live currency labelled unknown, not fetched |
| 24 | Faithful Thunder Dome campaign construction | D | Partial | | | |
| 25 | Hammer Them/Venus Fly Trap/Forester retargeting (+25-F, 25-H, 25-V/R) | D | Partial | | | |
| 26 | Scaling, creative fatigue and budget allocation (+26-C cyclic) | D | Partial | | | |
| 27 | Personalized hosted VSL/call funnels | D | Partial | | | |
| 28 | Personalized webinar build/run/replay (+28-C/W) | D | Partial | | | |
| 29 | Book/challenge funnels and offer ascension | D | Partial | | | |
| 30 | Client fulfilment and task execution | D | Partial | | | |
| 31 | Reporting, KPIs, financial exports and EOD cadence | E | Partial | | | |
| 32 | Retention star, renewals, upsells and win-back | E | BUILT | NEW `retention.py` (taught 5-pillar star from recorded evidence, unknown never pass/fail, client-fit exception, touchpoints as owner proposals, drafts queue only), `beyond.py` (`community_health` separated; `retention_star` alias deprecated) | `test_retention_star.py` (9) | No HTTP routes yet (api_v3 owner); real client data not exercised |
| 33 | Hiring, scorecards, capacity and team management | E | Partial | | | |
| 34 | Sales-call review and coaching loop | E | Partial | | | |
| 35 | Objection drills and spaced repetition | E | CONTROLLED | `beyond.py` (member-bound drill cards with migration, due-respected recalls, mastery after 3 spaced correct recalls, truthful model/voice labels, gated role-play) | `test_objection_drills.py` (6), `test_beyond.py` | /api/beyond/drills routes still use the shared owner deck (route owner to pass member) |
| 36 | Content calendar, repurposing and social publishing | E | Partial | | | |
| 37 | Owner command centre and operational visibility | E | Partial | | | |
| 38 | Durable multi-agent planning and action orchestration | B | CONTROLLED | `goals.py` (TOOL_META, atomic claims, unknown-outcome holds, owner resolve_unknown, cancel expires approvals, actor/tenant/plan-hash binding, atomic queued->running), `api_goals.py` (resolve_unknown route) | `test_goals_durability.py` (15), `test_goals.py` (18) | Single-process threads simulate workers; distributed exactly-once and real provider POST are Builder-owned; queue_ads crash-before-record cannot be reconciled (meta_actions has no step id) -> honest unknown |
| 39 | Per-member native computer/browser | E | Partial | | | |
| 40 | Voice conversations and native voice tools | E | Partial | | | |
| 41 | All outgoing approvals, receipts and no-replay safety | B | CONTROLLED | `exec_hub.py` (gate `write`, owner_only/validate/readback hooks, binding fingerprint + session, unknown outcome, reconcile GET-only), `action_safety.py` (stale/unknown idempotency), `areas/email_send.py` (atomic step claims, real receipts or none), `agent_exec.py`, `app.py` (idem hold), `auth.py` (session on user), `api_exec.py` (reconcile route), `ExecCards.tsx` | `test_outgoing_binding.py` (23) + stripe/sheets/email/api_exec/spend_guard/agentichard sets (98 total) | Real provider receipts Builder-owned; payment links have no readback (unknown stays unknown); purchased/booked suppression hook has no registrant yet |
| 42 | Paid xAI evaluation readiness and authoritative ledger | B | BUILT / BLOCKED (activation) | NEW `ai_ledger.py`, `ai_pricing.json`; `llm.py` reserve/commit/unknown hooks (enforce only with OPERATOR_AI_LEDGER=1) | `test_ai_ledger.py` (15) | HELD by construction until a human writes the activation record (candidate/model/provider/pricing/rubric); pricing figures are placeholders for Builder to confirm; no rubric executor; no paid call made |
| 43 | Public production, backups/restores and 700-user capacity | F | Partial | | | |
| 44 | Actual Grok Bot product embedding/API parity | E | Missing (unverified rights) | | | |
| 45 | Accountability, check-ins and escalation | C | CONTROLLED | `agents/accountability.py` (atomic per-window coach-task dedupe, nudge once-claims, corrected check-ins close tasks, stage/resource-aware next steps, contactability) | `test_accountability_dedupe.py` (13), `test_v2.py` (one every-sweep assertion replaced) | Closing on corrected check-in happens at next sweep (app.py not wired); `risk_window_days` not in settings defaults; test_agentichard_agentpc never-contact batch test is a guard.py behaviour, not accountability |
| 46 | Member-owned integrations and connection lifecycle | C | CONTROLLED | `connections.py` (generation, state, capability, identity, notices, inventory), `oauth_connect.py` (tenant/user/cid-bound single-use state, redirect allow-list, scope-expansion refusal, identity readback, single-flight bounded refresh, invalid_grant -> revoked), `api_oauth.py` (inventory, notices) | `test_connection_lifecycle.py` (13) + 17 existing | Real consent/refresh/revocation and exec_hub wiring of `check_generation/live_values` Builder/41-owned |
| 47 | Enterprise UI, mobile and accessible member journey | E | Partial | | | `npm run check` fails 4 pre-existing rules |
| 48 | Qualified conversion/pixel conditioning and staged cyclic campaigns | D | Partial | | | |
| 49 | Operational capacity/growth mapping beyond revenue math | C | CONTROLLED | NEW `capacity_model.py`; `hiring.capacity_need` adapter | `test_capacity_model.py` (10) | Proposal-only (no hire/fire/pay fields); no UI wiring yet (Package 33/37); fixtures are labelled DEMO figures |
| 50 | Ethical profile funnel, positioning and market-awareness loop | D | Partial | | | |
| 51 | Thinking-time facilitation, priority and time-blocked execution | C | Partial | | | |
| 52 | Lead magnets, audience-triggered value and verified fulfilment | D | Partial | | | |
| 53 | Sales-team operating cadence, enablement and delegation QA | E | Partial | | | |
| 54 | Cohort economics, minimum ROAS and cash-flow scale readiness | C | CONTROLLED | NEW `cohort_economics.py` (CohortModel, minimum_roas, flag_source_inconsistency, scale_readiness, portfolio_allocation, compare_cohorts) | `test_cohort_economics.py` (8) | Source arithmetic (133,333 / 2.67x) flagged, corpus untouched; UI inputs pending |
| 55 | Ethical local SEO and service-area page workflow | E | Partial | | | |
| 56 | Customer service, billing/refund triage and recovery | E | Partial | | | |
| 57 | Controlled experiments and causal measurement | D | Partial | | | |
| 58 | Ecommerce catalogue, truthful checkout and recovery | D | CONTROLLED | NEW `ecommerce.py` (typed catalogue manifest, provider status unverified until readback, HMAC-bound events, page view never an order, eligible-non-buyer recovery with windows, complementary proposals, copy validator, DEMO fixture) | `test_ecommerce.py` (15) | Not wired to stripe_pay/sites/meta_ads; no real catalogue-feed provider verified |
| 59 | Actual community/group support and moderation | E | BUILT / BLOCKED (native) | NEW `community_ops.py` (capability manifest, platform choice, promise check, permissions/opt-outs, moderation preview with written-rule evidence, dedupe, cancel), `beyond.skool_engine` promise filtering, `api_v3.live_onb_queue` promises_to_confirm | `test_community_ops.py` (10) | Native delivery/group creation/moderation actions unverified and never executed; Builder connector verification required |
| 60 | Non-clinical reflection, leadership and accountable practice | E | Partial | | | |
| 61 | Faithful cross-platform funnel/CRM migration | D | Partial | | | |

## Audit register G01-G75
The separate G01-G75 audit register was not supplied to this session (searched `C:\Users\ramse\mbangai` and the repository).
Dispositions are therefore mapped to the specification's own findings (the eight "Highest-priority findings", the per-package
gaps and the final SOP-completion contracts). This evidence-link limitation is recorded here as the handoff requires.

## Commands
- Backend tests: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\<file>` with `PYTHONUTF8=1`,
  `OPERATOR_KS_NO_FLAGS=1`, `OPERATOR_KNOWLEDGE_STORE=<repo>\data\knowledge_store` (full suite: six parallel shards, see AGENT_LOG).
- Frontend: `cd web && npm run build` (production build + door assets); `npm run check` (design/naming rules).
- Store: `.venv\Scripts\python.exe -m operator_ai.knowledge_store verify` (writes `integrity.json`/`integrity.log` under the store root).
