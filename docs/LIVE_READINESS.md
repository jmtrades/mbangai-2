# Live readiness: Meta ads, Google Calendar, multi-tenant (24 Oct 2026)

**Status: everything is built up to the live switch. Every switch is OFF.** Nothing has touched a real ad account or calendar,
nothing has been sent and nothing has been bought. Going live needs Junior's direct yes, then the box-only steps below.

## 0. Ready-to-go-live checklist (one page, 25 Oct 2026)
Run `.venv/bin/python scripts/preflight_live.py` at any time: it lists exactly what is still missing (read-only, offline, never prints a value).
Today: **37 checks, 18 missing**, all of them outside the box (accounts, keys, a server, a domain). Everything on the box is OK.

**A. Box (done)**
- [x] `/ready` 200: db, index, embeddings, AI connected; live_meta / live_calendar OFF; ads adapter `mock`
- [x] Readiness scorecard: live workspace 38/38 REAL_OK (demo workspace shows 4 AI rows as NEEDS_AI_BUDGET, by design: demo has no AI budget)
- [x] Test suite green file by file (`scripts/test_all.sh`; per-file counts in `qa/test_by_file.txt`)
- [x] API sweep: no 5xx on any GET or wrong-shaped body (`scripts/api_sweep.py` → `qa/api_sweep.json`)
- [x] Watchdog: /health liveness, restarts a dead process at once, a slow one only after 4 misses in a row; log rotation; 6-hourly backup
- [x] Disk: `scripts/prune_caches.py --apply` (data/ 8.9 GB → 1.2 GB); KB snapshot cron `15 */6 * * *`

**B. Hosting (needs Junior: purchases)**
- [ ] Buy a server (small VPS ~£5–£15/month) and a domain (~£10/yr); DNS A/AAAA record → server
- [ ] `cp deploy/.env.template deploy/.env`, `chmod 600`, fill OPERATOR_DOMAIN, ACME_EMAIL, XAI_API_KEY (or OPERATOR_SECRETS_FILE), optional OPERATOR_OFFSITE_BACKUP
- [ ] Install with `deploy/README.md` (systemd + Caddy, or Docker Compose). Caddy gets the HTTPS certificate itself
- [ ] `deploy/healthcheck.sh --ready` and `https://<domain>/ready` return ready
- [ ] Save the public URL in Connections > Hosting; run `scripts/preflight_live.py --env deploy/.env` on the server

**C. Meta (needs Junior's Business Manager + 2FA)** — see §5
- [ ] System-user token, app secret, ad account id, webhook verify token saved in Connections (vault)
- [ ] Webhook URL `https://<domain>/t/<tid>/webhooks/meta` subscribed; read-only Test passes
- [ ] Junior's recorded yes → `tenant_admin.py allow <t> act_… --juniors-yes "…"` and `switch <t> meta on --juniors-yes "…"`

**D. Google Calendar (needs the calendar account's consent + 2FA)** — see §5
- [ ] OAuth client id/secret + refresh token in Connections; consent screen "In production"; read-only Test passes
- [ ] Junior's recorded yes → `tenant_admin.py switch <t> calendar on --juniors-yes "…"`

**Settings added in the hardening pass (25 Oct)**
| Env | Default | Meaning |
|---|---|---|
| `OPERATOR_COOKIE_SECURE` | 0 (box) / 1 (hosted) | session cookie only over HTTPS |
| `OPERATOR_SESSION_DAYS` | 30 | sign-in lifetime; sessions are also ended server-side on logout |
| `OPERATOR_WD_INTERVAL / _TIMEOUT / _FAILS / _STARTUP / _GRACE` | 20 / 15 / 4 / 180 / 60 | watchdog check period, /health timeout, misses before restart, startup wait, grace |
| `OPERATOR_LOG_MAX_MB / OPERATOR_LOG_KEEP` | 20 / 5 | log rotation size and gzipped copies kept |
| `OPERATOR_EMB_DIR` | `<app>/data` | embedding model + vector cache location |
| `OPERATOR_OFFSITE_BACKUP` | empty | rclone `remote:path` or rsync `user@host:path` for a copy of each backup |
Blank `KEY=` lines in an env file now count as unset (they used to crash startup or point paths at ".").
Sign-in throttling: 8 failures per 15 min per IP or username. Behind Caddy, uvicorn runs with `--proxy-headers` so each client is throttled on its own IP.
Backups: `scripts/backup.sh` (operator.db + every tenant DB, 0600, keeps 20); `scripts/restore.sh <tgz> --check` verifies without changing anything.

## 1. Switches (all default OFF, per tenant)
| Switch | Where it can change | Effect when OFF |
|---|---|---|
| `live_meta_enabled` | `scripts/tenant_admin.py switch <t> meta on --juniors-yes "..."` (box only) | No Meta call is made. Owner tenant keeps the mock adapter; a client tenant gets `NeedsLogin` (409), never silent mock data |
| `meta_allowlist` | `tenant_admin.py allow <t> act_<digits> --juniors-yes "..."` | Empty list = Meta stays closed even if the switch is on |
| `live_calendar_enabled` | `tenant_admin.py switch <t> calendar on --juniors-yes "..."` | Local calendar (SQLite). No Google call, no invite |

These keys are in `settings.BOX_ONLY`. `/api/settings` refuses them with a 403, and the tenant connections API rejects unknown
fields. A tenant owner cannot turn live on from the UI. Turning ON needs a recorded yes, which is written to the tenant audit log. Turning OFF needs nothing.
`/ready` shows `ads_adapter`, `meta_allowlist_size`, `live_meta_enabled`, `live_calendar_enabled`, `calendar` and `tenants`.

## 2. Security (what the higher bar added)
- **No stubs in product paths.** `live/meta.py` (MetaClient), `live/gcal.py` (GoogleCalendar) and `chain.py` are the exact code that runs live.
  Tests replace only the HTTP transport (`live/net.set_transport`) with fake Meta and Google servers (`tests/fakes.py`).
  Any request to another host fails the test (599 + `wire.stray`).
- **Webhook signature.** `X-Hub-Signature-256` is HMAC-SHA256 over the raw body, compared in constant time with the tenant's own app secret.
  Before Meta is connected, a random per-tenant practice secret is used instead, so the endpoint is never unsigned. A bad signature gets a 403.
  Bodies over 256 KB are rejected, and the GET handshake checks the tenant's own verify token.
- **Idempotency.**
  - Webhooks: `chain_inbox.dedupe_key` is UNIQUE per leadgen id.
  - Leads: `chain_leads.leadgen_id` is UNIQUE.
  - Invites: a deterministic Google event id (base32hex of tenant + booking) means a retry or double tap can't create a second event.
    A 409 from Google is read back, not duplicated.
  - Queue decisions are single-shot.
- **Retries and backoff.** Exponential backoff with jitter on 429/5xx/connection errors, honouring `Retry-After`. Meta rate-limit codes
  (4, 17, 32, 613, 800xx) are retried, and `X-Business-Use-Case-Usage` throttles. POSTs are never blindly retried.
  The chain inbox retries up to 8 times on a backoff schedule, then marks the item `dead` (errors are kept redacted).
- **Rate limits.** A client-side token bucket per (tenant, host).
- **Audit log.** Each tenant DB records webhook receipts, lead fetches, qualifications, queue decisions, invite create/block/fail,
  vault saves (field names only), switch flips with the recorded yes, and KB scope changes.
- **Secrets.** Each tenant has an AES-256-GCM vault with a fresh nonce per write. The tenant id is the associated data, so a blob copied
  into another tenant fails to decrypt. Each tenant has its own key file (mode 600). `appsecret_proof` is sent on every Meta call.
  `live/net.redact` scrubs tokens (EAA…, ya29…, 1//…, `access_token=` …) from every error, log and audit line.
  APIs return "set / not set", never values.
- **Never-invite list.** The owner's two personal Gmail addresses are hard-coded as SHA-256 hashes (`live/gcal.py: NEVER_INVITE_SHA256`); more can be added with `OPERATOR_NEVER_INVITE`. The check canonicalises Gmail
  (dots, +tags, googlemail.com), so a dotted `+tag` googlemail.com variant is refused as well. Add James with
  `calendar_blocked_attendees` once his address is known. The check runs at proposal AND again at send time.
- **Spend.** Meta creates are PAUSED only, then re-read. Anything that comes back not PAUSED is forced back to PAUSED and marked failed.
  There is no activate or budget-raise path. Every create sits behind the approval queue, and the owner taps.
- **Approvals.** Calendar invites and `-change` items are owner-only (a setter gets a 403). Nothing reaches a person before the tap.

## 3. Multi-tenant
- **Per-tenant data.** `data/tenants/<id>/tenant.db` holds settings, branding, AI budget (0 for new clients), users/RBAC, sessions,
  approval queue, audit, chain tables and calendar. `kb/` holds the tenant's own material, and the tenant has its own vault and key.
  The registry lives in `data/tenants/registry.db`.
- **Course KB ("not for resale").** Only the single owner tenant can have `kb_scope=course`. Provisioning or re-scoping a client
  to `course` raises LicenceError. Clients start `empty` and can move to `own` (their own uploads, citations prefixed `<tenant>:`).
- **Routing.** Tenants are served at `/t/<tenant>/…` on the main app. `tenant_app.pinned(tid)` serves one tenant per port and 404s every other tenant's path.
  Sessions are cookies scoped to `/t/<tid>` and looked up only in that tenant's DB.
- **Provisioning.** `scripts/tenant_create.py <id> "<Name>"` writes the generated owner password to a mode-600 file; it is never printed.
- **Local only.** Nothing is deployed publicly.

## 4. The connected chain (per tenant)
Meta lead webhook (signed) → tenant inbox → Meta lead fetch with the tenant's own token → qualification (score + tier) with citations
from the tenant's KB scope → follow-up DMs (approval queue) → reply → booking DM with real free slots (freeBusy on the tenant's calendar)
→ calendar-invite proposal (approval queue, owner tap) → Google event + invite with reminders → show-up ladder (approval queue)
→ outcome → `/t/<tid>/report`.
Proof: `tests/test_chain_e2e.py` runs it for 3 tenants (owner/course, client/empty, client/own) over HTTP against the doubles.

**Not connected yet, and why:**
- **Delivery of follow-up, booking and ladder DMs to the lead.** Approved items go to the MOCK Instagram transport. Lead-form leads give
  phone + email, email is fully stopped, and there is no live IG/SMS/WhatsApp sender. Today a person sends them by hand.
- **Inbound replies.** There is no inbound channel; a setter records the reply (`/leads/<id>/reply`).
- **Public webhook.** Meta needs a public HTTPS URL. There is none until hosting exists.
- **Live Meta ad writes.** The PAUSED-only create path is built and tested, but no UI button proposes new ads (UI is frozen at ca9faca).
  It is reachable through the approval queue/API.

## 5. What going live needs
**Meta**
- A Meta app (Business type) in Junior's Business Manager.
- A system user, assigned the ad account(s) and the Page.
- A token with `ads_read`, `ads_management` and `leads_retrieval`, plus `pages_manage_metadata` / `pages_show_list` / `pages_read_engagement`
  to subscribe the Page to `leadgen`.
- Lead Access Manager must allow the app.
- The ad account ids (`act_…`) to allowlist.
- Using his OWN business's assets at standard access usually avoids App Review. Managing other businesses' accounts
  (clients) needs Advanced Access, which means **App Review + Business Verification (company documents; an ID-style check)**.
- Business Manager admins must have **2FA** on.
- Webhook: the public HTTPS URL `/t/<tid>/webhooks/meta`, plus the verify token from the vault.

**Google Calendar**
- Which Google account hosts the calendar (it must not be one of Junior's personal addresses if those are never to be invited).
- A Google Cloud project with the Calendar API on, and an OAuth client.
- Scopes: `calendar.events` + `calendar.freebusy`.
- One consent click by the account owner (**Google sign-in + its 2FA**).
- The consent screen must be **In production**: in "Testing", refresh tokens expire after 7 days.
- These are sensitive scopes, so there is an "unverified app" warning unless the app is Google-verified.
  A Workspace "Internal" app avoids that.
- No booking page and no sending domain are needed: Google sends the invite.

**Hosting (multi-tenant)**
- A server (a **purchase**; a small VPS is typically ~£5–£15/month).
- A domain (~£10/yr) with a DNS A record.
- TLS via Let's Encrypt (free, automatic with Caddy).
- Backups.
- A licence decision on course material: it stays owner-tenant-only.
