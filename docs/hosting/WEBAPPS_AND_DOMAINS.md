# Member web apps with databases + "Connect your domain" (webapps-domains, 3 Dec 2026)

Status: **Beta**. Build, private preview and code download work now with no hosting spend. Publishing and HTTPS on a member's
own domain sit behind the `needs hosting approval` gate (`operator_ai/webapp_publish.py: gate()`), which stays closed until
Junior approves hosting and connects the account. Nothing in this branch spends money, creates accounts or changes DNS.

## Cost per member per month (prices checked 3 Dec 2026, USD)

Assumes each member has 1 small app (low traffic) and 1 custom domain.

| Option | Fixed / month | Marginal per member | Total at 100 members | Per member at 100 | Isolation | Custom domains |
|---|---|---|---|---|---|---|
| **A. Render per member**: web service Starter + Render Postgres Basic-256mb, created by API | Pro workspace $25 (Hobby caps at 25 services) | $7 + $6 = **$13** (+$0.30/GB DB storage; domains past 15 at $0.25) | $25 + $1,300 + 85 x $0.25 = **$1,346.25** | **$13.46** | Strong: own container + own Postgres | CNAME www -> `<svc>.onrender.com`, apex A `216.24.57.1`; Render issues the certificate after DNS verifies; hostname added with `POST /v1/services/{id}/custom-domains` |
| **B1. Shared runtime + Neon DB per member**: one separate Render 1c-2g service runs all member apps | $25 (1c-2g) + $25 Pro | Neon Launch, no per-project fee: ~5 CU-h x $0.106 + 0.1 GB x $0.35 = **~$0.57**; domains past 15 at $0.25 | $50 + $57 + $21.25 = **~$128** | **~$1.28** | DB isolated per member; app code shares one process (one bug can affect every member's app) | Same as Render (one service with many hostnames) |
| **B2. Shared runtime + Postgres schema per member** (one Render Postgres 1 GB) | $25 + $25 Pro + $19 | ~$0 (domains past 15 at $0.25) | $69 + $21.25 = **~$90** | **~$0.90** | Weakest: one database, separated by schema and role only | Same as Render |
| **B3. Shared runtime + Turso (SQLite) DB per member** | $25 + $25 Pro + Turso Developer $4.99 | ~$0 inside 9 GB / 2.5 B reads (domains past 15 at $0.25) | $54.99 + $21.25 = **~$76** | **~$0.76** | DB isolated; code shares one process | Same as Render |
| **C. Supabase project per member** | Pro org $25 (covers the first Micro project) | **$10** per extra project (Micro compute) | $25 + 99 x $10 = **$1,015** (database only; still needs a runtime) | **$10.15** | Strong for the DB | None for apps; still needs hosting |
| **C2. Neon project per member** | $0 | ~$0.57 (as B1) | ~$57 (database only; still needs a runtime) | ~$0.57 | Strong for the DB | None for apps; still needs hosting |
| **D. Cloudflare Workers for Platforms + D1 per member + Cloudflare for SaaS** (recommended) | Workers Paid $5 + Workers for Platforms $25 = **$30** | $0 inside the allowances: D1 includes 100,000 databases, 5 GB and 25 B reads; 1,000 scripts; **100 custom hostnames free, then $0.10 each** | **$30.00** | **$0.30** (at 1,000 members: $30 + 900 x $0.10 = $120, i.e. **$0.12**) | Strong: each app is its own Worker in an untrusted dispatch namespace with only its own D1 database bound; CPU capped per request by the dispatch Worker | Member adds CNAME -> our fallback origin + TXT records; Cloudflare issues a DV certificate (TXT validation); apex needs CNAME flattening (ALIAS/ANAME) at the member's DNS or use www (apex proxying is an Enterprise add-on) |

Usage beyond allowances on D (for scale planning): requests $0.30 per extra million (20 M included), CPU $0.02 per extra million
CPU-ms (60 M included), D1 writes $1.00 per extra million rows (50 M included), storage $0.75 per GB-month beyond 5 GB.

**Recommendation: D (Cloudflare).** At $497/month per member, hosting costs $0.30 per member at 100 members (0.06% of
revenue) and falls to about $0.12 at 1,000 members; margin stays above 99.9%. It also takes all member app traffic off the
2 GB Render container. The generated apps already target it: `schema.sql` is SQLite/D1 and `src/worker.js` is a Worker module.
Fallback if Cloudflare is ruled out: B3 (shared runtime + Turso), about $0.76 per member at 100, with weaker code isolation.

Sources: render.com/pricing; render.com/docs/static-sites (custom domains: Pro 15 included, then $0.25/month);
neon.com/pricing; supabase.com/pricing; turso.tech/pricing; developers.cloudflare.com/d1/platform/pricing/;
developers.cloudflare.com/cloudflare-for-platforms/workers-for-platforms/platform/pricing/;
developers.cloudflare.com/cloudflare-for-platforms/cloudflare-for-saas/plans/.

## What is built (this branch)

- `operator_ai/webapp_spec.py`: app spec validation (strict identifier allowlist, reserved words, limits) and an offline first draft from a plain ask.
- `operator_ai/webapp_codegen.py`: spec -> `schema.sql` (users, sessions, one owner-scoped table per entity, CHECK/UNIQUE/FK),
  `src/worker.js` (auth: PBKDF2-SHA256 100k + salt, hashed 256-bit bearer sessions; CRUD per table; validation; security headers),
  `public/index.html`, `wrangler.toml` (no secrets), `README.md`, zip download.
- `operator_ai/webapp_preview.py`: private preview on its own SQLite file in a fresh 0700 temp dir (never inside DATA_DIR),
  ~4 MB and 1,000-row caps, 45-minute expiry, 3 per workspace / 24 total, files removed on expiry, delete and eviction.
  Same API and errors as worker.js (a test runs the real worker.js under Node against the same scenario).
- `operator_ai/webapp_publish.py`: `PublishAdapter` interface, Cloudflare adapter (D1 create + schema, Workers for Platforms
  upload, custom hostnames, KV hostname routing, dispatch Worker source), Render adapter (priced, not built), and the gate.
- `operator_ai/webapp_domains.py`: Connect your domain: records to add (CNAME/ALIAS + TXT ownership token), verification by
  DNS-over-HTTPS lookup, cross-workspace claim protection, platform hosts refused, 10-second recheck throttle; TLS behind the gate.
- `operator_ai/api_webapps.py`: member-only endpoints and a simple page at `/api/mbang/webapps/studio`, mounted via `api_custom_domains.router`.
- Not wired yet: chat still answers "Coming soon" for web app asks (`system_builder.py`, `member_features.py` are owned by other
  branches); switch that to link the studio after those merge.

## To go live (Junior)

1. Approve the spend: Cloudflare Workers Paid **$5/month** + Workers for Platforms **$25/month** (+ $0.10/month per custom hostname past 100).
2. Create a Cloudflare account (the bot can't create accounts) and either move mbangai.com DNS to Cloudflare or approve a separate
   domain for member sites (about $10/year) so mbangai.com DNS isn't touched. Add one proxied record for the fallback origin
   (e.g. `connect.<domain>`).
3. One-time setup in that account: dispatch namespace, a KV namespace for routes, deploy the dispatch Worker
   (`webapp_publish.DISPATCH_WORKER_JS`) on the fallback origin, enable Cloudflare for SaaS on the zone.
4. Approve these env vars on Render: `OPERATOR_WEBAPP_HOSTING=cloudflare`, `CF_ACCOUNT_ID`, `CF_API_TOKEN` (scoped: Workers Scripts
   Edit, D1 Edit, Workers KV Edit, SSL and Certificates Edit on the SaaS zone), `CF_DISPATCH_NAMESPACE`, `CF_SAAS_ZONE_ID`,
   `CF_ROUTES_KV_ID`, `OPERATOR_WEBAPP_CNAME_TARGET`.
5. "deploy" for the merge.
