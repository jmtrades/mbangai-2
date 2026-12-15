# Phase H: connector reliability (15 Dec 2026)

Names only. No values, tokens or keys appear in this file.

## What changed

| Area | Before | Now |
|---|---|---|
| "Connected" | Shown as soon as the details were saved | Shown only after a real read-only call to the provider passed for the connection as stored now. Otherwise the card says one of: **Needs reconnecting**, **Missing permission**, **Provider problem, try later**, **One step left**, **Checking the connection**, with the one button that fixes it |
| Scheduled check | Only when someone pressed Test | Hosted server re-checks each healthy connection every 6 hours (`OPERATOR_CONNECTOR_RECHECK_S`) and 30 minutes after a provider-side problem (`OPERATOR_CONNECTOR_RETRY_S`), two connections per workspace per pass |
| Revoked / expired login | The job failed; the card still said Connected | The first failure marks the connection **Needs reconnecting** once (one owner notice, never a loop) and the next job is stopped up front with the Reconnect step |
| Job uses an unhealthy connector | Failed halfway through | Told before anything runs: what is wrong and which button to press. A busy provider (429 / 5xx) never blocks and never flips the state |
| "Approved and done" | Said when the provider answered 2xx | Live writes are read back from the provider first where a read-back exists (Discord post and channel, ClickUp task, Asana task); the reply carries the link. A 2xx with no id, or a read-back that can't find the item, is held as **unknown**: not reported done, not retried |
| Discord | Sign-in "connected" even when the platform bot token was missing, then nothing could post | Not offered (Coming soon) while `OPERATOR_DISCORD_BOT_TOKEN` is missing on the server |
| CRM sign-in pop-up | The provider's sign-in opened its own pop-up, which phone browsers block | The authorize link asks the provider for the same tab (`loginWindowOpenMode=self`). **Not yet proven live**: see "Untested" |
| Our own connect buttons | Already a same-tab redirect with return to the same screen | Unchanged; a test now fails if any connect flow opens a new window |
| Help text | Told members a sign-in window opens and to allow pop-ups for mbangai.com | Says the sign-in opens in the same tab |

Switches (code-level, both default on): `OPERATOR_CONNECTOR_HEALTH=0` restores the old card and pre-check behaviour;
`OPERATOR_CONNECTOR_READBACK=0` restores the old "done" wording with no read-back.

New endpoints (signed in; names and states only):
- `GET /api/mbang/exec/health`: every connected connector with its proven state. The owner sees every workspace, a member their own.
- `POST /api/mbang/exec/areas/{area}/check`: one read-only call now (owner of the workspace).
- `GET /api/mbang/exec/capabilities`: what chat can really do through each connector (reads and writes), from the op table.

Tests: `tests/test_phase_h_connector_health.py` (22 tests, recorded provider answers: success, expired token, missing permission,
rate limit, 500, odd data shape, bot removed, 2xx with no id, read-back not found).

## Part 2 (15 Dec 2026, evening)

| Area | Before | Now |
|---|---|---|
| Read-back before "done" | Discord, ClickUp task, Asana task only | Every connector write that the provider lets us read back is read back first (GET only, same login, same host). Each remaining write carries a written reason why it cannot be checked (`no_verify` in the op table); those replies say the provider accepted it, not that it was checked. A test fails if any write has neither |
| Read-back shows the item but not the new state yet | n/a | Reported as accepted, not double-checked. Never "unknown" just because the provider lags, never re-sent |
| Nightly check | Rolling re-check only | Once a night (02:00 to 05:00 UK, hosted server only) one read-only call per connection. A connection that needs reconnecting, misses a permission or has a step left raises one owner alert and one workspace notice per change, cleared when it passes again. A provider-side problem is flagged only if it is still there the second night |
| Disconnect | Said "revoked" whenever the call was sent | Says "revoked" only when the provider confirmed it; otherwise says it was cleared here and to remove the app at the provider. Pipedrive, Kit, Airtable and Notion now get a revoke call. Nothing of the sign-in stays in the vault, the health record or the nightly list |
| Storage and refresh | Not covered by one test | One audit test per refreshing provider: the saved token is not readable on disk, a refresh keeps the connection, a refused refresh marks it once |

New endpoints (signed in; names and states only):
- `GET /api/mbang/exec/readback`: every write with how it is checked, or why it is not.
- `GET /api/mbang/exec/health` now also returns `nightly`: the last night's date, how many were checked, and what is flagged.

Tests: `tests/test_phase_h2_readback_core.py`, `_crm.py`, `_marketing.py`, `_tasks.py`, `_ads_pay.py` (one shared contract in `tests/_readback_contract.py`: found, not found, rate limit, 500, 2xx with no id), `tests/test_phase_h2_nightly.py`, `tests/test_phase_h2_disconnect_audit.py`.
Older connector tests that approve a live write gained a recorded read-back answer; no assertion was removed.

Not checked against the live providers (from the providers' documents as remembered, no sandbox yet): every read-back address added in part 2, and the four new revoke addresses. A wrong address shows as "unknown" on the first live write, never as a false "done".

## Inventory (from `operator_ai/oauth_connect.py`)

"Member button" is what a member sees today: **Connect** only for the nine sign-ins in `LIVE_OAUTH` (web/src/components/OAuthReturn.tsx);
everything else is **Coming soon**. "Set on live" could not be checked from here: it needs the owner sign-in
(`GET /api/oauth/inventory` and `GET /api/oauth/creds-check` list missing names and rejected credentials without values).

| Provider | Member button | Env names | Redirect URL to register | Scopes asked |
|---|---|---|---|---|
| Google | Connect | `OPERATOR_GOOGLE_CLIENT_ID`, `OPERATOR_GOOGLE_CLIENT_SECRET` | `https://mbangai.com/api/oauth/callback/google` | per area: adwords; calendar.events.owned, calendar.freebusy; drive.file; gmail.send; openid, email |
| Whop | Connect | `OPERATOR_WHOP_CLIENT_ID`, `OPERATOR_WHOP_CLIENT_SECRET` | `https://mbangai.com/oauth/whop/callback` | 13 (products, checkout, memberships read, company read, email) |
| Calendly | Connect | `OPERATOR_CALENDLY_CLIENT_ID`, `OPERATOR_CALENDLY_CLIENT_SECRET` | `https://mbangai.com/api/oauth/callback/calendly` | none (provider default) |
| Kit | Connect | `OPERATOR_KIT_CLIENT_ID`, `OPERATOR_KIT_CLIENT_SECRET` | `https://mbangai.com/oauth/kit/callback` | public |
| Keap | Connect | `OPERATOR_KEAP_CLIENT_ID`, `OPERATOR_KEAP_CLIENT_SECRET` | `https://mbangai.com/oauth/keap/callback` | full |
| Pipedrive | Connect | `OPERATOR_PIPEDRIVE_CLIENT_ID`, `OPERATOR_PIPEDRIVE_CLIENT_SECRET` | `https://mbangai.com/oauth/pipedrive/callback` | none (set on the app) |
| Salesforce | Connect | `OPERATOR_SALESFORCE_CONSUMER_KEY`, `OPERATOR_SALESFORCE_CONSUMER_SECRET` | `https://mbangai.com/oauth/salesforce/callback` | api, id, refresh_token, offline_access |
| ClickUp | Connect | `OPERATOR_CLICKUP_CLIENT_ID`, `OPERATOR_CLICKUP_CLIENT_SECRET` | `https://mbangai.com/oauth/clickup/callback` | none (workspace picked at sign-in) |
| Discord | Connect, only when the bot token is set | `OPERATOR_DISCORD_CLIENT_ID`, `OPERATOR_DISCORD_CLIENT_SECRET`, `OPERATOR_DISCORD_BOT_TOKEN` | `https://mbangai.com/oauth/discord/callback` | identify, guilds, bot, applications.commands |
| CRM (HighLevel) | Coming soon | `OPERATOR_GHL_CLIENT_ID`, `OPERATOR_GHL_CLIENT_SECRET` | `https://mbangai.com/oauth/crm/callback` | 11 (contacts, opportunities, conversations, calendars, workflows read, locations read) |
| Meta | Coming soon | `OPERATOR_META_APP_ID`, `OPERATOR_META_APP_SECRET` | `https://mbangai.com/api/assistant/meta/oauth/callback` | own flow |
| Slack | Coming soon | `OPERATOR_SLACK_CLIENT_ID`, `OPERATOR_SLACK_CLIENT_SECRET` | `https://mbangai.com/api/oauth/callback/slack` | chat:write, incoming-webhook |
| Airtable | Coming soon | `OPERATOR_AIRTABLE_CLIENT_ID`, `OPERATOR_AIRTABLE_CLIENT_SECRET` | `https://mbangai.com/oauth/airtable/callback` | records read/write, comments read/write, schema read/write, user.email:read |
| Asana | Coming soon | `OPERATOR_ASANA_CLIENT_ID`, `OPERATOR_ASANA_CLIENT_SECRET` | `https://mbangai.com/oauth/asana/callback` | tasks, projects, stories:write, users:read, workspaces:read |
| Canva | Coming soon | `OPERATOR_CANVA_CLIENT_ID`, `OPERATOR_CANVA_CLIENT_SECRET` | `https://mbangai.com/oauth/canva/callback` | asset read/write, design content read/write, design:meta:read, profile:read |
| ClickFunnels | Coming soon (provider-side error) | `OPERATOR_CLICKFUNNELS_CLIENT_ID`, `OPERATOR_CLICKFUNNELS_CLIENT_SECRET` | `https://mbangai.com/oauth/clickfunnels/callback` | none |
| Figma | Coming soon (provider-side error) | `OPERATOR_FIGMA_CLIENT_ID`, `OPERATOR_FIGMA_CLIENT_SECRET` | `https://mbangai.com/oauth/figma/callback` | 7 (file read, comments, dev resources, current_user:read) |
| Close | Coming soon (provider-side error) | `OPERATOR_CLOSE_CLIENT_ID`, `OPERATOR_CLOSE_CLIENT_SECRET` | `https://mbangai.com/oauth/close/callback` | all.full_access, offline_access |
| Square | Coming soon (provider-side error) | `OPERATOR_SQUARE_SANDBOX_APP_ID`, `OPERATOR_SQUARE_SANDBOX_SECRET` (live: `OPERATOR_SQUARE_PROD_APP_ID`, `OPERATOR_SQUARE_PROD_SECRET`) | `https://mbangai.com/oauth/square/callback` | 11 (customers, invoices, items, orders, payments, merchant profile) |
| Typeform | Coming soon (provider-side error) | `OPERATOR_TYPEFORM_CLIENT_ID`, `OPERATOR_TYPEFORM_CLIENT_SECRET` | `https://mbangai.com/oauth/typeform/callback` | 10 (forms, responses, webhooks, images, workspaces, accounts, offline) |
| TikTok for Business | Coming soon | `OPERATOR_TIKTOK_APP_ID`, `OPERATOR_TIKTOK_APP_SECRET` | `https://mbangai.com/api/oauth/callback/tiktok` | set on the app |
| TikTok posting | Coming soon | `OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY`, `OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET` | `https://mbangai.com/oauth/tiktok/callback` | user.info, video.list, video.publish, video.upload |
| Stripe | Coming soon | `OPERATOR_STRIPE_CONNECT_CLIENT_ID`, `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` | `https://mbangai.com/api/oauth/callback/stripe` | read_write |
| Netlify | Coming soon | `OPERATOR_NETLIFY_CLIENT_ID`, `OPERATOR_NETLIFY_CLIENT_SECRET` | `https://mbangai.com/api/oauth/callback/netlify` | none |
| Microsoft 365 | Coming soon | `OPERATOR_MICROSOFT_CLIENT_ID`, `OPERATOR_MICROSOFT_CLIENT_SECRET` | `https://mbangai.com/oauth/microsoft/callback` | per area (mail, calendar, files, Teams) |
| Notion | Coming soon | `OPERATOR_NOTION_CLIENT_ID`, `OPERATOR_NOTION_CLIENT_SECRET` | `https://mbangai.com/oauth/notion/callback` | none (pages picked at sign-in) |
| Dropbox | Coming soon | `OPERATOR_DROPBOX_APP_KEY`, `OPERATOR_DROPBOX_APP_SECRET` | `https://mbangai.com/oauth/dropbox/callback` | account_info.read, files content/metadata read/write, sharing read/write |
| monday.com | Coming soon | `OPERATOR_MONDAY_CLIENT_ID`, `OPERATOR_MONDAY_CLIENT_SECRET` | `https://mbangai.com/oauth/monday/callback` | boards read/write, me:read, updates:write |
| Mailchimp | Coming soon | `OPERATOR_MAILCHIMP_CLIENT_ID`, `OPERATOR_MAILCHIMP_CLIENT_SECRET` | `https://mbangai.com/oauth/mailchimp/callback` | none |
| Klaviyo | Coming soon | `OPERATOR_KLAVIYO_CLIENT_ID`, `OPERATOR_KLAVIYO_CLIENT_SECRET` | `https://mbangai.com/oauth/klaviyo/callback` | 15 (profiles, lists, campaigns, flows, metrics, events) |
| Pinterest | Coming soon | `OPERATOR_PINTEREST_APP_ID`, `OPERATOR_PINTEREST_APP_SECRET` | `https://mbangai.com/oauth/pinterest/callback` | boards, pins, ads, user_accounts:read |
| LinkedIn | Coming soon | `OPERATOR_LINKEDIN_CLIENT_ID`, `OPERATOR_LINKEDIN_CLIENT_SECRET` | `https://mbangai.com/oauth/linkedin/callback` | openid, profile, email, w_member_social, ads |
| PayPal | Coming soon | `OPERATOR_PAYPAL_CLIENT_ID`, `OPERATOR_PAYPAL_CLIENT_SECRET` | `https://mbangai.com/oauth/paypal/callback` | openid, profile, email, paypalattributes |
| QuickBooks | Coming soon | `OPERATOR_QUICKBOOKS_CLIENT_ID`, `OPERATOR_QUICKBOOKS_CLIENT_SECRET` | `https://mbangai.com/oauth/quickbooks/callback` | accounting |
| Xero | Coming soon | `OPERATOR_XERO_CLIENT_ID`, `OPERATOR_XERO_CLIENT_SECRET` | `https://mbangai.com/oauth/xero/callback` | accounting (contacts, invoices, payments, bank transactions, settings), openid, offline_access |
| Vimeo | Coming soon | `OPERATOR_VIMEO_CLIENT_ID`, `OPERATOR_VIMEO_CLIENT_SECRET` | `https://mbangai.com/oauth/vimeo/callback` | public, private, edit, upload, interact, delete |

Scope notes worth a decision:
- **Vimeo `delete`** and **Close `all.full_access`** are broader than the ops in code use. Left unchanged this round (changing a scope forces every connected member to reconnect); recommend narrowing before either leaves Coming soon.
- Discord's `applications.commands` is not used by any op. Same recommendation.

## Junior's to-do (only Junior can do these)

1. **Discord bot token.** Discord Developer Portal > the MBang AI application > Bot > Reset Token. Add it in Render as `OPERATOR_DISCORD_BOT_TOKEN`. Until it is set, Discord shows Coming soon. Redirect on the OAuth2 page: `https://mbangai.com/oauth/discord/callback`.
2. **Provider-side OAuth errors.** For each, open the app in the provider's developer console, paste the redirect exactly, and re-copy the client id and secret as plain text into Render:
   - ClickFunnels: developers.myclickfunnels.com > your app. Redirect `https://mbangai.com/oauth/clickfunnels/callback`. `OPERATOR_CLICKFUNNELS_CLIENT_ID`, `OPERATOR_CLICKFUNNELS_CLIENT_SECRET`.
   - Figma: figma.com/developers/apps > the app > OAuth. Redirect `https://mbangai.com/oauth/figma/callback`. `OPERATOR_FIGMA_CLIENT_ID`, `OPERATOR_FIGMA_CLIENT_SECRET`. The app must be published (or the test user added) before other accounts can sign in.
   - Close: app.close.com > Settings > Developer > OAuth Apps. Redirect `https://mbangai.com/oauth/close/callback`. `OPERATOR_CLOSE_CLIENT_ID`, `OPERATOR_CLOSE_CLIENT_SECRET`.
   - Square: developer.squareup.com/apps > the app > OAuth (Sandbox tab first). Redirect `https://mbangai.com/oauth/square/callback`. `OPERATOR_SQUARE_SANDBOX_APP_ID`, `OPERATOR_SQUARE_SANDBOX_SECRET`. In the sandbox, open the seller test account from the dashboard once before signing in.
   - Typeform: admin.typeform.com > Developer apps. Redirect `https://mbangai.com/oauth/typeform/callback`. `OPERATOR_TYPEFORM_CLIENT_ID`, `OPERATOR_TYPEFORM_CLIENT_SECRET`.
   After each fix, `GET /api/oauth/creds-check` and `POST /api/oauth/probe` (owner sign-in) say whether the provider now accepts the app.
3. **Sandbox and test accounts**, so the end-to-end test can run: a Meta test Page and Business; a Google Ads test manager account; a CRM sandbox sub-account; test workspaces for Airtable, Discord (a server with a `#test` channel), ClickUp, Asana and Canva.
4. **A test member login on this machine.** `C:\Users\ramse\mbangai\test_member.env` with two lines, `EMAIL=...` and `PASSWORD=...`. Still not there on 15 Dec evening, so no signed-in live check and no connector live test could run.
5. **Meta and Google app verification**, if the consent screen still shows an unverified-app warning.
6. **Deploy** the Phase H merge when it is pushed, then tell Claude so the live checks run.

## Untested (stated plainly)

- No connector was connected live in this round: there is no test member login on this machine and no sandbox accounts yet. Every connector's "tested live" is **no**.
- iPhone Safari and Mac Safari were not driven by hand. What is proven offline: no connect flow in the web app opens a new window, and the CRM authorize link carries the same-tab request.
- `loginWindowOpenMode=self` on the CRM authorize link: the provider's current OAuth page does not document it, so whether it removes their pop-up warning is unknown until Junior tries Connect once on a phone. If the warning still shows, the fallback is the provider's own "continue in this tab" link; the member help text now says so.
- Whether each env name is set on the live server was not checked (owner sign-in needed).
- Read-back: see Part 2. Proven against recorded answers only; each connector's first live write is the real test.
- The nightly check is proven against recorded answers only; its first real run waits for the deploy and a connected sandbox account.
- Every connector not passed live stays Coming soon.
