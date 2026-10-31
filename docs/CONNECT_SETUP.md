# Connect setup: the developer apps Junior must create

Every "Connect with …" button in Operator AI is a real OAuth 2.0 authorisation-code flow. The owner signs in on the provider's own page;
Operator never sees a password. What the server needs is **one developer app per provider** (its client id + secret). Until those are
set, the connect card shows an **"app credentials missing"** box naming the exact variables, and the paste-a-key form still works.

## How it works (all providers)

- **Public base URL**: `OPERATOR_PUBLIC_URL` if set, otherwise the tunnel URL in `data/public_prod/url`
  (today `https://charging-snowy-corny.ngrok-free.dev`). If the domain changes, set `OPERATOR_PUBLIC_URL` and update the redirect URIs below.
- **Redirect URI** (register exactly this, one per provider): `{PUBLIC_URL}/api/oauth/callback/{provider}`.
  Meta keeps its own: `{PUBLIC_URL}/api/assistant/meta/oauth/callback`.
- **Where to put the credentials**: environment variables of the app process, or lines `NAME=value` in the server secrets file
  (`OPERATOR_SECRETS_FILE`, default `/home/box/.config/growthops/secrets.env`). Restart the app afterwards. They are never printed or sent to the browser.
- **Security**: `state` is 32 random bytes stored server-side in the workspace's own database, single use, 15-minute expiry, and it must come
  back on the same signed-in user's session (no login-CSRF). Google and Calendly also use PKCE (S256).
- **Storage**: tokens go into the workspace's encrypted vault (AES-GCM, key scoped per workspace), never returned by any API.
- **Refresh**: Google areas refresh their own access tokens from the refresh token; Calendly (2 h tokens, single-use rotating refresh tokens)
  and HighLevel (~24 h) are refreshed automatically 5 minutes before expiry and the newest refresh token is kept.
- **Disconnect**: the card's Disconnect revokes at the provider where an API exists (Google, Calendly, Slack, TikTok, Stripe), then wipes the vault entry
  and switches the area back to setup (or labelled practice if the owner opted in). Netlify and HighLevel have no revoke API: remove the app in their settings as well.
- Connecting never sends, posts or spends anything. On a real workspace an unconnected area runs nothing ("NOT RUNNING · connect it first"); practice is an explicit, labelled opt-in on the card. A connected area runs only when "Run for real" is on, and sends/spend still ask first.

## Per provider

| Provider | Create | Redirect URI to register | Scopes | Review needed | Env variables |
|---|---|---|---|---|---|
| <a id="meta"></a>**Meta** (ads, Instagram, Facebook Pages) | Meta for Developers → Create app (type **Business**) → add **Facebook Login for Business** (+ Marketing API). Create a Login for Business **configuration** (System-user or User access token) with the permissions on the right; copy its Configuration ID. | `{PUBLIC_URL}/api/assistant/meta/oauth/callback` in *Facebook Login for Business → Settings → Valid OAuth Redirect URIs* | ads_management, ads_read, business_management, pages_show_list, pages_read_engagement, pages_manage_ads, pages_manage_posts, pages_messaging, instagram_basic, instagram_content_publish, instagram_manage_messages | Yes: **App Review (Advanced Access)** for each permission + **Business Verification**, before anyone other than app admins/testers can connect. Admins/testers work immediately in development mode. | `OPERATOR_META_APP_ID`, `OPERATOR_META_APP_SECRET`, optional `OPERATOR_META_LOGIN_CONFIG_ID` |
| <a id="google"></a>**Google** (Ads, Calendar, Sheets, Gmail) | Google Cloud console → project → *APIs & Services*: enable Google Ads API, Google Calendar API, Google Sheets API, Gmail API → *OAuth consent screen* (External) → *Credentials → Create OAuth client ID → Web application*. For Google Ads: Google retired developer tokens on 9 Sep 2026, so access now sits on this Cloud project. Open *Google Ads API → Overview* in the console and apply for **Explorer** access (automatic, 2,880 production ops/day), then **Basic** (needs Google Cloud brand verification). No manager (MCC) account needed unless you manage several accounts. See `docs/APP_REVIEW/GOOGLE_ADS.md`. | `{PUBLIC_URL}/api/oauth/callback/google` under *Authorised redirect URIs* | Ads: `…/auth/adwords`; Calendar: `…/auth/calendar.events`, `…/auth/calendar.freebusy`; Sheets: `…/auth/spreadsheets`; Gmail: `…/auth/gmail.send`, `…/auth/gmail.metadata` (reply detection); always `openid email profile`. Each area asks only for its own scopes. | Yes for production: **OAuth app verification** (sensitive scopes: calendar, spreadsheets, gmail.send, adwords). `gmail.metadata` is a **restricted** scope = verification + annual CASA security assessment (drop it and reply detection falls back to manual). While the app is in *Testing*, up to 100 listed test users can connect without review (refresh tokens then expire after 7 days). Google Ads: Explorer access (automatic) works on real accounts up to 2,880 ops/day; Basic after brand verification. Billing must be active on the Cloud project (free-trial projects are rejected). | `OPERATOR_GOOGLE_CLIENT_ID`, `OPERATOR_GOOGLE_CLIENT_SECRET`, `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN` (optional, retired by Google 9 Sep 2026) |
| <a id="tiktok"></a>**TikTok for Business** (ads) | TikTok API for Business portal (business-api.tiktok.com/portal) → register as developer → *Create app* (Marketing API), tick Ad Account Management, Ads Management, Reporting, Creative. | `{PUBLIC_URL}/api/oauth/callback/tiktok` as the *Advertiser redirect URL* (up to 10) | Chosen on the app (permission scopes above) | Yes: TikTok **app review** (a few business days) before advertisers outside your own accounts can authorise. | `OPERATOR_TIKTOK_APP_ID`, `OPERATOR_TIKTOK_APP_SECRET` |
| <a id="stripe"></a>**Stripe** (payment links, invoices) | Your Stripe platform account → *Settings → Connect* → enable Connect → *Onboarding options → OAuth* → copy the `ca_…` client id (test and live differ). | `{PUBLIC_URL}/api/oauth/callback/stripe` under OAuth *Redirects* | `read_write` | Connect platform profile must be completed; no app review. Note: Stripe now recommends Connect Onboarding over OAuth for **new** platforms; OAuth for Standard accounts still works. The OAuth `access_token` is deprecated, so Operator stores the `acct_…` id and calls Stripe with the platform key + `Stripe-Account` header (documented method). Use test keys first. | `OPERATOR_STRIPE_CONNECT_CLIENT_ID`, `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` |
| <a id="netlify"></a>**Netlify** (publish funnels) | app.netlify.com → *User settings → Applications → OAuth applications → New OAuth app*. | `{PUBLIC_URL}/api/oauth/callback/netlify` | none (full account access) | No review. | `OPERATOR_NETLIFY_CLIENT_ID`, `OPERATOR_NETLIFY_CLIENT_SECRET` |
| <a id="calendly"></a>**Calendly** (booking links) | developer.calendly.com → sign in → *Create new app* (Web, environment Production or Sandbox). PKCE is mandatory (built in). | `{PUBLIC_URL}/api/oauth/callback/calendly` (https only for production) | default (app scopes) | No review. Calendly allows 8 token requests per user per minute. | `OPERATOR_CALENDLY_CLIENT_ID`, `OPERATOR_CALENDLY_CLIENT_SECRET` |
| <a id="leadconnector"></a>**HighLevel** (CRM, sub-account) | marketplace.gohighlevel.com → *My Apps → Create app* (Private or Public, distribution **Sub-account**), add the scopes, then *Advanced settings → Auth* → client keys. | `{PUBLIC_URL}/api/oauth/callback/leadconnector` (HighLevel rejects redirect URIs containing "ghl" or "highlevel", hence this path) | contacts.readonly/write, opportunities.readonly/write, workflows.readonly, conversations.readonly/write, conversations/message.write, calendars.readonly, calendars/events.write, locations.readonly | Private apps: no review (install by link). Public marketplace listing: HighLevel review. | `OPERATOR_GHL_CLIENT_ID`, `OPERATOR_GHL_CLIENT_SECRET` |
| <a id="slack"></a>**Slack** (alerts) | api.slack.com/apps → *Create New App* → *OAuth & Permissions* → add bot scopes; *Basic Information* → Signing Secret. | `{PUBLIC_URL}/api/oauth/callback/slack` under *Redirect URLs* | bot: `chat:write`, `incoming-webhook` (the owner picks the channel on Slack's consent page) | No review to install in your own workspaces; enable *Manage distribution* to let other workspaces install (Slack Marketplace review only if listed). | `OPERATOR_SLACK_CLIENT_ID`, `OPERATOR_SLACK_CLIENT_SECRET`, `OPERATOR_SLACK_SIGNING_SECRET` |

## What each connection fills in

| Area | Saved (encrypted) | Still asked for by the card |
|---|---|---|
| Google Ads | client id/secret (server's), refresh token, developer token only if `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN` is set (optional since 9 Sep 2026), customer id when exactly one account is accessible | customer id if several accounts, optional login (MCC) id |
| Google Calendar | refresh token, `calendar_id=primary` | nothing |
| Google Sheets | refresh token | optional spreadsheet id |
| Gmail | provider=gmail, refresh token, from address + name from the Google profile | postal address (required in every marketing email) |
| TikTok Ads | access token (doesn't expire), first advertiser id (all ids kept) | nothing |
| Stripe | platform key + connected `acct_…` id | optional default currency |
| Netlify | access token | nothing |
| Calendly | access token + rotating refresh token | nothing |
| HighLevel | location token + refresh token, location id | nothing |
| Slack | bot token + chosen channel (notifications), bot token + signing secret (Slack app) | nothing |
| Meta | long-lived user token (60 days), first Page token + Instagram account id | ad account, Page, pixel choice in the Meta card |

## Test checklist once credentials are in

1. Restart the app, open the chat, say "connect google calendar" (or calendly, tiktok, stripe, netlify, slack, ghl, google sheets, gmail, google ads).
2. The card shows **Connect with …** instead of the missing box. Tap it, sign in on the provider page, approve.
3. You land back in the app with "… is connected"; the card shows *Connected · live switched off* and the first read-only check.
4. Leave "Run for real" off until a test-mode action looks right.
