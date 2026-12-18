# Connect setup: the developer apps Junior must create

Every "Connect with …" button in Operator AI is a real OAuth 2.0 authorisation-code flow. The owner signs in on the provider's own page;
Operator never sees a password. What the server needs is **one developer app per provider** (its client id + secret). Until those are
set, the connect card shows an **"app credentials missing"** box naming the exact variables, and the paste-a-key form still works.

## How it works (all providers)

- **Public base URL**: `OPERATOR_PUBLIC_URL` (on Render: `https://mbangai.com`), with `OPERATOR_ALLOWED_HOSTS=mbangai.com` and
  `OPERATOR_TRUST_PROXY=1`. If the domain changes, set `OPERATOR_PUBLIC_URL` and update the redirect URIs below.
- **Redirect URI** (register exactly this, one per provider): `{PUBLIC_URL}/api/oauth/callback/{provider}` for the first eight
  (google, tiktok, stripe, netlify, calendly, slack) and `{PUBLIC_URL}/oauth/{provider}/callback` for every newer one.
  Meta keeps its own: `{PUBLIC_URL}/api/assistant/meta/oauth/callback`.
- **Where to put the credentials**: Render environment variables (names only in this repo). A self-hosted box can instead use
  lines `NAME=value` in the file named by `OPERATOR_SECRETS_FILE`. Restart the app afterwards. They are never printed or sent to the browser.
- **Security**: `state` is 32 random bytes stored server-side in the workspace's own database, single use, 15-minute expiry, and it must come
  back on the same signed-in user's session (no login-CSRF). Google and Calendly also use PKCE (S256).
- **Storage**: tokens go into the workspace's encrypted vault (AES-GCM, key scoped per workspace), never returned by any API.
  The server's own secrets (Google client secret, Google Ads developer token, Stripe platform key, Meta app secret) are **not** copied into
  workspace vaults: the vault holds a `@platform:NAME` reference resolved at use time. See `docs/SECURITY_CONNECT.md`.
- **Redirect host**: if neither `OPERATOR_PUBLIC_URL` nor the tunnel file is set, the request host is used only when it is `localhost`/`127.0.0.1`
  or listed in `OPERATOR_ALLOWED_HOSTS`. Behind a reverse proxy also set `OPERATOR_TRUST_PROXY=1` (otherwise `X-Forwarded-*` is ignored).
- **Refresh**: Google areas refresh their own access tokens from the refresh token; Calendly (2 h tokens, single-use rotating refresh tokens)
  and HighLevel (~24 h) are refreshed automatically 5 minutes before expiry and the newest refresh token is kept.
- **Disconnect**: the card's Disconnect revokes at the provider where an API exists (Google, Calendly, Slack, TikTok, Stripe, Meta `DELETE /me/permissions`), then wipes the vault entry
  and switches the area back to setup (or labelled practice if the owner opted in). Netlify and HighLevel have no revoke API: remove the app in their settings as well.
- Connecting never sends, posts or spends anything. On a real workspace an unconnected area runs nothing ("NOT RUNNING · connect it first"); practice is an explicit, labelled opt-in on the card. A connected area runs only when "Run for real" is on, and sends/spend still ask first.

## Per provider

| Provider | Create | Redirect URI to register | Scopes | Review needed | Env variables |
|---|---|---|---|---|---|
| <a id="meta"></a>**Meta** (ads, Instagram, Facebook Pages) | Meta for Developers → Create app (type **Business**) → add **Facebook Login for Business** (+ Marketing API). Create a Login for Business **configuration** (System-user or User access token) with the permissions on the right; copy its Configuration ID. | `https://mbangai.com/api/assistant/meta/oauth/callback`. Add this to Facebook Login for Business → Valid OAuth Redirect URIs. Data deletion callback (App settings → Basic → Data deletion request URL): `https://mbangai.com/meta/data-deletion` | ads_management, ads_read, business_management, pages_show_list, pages_read_engagement, pages_manage_ads, pages_manage_posts, pages_messaging, instagram_basic, instagram_content_publish, instagram_manage_messages | Yes: **App Review (Advanced Access)** for each permission + **Business Verification**, before anyone other than app admins/testers can connect. Admins/testers work immediately in development mode. | `OPERATOR_META_APP_ID`, `OPERATOR_META_APP_SECRET`, optional `OPERATOR_META_LOGIN_CONFIG_ID` |
| <a id="google"></a>**Google** (Ads, Calendar, Sheets, Gmail) | Google Cloud console → project → *APIs & Services*: enable Google Ads API, Google Calendar API, Google Sheets API, Google Drive API, Gmail API → *OAuth consent screen* (External). Every Google connect first shows MBang AI's own notice page (`/api/oauth/google/notice`) explaining what is accessed, then Google's consent screen → *Credentials → Create OAuth client ID → Web application*. For Google Ads: Google retired developer tokens on 9 Sep 2026, so access now sits on this Cloud project. Open *Google Ads API → Overview* in the console and apply for **Explorer** access (automatic, 2,880 production ops/day), then **Basic** (needs Google Cloud brand verification). No manager (MCC) account needed unless you manage several accounts. See `docs/APP_REVIEW/GOOGLE_ADS.md`. | `{PUBLIC_URL}/api/oauth/callback/google` under *Authorised redirect URIs* | Ads: `…/auth/adwords`; Calendar: `…/auth/calendar.events.owned` (events on calendars the member owns), `…/auth/calendar.freebusy`; Sheets: `…/auth/drive.file` (only the report sheet MBang AI creates; non-sensitive); Gmail: `…/auth/gmail.send` only; always `openid email` (Sign in with Google adds `profile`). Each area asks only for its own scopes. Since t943u there is no Gmail read scope: Gmail sends carry the https one-click unsubscribe link (`/api/public/unsubscribe`), which adds the address to the workspace's do-not-email list; Gmail reply scanning is off (SendGrid/SMTP scanning unchanged). | Yes for production: **OAuth app verification** (sensitive scopes: calendar.events.owned, calendar.freebusy, gmail.send, adwords; drive.file is non-sensitive). No restricted scopes, so **no CASA assessment**. Before verification members see Google's "hasn't verified this app" warning and the project has a 100-user lifetime cap. `OPERATOR_GOOGLE_SENSITIVE_SCOPES`: `1` = Google connects open for everyone; `owner` = only the platform owner's own workspace (for recording the verification video; members keep Coming soon); unset = off. While the app is in *Testing*, up to 100 listed test users can connect without review (refresh tokens then expire after 7 days). Google Ads: Explorer access (automatic) works on real accounts up to 2,880 ops/day; Basic after brand verification. Billing must be active on the Cloud project (free-trial projects are rejected). | `OPERATOR_GOOGLE_CLIENT_ID`, `OPERATOR_GOOGLE_CLIENT_SECRET`, `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN` (optional, retired by Google 9 Sep 2026) |
| <a id="tiktok"></a>**TikTok for Business** (ads) | TikTok API for Business portal (business-api.tiktok.com/portal) → register as developer → *Create app* (Marketing API), tick Ad Account Management, Ads Management, Reporting, Creative. | `{PUBLIC_URL}/api/oauth/callback/tiktok` as the *Advertiser redirect URL* (up to 10) | Chosen on the app (permission scopes above) | Yes: TikTok **app review** (a few business days) before advertisers outside your own accounts can authorise. | `OPERATOR_TIKTOK_APP_ID`, `OPERATOR_TIKTOK_APP_SECRET` |
| <a id="stripe"></a>**Stripe** (payment links, invoices) | Your Stripe platform account → *Settings → Connect* → enable Connect → *Onboarding options → OAuth* → copy the `ca_…` client id (test and live differ). | `{PUBLIC_URL}/api/oauth/callback/stripe` under OAuth *Redirects* | `read_write` | Connect platform profile must be completed; no app review. Note: Stripe now recommends Connect Onboarding over OAuth for **new** platforms; OAuth for Standard accounts still works. The OAuth `access_token` is deprecated, so Operator stores the `acct_…` id and calls Stripe with the platform key + `Stripe-Account` header (documented method). Use test keys first. | `OPERATOR_STRIPE_CONNECT_CLIENT_ID`, `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` |
| <a id="netlify"></a>**Netlify** (publish funnels) | app.netlify.com → *User settings → Applications → OAuth applications → New OAuth app*. | `{PUBLIC_URL}/api/oauth/callback/netlify` | none (full account access) | No review. | `OPERATOR_NETLIFY_CLIENT_ID`, `OPERATOR_NETLIFY_CLIENT_SECRET` |
| <a id="calendly"></a>**Calendly** (booking links) | developer.calendly.com → sign in → *Create new app* (Web, environment Production or Sandbox). PKCE is mandatory (built in). | `{PUBLIC_URL}/api/oauth/callback/calendly` (https only for production) | default (app scopes) | No review. Calendly allows 8 token requests per user per minute. | `OPERATOR_CALENDLY_CLIENT_ID`, `OPERATOR_CALENDLY_CLIENT_SECRET` |
| <a id="leadconnector"></a>**HighLevel** (CRM, sub-account) | marketplace.gohighlevel.com → *My Apps → Create app* (Private or Public, distribution **Sub-account**), add the scopes, then *Advanced settings → Auth* → client keys. | `https://mbangai.com/oauth/crm/callback` (the URI registered in the HighLevel marketplace app; HighLevel rejects redirect URIs containing "ghl" or "highlevel", hence `crm`). The old `/api/oauth/callback/leadconnector` route still accepts returns. | contacts.readonly/write, opportunities.readonly/write, workflows.readonly, conversations.readonly/write, conversations/message.write, calendars.readonly, calendars/events.write, locations.readonly | Private apps: no review (install by link). Public marketplace listing: HighLevel review. | `OPERATOR_GHL_CLIENT_ID`, `OPERATOR_GHL_CLIENT_SECRET` |
| <a id="slack"></a>**Slack** (alerts) | api.slack.com/apps → *Create New App* → *OAuth & Permissions* → add bot scopes; *Basic Information* → Signing Secret. | `{PUBLIC_URL}/api/oauth/callback/slack` under *Redirect URLs* | bot: `chat:write`, `incoming-webhook` (the owner picks the channel on Slack's consent page). Channel tools (t945): add bot scopes `channels:read`, `channels:manage`, `groups:write` on the app FIRST, then set `OPERATOR_SLACK_CHANNEL_SCOPES=1` (Slack refuses the whole install for a scope the app lacks); members connected earlier see Reconnect for channel tools only. Slack returns every bot scope the app has (a superset of the request) and that is accepted and logged; the connect is refused only if `chat:write` (or an enabled channel scope) is missing | No review to install in your own workspaces; enable *Manage distribution* to let other workspaces install (Slack Marketplace review only if listed). | `OPERATOR_SLACK_CLIENT_ID`, `OPERATOR_SLACK_CLIENT_SECRET`, `OPERATOR_SLACK_SIGNING_SECRET` |

## What each connection fills in

| Area | Saved (encrypted) | Still asked for by the card |
|---|---|---|
| Google Ads | client id/secret (server's), refresh token, developer token only if `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN` is set (optional since 9 Sep 2026), customer id when exactly one account is accessible | customer id if several accounts, optional login (MCC) id |
| Google Calendar | refresh token, `calendar_id=primary` | nothing |
| Google Sheets | refresh token (drive.file) | nothing (MBang AI creates and reuses its own 'MBang AI report' sheet) |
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

## Approvals checklist (who has to do what, in order)

Nothing here can be done by Operator itself: each step is a sign-in, a form or a review on the provider side by the account owner (Junior).

| Provider | 1. Account prerequisite | 2. App + redirect | 3. Review / verification before other businesses can connect | Typical wait | Works before review? |
|---|---|---|---|---|---|
| Meta | Meta Business Manager, verified business (legal name, address, documents) | Business app, Login for Business config, redirect above | **Business Verification** + **App Review (Advanced Access)** per permission: screencast of each permission in use, privacy policy URL, data-deletion URL, app icon; Marketing API **Standard Access** for rate limits | 1–3 weeks (verification) + 3–10 business days per review round | Yes, for app admins/developers/testers in development mode |
| Google | Google Cloud project; domain verified in Search Console for the consent-screen domains | OAuth client (Web), consent screen (External), redirect above | **OAuth verification** (sensitive scopes: calendar.events.owned, calendar.freebusy, gmail.send, adwords; drive.file non-sensitive): homepage, privacy policy with the Google user data / Limited Use section (`/privacy#google-user-data`), demo video, scope justification. No restricted scopes, so no CASA. Google Ads API: developer tokens were sunset on 9 Sep 2026; apply for Explorer then Basic access on the Cloud project (Google Ads API → Overview) | 3–10 business days (sensitive), Explorer is automatic; Basic after brand verification | Yes: up to 100 named test users; tokens expire after 7 days |
| TikTok | TikTok for Business account + Business Center | Developer registration, app with Marketing API scopes, advertiser redirect URL | **App review** of the use case | 2–5 business days | Only your own advertiser accounts |
| Stripe | Stripe account activated (business details, bank) | Connect enabled, platform profile completed, OAuth redirect | No app review; **Connect platform profile** must be complete; live mode needs the activated account | same day | Yes in test mode (`ca_` test client id + `sk_test_` key) |
| Calendly | Calendly account (any plan for OAuth apps) | developer.calendly.com app, redirect (https) | None | same day | Yes |
| Netlify | Netlify team (dedicated team for client sites recommended) | OAuth application, redirect | None | same day | Yes |
| HighLevel | Agency account (Marketplace developer account) | Private app, sub-account distribution, scopes, redirect | Public listing only: HighLevel marketplace review | same day (private) / 1–2 weeks (public) | Yes (private, install link) |
| Slack | Slack workspace admin | App with bot scopes, redirect, signing secret | Only for Slack Marketplace listing | same day / 2–6 weeks (listing) | Yes (own workspace; others after "Manage distribution") |
| Zoom (not built) | Zoom account | Marketplace OAuth app (user-managed), redirect | Marketplace review for publishing | 1–4 weeks | Yes, for your own account |
| Twilio / SMS (not built) | Twilio account, A2P 10DLC brand + campaign registration (US) or sender ID (UK) | API key (no OAuth) | **A2P 10DLC** campaign vetting | 1–3 weeks | Trial numbers only |

**Pre-launch for every provider:** public privacy policy and terms URLs on the production domain, a data-deletion page (Meta requires a URL or callback),
support email, app icon, fixed production domain (`OPERATOR_PUBLIC_URL`, not a changing tunnel) registered as the only redirect host.

## Redirect aliases and collected credential names (10 Nov 2026)

- The providers wired before 10 Nov (Google, TikTok Ads, Stripe Connect, Netlify, Calendly, Slack, Meta) keep the redirect URI already registered in their consoles: `{OPERATOR_PUBLIC_URL}/api/oauth/callback/{provider}` (Meta: `/api/assistant/meta/oauth/callback`).
- Every provider added after them registers `https://mbangai.com/oauth/{provider}/callback`. Pretty aliases also route to the same handler: `/oauth/crm/callback` (HighLevel), `/oauth/meta/callback` (Meta), and `GET /oauth/{provider}/start`.
- `/oauth/tiktok/callback` belongs to **TikTok Content Posting** (`tiktok_content`, Login Kit app), never TikTok Ads. TikTok Ads stays on `/api/oauth/callback/tiktok`. Until `tiktok_content` is wired, that path answers 404.
- No HighLevel redirect URI contains `ghl` or `highlevel`.
- Credentials: the code reads the canonical `OPERATOR_*` name first, then the collected name (for example `GHL_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_ID`, `STRIPE_SECRET_KEY`, `MICROSOFT_CLIENT_SECRET_VALUE_TEXT`). The full map is `ENV_ALIAS` in `operator_ai/oauth_connect.py`. Setup cards always name the canonical `OPERATOR_*` variable. `MICROSOFT_CLIENT_SECRET_ID` is never read: it is Azure's secret object id, not the secret.
- Production on Render: `OPERATOR_PUBLIC_URL=https://mbangai.com`, `OPERATOR_ALLOWED_HOSTS` including `mbangai.com`, `OPERATOR_TRUST_PROXY=1`.

## Microsoft 365 (`microsoft`: Outlook mail, Outlook calendar, OneDrive/SharePoint, Teams)

- **Redirect URI to register** (Azure portal → App registrations → Authentication → Web): `https://mbangai.com/oauth/microsoft/callback`.
- **Env:** `OPERATOR_MICROSOFT_CLIENT_ID`, `OPERATOR_MICROSOFT_CLIENT_SECRET` (collected names `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET_VALUE_TEXT` / `MICROSOFT_CLIENT_SECRET_VALUE` also work; `MICROSOFT_CLIENT_SECRET_ID` is the secret's object id and is never read). Optional `OPERATOR_MICROSOFT_TENANT` (default `common`).
- **One app, four areas, each its own consent:** `microsoft_mail` (Mail.ReadWrite, Mail.Send, MailboxSettings.ReadWrite), `microsoft_calendar` (Calendars.ReadWrite, OnlineMeetings.ReadWrite), `microsoft_files` (Files.ReadWrite.All, Sites.ReadWrite.All), `microsoft_teams` (Chat.ReadWrite, ChannelMessage.Send, OnlineMeetings.ReadWrite, Team.ReadBasic.All). Every area also asks for openid, profile, email, offline_access, User.Read. Add these as delegated Graph permissions on the app.
- **Actions:** send mail (send gate), save draft (write gate); create event with attendees and an optional Teams link, cancel event (send gate); upload a file, create a sharing link (write gate); post to a Teams channel or chat (send gate). Authorization-code with PKCE; access tokens refresh before use.
- **Disconnect** clears the vault here only. It does not call Graph `revokeSignInSessions`, because that signs the person out of every Microsoft app. To remove access fully: myapps.microsoft.com, or the tenant admin's Enterprise applications.
- **Before other businesses can connect:** publisher verification. Work tenants often need admin consent first: `https://login.microsoftonline.com/{tenant}/adminconsent?client_id=<app id>`. Microsoft Advertising is not part of this connector.

## Notion (`notion`)

- **Redirect URI to register** (notion.so/my-integrations → public integration → OAuth domain and URIs): `https://mbangai.com/oauth/notion/callback`.
- **Env:** `OPERATOR_NOTION_CLIENT_ID`, `OPERATOR_NOTION_CLIENT_SECRET` (collected `NOTION_CLIENT_ID` / `NOTION_CLIENT_SECRET` also work). Optional `OPERATOR_NOTION_VERSION` (default `2022-06-28`; verify the current version before go-live).
- **Capabilities** are set on the integration, not as scopes: tick read content, insert content and update content. The token exchange uses HTTP Basic with a JSON body.
- **Actions:** create a page under a shared page or a row in a shared database, append text (write gate); query a shared database (read only).
- The member must share each target page or database with the integration (Share → Connections). Notion tokens don't expire today, so no refresh is invented; if Notion returns a refresh token it is kept and used.

## Airtable

1. Go to https://airtable.com/create/oauth and register an integration.
2. Redirect URL: `https://<your-domain>/oauth/airtable/callback`.
3. Scopes: `data.records:read`, `data.records:write`, `data.recordComments:read`, `data.recordComments:write`, `schema.bases:read`, `schema.bases:write`, `user.email:read`.
4. Generate a client secret, so the token exchange uses HTTP Basic auth. PKCE (S256) is always sent.
5. Set `OPERATOR_AIRTABLE_CLIENT_ID` and `OPERATOR_AIRTABLE_CLIENT_SECRET` in Render.

Access tokens last about an hour. They refresh automatically, and each refresh issues a new refresh token.
The `airtable` area offers `list_bases` (read) and `create_records` / `update_records` / `upsert_records` (write gate, at most 10 rows per call), plus `create_table` / `create_field` (write gate, needs `schema.bases:write`).
To disconnect, remove the integration under Airtable account > Integrations.

## ClickUp

1. In ClickUp, go to Settings > Apps > Create new app.
2. Redirect URL: `https://<your-domain>/oauth/clickup/callback`. ClickUp matches on the domain.
3. Set `OPERATOR_CLICKUP_CLIENT_ID` and `OPERATOR_CLICKUP_CLIENT_SECRET` in Render.

ClickUp has no scopes: the user picks which workspaces to share on the consent screen. Tokens don't expire, so there is no refresh.
The `clickup` area offers `list_workspaces` (read) and `create_task` / `update_task` (status, assignees) / `comment` / `create_list` (write gate). Calls send `Authorization: Bearer <token>`.
To disconnect, remove MBang AI under ClickUp Settings > Apps.

## Asana

1. Go to https://app.asana.com/0/my-apps and create an app.
2. Under OAuth, add the redirect URL `https://<your-domain>/oauth/asana/callback`.
3. Under OAuth > Permission scopes, pick ONE of these (Asana refuses with `forbidden_scopes` if the app and MBang AI disagree):
   - **Granular (default):** turn Full permissions OFF and tick `tasks:read`, `tasks:write`, `projects:read`, `projects:write`, `workspaces:read`, `users:read`, `stories:write`. Save.
   - **Full permissions:** turn Full permissions ON, then set `OPERATOR_ASANA_SCOPES=default` in Render so MBang AI sends `scope=default`.
   `OPERATOR_ASANA_SCOPES` (space- or comma-separated) can also narrow or change the list.
4. Set `OPERATOR_ASANA_CLIENT_ID` and `OPERATOR_ASANA_CLIENT_SECRET` in Render.

PKCE (S256) is always sent. Access tokens last an hour and refresh automatically; Asana keeps the same refresh token.
The `asana` area offers `list_workspaces` (read) and `create_task` / `update_task` / `comment` / `create_project` (write gate).
Disconnect revokes the grant at Asana (`/-/oauth_revoke`).

## Dropbox

1. Go to https://www.dropbox.com/developers/apps and create an app with Scoped access and Full Dropbox (or App folder, if you only need that).
2. Under Permissions, tick `account_info.read`, `files.metadata.read`, `files.metadata.write`, `files.content.read`, `files.content.write`, `sharing.read` and `sharing.write`, then submit.
3. Under OAuth 2, add the redirect URI `https://<your-domain>/oauth/dropbox/callback`.
4. Set `OPERATOR_DROPBOX_APP_KEY` and `OPERATOR_DROPBOX_APP_SECRET` in Render (or the collected `DROPBOX_APP_KEY` / `DROPBOX_APP_SECRET`).

Connect asks for offline access (`token_access_type=offline`) with PKCE. Access tokens last 4 hours and refresh automatically.
The `dropbox` area offers `list_folder` (read) and `upload` / `share_link` (write gate). Uploads never overwrite: Dropbox renames on conflict. Shared links are view-only.
Disconnect revokes the token at Dropbox.

## monday.com

1. In monday.com, go to Developers > Build app, create an app, and open OAuth.
2. Tick these scopes: `me:read`, `boards:read`, `boards:write`, `updates:write`. Connect requests exactly these; a grant wider than that is refused and nothing is stored.
3. Add the redirect URL `https://<your-domain>/oauth/monday/callback`.
4. Set `OPERATOR_MONDAY_CLIENT_ID` and `OPERATOR_MONDAY_CLIENT_SECRET` in Render.

Tokens don't expire, so there is no refresh. All calls go through the GraphQL API at `https://api.monday.com/v2`, with user values passed as variables.
The `monday` area offers `list_boards` (read) and `create_item` / `change_columns` / `add_update` (write gate).
To disconnect, uninstall the app in monday.com (Administration > Apps).

## Mailchimp

1. Go to Mailchimp > Account > Extras > Registered apps and register an app.
2. Redirect URI: `https://<your-domain>/oauth/mailchimp/callback`.
3. Set `OPERATOR_MAILCHIMP_CLIENT_ID` and `OPERATOR_MAILCHIMP_CLIENT_SECRET` in Render.

Mailchimp OAuth has no scopes (it grants full account access), and tokens don't expire. After the exchange, MBang AI reads `https://login.mailchimp.com/oauth2/metadata` and stores the account's data centre (`dc`, for example `us6`). Every call then goes to `https://{dc}.api.mailchimp.com/3.0`. A malformed `dc` is refused and nothing is stored.
The `mailchimp` area offers:
- `list_audiences` (read)
- `upsert_member` (write gate): new contacts are `pending`, so they get double opt-in, unless `consent: true` is passed.
- `create_campaign` (write gate): makes a draft with HTML content.
- `send_campaign` (send gate).

Sending real campaigns needs a verified sending domain in the member's Mailchimp account. Consent and compliance stay with the member.
To disconnect, remove MBang AI under the member's Mailchimp Profile > Extras > Connected sites.

## Klaviyo

1. In Klaviyo, go to Settings > Integrations > Manage apps (developer app) and create an OAuth app.
2. Redirect URL: `https://<your-domain>/oauth/klaviyo/callback`.
3. Scopes requested: `accounts:read`, `lists:read/write`, `profiles:read/write`, `subscriptions:read/write`, `campaigns:read/write`, `templates:read/write`, `flows:read/write`, `metrics:read` and `events:write`. Check these against Klaviyo's current catalogue.
4. Set `OPERATOR_KLAVIYO_CLIENT_ID` and `OPERATOR_KLAVIYO_CLIENT_SECRET` in Render.
5. Optional: set `OPERATOR_KLAVIYO_REVISION` to pin the API revision header (default `2025-07-15`). Check it against Klaviyo's changelog.

PKCE (S256) is always sent, and the token endpoint uses HTTP Basic. Access tokens last an hour and refresh automatically. Disconnect revokes the refresh token at Klaviyo.
The `klaviyo` area offers:
- `list_lists` (read)
- Write gate:
  - `upsert_profile`
  - `add_to_list`
  - `subscribe`, which is refused unless `consent: true` is passed
  - `unsubscribe`
  - `create_campaign`
- Send gate:
  - `send_campaign`
  - `trigger_flow_event`, which records a metric so an existing flow picks the profile up. MBang AI never designs flows.

## Typeform

1. In Typeform, go to Account > Developer apps and register an app.
2. Redirect URI: `https://<your-domain>/oauth/typeform/callback`.
3. Set `OPERATOR_TYPEFORM_CLIENT_ID` and `OPERATOR_TYPEFORM_CLIENT_SECRET` in Render. Only the secret has been collected so far, so Connect shows the setup card (HTTP 409, missing `OPERATOR_TYPEFORM_CLIENT_ID`) until the client ID is added.

Scopes: `offline`, `accounts:read`, `forms:read/write`, `responses:read`, `webhooks:read/write`, `workspaces:read` and `images:read/write`. Check these against Typeform's catalogue. `offline` gets a refresh token, and access tokens (about a week) refresh automatically.
The `typeform` area offers:
- Read:
  - `list_forms`
  - `read_responses`
- Write gate:
  - `create_form`, which pushes a form built in MBang AI.
  - `add_fields`, which reads the form and puts it back with the new fields appended.
  - `register_webhook`, HTTPS only.

## Kit (ConvertKit)

1. Go to developers.kit.com and create an OAuth app. The collected app is a "Secure" app, so PKCE is not required.
2. Redirect URI: `https://<your-domain>/oauth/kit/callback`. It must be HTTPS, so local development needs an HTTPS tunnel.
3. Set `OPERATOR_KIT_CLIENT_ID` and `OPERATOR_KIT_CLIENT_SECRET` in Render (or the collected `KIT_OAUTH_CLIENT_ID` / `KIT_OAUTH_CLIENT_SECRET`).
4. The pretty start link `https://<your-domain>/oauth/kit/start` sends the signed-in member straight to Kit's consent screen.

The scope is `public`, which covers subscribers, tags and broadcasts on API v4 (`https://api.kit.com/v4`). Access tokens refresh automatically.
The `kit` area offers:
- `list_tags` (read)
- Write gate:
  - `upsert_subscriber`
  - `tag_subscriber`
  - `create_broadcast`, a draft with no send time, so nothing goes out.
- Send gate:
  - `send_broadcast`, which sets the send time to now.

## Close (CRM)

1. In Close, go to Settings > Developer > OAuth Apps and create an app.
2. Redirect URI: `https://<your-domain>/oauth/close/callback`.
3. Set `OPERATOR_CLOSE_CLIENT_ID` and `OPERATOR_CLOSE_CLIENT_SECRET` in Render (or the collected `CLOSE_OAUTH_CLIENT_ID` / `CLOSE_OAUTH_CLIENT_SECRET`).

Scopes are `all.full_access` and `offline_access`, which are Close's OAuth scopes; check them against Close's docs. Access tokens last an hour and refresh automatically, and each refresh issues a new refresh token.
The `close` area (module `close_crm`) offers:
- `find_leads` (read)
- Write gate:
  - `create_lead`, with a first contact
  - `update_lead`
  - `create_contact`
  - `create_opportunity`: the value is in main currency units and is sent in cents.
  - `log_call`
- Send gate:
  - `send_email` and `send_sms`: both are created with status `outbox`, so Close sends them from the member's own mailbox or number.

Placing live dials stays in Close's own dialer; the API only logs calls.

## Salesforce

1. In Salesforce Setup, open App Manager and create a Connected App (or an External Client App) with OAuth enabled.
2. Callback URL: `https://<your-domain>/oauth/salesforce/callback`. Turn on "Require PKCE".
3. OAuth scopes: `api`, `refresh_token, offline_access` and `id`. Don't add `full`; the member's profile and permission sets decide object access.
4. Set `OPERATOR_SALESFORCE_CONSUMER_KEY` and `OPERATOR_SALESFORCE_CONSUMER_SECRET` in Render (aliases: `OPERATOR_SALESFORCE_CLIENT_ID` / `_CLIENT_SECRET`, `SALESFORCE_CONSUMER_KEY` / `_SECRET`).
5. Optional:
   - `OPERATOR_SALESFORCE_MODE=sandbox` signs in at `test.salesforce.com` instead of `login.salesforce.com`.
   - `OPERATOR_SALESFORCE_API_VERSION` pins the API version (default `v62.0`). Check it against your org.

Connect sends PKCE (S256) and `prompt=consent`. MBang AI stores the org's `instance_url`, which must be an `https://*.salesforce.com` or `*.force.com` origin (anything else is refused and nothing is stored). Every call goes to `{instance_url}/services/data/{version}/`. Access tokens refresh automatically; Salesforce keeps the same refresh token. Disconnect revokes the token.
The `salesforce` area offers:
- `query` (read): SOQL SELECT only.
- Write gate:
  - `create_record` and `update_record`, for Contact, Lead, Account, Opportunity, Task or Event.
- Send gate:
  - `run_flow`, which invokes an existing autolaunched Flow by API name.

MBang AI never authors Flows or Apex.

## Pipedrive

1. In Pipedrive's Developer Hub, create an app.
2. Callback URL: `https://<your-domain>/oauth/pipedrive/callback`.
3. Under scopes, tick full access for Deals, Contacts (persons and organizations) and Activities, plus Products if needed. Pipedrive takes scopes from the app, so Connect doesn't send any.
4. Set `OPERATOR_PIPEDRIVE_CLIENT_ID` and `OPERATOR_PIPEDRIVE_CLIENT_SECRET` in Render.

The token endpoint uses HTTP Basic. MBang AI stores the company's `api_domain`, which must be an `https://*.pipedrive.com` origin (anything else is refused and nothing is stored). Every call goes to `{api_domain}/api/v1`. Access tokens refresh automatically.
The `pipedrive` area offers:
- `find` (read): item search across persons, organizations and deals.
- Write gate:
  - `create` and `update`, for kind `person`, `organization`, `deal` or `activity`.

## Keap (Infusionsoft)

1. At keys.developer.keap.com, create an app.
2. Redirect URI: `https://<your-domain>/oauth/keap/callback`.
3. Set `OPERATOR_KEAP_CLIENT_ID` and `OPERATOR_KEAP_CLIENT_SECRET` in Render (aliases `KEAP_CLIENT_ID` / `KEAP_CLIENT_SECRET`). `OPERATOR_KEAP_APP_ID` is optional. The collected client ID and secret are marked NEEDS-VERIFY: re-check them before go-live.

The scope is `full`, Keap's only OAuth scope. Keap echoes it as `full|<app>.infusionsoft.com`; MBang AI accepts that and records the app host. Access tokens last a day and refresh automatically. Refresh uses HTTP Basic, and each refresh issues a new refresh token.
The `keap` area offers:
- `find_contacts` (read)
- Write gate:
  - `upsert_contact`, matched on email
  - `create_order`, which records an order and charges no card
  - `create_appointment`
- Send gate:
  - `apply_tag`, because a tag can start a Keap campaign sequence.

## ActiveCampaign (non-OAuth: paste API URL + API key)

ActiveCampaign isn't a platform OAuth connection, so there is no Connect button. Each member opens ActiveCampaign Settings > Developer, copies the API URL (for example `https://<account>.api-us1.com`) and API key, and pastes both on the ActiveCampaign card. The test hook calls `GET {api_url}/api/3/users/me` with the `Api-Token` header.
The API URL must be an `https://<account>.api-usN.com` or `https://<account>.activehosted.com` origin; anything else is refused before a call is made.
The owner's collected `OPERATOR_ACTIVECAMPAIGN_API_URL` / `OPERATOR_ACTIVECAMPAIGN_API_KEY` are for the owner workspace only and are never a default for other tenants. They are not prefilled automatically; paste them on the owner's card.
The `activecampaign` area offers:
- `find_contact` (read)
- Write gate:
  - `upsert_contact` (`contact/sync`)
  - `add_to_list`, only for people who opted in.
- Send gate:
  - `enrol_automation`, which adds a contact to an existing automation.

Designing new automations and creating or sending campaigns stay in ActiveCampaign's editor, because the v3 API doesn't support building them.

## ClickFunnels (2.0)

**NEEDS-VERIFY:** check the OAuth endpoints and API paths against developers.myclickfunnels.com before go-live. If they differ, set `OPERATOR_CLICKFUNNELS_AUTHORIZE_URL` / `OPERATOR_CLICKFUNNELS_TOKEN_URL` (HTTPS only) without a code change.

1. Create an OAuth app in the ClickFunnels developer portal.
2. Redirect URI: `https://<your-domain>/oauth/clickfunnels/callback`.
3. Set `OPERATOR_CLICKFUNNELS_CLIENT_ID` and `OPERATOR_CLICKFUNNELS_CLIENT_SECRET` in Render. Both collected values are NEEDS-VERIFY.
4. After Connect, the member pastes their team URL (`https://<team>.myclickfunnels.com`) and numeric workspace id on the card. A reconnect keeps both.

No scopes are requested. There is no documented who-am-I endpoint, so the card's test reads the pasted workspace instead.
The `clickfunnels` area offers:
- `list_contacts` (read)
- Write gate:
  - `upsert_contact`
- Send gate:
  - `apply_tag`, because a tag can start a workflow.

The public API can't publish a brand-new funnel; funnels are built in ClickFunnels.

## Discord (OAuth + platform bot)

1. In the Discord Developer Portal, open the MBang AI application, then **OAuth2**. Add the redirect `https://mbangai.com/oauth/discord/callback`.
2. Under **Bot**, create the bot and copy its token. Leave every privileged intent off (none is needed).
3. Set `OPERATOR_DISCORD_CLIENT_ID` and `OPERATOR_DISCORD_CLIENT_SECRET` in Render. Set `OPERATOR_DISCORD_BOT_TOKEN` too; it is a platform credential and is never copied into a member's vault.

Connect asks for `identify guilds bot applications.commands`. It also sends a `permissions` bitfield covering View Channel, Send Messages, Manage Messages, Embed Links, Attach Files, Read Message History, Add Reactions and Use Application Commands. Nothing administrative is requested. The member picks one of their servers and the bot joins it.

The vault stores the server id and name. A grant without a server is never "ready", so the member must reconnect and pick a server.

Refresh uses the stored refresh token (Basic client auth). Disconnect revokes the token at Discord. Removing the bot from the server is done in Discord.

The `community_discord` area offers:
- `list_channels` (read)
- Write gate:
  - `create_text_channel`
- Send gate:
  - `post_message`, posted as the bot.

Every channel action first checks that the channel belongs to the member's own connected server. Mentions are off: no @everyone, role or user pings. Without the bot token, the card says so and nothing is called.

## Pinterest (organic + ads)

1. In developers.pinterest.com, open the app and add the redirect `https://mbangai.com/oauth/pinterest/callback`.
2. Set `OPERATOR_PINTEREST_APP_ID` and `OPERATOR_PINTEREST_APP_SECRET` in Render.

One app backs two cards. Each card has its own grant:
- The `pinterest` card asks for `user_accounts:read boards:read boards:write pins:read pins:write`.
- The `pinterest_ads` card asks for `user_accounts:read ads:read ads:write`. The member pastes their ad account id on it.

Connect uses PKCE. The token exchange and refresh use Basic auth. A grant wider than the card asked for is refused, and nothing is stored.

The `pinterest` card offers:
- `list_boards` (read)
- Write gate:
  - `create_board`
- Send gate:
  - `create_pin`, because a pin is public the moment it exists.

The `pinterest_ads` card offers:
- `list_campaigns` (read)
- Change gate:
  - `pause_campaign`
- Spend gate:
  - `set_daily_cap`, at the exact increase shown.

Ads scopes need a Pinterest business account and app review before outside advertisers can connect. `daily_spend_cap` is in micro-currency; check it at go-live.

## LinkedIn (member posts + ads)

1. In the LinkedIn developer portal (Auth tab), add the redirect `https://mbangai.com/oauth/linkedin/callback`.
2. Set `OPERATOR_LINKEDIN_CLIENT_ID` and `OPERATOR_LINKEDIN_CLIENT_SECRET` in Render. Re-confirm the secret before go-live.
3. Optional: `OPERATOR_LINKEDIN_VERSION`, the REST version header (default `202510`; verify).

One app backs two cards, each with its own grant:
- `linkedin` asks for `openid profile email w_member_social`.
  - It adds `w_organization_social r_organization_social` only after you tick them on the app and set `OPERATOR_LINKEDIN_ORG_SCOPES=1`.
- `linkedin_ads` asks for `openid profile email r_ads r_ads_reporting rw_ads`. The member pastes their ad account id on it.

Card operations:
- `post` (send gate): posts as the member. Posting as a Page without the Page scope gives a clear "Page permission" error.
- `list_campaigns` (read).
- `pause_campaign` (change gate).
- `set_daily_budget` (spend gate).

Most apps get no refresh token. When the roughly 60-day token expires, the card asks the member to reconnect; no refresh is attempted.

Ads, and usually Page posting, need LinkedIn Marketing Developer Platform approval before outside members can use them.

## PayPal (sandbox by default)

1. In the PayPal developer dashboard, create a **sandbox** REST app. Enable "Log in with PayPal" with the return URL `https://mbangai.com/oauth/paypal/callback`, and tick email plus the PayPal account attributes.
2. Set `OPERATOR_PAYPAL_CLIENT_ID` and `OPERATOR_PAYPAL_CLIENT_SECRET` in Render (sandbox keys).
3. Leave `OPERATOR_PAYPAL_MODE` unset (sandbox). Set it to `live` only with live keys and only after the go-live review. It switches both the login host and the API host.

Connect is "Log in with PayPal". It records which PayPal merchant the member is (payer id → `merchant_id`) and their email; it does not by itself grant access to that merchant's money.

Card operations use the platform app token plus a `PayPal-Auth-Assertion` naming the member's merchant id:
- `create_order` (write gate): nothing is charged until a buyer approves and the order is captured.
- `capture_order` (spend gate, money = the amount).
- `create_payout` (spend gate, money = the amount). Needs Payouts enabled on the platform app.
- `create_invoice` (send gate): creates the invoice and sends it to the customer.

**Partner onboarding required.** PayPal only honours the auth assertion after the merchant grants MBang AI third-party permissions through PayPal Partner Referrals. Until then PayPal answers `PERMISSION_DENIED` and the action fails with that reason. Applying for Partner Referrals is an owner step with PayPal.

## Square (sandbox by default)

1. In the Square Developer console, register both redirect URLs on the app: `https://mbangai.com/oauth/square/callback` and, for local testing, `http://localhost:8850/oauth/square/callback`.
2. Set the sandbox keys in Render: `OPERATOR_SQUARE_SANDBOX_APP_ID` and `OPERATOR_SQUARE_SANDBOX_SECRET`.
3. For production later, set `OPERATOR_SQUARE_PROD_APP_ID` and `OPERATOR_SQUARE_PROD_SECRET`, then `OPERATOR_SQUARE_MODE=live`. The mode switches the hosts and the keys together; live never falls back to the sandbox keys. Re-confirm both secrets before go-live.
4. Optional: `OPERATOR_SQUARE_VERSION`, the `Square-Version` header (default `2025-10-16`; verify).

Connect asks for: `MERCHANT_PROFILE_READ PAYMENTS_READ PAYMENTS_WRITE ORDERS_READ ORDERS_WRITE CUSTOMERS_READ CUSTOMERS_WRITE INVOICES_READ INVOICES_WRITE ITEMS_READ ITEMS_WRITE`. It stores the merchant id and, when the seller has exactly one active location, the location id. Tokens refresh automatically (Square issues refresh tokens). Disconnect revokes at Square.

Card operations (each write carries an idempotency key from the approval, so a retry can't create or refund twice):
- `create_payment_link` (write gate): nothing is charged until someone pays.
- `create_customer` (write gate).
- `create_invoice` (send gate): creates an order and an invoice, then publishes it so Square emails the customer.
- `refund_payment` (spend gate, money = the amount).

## Whop (OAuth 2.1 + PKCE)

1. In the Whop developer dashboard, add the redirect `https://mbangai.com/oauth/whop/callback` to the app.
2. Set `OPERATOR_WHOP_CLIENT_ID` (`app_...`) and `OPERATOR_WHOP_CLIENT_SECRET` in Render. Re-confirm the secret before go-live.
3. Tick these permissions on the app: `openid profile email member:basic:read membership:cancel access_pass:create access_pass:update plan:create checkout_configuration:create checkout_configuration:basic:read company:basic:read access_pass:basic:read payment:basic:read`. The last three (t947u) let MBang AI find the member's own business after sign-in and read their products and payments. The permission names are NEEDS-VERIFY against the app's "View available scopes" list. If they differ, set `OPERATOR_WHOP_SCOPES` (space-separated) to the exact list.
4. Optional: `OPERATOR_WHOP_MODE=sandbox` points login and API at `sandbox-api.whop.com`. Sandbox needs its own sandbox app and keys; the environments share nothing.

The token acts as the member who approved MBang AI, limited to what that member can do in their company. After connecting, MBang AI finds the member's business itself (`GET /accounts`, API version 2026-12-04-3): one business is saved, several show a picker on the card, none or an error says so in plain words. Nobody pastes a `biz_` id (a hidden "Advanced" field remains as a fallback). Reconnecting keeps the chosen business while it is still theirs. A member who connected before t947u presses Reconnect once to grant the three new read permissions. Access tokens last an hour and refresh automatically; refresh tokens rotate on each use. Disconnect revokes the refresh token at Whop.

Card operations (writes carry an `Idempotency-Key` from the approval):
- `list_memberships` (read).
- `create_product` (write gate).
- `create_checkout` (write gate): a one-time or recurring checkout link. Money only moves when a buyer pays.
- `cancel_membership` (change gate): at period end by default, or immediately.

**Limitation:** Whop's public API has no app-initiated "charge this customer now" call, so there is no direct charge action. Payments go through checkout links.

## QuickBooks Online (Intuit)

1. In the Intuit developer portal, add the redirect `https://mbangai.com/oauth/quickbooks/callback` under the app's Keys & credentials.
2. Set `OPERATOR_QUICKBOOKS_CLIENT_ID` and `OPERATOR_QUICKBOOKS_CLIENT_SECRET` in Render. Both are NEEDS-VERIFY.
3. Leave `OPERATOR_QUICKBOOKS_MODE` unset (sandbox). Set it to `live` only at go-live. The mode picks the API host: `sandbox-quickbooks.api.intuit.com` or `quickbooks.api.intuit.com`.
   - Intuit issues separate development and production keys. Only one pair was collected, so a production key pair (after Intuit's app assessment) may be needed for live.

Connect asks for `com.intuit.quickbooks.accounting`. Intuit sends the company id (`realmId`) with the code; it is stored, and a callback without one stores nothing. The company name comes from CompanyInfo.

Tokens:
- Access tokens last an hour and refresh automatically.
- Refresh tokens rotate; the newest is kept.
- Disconnect revokes at `developer.api.intuit.com/v2/oauth2/tokens/revoke`.

Card operations (every write sends Intuit's `requestid` from the approval, so a retry returns the first result):
- `create_customer`, `create_item`, `create_invoice` (not emailed), `record_payment` (bookkeeping only, no money moves), `create_expense`: write gate.
- `send_invoice`: send gate (emails the customer).

Payments scope (QuickBooks Payments) is not requested. Add it only if the Intuit app has Payments enabled.

## Xero (OAuth 2.0 + PKCE)

1. In the Xero developer portal (My Apps), add the redirect `https://mbangai.com/oauth/xero/callback`.
2. Set `OPERATOR_XERO_CLIENT_ID` and `OPERATOR_XERO_CLIENT_SECRET` in Render. Re-confirm the secret before go-live.
3. Scopes:
   - Default: `offline_access openid profile email accounting.invoices accounting.payments accounting.banktransactions accounting.contacts accounting.settings`.
   - These are Xero's granular scopes. Apps created on or after 2 March 2026 reject the old `accounting.transactions`.
   - For an older app, or if Xero's catalogue changes, set `OPERATOR_XERO_SCOPES` (space-separated).

After connecting, MBang AI reads `api.xero.com/connections`:
- One organisation fills in the tenant id.
- Several organisations are listed on the card, and the member pastes the tenant id of the one to use. A reconnect keeps the pick if it is still allowed.

Every Accounting API call sends `Xero-tenant-id`. Access tokens last 30 minutes and refresh automatically; refresh tokens rotate. Disconnect revokes at `identity.xero.com/connect/revocation`.

Card operations (writes carry an `Idempotency-Key` from the approval):
- Write gate:
  - `create_contact`
  - `create_invoice`: a draft unless `authorise` is set; never emailed.
  - `record_payment`: bookkeeping only.
  - `create_bank_transaction`: SPEND or RECEIVE.
- Send gate: `email_invoice`, where Xero emails an authorised invoice.

## Canva (Connect API, PKCE)

1. In the Canva Developer Portal (Your integrations), add the redirect `https://mbangai.com/oauth/canva/callback`. For local testing also add `http://127.0.0.1:<port>/oauth/canva/callback`; Canva rejects `localhost`, so set `OPERATOR_PUBLIC_URL=http://127.0.0.1:<port>` locally.
2. Set `OPERATOR_CANVA_CLIENT_ID` and `OPERATOR_CANVA_CLIENT_SECRET` in Render. The secret is NEEDS-VERIFY.
3. Under Scopes on the integration, enable every one of these (Canva answers `invalid_scope: Requested scopes are not allowed for this client` for any scope that isn't enabled): `design:content:read design:content:write design:meta:read asset:read asset:write profile:read`. The two brand-template scopes (`brandtemplate:content:read`, `brandtemplate:meta:read`) are Canva Enterprise only, so they are not asked for unless `OPERATOR_CANVA_BRAND_TEMPLATES=1` is set (enable them on the integration first). `OPERATOR_CANVA_SCOPES` (space-separated) replaces the list outright.

Tokens last about 4 hours and refresh automatically. Disconnect revokes at Canva.

Card operations:
- `list_brand_templates` (read).
- `create_design` (write): doc, whiteboard or presentation.
- `autofill_template` (write): fills a brand template's text fields into a new design.
- `upload_asset_from_url` (write).
- `export_design` (write): PDF, PNG, JPG, MP4, GIF or PPTX.
- `job_status` (read).

Autofill, upload and export are async jobs: the action returns a job id, and `job_status` reads back the design link or export URLs. Everything stays private in the member's Canva account.

**Limitation:** brand templates and autofill need a Canva Enterprise team. On other plans Canva answers 403, and the card says Enterprise is needed.

## Vimeo

1. In the Vimeo developer app, add the callback `https://mbangai.com/oauth/vimeo/callback` and request upload access for the app.
2. Set `OPERATOR_VIMEO_CLIENT_ID` and `OPERATOR_VIMEO_CLIENT_SECRET` in Render. The secret is NEEDS-VERIFY.

Connect asks for `public private edit upload delete interact`. Vimeo tokens don't expire, so there is no refresh. Disconnect revokes with `DELETE /tokens`.

Card operations:
- `list_videos` (read).
- `upload_video` (write): Vimeo pulls the file from a public https link, and the video starts **private**.
- `edit_video` (write).
- `create_folder` (write).
- `publish_video` (send gate): makes the video public.
- `delete_video` (change gate): can't be undone.

## TikTok Content Posting (`tiktok_content`, organic posts; separate from TikTok Ads)

1. The Login Kit + Content Posting app already has the redirect `https://mbangai.com/oauth/tiktok/callback`. That path always routes to `tiktok_content`; TikTok Ads keeps `/api/oauth/callback/tiktok`.
2. Sandbox (default, `OPERATOR_TIKTOK_CONTENT_MODE` unset or `sandbox`): set `OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY` and `OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET` from the app's Sandbox tab. Without them, Connect answers 409.
3. Production (only after TikTok approves the app): set `OPERATOR_TIKTOK_CONTENT_CLIENT_KEY` and `OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET`, then `OPERATOR_TIKTOK_CONTENT_MODE=production`. Production never falls back to the sandbox keys.
4. In the app, verify the URL prefix or domain that videos are served from. Content Posting pulls videos only from verified prefixes (`PULL_FROM_URL`).

Connect asks for `user.info.basic,user.info.profile,user.info.stats,video.list,video.upload,video.publish` (comma-separated, sent as `client_key`). Access tokens last 24 hours and refresh automatically. Disconnect revokes at TikTok.

Card operations:
- `list_videos` (read).
- `post_status` (read).
- `send_to_inbox` (send gate): the video lands in the member's TikTok inbox as a draft.
- `direct_post` (send gate): reads `creator_info` first and refuses any privacy level TikTok doesn't allow.

**Production is not approved yet.** Until TikTok's app review passes, Direct Post can only post `SELF_ONLY` (private). To go live:
1. Record a demo of connect + post on mbangai.com.
2. Submit it in App review (about 1–2 weeks).
3. Keep any TikTok domain-verification TXT record in Render DNS.

## Figma (OAuth 2 + PKCE)

1. In the Figma developer app settings, add the redirect `https://mbangai.com/oauth/figma/callback` and tick the scopes below.
   Figma sends a signed-out person to its normal login page first (that is expected). A draft app only works for the app's owner and plan admins, so sign in to Figma as one of them, or press *Publish* (private, for the team) on the app's last page, before testing.
2. Set `OPERATOR_FIGMA_CLIENT_ID` and `OPERATOR_FIGMA_CLIENT_SECRET` in Render. Both are NEEDS-VERIFY.

Connect asks for `current_user:read file_content:read file_metadata:read file_comments:read file_comments:write file_dev_resources:read file_dev_resources:write`. These are Figma's granular scopes; `files:read` and `file_read` are deprecated.

Tokens:
- Access tokens last 90 days.
- Refresh uses `api.figma.com/v1/oauth/refresh`, and the refresh token is reused.
- Figma has no revoke API. To remove access fully, remove the app in Figma's settings.

Card operations:
- `get_file` (read).
- `export_nodes` (read): Figma returns temporary image links.
- `post_comment` (send gate): collaborators are notified.
- `add_dev_resource` (write gate): attaches a link to a node.

**Limitation:** Figma's REST API cannot draw or generate design content. MBang AI does not claim it can build a Figma file; use Canva for "build and push out". Writing variables and duplicating files are Enterprise-only and not requested.

## Commas (formerly FanBasis)

MBang's platform billing integration supports hosted checkout and signed payment events. Follow [Commas checkout and fulfilment](COMMAS_BILLING.md) for setup, test procedures and recovery. It operates separately from client CRM and payment connections.

### CRM agency sign-in

Use **Connect** for a single location. **Connect an agency** additionally requests
`oauth.readonly` and `oauth.write` for the installation lookup and sub-account token
exchange. Enable these permissions on the HighLevel app before using the agency option.
Keep the registered callback at `https://mbangai.com/oauth/crm/callback`.

A company grant is exchanged at `POST /oauth/locationToken`. The saved account must
pass a separate `GET /locations/{id}` read using the location credential. When several
locations qualify, the workspace owner has ten minutes to select one. Starting a new
sign-in invalidates the previous choice. Neither agency credential becomes the
workspace's active CRM token.

For platform tests, `OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID` can select one of
the existing approved sandboxes during an agency exchange. It cannot extend the
allowlist, override a provider's explicit list or affect a regular customer workspace.
If the provider refuses agency access, use the selected location's private
integration with location read permission and the permissions the workspace needs.
