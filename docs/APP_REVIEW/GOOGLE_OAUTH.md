# Google OAuth verification pack

Scopes the app asks for (`operator_ai/oauth_connect.py`):

| Area | Scope | Class | Review |
|---|---|---|---|
| Google Ads | `adwords` | Sensitive | Verification (brand + scope justification + demo video) |
| Booking | `calendar.events`, `calendar.freebusy` | Sensitive | Verification |
| Sheets | `spreadsheets` | Sensitive | Verification |
| Gmail | `gmail.send` | Sensitive | Verification |
| Gmail | `gmail.metadata` | **Restricted** | Verification **plus an annual CASA security assessment** by an approved assessor (paid; costs vary by assessor). Recommendation: drop it at launch, since reply detection falls back to manual |
| Sign-in | `openid email profile` | Non-sensitive | none |

Until verification, the app can stay in **Testing** with up to 100 listed test users. Their refresh tokens expire every 7 days.
That's fine for Junior's own account for now.

## Steps (🔑 Junior, in the Cloud project from GOOGLE_ADS.md)
1. Verify the domain of `OPERATOR_PUBLIC_URL` in Google Search Console with the same Google account.
2. OAuth consent screen → Branding: app name "MBang AI", support email, logo (120×120), home page `{PUBLIC_URL}`, privacy
   `{PUBLIC_URL}/privacy`, terms `{PUBLIC_URL}/terms`, authorised domain.
3. Data access → add the scopes above. Write a justification for each (draft below).
4. Record a demo video (unlisted YouTube). Show the consent screen with the **OAuth client id visible in the URL**, then each
   scope in use: the Ads report, a calendar booking, a sheet export, and an email draft that's sent only after approval.
5. Publish the app → **Submit for verification**. Brand verification also unlocks Google Ads **Basic** access.

## Scope justifications (draft)
- `adwords`: read the owner's own campaign performance and, only after the owner approves each change, create paused campaigns
  and adjust budgets and status.
- `calendar.events` / `calendar.freebusy`: check the owner's free slots and add booked sales calls to the owner's calendar.
- `spreadsheets`: export reports and lead lists to a sheet the owner chooses.
- `gmail.send`: send follow-up emails the owner approved, from the owner's own address.
- `gmail.metadata` (if kept): detect whether a prospect replied (headers only, no bodies), so follow-ups stop.
