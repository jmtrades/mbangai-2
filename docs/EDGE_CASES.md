# Enterprise edge-case matrix (GOAL K)

How MBang AI behaves when things go wrong. Status key:

- **Handled (test)**: the behaviour is implemented, and the named test proves it.
- **Handled**: the behaviour is implemented and was confirmed by reading the code, but no test covers it yet.
- **New (W6)**: implemented on branch `w6-enterprise` in this pass, with tests in `tests/test_edge_cases.py`.
- **Gap**: not handled yet. Each gap gives an effort estimate.
- **Unverified**: the behaviour is assumed but hasn't been checked. Treat it as a gap until it is.

The same machinery sits under every area. Every outgoing action goes through the exec hub (`operator_ai/exec_hub.py`) or the Meta ads gate (`operator_ai/meta_ads.py`), and nothing is sent without an owner's approval or a standing rule with a daily cap. So most cases are handled once, in the hub, and every area inherits that handling.

## 1. Cross-cutting behaviour (applies to every area)

| Case | Expected behaviour | Status |
|---|---|---|
| **Client removed mid-project** | The owner calls `POST /api/owner/workspaces/{id}/suspend`. That does four things:<br>• cancels every pending approval (exec hub and Meta), together with its queue card;<br>• signs out every session in that workspace;<br>• suspends the workspace, so its scheduler ticks stop and `tenancy.use` refuses it;<br>• makes any action that was already approved and running fail closed with *"workspace was suspended … nothing was sent"*.<br>The data is kept. `…/resume` brings the workspace back, but cancelled approvals stay cancelled and have to be proposed again. The endpoints are owner-only, and clients get 403. | **New (W6)**: `test_client_workspace_suspended_mid_project`, `test_meta_ads_expiry_and_suspend_cancel` |
| Client data deleted (hard delete or export) | There is no hard-delete or GDPR-export endpoint. Suspend is reversible, and the files stay under `tenants/<id>/`. | **Gap**: about 1 day, covering export zip, delete-after-30-days and audit. |
| **Account disconnected after proposal** | `_run` checks the connection and mode again just before running. If the account was disconnected or Live was switched off, it fails with kind `gate`, and nothing is sent. Meta does the same check (`Live Meta was switched off…`). | Handled (test): `test_exec_*` "switched off after proposal" cases, and `test_meta_run_ads` |
| Account disconnected at the provider (token revoked outside the app) | The provider returns 401/403, which maps to kind `auth` with the fix "reconnect". This error is not retried. | Handled (exec hub `Http`). Real-provider behaviour is **Unverified**: it has only been tested against fakes. |
| Disconnect inside the app | Meta: the token is revoked at Graph (`DELETE me/permissions`) and the result is audited. Google: the grant is revoked only when no other Google area still uses it. Secrets are wiped. | Handled (test): `test_connect_security`, `test_api_meta` |
| **Approval denied** | The action becomes `rejected` and its queue card follows. Nothing runs. | Handled (test): `test_exec_*` |
| **Approval expired** | Exec hub actions expire after 7 days and Meta actions after 48 hours. Expiry used to happen only when someone opened the action, which left the approval-queue card **pending forever**. Now both the action and its queue card become `expired`, either when the action is read or on the scheduler tick (`exec_hub.TICKS`, which also runs `meta_ads.expire_stale`). Tapping Approve on an expired item does nothing. | **New (W6)**: `test_expired_approval_closes_action_and_queue_card`, `test_meta_ads_expiry_and_suspend_cancel` |
| **Duplicate requests** (double tap, retried POST) | Within 15 minutes, `propose` returns the existing action for the same area, operation and parameters (an idempotency hash). `decide` takes a lock and does nothing unless the action is still awaiting, so a double approve runs once. | Handled (test): `test_exec_polish` and others |
| **Duplicate provider write after a timeout** | Before this change, `Http` retried every request after a timeout, so a POST that reached the provider but timed out on the response could **send an email twice or charge twice**. Now:<br>• writes (anything other than GET) are retried only when the request provably never left (DNS failure, connection refused, connect timeout);<br>• otherwise the error has kind `unknown` and says *"check before trying again"*;<br>• Stripe POSTs carry `Idempotency-Key: <action>-<n>`.<br>Reads are still retried. | **New (W6)**: `test_write_not_retried_after_read_timeout_reads_are`, `test_stripe_writes_carry_idempotency_key` |
| **Rate limits (provider)** | HTTP 429 and 5xx get backoff and retry for reads. Writes are retried only on a 429, because a 429 means the provider refused the request, so it is safe. Once retries run out, the error has kind `rate_limit` or `provider` and is retryable. | Handled. Note: retrying a write on a **5xx** is still possible, and some providers process a request and then return a 5xx. For Stripe that is safe thanks to the idempotency key; for other providers it is **Unverified**. Fix: about 0.5 day, treating a 5xx on a write as `unknown` too. |
| Rate limits (our API) | Signup, login and join are rate-limited per IP and user (`buyer._RL`). Per-tenant usage limits return 429 (`usage.py`, set by the owner). LLM 429/402 errors fall back to deterministic output with a cool-down. | Handled (test): `test_usage_metering`, `test_buyer_*` |
| Rate-limiter state across restarts and processes | `_RL` is held in memory, so it resets on restart and is not shared between workers. | **Gap** for a multi-process deployment: about 0.5 day, moving it to SQLite or Redis. |
| **Missing data** | Each area validates its inputs before proposing (`problems(spec)` for Meta, and a check on required fields for each area operation). A problem returns a plain-English error that names the field, and nothing is queued. Reports and analysis with no data show an empty state instead of invented numbers. | Handled for exec and Meta. Analysis and reporting empty states are **Unverified** in every screen. |
| **Partial failures** | Multi-step actions (for example a Meta launch: campaign → ad set → creative → ad) record step-by-step progress. If a step fails, the action becomes `failed`, the error names the failed step, and the steps already done are listed. The spec says created objects are left **paused**, so no spend runs. | Handled (Meta: `test_meta_run_ads`). There is no automatic rollback of the objects that were created. **Gap**: about 1 day, adding "clean up partial" as a separate approved action. |
| **Timezone** | Schedules run on Europe/London (`agent_schedules.TZ`). Bookings use the owner's `calendar_timezone` and show the timezone in every invite. Usage days are counted in UTC. Standing-rule daily caps (`_spent_today`) use a rolling 24 hours, **not** the calendar day. | Handled but **mixed**. Documented here. **Gap**: about 0.5 day, adding a per-tenant timezone and making caps and usage days follow it. |
| **Refunds** | A Stripe `charge.refunded` event previously revoked a member's access **even for a partial refund**. Now a partial refund (`refunded=false`) keeps access and is audited with the amount, and only a full refund or a cancelled subscription revokes access. The webhook used to look for the customer email only in checkout fields, but charge events carry it in `billing_details.email` / `receipt_email`. Both are now read. | **New (W6)**: `test_refunds_partial_keeps_access_full_revokes_duplicates_ignored` |
| Refund or cancellation when the event has only a customer ID | `customer.subscription.deleted` events carry `customer`, not an email. The webhook then answers "no customer email", so the event is not applied. | **Gap**: about 0.5 day, looking up the customer through the Stripe connection or storing `customer_id` on checkout. |
| **Duplicate webhooks** | Stripe: deduplicated on `payment_events.event_id`. Meta lead webhooks: deduplicated on `chain_inbox.dedupe_key`. | Handled (test): Stripe in `test_edge_cases`, Meta in `test_chain_e2e` |
| Tenant isolation under every case | Every case above runs inside `tenancy.use(t)`. Cross-tenant reads and writes are blocked. | Handled (test): `test_tenant_isolation_matrix`, `test_buyer_isolation` |

## 2. Per-area matrix

Legend: ✅ handled (test), ☑ handled (code read), 🆕 new in W6, ⚠ gap, ❓ unverified. "Hub" means the area inherits the cross-cutting handling in section 1.

| Area | Client removed | Account disconnected | Approval denied/expired | Missing data | Rate limits | Partial failure | Duplicates | Timezone | Refunds |
|---|---|---|---|---|---|---|---|---|---|
| **Onboarding** (signup, invites, team join, members) | 🆕 suspend signs out and blocks login | n/a | n/a (no outgoing action) | ✅ validation 400/422 | ✅ per-IP limiter | ☑ signup creates the tenant and then the user; a failure leaves an orphan tenant ❓ | ✅ single-use invites | ☑ UTC timestamps | 🆕 partial keeps access, full revokes |
| **Client management** (owner console, workspaces) | 🆕 suspend/resume endpoints with an audit trail | ☑ | n/a | ✅ | ✅ | n/a | ☑ suspend is idempotent (`already: true`) | ☑ | ⚠ no customer-ID lookup |
| **Ad analysis** (Meta/Google/TikTok reads, creative critique) | 🆕 schedules stop | ✅ `auth` error, reconnect card | n/a (reads) | ❓ empty-state screens | ✅ hub retry on reads; LLM fallback | ☑ each report is independent | ☑ reads are safe to repeat | ☑ account currency and timezone come from the provider ❓ | n/a |
| **Ad actions** (launch, scale, resume) | 🆕 cancel + fail closed | ✅ gate | ✅ / 🆕 queue card closes | ✅ `problems(spec)` | ✅ | ✅ step progress, objects left paused; ⚠ no auto cleanup | ✅ idempotency hash and lock | ⚠ caps use a rolling 24 hours | n/a |
| **Funnels** (publish site, booking, Calendly, Stripe links) | 🆕 Hub | ✅ Hub | ✅ / 🆕 Hub | ✅ | ✅ | ☑ | ✅ idempotency + 🆕 Stripe idempotency key | ✅ booking timezone in the invite | 🆕 |
| **Outreach** (email, social, GHL, notifications) | 🆕 Hub | ✅ Hub | ✅ / 🆕 | ✅ | ✅ | ☑ batch actions report per item ❓ | ✅ + 🆕 no blind resend after a timeout | ☑ scheduled posts carry a timezone ❓ | n/a |
| **Hiring** | There is no hiring-specific feature. Hiring is coach and skill content only (`workers.py`, the `content_policy` hiring-profile guard). There are no outgoing hiring actions. | | | | | | | | |
| **Swarms** (agent runs, workers, schedules) | 🆕 schedules stop on suspend (only active tenants tick) | ✅ the tools' hub calls fail closed | ✅ every agent tool proposes through the hub | ☑ | ✅ LLM budget and per-tenant usage limits | ☑ each worker step is audited ❓ | ☑ schedules are keyed per tenant and job ❓ | ☑ Europe/London | n/a |
| **Reporting** (usage, dashboards, KPIs) | 🆕 the owner usage view shows suspended workspaces by status, not as an error | n/a | n/a | ❓ empty states | ✅ cached | n/a | n/a | ⚠ UTC days for usage vs local time elsewhere | ☑ |

## 3. Honest list of what this pass did not verify

- Real-provider behaviour for 401, 429 and 5xx. Every test uses fakes (`tests/exec_fakes.py`), and no real account was touched.
- The empty states of every analysis and reporting screen, which haven't been reviewed one by one.
- Orphan tenants left when signup fails halfway.
- Whether the scheduled-post and outreach batch per-item results are surfaced in the UI.
- Load behaviour of these paths. See the load-test section of the W6 report.

## 4. Open gaps, by priority

1. Decide whether a 5xx on a write should count as `unknown` for non-Stripe providers (about 0.5 day). The current design and tests (`test_exec_google_ads`, `test_exec_tiktok`, `test_exec_social_schedule`) deliberately retry a 5xx on a write. W6 tried the stricter rule, it broke those 3 tests, and the change was reverted, so a product decision is needed: either accept a possible duplicate post, or have the run fail with "check first".
2. Look up the Stripe customer ID for subscription-deleted and refund events that carry no email (about 0.5 day).
3. A per-tenant timezone for caps, usage days and reports (about 0.5 day).
4. Hard delete and export of client data (about 1 day).
5. Cleaning up partially created ad objects, as a separately approved action (about 1 day).
6. A shared rate limiter for multi-process deployments (about 0.5 day).

## Credits billing (W6, see docs/CREDITS.md)
| Case | Handling | Test |
|---|---|---|
| Out of credits mid-action | 402 `out_of_credits` + top-up button; exec hub kind `credits`; chat falls back (labelled); free actions continue | test_credits |
| Duplicate / replayed top-up webhook | credited once (event id + order status) | test_credits |
| Webhook names another workspace | refused (order/tenant/session must match) | test_credits |
| Live Stripe key without opt-in | `blocked`, Stripe never called | test_credits |
| Credit pack refunded (partial/full/duplicate) | proportional cumulative claw-back from top-ups; may go negative → paid actions paused | test_credits |
| Two parallel paid actions on the last credits | atomic reserve (BEGIN IMMEDIATE): exactly one runs, the other gets 402 | test_credits |
| Paid action fails after reserving | hold released, credits refunded; stale holds expire after 1h | test_credits |
| Subscription renews / not paid / cancelled / tier changes | allowance only on `invoice.paid` for a new period; unpaid period → allowance expires; tier via `plan_prices` | test_credits |
| Event tries to move a subscription to another workspace | existing link wins over metadata | test_credits |
