# Provider review submission pack (10 Nov 2026)

Everything Junior submits so that **outside members** can connect, not just Junior and listed test users. Junior submits; nothing here is submitted automatically.
Until each review passes, only Junior and the provider's listed test users can connect Meta, Google and TikTok. Meta can take weeks.

## 0. Public pages (all reviewers check these)

Checked 10 Nov 2026 with plain GET requests:

| Page | URL | Status | Note |
|---|---|---|---|
| Home | https://mbangai.com/ | 200 | |
| Privacy policy | https://mbangai.com/privacy | 200 | Shows "Email: not set yet" |
| Terms | https://mbangai.com/terms | 200 | |
| Data deletion | https://mbangai.com/data-deletion | 200 | Meta callback: `POST /meta/data-deletion`. Status page: `/data-deletion/status?code=` (200). |
| App icon | https://mbangai.com/favicon.ico | **404** | Every review form asks for a 1024×1024 icon; upload it in each console. |

**Owner actions before any submission:**
- Set `OPERATOR_SUPPORT_EMAIL` in Render. Optionally also set `OPERATOR_LEGAL_ADDRESS` and `OPERATOR_LEGAL_COMPANY_NO`. The legal pages then show a real support contact. Every reviewer rejects "not set yet".
- Prepare a 1024×1024 PNG app icon with the MBang AI mark.

## 1. Meta: Business Verification + App Review (Advanced Access)

The full pack is in [APP_REVIEW/META.md](APP_REVIEW/META.md). It covers:
- Business Verification, which comes first.
- App settings.
- One justification per permission.
- A 2–3 minute screencast script per permission group.
- Draft data-handling answers.
- The Marketing API tier upgrade.

Where to submit: Meta for Developers → the app → App Review → Permissions and Features.

Required URLs: privacy, terms, data-deletion callback (all above), plus the OAuth redirect `https://mbangai.com/api/assistant/meta/oauth/callback`.

## 2. Google: OAuth verification (sensitive and restricted scopes)

The full pack is in [APP_REVIEW/GOOGLE_OAUTH.md](APP_REVIEW/GOOGLE_OAUTH.md).

Scopes and their review class:
- **Sensitive** (verification: homepage, privacy policy, demo video, one justification per scope): `adwords`, `calendar.events`, `calendar.freebusy`, `spreadsheets`, `gmail.send`.
- **Restricted:** `gmail.metadata`. It needs an annual CASA security assessment by an approved lab, which takes weeks and has a cost.
  - **Recommendation:** drop it. Reply detection then falls back to manual, and the review stays sensitive-only (3–5 business days).

Where to submit: Google Cloud console → OAuth consent screen → Publish app → Prepare for verification.

### Google Ads access (verified claim)

The claim "Google retired Ads developer tokens on 9 Sep 2026" is **correct**:
- Google's [deprecations page](https://developers.google.com/google-ads/api/docs/deprecations) and [developer-token page](https://developers.google.com/google-ads/api/docs/api-policy/developer-token) say developer tokens were sunset.
- API access levels now attach to the Google Cloud project.
- A token header is ignored, and no manager (MCC) account is required.
- What to do: Cloud console → Google Ads API → Overview → apply for Explorer (automatic), then Basic (needs Google Cloud brand verification).
- Details: [APP_REVIEW/GOOGLE_ADS.md](APP_REVIEW/GOOGLE_ADS.md).
- `CONNECT_SETUP.md` was corrected where it still described a token application.

## 3. TikTok: app review (two separate apps)

**TikTok Ads (Marketing API):** see [APP_REVIEW/TIKTOK.md](APP_REVIEW/TIKTOK.md). Its keys (`OPERATOR_TIKTOK_APP_ID` / `_SECRET`) are still missing in Render.

**TikTok Content Posting** (Login Kit + Content Posting API, Direct Post on). Production is not approved yet.

Screencast script (2–3 minutes):
1. Sign in to mbangai.com.
2. Open the TikTok posting card and press Connect.
3. Show TikTok's consent screen listing the six scopes, and approve.
4. Back on the card, show the connected account name.
5. Ask the assistant to post a short clip. Show the approval card with the caption, privacy level and video link, and approve it.
6. Show the post status turning complete, and the video on the TikTok profile.
7. Show disconnect.

What to submit:
- Scope justifications, one line each:
  - `user.info.basic` / `profile` / `stats`: show which account is connected.
  - `video.list`: show recent posts.
  - `video.upload`: send drafts to the inbox.
  - `video.publish`: Direct Post after the member approves each post.
- The verified domain or URL prefix for `PULL_FROM_URL`.
- Where: TikTok for Developers → the app → App review → Submit. Allow about 1–2 weeks.

## 4. Microsoft: publisher verification

Without it, members of other organisations see "unverified" on the consent screen, and many tenants block the app.

Steps:
1. Join the Microsoft AI Cloud Partner Program (free) with the company's verified business email domain.
2. In Entra admin center → App registrations → MBang AI → Branding & properties, set the Publisher domain to `mbangai.com`. This needs the domain-verification file or DNS record, which goes in Render DNS.
3. Add the Partner (MPN) ID and press Verify and save.

The member-facing note to include: some organisations still require an admin to approve the app, at Enterprise applications → Admin consent.

## 5. Slack: public distribution

Steps:
1. api.slack.com/apps → MBang AI → Manage Distribution.
2. Complete the checklist: the OAuth redirect (`https://mbangai.com/api/oauth/callback/slack`), hard-coded tokens removed, HTTPS everywhere.
3. Press Activate Public Distribution.
4. Slack Marketplace listing is optional and separate (it needs a support URL plus privacy and terms).

Blocked on: `OPERATOR_SLACK_CLIENT_ID` is missing in Render.

## 6. HighLevel: private-app install link

Steps:
1. HighLevel Marketplace → My Apps → MBang AI. Keep the app **Private**.
2. Under Auth, set the redirect `https://mbangai.com/api/oauth/callback/leadconnector`. Distribution type: Sub-Account.
3. Copy the app's **install link** (Advanced settings → Auth → Install link) and share it only with members.
   - It opens HighLevel's location picker and returns to MBang AI's callback.
   - No marketplace review is needed while the app is private.

## 7. Other providers that gate outside members

| Provider | Review needed for outside members | Where |
|---|---|---|
| LinkedIn | Marketing Developer Platform for ads and Page posting | LinkedIn developer portal → Products |
| Pinterest | Standard access (trial access is limited to the app owner) | Pinterest developers → My apps → Upgrade |
| PayPal | Partner Referrals onboarding before acting for other merchants | PayPal partner team |
| Intuit (QuickBooks) | App assessment for production keys | Intuit developer portal → Production keys |
| Xero | App partner certification only to list publicly; up to 25 connections without it | Xero developer portal |
| Canva | Integration review before public release | Canva Developer Portal → Submit for review |
| Square, Whop, Vimeo, Figma, Discord | Production keys / app approval in their consoles | See CONNECT_SETUP.md per provider |
