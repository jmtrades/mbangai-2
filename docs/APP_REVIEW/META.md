# Meta (Facebook / Instagram / Marketing API): review pack

Sources (checked 31 Oct 2026):
[Permissions reference](https://developers.facebook.com/docs/permissions/) ·
[Marketing API authorization](https://developers.facebook.com/docs/marketing-api/get-started/authorization/) ·
[Access tier change, 4 May 2026](https://developers.meta.com/blog/updates-to-ads-management-standard-access-feature/) ·
[Marketing API changelog](https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog)

What changed in 2026: "Ads Management Standard Access" is now the **Marketing API Access Tier**. "Standard" is now **Limited**,
and "Advanced" is now **Full**. Full access needs **500+ Marketing API calls in the last 15 days** and an **error rate under 15%**
over the last 500 calls. It no longer needs a screen recording. App Review for the **permissions** themselves (ads_read,
ads_management, business_management, pages_*, instagram_*) still needs a screencast for each permission, plus
**Business Verification**.

## 1. Junior's own ad account: no review needed (do this first)
1. 🔑 developers.facebook.com → **Create app** → type **Business** → link it to the MBang Business portfolio.
2. Add the products **Marketing API** and **Facebook Login for Business**.
3. 🔑 business.facebook.com → Settings → **System users** → add a system user (Admin) → assign the ad account (and the Page
   and pixel) → **Generate token** for the app, ticking `ads_read`, `ads_management`, `business_management`.
4. Server env (the integration worker sets these; never commit them): `OPERATOR_META_APP_ID`, `OPERATOR_META_APP_SECRET`,
   optional `OPERATOR_META_LOGIN_CONFIG_ID`, `OPERATOR_META_GRAPH_VERSION` (default v26.0).
5. In the app: Settings → Meta → paste the system-user token → choose the ad account → switch Meta **on** and allowlist the
   account. Analysis then reads the real account. Every write (launch, budget, pause) still waits for Junior's approval.

## 2. Business Verification (needed for any review)
🔑 Business portfolio → Security Centre → **Start verification**. You need:
- the legal business name exactly as registered (Companies House if it's a UK Ltd), the registered address, and a business phone;
- a website on a domain the business owns, showing the same name (the app's `/privacy` and `/terms` pages work, once the
  DRAFT banner is gone);
- one document such as a certificate of incorporation, a utility bill, or a bank statement in the business name;
- a verification method: email on the domain, phone, or a DNS/HTML domain check.

## 3. App settings (Basic)
| Field | Value |
|---|---|
| Privacy Policy URL | `{OPERATOR_PUBLIC_URL}/privacy` |
| Terms of Service URL | `{OPERATOR_PUBLIC_URL}/terms` |
| User data deletion | **Data deletion callback URL** `{OPERATOR_PUBLIC_URL}/meta/data-deletion` (it verifies the signed_request with the app secret, erases Meta tokens and data in every workspace, and returns a status URL plus a `DEL-…` code). The instructions page is `{OPERATOR_PUBLIC_URL}/data-deletion` |
| App icon | 1024×1024 MBang AI logo |
| Category | Business and Pages |
| Valid OAuth Redirect URI | `{OPERATOR_PUBLIC_URL}/api/assistant/meta/oauth/callback` |

Check that the pages are ready: `GET /api/legal/readiness` (settings role). It must show nothing missing, which means the
DRAFT banner is gone.

## 4. Permissions to request (App Review → Full/Advanced access)
Only needed when **other businesses** connect their ad accounts or Pages.

| Permission | Why MBang AI needs it (copy into the "how will your app use" box) |
|---|---|
| `ads_read` | Read campaigns, ad sets, ads and insights (spend, impressions, clicks, CTR, CPL, conversions) for ad accounts the business owner connects, so the assistant can grade them against the owner's own course rules and show a report. |
| `ads_management` | Create campaigns **paused**, then change budgets or pause/resume ads, only after the business owner approves each change in the app. Also needed for creative upload. |
| `business_management` | List the ad accounts, Pages and pixels the owner's Business portfolio owns, so they can choose which account to connect. |
| `pages_show_list`, `pages_read_engagement` | Dependencies of ads_management; choose the Page that runs ads. |
| `pages_manage_ads` | Run ads as the chosen Page. |
| `pages_manage_posts`, `instagram_basic`, `instagram_content_publish` | Publish posts the owner approved (scheduled social). Drop these if social posting isn't launched. |
| `pages_messaging`, `instagram_manage_messages` | Reply to DMs **only after** the owner approves each reply. Drop these if the inbox isn't launched. These carry the highest review risk. |

Tip: submit the ads trio first (ads_read, ads_management, business_management + Page dependencies). Add social and messaging in a
later submission.

## 5. Screencast script (one video per permission group, about 2–3 min, 1080p, English captions)
Record against **Junior's own** test ad account. Do not show fake numbers: if spend is £0, show £0.
1. **Login** (0:00–0:30): open `{PUBLIC_URL}` → sign in as the owner → Settings → Meta → **Connect with Facebook** → Facebook
   Login for Business dialog → show the permission list → **Continue** → back in the app showing "Connected: <ad account name>".
2. **business_management** (0:30–0:50): the account picker lists the portfolio's ad accounts, Pages and pixels → choose one.
3. **ads_read** (0:50–1:40): in chat type "How are my ads doing?" → the app reads campaigns and insights → show the table with
   impressions, clicks, CTR, spend and CPL. Then show the same numbers in Ads Manager side by side to prove they're real.
4. **ads_management** (1:40–2:40): ask "Pause the worst ad" → the app shows a **proposed** change with an Approve button →
   Approve → show the ad as Paused in Ads Manager. Then "Create a test campaign" → the campaign is created **PAUSED** → show it
   in Ads Manager. Say clearly: "Nothing changes on Meta without the owner's tap."
5. **Data deletion** (2:40–3:00): show `/privacy` and `/data-deletion`, then Settings → Meta → Disconnect.

Reviewer test credentials: create a dedicated reviewer login in the app (owner role, on a test workspace) and add a Meta test
user as an app tester. Put both in the "Instructions for reviewers" box. 🔑 Junior makes these; W7 didn't.

## 6. Data handling questions (draft answers)
- Data processors: xAI (LLM), ElevenLabs and Deepgram (voice), Higgsfield (creatives). Ad data stays on MBang AI's server; only
  summaries are sent to the LLM.
- Retention: Meta tokens are kept encrypted until disconnect or a deletion request; the deletion callback erases them.
- Responsible entity: `OPERATOR_LEGAL_ENTITY`, under UK GDPR.

## 7. Marketing API Access Tier → Full
This happens automatically once the app has made 500+ calls in 15 days with under 15% errors. Normal use on Junior's own
account (section 1) builds that up. Then request it under App Dashboard → Permissions & Features.
