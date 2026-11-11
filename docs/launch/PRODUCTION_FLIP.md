# MBang AI production flip: PREPARED, NOT EXECUTED

Status: **waiting for Junior's written go-ahead for each GATED step.** The build agent performed none of these steps.

- This file supersedes `docs/PRODUCTION_FLIP_CHECKLIST.md`. That file's provider tables still apply and are referenced below.
- Only env var **names** appear here. Values live in Render (service `mbang-ai`).
- The deploy branch is the one Render watches (currently `windows-local-setup`).

**Rule for every step:**
1. Take a backup first: `scripts/backup.sh`, or `python scripts/state_backup.py backup --data /data --out <dir>`.
2. Change one group.
3. Redeploy.
4. Run that step's smoke test.
5. If the smoke test fails, roll back that group alone.

Run the dry-run check before and after: `python scripts/prod_readiness.py` (or `GET /api/owner/launch/readiness` as owner). It changes nothing.

## 0. Inputs Junior must supply first (not gated, but production is blocked until they exist)
| What | How |
|---|---|
| Legal entity name | Render env `OPERATOR_LEGAL_ENTITY` |
| Registered or trading address | Render env `OPERATOR_LEGAL_ADDRESS` |
| Public URL | Render env `OPERATOR_PUBLIC_URL` = `https://mbangai.com` |
| Support email | Render env `OPERATOR_SUPPORT_EMAIL` (the support address) |
| Company / VAT number, if any | `OPERATOR_LEGAL_COMPANY_NO`, `OPERATOR_LEGAL_VAT_NO` |
| Solicitor review | `scripts/tenant_admin.py signoff legal_reviewed_at "<note>" --juniors-yes "..."` |
| Accountant VAT and breakage sign-off | `scripts/tenant_admin.py signoff accountant_vat_signoff_at "<note>" --juniors-yes "..."` |
| Stripe account verified (dashboard) | `scripts/tenant_admin.py signoff stripe_account_verified_at "<note>" --juniors-yes "..."` |
| Stripe Tax registrations | `scripts/tenant_admin.py signoff stripe_tax_confirmed_at "<note>" --juniors-yes "..."` |
| Decision: "Page drafted with AI" on live member pages | env `OPERATOR_SITE_AI_FOOTER` (`0` = off, the current default; `1` = on), or per workspace setting `site_ai_footer` |

Smoke: `/terms`, `/privacy`, `/refunds`, `/acceptable-use` and `/cookies` show no placeholder and no DRAFT banner. Readiness shows those items as pass.

## 1. Billing v2 in TEST (not gated: Stripe stays in test mode)
Follow `docs/billing/LAUNCH_CHECKLIST.md` steps 2–7:
1. Set the `sk_test_` key, then run `scripts/stripe_bootstrap.py --apply`.
2. Register the TEST webhook with `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET`.
3. Turn on Smart Retries and Radar.
4. Set the flags:
   ```
   python scripts/tenant_admin.py billing-flag billing_v2_enabled on --juniors-yes "..."
   ```
   Then, as wanted, the same command for `auto_refill_enabled`, `stripe_tax_enabled`, `founding_enabled`, `welcome_grant_enabled`, `dunning_enabled` and `revshare_reports_enabled`.
5. Run `python scripts/migrate_billing_v2.py` as a dry run, then with `--apply`.

Smoke: a TEST purchase with card 4242 adds credits once, and `verify_ledger()` passes for every tenant.
Rollback: `billing-flag billing_v2_enabled off` (the v1 path is unchanged), or `migrate_billing_v2.py --rollback <dir>`.

## 2. GATED: production mode
| Name | Now | Target |
|---|---|---|
| `OPERATOR_ENV` | unset (development) | `production` |
| `OPERATOR_DEMO_MODE` | `1` | `0` |

What production mode changes, all read from `live_ops.production()`:
- **Refused routes:** demo, seed and simulate routes (`live_ops._DEV_RX`).
- **Sample data:** none is shown (`no_fakes`).
- **Billing default:** `billing_v2_enabled` defaults off unless set in step 1.
- **Indexing:** `/robots.txt` switches from `Disallow: /` to the public allow-list with the sitemap. The home page drops `noindex`.

Smoke:
- `POST /api/auth/demo` gives 403.
- `/robots.txt` shows `Allow: /terms` and a `Sitemap:` line.
- `/` has `index,follow`.
- Owner and member sign-in work.

Rollback: unset `OPERATOR_ENV`, set `OPERATOR_DEMO_MODE=1`, and redeploy. This never deletes data.

## 3. GATED: AI budget for real spend
- **Today:** the ledger is HELD on the live disk, so LLM features are off.
- **To activate:** a human writes the activation record (`OPERATOR_AI_LEDGER_ACTIVATION`). See `docs/BUDGET_RECONCILIATION.md` and `ai_ledger.activation()`.
- **Caps stay where they are:** `ai_ledger.TOTAL_CAP_USD` 40, `SMOKE_CAP_USD` 15, `global_cap`, and `usage.DEFAULT_CLIENT_LIMITS`. Raising any of them is a separate GATED decision.
- **Proposed starting values (projection):**
  - platform daily cap: $25;
  - alerts at 50%, 80% and 100%;
  - per-member caps from plan features.
  - Size these from the load test before the first wave.

Smoke: one owner chat answer, and the ledger shows one reservation plus one commit. Rollback: `OPERATOR_DISABLE_LLM=1`.

## 4. GATED: Stripe live
1. Run the live catalogue bootstrap yourself. The script refuses live keys by design, so this is a deliberate manual step.
2. Set the live `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` and the live webhook secret.
3. Set the live Connect id `OPERATOR_STRIPE_CONNECT_CLIENT_ID`.
4. Only after sections 0 and 1 are green, set `OPERATOR_CREDITS_STRIPE_LIVE=1`.

Smoke: a small pack bought with Junior's own card, then refunded. The webhook is verified, and credits are added once.
Rollback: unset `OPERATOR_CREDITS_STRIPE_LIVE` (then `credits.stripe_mode()` blocks live keys) and redeploy.

## 5. GATED: connector sandbox → live switches
Square `OPERATOR_SQUARE_MODE`, PayPal `OPERATOR_PAYPAL_MODE`, QuickBooks `OPERATOR_QUICKBOOKS_MODE` and TikTok `OPERATOR_TIKTOK_CONTENT_MODE`. Do them one at a time, as in `docs/PRODUCTION_FLIP_CHECKLIST.md` sections 3 and 4.

## 6. GATED: first sends
- Billing mail pre-approval (`billing_mail_preapproved`) stays off unless Junior chooses to turn it on.
- Invites go to the waitlist in waves (see `RUNBOOK.md`).
- Every send still goes through the approval queue.

## Env diff from this launch pass (names only)
- **New, all optional:**
  - `OPERATOR_LEGAL_VAT_NO`;
  - `OPERATOR_SENTRY_DSN` (read by the readiness check);
  - `OPERATOR_SITE_AI_FOOTER` (already listed, default `0`; it now also controls VSL pages);
  - box settings `site_ai_footer`, `legal_reviewed_at`, `legal_reviewer_note`, `accountant_vat_signoff_at`, `stripe_tax_confirmed_at` and `stripe_account_verified_at`.
- **Unchanged:** `OPERATOR_ENV`, `OPERATOR_CREDITS_STRIPE_LIVE` and every sandbox → live switch. `scripts/prod_readiness.py` prints them under "Gated names".
