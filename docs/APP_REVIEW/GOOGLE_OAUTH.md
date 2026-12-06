# Google OAuth verification pack

Scopes the app asks for (`operator_ai/oauth_connect.py`):

| Area | Scope | Class (Google) | Review |
|---|---|---|---|
| Google Ads | `adwords` | Sensitive | Verification (brand + scope justification + demo video) |
| Booking | `calendar.events.owned`, `calendar.freebusy` | Sensitive | Verification |
| Sheets and Drive | `drive.file` | Non-sensitive | Basic verification only |
| Gmail | `gmail.send` | Sensitive | Verification |
| Sign-in and who is connected | `openid`, `email`, `profile` | Non-sensitive | none |

**No restricted scope is requested** (t973u check: `tests/test_connector_fixes_t973u.py` fails the build if one is added). Remove `drive`,
`gmail.modify`, `gmail.readonly`, `gmail.metadata`, `gmail.compose`, `spreadsheets` and `calendar.events` from the Cloud console's Data access
page if they are listed there: they are not used and a restricted scope in that list triggers the paid annual security assessment (CASA).
Full justifications and the demo-video script are in the verification pack handed to the owner.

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

## Scope justifications (short form; the full text is in the verification pack)
- `adwords`: read the owner's own campaign performance and, only after the owner approves each change, create paused campaigns
  and adjust budgets and status.
- `calendar.events.owned` / `calendar.freebusy`: check the owner's free slots and add booked sales calls to a calendar the owner owns.
- `drive.file`: create the one "MBang AI report" spreadsheet (and Docs/folders the owner asks for) and write to files the app created.
- `gmail.send`: send follow-up emails the owner approved, from the owner's own address. The app never reads the inbox.
