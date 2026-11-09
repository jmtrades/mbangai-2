# Provider scope and flow executor audit

Checked 2026-11-09 by reading the code. Evidence for every row is CONTROLLED at most: no real provider was called.

## Provider scope

| Provider | What works in code | Explicitly out of scope, and why |
|---|---|---|
| SendGrid / SMTP signup mail | Send through the configured transport. Signed event webhook at `POST /api/mail/events/sendgrid` (ECDSA, 5-minute window, needs `SENDGRID_EVENT_PUBLIC_KEY`). Bounced or complained addresses are never mailed again | Real inbox, sender domain and DNS: approval packet section 4 |
| Stripe refunds | `refund_executor`: approval card, stable idempotency key, read-back settles, an unclear result stays ambiguous | Live refunds: separate approval per action |
| Telegram | Post to one connected group after a permission probe, one approval per post | Group creation: the Bot API has no such method, so UNSUPPORTED. Moderation, member lists: listed UNVERIFIED in `community_ops`, with no path to run |
| Slack | Post to one connected channel, same rules | Channel creation, moderation, member lists: UNVERIFIED, with no path to run. P59 isn't complete |
| HubSpot | Read-only source for migration | Writes are not built: `migration_exec` refuses a HubSpot destination |
| GoHighLevel import | `migration_exec.GhlDestination`, off unless `live_migration_enabled` is set. Controlled destination tested | Live import: production migration gate. `migration_proof` stays false |
| CRM create-field apply | `goal_adapters`: GoHighLevel `POST /locations/{id}/customFields` under the approved card, when the connection and live switch are on. Otherwise a not-run proposal that says why. Tested with stand-ins only | Live write: approval per action. Other CRMs: none |
| Community delivery | Post through `community_live`, one approval per post. Other native delivery: drafts only | WhatsApp and Skool groups: no native path |
| Zoom, YouTube broadcast | None | UNSUPPORTED. Nothing claims otherwise |
| Meta | Practice graph; cleanup only of objects this workspace created and tagged; event diagnostics read path | Real account writes: approval per action |
| Native ad compilers | Thunder Dome and others validate, `wire_shape_verified` stays false | BLOCKED: no permitted real account to confirm the wire shape |

## Flow node audit

Source: `operator_ai/flows.py`, `_node_support`, `_do_action`.

| Node | Runs on | Status |
|---|---|---|
| trigger: webhook | Signed ingress with replay window | CONTROLLED |
| trigger: inbound_message | Stored channel messages | CONTROLLED |
| trigger: comment_keyword | Lead-magnet captures or a signed webhook. Native Instagram, Facebook, TikTok comment webhooks aren't wired, and publishing is refused | CONTROLLED; native BLOCKED |
| trigger: form_submission, account_event, schedule | Local records | CONTROLLED |
| action: send_message | Draft through approval to email, SMS, WhatsApp, Telegram, Slack. No-transport channels are refused at publish | CONTROLLED |
| action: crm_update | Proposal through approval. Unsupported change types are refused at publish | CONTROLLED; live needs credentials |
| action: crm_merge | Proposal only when duplicates exist | CONTROLLED |
| action: notify_team | Internal note | CONTROLLED |
| condition, branch, delay, human_escalation, end | Engine only, no provider | CONTROLLED |

No node type was found that saves without an executor or a refusal. This is a reading of the code, not a run against real adapters.
