# Public access to the REAL owner system (28 Oct 2026)

> **Superseded (10 Nov 2026).** Production runs on Render at https://mbangai.com (`OPERATOR_PUBLIC_URL`). The ngrok and
> Tailscale tunnels below and `data/public_prod/url` are no longer read by the app. Kept as history only.

`scripts/public_prod.sh loop` keeps two things up:
- `operator_ai/public_proxy.py` on 127.0.0.1:8860. It is a locked front door that forwards to the existing owner app on :8850.
  There is one app process and one writer on the owner DB. :8850 itself is never exposed.
- A free tunnel to :8860. The script tries ngrok, then a Cloudflare quick tunnel, then localtunnel. It only accepts a URL that serves
  `/health` from outside, and it writes that URL to `/workspace/strategy/MBANG_PITCH/PUBLIC_DEMO_URL.md`.

Sign in as `owner-live`. The password is in `data/live_owner_password.txt` (mode 600, never printed).

## What the front door does
- **Open without login:** the sign-in page and its assets, `/api/me`, login/logout, `/health`, `/ready` and `/robots.txt` (disallow all).
- **Everything else** needs a real (non-demo) `owner-live` session, checked against :8850. That covers the course KB, sources, corpus,
  live data, settings and AI.
- **Always 404:** the demo role-switcher, API docs and OpenAPI, MCP, tenant portals, the classic UI, payments, lead-magnet minis,
  and webhooks. Webhooks open with `OPERATOR_PUBLIC_ALLOW_WEBHOOKS=1` once the Meta/Twilio/Telegram keys exist.
- **Limits:** 240 requests a minute per IP. 5 failed sign-ins per IP and 6 overall per 15 minutes, which stays below the app's own
  8-failure lockout. 300 transcript-window reads an hour. Request bodies up to 25 MB.
- **Headers:** session cookies are forced `Secure`. HSTS, nosniff, `X-Frame-Options DENY`, no-referrer and noindex are added,
  and there is no Server header.

Tests: `tests/test_public_proxy.py`. Headless check: `scripts/public_login_check.py <url>`.

## Tunnels from this box (tested 28 Oct 2026)
The box's egress only passes ordinary TLS on 443.
- The Cloudflare quick tunnel fails (edge 7844 / TLS EOF, error 1033).
- tunnelmole fails (needs port 8083).
- localtunnel fails (needs a raw TCP port, so it gives a Bad Gateway).
- ngrok **works**: `ngrok diagnose` connects with `crl_noverify`, but ngrok needs a free account authtoken.
  Put `NGROK_AUTHTOKEN=` and, optionally, `NGROK_DOMAIN=` (the free static domain) in the secrets file. The loop picks them up
  within 15 minutes, or run `scripts/public_prod.sh stop && scripts/public_prod.sh loop`.
