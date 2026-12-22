# Commas checkout and fulfilment

MBang uses the [Commas hosted checkout API](https://commasdocs.com/#create-checkout). New platform purchases follow `OPERATOR_BILLING_PROVIDER`. Existing subscriptions stay with their original merchant. A provider change does not cancel, migrate or duplicate them. Keep existing webhook handlers and signing secrets active during the transition. Client-owned payment accounts remain independent.

## Merchant setup

Use an isolated test deployment and the provider's sandbox before changing the production provider. Keep API keys and webhook secrets in the deployment's secret store. Never put their values in Git, chat or screenshots.

| Setting | Meaning |
| --- | --- |
| `OPERATOR_PUBLIC_URL` | Exact HTTPS origin of this installation. Production uses `https://mbangai.com`. |
| `OPERATOR_COMMAS_MODE` | `sandbox` on an isolated installation or `production` with the live account. Use separate data stores. |
| `OPERATOR_COMMAS_API_KEY` or `COMMAS_API_KEY` | Merchant key for that environment. The prefixed name wins. |
| `OPERATOR_COMMAS_WEBHOOK_SECRET` or `COMMAS_WEBHOOK_SECRET` | Signing secret issued for this webhook subscription. Distinct from the API key. |
| `OPERATOR_COMMAS_ADDONS` | Optional JSON object of approved one-time prices. Each entry has a short lowercase SKU, `kind` of `credits` or `video`, positive integer `units` and USD `amount_cents`. Configure one video entry. Unconfigured products stay off sale. |
| `OPERATOR_BILLING_PROVIDER` | Set explicitly to `commas` on the test installation. Select on the live service only after verifying the merchant, checkout, callbacks and recovery. Leaving the variable unset retains Whop. |
| `CHECKOUT_PAUSED` | Set to `1` to suspend new checkouts. Keep processing confirmations of existing orders. |

Membership prices come from the MBang price book. Monthly is USD 297 every 30 days and annual is USD 2,497 every 365 days. Both include the existing monthly credit allowance. An example of the add-on format using illustrative sandbox prices follows. Confirm actual quantities and prices before offering any add-on.

```json
{"creative_pack":{"kind":"credits","units":5000,"amount_cents":2900},"extra_video":{"kind":"video","units":1,"amount_cents":4900}}
```

## Free trial on the monthly membership

`OPERATOR_COMMAS_TRIAL_DAYS` (off unless set to 1 to 30) adds `subscription.free_trial_days` to each new **monthly** checkout session. Commas documents the field under [Create a Session](https://commasdocs.com/#create-checkout). Yearly, credit and video checkouts never change. With the setting off the request body is identical to the paid checkout.

| Step | Commas event | What MBang does |
| --- | --- | --- |
| Trial starts, nothing charged | `subscription.created` with `subscription.is_free_trial: true` (`payment_id` may be null) | The workspace goes onto the membership plan, marked as a trial that ends after the trial days, with `OPERATOR_COMMAS_TRIAL_CREDITS` (3,000) as its allowance. |
| First charge | `subscription.renewed` (and `payment.succeeded`) for the exact membership price | The trial mark ends and the normal allowance is granted through the usual paid path. The amount, currency and status checks are unchanged. |
| Charge fails | `subscription.past_due` | The workspace returns to Free at once. A later successful charge restores it through the paid path. |
| Canceled or completed before a payment | `subscription.canceled`, `subscription.completed` | The workspace returns to Free at once. Data is kept. |
| No event arrives | none | Access ends six hours after the last trial day. For two days after it the recovery loop asks the Commas ledger for the first charge. |

Rules the code enforces:

- One trial per workspace, and none for a workspace that has paid for a membership before. Such a workspace gets the normal paid checkout.
- One trial per Commas buyer. Commas events and the documented API responses carry the buyer's ID and email but no card fingerprint, so the check uses those. A second trial by the same buyer on another workspace is refused when its event arrives: no access is granted, the new subscription is canceled through the API before any charge, and the order check tells the buyer to join from the membership page. A failed cancel is written to the audit log as `commas_trial_refused` with "cancel needs review".
- A payment event on a trial order that arrives more than a day before the trial's last day stays in review. The provider ledger settles a genuine early charge.
- A lost trial event is recovered from the session's subscription list: exactly one `active` subscription, created for this checkout, with `next_renewal_date` on the trial's last day, and no transactions yet.

Before turning the setting on in production, run one sandbox trial checkout and confirm these three points, which the Commas documentation does not state: the hosted page requires a card for a trial, the `subscription.created` trial event arrives with `is_free_trial: true`, and the session's subscription shows `subscription_status: "active"` with `next_renewal_date` on the trial's last day.

## Delivery

Register **one active** [webhook subscription](https://commasdocs.com/#wh-create) at the public origin plus `/api/webhooks/commas`. Select all events below. The production URL is `https://mbangai.com/api/webhooks/commas`. The endpoint must be deployed before sending a test event.

- `payment.succeeded`
- `subscription.created`, `subscription.renewed`, `subscription.recovered`, `subscription.past_due`, `subscription.canceled`, `subscription.completed`
- `refund.created`, `dispute.created`, `dispute.updated`

The backend checks the subscription list before creating each new hosted session. A registration check alone cannot prove the signing secret is correct. Commas signs the raw body with HMAC-SHA256 in `x-webhook-signature`. Validate an actual signed sandbox transaction, including the redirect and subsequent account access.

### One-time registration for mbangai.com

For an installation without a webhook or signing secret, set `OPERATOR_COMMAS_SETUP_SHA` to the exact approved production commit before its deployment. The leader waits for the public health endpoint to serve that revision. It checks for existing subscriptions, creates at most one, checks the ID and events against the merchant API, and requests a signed synthetic payment. This setup leaves the checkout provider unchanged.

Check the `commas-setup` state in the deployment log and then clear the setting. `signed_test_verified` confirms that MBang authenticated the delivery and ignored the test payload. `test_http_ok` confirms a successful response without verifying the exact acknowledgement. Neither tests a purchase. If an existing subscription is found, reconcile it in Commas and configure its signing secret manually. No subscription is deleted or replaced.

The production signer is encrypted with AES-GCM in `secrets/commas-production.bin` under the platform data directory. State backups include the encrypted file. Escrow the platform `vault.key` separately and restore both together. A manually configured webhook secret takes priority. After an interrupted creation, check Commas before clearing any `.pending` marker on disk. A lost response may mean that a subscription was created but its secret was never stored. In that case recover or rotate its signing secret through Commas before attempting any further setup.

## Verification

Run `python -m scripts.provider_preflight` on the target deployment to check configuration without calling a provider. Run `python -m scripts.provider_preflight --verify --workspace QA_TENANT_ID` for the authorized QA workspace. Omit the workspace argument for the platform account. The second command performs normal provider reads, can refresh OAuth tokens, and saves the connection test results. It reports states only. Missing connections cause a nonzero exit. The Higgsfield check queries the [usage API](https://docs.higgsfield.ai/docs/enterprise/usage-and-billing), which may require separate permissions. A successful read does not verify model access or available funds.

1. Sign up in the isolated workspace. Verify both monthly and annual prices from pricing, membership, billing and credits. Complete each purchase in a separate sandbox workspace. A browser redirect alone must leave the workspace locked.
2. Confirm that the signed event grants one membership. Replay the event and confirm no extra allowance. Test an expired cycle, renewal, cancellation with time remaining and a second account with a different login.
3. Complete credit and video add-ons. Verify the balance once, refresh and redeliver. Confirm that no new Stripe, Whop or automatic card charges are offered in Commas mode.
4. Test a missing callback. Follow the order verification link in Membership or Credits. The app checks only the signed-in workspace's server-recorded session. It compares charges against the price and item and uses the subscription end date to recover membership.
5. For GoHighLevel, verify the selected sandbox location, read a fixture contact and confirm that writes require the normal approval flow. For Higgsfield, separately approve a costed test generation and confirm job completion, successful download, local playback and exactly one credit settlement.

## Recovery and limits

Commas documents [at-most-once delivery](https://commasdocs.com/#webhook-security). Do not wait for a lost event to be retried. Use the in-app order check. Inspect the preflight counts for unapplied payments and flagged events. The main database stores Commas order references and an event journal. Compare flagged orders to the merchant dashboard privately. A signed `refund.created` or `dispute.created` that names the checkout item and matches a paid order revokes the access that payment granted: membership ends, unused credits from that pack are taken back, and unused Studio Video grants from that purchase are removed. Partial refunds, pending refunds, and `dispute.updated` stay in review. The application does not automatically refund money or claw back unrelated balances. Renewal notices lacking proof of payment also require verification. Avoid retrying a purchase when the provider shows it succeeded.

To stop new sales, pause checkout. Restore the previous provider selection only after checking outstanding orders, and keep the Commas webhook settings available for prior buyers. Do not change the production database to sandbox mode.
