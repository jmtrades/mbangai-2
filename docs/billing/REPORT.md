# Billing v2 report

HEAD before: `db0dfd52`   HEAD after: `ad3fd8af` (code; this report line updated in the next commit)   Branch: `windows-local-setup` (not master; no merge, no force-push, per Junior's rules)   Deploy: Render auto-deploys `windows-local-setup` on push. Each push was tested first. Deploy health was not checked by the agent.

Stripe mode during work: **TEST only (confirmed)**. No Stripe call was made at all: the tests use setup mode or a fake transport.   OPERATOR_ENV changed: **NO (confirmed)**   Live switch (`OPERATOR_CREDITS_STRIPE_LIVE`) touched: **NO (confirmed)**

## Packages

| Package | Status | Commit | Tests added | Notes |
|---|---|---|---|---|
| B1 price book | done | 0c2c367f | test_price_book.py (9) | Immutable versions, `floor_check()`, box-only billing flags |
| B2 ledger + lots | done | 0c2c367f | test_ledger_v2.py (10) | Append-only, deterministic `entry_id`, `verify_ledger()` |
| B3 holds/settlement | done | 87637e04 | test_holds_settle.py (14) | Higgsfield, browser_meter, voice. Checkpoint in AGENT_LOG.md |
| B14 migration | done | 3699f63e | test_migrate_billing_v2.py (7) | Dry run by default, `--apply` with backup, `--rollback` |
| B5 Stripe TEST bootstrap | done (code) | 3699f63e | test_stripe_bootstrap.py (5) | Refuses non-test keys. **Not run against Stripe** (Junior runs it) |
| B6 Checkout/subs/portal/webhook | done | b2524a17 | test_stripe_flows.py (11) | Checkpoint in AGENT_LOG.md |
| B9 refunds/disputes/comps/codes | done | b2524a17 | test_refunds_disputes.py (11) | Refunds TEST/setup only, never live |
| B7 auto-refill | done | 0748c9ff | test_auto_refill.py (7) | Opt-in, exact consent, capped, idempotent, SCA asks first |
| B8 dunning state machine | done | fbeb6f11 | test_dunning.py (5) | Nothing auto-deleted |
| B10 welcome + anti-abuse | done | fbeb6f11 | test_abuse.py (9) | HMAC-only identifiers |
| B11 billing notices | done | fbeb6f11 | test_billing_notices.py (8) | In-app plus an email **draft** through the approval queue; nothing sends |
| B4 metrics/margin | done | 8e4410e8 | test_billing_metrics.py (7) | In-app alerts only |
| B13 owner centre + revenue share | done | 8e4410e8 | (in test_billing_metrics.py) | `executed=False`, owner approval required |
| B12 member billing UI | done (partial) | ad3fd8af | test_billing_ui.py (6), web/scripts/billing.test.mjs (3) | Phase 2 (11 Nov 2026): every member action of 100+ credits now asks first. Taps: 409 `confirm_cost` and the `CostPreview` dialog. Builds asked for in chat, Start/Ask or a goal: a `cost_confirm` card (also on the Credits page). See `tests/test_phase2_pause_resume.py` |
| B15 docs + replay/secret tests | done | ad3fd8af | test_webhook_replay.py (2) | Gitleaks not run (not installed; needs approval to install) |
| Acceptance item: pause at 0 credits mid-job with checkpoint/resume | **not done** | — | — | See "Open risks" |

## Code changes

- **New modules:** `price_book.py`, `credit_lots.py`, `browser_meter.py`, `billing_ops.py`, `auto_refill.py`, `billing_state.py`, `abuse.py` (plus `disposable_domains.txt`), `billing_notices.py`, `billing_metrics.py`, `billing_view.py`.
- **New scripts:** `scripts/migrate_billing_v2.py`, `scripts/stripe_bootstrap.py`.
- **Front end:** `web/src/lib/billing.ts`, `web/src/views/Billing.tsx` (rewritten), `web/src/components/credits.tsx` (`CostPreview` modal using the shared dialog hook), and `web/src/views/OwnerCredits.tsx` (metrics, revenue-share statement).
- **Changed modules:** `credits.py`, which dispatches to v2 when the flag is on; the v1 path is unchanged. Also `api_credits.py`, `usage.py`, `media_providers.py`, `creative_jobs.py`, `creative_gate.py`, `creatives.py`, `voice_agent.py`, `browser_service.py`, `agentpc/runner.py`, `buyer.py`, `sites.py` (paused page), `ops_worker.py` (billing tick) and `settings.py` (flags).
- **Differences from the prompt (HEAD ≠ 271e754):**
  - The work is on `windows-local-setup`, not master, per Junior's instruction.
  - The revenue-share fields are named `partner_*`. The partner name comes from the server, because the UI name check bans the owner name in UI code.
  - Funnel and webinar builds are wired to `usage.billed` (fixed price, held first) through `operator_ai/paused_builds.py` since 11 Nov 2026. Other priced actions (coach_answer, vsl_script, reviews, follow-ups, weekly report) still bill through the token fallback (4.99x).
  - xAI, in-house metering and LiveKit are not wired.

## Test results

- **pytest (full suite, Windows dev box):** 5,656 passed, 33 failed, 31 skipped, 3 xfailed, 1 error (2 h 25 min).
  - The 64 billing, credits, usage and UI test files were rerun together: 852 passed. The 19 failures in that rerun are all outside billing.
  - Windows-only failures: a 0700 chmod check (`test_demo_split` vault), `WinError` file locks in publish and backup tests, a scanned-PDF/vision test, and watchdog and venv-rebuild timing.
  - Order-dependent failures: `test_spend_mandatory` (44 tests) and `test_hardening3` fail only in the long combined run. They pass on their own, and also when run straight after every new billing suite (69 passed).
  - None of these failures touch files changed by billing v2. No baseline full run on this box was available to compare against.
- **New suites:** 14 Python files, 111 tests, plus 3 Node tests.
- **Webhook replay:** 4 TEST events (subscription created, invoice paid, pack checkout, subscription updated). They were applied 1x, 5x, and 2x shuffled with seeds 1, 2, 3, 7 and 11. The final wallet, live lots, ledger total and collected revenue are identical in every order: **yes**.
  - The replay found a real bug, now fixed. When `customer.subscription.created` arrived before the first `invoice.paid`, the invoice "closed" the cycle the subscription had just aligned. It rolled over 50% of the paid allowance, worth 20,000 free credits on Growth. Now an invoice whose period starts at the current cycle start replaces that cycle's allowance and never rolls it over.
  - Signature checks are covered in test_stripe_flows.py: a bad signature and a timestamp 10 minutes old give 400, and a missing secret gives 503. Events are only applied after the signature check passes.
- **Concurrency:** 6 processes × 4 threads against one workspace (test_credits_concurrency.py). Negative balances observed: 0. Ledger equals wallet: yes. Concurrent auto-refill triggers give exactly one charge (test_auto_refill.py).
- **Secrets:** test_webhook_replay.py scans the audit and queue tables of the platform DB and every workspace DB, plus every `*.log`, for `sk_`/`rk_` live or test keys, `whsec_`, `pk_live`, `Bearer sk_` and `Key …`. Findings: 0. `scripts/secret_scan.py --cached` is clean before every push. **Gitleaks: not run** (not installed).
- **Web build:** `npm run verify` (tsc build, door-asset check, UI checks) passes.

## Stripe TEST catalogue

Not created. The agent has no Stripe key and made no Stripe calls. `scripts/stripe_bootstrap.py --apply` creates it:

- idempotent Products;
- lookup-keyed Prices with `tax_behavior=exclusive`;
- the `PLAN_MEMBER_15` coupon;
- a Customer Portal configuration.

It then publishes the lookup_key → price id map into the price book. Run it without `--apply` first for a dry run.

## Price book

Version `pb-2026-11-11c` (repriced 11 Nov 2026 on Junior's 4.5x rule; `c` also lifts token billing to 4.99x). The full table, with the old price, worst-case cost and multiple for each action, is in `docs/billing/PRICING.md`. Video costs 100 credits a second at 1080p (5 s = 500) and 450 a second at 4K (5 s = 2,250). The browser-run cap is 4,200 credits (60 minutes).

**4.5x floor (projection; every provider price in ai_pricing.json is `verified: false`).** At the cheapest credit price (Agency founding annual, $0.003323 a credit), every action now sells for at least 4.5x its worst-case cost. The lowest are funnel build, webinar build and realtime voice at 4.57x. Before the reprice, 14 of 17 actions were under 4.5x (8 were under 4x). `validate()` refuses to publish a book with any action under 4.5x, and a test fails if any default action drops under it.

## Migration

Not run against any real tenant. `scripts/migrate_billing_v2.py` gives a per-tenant dry-run summary by default. `--apply` takes a state_backup archive and per-tenant DB copies first, runs `verify_ledger` and checks balances. `--rollback <dir>` restores. The test suite covers dry run, apply, idempotent re-apply and rollback.

## Open risks / needs Junior

- **Stripe TEST setup (Render env and Stripe dashboard):**
  - Set `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` to an `sk_test_` key.
  - Run `scripts/stripe_bootstrap.py --apply`.
  - Add the webhook `https://mbangai.com/api/billing/stripe/webhook` with the events listed in `LAUNCH_CHECKLIST.md`, and set `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET`.
  - Turn on Smart Retries (4 attempts over 14 days) and Radar.
- **Owner flags** via `scripts/tenant_admin.py`: `billing_v2_enabled` (off in production by default), then as wanted `auto_refill_enabled`, `stripe_tax_enabled`, `founding_enabled`, `welcome_grant_enabled`, `dunning_enabled` and `revshare_reports_enabled`.
- **Migration:** run it as a dry run first, then with `--apply`.
- **End-to-end TEST purchases** with cards 4242…, 4000 0025 0000 3155 (SCA) and 4000 0000 0000 0341. None were done.
- **Provider prices:** confirm every `ai_pricing.json` entry, including the Kling 3.0 std endpoint assumption and the Higgsfield 4K image price. Then decide on the 8 floor-check actions.
- **Not implemented:** pausing a job at 0 credits with a checkpoint and resuming it after a top-up (for webinar builds and browser runs). Today a job that runs out stops at its hold or cap, and the unused credits are released.
- **Cost confirmation (Phase 2):** builds and browser runs ask first, from a tap or from chat. Media generation isn't member-facing yet (owner only), so it has no dialog.
- **Invoice PDFs:** links go through the Stripe Customer Portal.
- **Gitleaks:** install it and run `gitleaks detect --no-git -s .` (needs approval).
- **Live, by Junior only:**
  - the live catalogue;
  - the live webhook secret;
  - Stripe Tax registrations;
  - accountant sign-off on VAT and breakage;
  - solicitor sign-off on `TERMS_DRAFT.md`;
  - then `OPERATOR_CREDITS_STRIPE_LIVE=1`.
- **Local dev leftovers:** two empty test workspaces named "Replay Co (TEST)" (`rp4a93bcb5`, `rpd824cb39`) were created in the local `data/` by a debug script before live_guard stopped it. They are local only and never committed. They were left in place (not deleted) for Junior to remove or keep.

## Decisions taken

- **3 sign-ups per IP per day:** this only withholds welcome credits. It never blocks sign-up, so a workshop on one wifi still works.
- **`billing_mail_preapproved`** only labels drafts. It never bypasses the approval queue.
- **Downgrade:** a downgrade keeps the normal one-time rollover.
- **Failed payments:** after 14 days past due, there are 7 more days of grace before the downgrade to Free.
- **Voluntary cancel** goes to Free and never pauses funnels.
- **Data retention:** after 90 days the owner gets a review notice. Nothing is deleted automatically.
- **Phone verification:** with no live SMS, it is held for owner review. No SMS is sent.
- **Revenue figures** are treated as USD-equivalent minor units, with no FX conversion.
- **First invoice of a subscription** replaces the allowance of the cycle the subscription aligned, with no rollover. The result is the same in any event order (the replay fix above).
- **Old ledger rows** are not back-filled. Migration adds one `migrate` row per wallet.
- **Kling 3.0 std** is assumed for 1080p video. 4K also needs the `video_4k_enabled` flag.
- **Floor-check shortfalls** were reported, not repriced.
- **Spend cap:** a member's monthly spend cap blocks pack checkout and auto-refill above the cap. It never blocks actions paid from credits already bought.
