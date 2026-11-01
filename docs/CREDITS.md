# Credits billing (on top of usage metering)

Code: `operator_ai/credits.py` (wallet, ledger, Stripe Checkout adapter), `operator_ai/api_credits.py` (endpoints),
hooks in `usage.py` (check/record), `exec_hub.py` (kind `credits`), `app.py` (402 handler, `X-Credits` header),
`console.payment_webhook` (credit top-up events). Tests: `tests/test_credits.py`.

## Model
- Only **client workspaces** are charged. The platform owner's workspace and legacy workspaces are never charged.
- Each workspace has a **plan** with a monthly credit allowance. The defaults are starter 5,000, growth 20,000 and scale 60,000.
- The allowance refreshes each billing cycle.
  - **No subscription linked:** the cycle is anchored to the day the wallet was created (UTC) and refreshes on the calendar.
  - **Subscription linked:** the cycle follows the Stripe subscription. On first link the cycle aligns to the subscription period
    (this cycle's usage carries over). The allowance is granted **only when `invoice.paid` arrives for a new period**. If the period
    ends with no paid renewal, the leftover allowance expires and nothing new is granted (top-ups still work). Cancel sets status `canceled`.
  - **Tier:** `plan_prices` (owner config) maps a Stripe price id or lookup_key to a plan; `price.metadata.plan` or
    `subscription.metadata.plan` are fallbacks. A tier change applies via `set_plan` (usage carries over).
- Unused allowance **expires** at the cycle end and is written to the ledger as `expire`. Top-up credits **roll over** and never expire.
- Optional (owner switch, OFF by default): `rollover_months: 1` in `POST /api/owner/credits/config`. Unused allowance then rolls into the
  next cycle once (ledger `rollover`); rolled credits are spent first and expire at the end of that next cycle (ledger `expire`).
- Debits come from the allowance first, then from top-ups.
- **Reserve-then-commit (no overdraw):** prepaid actions (renders, browser pages with enforce, exec-hub sends) atomically
  reserve their full cost inside a SQLite `BEGIN IMMEDIATE` transaction (safe across threads and processes). If the balance
  is short the reservation is refused (402). On success the hold is committed to the ledger; on failure it is released and the
  credits come back (allowance part only if still the same cycle). Uncommitted holds expire after 1 hour (crash safety).
  Tokens stay post-paid (cost unknown until the reply) and may dip slightly below zero once; after that everything paid is refused.
- Every metered action costs `cost_usd / per × (1 + margin) / credit_usd` credits, or a flat `credits` rate.
  - Defaults: tokens 0.0003 credits each (0.3 per 1k), browser page 0.3, image/video render 6, send 0.15.
  - LLM calls, tool calls and api_actions are free.
  - **These rates are estimates.** Replace `cost_usd` with real provider invoice figures before launch.
- **Low balance**: below `low_pct` (10%) of the allowance. This fires once per cycle: an audit entry `credits_low`, plus an
  in-app notification to the workspace owner/admins, plus the `X-Credits: low` header on API responses.
- **Out of credits**: a paid action returns **HTTP 402** with this body:
  `{code:"out_of_credits", detail, balance, cost, topup:{action:"POST /api/credits/topup", page:"/credits", button:"Top up credits"}}`.
  - The exec hub reports kind `credits`.
  - AI chat drops to the labelled rules-only fallback.
  - `X-Credits: out` is set.
  - It never fails silently. Free actions keep working.

## Endpoints
| Who | Endpoint | Purpose |
|---|---|---|
| owner/coach of workspace | `GET /api/credits` | balance, plan, cycle, history, orders, payments mode, rates |
| workspace owner | `POST /api/credits/topup {pack}` | create a Stripe Checkout session (or a setup-mode message) |
| workspace owner | `POST /api/credits/orders/{id}/test-complete` | credit a SETUP/TEST order (refused in live mode) |
| platform owner | `GET /api/owner/credits` | all client workspaces' balances |
| platform owner | `GET/POST /api/owner/credits/config` | plans, packs (GBP minor units), rates, margin, credit_usd, low_pct, plan_prices (validated, audited) |
| platform owner | `POST /api/owner/credits/{tid}/plan` / `grant` | change plan (this cycle's usage carries over) / goodwill credits |

## Stripe (no real charges until switched on)
- `setup`: no `OPERATOR_STRIPE_PLATFORM_SECRET_KEY`. The order is recorded and the user sees "payments not connected yet; nothing was charged".
- `test`: an `sk_test_`/`rk_test_` key creates real *test-mode* Checkout sessions. Credits are labelled TEST.
- `live`: an `sk_live_` key **and** `OPERATOR_CREDITS_STRIPE_LIVE=1`. With a live key and no opt-in, the mode is `blocked` and Stripe is never called.
- The webhook uses the existing `/payments/webhook` (Stripe signature verified in real mode). `checkout.session.completed` with
  `metadata.credit_order` is credited **once** in the workspace named in the metadata. The order id, tenant and session id must all match.
  Duplicates are ignored, both by event id and by order status. The Checkout POST uses `Idempotency-Key = order id`.
- Events handled (each deduped per workspace by event id): `checkout.session.completed` (top-up, or subscription checkout with
  `metadata.tenant` → link), `customer.subscription.created/updated/deleted`, `invoice.paid`/`invoice.payment_succeeded`
  (renewal), `charge.refunded` (pack claw-back). An existing subscription/customer link always wins over metadata, so an event
  cannot move a subscription onto another workspace. Non-credits events fall through to the console member handling.
- **Refund claw-back:** `charge.refunded` for a pack's payment intent removes `credits × amount_refunded / amount` top-up credits,
  cumulatively (a partial then full refund removes the rest; duplicates do nothing). The balance can go negative, which pauses
  paid actions until topped up. The order shows `refunded`/`partially_refunded`; ledger kind `refund`.
- Setup steps: add the platform key, add a webhook endpoint for the events above, and set its signing secret as the stripe `webhook_secret`.
  Subscription checkouts must set `metadata.tenant` (on the session and subscription) to the workspace id.

## Known gaps
- Token usage is post-paid, so one long AI reply can take the balance slightly below zero.
- Subscription checkout session creation itself is not built here (the existing billing flow owns it); only the webhook side.
- Disputes (`charge.dispute.*`) are not handled; use an owner negative `grant`.
- Rates are estimates until replaced with real provider invoice figures.
