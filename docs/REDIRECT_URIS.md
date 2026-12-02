# Redirect URIs to register (10 Nov 2026)

One row per provider. Register the exact URI (no trailing slash, no query) in the console page shown, and tick the scopes listed.

| Provider | Console page | Exact redirect URI | Scopes to tick |
|---|---|---|---|
| Google | Google Cloud console > APIs & Services > Credentials > OAuth client | `https://mbangai.com/api/oauth/callback/google` | https://www.googleapis.com/auth/adwords openid email; https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.freebusy openid email; https://www.googleapis.com/auth/spreadsheets openid email; https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.metadata openid email |
| TikTok for Business | TikTok for Business > Marketing API app | `https://mbangai.com/api/oauth/callback/tiktok` | set in the TikTok for Business app |
| Stripe | Stripe dashboard > Connect > Settings > Redirects | `https://mbangai.com/api/oauth/callback/stripe` | read_write |
| Netlify | Netlify > User settings > Applications > OAuth | `https://mbangai.com/api/oauth/callback/netlify` | set in the app |
| Calendly | Calendly developer portal > your app | `https://mbangai.com/api/oauth/callback/calendly` | set in the app |
| HighLevel | HighLevel Marketplace > your app > Advanced settings > Auth | `https://mbangai.com/oauth/crm/callback` | contacts.readonly contacts.write opportunities.readonly opportunities.write workflows.readonly conversations.readonly conversations.write conversations/message.write calendars.readonly calendars/events.write locations.readonly |
| Slack | api.slack.com/apps > OAuth & Permissions | `https://mbangai.com/api/oauth/callback/slack` | chat:write incoming-webhook |
| Microsoft 365 | Entra admin center > App registrations > Authentication | `https://mbangai.com/oauth/microsoft/callback` | openid profile email offline_access User.Read Mail.ReadWrite Mail.Send MailboxSettings.ReadWrite; openid profile email offline_access User.Read Calendars.ReadWrite OnlineMeetings.ReadWrite; openid profile email offline_access User.Read Files.ReadWrite.All Sites.ReadWrite.All; openid profile email offline_access User.Read Chat.ReadWrite ChannelMessage.Send OnlineMeetings.ReadWrite Team.ReadBasic.All |
| Notion | notion.so/my-integrations > Public integration | `https://mbangai.com/oauth/notion/callback` | set in the app |
| Airtable | airtable.com/create/oauth | `https://mbangai.com/oauth/airtable/callback` | data.records:read data.records:write data.recordComments:read data.recordComments:write schema.bases:read schema.bases:write user.email:read |
| ClickUp | ClickUp > Settings > Apps | `https://mbangai.com/oauth/clickup/callback` | set in the app |
| Asana | Asana developer console > OAuth | `https://mbangai.com/oauth/asana/callback` | tasks:read tasks:write projects:read workspaces:read users:read stories:write |
| Dropbox | Dropbox App Console > Settings | `https://mbangai.com/oauth/dropbox/callback` | account_info.read files.metadata.read files.metadata.write files.content.read files.content.write sharing.read sharing.write |
| monday.com | monday.com Developer Center > OAuth | `https://mbangai.com/oauth/monday/callback` | me:read boards:read boards:write updates:write |
| Mailchimp | Mailchimp > Account > Extras > Registered apps | `https://mbangai.com/oauth/mailchimp/callback` | set in the app |
| Klaviyo | Klaviyo > Settings > Integrations > Manage apps | `https://mbangai.com/oauth/klaviyo/callback` | accounts:read lists:read lists:write profiles:read profiles:write subscriptions:read subscriptions:write campaigns:read campaigns:write templates:read templates:write flows:read flows:write metrics:read events:write |
| Typeform | Typeform > Developer apps | `https://mbangai.com/oauth/typeform/callback` | offline accounts:read forms:read forms:write responses:read webhooks:read webhooks:write workspaces:read images:read images:write |
| Kit | Kit > Developer > Apps | `https://mbangai.com/oauth/kit/callback` | public |
| Close | Close > Settings > Developer > OAuth apps | `https://mbangai.com/oauth/close/callback` | all.full_access offline_access |
| Salesforce | Salesforce Setup > App Manager > Connected App | `https://mbangai.com/oauth/salesforce/callback` | api refresh_token offline_access id |
| Pipedrive | Pipedrive Developer Hub > OAuth & access scopes | `https://mbangai.com/oauth/pipedrive/callback` | set in the app |
| Keap | Keap developer portal > Apps | `https://mbangai.com/oauth/keap/callback` | full |
| ClickFunnels | ClickFunnels > Developer portal | `https://mbangai.com/oauth/clickfunnels/callback` | set in the app |
| Discord | Discord Developer Portal > OAuth2 | `https://mbangai.com/oauth/discord/callback` | identify guilds bot applications.commands |
| Pinterest | Pinterest developers > My apps | `https://mbangai.com/oauth/pinterest/callback` | user_accounts:read boards:read boards:write pins:read pins:write; user_accounts:read ads:read ads:write |
| LinkedIn | LinkedIn developer portal > Auth tab | `https://mbangai.com/oauth/linkedin/callback` | openid profile email w_member_social; openid profile email r_ads r_ads_reporting rw_ads |
| PayPal | PayPal developer dashboard > Apps (Sandbox) > Log in with PayPal | `https://mbangai.com/oauth/paypal/callback` | openid profile email https://uri.paypal.com/services/paypalattributes |
| Square | Square Developer console > OAuth (Sandbox and Production tabs) | `https://mbangai.com/oauth/square/callback` | MERCHANT_PROFILE_READ PAYMENTS_READ PAYMENTS_WRITE ORDERS_READ ORDERS_WRITE CUSTOMERS_READ CUSTOMERS_WRITE INVOICES_READ INVOICES_WRITE ITEMS_READ ITEMS_WRITE |
| Whop | Whop developer dashboard > OAuth | `https://mbangai.com/oauth/whop/callback` | openid profile email member:basic:read membership:cancel access_pass:create access_pass:update plan:create checkout_configuration:create checkout_configuration:basic:read |
| QuickBooks | Intuit developer portal > Keys & credentials | `https://mbangai.com/oauth/quickbooks/callback` | com.intuit.quickbooks.accounting |
| Xero | Xero developer portal > My Apps > Configuration | `https://mbangai.com/oauth/xero/callback` | offline_access openid profile email accounting.invoices accounting.payments accounting.banktransactions accounting.contacts accounting.settings |
| Canva | Canva Developer Portal > Your integrations > Authentication | `https://mbangai.com/oauth/canva/callback` | design:content:read design:content:write design:meta:read asset:read asset:write brandtemplate:content:read brandtemplate:meta:read profile:read |
| Vimeo | Vimeo developer > My apps > Callback URLs | `https://mbangai.com/oauth/vimeo/callback` | public private edit upload delete interact |
| TikTok posting | TikTok for Developers > Login Kit > Redirect URI | `https://mbangai.com/oauth/tiktok/callback` | user.info.basic user.info.profile user.info.stats video.list video.upload video.publish |
| Figma | Figma developer app > OAuth settings | `https://mbangai.com/oauth/figma/callback` | current_user:read file_content:read file_metadata:read file_comments:read file_comments:write file_dev_resources:read file_dev_resources:write |
| Meta (Facebook Login for Business) | Meta for Developers > Facebook Login > Settings | `https://mbangai.com/api/assistant/meta/oauth/callback` | set in the Meta app (Facebook Login for Business configuration) |

## Extra URIs

- **Google sign-in (members' "Sign in with Google", not a connector):** `https://mbangai.com/api/auth/google/callback`, in the same Google Cloud OAuth client. If www and the bare domain are both served, also register the twin host's callback; the signed-in owner's `/api/owner/google-oauth-check` lists both. (B-05, 2 Dec 2026: was missing from this file.)
- **Print the full list from the code:** `python scripts/print_redirect_uris.py` (add `--check` to see which credential setting names are not set on that machine; values are never printed).

- **Square (local dev):** `http://localhost:8850/oauth/square/callback`, on both the Sandbox and Production tabs.
- **Canva (local dev):** `http://127.0.0.1:<port>/oauth/canva/callback`. Canva rejects `localhost`.
- **TikTok:** `/oauth/tiktok/callback` belongs to Content Posting (`tiktok_content`). TikTok Ads stays on `/api/oauth/callback/tiktok`.
- **Higgsfield webhook (not an OAuth redirect):** `https://mbangai.com/api/higgsfield/webhook`.

Meta data deletion callback (Meta app → App settings → Basic → Data deletion request URL): `https://mbangai.com/meta/data-deletion`
