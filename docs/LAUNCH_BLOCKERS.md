# Launch blockers and owner decisions (2 Nov 2026 community launch)

Nothing here was bought or sent. Each item says what it costs and how to do it.

## 1. CRITICAL: ngrok free tier will not carry 100+ members
- Public URL today: https://charging-snowy-corny.ngrok-free.dev (free plan).
- Free plan: 20,000 HTTP requests/month, 1 GB, browser interstitial page, stops when exhausted. One member session in the SPA makes
  roughly 100-300 requests (assets + polling), so 100 members exhaust the month on launch day and the site goes dark.
- Fix (verified at ngrok.com/pricing, 1 Nov 2026):
  - **Hobbyist $10/month ($8/month annual)**: 100k requests, 5 GB, no interstitial, 20k req/min. It stops at the cap.
  - **Pay-as-you-go $20/month (includes $20 usage)**: 100k requests, then $1 per 100k and $0.10/GB; custom domains. **Recommended for launch** (doesn't hard-stop).
- Steps: dashboard.ngrok.com → Billing → choose the plan → add a card. The same authtoken keeps working. Optionally reserve a domain and
  restart the tunnel with `--url=<domain>`. Then re-share the signup link with the new host if it changed.

## 2. Venue / shared-wifi limits (fixed in code, tunable)
- `OPERATOR_SIGNUP_PER_IP_HOUR` (default 150): signups per IP per hour.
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
