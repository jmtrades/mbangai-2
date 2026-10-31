# TikTok API for Business (Marketing API): app pack

Source: [Create a developer app](https://business-api.tiktok.com/portal/docs/create-a-developer-app/v1.3) (checked 31 Oct 2026).
Review takes **2–3 business days**. If it's rejected, edit the app and resubmit.

## Steps (🔑 Junior)
1. business-api.tiktok.com/portal → **Register as a developer**. The developer profile must be approved first.
2. **Create an App**:
   - **Name:** MBang AI Ads Manager
   - **Description (draft):** "Intended uses: MBang AI is an in-house assistant for a coaching business. It reads ad account
     performance (reporting) and, only after the business owner approves each change in the app, creates campaigns paused,
     uploads creatives and adjusts budgets or status. Access controls: internal use by the business owner on ad accounts they
     own; client businesses may later authorise their own advertiser accounts by OAuth. No reselling of data."
   - **Advertiser redirect URL:** `{OPERATOR_PUBLIC_URL}/api/oauth/callback/tiktok`
   - **Scopes:** Ad Account Management, Ads Management, Reporting, Creative Management. Do **not** tick "TikTok Accounts" (that
     needs the separate Accounts API form since 20 Mar 2026) or Business Messaging (not available for UK accounts).
3. Once it's approved, copy the App ID and Secret into the server env `OPERATOR_TIKTOK_APP_ID` and `OPERATOR_TIKTOK_APP_SECRET`.
4. In the app: Executor → TikTok Ads → Connect → Junior authorises his advertiser account. The access token doesn't expire.
