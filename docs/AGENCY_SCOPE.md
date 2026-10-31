# Agency scope: "give it a goal, it runs the agency" (31 Oct 2026)

Goal: given a goal, the agent plans, researches, finds prospects, reviews ads/funnels/VSLs/Looms, drafts outreach, books calls,
runs follow-ups and reports back, end to end with minimal input. **Every outward step (DM, email, post, booking, spend, job
posting) becomes a one-tap approval card. Purchases go to the provider's own checkout. Nothing is sent by the agent on its own.**

Estimates are for one engineer-agent working on this codebase, to "works on staging with tests". "Production-grade" adds
the second number (hardening, real provider apps, monitoring). Days = working days.

## What already exists (reused, not rebuilt)
| Piece | Where | State |
|---|---|---|
| Read-only headless browser + SSRF guard, DDG search | `browse.py` | single-browser semaphore, no pool/steps/tenant context |
| Durable job queue (idempotent, retries, backoff) | `jobs.py` | in-process threads, SQLite per database |
| Approval queue + executor hub (send/spend/post gates, practice simulators, audit) | `db.enqueue`, `exec_hub.py`, `agent_exec.py` | live |
| Outreach loop (opener → follow-ups → booking → show-up ladder) | `outreach_loop.py`, `chain.py` | practice/mock transport, approval-gated |
| Prospect verify (public pages only) | `prospect_scan.py` | finding is runner-fed, verifying automated |
| Funnels/VSL sites, publish, domain hand-off | `sites.py`, `areas/publish_site.py` | live |
| Meta launch/scale/pause with approval | `meta_ads.py`, `agent_meta.py` | practice + live gates |
| Reviews (ad/funnel/VSL/email/webinar), page screenshots | `agent.py review_work`, `deep_review.py` | live |
| Tenancy: one SQLite file per tenant, contextvar binding | `tenancy.py`, `db.py` | live |
| Business memory, schedules | `agent_memory.py`, `agent_schedules.py` | live |

## Components, steps, estimate, blockers
Owner of each part (parallel workers from 22:47): E+G+integration = agent-v1 (executor), I = w2, C/research ads = w3,
video ads = w4, B/D browser+prospects = w5, F = w6.

### E. Autonomous goal runner — 3 days staging / +4 days prod
1. `goals.py`: tables goal_runs, goal_steps, goal_board (blackboard); state machine queued→running→waiting_approval→done/failed/cancelled.
2. Planner: rules template per goal type (get clients / launch funnel / review my marketing / research) + optional AI plan; each step = role, tool, inputs, depends_on.
3. Executor: steps run through existing tools; outward steps → approval queue (`waiting_approval`), resumed on decision.
4. Checkpoint after every step (resumable after restart), retries with backoff, per-run budget (wall time, tokens, browser minutes, steps).
5. Follow-up loop step (re-check after N hours via schedules), final consolidated report deliverable.
6. API + live progress view (polling) + chat entry ("run my agency: get me 10 booked calls from gym owners").
Blockers: AI budget is 0 on buyer workspaces → plans/drafts are rules-only there; real sends need provider apps (see connect table).

### G. Swarms — 2 days staging / +3 days prod (on top of E)
1. Orchestrator splits a goal into role agents (researcher, prospector, reviewer, copywriter, setter, analyst, reporter).
2. Dependency resolution (DAG on depends_on), parallel execution of ready steps, per-tenant concurrency cap and budget.
3. Shared blackboard (facts/artefacts each role posts, others read), team board view, one approval queue, one report.
Blockers: one box (8 vCPU / 15 GB) — real parallelism is bounded by LLM rate and browser pool size.

### B. Browser service — 3 days / +5 days (w5)
Playwright Chromium pool, per-tenant isolated context, concurrency limit, timeouts, download sandbox, SSRF guard (exists),
open/read/extract/screenshot/click/type(search boxes only)/scroll, step log + screenshots streamed to chat.
Blockers: bot checks on IG/TikTok/LinkedIn (we do NOT bypass them; those sources degrade to "open it yourself").

### C. Research — 2 days / +2 days (w3)
Multi-query search (DDG HTML today; a paid search API would be more reliable), fetch, extract, dedupe, cite; report deliverable.
Blocker: no search API key; DDG HTML is rate-limited.

### D. Prospect finding — 3 days / +5 days (w5)
ICP → queries → public pages → extract handle/followers/niche/offer/signals → score → CRM leads labelled with source.
Blockers: IG/TikTok/FB public pages often require login for counts → partial data; X API only if a key is configured; robots.txt respected.

### H. Hiring — 3 days / +3 days (unassigned; next after E/G if no worker takes it)
Role brief → listing → approval-gated posting (API where it exists: none of the big boards offer free posting APIs → ready-to-post package
+ board post page), read-only sourcing, hosted intake form (reuses sites), AI screening scorecard, approval-gated interview booking.
Blockers: job-board APIs are partner-only (Indeed/LinkedIn).

### I. Ad-account analysis — 4 days / +5 days (w2)
Pull structure/spend/insights by breakdown/creatives/frequency, benchmark + course kill/scale rules, fatigue, learning-limited,
fragmentation, overlap, tracking gaps → ranked one-tap fixes. Practice accounts + mocks only.
Blockers: Meta app review for ads_read on other people's accounts; no real accounts may be touched today.

### J. Client memory — 2 days / +2 days (unassigned; w-whoever is free)
Per-tenant client records, "add client X" → research profile with sources/dates, injected into chats, edit/archive, in-flight job
cancel/reassign notice (hooks into E), scheduled refresh, isolation.

### F. Enterprise — 5 days / +10 days (w6)
Metering on every action + usage page + caps; cross-tenant attack tests on every endpoint; connect security pass → SECURITY_CONNECT.md;
load test 1,000 DAU (peak 50–100 concurrent) with p50/p95/errors and box ceiling. Existing numbers (docs/load_test_latest.json):
health 440 rps p95 647 ms @100 conc; dashboard p95 485 ms @10; search p95 852 ms @20.
Blocker: SQLite + one box. Real hosting for 1,000 DAU: 2× app nodes (4 vCPU/8 GB) + Postgres + Redis queue + a separate browser pool.

### K. Edge cases — 2 days (after E/G/J land; matrix in docs/EDGE_CASES.md)
Client removed mid-project, token expired, approval denied/expired, missing data, rate limits, partial failures, duplicates,
concurrent edits, caps hit, user deleted, role changes.

## Totals (honest)
Staging-complete A–K: ~32 engineer-days serial; with 6 parallel workers ≈ 1–1.5 weeks wall clock.
Production-grade (real provider apps approved, Postgres, monitoring, security review): +6–8 weeks, gated mainly by
Meta/Google/TikTok app reviews and Google CASA, not by code.

## Hard limits that do not change
No sends without approval; no logins at providers by the agent; no bot-check bypass; no purchases by the agent; no real ad/client
accounts in tests; buyer tenants never name the course owner; AI disclosure stays.
