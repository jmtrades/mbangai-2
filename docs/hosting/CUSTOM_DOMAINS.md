# Members' own domains (launch package B)

Code: `operator_ai/custom_domains.py` (state machine), `operator_ai/api_custom_domains.py` (routes) and `operator_ai/domain_routes.py` (serving).
Tests: `tests/test_custom_domains.py`, with Netlify, DNS-over-HTTPS and HTTPS mocked.

## States (both hosting paths)
`requested → awaiting_approval → pending_dns → verifying → ssl_issuing → live`. The error states are `dns_mismatch`,
`verification_timeout` (after 72 h), `ssl_failed` (after 24 h in `ssl_issuing`), `provider_error` and `removed`.

- Every change writes an audit row (`domain_state`).
- Members see plain sentences, never provider JSON. Example: "Your www CNAME record points to X; it should point to Y."
- Checks run from the ops worker tick: every 2 minutes for the first hour, then every 15 minutes.
- Live domains are re-checked daily. If the DNS moves away, the domain goes to `dns_mismatch` and stops being served.
- A domain is marked `live` only after `https://<host>/` returns 200 with a valid certificate.

## Approval
- **Attach and remove both need the member's approval card.** The card carries a hash of exactly what it shows: domain, workspace, funnel, path and primary host. A tap whose hash doesn't match the current change is refused.
- **Removing a domain never touches the member's DNS.**
- **Nothing is ever bought.** Buying stays the registrar hand-off the member pays for (`domains_buy`).

## Path 1: the member's own Netlify account
Checked against the Netlify API reference in Nov 2026:
- `PATCH /api/v1/sites/{site_id}` with `custom_domain` (primary) and `domain_aliases` (the other of apex/www).
- `POST /api/v1/sites/{site_id}/ssl` provisions the certificate once DNS resolves. `GET` on the same path shows it.
- Records:
  - apex `A @ → 75.2.60.5` (Netlify's load balancer), or `ALIAS`/`ANAME` where the registrar supports it;
  - `CNAME www → <site>.netlify.app`, taken from Netlify's `default_domain`.
- Netlify DNS is an alternative. Its nameservers are assigned per zone by Netlify, so they're shown in Netlify, not invented here.
- The funnel must already be published to that Netlify account (`publish_site` → `publish`).
- **Until `OPERATOR_NETLIFY_CLIENT_ID` and `_SECRET` exist**, the connector card and the request both say "Netlify publishing isn't available yet. Use built-in hosting."

## Path 2: built-in hosting (Render)
**How a member hostname reaches the app.** Render serves `mbang-ai` directly, and `HostRouter` maps the Host header to the member's funnel. Render only accepts traffic for hostnames added to the service as custom domains. Render docs, Nov 2026:
- apex `A @ → 216.24.57.1`;
- `CNAME www → <service>.onrender.com`. The app reads `RENDER_EXTERNAL_HOSTNAME`, which Render sets, or the override `OPERATOR_CUSTOM_DOMAIN_TARGET`;
- the API to add a hostname is `POST https://api.render.com/v1/services/{serviceId}/custom-domains` with `{"name": "<domain>"}`.

**Adding the hostname on Render is an infrastructure change**, so the app never calls it. The owner does it as an approval step:
1. When a member approves a built-in domain, the platform owner gets a notification. The domain is listed in `GET /api/owner/domains/pending`.
2. The owner adds the domain, plus `www.` for an apex, in Render: **mbang-ai → Settings → Custom Domains**.
3. The owner marks it done with `POST /api/owner/domains/{domain}/done` (audited).
4. Render issues the certificate. The tick confirms HTTPS 200 and marks the domain `live`.

Cloudflare for SaaS (custom hostnames; `OPERATOR_CLOUDFLARE_API_TOKEN` exists) could replace the manual Render step later. Nothing in the code uses it yet, and it needs a Cloudflare zone and fallback origin that Ramsey would have to set up.

## Serving rules
- A domain is served only in `live`, and only that workspace's funnel. The funnel's tenant must match the domain's tenant.
- Any other state gets a plain `404 Not found`: never the app, never another site.
- Member domains are **never** added to `OPERATOR_ALLOWED_HOSTS`. That list is for OAuth redirects on the platform's own hosts.
- A domain held by another workspace (any state except `removed`) can't be claimed.

## Plan limits
`price_book` `plan_features.custom_domains`: Free 0, Starter 1, Growth 5, Scale 20, Agency 50. Over the limit, the request is refused with an upgrade message (HTTP 402). Free members keep their MBang AI address.

## Acceptance still open
The real `pending_dns → live` run on built-in hosting, with screenshots in `qa/domains/<date>/`, is **blocked on a test domain**. Junior or Ramsey needs to name a domain they control. Until then the path is proven with mocks only.
