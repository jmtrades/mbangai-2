# Billing v2: how it works

Billing v2 is the credits, plans and payments layer for MBang AI client workspaces. The owner workspace is never charged. Everything here runs in **Stripe TEST mode** until Junior switches live mode on by hand (see `LAUNCH_CHECKLIST.md`).

## Architecture

| Module | Job |
|---|---|
| `operator_ai/price_book.py` | Versioned price book: action credit rates, plans, packs, add-ons, founding, rollover, Free, auto-refill defaults, revenue share. Owner flags (`flag(name)`) default to off in production. |
| `operator_ai/credit_lots.py` | Lots (allowance, rollover, top-up, welcome, promo, comp, overdraft) and the append-only ledger. `txn()` opens `BEGIN IMMEDIATE`. |
| `operator_ai/credits.py` | Wallet, holds and settlement, checkout, subscriptions, the Customer Portal, Stripe events (`on_stripe_event`), refunds, disputes, dunning entry points. |
| `operator_ai/usage.py`, `media_providers.py`, `creative_jobs.py`, `browser_meter.py`, `voice_agent.py` | Metering: hold before the provider call, settle what actually ran, release on failure. |
| `operator_ai/auto_refill.py` | Opt-in automatic top-up (B7). |
| `operator_ai/billing_state.py` | Plan state machine and dunning timeline (B8). The ops worker calls `tick()`. |
| `operator_ai/billing_ops.py` | Owner refunds, comps, credit codes, admin actions (B9, B13). |
| `operator_ai/abuse.py` | Welcome-credit eligibility and anti-abuse (B10). Identifiers are stored only as HMACs. |
| `operator_ai/billing_notices.py` | Member billing notices: in-app, plus email drafts through the guardrail and approval queue (B11). |
| `operator_ai/billing_metrics.py` | Collected revenue, revenue recognised per credit, margin, platform metrics, alerts, and the partner revenue-share statement (B4, B13). |
| `operator_ai/billing_view.py` | Member Billing view summary, spend cap, CSV export (B12). |
| `scripts/stripe_bootstrap.py` | Creates the TEST catalogue (products, prices, coupons, portal). It refuses any key that isn't `sk_test_` or `rk_test_`. |
| `scripts/migrate_billing_v2.py` | v1 to v2 wallet migration. Dry run by default, with a backup and rollback. |

## Ledger invariants

1. `credit_ledger` is append-only. No code path UPDATEs or DELETEs a row, and a test enforces this.
2. Every row has a deterministic `entry_id`, so a replayed event or retried job can't apply twice.
3. Wallet cache == Σ lot remaining == Σ v2 ledger rows. `credit_lots.verify_ledger()` checks this for a workspace.
4. Spend order: rollover, then this cycle's allowance, then top-up lots (oldest expiry first). Overdraft exists only as an explicit lot (refund after spend).
5. Each row records the price-book version it used.

## Stripe events handled (`credits.on_stripe_event`)

Each event id is claimed once before it is applied. If applying it fails, the claim is released so Stripe's retry can run.

- `checkout.session.completed`: pack paid → top-up lot; subscription checkout → link the workspace.
- `customer.subscription.created/updated/deleted`: tier, status, cancel-at-period-end → state machine. An older event is re-fetched from Stripe.
- `invoice.paid` / `invoice.payment_succeeded`: new cycle, allowance lot, close of the old cycle with rollover → state `active`.
- `invoice.payment_failed`, `invoice.payment_action_required`: `past_due` plus one notice per retry.
- `charge.refunded`: the pack's credits come back off (overdraft if already spent). A subscription invoice refund takes back the same share of the unspent allowance.
- `charge.dispute.created/closed`: freeze paid actions and claw back; won restores the credits, lost keeps the claw-back and records the fee.

Every applied event that moved money is also written to `billing_revenue` (net of tax, refunds and lost disputes) for reporting.

## Plan state machine (`billing_state.py`)

```
active --invoice.payment_failed--> past_due --14 days--> grace --7 days--> downgraded (Free) --30 days--> paused (funnels show a paused page)
   ^                                  |                     |                    |                               |
   +------------- invoice.paid / subscription active again (restores everything) -+-------------------------------+
active --cancel at period end--> canceled_pending --subscription.deleted--> free
subscription unpaid/canceled after failures --> downgraded straight away
90 days after a downgrade: an owner review notice that data retention is due. Nothing is deleted automatically.
```

Every transition writes an audit row and queues a notice draft.

## Owner flags (box-only; `scripts/tenant_admin.py`, never over HTTP)

`billing_v2_enabled`, `auto_refill_enabled`, `founding_enabled`, `welcome_grant_enabled`, `video_4k_enabled`, `stripe_tax_enabled`, `dunning_enabled`, `revshare_reports_enabled`, `billing_mail_preapproved`. All are off by default in production.

## Runbook

- **Rotate the webhook secret:** create a new endpoint secret in the Stripe dashboard (TEST). Set `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET` in Render, or `connections stripe/webhook_secret`, then redeploy. Old deliveries signed with the old secret are rejected (400) and Stripe retries them.
- **Replay events:** in the Stripe dashboard, resend the event (or use `stripe events resend evt_...` with a TEST key). Replays are safe: the event id is claimed once and every ledger row has a deterministic entry id.
- **Comp credits:** `POST /api/owner/billing/{tid}/comp {credits, reason}`. A reason is required, and comps are capped per admin per month.
- **Refund a pack:** `POST /api/owner/billing/{tid}/refund {order, reason, override}`. Policy: an unused pack within 14 days is refunded in full. Anything else needs `override` and a reason. Runs in TEST mode only; refund live payments in the dashboard.
- **Disputes:** opening one freezes paid actions automatically. Respond in the Stripe dashboard. `charge.dispute.closed` unfreezes the workspace (won restores the credits). If needed, `POST /api/owner/billing/{tid}/action {action: "unfreeze", reason}`.
- **More time for a late payer:** `POST /api/owner/billing/{tid}/action {action: "extend_grace", days, reason}`.
- **Welcome credits held for review:** check the queue item, then `POST /api/owner/billing/{tid}/action {action: "welcome_override", reason}`.
- **Revenue-share statement:** `GET /api/owner/billing/revshare?period=YYYY-MM` (`&format=csv`). It is a statement only, with `owner_approval_required=true` and `executed=false`.
