# MBang AI: flip-to-production checklist (P9, PREPARED, NOT EXECUTED)

> Superseded for launch by `docs/launch/PRODUCTION_FLIP.md` (11 Nov 2026), which adds legal, billing v2 and readiness steps. The provider tables below still apply.

Status: **waiting for Junior's written go-ahead.** Nothing below has been changed. Env var NAMES only; values live in Render
env vars (service mbang-ai), never in the repo. Each name and default below was checked against the code on `windows-local-setup`.

Rule for every step: change ONE group, redeploy, run that step's smoke test, and roll back that group alone if it fails.

## 0. Before starting (no changes)
- [ ] `/health` returns `ok: true` and its `sha` is the deployed commit; `persist` marker present (the /data disk is mounted).
- [ ] Owner System panel self-check: every required name present (names only, `env_selfcheck.py`).
- [ ] Take a backup of `/data` and note the backup file name (this is the rollback point for every step below).
- [ ] `OPEN_ERRORS.md` has no open item owned by Claude.
- [ ] Known and accepted: the Docker image has never been built, and Shape A has never run on a real host (`docs/RELEASE_RUNBOOK.md` section 0). This flip is for the Render service only.
- [ ] `OPERATOR_SECRET_KEY` is set (Google sign-in is off without it); `OPERATOR_DRAFT_PREVIEW_OPEN` and `OPERATOR_LLM_STUB` are not set (`/ready` is 503 in production while either is on).

## 1. Production mode (refuses all demo / seed / simulate routes)
| Name | Now (default) | Production | Read in |
|---|---|---|---|
| `OPERATOR_ENV` | unset (dev) | `production` | `live_ops.production()` |
| `OPERATOR_DEMO_MODE` | `1` (role switcher on) | `0` | `auth.DEMO_MODE` |

Smoke: `POST /api/auth/demo` and `POST /api/demo/reset` answer **403**; `/api/me` reports `demo_mode: false`; owner sign-in still works; member sign-in with a real invite works.
Rollback: unset `OPERATOR_ENV`, set `OPERATOR_DEMO_MODE=1`, redeploy. (Production mode never deletes data; it only refuses routes.)

## 2. AI spend (the LLM is fail-closed until this exists)
| Name | Production |
|---|---|
| `OPERATOR_AI_LEDGER_ACTIVATION` | path to the human-written activation record (approver, candidate commit, model, caps) |
| `OPERATOR_DISABLE_LLM` / `OPERATOR_LLM_CACHE_ONLY` | unset |

Smoke: owner chat answers one question; ledger shows one reservation + commit; spend panel shows the cap; a member chat is capped per member.
Rollback: set `OPERATOR_DISABLE_LLM=1` (rules-only answers), redeploy.

## 3. Payments: sandbox -> live (one provider at a time; each switches hosts AND keys together)
| Provider | Switch name | Default | Live value | Keys that must be the live pair first |
|---|---|---|---|---|
| Stripe (platform) | key prefix + `OPERATOR_CREDITS_STRIPE_LIVE` | `sk_test_` / unset -> credits "test" | `sk_live_` key AND `OPERATOR_CREDITS_STRIPE_LIVE=1` | `OPERATOR_STRIPE_PLATFORM_SECRET_KEY`, `OPERATOR_STRIPE_CONNECT_CLIENT_ID` (live `ca_`) |
| Square | `OPERATOR_SQUARE_MODE` | `sandbox` | `live` | `OPERATOR_SQUARE_PROD_APP_ID`, `OPERATOR_SQUARE_PROD_SECRET` |
| PayPal | `OPERATOR_PAYPAL_MODE` | `sandbox` | `live` | live client id/secret (live hosts refuse sandbox keys) |
| QuickBooks | `OPERATOR_QUICKBOOKS_MODE` | `sandbox` | `live` | production app keys from the Intuit app |

Smoke per provider: connect card shows "live"; a $1 test product checkout with Junior's own card, then refund it; webhook arrives and is verified; no member is created twice.
Rollback: set the switch back to `sandbox` (or unset `OPERATOR_CREDITS_STRIPE_LIVE`), redeploy; refund anything taken.

## 4. Other connector sandbox -> production switches
| Connector | Switch | Default | Production |
|---|---|---|---|
| TikTok Content Posting | `OPERATOR_TIKTOK_CONTENT_MODE` | `sandbox` (uses `OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY/_SECRET`) | `production` (uses `OPERATOR_TIKTOK_CONTENT_CLIENT_KEY/_SECRET`; needs TikTok app review) |
| Salesforce | `OPERATOR_SALESFORCE_MODE` | unset = login.salesforce.com | leave unset (only `sandbox` changes the host) |
| Whop | `OPERATOR_WHOP_MODE` | unset = live API | leave unset (only `sandbox` changes the host) |

Smoke: connect, run the card's test (read-only), disconnect, reconnect. Rollback: set the switch back.

## 5. Ads and calendar writes (owner database settings, not env; off by default)
- `live_meta_enabled`, `live_calendar_enabled` settings (owner System panel), Meta allowlist, spend-guard freeze.
- Smoke: `/ready` shows `ads_adapter`, `meta_read_only`, `ad_writes_frozen` as intended; a proposed ad change lands as an approval card and does NOT run until approved.
- Rollback: turn the setting off; `spend_guard` freeze stops all ad writes at once.

## 6. Optional generators (safe either way)
- `OPERATOR_FUNNEL_ENGINE=1` turns on the competitor-modelled funnel engine (falls back to the classic builder on any error).
- `OPERATOR_HIGGSFIELD_ENABLED` (`0` forces off; on when keys present) + `OPERATOR_HIGGSFIELD_MEMBER_CAP_USD`, `OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD`, `OPERATOR_HIGGSFIELD_WEBHOOK_SECRET`.
- Keep `OPERATOR_ADLIB_WEB_SCRAPE=0` (hard rule) and `OPERATOR_SITE_AI_FOOTER` as Junior prefers.

## 7. After the last step
- [ ] `/health` sha matches; `/ready` green; owner + member + logged-out crawl of the main pages has no 5xx.
- [ ] Isolation suite re-run on the deployed SHA (`tests/test_buyer_isolation.py`, `tests/funnel_engine/test_fe_sites.py`, `tests/test_higgsfield_layer.py`).
- [ ] First real member invited from the waitlist in a small batch, watched for an hour before the next batch.

## Env diff for this pass (names only)
No production flag was changed by the master-prompt work. Repo diff of defaults: `OPERATOR_FUNNEL_ENGINE` (new, default off) and
`OPERATOR_HIGGSFIELD_*` (new, off without keys) were added; no existing default changed.
