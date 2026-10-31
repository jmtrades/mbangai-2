# Credits billing (on top of usage metering)

Code: `operator_ai/credits.py` (wallet, ledger, Stripe Checkout adapter), `operator_ai/api_credits.py` (endpoints),
hooks in `usage.py` (check/record), `exec_hub.py` (kind `credits`), `app.py` (402 handler, `X-Credits` header),
`console.payment_webhook` (credit top-up events). Tests: `tests/test_credits.py`.

## Model
- Only **client workspaces** are charged. The platform owner's workspace and legacy workspaces are never charged.
- Each workspace has a **plan** with a monthly credit allowance. The defaults are starter 5,000, growth 20,000 and scale 60,000.
- The allowance refreshes each billing cycle. The cycle is anchored to the day the wallet was created, in UTC.
- Unused allowance **expires** at the cycle end and is written to the ledger as `expire`. Top-up credits **roll over**.
- Debits come from the allowance first, then from top-ups.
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
| platform owner | `GET/POST /api/owner/credits/config` | plans, packs (GBP minor units), rates, margin, credit_usd, low_pct (validated, audited) |
| platform owner | `POST /api/owner/credits/{tid}/plan` / `grant` | change plan (this cycle's usage carries over) / goodwill credits |

## Stripe (no real charges until switched on)
- `setup`: no `OPERATOR_STRIPE_PLATFORM_SECRET_KEY`. The order is recorded and the user sees "payments not connected yet; nothing was charged".
- `test`: an `sk_test_`/`rk_test_` key creates real *test-mode* Checkout sessions. Credits are labelled TEST.
- `live`: an `sk_live_` key **and** `OPERATOR_CREDITS_STRIPE_LIVE=1`. With a live key and no opt-in, the mode is `blocked` and Stripe is never called.
- The webhook uses the existing `/payments/webhook` (Stripe signature verified in real mode). `checkout.session.completed` with
  `metadata.credit_order` is credited **once** in the workspace named in the metadata. The order id, tenant and session id must all match.
  Duplicates are ignored, both by event id and by order status. The Checkout POST uses `Idempotency-Key = order id`.
- Setup steps: add the platform key, add a webhook endpoint for `checkout.session.completed`, and set its signing secret as the stripe `webhook_secret`.

## Known gaps
- No credits UI page or banner yet. The API, 402 body and header are ready for the frontend.
- Refunds of credit packs are not handled. A `charge.refunded` for a pack does not claw back credits yet; this is a manual owner `grant` with a negative amount.
- Billing-cycle anchoring is not tied to the Stripe subscription renewal date. Plan changes are owner-set, not synced from subscription tier.
- Concurrency: debits are per-tenant SQLite transactions. Two parallel expensive actions can overdraw by at most one action.
