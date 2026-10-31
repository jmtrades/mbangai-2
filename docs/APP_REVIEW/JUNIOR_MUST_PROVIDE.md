# What only Junior can provide

🔑 means a step that needs Junior's own login. Nobody else, including the bot, signs in, submits or pays for him. Secrets go
straight into the server env or the vault and never into chat, git or docs.

## A. Legal identity (this removes the DRAFT banner on /privacy, /terms, /data-deletion and unblocks every review)
| Env | Value |
|---|---|
| `OPERATOR_LEGAL_ENTITY` | Exact registered business name (for example "MBang Ltd"), or his own name if he's a sole trader |
| `OPERATOR_LEGAL_ADDRESS` | Registered / trading address |
| `OPERATOR_SUPPORT_EMAIL` | A support inbox on the business domain |
| `OPERATOR_PUBLIC_URL` | The public **https** URL the app runs on (it must be on a domain the business owns) |
| `OPERATOR_LEGAL_COMPANY_NO` | Companies House number (optional; Ltd only) |
| `OPERATOR_LEGAL_COUNTRY` | Optional. Defaults to "England and Wales" |
He should also read the generated policy text before it goes public.

## B. Meta
1. 🔑 Create the Business-type Meta app in **his** Business portfolio and send `OPERATOR_META_APP_ID` and `OPERATOR_META_APP_SECRET`
   to the server env.
2. 🔑 Create a system user token for his ad account, then paste it into Settings → Meta, choose the account and switch it on.
   **This alone makes ad analysis real for his own account. No review needed.**
3. For client accounts later: 🔑 Business Verification documents (certificate of incorporation, or a utility bill or bank
   statement in the business name, plus a business phone and a domain email). 🔑 Record the screencast (META.md §5).
   🔑 Submit App Review.

## C. Google
1. 🔑 A Google Cloud project with an **active billing account** (no free trial; enabling the API itself is free).
2. 🔑 OAuth client → `OPERATOR_GOOGLE_CLIENT_ID` and `OPERATOR_GOOGLE_CLIENT_SECRET`. Verify the domain in Search Console.
3. 🔑 Apply for Explorer access (automatic), then brand verification → Basic. Record the OAuth demo video.
4. 🔑 Connect with Google in the app, using a login that manages the Ads account. No developer token or MCC is needed any more.
5. Decision: keep or drop `gmail.metadata` (keeping it means a paid annual CASA assessment).

## D. TikTok
🔑 Register as a developer and create the Marketing API app (TIKTOK.md) → `OPERATOR_TIKTOK_APP_ID` and
`OPERATOR_TIKTOK_APP_SECRET` → connect his advertiser account.

## E. Higgsfield (payment, which Junior has to approve)
The app renders through the **Higgsfield API** (prepaid USD at open.higgsfield.ai). That is a separate balance from his
website subscription (the Plus plan, about 996 credits, which the app can't use). 🔑 Top up at open.higgsfield.ai
(minimum $5; funds expire after 1 year). One 5 s 4K video variant (Kling 3.0) costs about **$2.10**, so $5 buys about 2 and
$25 about 11. Until he tops up, creatives keep coming from the in-house renderer, and they're labelled that way.

## F. Other connections (each is his login, with no review)
Stripe Connect client id (`ca_…`), Netlify OAuth app, Calendly app, HighLevel marketplace app (`OPERATOR_GHL_CLIENT_ID/SECRET`)
and Slack app. See `docs/CONNECT_SETUP.md`.

## G. Approvals that stay with him every time
Any spend, any campaign going live, any message to a prospect. The app proposes; Junior taps Approve.
