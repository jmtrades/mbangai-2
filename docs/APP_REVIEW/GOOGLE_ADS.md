# Google Ads API: access pack

Sources (Google page last updated 30 Oct 2026, checked 31 Oct 2026):
[Developer token sunset](https://developers.google.com/google-ads/api/docs/api-policy/developer-token) ·
[Access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels)

**Correction to the brief.** "Developer token Basic + MCC" no longer applies:
- Developer tokens were **sunset on 9 Sep 2026**. API access now belongs to the **Google Cloud project** that owns the OAuth
  client. The `developer-token` header is optional and ignored. The app now sends it only if one is configured (commit a6e72f8).
- A **manager (MCC) account is no longer needed**, unless MBang AI wants to manage several client accounts under one manager.
  Then add `login_customer_id` on the card.
- On v25+ an unapproved project gets `CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION`.
- Known issue: projects on a **free trial or with suspended billing are rejected**. Billing must be active on the project
  (enabling it costs nothing by itself).

| Level | Limit | How |
|---|---|---|
| Test | Test accounts only | Automatic once the API is enabled |
| **Explorer** | 2,880 production operations/day | 🔑 Cloud Console → APIs & Services → **Google Ads API → Overview → Apply**. Automated |
| **Basic** | 15,000 operations/day | Needs Google Cloud **brand verification** (the OAuth consent screen brand, see GOOGLE_OAUTH.md), then automated |
| Standard | Unlimited (per-method limits) | Manual review, about 10 business days. Not needed yet |

Explorer is enough for reading and managing Junior's own account (a few hundred operations a day).

## Steps
1. 🔑 console.cloud.google.com → create the project "MBang AI" → **link a billing account** (not a free trial).
2. Enable the **Google Ads API** (plus the Calendar, Sheets and Gmail APIs if they're used).
3. OAuth consent screen (External) → set the brand (name, logo, `{PUBLIC_URL}/privacy`, `{PUBLIC_URL}/terms`, authorised domain).
4. Credentials → OAuth client ID → Web application → redirect `{OPERATOR_PUBLIC_URL}/api/oauth/callback/google` → server env
   `OPERATOR_GOOGLE_CLIENT_ID`, `OPERATOR_GOOGLE_CLIENT_SECRET`.
5. 🔑 Google Ads API → Overview → apply for **Explorer**. Then submit brand verification → **Basic**.
6. In the app: Executor → Google Ads → **Connect with Google** (Junior signs in with a login that can manage the account). The
   customer id fills in automatically when there's exactly one account.

## Design doc (paste or attach if Standard access is ever requested; also useful for the application form)
**Tool name:** MBang AI, an operator assistant for a coaching business.
**Who uses it:** the business owner (internal tool), and later approved client businesses on their own accounts. No agency
reselling.
**What it does with the Google Ads API:**
- *Reporting:* `GoogleAdsService.SearchStream` for campaign, ad group, ad and keyword metrics (impressions, clicks, cost,
  conversions). The assistant summarises performance against the owner's own rules.
- *Campaign management (owner-approved only):* creates Search/Performance Max campaigns **PAUSED** with `CampaignBudgetService`,
  `CampaignService` and `AdGroupService`, and changes budget or status with mutates. Every mutate is shown first as a proposal
  and runs only after the owner taps Approve. A daily spend cap is enforced in the app.
- *No* keyword planning resale, no automated bidding outside Google's own strategies, and no access to accounts the user didn't
  authorise by OAuth.

**Architecture:** FastAPI server → OAuth 2.0 (offline refresh token, stored encrypted per workspace) → Google Ads REST API.
Idempotency keys stop duplicate mutates. Every call is audited and the owner can see it.
**Data:** metrics are stored in the workspace DB for reporting and never shared with third parties. Deletion happens on disconnect
(the token is revoked at Google).
**Screens to attach:** connect card, performance report, approval card (screenshots from the real account once it's connected;
none are faked in advance).
