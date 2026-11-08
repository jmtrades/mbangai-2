# Production-completion pass: handoff and consolidated request (2026-11-08)

Prompt A of Junior's `MBANG_AI_PRODUCTION_COMPLETION_PROMPTS_2026-11-08.txt`. Prompts B and C were not run.
Full-suite pin `fe04f19df01161a0f7fc86b4a52ee225f00046c3` on `windows-local-setup`, base `0bda87a0`. One later code change (the `/api/checkin` fix) and one test narrowing have had targeted test runs only, not a full run. Evidence: docs/BUILD_EVIDENCE_MATRIX.md, "Production-completion pass results".

## Where this stands against the four labels

| Label | Status |
|---|---|
| ENGINEERING COMPLETE FOR REVIEW | **No.** Internal engineering remains (section 1) |
| DEPLOYMENT READY FOR AUTHORIZATION | **No.** Never run on Linux; needs section 1 items 3 and 4 at minimum |
| PILOT VERIFIED | No. No live account has been touched |
| PUBLIC RELEASE APPROVED | No |

The full live vision is not complete. Nothing here is REAL VERIFIED.

## 1. Internal engineering still open (Claude Code)

| # | Item | Impact | Safe work already done |
|---|---|---|---|
| 1 | Link the 969 procedures to code and acceptance tests (`implementation_links` is empty) | No claim that the app follows a given procedure can be backed yet; 1,708 fields stay unknown | Every procedure reviewed; package index in REVIEW_FINDINGS.md |
| 2 | DONE 2026-11-09: test files are isolated in a shared process; shared-only failures fell from 68 to 3, then those were traced and fixed. A repeat of the full integrated run, and a Linux run, are still needed | Per-file and integrated results now agree apart from the classified list; the shared run keeps the recurring loops off | docs/SHARED_FAILURES_CLASSIFICATION.md, docs/MEMBER_JOURNEY_2026-11-09.md |
| 3 | Member computer on Linux: desktop under the sandbox launcher, session resource and egress limits, WebSocket or a decision to keep polling | P39 can't be accepted | Requirements in docs/LINUX_RUNTIME_REQUIREMENTS.md |
| 4 | Linux voice costs: a model load per turn, no cap on concurrent workers | P40 won't hold at load | Adapter built, tested on stand-ins |
| 5 | Native strategy compilers: Thunder Dome exclusions (`wire_shape_verified` false), Hammer, Forester, Venus, Harvester readback; Google and TikTok | P24 to P26 not faithful without native support | Typed manifests and readback contracts exist |
| 6 | Screens for routes that have none: P02, P29, P34, P44, P50, P54, P55; P14 cleaner | Members can't reach these from the UI | Routes exist and are tested |
| 7 | Provider adapters are now built but tested only against fakes: signup mail (SendGrid, SMTP), Stripe refund executor, Telegram and Slack community posts, read-only HubSpot export. Still not built: mail bounce and delivery feed, GHL migration import execution, HubSpot writes, other community platforms. CRM create-field has a live GHL path only and still queues a proposal when not live, by design | P18, P56, P59, P61 can't reach live acceptance until a real account is authorised | No real provider contacted |
| 8 | Audit every flow node executor and every webinar and challenge journey against real adapters | P15, P28, P29, s11 | Node types and gates tested on fixtures |
| 9 | Backup: owner workspace folders outside the set (`member_browser/` holds sign-in state, so owner decides first), restore drill unscheduled, off-site copy | DR incomplete | Weekly full-store units written, disabled |
| 10 | Smaller: 11 hard-coded `/workspace` paths, `errors.jsonl` unscrubbed paths, blank `OPERATOR_KNOWLEDGE_STORE` semantics, cancelled lifecycle steps unreadable over HTTP, goal engine's table memo goes stale if a database file is replaced at the same path | Low | Listed in the review docs |

## 2. Decisions needed

| # | Decision | Owner | Recommendation |
|---|---|---|---|
| 1 | Final customer brand string. The one direct statement on record is the user's correction to "MBang AI" (docs/BRAND_DECISION_EVIDENCE.md) | Junior / owner sign-off | Confirm "MBang AI" |
| 2 | `mastering_vsls`: the project's signature record says MBang signed it; the body has no byline. Keep or remove the signed tag? | Owner | Remove unless the original record can be produced |
| 3 | DONE 2026-11-09: `ai_ledger.hold()` denies new chargeable calls until a named person releases it; history and the $40 total including $15 are unchanged. Builder should review this gate change | Builder | Review it |
| 4 | Run item 1 of section 1 now? It's the largest remaining token cost: the W1 review used roughly 5M tokens of plan usage, and linking should use less | Ramsey or Junior | Decide after reading section 1 |
| 5 | The source teaches many tactics the product refuses (967 recorded, incl. fabricated proof and discriminatory screening). Rights and reputational review of what the corpus contains | Junior / business partner | Read REVIEW_FINDINGS.md before any member-visible use of those sources |

## 3. External access and authority (no secrets here; nothing requested is authorised by this document)

| Item | Owner | Cost | Exact approval needed |
|---|---|---|---|
| Linux host, proxy, TLS, storage, backups target and key escrow | Builder, Junior approves | Hosting price to be filled by Builder | Provisioning and DNS, separately |
| AI: locate the authoritative ledger and prior usage, verify pricing, reviewed initialisation, activation record (docs/BUDGET_RECONCILIATION.md) | Builder, Junior approves | Inside the existing $40 total including the $15 smoke slice | Activation binding approver, candidate SHA, model |
| Fresh evaluation run (docs/EVAL_RUBRIC_FRESH.md) | Builder | Priced after pricing is verified | With the activation |
| Local installs: poppler, tesseract, Playwright Chromium (docs/INSTALL_REQUESTS.md) | Ramsey | Free | Go-ahead per item |
| Existing-database migration (`scripts/migrate_demo_default.py`; every target table is empty) | Owner | None | Exact migration permission, server stopped |
| Live acceptance per capability: mail, SMS/WhatsApp A2P, calendars, CRMs, Stripe, Sheets, ad platforms, social, community, media, voice clone | Builder coordinates; Junior and business partner authorise | Per provider | An action card per Prompt B: account, recipient, payload, limits, readback, rollback |
| Webinar hosting provider choice (docs/WEBINAR_HOSTING_PACKAGE.md) | Junior | Provider page; Builder fills | Named account and test event |
| Grok embedding rights, only if embedding is claimed | Junior | Unknown | Terms review |
| Real microphone, screen-reader and keyboard pass; independent security and penetration review; privacy and data-processing review | Builder, qualified reviewers | Unknown | Named reviewers |
| G01-G75 audit register, never supplied | Junior | None | Supply it, or confirm it's retired |

## 4. Review bundle
Private bundle, not uploaded: `C:\Users\ramse\mbangai\handoff_private\<final evidence commit>\` (see AGENT_LOG). Apply with `git am --keep-cr --whitespace=nowarn patches/*.patch` on a detached `0bda87a0`, then compare `git rev-parse HEAD^{tree}` with the manifest. Builder's exact-pin review comes before any merge; merge, push and deployment remain unauthorised.
