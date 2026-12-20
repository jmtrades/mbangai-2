"""One-click "Connect with X" for every executor area: OAuth 2.0 authorisation-code flow per provider.

- One redirect URI per provider: {PUBLIC_URL}/api/oauth/callback/{provider} (the first eight) or {PUBLIC_URL}/oauth/{provider}/callback.
  PUBLIC_URL = env OPERATOR_PUBLIC_URL (https://mbangai.com on Render), else the request's own host when it is in OPERATOR_ALLOWED_HOSTS.
  Register exactly that URI in each developer app.
- state: 32 random bytes, stored server-side in THIS workspace's database with the user, area, redirect URI and (Google, Calendly) a
  PKCE verifier; single use, 15 minutes, and the callback must come back on the same signed-in user's session (no login-CSRF).
- Tokens go into the per-workspace encrypted vault (connections.py, AES-GCM) in the exact fields the areas already use; refresh tokens and
  expiry live beside them under "_oauth". Calendly and HighLevel access tokens are refreshed before use; Google areas refresh themselves.
- Disconnect revokes at the provider where the provider offers it, then wipes the vault entry.
- Lifecycle (Package 46): the state row also carries the tenant, the connection id and the exact scopes requested; the callback refuses
  a state from another tenant/member, a replay, a stored redirect URI outside the allow-list and a grant wider than the request. A
  separate authenticated readback (who-am-I) records the account identity; without it the grant is stored but never shown as
  "connected" (connections.inventory()). Disconnect marks the connection revoked and moves its generation, so an action that bound the
  old generation (bind_generation / check_generation / live_values) is refused. Token refresh is single-flight per connection with
  bounded attempts; invalid_grant marks the grant revoked and leaves the owner a notice. No secret value is ever returned or logged.
- App credentials (client id / secret) are the server owner's, read from env or the secrets file, never printed or sent to the browser.
  When they're missing, start() raises SetupNeeded with the exact variable names, and the card shows an 'app credentials missing' box."""
import base64, datetime, hashlib, json, os, re, secrets, threading, time, urllib.parse
import logging
import requests
from . import config, connections, db
from .live import ghl_http as _ghl_http   # S1: the LeadConnector host is named in one module only
_GHL_TOKEN_URL = _ghl_http.TOKEN_URL

class SetupNeeded(Exception):
    def __init__(self, provider, missing):
        super().__init__(f"{PROV[provider]['label']} app credentials are not set on the server"); self.provider, self.missing = provider, missing
_log = logging.getLogger("operator.oauth")

class OAuthError(Exception):
    """kind: auth | csrf | cancelled | redirect | scope | revoked | setup. `code` carries the provider's error code (e.g. invalid_grant)."""
    def __init__(self, msg, fix="Start the connection again.", kind="auth", code=""): super().__init__(msg); self.fix, self.kind, self.code = fix, kind, code

G = "https://www.googleapis.com/auth/"
GOOGLE_SCOPES = {"google_ads": [G + "adwords"], "booking": [G + "calendar.events.owned", G + "calendar.freebusy"],
                 "sheets": [G + "drive.file"], "email_send": [G + "gmail.send"]}
# t941u: Sheets uses drive.file (non-sensitive: the report creates and writes its OWN spreadsheet) instead of spreadsheets, and Gmail
# asks for gmail.send only (sensitive, no CASA) instead of also the restricted gmail.metadata. Gmail reply/unsubscribe scanning is
# therefore off for Gmail senders (email_send.run_replies says so); SendGrid/SMTP scanning is unchanged.
# G28: every scope above is "sensitive" (Calendar, Sheets, Google Ads) or "restricted" (Gmail; needs a CASA assessment) and needs Google's
# OAuth verification before non-test users can grant it. OPERATOR_GOOGLE_SENSITIVE_SCOPES=1 (Junior, once verified or while the consent
# screen is in Testing with listed test users) lets these Connect buttons ask for them. Default OFF: Google is used for sign-in only
# (google_signin.py: openid email profile, still governed by GOOGLE_OAUTH_READY); these areas say "Rolling out" with a working
# alternative and the app never sends anyone to a Google consent screen that asks for an unverified scope.
GOOGLE_SENSITIVE_ENV = "OPERATOR_GOOGLE_SENSITIVE_SCOPES"
GOOGLE_ALTERNATIVE = {
    "booking": "Add your own booking link to your Business profile (for example your Calendly page); messages offer that link and leads pick a time there.",
    "email_send": "Connect email sending with your own mail service instead (an API key or SMTP login under Connections > Email sending); approved emails go out from your verified sender.",
    "sheets": "Download any table as a CSV or Excel file and open it in Google Sheets.",
    "google_ads": "Ads stay in practice mode for now; plans and reports still work.",
}
def google_sensitive_on():
    """On for everyone with 1/true/yes/on. t943u: "owner" turns it on only in the platform owner's own workspace (never a member's), so the
    Google verification demo video can be recorded on the live app without sending members to an unverified consent screen."""
    v = (env(GOOGLE_SENSITIVE_ENV) or "").strip().lower()
    if v in ("1", "true", "yes", "on"): return True
    if v == "owner":
        from . import exec_hub
        return not exec_hub._is_member()
    return False
# sweep t981u: which Google areas may start at all. Default: Sheets/Drive (drive.file) and Gmail sending (gmail.send) only, so the
# platform client never asks a member for the Calendar or Google Ads scopes. Calendar and Ads stay "rolling out" (with their
# alternatives) until the owner adds them: OPERATOR_GOOGLE_AREAS=sheets,email_send,booking,google_ads.
GOOGLE_AREAS_ENV = "OPERATOR_GOOGLE_AREAS"
GOOGLE_AREAS_DEFAULT = ("sheets", "email_send")
def google_areas_on():
    v = [x.strip().lower() for x in (env(GOOGLE_AREAS_ENV) or "").split(",") if x.strip()]
    return {x for x in v if x in GOOGLE_SCOPES} if v else set(GOOGLE_AREAS_DEFAULT)
def google_rolling_out(aid):
    """True when this Google area would need a sensitive/restricted scope and the switch is off, or the area is not one of the
    allowed Google areas (the Connect button must not start)."""
    return AREA_PROVIDER.get(aid) == "google" and bool(GOOGLE_SCOPES.get(aid)) and (not google_sensitive_on() or aid not in google_areas_on())
def google_fallback(aid):
    """The fallback hook member flows use while an area is rolling out: {'rolling_out', 'message', 'alternative'} (plain words)."""
    on = google_rolling_out(aid)
    return {"rolling_out": on, "area": aid, "alternative": GOOGLE_ALTERNATIVE.get(aid, "") if on else "",
            "message": "Connecting this through Google is rolling out." if on else ""}

# Discord bot permission bits (discord.com/developers/docs/topics/permissions): View Channel, Send Messages, Manage Messages,
# Embed Links, Attach Files, Read Message History, Add Reactions, Use Application Commands. Nothing administrative.
DISCORD_PERMISSIONS = (1 << 10) | (1 << 11) | (1 << 13) | (1 << 14) | (1 << 15) | (1 << 16) | (1 << 6) | (1 << 31)
PIN_SCOPES = {"pinterest": ["user_accounts:read", "boards:read", "boards:write", "pins:read", "pins:write"],
              "pinterest_ads": ["user_accounts:read", "ads:read", "ads:write"]}
# P6 item 7: "Scope openid is not authorized" = the LinkedIn app lacks the product that grants openid/profile/email. openid stays: the
# member's id (author URN for posts) comes from /v2/userinfo, which only works with openid. Products (developer portal > the app > Products):
LI_PRODUCT_HINT = ("The owner adds these products to the MBang AI app at linkedin.com/developers (My apps > the app > Products tab): "
                   "'Sign In with LinkedIn using OpenID Connect' (openid, profile, email) and 'Share on LinkedIn' (w_member_social); "
                   "for LinkedIn Ads also 'Advertising API'. Then connect again.")
LI_SCOPES = {"linkedin": ["openid", "profile", "email", "w_member_social"],
             "linkedin_ads": ["openid", "profile", "email", "r_ads", "r_ads_reporting", "rw_ads"]}
LI_ORG_SCOPES = ["w_organization_social", "r_organization_social"]   # only once ticked on the app: OPERATOR_LINKEDIN_ORG_SCOPES=1
PROV = {
 "google": dict(label="Google", env=("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET"), pkce=True,
                auth="https://accounts.google.com/o/oauth2/v2/auth", token="https://oauth2.googleapis.com/token",
                extra={"access_type": "offline", "prompt": "consent"}, sep=" "),   # sweep t981u: no include_granted_scopes (each grant carries only what its own area asked for)
 "tiktok": dict(label="TikTok for Business", env=("OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"),
                auth="https://business-api.tiktok.com/portal/auth", token="https://business-api.tiktok.com/open_api/v1.3/oauth2/access_token/",
                id_param="app_id", no_response_type=True),
 "stripe": dict(label="Stripe", env=("OPERATOR_STRIPE_CONNECT_CLIENT_ID", "OPERATOR_STRIPE_PLATFORM_SECRET_KEY"),
                auth="https://connect.stripe.com/oauth/authorize", token="https://connect.stripe.com/oauth/token", scopes=["read_write"]),
 "netlify": dict(label="Netlify", env=("OPERATOR_NETLIFY_CLIENT_ID", "OPERATOR_NETLIFY_CLIENT_SECRET"),
                 auth="https://app.netlify.com/authorize", token="https://api.netlify.com/oauth/token"),
 "calendly": dict(label="Calendly", env=("OPERATOR_CALENDLY_CLIENT_ID", "OPERATOR_CALENDLY_CLIENT_SECRET"), pkce=True,
                  auth="https://auth.calendly.com/oauth/authorize", token="https://auth.calendly.com/oauth/token"),
 "leadconnector": dict(label="HighLevel", env=("OPERATOR_GHL_CLIENT_ID", "OPERATOR_GHL_CLIENT_SECRET"),
             auth="https://marketplace.gohighlevel.com/v2/oauth/chooselocation", token=_GHL_TOKEN_URL, sep=" ",
             extra={"loginWindowOpenMode": "self"},   # Phase H: the provider's own sign-in opens in this tab, not a pop-up a phone browser blocks
             scopes=["contacts.readonly", "contacts.write", "opportunities.readonly", "opportunities.write", "workflows.readonly",
                     "conversations.readonly", "conversations.write", "conversations/message.write", "calendars.readonly", "calendars/events.write", "locations.readonly"]),
 "slack": dict(label="Slack", env=("OPERATOR_SLACK_CLIENT_ID", "OPERATOR_SLACK_CLIENT_SECRET"),
               auth="https://slack.com/oauth/v2/authorize", token="https://slack.com/api/oauth.v2.access", scopes=["chat:write", "incoming-webhook"]),
 "meta": dict(label="Meta (Facebook Login for Business)", env=("OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET"), auth="", token=""),
 # ---- added after 10 Nov: pretty redirect {base}/oauth/{p}/callback (redirect_uri below)
 "microsoft": dict(label="Microsoft 365", env=("OPERATOR_MICROSOFT_CLIENT_ID", "OPERATOR_MICROSOFT_CLIENT_SECRET"), pkce=True, sep=" ",
                   auth="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize", token="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                   extra={"prompt": "consent"}),
 # Notion: capabilities are chosen on the public integration (read + insert + update content), so no scope parameter.
 "notion": dict(label="Notion", env=("OPERATOR_NOTION_CLIENT_ID", "OPERATOR_NOTION_CLIENT_SECRET"),
                auth="https://api.notion.com/v1/oauth/authorize", token="https://api.notion.com/v1/oauth/token", extra={"owner": "user"}),
 # Airtable: PKCE mandatory; confidential client, so the token endpoint takes HTTP Basic. Scopes: verify the current catalogue.
 "airtable": dict(label="Airtable", env=("OPERATOR_AIRTABLE_CLIENT_ID", "OPERATOR_AIRTABLE_CLIENT_SECRET"), pkce=True, sep=" ",
                  auth="https://airtable.com/oauth2/v1/authorize", token="https://airtable.com/oauth2/v1/token",
                  scopes=["data.records:read", "data.records:write", "data.recordComments:read", "data.recordComments:write",
                          "schema.bases:read", "schema.bases:write", "user.email:read"]),
 # ClickUp: no scopes (the user picks workspaces on the consent screen); tokens don't expire and there is no refresh token.
 "clickup": dict(label="ClickUp", env=("OPERATOR_CLICKUP_CLIENT_ID", "OPERATOR_CLICKUP_CLIENT_SECRET"), no_response_type=True,
                 auth="https://app.clickup.com/api", token="https://api.clickup.com/api/v2/oauth/token"),
 # Asana: granular scopes (space-separated) + PKCE; access tokens last an hour; the refresh token stays the same. Verify the scope catalogue.
 "asana": dict(label="Asana", env=("OPERATOR_ASANA_CLIENT_ID", "OPERATOR_ASANA_CLIENT_SECRET"), pkce=True, sep=" ",
               auth="https://app.asana.com/-/oauth_authorize", token="https://app.asana.com/-/oauth_token",
               scopes=["tasks:read", "tasks:write", "projects:read", "projects:write", "workspaces:read", "users:read", "stories:write"]),   # projects:write: create_project (POST /projects)
 # Dropbox: scoped app + PKCE; token_access_type=offline gets a refresh token (4-hour access tokens, refresh token does not rotate).
 "dropbox": dict(label="Dropbox", env=("OPERATOR_DROPBOX_APP_KEY", "OPERATOR_DROPBOX_APP_SECRET"), pkce=True, sep=" ",
                 auth="https://www.dropbox.com/oauth2/authorize", token="https://api.dropboxapi.com/oauth2/token",
                 extra={"token_access_type": "offline"},
                 scopes=["account_info.read", "files.metadata.read", "files.metadata.write", "files.content.read", "files.content.write", "sharing.read", "sharing.write"]),
 # monday.com: scopes space-separated (must also be ticked in the app's OAuth settings); tokens don't expire, no refresh token.
 "monday": dict(label="monday.com", env=("OPERATOR_MONDAY_CLIENT_ID", "OPERATOR_MONDAY_CLIENT_SECRET"), sep=" ",
                auth="https://auth.monday.com/oauth2/authorize", token="https://auth.monday.com/oauth2/token",
                scopes=["me:read", "boards:read", "boards:write", "updates:write"]),
 # Mailchimp: no scopes (full account access), tokens don't expire; the data centre comes from the metadata endpoint.
 "mailchimp": dict(label="Mailchimp", env=("OPERATOR_MAILCHIMP_CLIENT_ID", "OPERATOR_MAILCHIMP_CLIENT_SECRET"),
                   auth="https://login.mailchimp.com/oauth2/authorize", token="https://login.mailchimp.com/oauth2/token"),
 # Klaviyo: PKCE mandatory; token endpoint takes HTTP Basic; access tokens last an hour. Verify the scope catalogue.
 "klaviyo": dict(label="Klaviyo", env=("OPERATOR_KLAVIYO_CLIENT_ID", "OPERATOR_KLAVIYO_CLIENT_SECRET"), pkce=True, sep=" ",
                 auth="https://www.klaviyo.com/oauth/authorize", token="https://a.klaviyo.com/oauth/token",
                 scopes=["accounts:read", "lists:read", "lists:write", "profiles:read", "profiles:write", "subscriptions:read", "subscriptions:write",
                         "campaigns:read", "campaigns:write", "templates:read", "templates:write", "flows:read", "flows:write", "metrics:read", "events:write"]),
 # Typeform: space-separated scopes; `offline` gets a refresh token (access tokens last about a week). Verify the scope catalogue.
 "typeform": dict(label="Typeform", env=("OPERATOR_TYPEFORM_CLIENT_ID", "OPERATOR_TYPEFORM_CLIENT_SECRET"), sep=" ",
                  auth="https://api.typeform.com/oauth/authorize", token="https://api.typeform.com/oauth/token",
                  scopes=["offline", "accounts:read", "forms:read", "forms:write", "responses:read", "webhooks:read", "webhooks:write",
                          "workspaces:read", "images:read", "images:write"]),
 # Kit (ConvertKit): scope `public` covers subscribers, tags and broadcasts; PKCE not required. Access tokens refresh.
 "kit": dict(label="Kit", env=("OPERATOR_KIT_CLIENT_ID", "OPERATOR_KIT_CLIENT_SECRET"),
             auth="https://app.kit.com/oauth/authorize", token="https://app.kit.com/oauth/token", scopes=["public"]),
 # Close: full access + offline refresh (Close's only OAuth scopes); access tokens last an hour, refresh tokens rotate. Verify.
 "close": dict(label="Close", env=("OPERATOR_CLOSE_CLIENT_ID", "OPERATOR_CLOSE_CLIENT_SECRET"), sep=" ",
               auth="https://app.close.com/oauth2/authorize/", token="https://api.close.com/oauth2/token/",
               scopes=["all.full_access", "offline_access"]),
 # Salesforce: PKCE; {sfhost} is login.salesforce.com, or test.salesforce.com when OPERATOR_SALESFORCE_MODE=sandbox.
 "salesforce": dict(label="Salesforce", env=("OPERATOR_SALESFORCE_CONSUMER_KEY", "OPERATOR_SALESFORCE_CONSUMER_SECRET"), pkce=True, sep=" ",
                    auth="https://{sfhost}/services/oauth2/authorize", token="https://{sfhost}/services/oauth2/token",
                    extra={"prompt": "consent"}, scopes=["api", "refresh_token", "offline_access", "id"]),
 # Pipedrive: scopes are ticked on the app (Developer Hub), not requested here; token endpoint takes HTTP Basic; api_domain per company.
 "pipedrive": dict(label="Pipedrive", env=("OPERATOR_PIPEDRIVE_CLIENT_ID", "OPERATOR_PIPEDRIVE_CLIENT_SECRET"),
                   auth="https://oauth.pipedrive.com/oauth/authorize", token="https://oauth.pipedrive.com/oauth/token"),
 # Keap (Infusionsoft): single scope `full` (echoed as "full|<app>.infusionsoft.com"); access tokens last a day, refresh tokens rotate.
 "keap": dict(label="Keap", env=("OPERATOR_KEAP_CLIENT_ID", "OPERATOR_KEAP_CLIENT_SECRET"),
              auth="https://accounts.infusionsoft.com/app/oauth/authorize", token="https://api.infusionsoft.com/token", scopes=["full"]),
 # ClickFunnels 2.0: documented authorize/token hosts; new_installation=true is required; token exchange is JSON. The workspace is pasted by the member after Connect.
 "clickfunnels": dict(label="ClickFunnels", env=("OPERATOR_CLICKFUNNELS_CLIENT_ID", "OPERATOR_CLICKFUNNELS_CLIENT_SECRET"),
                      auth="https://accounts.myclickfunnels.com/oauth/authorize", token="https://accounts.myclickfunnels.com/oauth/token",
                      extra={"new_installation": "true", "grant_type": "authorization_code"}),
 # Discord: the bot scope installs the platform bot (OPERATOR_DISCORD_BOT_TOKEN) into the member's guild; posting happens as that bot.
 "discord": dict(label="Discord", env=("OPERATOR_DISCORD_CLIENT_ID", "OPERATOR_DISCORD_CLIENT_SECRET"), sep=" ",
                 auth="https://discord.com/oauth2/authorize", token="https://discord.com/api/oauth2/token",
                 scopes=["identify", "guilds", "bot", "applications.commands"], extra={"permissions": str(DISCORD_PERMISSIONS)}),
 # Pinterest v5: PKCE + Basic token auth; organic and ads are separate areas with separate grants (PIN_SCOPES).
 "pinterest": dict(label="Pinterest", env=("OPERATOR_PINTEREST_APP_ID", "OPERATOR_PINTEREST_APP_SECRET"), pkce=True, sep=" ",
                   auth="https://www.pinterest.com/oauth/", token="https://api.pinterest.com/v5/oauth/token"),
 # LinkedIn: client secret in the form; organic and ads are separate areas with separate grants (LI_SCOPES).
 "linkedin": dict(label="LinkedIn", env=("OPERATOR_LINKEDIN_CLIENT_ID", "OPERATOR_LINKEDIN_CLIENT_SECRET"), sep=" ",
                  auth="https://www.linkedin.com/oauth/v2/authorization", token="https://www.linkedin.com/oauth/v2/accessToken"),
 # PayPal: Log in with PayPal (identity -> merchant id). SANDBOX hosts unless OPERATOR_PAYPAL_MODE=live (see _url).
 "paypal": dict(label="PayPal", env=("OPERATOR_PAYPAL_CLIENT_ID", "OPERATOR_PAYPAL_CLIENT_SECRET"), sep=" ",
                auth="https://www.sandbox.paypal.com/signin/authorize", token="https://api-m.sandbox.paypal.com/v1/oauth2/token",
                scopes=["openid", "profile", "email", "https://uri.paypal.com/services/paypalattributes"]),
 # Square: SANDBOX hosts and SANDBOX keys unless OPERATOR_SQUARE_MODE=live, which switches both together (_url, _envn).
 "square": dict(label="Square", env=("OPERATOR_SQUARE_SANDBOX_APP_ID", "OPERATOR_SQUARE_SANDBOX_SECRET"),
                env_live=("OPERATOR_SQUARE_PROD_APP_ID", "OPERATOR_SQUARE_PROD_SECRET"), sep=" ", no_response_type=True, extra={"session": "false"},
                auth="https://connect.squareupsandbox.com/oauth2/authorize", token="https://connect.squareupsandbox.com/oauth2/token",
                scopes=['MERCHANT_PROFILE_READ', 'PAYMENTS_READ', 'PAYMENTS_WRITE', 'ORDERS_READ', 'ORDERS_WRITE', 'CUSTOMERS_READ', 'CUSTOMERS_WRITE', 'INVOICES_READ', 'INVOICES_WRITE', 'ITEMS_READ', 'ITEMS_WRITE']),
 # Whop: OAuth 2.1 + PKCE (docs.whop.com/developer/guides/oauth). Permission scope names: NEEDS-VERIFY against the app's
 # "View available scopes" list; OPERATOR_WHOP_SCOPES (space-separated) overrides. OPERATOR_WHOP_MODE=sandbox -> sandbox-api.whop.com.
 "whop": dict(label="Whop", env=("OPERATOR_WHOP_CLIENT_ID", "OPERATOR_WHOP_CLIENT_SECRET"), sep=" ", pkce=True,
              auth="https://api.whop.com/oauth/authorize", token="https://api.whop.com/oauth/token",
              scopes=["openid", "profile", "email", "member:basic:read", "membership:cancel", "access_pass:create", "access_pass:update",
                      "plan:create", "checkout_configuration:create", "checkout_configuration:basic:read",
                      # t947u: find the member's own business after sign-in (company:basic:read), and the read-only product and payment lists
                      "company:basic:read", "access_pass:basic:read", "payment:basic:read"]),
 # QuickBooks Online (Intuit). OPERATOR_QUICKBOOKS_MODE picks the API host only (areas/quickbooks.py); login and token hosts are shared.
 "quickbooks": dict(label="QuickBooks", env=("OPERATOR_QUICKBOOKS_CLIENT_ID", "OPERATOR_QUICKBOOKS_CLIENT_SECRET"), sep=" ",
                    auth="https://appcenter.intuit.com/connect/oauth2", token="https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer",
                    scopes=["com.intuit.quickbooks.accounting"]),
 # Xero: PKCE + client secret (Basic). Granular scopes; OPERATOR_XERO_SCOPES (space-separated) overrides.
 "xero": dict(label="Xero", env=("OPERATOR_XERO_CLIENT_ID", "OPERATOR_XERO_CLIENT_SECRET"), sep=" ", pkce=True,
              auth="https://login.xero.com/identity/connect/authorize", token="https://identity.xero.com/connect/token",
              scopes=["offline_access", "openid", "profile", "email", "accounting.invoices", "accounting.payments", "accounting.banktransactions",
                      "accounting.contacts", "accounting.settings"]),
 # Canva Connect: PKCE S256 required; Basic client auth. Local redirect must use 127.0.0.1 (Canva rejects localhost).
 "canva": dict(label="Canva", env=("OPERATOR_CANVA_CLIENT_ID", "OPERATOR_CANVA_CLIENT_SECRET"), sep=" ", pkce=True,
               auth="https://www.canva.com/api/oauth/authorize", token="https://api.canva.com/rest/v1/oauth/token",
               scopes=["design:content:read", "design:content:write", "design:meta:read", "asset:read", "asset:write", "profile:read"]),
 # Vimeo: Basic-auth code exchange; tokens don't expire (no refresh).
 "vimeo": dict(label="Vimeo", env=("OPERATOR_VIMEO_CLIENT_ID", "OPERATOR_VIMEO_CLIENT_SECRET"), sep=" ",
               auth="https://api.vimeo.com/oauth/authorize", token="https://api.vimeo.com/oauth/access_token",
               scopes=["public", "private", "edit", "upload", "delete", "interact"]),
 # TikTok Content Posting (Login Kit for Web): client_key, comma scopes, no PKCE on web. Sandbox keys unless
 # OPERATOR_TIKTOK_CONTENT_MODE=production (_envn). Redirect: /oauth/tiktok/callback (PRETTY_SLUG), never TikTok Ads.
 "tiktok_content": dict(label="TikTok posting", env=("OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY", "OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET"),
                        env_live=("OPERATOR_TIKTOK_CONTENT_CLIENT_KEY", "OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET"), id_param="client_key", sep=",",
                        auth="https://www.tiktok.com/v2/auth/authorize/", token="https://open.tiktokapis.com/v2/oauth/token/",
                        scopes=["user.info.basic", "user.info.profile", "user.info.stats", "video.list", "video.upload", "video.publish"]),
 # Figma: PKCE S256 + Basic exchange; refresh at /v1/oauth/refresh; no revoke API. Granular scopes (files:read is deprecated).
 "figma": dict(label="Figma", env=("OPERATOR_FIGMA_CLIENT_ID", "OPERATOR_FIGMA_CLIENT_SECRET"), sep=" ", pkce=True,
               auth="https://www.figma.com/oauth", token="https://api.figma.com/v1/oauth/token",
               scopes=["current_user:read", "file_content:read", "file_metadata:read", "file_comments:read", "file_comments:write",
                       "file_dev_resources:read", "file_dev_resources:write"]),
}
NOTION_VERSION_DEFAULT = "2022-06-28"   # verify against developers.notion.com before go-live; override with OPERATOR_NOTION_VERSION
# Microsoft Graph: one app, four areas (like Google). Every area also asks for openid profile email offline_access User.Read.
MS_BASE_SCOPES = ["openid", "profile", "email", "offline_access", "User.Read"]
MS_SCOPES = {"microsoft_mail": ["Mail.ReadWrite", "Mail.Send", "MailboxSettings.ReadWrite"],
             "microsoft_calendar": ["Calendars.ReadWrite", "OnlineMeetings.ReadWrite"],
             "microsoft_files": ["Files.ReadWrite.All", "Sites.ReadWrite.All"],
             "microsoft_teams": ["Chat.ReadWrite", "ChannelMessage.Send", "OnlineMeetings.ReadWrite", "Team.ReadBasic.All"]}
def _url(p, key):
    """A provider endpoint with its placeholders filled (Microsoft: {tenant} = OPERATOR_MICROSOFT_TENANT, default common)."""
    u = PROV[p][key]
    if "{tenant}" in u: u = u.replace("{tenant}", env("OPERATOR_MICROSOFT_TENANT") or "common")
    if "{sfhost}" in u: u = u.replace("{sfhost}", "test.salesforce.com" if (env("OPERATOR_SALESFORCE_MODE") or "").lower() == "sandbox" else "login.salesforce.com")
    if p == "microsoft" and key == "auth" and env("OPERATOR_MICROSOFT_AUTHORIZE_ENDPOINT"): u = env("OPERATOR_MICROSOFT_AUTHORIZE_ENDPOINT")
    if p == "paypal" and (env("OPERATOR_PAYPAL_MODE") or "sandbox").strip().lower() == "live":   # never sandbox keys on live hosts by accident
        u = u.replace("www.sandbox.paypal.com", "www.paypal.com").replace("api-m.sandbox.paypal.com", "api-m.paypal.com")
    if p == "square" and _square_live():
        u = u.replace("connect.squareupsandbox.com", "connect.squareup.com")
    if p == "whop" and whop_sandbox(): u = u.replace("https://api.whop.com", "https://sandbox-api.whop.com")
    if p == "clickfunnels":
        o = env("OPERATOR_CLICKFUNNELS_AUTHORIZE_URL" if key == "auth" else "OPERATOR_CLICKFUNNELS_TOKEN_URL") or ""
        if o.startswith("https://"): u = o
    return u
AREA_PROVIDER = {"google_ads": "google", "booking": "google", "sheets": "google", "email_send": "google", "tiktok_ads": "tiktok",
                 "stripe_pay": "stripe", "publish_site": "netlify", "calendly": "calendly", "ghl_full": "leadconnector", "notify": "slack", "social_meta": "meta",
                 **{a: "microsoft" for a in ("microsoft_mail", "microsoft_calendar", "microsoft_files", "microsoft_teams")}, "notion": "notion", "airtable": "airtable", "clickup": "clickup", "asana": "asana", "dropbox": "dropbox", "monday": "monday", "mailchimp": "mailchimp", "klaviyo": "klaviyo", "typeform": "typeform", "kit": "kit", "close": "close", "salesforce": "salesforce", "pipedrive": "pipedrive", "keap": "keap", "clickfunnels": "clickfunnels", "community_discord": "discord", "pinterest": "pinterest", "pinterest_ads": "pinterest", "linkedin": "linkedin", "linkedin_ads": "linkedin", "paypal_pay": "paypal", "square_pay": "square", "whop": "whop", "quickbooks": "quickbooks", "xero": "xero", "canva": "canva", "vimeo": "vimeo", "tiktok_content": "tiktok_content", "figma": "figma"}
CALLBACK = "/api/oauth/callback/"

def _secret_file():
    out = {}
    try:
        if not config.secrets_file_allowed(): return out   # J6: env only on the public host
        for line in config.SECRETS_FILE.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1); out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    except Exception: pass
    return out
# Collected (unprefixed) credential names, read only when the canonical OPERATOR_* name is unset (build prompt 10 Nov, section 2.2).
# Names only: the values live in the process env / Render env / OPERATOR_SECRETS_FILE. missing() always reports the canonical name.
ENV_ALIAS = {
    "OPERATOR_GHL_CLIENT_ID": ("GHL_OAUTH_CLIENT_ID",), "OPERATOR_GHL_CLIENT_SECRET": ("GHL_OAUTH_CLIENT_SECRET",),
    "OPERATOR_GOOGLE_CLIENT_ID": ("GOOGLE_OAUTH_CLIENT_ID",), "OPERATOR_GOOGLE_CLIENT_SECRET": ("GOOGLE_OAUTH_CLIENT_SECRET",),
    "OPERATOR_META_APP_ID": ("META_APP_ID",), "OPERATOR_META_APP_SECRET": ("META_APP_SECRET",),
    "OPERATOR_STRIPE_CONNECT_CLIENT_ID": ("STRIPE_CONNECT_CLIENT_ID",), "OPERATOR_STRIPE_PLATFORM_SECRET_KEY": ("STRIPE_SECRET_KEY",),
    "OPERATOR_SLACK_SIGNING_SECRET": ("SLACK_SIGNING_SECRET",),
    "OPERATOR_CALENDLY_CLIENT_SECRET": ("CALENDLY_CLIENT_SECRET", "CALENDLY_CLIENT_SECRET_TEXT"),
    "OPERATOR_MICROSOFT_CLIENT_ID": ("MICROSOFT_CLIENT_ID",),
    "OPERATOR_MICROSOFT_CLIENT_SECRET": ("MICROSOFT_CLIENT_SECRET_VALUE_TEXT", "MICROSOFT_CLIENT_SECRET_VALUE"),   # never ..._SECRET_ID
    "OPERATOR_MICROSOFT_AUTHORIZE_ENDPOINT": ("MICROSOFT_AUTHORIZE_ENDPOINT",),
    "OPERATOR_DROPBOX_APP_KEY": ("DROPBOX_APP_KEY", "OPERATOR_DROPBOX_CLIENT_ID", "DROPBOX_CLIENT_ID"),   # older code used _CLIENT_ID
    "OPERATOR_DROPBOX_APP_SECRET": ("DROPBOX_APP_SECRET", "OPERATOR_DROPBOX_CLIENT_SECRET", "DROPBOX_CLIENT_SECRET"),
    "OPERATOR_PINTEREST_APP_ID": ("PINTEREST_APP_ID",), "OPERATOR_PINTEREST_APP_SECRET": ("PINTEREST_APP_SECRET",),
    "OPERATOR_CLOSE_CLIENT_ID": ("CLOSE_OAUTH_CLIENT_ID",), "OPERATOR_CLOSE_CLIENT_SECRET": ("CLOSE_OAUTH_CLIENT_SECRET",),
    "OPERATOR_KIT_CLIENT_ID": ("KIT_OAUTH_CLIENT_ID",), "OPERATOR_KIT_CLIENT_SECRET": ("KIT_OAUTH_CLIENT_SECRET",),
    "OPERATOR_SALESFORCE_CONSUMER_KEY": ("OPERATOR_SALESFORCE_CLIENT_ID", "SALESFORCE_CONSUMER_KEY"),
    "OPERATOR_SALESFORCE_CONSUMER_SECRET": ("OPERATOR_SALESFORCE_CLIENT_SECRET", "SALESFORCE_CONSUMER_SECRET"),
    "OPERATOR_CLOUDFLARE_API_TOKEN": ("CLOUDFLARE_API_TOKEN",), "OPERATOR_COMMAS_API_KEY": ("COMMAS_API_KEY",),
}
for _p in ("DISCORD", "NOTION", "AIRTABLE", "CLICKUP", "MAILCHIMP", "KLAVIYO", "ASANA", "PAYPAL", "TYPEFORM", "LINKEDIN", "WHOP",
           "PIPEDRIVE", "VIMEO", "MONDAY", "XERO", "KEAP", "FIGMA", "CLICKFUNNELS", "QUICKBOOKS", "CANVA"):
    for _f in ("CLIENT_ID", "CLIENT_SECRET"): ENV_ALIAS.setdefault(f"OPERATOR_{_p}_{_f}", (f"{_p}_{_f}",))
for _f in ("MONDAY_SIGNING_SECRET", "MONDAY_APP_ID", "KEAP_APP_ID", "CANVA_APP_ID", "ACTIVECAMPAIGN_API_URL", "ACTIVECAMPAIGN_API_KEY",
           "TIKTOK_CONTENT_CLIENT_KEY", "TIKTOK_CONTENT_CLIENT_SECRET", "TIKTOK_SANDBOX_CLIENT_KEY", "TIKTOK_SANDBOX_CLIENT_SECRET",
           "SQUARE_SANDBOX_APP_ID", "SQUARE_SANDBOX_SECRET", "SQUARE_PROD_APP_ID", "SQUARE_PROD_SECRET"):
    ENV_ALIAS.setdefault("OPERATOR_" + _f, (_f,))
# A secret's OBJECT ID (Azure "Secret ID") is not the secret: no alias may ever point at one.
assert not [a for v in ENV_ALIAS.values() for a in v if a.endswith("_SECRET_ID")], "an ENV_ALIAS entry names a *_SECRET_ID"

def _raw(name): return (os.environ.get(name) or "").strip() or _secret_file().get(name, "")
def env(name):
    v = _raw(name)
    if v: return v
    for a in ENV_ALIAS.get(name, ()):
        v = _raw(a)
        if v: return v
    return ""
def whop_sandbox(): return (env("OPERATOR_WHOP_MODE") or "").strip().lower() == "sandbox"
def _ttc_prod(): return (env("OPERATOR_TIKTOK_CONTENT_MODE") or "sandbox").strip().lower() in ("production", "live")
def _square_live(): return (env("OPERATOR_SQUARE_MODE") or "sandbox").strip().lower() == "live"
def _envn(p):
    """The credential names in use: Square has separate sandbox and production apps, chosen with the host by OPERATOR_SQUARE_MODE."""
    d = PROV[p]; live = {"square": _square_live, "tiktok_content": _ttc_prod}.get(p)
    return d["env_live"] if d.get("env_live") and live and live() else d["env"]
def creds(p):
    i, s = (env(n) for n in _envn(p)); return i, s
ALSO_NEEDS = {"discord": ("OPERATOR_DISCORD_BOT_TOKEN",)}   # Phase H: Discord acts as the platform bot; without its token a sign-in "connects" and nothing works
def missing(p): return [n for n in tuple(_envn(p)) + ALSO_NEEDS.get(p, ()) if not env(n)]

def public_base(request=None):
    b = env("OPERATOR_PUBLIC_URL").rstrip("/")
    if b: return b
    if request is not None:
        # Host-header fallback only for allowed hosts (redirect validation, W6): a spoofed Host / X-Forwarded-Host can't make us
        # build a redirect URI (or the stored per-state redirect) on someone else's domain. Forwarded headers count only behind a
        # proxy we were told to trust (OPERATOR_TRUST_PROXY=1).
        trust = env("OPERATOR_TRUST_PROXY") == "1"
        proto = (request.headers.get("x-forwarded-proto") if trust else None) or request.url.scheme
        host = ((request.headers.get("x-forwarded-host") if trust else None) or request.headers.get("host") or request.url.netloc or "").strip().lower()
        if proto in ("http", "https") and host_allowed(host): return f"{proto}://{host}"
    return "http://127.0.0.1:%d" % config.PORT
def allowed_hosts():
    hs = {"127.0.0.1", "localhost", f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}
    hs |= {h.strip().lower() for h in env("OPERATOR_ALLOWED_HOSTS").split(",") if h.strip()}
    return hs
def host_allowed(host):
    import re
    if not host or not re.fullmatch(r"[a-z0-9.\-]+(:\d{1,5})?", host): return False
    hs = allowed_hosts()
    return host in hs or host.split(":")[0] in hs
# The eight providers wired before 10 Nov keep their registered URI {base}/api/oauth/callback/{p}. Every provider added after
# them registers the pretty {base}/oauth/{p}/callback. /oauth/tiktok/callback belongs to TikTok Content Posting (tiktok_content),
# never to TikTok Ads, and HighLevel's pretty alias is /oauth/crm/callback (HighLevel rejects "ghl"/"highlevel" in a URI).
# JI-08: HighLevel's marketplace app registers the pretty /oauth/crm/callback, so leadconnector is no longer LEGACY (the old
# /api/oauth/callback/leadconnector route still accepts returns: redirect_allowed takes both, and the token exchange reuses the exact URI
# stored at authorize time).
LEGACY = frozenset({"google", "tiktok", "stripe", "netlify", "calendly", "slack", "meta"})
PRETTY_SLUG = {"tiktok_content": "tiktok", "leadconnector": "crm"}
def pretty_path(p): return f"/oauth/{PRETTY_SLUG.get(p, p)}/callback"
def provider_for_slug(slug):
    """The provider a pretty /oauth/{slug}/callback belongs to (None when the slug is not a pretty alias of a provider)."""
    if slug == "tiktok": return "tiktok_content"
    if slug == "crm": return "leadconnector"
    return slug if slug not in PRETTY_SLUG else None
def redirect_uri(p, request=None): return public_base(request) + (CALLBACK + p if p in LEGACY else pretty_path(p))
def _bases():
    """Redirect allow-list: the configured public URL (plus the allowed hosts, checked by the caller). Never the browser's own Host."""
    out = set(); b = env("OPERATOR_PUBLIC_URL").rstrip("/").lower()
    if b: out.add(b)
    return out
def redirect_allowed(uri, p):
    """True only for {allowed base}/api/oauth/callback/{p} or {allowed base}/oauth/{slug}/callback, with no query or fragment."""
    try: u = urllib.parse.urlsplit(str(uri or ""))
    except Exception: return False
    paths = {CALLBACK + p} | ({pretty_path(p)} if provider_for_slug(PRETTY_SLUG.get(p, p)) == p else set())   # /oauth/tiktok/... is never TikTok Ads
    if u.scheme not in ("http", "https") or u.path not in paths or u.query or u.fragment or not u.netloc: return False
    base = f"{u.scheme}://{u.netloc}".lower()
    return base in _bases() or (host_allowed(u.netloc.lower()) and base.startswith("http"))

# t945: Slack channel tools (create/list channels). Asked for only once OPERATOR_SLACK_CHANNEL_SCOPES=1, after these three bot scopes are added
# on the Slack app's OAuth & Permissions page: Slack refuses the whole install ("Invalid permissions requested") for a scope the app lacks.
SLACK_CHANNEL_SCOPES = ["channels:read", "channels:manage", "groups:write"]
CANVA_BRAND_SCOPES = ["brandtemplate:content:read", "brandtemplate:meta:read"]   # Canva Enterprise teams only
def requested_scopes(aid):
    """The exact scopes a one-click connection for this area asks for (TikTok and Meta: none here, their scopes live in the app config)."""
    p = AREA_PROVIDER.get(aid)
    if not p or p not in PROV: return []
    if p == "google": return list(GOOGLE_SCOPES.get(aid) or []) + ["openid", "email"]
    if p == "microsoft": return MS_BASE_SCOPES + list(MS_SCOPES.get(aid) or [])
    if p == "pinterest": return list(PIN_SCOPES.get(aid) or [])
    if p == "xero" and env("OPERATOR_XERO_SCOPES"): return env("OPERATOR_XERO_SCOPES").split()
    if p == "whop" and env("OPERATOR_WHOP_SCOPES"): return env("OPERATOR_WHOP_SCOPES").split()
    if p == "canva":   # t961u: Canva answers invalid_scope for any scope the integration hasn't enabled; the two brand-template scopes are Enterprise-only, so opt-in
        if env("OPERATOR_CANVA_SCOPES"): return env("OPERATOR_CANVA_SCOPES").split()
        return list(PROV["canva"]["scopes"]) + (CANVA_BRAND_SCOPES if env("OPERATOR_CANVA_BRAND_TEMPLATES") == "1" else [])
    if p == "asana" and env("OPERATOR_ASANA_SCOPES"): return env("OPERATOR_ASANA_SCOPES").replace(",", " ").split()   # t961u: "default" = an Asana app registered with Full permissions
    if p == "slack": return list(PROV["slack"]["scopes"]) + (SLACK_CHANNEL_SCOPES if env("OPERATOR_SLACK_CHANNEL_SCOPES") == "1" else [])   # t945: channel tools
    if p == "linkedin": return list(LI_SCOPES.get(aid) or []) + (LI_ORG_SCOPES if aid == "linkedin" and env("OPERATOR_LINKEDIN_ORG_SCOPES") == "1" else [])
    return list(PROV[p].get("scopes") or [])
_G_ALIAS = {"email": G + "userinfo.email", "profile": G + "userinfo.profile"}
def _norm(p, sc):
    sc = str(sc).strip()
    if p == "microsoft": return sc.removeprefix("https://graph.microsoft.com/").lower()   # Graph may echo scopes with the resource prefix
    if p == "keap": return sc.split("|", 1)[0]                                     # Keap echoes "full|<app>.infusionsoft.com"
    return _G_ALIAS.get(sc, sc) if p == "google" else sc
def _split(granted):
    if isinstance(granted, (list, tuple)): return [str(x) for x in granted if isinstance(x, str)]
    if not isinstance(granted, str): return []
    return [x for x in re.split(r"[ ,]+", granted.strip()) if x]
# t961u: Slack hands back every bot scope the app has ever been installed with, not just the ones this request named, so a SUPERSET is
# normal there. It is accepted (and logged); only a REQUIRED scope that is missing is refused. The webhook is checked by its own object.
SUPERSET_OK = frozenset({"slack"})
def _guard_scopes(p, aid, granted):
    """Refuse a grant wider than the request (nothing is stored); Slack: refuse only when a required scope is missing. Returns the granted list."""
    got = _split(granted); req = {_norm(p, x) for x in requested_scopes(aid)}
    if not req or not got or req == {"default"}: return got   # no request to compare, nothing echoed, or Asana Full permissions
    have = {_norm(p, x) for x in got}
    extra = sorted(have - req)
    if p in SUPERSET_OK:
        need = req - {"incoming-webhook"}   # the webhook arrives as its own `incoming_webhook` object, not always as a scope
        missing = sorted(need - have)
        _log.info("oauth %s granted scopes=%s requested=%s extra=%s missing=%s", p, sorted(have), sorted(req), extra, missing)
        if missing: raise OAuthError(f"The provider didn't grant a permission this area needs ({', '.join(missing)[:120]}); nothing was stored.",
                                     "Add it on the app's OAuth & Permissions page, then connect again.", kind="scope")
        return got
    if extra: raise OAuthError(f"The provider granted more access than this area asked for ({', '.join(extra)[:120]}); nothing was stored.",
                               "Remove the app's access in the provider's settings, then connect again.", kind="scope")
    return got
def _tenant_id():
    from . import tenancy
    t = tenancy.current(); return (t or {}).get("id") or "owner"
def _get(url, headers=None, method="GET", data=None):
    """Identity readback (who-am-I). Any failure -> {} (the grant is stored but stays unverified)."""
    try:
        r = requests.request(method, url, headers={"Accept": "application/json", **(headers or {})}, data=data, timeout=15, allow_redirects=False)
        if not 200 <= r.status_code < 300: return {}
        j = r.json(); return j if isinstance(j, dict) else {}
    except Exception: return {}
def _identity(conn, p, aid, account, verified, granted):
    connections.set_identity(conn, p, account, verified, requested_scopes(aid), granted)

def info(aid, request=None):
    """What the connect card needs: which provider, whether the app credentials exist, the exact redirect URI to register."""
    p = AREA_PROVIDER.get(aid)
    if not p: return None
    return {"provider": p, "label": PROV[p]["label"], "ready": not missing(p), "missing": missing(p), **({"rolling_out": True, "alternative": GOOGLE_ALTERNATIVE.get(aid, "")} if google_rolling_out(aid) else {}),
            "redirect_uri": (public_base(request) + "/api/assistant/meta/oauth/callback") if p == "meta" else redirect_uri(p, request),
            "docs": "docs/CONNECT_SETUP.md#" + p}

# ------------------------------------------------------------------ state
def _init():
    db.x("CREATE TABLE IF NOT EXISTS oauth_states(state TEXT PRIMARY KEY, provider TEXT, area TEXT, by TEXT, redirect TEXT, verifier TEXT, created REAL, tenant TEXT, conn TEXT, scopes TEXT)")
    have = {r["name"] for r in db.q("PRAGMA table_info(oauth_states)")}
    for col in ("tenant", "conn", "scopes"):   # older workspaces: add the lifecycle columns in place
        if col not in have: db.x(f"ALTER TABLE oauth_states ADD COLUMN {col} TEXT")

def start(p, aid, user, request=None, *, agency=False):
    if p not in PROV or p == "meta": raise KeyError(p)
    if AREA_PROVIDER.get(aid) != p: raise ValueError("That area doesn't connect through " + PROV[p]["label"])
    if google_rolling_out(aid):   # G28: never send anyone to a Google consent screen asking for an unverified sensitive scope
        raise OAuthError("Connecting this through Google is rolling out.", GOOGLE_ALTERNATIVE.get(aid) or "Try again later.", kind="rolling_out")
    if missing(p): raise SetupNeeded(p, missing(p))
    if p == "paypal":   # t947: an approved PayPal partner connects merchants through partner onboarding (permission to act for them)
        from . import paypal_onboard as _po
        if _po.enabled():
            try: return _po.start(user, request)
            except _po.OnboardError as e: raise OAuthError(str(e), e.fix, kind=e.kind) from None
    _init(); cid, _ = creds(p); cfg = PROV[p]; st = secrets.token_urlsafe(32); ru = redirect_uri(p, request)
    if not redirect_allowed(ru, p): raise OAuthError("The redirect URI for this server isn't on the allow-list.", "Set OPERATOR_PUBLIC_URL or OPERATOR_ALLOWED_HOSTS.", kind="redirect")
    ver = secrets.token_urlsafe(64) if cfg.get("pkce") else ""
    sc = requested_scopes(aid)
    if p == "leadconnector":
        from . import ghl_oauth
        db.x("DELETE FROM oauth_states WHERE provider=? AND by=?", (ghl_oauth.PICK, user["username"]))
        if agency: sc.extend(ghl_oauth.AGENCY_SCOPES)
    conn = AREA_CONN.get(aid) or aid
    db.x("DELETE FROM oauth_states WHERE created<?", (time.time() - 900,))
    db.x("INSERT INTO oauth_states(state,provider,area,by,redirect,verifier,created,tenant,conn,scopes) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (st, p, aid, user["username"], ru, ver, time.time(), _tenant_id(), conn, json.dumps(sc)))
    q = {cfg.get("id_param", "client_id"): cid, "redirect_uri": ru, "state": st}
    if not cfg.get("no_response_type"): q["response_type"] = "code"
    if sc: q["scope"] = cfg.get("sep", ",").join(sc) if p != "stripe" else sc[0]
    if ver: q.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode(), code_challenge_method="S256")
    if "openid" in sc and p in NONCE_REQUIRED: q["nonce"] = secrets.token_urlsafe(24)   # Launch FINAL A-4: Whop says "nonce is required" with openid
    q.update(cfg.get("extra") or {})
    db.audit(user["username"], "oauth_started", p, f"area {aid}")
    return _url(p, "auth") + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)

NONCE_REQUIRED = frozenset({"whop"})

def probe_url(p, request=None):
    """The authorize URL start() would send a member to, with a throwaway state and nothing stored (connector_states.probe)."""
    cfg = PROV[p]; cid, _ = creds(p); aid = next((a for a, q in AREA_PROVIDER.items() if q == p), "")
    sc = requested_scopes(aid) if aid else list(cfg.get("scopes") or [])
    if p == "google" and google_rolling_out(aid): sc = ["openid", "email"]   # G28: the probe checks the client with basic scopes only
    q = {cfg.get("id_param", "client_id"): cid, "redirect_uri": redirect_uri(p, request), "state": "probe-" + secrets.token_urlsafe(8)}
    if not cfg.get("no_response_type"): q["response_type"] = "code"
    if sc: q["scope"] = cfg.get("sep", ",").join(sc) if p != "stripe" else sc[0]
    if cfg.get("pkce"):
        ver = secrets.token_urlsafe(64)
        q.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode(), code_challenge_method="S256")
    if "openid" in sc and p in NONCE_REQUIRED: q["nonce"] = secrets.token_urlsafe(24)
    q.update(cfg.get("extra") or {})
    return _url(p, "auth") + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)

# Provider error descriptions are untrusted text, sometimes including the
# submitted credentials or sign-in URL. Only known codes cross this boundary.
_PUBLIC_CODES = frozenset({
    "invalid_grant", "invalid_client", "invalid_client_id", "unauthorized_client",
    "invalid_request", "invalid_code", "bad_verification_code", "invalid_token",
    "invalid_scope", "unauthorized_scope_error", "insufficient_scope", "access_denied",
    "redirect_uri_mismatch", "invalid_redirect_uri", "unsupported_grant_type",
    "server_error", "temporarily_unavailable", "rate_limited", "expired_token",
    "invalid_authorization", "errtokeninvalid", "bad_client", "invalid_refresh_token",
    "missing_scope", "invalid_redirect", "not_authorized", "invalid_verifier",
})


def _public_code(value, fallback="provider_error"):
    code = value.lower() if isinstance(value, str) else ""
    return code if code in _PUBLIC_CODES else fallback


def _post(url, *, data=None, json_body=None, headers=None, auth=None):
    try:
        r = requests.request("POST", url, data=data, json=json_body, headers={"Accept": "application/json", **(headers or {})}, auth=auth, timeout=20, allow_redirects=False)
    except requests.RequestException:
        raise OAuthError("The connection service did not respond.", "Try connecting again in a few minutes.") from None
    try: j = r.json()
    except ValueError: j = {}
    if not isinstance(j, dict) or not j:
        raise OAuthError("The connection service did not return a usable response.")
    if not 200 <= r.status_code < 300 or j.get("error") or j.get("ok") is False:
        code = _public_code(j.get("error"), f"HTTP {r.status_code}")
        if r.status_code == 429 or r.status_code >= 500:
            raise OAuthError("The provider is temporarily unavailable.", "Try again in a few minutes.", code="temporarily_unavailable")
        raise OAuthError(f"The provider refused the sign-in code ({code}).", "Start the connection again. Codes expire quickly and can only be used once.", code=code)
    return j

def callback(p, params, user):
    """Validates state, exchanges the code, stores the tokens in the vault. Returns the area id."""
    _init()
    st = params.get("state") or ""
    row = db.q("SELECT * FROM oauth_states WHERE state=? AND provider=?", (st, p), one=True)
    if not row or time.time() - row["created"] > 900: raise OAuthError("That sign-in link expired or was already used.")
    # single use, whatever happens next. t972u: the DELETE is the claim -- two callbacks racing on one state (double-loaded callback page,
    # browser prefetch) both passed the SELECT and both exchanged the code; the loser's provider rejection then marked a working connector broken.
    if db.xn("DELETE FROM oauth_states WHERE state=?", (st,)) != 1: raise OAuthError("That sign-in link expired or was already used.")
    try: return _callback_row(p, params, user, row)
    except OAuthError as e:
        if not getattr(e, "area", None): e.area = row.get("area") or ""   # t947u: the "try again" link on the failure notice starts the same area again
        raise

_CANCEL_CODES = frozenset({"access_denied", "user_cancelled", "user_cancelled_login", "user_cancelled_authorize", "cancelled", "canceled"})
def _provider_error(p, params):
    raw = str(params.get("error") or "").lower()
    if raw in _CANCEL_CODES or not raw:
        return OAuthError("The sign-in was cancelled.", kind="cancelled", code=raw)
    err = _public_code(raw)
    _log.warning("oauth %s returned error=%s", p if p in PROV else "unknown", err)
    label = PROV.get(p, {}).get("label", "The provider")
    if "scope" in raw:
        return OAuthError(f"{label} said the requested permissions are not allowed for this client.",
                          "The workspace owner needs to check the app permissions.", kind="scope", code=err)
    return OAuthError(f"{label} refused the sign-in ({err}).", "Start the connection again. If it repeats, the owner needs to check the app settings.", kind="provider", code=err)

def _callback_row(p, params, user, row):
    if row["by"] != user.get("username"): raise OAuthError("This sign-in was started by a different user.", kind="csrf")
    if (row.get("tenant") or _tenant_id()) != _tenant_id(): raise OAuthError("This sign-in was started in a different workspace.", kind="csrf")
    if not redirect_allowed(row["redirect"], p) or (params.get("redirect_uri") and params["redirect_uri"] != row["redirect"]):
        raise OAuthError("The sign-in came back through a redirect address that isn't allowed.", "Start the connection again from the app.", kind="redirect")
    if params.get("error"):
        ed = str(params.get("error_description") or "")
        if p == "linkedin" and (params.get("error") == "unauthorized_scope_error" or "not authorized" in ed.lower()):   # P6 item 7
            raise OAuthError("LinkedIn refused a requested permission.", LI_PRODUCT_HINT, kind="scope", code="unauthorized_scope_error")
        raise _provider_error(p, params)
    code = params.get("code") or params.get("auth_code") or ""
    if p == "tiktok": code = params.get("auth_code") or code
    if not code: raise OAuthError("No authorisation code came back.")
    cid, sec = creds(p); ru = row["redirect"]; aid = row["area"]; by = user["username"]
    from . import connector_states as _cs
    try: result = EXCH[p](code, cid, sec, ru, {**row, "realm_id": str(params.get("realmId") or "")}, aid, by)   # Intuit sends the company id with the code
    except Exception as ex:
        _cs.record_rejected(p, ex); raise
    if p == "leadconnector" and result == "crm_pick":
        return "crm_pick"
    _cs.record_ok(p)
    db.audit(by, "oauth_connected", p, f"area {aid}")
    return aid

# ------------------------------------------------------------------ exchanges (each stores into the areas' existing fields)
def _meta(conn, **kw):
    conn = connections.canon(conn)
    with connections.writing():
        v = connections._load(); m = v.setdefault("_oauth", {}).setdefault(conn, {}); m.update({k: x for k, x in kw.items() if x is not None}); connections._save(v)
def oauth_meta(conn): return (connections._load().get("_oauth") or {}).get(connections.canon(conn)) or {}

def _google(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["google"]["token"], data={"code": code, "client_id": cid, "client_secret": sec, "redirect_uri": ru, "grant_type": "authorization_code",
                                             "code_verifier": row["verifier"]})
    rt = j.get("refresh_token")
    if not rt: raise OAuthError("Google didn't return a refresh token.", "Remove the app's access at myaccount.google.com/permissions, then connect again.")
    granted = _guard_scopes("google", aid, j.get("scope"))
    who = _get("https://openidconnect.googleapis.com/v1/userinfo", {"Authorization": f"Bearer {j.get('access_token')}"})
    base = {"client_id": cid, "client_secret": connections.platform_ref("OPERATOR_GOOGLE_CLIENT_SECRET"), "refresh_token": rt}
    conn = {"google_ads": "google_ads", "booking": "google_calendar", "sheets": "sheets", "email_send": "email_send"}[aid]
    if aid == "booking": base["calendar_id"] = "primary"
    if aid == "email_send": base.update(provider="gmail", from_email=who.get("email") or "", from_name=who.get("name") or "")
    if aid == "google_ads":
        dev = env("OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN")   # optional: Google retired developer tokens on 9 Sep 2026 (access is per Cloud project now)
        if dev: base["developer_token"] = connections.platform_ref("OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN")   # a reference, never the secret itself
        try:
            from .areas import google_ads as GA
            hd = {"Authorization": f"Bearer {j.get('access_token')}", **({"developer-token": dev} if dev else {})}
            r = requests.request("GET", f"{GA.BASE}/customers:listAccessibleCustomers", headers=hd, timeout=15).json()
            ids = [x.split("/")[-1] for x in r.get("resourceNames") or []]
            if len(ids) == 1: base["customer_id"] = ids[0]
            _meta(conn, accounts=ids)
        except Exception: pass
    connections.save(conn, base, by, platform=True); _meta(conn, provider="google", account=who.get("email"), scopes=j.get("scope"), at=time.time())
    _identity(conn, "google", aid, who.get("email"), bool(who.get("email") or who.get("sub")), granted)

def _tiktok(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["tiktok"]["token"], json_body={"app_id": cid, "secret": sec, "auth_code": code})
    if j.get("code") not in (0, None): raise OAuthError(f"TikTok refused the code ({str(j.get('message'))[:100]}).")
    d = j.get("data") or {}; ids = [str(x) for x in d.get("advertiser_ids") or []]
    if not d.get("access_token"): raise OAuthError("TikTok didn't return a token.")
    granted = _guard_scopes("tiktok", aid, d.get("scope"))
    connections.save("tiktok_ads", {"access_token": d["access_token"], **({"advertiser_id": ids[0]} if ids else {})}, by)
    _meta("tiktok_ads", provider="tiktok", accounts=ids, at=time.time())
    me = (_get("https://business-api.tiktok.com/open_api/v1.3/user/info/", {"Access-Token": d["access_token"]}).get("data") or {})
    who = me.get("email") or me.get("display_name") or me.get("core_user_id")
    _identity("tiktok_ads", "tiktok", aid, who, bool(who), granted)

def _stripe(code, cid, sec, ru, row, aid, by):
    # Documented exchange: platform secret key as HTTP Basic user; keep stripe_user_id and act via the Stripe-Account header
    # (the response's access_token / refresh_token are deprecated, so they're not used).
    j = _post(PROV["stripe"]["token"], data={"grant_type": "authorization_code", "code": code}, auth=(sec, ""))
    acct = j.get("stripe_user_id")
    if not acct: raise OAuthError("Stripe didn't return the connected account id.")
    granted = _guard_scopes("stripe", aid, j.get("scope"))
    connections.save("stripe_pay", {"secret_key": connections.platform_ref("OPERATOR_STRIPE_PLATFORM_SECRET_KEY"), "account_id": acct}, by, platform=True)
    _meta("stripe_pay", provider="stripe", account=acct, livemode=j.get("livemode"), at=time.time())
    me = _get("https://api.stripe.com/v1/account", {"Authorization": f"Bearer {sec}", "Stripe-Account": acct})
    ok = me.get("id") == acct
    _identity("stripe_pay", "stripe", aid, (me.get("email") or acct) if ok else None, ok, granted)

def _netlify(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["netlify"]["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cid, "client_secret": sec, "redirect_uri": ru})
    if not j.get("access_token"): raise OAuthError("Netlify didn't return a token.")
    granted = _guard_scopes("netlify", aid, j.get("scope"))
    connections.save("netlify", {"token": j["access_token"]}, by); _meta("netlify", provider="netlify", at=time.time())
    me = _get("https://api.netlify.com/api/v1/user", {"Authorization": f"Bearer {j['access_token']}"})
    who = me.get("email") or me.get("id"); _identity("netlify", "netlify", aid, who, bool(who), granted)

def _calendly(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["calendly"]["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cid, "redirect_uri": ru,
                                               "code_verifier": row["verifier"]}, auth=(cid, sec))   # server apps: client id/secret as HTTP Basic
    if not j.get("access_token"): raise OAuthError("Calendly didn't return a token.")
    granted = _guard_scopes("calendly", aid, j.get("scope"))
    connections.save("calendly", {"token": j["access_token"]}, by)
    _meta("calendly", provider="calendly", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 7200), account=j.get("owner"), at=time.time())
    me = _get("https://api.calendly.com/users/me", {"Authorization": f"Bearer {j['access_token']}"}).get("resource") or {}
    who = me.get("email") or me.get("uri"); _identity("calendly", "calendly", aid, who, bool(who), granted)

def _ghl(code, cid, sec, ru, row, aid, by):
    from . import ghl_oauth
    generation = connections.generation("ghl")
    agency = "oauth.write" in json.loads(row.get("scopes") or "[]")
    try:
        grant = _post(PROV["leadconnector"]["token"], data={"grant_type": "authorization_code", "code": code,
                      "client_id": cid, "client_secret": sec, "redirect_uri": ru, "user_type": "Company" if agency else "Location"})
    except OAuthError as e:
        raise OAuthError("The CRM declined the sign-in. Start again from Connections.", code=e.code) from None
    j = ghl_oauth.resolve(grant, cid, row, by, generation)
    if j is None:
        return "crm_pick"
    _save_ghl(j, row.get("created"), by, generation)


def _save_ghl(j, started, by, generation):
    from . import ghl_oauth
    aid = "ghl_full"
    token, loc, refresh = j["access_token"], ghl_oauth.location_id(j), j.get("refresh_token")
    from . import test_accounts as TA
    why = TA.ghl_location_reason(loc)
    if why: raise OAuthError(why, "Choose an approved sandbox sub-account.")
    granted = _guard_scopes("leadconnector", aid, j.get("scope"))
    url = _ghl_http.url(f"/locations/{loc}")
    try: _ghl_http.check(url, None, None, loc, "oauth_callback")
    except _ghl_http.Refused as e: raise OAuthError(str(e), "Choose an approved sandbox sub-account.") from None
    result = _get(url, _ghl_http.headers(token))
    if not _ghl_http.matches_location(result, loc):
        raise OAuthError("The CRM could not confirm that sub-account. Nothing changed.",
                         "Allow location read access or use a private integration in Connections.", kind="identity")
    meta = {"provider": "leadconnector", "expires_at": _exp(j), "account": loc, "at": time.time()}
    if isinstance(refresh, str) and refresh.strip(): meta["refresh_token"] = refresh
    try:
        connections.save_verified("ghl", {"private_token": token, "location_id": loc}, by, generation,
                                  provider="leadconnector", account=loc, oauth=meta, requested=requested_scopes(aid),
                                  granted=granted, started=started)
    except connections.ConnValueError as exc:
        raise OAuthError(str(exc), "Start the connection again.") from None
    _log.info("crm-authorization result=location_verified")

def _slack(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["slack"]["token"], data={"code": code, "redirect_uri": ru}, auth=(cid, sec))
    tok = j.get("access_token"); hook = j.get("incoming_webhook") or {}
    if not tok: raise OAuthError("Slack didn't return a bot token.")
    granted = _guard_scopes("slack", aid, j.get("scope"))
    connections.save("notify", {"channel": "slack", "token": tok, "target": hook.get("channel_id") or ""}, by)
    sig = env("OPERATOR_SLACK_SIGNING_SECRET")
    connections.save("slack", {"bot_token": tok, **({"signing_secret": sig} if sig else {})}, by)
    _meta("notify", provider="slack", account=(j.get("team") or {}).get("name"), channel=hook.get("channel"), at=time.time())
    me = _get("https://slack.com/api/auth.test", {"Authorization": f"Bearer {tok}"}, method="POST")
    ok = bool(me.get("ok")) and bool(me.get("team_id") or me.get("user_id"))
    who = f"{me.get('team') or (j.get('team') or {}).get('name') or ''}/{me.get('team_id') or ''}".strip("/") if ok else None
    _identity("notify", "slack", aid, who, ok, granted); _identity("slack", "slack", aid, who, ok, granted)

def _microsoft(code, cid, sec, ru, row, aid, by):
    j = _post(_url("microsoft", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid,
                                                "client_secret": sec, "code_verifier": row["verifier"], "scope": " ".join(requested_scopes(aid))})
    if not j.get("access_token"): raise OAuthError("Microsoft didn't return a token.")
    if not j.get("refresh_token"): raise OAuthError("Microsoft didn't return a refresh token.", "Connect again and accept the 'maintain access' (offline_access) permission.")
    granted = _guard_scopes("microsoft", aid, j.get("scope"))
    who = _get("https://graph.microsoft.com/v1.0/me", {"Authorization": f"Bearer {j['access_token']}"})
    acct = who.get("mail") or who.get("userPrincipalName")
    conn = AREA_CONN[aid]
    connections.save(conn, {"token": j["access_token"]}, by)
    _meta(conn, provider="microsoft", refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 3600), account=acct, scopes=j.get("scope"), at=time.time())
    _identity(conn, "microsoft", aid, acct, bool(acct or who.get("id")), granted)

def _notion(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["notion"]["token"], json_body={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))   # Basic + JSON
    if not j.get("access_token"): raise OAuthError("Notion didn't return a token.")
    ver = env("OPERATOR_NOTION_VERSION") or NOTION_VERSION_DEFAULT
    who = _get("https://api.notion.com/v1/users/me", {"Authorization": f"Bearer {j['access_token']}", "Notion-Version": ver})
    owner = ((j.get("owner") or {}).get("user") or {})
    acct = ((owner.get("person") or {}).get("email")) or j.get("workspace_name") or who.get("name")
    connections.save("notion", {"token": j["access_token"], "workspace_id": j.get("workspace_id") or "", "workspace_name": j.get("workspace_name") or "",
                                "bot_id": j.get("bot_id") or ""}, by)
    m = dict(provider="notion", account=acct, at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 3600))   # only when Notion issues one
    _meta("notion", **m)
    _identity("notion", "notion", aid, acct, bool(who.get("id") or who.get("bot")), [])

def _airtable(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["airtable"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid,
                                               "code_verifier": row["verifier"]}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Airtable didn't return a token.")
    granted = _guard_scopes("airtable", aid, j.get("scope"))
    who = _get("https://api.airtable.com/v0/meta/whoami", {"Authorization": f"Bearer {j['access_token']}"})
    connections.save("airtable", {"token": j["access_token"]}, by)
    _meta("airtable", provider="airtable", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 3600),
          account=who.get("email") or who.get("id"), scopes=j.get("scope"), at=time.time())
    _identity("airtable", "airtable", aid, who.get("email") or who.get("id"), bool(who.get("id")), granted)

def _clickup(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["clickup"]["token"], json_body={"client_id": cid, "client_secret": sec, "code": code})   # body, not query string: keeps the secret out of URLs
    if not j.get("access_token"): raise OAuthError("ClickUp didn't return a token.")
    u = (_get("https://api.clickup.com/api/v2/user", {"Authorization": f"Bearer {j['access_token']}"}) or {}).get("user") or {}
    acct = u.get("email") or u.get("username") or (str(u["id"]) if u.get("id") else None)
    connections.save("clickup", {"token": j["access_token"]}, by)
    _meta("clickup", provider="clickup", account=acct, at=time.time())
    _identity("clickup", "clickup", aid, acct, bool(u.get("id")), [])

def _asana(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["asana"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid,
                                            "client_secret": sec, "code_verifier": row["verifier"]})
    if not j.get("access_token"): raise OAuthError("Asana didn't return a token.")
    granted = _guard_scopes("asana", aid, j.get("scope"))
    who = (_get("https://app.asana.com/api/1.0/users/me", {"Authorization": f"Bearer {j['access_token']}"}) or {}).get("data") or {}
    acct = who.get("email") or (j.get("data") or {}).get("email") or who.get("name")
    connections.save("asana", {"token": j["access_token"]}, by)
    _meta("asana", provider="asana", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 3600),
          account=acct, scopes=j.get("scope"), at=time.time())
    _identity("asana", "asana", aid, acct, bool(who.get("gid")), granted)

def _dropbox(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["dropbox"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "code_verifier": row["verifier"]},
              auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Dropbox didn't return a token.")
    if not j.get("refresh_token"): raise OAuthError("Dropbox didn't return a refresh token.", "Connect again; MBang AI asks for offline access.")
    granted = _guard_scopes("dropbox", aid, j.get("scope"))
    who = _get("https://api.dropboxapi.com/2/users/get_current_account", {"Authorization": f"Bearer {j['access_token']}"}, method="POST")   # no body
    acct = who.get("email") or (who.get("name") or {}).get("display_name") or who.get("account_id")
    connections.save("dropbox", {"token": j["access_token"]}, by)
    _meta("dropbox", provider="dropbox", refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 14400),
          account=acct, scopes=j.get("scope"), at=time.time())
    _identity("dropbox", "dropbox", aid, acct, bool(who.get("account_id")), granted)

def _monday(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["monday"]["token"], data={"code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("monday.com didn't return a token.")
    granted = _guard_scopes("monday", aid, j.get("scope"))
    me = ((_get("https://api.monday.com/v2", {"Authorization": j["access_token"], "Content-Type": "application/json",
                                             "API-Version": env("OPERATOR_MONDAY_VERSION") or "2026-10"}, method="POST",
                data=json.dumps({"query": "query { me { id name email } }"})) or {}).get("data") or {}).get("me") or {}
    acct = me.get("email") or me.get("name")
    connections.save("monday", {"token": j["access_token"]}, by)
    _meta("monday", provider="monday", account=acct, scopes=j.get("scope"), at=time.time())
    _identity("monday", "monday", aid, acct, bool(me.get("id")), granted)

def _mailchimp(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["mailchimp"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("Mailchimp didn't return a token.")
    md = _get("https://login.mailchimp.com/oauth2/metadata", {"Authorization": f"OAuth {j['access_token']}"})
    dc = str(md.get("dc") or "").strip()
    if not re.match(r"^[a-z]{2,5}[0-9]{1,3}$", dc): raise OAuthError("Mailchimp didn't say which data centre the account is on.", "Start the connection again.")
    acct = (md.get("login") or {}).get("email") or md.get("accountname")
    connections.save("mailchimp", {"token": j["access_token"], "dc": dc}, by)
    _meta("mailchimp", provider="mailchimp", account=acct, at=time.time())
    _identity("mailchimp", "mailchimp", aid, acct, bool(md.get("user_id") or md.get("login")), [])

def _klaviyo(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["klaviyo"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "code_verifier": row["verifier"]}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Klaviyo didn't return a token.")
    granted = _guard_scopes("klaviyo", aid, j.get("scope"))
    from .areas import klaviyo as _kl
    acc = (_get("https://a.klaviyo.com/api/accounts/", {"Authorization": f"Bearer {j['access_token']}", "revision": _kl._rev(), "Accept": "application/vnd.api+json"}).get("data") or [{}])[0]
    ci = (acc.get("attributes") or {}).get("contact_information") or {}
    acct = ci.get("default_sender_email") or ci.get("organization_name") or acc.get("id")
    connections.save("klaviyo", {"token": j["access_token"]}, by)
    _meta("klaviyo", provider="klaviyo", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 3600),
          account=acct, scopes=j.get("scope"), at=time.time())
    _identity("klaviyo", "klaviyo", aid, acct, bool(acc.get("id")), granted)

def _typeform(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["typeform"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("Typeform didn't return a token.")
    granted = _guard_scopes("typeform", aid, j.get("scope"))
    who = _get("https://api.typeform.com/me", {"Authorization": f"Bearer {j['access_token']}"})
    acct = who.get("email") or who.get("alias")
    connections.save("typeform", {"token": j["access_token"]}, by)
    m = dict(provider="typeform", account=acct, scopes=j.get("scope"), at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 604800))
    _meta("typeform", **m)
    _identity("typeform", "typeform", aid, acct, bool(acct), granted)

def _kit(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["kit"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("Kit didn't return a token.")
    granted = _guard_scopes("kit", aid, j.get("scope"))
    who = _get("https://api.kit.com/v4/account", {"Authorization": f"Bearer {j['access_token']}"})
    a = who.get("account") or {}
    acct = (who.get("user") or {}).get("email") or a.get("primary_email_address") or a.get("name")
    connections.save("kit", {"token": j["access_token"]}, by)
    m = dict(provider="kit", account=acct, scopes=j.get("scope"), at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 7200))
    _meta("kit", **m)
    _identity("kit", "kit", aid, acct, bool(a.get("id")), granted)

def _close(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["close"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("Close didn't return a token.")
    granted = _guard_scopes("close", aid, j.get("scope"))
    who = _get("https://api.close.com/api/v1/me/", {"Authorization": f"Bearer {j['access_token']}"})
    acct = who.get("email") or ((who.get("organizations") or [{}])[0]).get("name")
    connections.save("close", {"token": j["access_token"]}, by)
    _meta("close", provider="close", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 3600),
          account=acct, scopes=j.get("scope"), at=time.time())
    _identity("close", "close", aid, acct, bool(who.get("id")), granted)

def _salesforce(code, cid, sec, ru, row, aid, by):
    from .areas import salesforce as _sf
    j = _post(_url("salesforce", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid,
                                                  "client_secret": sec, "code_verifier": row["verifier"]})
    if not j.get("access_token"): raise OAuthError("Salesforce didn't return a token.")
    inst = str(j.get("instance_url") or "").rstrip("/")
    if not _sf.instance_ok(inst): raise OAuthError("Salesforce didn't return a valid instance URL.", "Start the connection again.")
    granted = _guard_scopes("salesforce", aid, j.get("scope"))
    idu = str(j.get("id") or "")
    h = (urllib.parse.urlparse(idu).hostname or "").lower()
    who = _get(idu, {"Authorization": f"Bearer {j['access_token']}"}) if idu.startswith("https://") and (h.endswith(".salesforce.com") or h.endswith(".force.com")) else {}
    acct = who.get("username") or who.get("email") or who.get("organization_id")
    connections.save("salesforce", {"token": j["access_token"], "instance_url": inst}, by)
    _meta("salesforce", provider="salesforce", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 7200),
          account=acct, identity_url=idu, org_id=who.get("organization_id"), scopes=j.get("scope"), at=time.time())
    _identity("salesforce", "salesforce", aid, acct, bool(who.get("user_id")), granted)

def _pipedrive(code, cid, sec, ru, row, aid, by):
    from .areas import pipedrive as _pd
    j = _post(PROV["pipedrive"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Pipedrive didn't return a token.")
    dom = str(j.get("api_domain") or "").rstrip("/")
    if not _pd.domain_ok(dom): raise OAuthError("Pipedrive didn't return a valid company domain.", "Start the connection again.")
    who = (_get(f"{dom}/api/v1/users/me", {"Authorization": f"Bearer {j['access_token']}"}).get("data")) or {}
    acct = who.get("email") or who.get("company_name")
    connections.save("pipedrive", {"token": j["access_token"], "api_domain": dom}, by)
    _meta("pipedrive", provider="pipedrive", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 3600),
          account=acct, scopes=j.get("scope"), at=time.time())
    _identity("pipedrive", "pipedrive", aid, acct, bool(who.get("id")), _split(j.get("scope")))

def _keap(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["keap"]["token"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("Keap didn't return a token.")
    granted = _guard_scopes("keap", aid, j.get("scope"))
    who = _get("https://api.infusionsoft.com/crm/rest/v1/oauth/connect/userinfo", {"Authorization": f"Bearer {j['access_token']}"})
    app_host = next((x.split("|", 1)[1] for x in _split(j.get("scope")) if "|" in x), "")
    acct = who.get("email") or app_host or None
    connections.save("keap", {"token": j["access_token"]}, by)
    _meta("keap", provider="keap", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 86400),
          account=acct, app=app_host, scopes=j.get("scope"), at=time.time())
    _identity("keap", "keap", aid, acct, bool(who.get("sub") or who.get("email")), granted)

def _clickfunnels(code, cid, sec, ru, row, aid, by):
    j = _post(_url("clickfunnels", "token"), json_body={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec},
              headers={"User-Agent": "MBangAI/1.0 (+https://mbangai.com/support)", "Content-Type": "application/json"})
    if not j.get("access_token"): raise OAuthError("ClickFunnels didn't return a token.")
    keep = {k: v for k, v in (connections.get("clickfunnels") or {}).items() if k in ("team_url", "workspace_id") and v}   # a reconnect keeps the pasted workspace
    connections.save("clickfunnels", {"token": j["access_token"], **keep}, by)
    m = dict(provider="clickfunnels", account=None, at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 7200))
    _meta("clickfunnels", **m)
    _identity("clickfunnels", "clickfunnels", aid, None, False, _split(j.get("scope")))     # no documented who-am-I yet; the card's test checks the workspace

def _discord(code, cid, sec, ru, row, aid, by):
    j = _post(_url("discord", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Discord didn't return a token.")
    granted = _guard_scopes("discord", aid, j.get("scope"))
    g = j.get("guild") if isinstance(j.get("guild"), dict) else {}
    gid = str(g.get("id") or "") if re.fullmatch(r"\d{15,21}", str(g.get("id") or "")) else ""
    connections.save("discord", {"access_token": j["access_token"], "guild_id": gid, "guild_name": str(g.get("name") or "")[:100]}, by)
    m = dict(provider="discord", account=(str(g.get("name") or "")[:100] or gid) or None, guild_id=gid or None, at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 604800))
    _meta("discord", **m)
    me = _get("https://discord.com/api/users/@me", {"Authorization": f"Bearer {j['access_token']}"})
    # verified only when Discord says who connected AND which server the bot joined; without a guild the member re-connects and picks one
    _identity("discord", "discord", aid, (g.get("name") or me.get("username")) or None, bool(me.get("id") and gid), granted)

def _pinterest(code, cid, sec, ru, row, aid, by):
    d = {"grant_type": "authorization_code", "code": code, "redirect_uri": ru}
    if row.get("verifier"): d["code_verifier"] = row["verifier"]
    j = _post(_url("pinterest", "token"), data=d, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Pinterest didn't return a token.")
    granted = _guard_scopes("pinterest", aid, j.get("scope"))
    conn = AREA_CONN[aid]
    keep = {k: v for k, v in (connections.get(conn) or {}).items() if k == "ad_account_id" and v}   # a reconnect keeps the pasted ad account
    connections.save(conn, {"token": j["access_token"], **keep}, by)
    m = dict(provider="pinterest", account=None, at=time.time())
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 2592000))
    me = _get("https://api.pinterest.com/v5/user_account", {"Authorization": f"Bearer {j['access_token']}"})
    m["account"] = me.get("username") or None
    _meta(conn, **m)
    _identity(conn, "pinterest", aid, me.get("username"), bool(me.get("username")), granted)

def _linkedin(code, cid, sec, ru, row, aid, by):
    j = _post(_url("linkedin", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid, "client_secret": sec})
    if not j.get("access_token"): raise OAuthError("LinkedIn didn't return a token.")
    granted = _guard_scopes("linkedin", aid, j.get("scope"))
    conn = AREA_CONN[aid]
    me = _get("https://api.linkedin.com/v2/userinfo", {"Authorization": f"Bearer {j['access_token']}"})
    sub_ = str(me.get("sub") or "")
    vals = {"token": j["access_token"]}
    if conn == "linkedin" and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sub_): vals["person_urn"] = "urn:li:person:" + sub_
    if conn == "linkedin_ads": vals.update({k: v for k, v in (connections.get(conn) or {}).items() if k == "ad_account_id" and v})
    connections.save(conn, vals, by)
    m = dict(provider="linkedin", account=me.get("name") or me.get("email") or None, at=time.time(), expires_at=time.time() + int(j.get("expires_in") or 5184000))
    if j.get("refresh_token"): m["refresh_token"] = j["refresh_token"]   # only partner apps get one; otherwise the card asks for a reconnect at expiry
    _meta(conn, **m)
    _identity(conn, "linkedin", aid, m["account"], bool(sub_), granted)

def _paypal(code, cid, sec, ru, row, aid, by):
    j = _post(_url("paypal", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("PayPal didn't return a token.")
    api = _url("paypal", "token").rsplit("/v1/", 1)[0]
    me = _get(f"{api}/v1/identity/oauth2/userinfo?schema=paypalv1.1", {"Authorization": f"Bearer {j['access_token']}"})
    pid = str(me.get("payer_id") or "")
    pid = pid if re.fullmatch(r"[A-Z0-9]{8,20}", pid) else ""
    em = next((e.get("value") for e in (me.get("emails") or []) if isinstance(e, dict) and e.get("primary")), None) or me.get("email")
    connections.save("paypal_pay", {"token": j["access_token"], "merchant_id": pid, "email": str(em or "")[:200]}, by)
    m = dict(provider="paypal", account=em or pid or None, at=time.time(), mode="live" if "sandbox" not in api else "sandbox")
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 28800))
    _meta("paypal_pay", **m)
    # PayPal echoes every scope enabled on the app, so the grant is recorded as returned rather than refused as "wider".
    _identity("paypal_pay", "paypal", aid, em or pid or None, bool(pid), _split(j.get("scope")))

def _exp(j):
    """Expiry as epoch seconds: expires_in (seconds) or an ISO expires_at (Square); default one hour."""
    if j.get("expires_in"):
        try: return time.time() + int(j["expires_in"])
        except (TypeError, ValueError, OverflowError): pass
    try: return datetime.datetime.fromisoformat(str(j["expires_at"]).replace("Z", "+00:00")).timestamp()
    except Exception: return time.time() + 3600

def _square(code, cid, sec, ru, row, aid, by):
    j = _post(_url("square", "token"), json_body={"client_id": cid, "client_secret": sec, "code": code, "grant_type": "authorization_code", "redirect_uri": ru})
    if not j.get("access_token"): raise OAuthError("Square didn't return a token.")
    api = _url("square", "token").rsplit("/oauth2/", 1)[0]
    locs = _get(f"{api}/v2/locations", {"Authorization": f"Bearer {j['access_token']}", "Square-Version": env("OPERATOR_SQUARE_VERSION") or "2025-10-16"}).get("locations") or []
    act = [l for l in locs if isinstance(l, dict) and l.get("status") == "ACTIVE" and l.get("id")]
    mid = str(j.get("merchant_id") or (act[0].get("merchant_id") if act else "") or "")
    connections.save("square_pay", {"token": j["access_token"], "merchant_id": mid, "location_id": act[0]["id"] if len(act) == 1 else ""}, by)
    m = dict(provider="square", account=(act[0].get("business_name") or act[0].get("name")) if act else mid or None, at=time.time(),
             mode="live" if _square_live() else "sandbox", locations=len(act), expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("square_pay", **m)
    _identity("square_pay", "square", aid, m["account"], bool(mid and act), [])   # Square doesn't echo scopes; the requested set is recorded

# ---- Whop: find the member's own business (t947u). The token the member just granted can list the business accounts they own or manage
# (GET /accounts, scope company:basic:read, API version pinned because the list/param names changed between versions). The business id
# (biz_...) is not a secret. One business -> saved; several -> the member picks one on the card; none or an error -> plain words on the card.
WHOP_API_VERSION = "2026-12-04-3"
_WHOP_BIZ = re.compile(r"biz_[A-Za-z0-9]{6,40}")
def whop_api_base(): return ("https://sandbox-api.whop.com" if whop_sandbox() else "https://api.whop.com") + "/api/v1"
def whop_headers(token): return {"Authorization": f"Bearer {token}", "Api-Version-Date": WHOP_API_VERSION, "Accept": "application/json"}

def whop_companies(token):
    """([{"id", "title"}], state): state is ok | scope (Whop said the token may not list businesses) | error. Never raises, never logs the token."""
    out, after = [], ""
    for _ in range(4):
        params = {"first": 50}
        if after: params["after"] = after
        try: r = requests.request("GET", whop_api_base() + "/accounts", headers=whop_headers(token), params=params, timeout=15)
        except Exception: return out, "error"
        if r.status_code in (401, 403): return out, "scope"
        if r.status_code >= 400: return out, "error"
        try: j = r.json()
        except ValueError: return out, "error"
        if not isinstance(j, dict): return out, "error"
        for x in j.get("data") or []:
            i = str((x or {}).get("id") or "")
            if _WHOP_BIZ.fullmatch(i) and (x.get("status") or "active") != "suspended" and not any(o["id"] == i for o in out):
                out.append({"id": i, "title": str(x.get("title") or x.get("business_name") or x.get("route") or i)[:80]})
        pi = j.get("page_info") or {}
        if pi.get("has_next_page") and pi.get("end_cursor"): after = str(pi["end_cursor"])
        else: break
    return out, "ok"

def _whop(code, cid, sec, ru, row, aid, by):
    j = _post(_url("whop", "token"), json_body={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "client_id": cid,
                                                "client_secret": sec, "code_verifier": row["verifier"]})
    if not j.get("access_token"): raise OAuthError("Whop didn't return a token.")
    granted = _guard_scopes("whop", aid, j.get("scope"))
    me = _get(_url("whop", "token").replace("/oauth/token", "/oauth/userinfo"), {"Authorization": f"Bearer {j['access_token']}"})
    sub_ = str(me.get("sub") or "")
    keep = connections.get("whop", "company_id") or ""                         # reconnect keeps the business already chosen (when it is still theirs)
    cos, why = whop_companies(j["access_token"])
    ids = [c["id"] for c in cos]
    if why == "ok":
        chosen = keep if keep in ids else (ids[0] if len(ids) == 1 else "")
        state = "set" if chosen else ("choose" if len(ids) > 1 else "none")
    else: chosen, state = keep, ("set" if keep else why)                       # Whop didn't answer: never drop what was already chosen
    connections.save("whop", {"token": j["access_token"], "company_id": chosen}, by)
    m = dict(provider="whop", account=me.get("email") or me.get("preferred_username") or sub_ or None, at=time.time(), expires_at=_exp(j),
             company_state=state, company_choices=(cos if state == "choose" else []),
             company_name=next((c["title"] for c in cos if c["id"] == chosen), None) if chosen else "")
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("whop", **m)
    _identity("whop", "whop", aid, m["account"], sub_.startswith("user_"), granted)

WHOP_SETUP_NOTE = {
    "choose": "Choose which Whop business MBang AI should use.",
    "none": "Whop didn't list a business for this login. Sign in with the Whop account that owns or manages your business, then press Connect again.",
    "scope": "Whop needs one more permission before MBang AI can find your business. Press Reconnect and approve it.",
    "error": "Whop didn't answer when MBang AI looked for your business. Press Reconnect to try again.",
}
def setup_note(cid):
    """A plain sentence when a sign-in succeeded but the connection isn't finished (Whop: which business), else ''."""
    cid = connections.canon(cid)
    if cid != "whop" or connections.has("whop"): return ""
    if not connections.get("whop", "token"): return ""
    return WHOP_SETUP_NOTE.get(str(oauth_meta("whop").get("company_state") or ""), "")

def pending_pick(cid):
    """The choice the member still has to make on this card ({field, label, choices, endpoint}) or None. Business ids aren't secrets."""
    cid = connections.canon(cid)
    if cid != "whop" or connections.has("whop") or not connections.get("whop", "token"): return None
    m = oauth_meta("whop"); ch = [c for c in (m.get("company_choices") or []) if isinstance(c, dict) and _WHOP_BIZ.fullmatch(str(c.get("id") or ""))]
    if m.get("company_state") != "choose" or len(ch) < 2: return None
    return {"field": "company_id", "label": "Which Whop business should MBang AI use?", "choices": [{"id": c["id"], "title": c.get("title") or c["id"]} for c in ch],
            "endpoint": "/api/oauth/whop/pick"}

def pick(provider, value, by):
    """Save the member's choice. Only an id Whop itself listed for this login is accepted. Returns the chosen {id, title}."""
    pk = pending_pick("whop") if provider == "whop" else None
    if not pk: raise ValueError("There's nothing to choose right now.")
    hit = next((c for c in pk["choices"] if c["id"] == str(value or "").strip()), None)
    if not hit: raise ValueError("That isn't one of the businesses Whop listed for your login.")
    connections.save("whop", {"company_id": hit["id"]}, by)
    _meta("whop", company_state="set", company_choices=[], company_name=hit["title"])
    return hit

def _quickbooks(code, cid, sec, ru, row, aid, by):
    realm = row.get("realm_id") or ""
    if not realm.isdigit(): raise OAuthError("QuickBooks didn't say which company was picked.", "Start the connection again and choose a company.")
    j = _post(_url("quickbooks", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("QuickBooks didn't return a token.")
    live = (env("OPERATOR_QUICKBOOKS_MODE") or "sandbox").strip().lower() == "live"
    h = "https://quickbooks.api.intuit.com" if live else "https://sandbox-quickbooks.api.intuit.com"
    co = (_get(f"{h}/v3/company/{realm}/companyinfo/{realm}?minorversion=75", {"Authorization": f"Bearer {j['access_token']}"}).get("CompanyInfo") or {})
    connections.save("quickbooks", {"token": j["access_token"], "realm_id": realm}, by)
    m = dict(provider="quickbooks", account=co.get("CompanyName") or realm, at=time.time(), mode="live" if live else "sandbox", expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("quickbooks", **m)
    _identity("quickbooks", "quickbooks", aid, m["account"], bool(co.get("CompanyName")), [])   # Intuit doesn't echo scopes

def _xero(code, cid, sec, ru, row, aid, by):
    j = _post(_url("xero", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "code_verifier": row["verifier"]}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Xero didn't return a token.")
    try:
        r = requests.request("GET", "https://api.xero.com/connections", headers={"Authorization": f"Bearer {j['access_token']}", "Accept": "application/json"}, timeout=15)
        cons = r.json() if r.status_code < 400 else []
    except Exception: cons = []
    orgs = [{"tenant_id": c.get("tenantId"), "name": str(c.get("tenantName") or "")[:120]} for c in (cons if isinstance(cons, list) else [])
            if isinstance(c, dict) and c.get("tenantId") and c.get("tenantType", "ORGANISATION") == "ORGANISATION"]
    keep = connections.get("xero", "tenant_id") or ""
    tid = orgs[0]["tenant_id"] if len(orgs) == 1 else (keep if keep in {o["tenant_id"] for o in orgs} else "")
    connections.save("xero", {"token": j["access_token"], "tenant_id": tid}, by)
    name = next((o["name"] for o in orgs if o["tenant_id"] == tid), None)
    m = dict(provider="xero", account=name or (f"{len(orgs)} organisations: pick one" if orgs else None), at=time.time(), orgs=orgs[:50], expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("xero", **m)
    _identity("xero", "xero", aid, name, bool(tid), _split(j.get("scope")))   # Xero may map legacy scopes, so the grant is recorded as returned

def _canva(code, cid, sec, ru, row, aid, by):
    j = _post(_url("canva", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "code_verifier": row["verifier"]}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Canva didn't return a token.")
    granted = _guard_scopes("canva", aid, j.get("scope"))
    hd = {"Authorization": f"Bearer {j['access_token']}"}
    uid = str((_get("https://api.canva.com/rest/v1/users/me", hd).get("team_user") or {}).get("user_id") or "")
    name = (_get("https://api.canva.com/rest/v1/users/me/profile", hd).get("profile") or {}).get("display_name")
    connections.save("canva", {"token": j["access_token"], "user_id": uid}, by)
    m = dict(provider="canva", account=name or uid or None, at=time.time(), expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("canva", **m)
    _identity("canva", "canva", aid, m["account"], bool(uid), granted)

def _vimeo(code, cid, sec, ru, row, aid, by):
    j = _post(_url("vimeo", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru}, auth=(cid, sec))
    if not j.get("access_token"): raise OAuthError("Vimeo didn't return a token.")
    granted = _guard_scopes("vimeo", aid, j.get("scope"))
    u = j.get("user") or _get("https://api.vimeo.com/me", {"Authorization": f"Bearer {j['access_token']}"})
    connections.save("vimeo", {"token": j["access_token"]}, by)
    _meta("vimeo", provider="vimeo", account=u.get("name") or u.get("link") or None, at=time.time())
    _identity("vimeo", "vimeo", aid, u.get("name") or None, bool(u.get("uri")), granted)

def _tiktok_content(code, cid, sec, ru, row, aid, by):
    j = _post(_url("tiktok_content", "token"), data={"client_key": cid, "client_secret": sec, "code": code, "grant_type": "authorization_code", "redirect_uri": ru},
              headers={"Content-Type": "application/x-www-form-urlencoded"})
    if not j.get("access_token"): raise OAuthError("TikTok didn't return a token.")
    granted = _guard_scopes("tiktok_content", aid, j.get("scope"))
    u = ((_get("https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name", {"Authorization": f"Bearer {j['access_token']}"}).get("data") or {}).get("user") or {})
    oid = str(j.get("open_id") or u.get("open_id") or "")
    connections.save("tiktok_content", {"token": j["access_token"], "open_id": oid}, by)
    m = dict(provider="tiktok_content", account=u.get("display_name") or oid or None, at=time.time(), mode="production" if _ttc_prod() else "sandbox", expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("tiktok_content", **m)
    _identity("tiktok_content", "tiktok_content", aid, m["account"], bool(u.get("open_id")), granted)

FIGMA_TOKEN = "https://api.figma.com/v1/oauth/token"
FIGMA_REFRESH = "https://api.figma.com/v1/oauth/refresh"
FIGMA_FAKE_REFRESH = "mbang-creds-check-invalid-token"

def cred_candidates(name):
    """[(env name, value)] for every name that could supply `name`: the canonical OPERATOR_* name first, then its aliases. env() returns the
    FIRST one that is set, so a stale canonical value silently beats a fresh unprefixed one. Values stay in memory; callers log names only."""
    return [(n, v) for n in (name, *ENV_ALIAS.get(name, ())) for v in [_raw(n)] if v]

def cred_report(p):
    """Names, lengths and agreement of the credentials p uses. Never a secret value (the client id is public, so it is included)."""
    out = {}
    for what, name in zip(("id", "secret"), _envn(p)):
        c = cred_candidates(name); v = env(name)
        out[what] = {"used": next((n for n, x in c if x == v), name if v else ""), "set": bool(v), "length": len(v),
                     "names_set": [n for n, _ in c], "conflict": len({x for _, x in c}) > 1}
    out["id"]["value"] = env(_envn(p)[0])
    return out

def figma_creds_verdict(status, body):
    """('accepted'|'rejected'|'unknown', label) from Figma's refresh endpoint answered with a fake refresh token. Figma's TOKEN endpoint
    answers invalid_grant for a wrong client id, a wrong secret AND a bad code, so it can't tell them apart; the REFRESH endpoint can:
    401 invalid_client is a wrong id/secret pair, 400 anything else means the pair was accepted and only the token was refused."""
    try: j = json.loads(body) if isinstance(body, str) else (body or {})
    except Exception: j = {}
    j = j if isinstance(j, dict) else {}
    err = j.get("error") if isinstance(j.get("error"), str) else ""
    label = _public_code(err, f"HTTP {status}")
    if status >= 500 or status == 429 or 300 <= status < 400: return "unknown", label
    if status == 401 or err == "invalid_client": return "rejected", label
    if status == 400 and err and "required" not in err.lower(): return "accepted", label
    return "unknown", label

def figma_probe(cid, sec, post=None):
    """Ask Figma whether it accepts this client id + secret pair (a deliberately invalid refresh token; no real grant is touched)."""
    try:
        r = (post or requests.request)("POST", FIGMA_REFRESH, data={"refresh_token": FIGMA_FAKE_REFRESH}, auth=(cid, sec), headers={"Accept": "application/json"}, timeout=15, allow_redirects=False)
        return figma_creds_verdict(int(getattr(r, "status_code", 0) or 0), getattr(r, "text", "") or "")
    except Exception as e: return "unknown", type(e).__name__

def figma_doctor():
    """Every id/secret pair the server could be using (canonical name and aliases), each checked against Figma. Names and verdicts only."""
    ids, secs = cred_candidates("OPERATOR_FIGMA_CLIENT_ID"), cred_candidates("OPERATOR_FIGMA_CLIENT_SECRET")
    out = []
    for iname, i in ids:
        for sname, s in secs:
            v, label = figma_probe(i, s)
            out.append({"id_from": iname, "secret_from": sname, "figma_says": v, "detail": label, "in_use": (i, s) == creds("figma")})
    return out

def _figma_refused(e, cid, sec, ru, row):
    """Figma's token endpoint explains nothing (error_description is always 'An error occurred processing your request'), and Render only
    logs request lines, so write down everything that can be checked: the error code, which env names supplied the credentials and their
    lengths, whether a stale alias disagrees, the redirect address, the PKCE verifier length, and whether Figma accepts the id/secret pair."""
    try:
        r = cred_report("figma"); verdict, label = figma_probe(cid, sec)
        _log.warning("oauth figma token exchange refused: error=%s client_id=%s id_from=%s id_conflict=%s secret_from=%s secret_len=%d secret_conflict=%s "
                     "redirect=%s verifier_len=%d state_age_s=%d creds_vs_figma=%s(%s)",
                     getattr(e, "code", "") or "none", cid, r["id"]["used"], r["id"]["conflict"], r["secret"]["used"], r["secret"]["length"], r["secret"]["conflict"],
                     ru, len(row.get("verifier") or ""), int(time.time() - float(row.get("created") or time.time())), verdict, label)
        return verdict
    except Exception: _log.warning("oauth figma token exchange refused: error=%s (diagnostics failed)", getattr(e, "code", "") or "none"); return "unknown"

def _figma(code, cid, sec, ru, row, aid, by):
    try: j = _post(_url("figma", "token"), data={"grant_type": "authorization_code", "code": code, "redirect_uri": ru, "code_verifier": row["verifier"]}, auth=(cid, sec))
    except OAuthError as e:
        verdict = _figma_refused(e, cid, sec, ru, row)
        fix = ("Start the connection again and press Allow straight away: Figma's sign-in codes expire after 30 seconds."
               if verdict != "rejected" else "Figma doesn't accept MBang AI's app credentials, so this can't work until the owner fixes the Figma app settings.")
        raise OAuthError(f"Figma refused the sign-in code ({getattr(e, 'code', '') or 'no reason given'}).", fix, kind=e.kind, code=getattr(e, "code", "")) from None
    if not j.get("access_token"): raise OAuthError("Figma didn't return a token.")
    me = _get("https://api.figma.com/v1/me", {"Authorization": f"Bearer {j['access_token']}"})
    connections.save("figma", {"token": j["access_token"]}, by)
    m = dict(provider="figma", account=me.get("handle") or me.get("email") or j.get("user_id_string") or None, at=time.time(), expires_at=_exp(j))
    if j.get("refresh_token"): m.update(refresh_token=j["refresh_token"])
    _meta("figma", **m)
    _identity("figma", "figma", aid, m["account"], bool(me.get("id")), [])   # Figma doesn't echo scopes

EXCH = {"google": _google, "tiktok": _tiktok, "stripe": _stripe, "netlify": _netlify, "calendly": _calendly, "leadconnector": _ghl, "slack": _slack,
        "microsoft": _microsoft, "notion": _notion, "airtable": _airtable, "clickup": _clickup, "asana": _asana, "dropbox": _dropbox, "monday": _monday, "mailchimp": _mailchimp, "klaviyo": _klaviyo, "typeform": _typeform, "kit": _kit, "close": _close, "salesforce": _salesforce, "pipedrive": _pipedrive, "keap": _keap, "clickfunnels": _clickfunnels, "discord": _discord, "pinterest": _pinterest, "linkedin": _linkedin, "paypal": _paypal, "square": _square, "whop": _whop, "quickbooks": _quickbooks, "xero": _xero, "canva": _canva, "vimeo": _vimeo, "tiktok_content": _tiktok_content, "figma": _figma}
AREA_CONN = {"google_ads": "google_ads", "booking": "google_calendar", "sheets": "sheets", "email_send": "email_send", "tiktok_ads": "tiktok_ads",
             "stripe_pay": "stripe_pay", "publish_site": "netlify", "calendly": "calendly", "ghl_full": "ghl", "notify": "notify", "social_meta": "social_meta",
             **{a: a for a in ("microsoft_mail", "microsoft_calendar", "microsoft_files", "microsoft_teams")}, "notion": "notion", "airtable": "airtable", "clickup": "clickup", "asana": "asana", "dropbox": "dropbox", "monday": "monday", "mailchimp": "mailchimp", "klaviyo": "klaviyo", "typeform": "typeform", "kit": "kit", "close": "close", "salesforce": "salesforce", "pipedrive": "pipedrive", "keap": "keap", "clickfunnels": "clickfunnels", "community_discord": "discord", "pinterest": "pinterest", "pinterest_ads": "pinterest_ads", "linkedin": "linkedin", "linkedin_ads": "linkedin_ads", "paypal_pay": "paypal_pay", "square_pay": "square_pay", "whop": "whop", "quickbooks": "quickbooks", "xero": "xero", "canva": "canva", "vimeo": "vimeo", "tiktok_content": "tiktok_content", "figma": "figma"}

# ------------------------------------------------------------------ refresh (before use) and revoke (on disconnect)
TOKEN_FIELD = {"calendly": ("calendly", "token"), "leadconnector": ("ghl", "private_token"), "microsoft": (None, "token"), "notion": (None, "token"), "airtable": (None, "token"), "asana": (None, "token"), "dropbox": (None, "token"), "klaviyo": (None, "token"), "typeform": (None, "token"), "kit": (None, "token"), "close": (None, "token"), "salesforce": (None, "token"), "pipedrive": (None, "token"), "keap": (None, "token"), "clickfunnels": (None, "token"), "discord": (None, "access_token"), "pinterest": (None, "token"), "linkedin": (None, "token"), "paypal": (None, "token"), "square": (None, "token"), "whop": (None, "token"), "quickbooks": (None, "token"), "xero": (None, "token"), "canva": (None, "token"), "tiktok_content": (None, "token"), "figma": (None, "token")}   # [1] is the vault field
REFRESH_MAX_ATTEMPTS = int(os.environ.get("OPERATOR_OAUTH_REFRESH_ATTEMPTS", "3"))   # consecutive failures before we stop trying for a while
REFRESH_BACKOFF_S = int(os.environ.get("OPERATOR_OAUTH_REFRESH_BACKOFF_S", "900"))
_RL, _RLOCKS = threading.Lock(), {}
def _rlock(key):
    with _RL: return _RLOCKS.setdefault(key, threading.Lock())
def _needs_refresh(m): return bool(m.get("refresh_token")) and (m.get("expires_at") or 0) <= time.time() + 300

def fresh(conn, values):
    """Called when an area runs live: swaps in a new access token if it expires within 5 minutes. Never raises (the call itself
    reports auth errors). Single-flight per (tenant, connection); after REFRESH_MAX_ATTEMPTS consecutive failures no retry until
    the back-off passes (state refresh_failed); invalid_grant marks the grant revoked and tells the owner (state revoked)."""
    conn = connections.canon(conn)
    generation = connections.generation(conn)
    m = oauth_meta(conn); p = m.get("provider")
    if p not in TOKEN_FIELD or not _needs_refresh(m): return values
    if connections._flag(conn) == "revoked" or (m.get("refresh_block_until") or 0) > time.time(): return values
    field = TOKEN_FIELD[p][1]
    with _rlock((connections._scope(), conn)):
        m = oauth_meta(conn)                                                      # re-read: another thread may have just refreshed
        if generation != connections.generation(conn) or connections._flag(conn) == "revoked": return {}
        if m.get("provider") != p: return {}
        if not _needs_refresh(m): return _refreshed_values(conn, values, field, connections.get(conn, field) or values.get(field))
        if (m.get("refresh_block_until") or 0) > time.time(): return values
        try:
            cid, sec = creds(p)
            d = {"grant_type": "refresh_token", "refresh_token": m["refresh_token"], "client_id": cid}
            if p == "leadconnector":
                loc = values.get("location_id")
                if not loc or m.get("account") != loc:
                    raise OAuthError("Reconnect the CRM to confirm the sub-account.", code="invalid_grant")
                d.update(client_secret=sec, user_type="Location")
            if p == "microsoft": d.update(client_secret=sec)
            if p == "asana": d.update(client_secret=sec, redirect_uri=redirect_uri(p))
            if p in ("typeform", "close", "salesforce", "clickfunnels", "linkedin"): d.update(client_secret=sec)
            if p == "square": j = _post(_url(p, "token"), json_body={"client_id": cid, "client_secret": sec, "grant_type": "refresh_token", "refresh_token": m["refresh_token"]})
            elif p == "tiktok_content": j = _post(_url(p, "token"), data={"client_key": cid, "client_secret": sec, "grant_type": "refresh_token", "refresh_token": m["refresh_token"]})
            elif p == "figma": j = _post(FIGMA_REFRESH, data={"refresh_token": m["refresh_token"]}, auth=(cid, sec))
            elif p == "whop": j = _post(_url(p, "token"), json_body={"grant_type": "refresh_token", "refresh_token": m["refresh_token"], "client_id": cid, "client_secret": sec})   # t963u: Whop answers invalid_client "client_secret is required" without it
            elif p == "notion": j = _post(_url(p, "token"), json_body={"grant_type": "refresh_token", "refresh_token": m["refresh_token"]}, auth=(cid, sec))
            else: j = _post(_url(p, "token"), data=d, auth=(cid, sec) if p in ("calendly", "airtable", "dropbox", "klaviyo", "pipedrive", "keap", "discord", "pinterest", "paypal", "quickbooks", "xero", "canva") else None)   # both rotate the refresh token: always keep the newest
            if p == "leadconnector":
                from . import ghl_oauth
                if (j.get("locationId", loc) != loc or j.get("location_id", loc) != loc
                        or ghl_oauth.kind(j) not in ("", "location")):
                    raise OAuthError("The CRM refresh response did not match the connected location.", code="invalid_grant")
            for key in ("access_token", "refresh_token"):
                value = j.get(key)
                if key == "refresh_token" and value is None:
                    continue
                if not isinstance(value, str) or not value.strip() or value.strip().startswith(connections.PLATFORM_PREFIX):
                    raise OAuthError("invalid token in the refresh response")
        except Exception as exc:
            return _finish_refresh(conn, generation, m, field, values, error=exc)
        return _finish_refresh(conn, generation, m, field, values, response=j)


def _refreshed_values(conn, values, field, token):
    result = {**values, field: token}
    if conn == "ghl" and field == "private_token":
        result["token"] = token
    return result


def _finish_refresh(conn, generation, before, field, values, *, response=None, error=None):
    """Commit a rotation together with its metadata only if the grant still matches."""
    p = before["provider"]
    notice = None
    with connections.writing():
        v = connections._load()
        meta = (v.get("_oauth") or {}).get(conn)
        if (int((v.get(connections.GEN_KEY) or {}).get(conn) or 0) != generation
                or connections._flag(conn, v) == "revoked" or not v.get(conn) or meta != before):
            return {}
        flags = v.setdefault(connections.STATE_KEY, {})
        if response is not None:
            v[conn][field] = response["access_token"]
            meta.update(refresh_token=response.get("refresh_token") or before["refresh_token"],
                        expires_at=_exp(response), refresh_fail_n=0, refresh_block_until=0)
            flags.pop(conn, None)
            event, detail = "oauth_refreshed", conn
        else:
            label = PROV[p]["label"]
            if isinstance(error, OAuthError) and error.code == "invalid_grant":
                state, detail = "revoked", "provider said invalid_grant"
                event = "oauth_grant_revoked"
                notice = ("grant_revoked", f"{label} no longer accepts this connection (the grant was revoked or expired at the provider). Connect {label} again to continue.")
                meta.update(refresh_fail_n=0, refresh_block_until=0)
            else:
                n = int(before.get("refresh_fail_n") or 0) + 1
                block = time.time() + REFRESH_BACKOFF_S if n >= REFRESH_MAX_ATTEMPTS else 0
                meta.update(refresh_fail_n=n, refresh_block_until=block)
                state, detail = "refresh_failed", f"{type(error).__name__} (attempt {n})"
                event = "oauth_refresh_failed"
                if block:
                    notice = ("refresh_failed", f"{label} token refresh failed {n} times; paused for {REFRESH_BACKOFF_S // 60} minutes. If it keeps failing, disconnect and connect again.")
            flags[conn] = {"state": state, "at": time.time(), "by": "oauth-refresh", "reason": detail}
        connections._save(v)
    if notice:
        connections.add_notice(conn, *notice, "oauth-refresh")
    db.audit("oauth-refresh", event, p, detail)
    if response is None:
        return values
    return _refreshed_values(conn, values, field, response["access_token"])


# ------------------------------------------------------------------ generation binding (disconnect during an in-flight action)
def bind_generation(cid):
    """Call when an action starts; pass the number to check_generation()/live_values() before every live call."""
    return connections.generation(cid)
def check_generation(cid, gen):
    """Refuses (OAuthError kind=revoked) once the grant was disconnected, reconnected or revoked since `gen` was bound."""
    if connections._flag(cid) == "revoked": raise OAuthError("This account was disconnected while the action was running; nothing more was sent.", "Connect the account again and retry.", kind="revoked")
    if gen is not None and connections.generation(cid) != gen: raise OAuthError("The account connection changed while the action was running; the action stopped.", "Retry the action.", kind="revoked")
def live_values(cid, gen=None):
    """Vault values for a live call bound to a generation: refuses a revoked/changed grant, then refreshes a near-expiry token."""
    if gen is None: gen = bind_generation(cid)
    check_generation(cid, gen)
    result = fresh(cid, connections.get(cid))
    check_generation(cid, gen)
    return result
def inventory():
    """Every supported integration with scopes, identity, state and capability for the bound tenant (connections.inventory)."""
    return connections.inventory()

def revoke(conn):
    """Best-effort revoke at the provider, then the caller clears the vault. Returns what happened (no token values)."""
    m = oauth_meta(conn); p = m.get("provider"); c = connections.get(conn) or {}
    if not p: return "no OAuth grant"
    seen = []   # the provider's answers: "revoked" is only said for a 2xx (Phase H, part 2: it used to be said whatever came back)
    def _rq(*a, **k):
        r = requests.request(*a, **k); seen.append(int(getattr(r, "status_code", 0) or 0)); return r
    def _body_says(r, yes):
        """For providers that answer HTTP 200 either way: anything but a clear yes in the body counts as not confirmed."""
        try: ok = bool(yes(r.json() or {}))
        except Exception: ok = False
        if not ok: seen.append(0)
    try:
        cid, sec = creds(p)
        if p == "google":
            others = [k for k, x in (connections._load().get("_oauth") or {}).items() if k != conn and x.get("provider") == "google"]
            if others: return "kept the Google grant (other Google areas still use it)"
            _rq("POST", "https://oauth2.googleapis.com/revoke", data={"token": c.get("refresh_token", "")}, timeout=15)
        elif p == "calendly": _rq("POST", "https://auth.calendly.com/oauth/revoke", data={"client_id": cid, "client_secret": sec, "token": m.get("refresh_token") or c.get("token", "")}, timeout=15)
        elif p == "slack":
            # Slack answers HTTP 200 with {"ok": false, "error": ...} when it refuses; only ok + revoked counts (docs.slack.dev/reference/methods/auth.revoke)
            _body_says(_rq("POST", "https://slack.com/api/auth.revoke", headers={"Authorization": f"Bearer {c.get('token', '')}"}, timeout=15),
                       lambda j: j.get("ok") is True and j.get("revoked") is True)
        elif p == "tiktok":
            # The Business API answers HTTP 200 with a non-zero "code" when it refuses, and wants the token in the Access-Token header as on every other call
            _body_says(_rq("POST", "https://business-api.tiktok.com/open_api/v1.3/oauth2/revoke_token/", headers={"Access-Token": c.get("access_token", "")},
                           json={"app_id": cid, "secret": sec, "access_token": c.get("access_token", "")}, timeout=15), lambda j: j.get("code") == 0)
        elif p == "microsoft":
            # Graph's revokeSignInSessions would sign the member out of every Microsoft app, not just this one, so it is not called.
            return "cleared here; to remove MBang AI's access fully, remove the app at myapps.microsoft.com (or your admin's Enterprise applications)"
        elif p == "asana": _rq("POST", "https://app.asana.com/-/oauth_revoke", data={"client_id": cid, "client_secret": sec, "token": m.get("refresh_token") or c.get("token", "")}, timeout=15)
        elif p == "klaviyo": _rq("POST", "https://a.klaviyo.com/oauth/revoke", data={"token_type_hint": "refresh_token", "token": m.get("refresh_token") or ""}, auth=(cid, sec), timeout=15)
        elif p == "salesforce": _rq("POST", _url(p, "token").replace("/token", "/revoke"), data={"token": m.get("refresh_token") or c.get("token", "")}, timeout=15)
        elif p == "discord": _rq("POST", "https://discord.com/api/oauth2/token/revoke", data={"token": c.get("access_token", ""), "token_type_hint": "access_token"}, auth=(cid, sec), timeout=15)
        elif p == "square": _rq("POST", _url(p, "token").replace("/token", "/revoke"), json={"client_id": cid, "access_token": c.get("token", "")}, headers={"Authorization": f"Client {sec}"}, timeout=15)
        elif p == "whop": _rq("POST", _url(p, "token").replace("/token", "/revoke"), json={"token": m.get("refresh_token") or "", "client_id": cid, "client_secret": sec}, timeout=15)   # t963u: secret required here too
        elif p == "quickbooks": _rq("POST", "https://developer.api.intuit.com/v2/oauth2/tokens/revoke", json={"token": m.get("refresh_token") or c.get("token", "")}, auth=(cid, sec), headers={"Accept": "application/json"}, timeout=15, allow_redirects=False)
        elif p == "xero": _rq("POST", "https://identity.xero.com/connect/revocation", data={"token": m.get("refresh_token") or ""}, auth=(cid, sec), timeout=15)
        elif p == "canva": _rq("POST", "https://api.canva.com/rest/v1/oauth/revoke", data={"token": m.get("refresh_token") or c.get("token", "")}, auth=(cid, sec), timeout=15)
        elif p == "vimeo": _rq("DELETE", "https://api.vimeo.com/tokens", headers={"Authorization": f"Bearer {c.get('token', '')}"}, timeout=15)
        elif p == "tiktok_content": _rq("POST", "https://open.tiktokapis.com/v2/oauth/revoke/", data={"client_key": cid, "client_secret": sec, "token": c.get("token", "")}, timeout=15)
        elif p == "dropbox": _rq("POST", "https://api.dropboxapi.com/2/auth/token/revoke", headers={"Authorization": f"Bearer {c.get('token', '')}"}, timeout=15)
        elif p == "stripe": _rq("POST", "https://connect.stripe.com/oauth/deauthorize", data={"client_id": cid, "stripe_user_id": m.get("account", "")}, headers={"Authorization": f"Bearer {sec}"}, timeout=15)
        elif p == "pipedrive": _rq("POST", "https://oauth.pipedrive.com/oauth/revoke", data={"token": m.get("refresh_token") or c.get("token", ""), "token_type_hint": "refresh_token" if m.get("refresh_token") else "access_token"}, auth=(cid, sec), timeout=15)
        elif p == "kit":   # form-encoded, client secret required (developers.kit.com/api-reference/oauth-token-revocation)
            _rq("POST", "https://api.kit.com/v4/oauth/revoke", data={"client_id": cid, "client_secret": sec, "token": m.get("refresh_token") or c.get("token", ""),
                                                                      "token_type_hint": "refresh_token" if m.get("refresh_token") else "access_token"}, timeout=15)
        # Airtable has no revoke endpoint (airtable.com/developers/web/api/oauth-reference lists authorize and token only; its support
        # article says none is exposed), so it falls through to "no revoke API" below. The address used here before did not exist.
        elif p == "notion":   # Notion-Version is a required header here too (developers.notion.com/reference/revoke-token)
            _rq("POST", "https://api.notion.com/v1/oauth/revoke", json={"token": c.get("token", "")}, auth=(cid, sec),
                headers={"Notion-Version": env("OPERATOR_NOTION_VERSION") or NOTION_VERSION_DEFAULT}, timeout=15)
        elif p == "close":    # developer.close.com/api/overview/oauth-authentication: form body, the refresh token
            _rq("POST", "https://api.close.com/oauth2/revoke/", data={"client_id": cid, "client_secret": sec, "token": m.get("refresh_token") or c.get("token", "")}, timeout=15)
        else: return f"{PROV[p]['label']} has no revoke API; remove the app in its settings"
        if any(code >= 400 or not code for code in seen):
            return f"{PROV[p]['label']} didn't confirm the revoke; cleared here. To be sure, remove the app in {PROV[p]['label']} settings"
        return "revoked at " + PROV[p]["label"]
    except Exception as e: return f"revoke failed ({type(e).__name__}); remove the app in {PROV[p]['label']} settings"
