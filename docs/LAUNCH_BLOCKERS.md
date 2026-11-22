# Launch blockers and owner decisions (2 Nov 2026 community launch)

Nothing here was bought or sent. Each item says what it costs and how to do it.

## 1. ~~CRITICAL: ngrok free tier will not carry 100+ members~~ RESOLVED: moved to Render (https://mbangai.com), no tunnel
- Public URL today: https://charging-snowy-corny.ngrok-free.dev (free plan, $5 one-time credit).
- Free plan (ngrok.com/pricing, re-checked 1 Nov 2026 10:30 GMT): 20,000 HTTP/S requests/month, 1 GB transfer, a browser
  interstitial ("You are about to visit…") on every new visitor, and **endpoints stop when the allowance is used up**.
- Request budget: a member session makes about 100-300 requests (first load + API reads + chat streams); an open tab polls
  notifications. From launch-v1 that poll runs every 60s and **pauses in hidden tabs** (was every 30s, always on). 100 members
  doing 2-3 sessions on launch day is roughly 30k-90k requests: the free month is gone on day 1 and the site goes dark.
- Options (USD, ex-VAT):

| Plan | Price | Included | Over the cap | Fit for launch |
|---|---|---|---|---|
| Free | $0 | 20k requests, 1 GB, interstitial | stops | No |
| Hobbyist | $10/mo, or $96/yr ($8/mo) | 100k requests, 5 GB, no interstitial, 10 ngrok-branded domains | **stops until the cycle resets** | Risky: about 1-3 days of launch traffic |
| **Pay-as-you-go (recommended)** | **$20/mo** (includes $20 of usage) | 100k requests, 5 GB, no interstitial, own domain ($0.01/active hour) | $1 per 100k requests, $0.10/GB; keeps serving | Yes |

- Estimate on Pay-as-you-go for 100-150 active members: about 1-2M requests and 10-30 GB a month, so $20 + $9-19 requests + $0.50-2.50
  transfer = **roughly $30-42/month**. Set a usage alert in the ngrok dashboard.
- Steps (Junior only): dashboard.ngrok.com → Billing → Pay-as-you-go → add a card. The same authtoken keeps working and the
  current URL stays the same. Not done, per "Don't upgrade ngrok yet".

### Free stable-URL alternatives (researched only, the live URL was NOT changed)
- **Tailscale Funnel**: free on the Personal plan; stable `https://<machine>.<tailnet>.ts.net` URL with no interstitial.
  Needs a Tailscale login on the box and `tailscale funnel 8860`. Bandwidth is shared relay and not meant for heavy production
  traffic, but it holds a community of this size. Best free option.
- **Cloudflare Tunnel (named)**: free, no request cap, no interstitial, but needs a domain on Cloudflare (about $10/year).
  Cloudflare *quick* tunnels (`trycloudflare.com`) are free but the URL changes on every restart, which breaks shared links.
- **localtunnel / serveo**: free but unstable and some show an interstitial. Not suitable.
- Whichever is chosen: set `OPERATOR_PUBLIC_URL` (or `data/public_prod/url`) to the new https host, add `<host>/api/oauth/callback/meta` as a Meta redirect URI, then re-share the invite link.

## 2. Venue / shared-wifi limits (fixed in code, tunable)
- `OPERATOR_SIGNUP_PER_IP_HOUR` (default 10, was 150): signups per IP per hour.
- `OPERATOR_SIGNUP_DAILY_CAP` (default 200): new member workspaces in any 24 hours; at the cap sign-up answers 503 and the owner gets one notice a day.
- `OPERATOR_SIGNUP_BLOCKED_DOMAINS` (empty): extra email domains refused at sign-up, on top of the built-in throwaway-inbox list.
- `OPERATOR_LOGIN_FAILS_PER_IP` (default 40 / 15 min); per-username lock stays at 8 / 15 min.
- `OPERATOR_INHOUSE_RENDERS` (default 2): concurrent in-house ad renders box-wide (each is a headless Chrome). Extra jobs queue.

## 3. Legal footer env vars (unset)
`LEGAL_ENTITY`, `LEGAL_ADDRESS`, `LEGAL_COUNTRY`, `LEGAL_COMPANY_NO`. Set them in the service env before launch so Terms/Privacy name the real operator.

## 4. "Sounds exactly like MBang"
Member workspaces use a neutral, AI-disclosed coaching voice and never name MBang/Haynes/Fladlien/Devin (isolation rule).
There's no voice cloning without MBang's consent. Changing this needs the owner's decision and MBang's written consent.

## 5. Live web search rate limits
Search uses DDG html → lite → Bing fallbacks with a 30-minute cache. Under a 100-person burst DDG may throttle.
Option: a paid search API (e.g. Brave Search API, about $5 per 1k queries on the paid tier; check current price) by setting its key. Not bought.

## 6. Meta ads for members
Members start on PRACTICE (no real Meta) until they connect their own ad account. Only the owner's act_2947906705578457 is ever acted on,
and every launch is PAUSED and approval-gated.

## 7. Database lock under signup bursts
SQLite registry: 150 concurrent signups took about 35 s total with 0 errors in the load test. That's acceptable, but don't run migrations during launch.

## 8. Ad creative quality (honest rating)
v2 in-house builder (operator_ai/ad_design.py, 1 Nov 02:00): 4 direct-response layouts (hook + programme mockup, pain call-out old way vs new way,
3-step mechanism, founder note), ranked on the structure of the live winning Ad Library ads in the member's market (structure only, nothing copied),
in 1:1, 4:5 and 9:16 with safe zones, brand colours read from the member's website when set, and their own uploaded logo/headshot/photo when given;
otherwise abstract art drawn in-house (no stock people, no proof or income claims). 2-render cap unchanged. Screenshots: agent11/launch_ads_v2_*.png.
**Honest rating: about 8/10** (was 6/10). The gap to 9-10 is real photography/UGC: without an uploaded photo the founder/mockup layouts use abstract art.
Members who upload a headshot or product photo get the photo layouts automatically.
