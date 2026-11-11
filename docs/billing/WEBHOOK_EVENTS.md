# Stripe webhook events (credits billing)

**Endpoint:** `https://mbangai.com/api/billing/stripe/webhook`. Set it up in TEST first. Its signing secret goes in Render as `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET`.

Subscribe the endpoint to exactly these 17 events. This list is read from `operator_ai/credits.py` `_route()` and `on_stripe_event()`.

| Event | What the app does | Workspace found by |
|---|---|---|
| `checkout.session.completed` | Credit pack paid: adds the top-up credits exactly once and resumes paused jobs and builds. Subscription checkout: links the subscription and customer to the workspace | `metadata.tenant` on the session |
| `customer.subscription.created` | Sets the plan and allowance, and resumes paused work | an existing subscription/customer link, else `metadata.tenant` |
| `customer.subscription.updated` | Upgrade: pro-rata allowance now, and paused work resumes. Downgrade: waits for the next cycle. Old or out-of-order events are re-fetched from Stripe | same |
| `customer.subscription.deleted` | Marks the subscription `canceled` and updates the billing state (`apply_subscription`) | same |
| `invoice.paid` | New cycle: refreshes the allowance (with rollover) and resumes paused work | link, or the subscription's `metadata.tenant` |
| `invoice.payment_succeeded` | Same as `invoice.paid` (whichever arrives first wins; the other is a no-op) | same |
| `invoice.payment_failed` | Dunning: the workspace goes `past_due` (credits stay usable, no new allowance), with one notice per Stripe retry | same |
| `invoice.payment_action_required` | Same as above, flagged `action_required` (the member must complete 3-D Secure) | same |
| `charge.refunded` | Pack refund: takes back the refunded share of credits (an overdraft if already spent). Subscription refund: takes back the allowance share | `pi:` link (pack) or `cus:` link (invoice) |
| `charge.dispute.created` | Freezes paid actions and takes back the disputed credits. A dispute is never treated as a pause for credits | `pi:` link |
| `charge.dispute.closed` | Won: restores the credits and unfreezes. Lost: keeps the clawback and records the fee | `pi:` link |
| `payment_intent.succeeded` | Automatic top-up charge: logged (credits arrive through the refill run) | `metadata.tenant` with `metadata.auto_refill` |
| `payment_intent.payment_failed` | Automatic top-up failed: logged | same |
| `customer.updated` | Logged, for the tax/billing address audit trail | `cus:` link |
| `customer.tax_id.created`, `customer.tax_id.updated`, `customer.tax_id.deleted` | Logged | `cus:` link |

Before 11 Nov 2026 the code matched only `tax_id.*`, a name Stripe doesn't send, so tax-ID changes were dropped. It now matches `customer.tax_id.*`. Test: `test_customer_tax_id_events_are_routed`.

## Guarantees (with the tests that prove them)
- **Each event applies once.** The event id is recorded first (`credit_events`), so a repeat returns `duplicate`. Tests: `tests/test_webhook_replay.py` (once, five times and shuffled give the same state) and `tests/test_stripe_flows.py::test_pack_paid_event_applies_once_even_replayed_concurrently`.
- **An event only touches the workspace it belongs to.** An existing link wins over metadata, so an event can't move a subscription to another workspace. Test: `tests/test_credits.py::test_stripe_test_mode_checkout_and_webhook_credited_once_in_payer_only`.
- **Refunds and disputes:** `tests/test_refunds_disputes.py` (partial then full refund, refund after spend, disputes won and lost, subscription refunds) and `tests/test_edge_cases.py::test_refunds_partial_keeps_access_full_revokes_duplicates_ignored`.
- **A failed handler un-records the event**, so Stripe's retry runs it again. Unknown event types return `None` and fall through to the console's own handler.
- **The signature is checked on the raw body.** Test: `tests/test_stripe_flows.py::test_webhook_route_verifies_the_raw_body`.
- **Upgrades and renewals resume paused work immediately** (Phase 2). Test: `tests/test_phase2_pause_resume.py::test_upgrade_event_resumes_paused_work`.
