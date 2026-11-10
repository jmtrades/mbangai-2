# Free member link (no interstitial, no request cap) — 1 Nov 2026

> **Superseded (10 Nov 2026).** Production runs on Render at https://mbangai.com (`OPERATOR_PUBLIC_URL`). The ngrok and
> Tailscale tunnels below and `data/public_prod/url` are no longer read by the app. Kept as history only.

**Chosen: Tailscale Funnel** via `scripts/public_ts.sh` -> locked proxy 127.0.0.1:8860 (same proxy as ngrok). The ngrok free link
(`scripts/public_prod.sh`) keeps running in parallel. Junior will move to ngrok Pay-as-you-go later.

## Why not a Cloudflare quick tunnel
cloudflared 2026.10.3 is installed and does get a `*.trycloudflare.com` URL (api.trycloudflare.com is reachable), but this box's
egress drops the TLS handshake to the Cloudflare tunnel edge (`region1/2.v2.argotunnel.com`, SNI `h2.cftunnel.com`, on 7844 and 443),
so the tunnel never registers and every request returns 530. QUIC/UDP 7844 is also blocked. Tunnelmole and SSH tunnels
(localhost.run) are blocked the same way; localtunnel and zrok free show an interstitial; pinggy free times out after 60 min.

## Tailscale Funnel
- One-time: `scripts/public_ts.sh login` prints a login.tailscale.com link; Junior signs in with a free account (Google is fine),
  and approves Funnel for the tailnet if asked. No card, no cost.
- URL: `https://mbang-ai.<tailnet>.ts.net` — stable: it does not change when the tunnel or box restarts (only if the machine
  is renamed or removed from the tailnet). Recorded with a timestamp in `data/public_url_ts.txt`; changes logged in
  `data/public_prod/logs/ts_events.log`.
- Kept up by cron: `public_ts.sh ensure` every minute + @reboot (restarts tailscaled userspace-networking, re-enables the funnel).
  State in /home/box/.local/share/tailscale (mode 700; contains the node key, never print).
- `public_ts.sh make-primary`: member-facing links (invites, funnel/webinar/domain pages, OAuth redirect) use the Funnel URL
  via `data/public_prod/primary_url` (read by `oauth_connect.public_base`, needs workers running a build with that change).
  Falls back to ngrok automatically after 3 failed health checks. `unprimary` reverts. Note: Meta/Google OAuth apps must have
  the ts.net redirect URI registered before making it primary, or Connect-Meta breaks.
- Limits: Tailscale does not publish a request cap for Funnel; there is an unpublished bandwidth limit (fine for an app UI,
  not for video hosting). Funnel traffic is TLS-terminated on this box.
- Client IP: Funnel connects to the proxy from 127.0.0.1 and appends the visitor IP to X-Forwarded-For; the proxy uses the
  rightmost entry. CF-Connecting-IP is no longer trusted (it was spoofable through ngrok) unless OPERATOR_PUBLIC_TRUST_CF=1.
