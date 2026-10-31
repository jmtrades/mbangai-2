# Connect / OAuth security review (W6, 31 Oct 2026)

Scope: every "Connect with …" flow (`operator_ai/oauth_connect.py`, `operator_ai/api_oauth.py`), Meta's own flow (`operator_ai/meta_ads.py`,
`operator_ai/api_meta.py`), the credential vault (`operator_ai/connections.py`) and paste-a-key connects (`/api/mbang/exec/areas/{id}/connect`).
Tests: `tests/test_connect_security.py`, `tests/test_oauth_connect.py`, `tests/test_api_meta.py`, `tests/test_tenant_isolation_matrix.py`.
Everything below was checked against fake providers only: no real client or ad account was touched.

## Summary

| Area | Before | Now | Status |
|---|---|---|---|
| `state` | 32 random bytes, server-side, single use, 15 min TTL, bound to the user who started it (Meta: 24 bytes, same rules) | unchanged | OK |
| PKCE (S256) | Google, Calendly | unchanged; the others don't support it for confidential web clients (Meta, TikTok, Stripe, Netlify, HighLevel, Slack) and use the client secret instead | OK / provider limit |
| Redirect URI | built from `X-Forwarded-Host`/`Host` of the request when no public URL was set: a spoofed header produced a redirect URI (and a stored per-state redirect) on any domain | forwarded headers count only with `OPERATOR_TRUST_PROXY=1`; any host must be on the allowlist (`localhost`, `127.0.0.1`, plus `OPERATOR_ALLOWED_HOSTS`), else `http://127.0.0.1:PORT`. `OPERATOR_PUBLIC_URL` / tunnel file still win | **Fixed** |
| Platform secrets | the server's Google client secret, Google Ads developer token, Stripe **platform** secret key and Meta app secret were copied into every workspace's vault on connect | stored as `@platform:NAME` references, resolved from the server environment at use time; only four whitelisted names resolve, anything else resolves to "" | **Fixed** |
| Forged references | n/a | a workspace typing `@platform:…` into any field is refused (400) | **Fixed** |
| Stripe account pinning | a workspace could keep the platform key and change `account_id` by hand, i.e. act on another connected account with the platform key | `account_id` is pinned while the entry holds the platform key: disconnect, then connect again (400 otherwise) | **Fixed** |
| Scopes | Google always added `openid email profile` | `openid email` only (the From name falls back to the email); each area asks only for its own scopes. `gmail.metadata` stays (reply/bounce detection) and is documented as restricted | **Fixed** |
| Token encryption at rest | AES-256-GCM, fresh nonce per write, workspace id as associated data (a vault copied into another workspace fails to open); dir 700, files 600; API never returns values | unchanged; test asserts no plaintext token or connection name in `vault.bin` | OK |
| Key storage | the AES key file sits next to the vault on the same disk | unchanged | **Open** (see below) |
| Revoke / disconnect | Google (skipped while another Google area still uses the grant), Calendly, Slack, TikTok, Stripe deauthorize; Meta only wiped locally | Meta now calls `DELETE /me/permissions` (one attempt) before the wipe; the wipe always happens even if the provider call fails; audit row `meta_revoked` / `meta_revoke_skipped` | **Fixed** (Netlify, HighLevel: no revoke API, the card says so) |
| Who can connect | owner role of the workspace only (`R("ads")` + `_owner`) | unchanged; cross-workspace calls are covered by the isolation matrix | OK |
| Secrets in logs/responses | values never returned; tests assert tokens/secrets absent from status JSON | unchanged | OK |
| Login CSRF | state bound to the signed-in user; callback on another session fails | unchanged | OK |

## Details

**Redirect validation.** `public_base()` order: `OPERATOR_PUBLIC_URL` → `data/public_prod/url` (https only) → request host *only if* allowlisted →
`http://127.0.0.1:PORT`. Host strings must match `[a-z0-9.-]+(:port)?` (no `@`, `/`, spaces). Behind a reverse proxy set
`OPERATOR_TRUST_PROXY=1` and `OPERATOR_ALLOWED_HOSTS=app.example.com`. Providers also enforce their registered redirect list, so this is defence in depth,
but it stops us storing an attacker's redirect with the state row.

**Platform references.** `connections.PLATFORM_REFS` = `OPERATOR_META_APP_SECRET`, `OPERATOR_GOOGLE_CLIENT_SECRET`, `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN`,
`OPERATOR_STRIPE_PLATFORM_SECRET_KEY`. `connections.get()` resolves them; `_load()` (raw) never does, so backups and vault files hold no platform
secret. Rotating a platform secret now takes effect for every workspace on restart, without reconnecting. A workspace that pastes its **own**
key is unaffected (stored encrypted as before).

**Key management (open).** `vault.key` (32 bytes, 600) is on the same disk as `vault.bin`, so a full disk/backup copy decrypts both.
Recommended next step (≈0.5 day): `OPERATOR_VAULT_KEK` from the process environment or a KMS, used to wrap each workspace's data key
(`vault.key` → `vault.key.wrapped`), with a one-time migration and a test that the vault cannot be opened from disk alone. Backups should exclude
`secrets/` or be encrypted separately.

**Not covered / provider limits.**
- Meta, TikTok, Netlify, HighLevel, Slack: no PKCE for confidential clients; the client secret never leaves the server.
- Netlify tokens are full-account (no scopes). Use a dedicated Netlify team for client sites.
- Meta long-lived user tokens last 60 days; there is no refresh, so the card asks to reconnect when Graph returns code 190.
- Google apps in *Testing* issue refresh tokens that expire after 7 days. Publish and verify the app for production.

## Env variables added

| Variable | Default | Meaning |
|---|---|---|
| `OPERATOR_ALLOWED_HOSTS` | empty | comma list of extra host[:port] values accepted for building redirect URIs |
| `OPERATOR_TRUST_PROXY` | off | `1` = read `X-Forwarded-Proto/Host` (still allowlisted) |
