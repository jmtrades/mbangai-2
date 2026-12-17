# Deploy safety, staging and ops switches (addendum G1, G2, G4–G8)

Everything below is a Render or account setting that only Junior changes. The code for each is already in place and stays in its
safe default until the setting is made. No setting here is changed by the app or by Claude.

## G7. Staging, and production deploys only after CI passes

Status on 30 Nov 2026 (independent Linux review of `cdf49f73`): **not in place yet.** Render still builds `master` on every
commit, before CI has finished (step 2 below is a dashboard change that has not been made), there is no staging service, and the
last Actions run started no jobs at all (GitHub billing limit). Until step 2 is done the gate is manual and has no exceptions:
**nothing is pushed to `master` unless the Actions run for that exact commit is green** (8 pytest shards, web, lint, gitleaks)
**and the container check for that commit is green** (`.github/workflows/container.yml`: real knowledge store hydrated, the
image built, `/healthz` from the running container). A run whose jobs never started is not a pass.

Branches: Render deploys `master`. GitHub's default branch is `main`, a separate line that is not deployed; do not merge release
work into it or deploy from it. Because the workflows are not on `main`, GitHub's "Run workflow" button is not offered for them:
CI runs by pushing a branch (`windows-local-setup`, `staging`, `master`; the container check by pushing the commit to
`container-check`).

1. **CI already runs on every push** (`.github/workflows/tests.yml`: the full suite in 8 shards plus a gitleaks scan). It now also
   runs on pushes to a `staging` branch.
2. **Production waits for CI.** Render dashboard → `mbang-ai` service → Settings → Build & Deploy → *Auto-Deploy*: change
   "On Commit" to **"After CI Checks Pass"** (API field `autoDeployTrigger: checksPass`). A push whose checks fail then doesn't deploy.
3. **A staging service** (extra cost; Junior approves): New → Web Service from the same repo, branch `staging`, same plan as
   production (`1c-2g`) so the load test (G6) means something, its own 10 GB disk, and these env vars:
   `OPERATOR_ENV=staging`, `STRIPE` keys in TEST mode only, no live provider keys (AI off unless Junior activates it there),
   `OPERATOR_PUBLIC_URL=https://<staging-service>.onrender.com`. Seed it with test accounts only (`.invalid` addresses).
4. **Promote step.** Merge to `staging` → CI green → staging deploys → check `https://<staging>/health` shows the branch sha:
   `git rev-parse staging` must equal the `sha` in `/health`. Smoke-test there. Then fast-forward `master` to that same sha:
   `git checkout master && git merge --ff-only staging && git push`. Production deploys only after its own CI run passes.
5. Keep the master rule: rollback tag first, `/health` sha check after deploy, roll back if anything breaks.

## G8. The minute of 502s on each deploy

Why it happens and what members see is in `docs/DEPLOY_DOWNTIME.md` (one instance with a disk can't do zero-downtime deploys).
Already in the code: the web app retries reads (GET) quietly for about 2 minutes on 502/503/504 and shows one "The app is updating"
banner; writes are never retried automatically, so nothing is charged or sent twice.

Not code (Junior): to show a friendly page instead of Render's raw 502 for visitors who arrive during the gap, put Cloudflare in
front with a custom 502/503 error page ("Updating, back in a minute"), or use Render's maintenance mode for planned changes.
Deploy in the quiet window (UK 02:00–06:00) and batch env-var changes (each save is a deploy).
Open item for the chat-loop owner: a test that a turn cut by the restart is not charged (G8 / Q10).

## G1. Member-published pages

Default (no setting): pages that run script (funnel engine pages with a pixel or Tag Manager) are served with a CSP `sandbox`
(no `allow-same-origin`), so they can't use a visitor's app session. Pages with no script are unchanged.
Live check after deploy: open a published engine page, confirm the form still registers and the pixel/GTM still fires (Meta Pixel
Helper / GTM preview). In a sandbox the pixel can't set its first-party cookie, so attribution is weaker; option A fixes that.

Option A (Junior buys a separate domain, e.g. `mbangpages.com`): add it as a custom domain on the Render service, point DNS at
Render, then set `OPERATOR_PAGES_ORIGIN=https://mbangpages.com`. Visitors without an app session are sent to that domain for
`/s/`, `/d/`, `/w/`, `/p/` pages; it serves member pages and their assets only (no sign-in, no API). Signed-in previews stay
sandboxed on the app host. Do not use a subdomain of mbangai.com: it must be a different registrable domain.

## G2. Real visitor IP for rate limits

`buyer.client_ip` trusts only the last `OPERATOR_TRUSTED_PROXY_HOPS` X-Forwarded-For entries (default 1 on Render: Render's edge).
If Cloudflare proxies in front of Render (orange cloud), set `OPERATOR_TRUSTED_PROXY_HOPS=2`. Nothing else reads the header.

## G4. Error tracking and push alerts

- `OPERATOR_SENTRY_DSN=https://<key>@<org>.ingest.sentry.io/<project>`: unhandled errors are sent by the built-in reporter
  (no SDK), scrubbed (no bodies, headers, cookies, query strings, emails or secrets), at most one per error per 10 minutes.
- `OPERATOR_ALERT_WEBHOOK=https://...` (Slack/Discord/Teams incoming webhook) and/or `OPERATOR_ALERT_EMAIL=<Junior's address>`
  (uses the sign-up mail provider: `OPERATOR_SIGNUP_MAIL=provider` and its settings). Optional: `OPERATOR_ALERT_EVERY_S` (300),
  `OPERATOR_ALERT_COOLDOWN_MIN` (60).
- External uptime check (Junior's account, e.g. UptimeRobot or Better Stack): HEAD or GET `https://mbangai.com/health` every
  minute, alert to the same address. Render: set "Notify on deploy failure" on for the service (failed deploys are Render's).
- Live check: owner command centre → launch readiness shows "Error tracker: configured" and "Push alerts: configured"; trigger a
  test alert by setting `OPERATOR_ALERT_ERR_PCT=0` briefly on staging, not production.

## G5. Off-site backups

Set on Render (names only; values from the bucket provider): `OPERATOR_OFFSITE_S3_ENDPOINT`, `OPERATOR_OFFSITE_S3_BUCKET`,
`OPERATOR_OFFSITE_S3_REGION` (`auto` for R2), `OPERATOR_OFFSITE_S3_ACCESS_KEY_ID`, `OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY`
(a key limited to that bucket), `OPERATOR_OFFSITE_BACKUP_KEY` (32 random bytes, base64; keep a copy in a password manager, off
Render). Optional: `OPERATOR_OFFSITE_S3_PREFIX` (`backups/`), `OPERATOR_OFFSITE_KEEP` (14).
The daily backup is then encrypted (AES-256-GCM) and uploaded; a weekly drill restores the newest copy from the bucket into a temp
dir and checks every database. The owner health card shows "Off-site copy: N h ago"; over 26 h raises an alert.

## G6. Load test (staging only)

`scripts/load_staging.py` refuses mbangai.com and needs `OPERATOR_LOAD_TARGET=staging`. Run it from your own machine against
the staging service on the same plan, with test accounts in a JSON file, e.g. 50 members, 10 chatting, plus a mix file for
5 builds and 3 page captures. It reports p95 per step, 5xx, and the lowest free memory (from `/readyz`); check Render's Metrics tab
for peak memory and OOM restarts. Done when non-AI p95 < 3 s with 0 OOM restarts; then Junior picks the plan.

## Provider checks after deployment

To verify a specific release, set the non-secret Render variable `OPERATOR_VERIFY_PROVIDERS_SHA` to the full 40-character commit SHA for that release. Leave it unset for normal operation. The leader compares the switch to `RENDER_GIT_COMMIT` and runs once per matching process after startup. Clear the switch after the check. Restarting with the same revision and switch requests another check.

Filter private service logs for `provider-check` and the first twelve characters of the SHA. The log contains fixed result codes and an aggregate count of unsaved cards. A final `finished=yes` indicates that the loop completed. Review individual status codes for failures. No endpoint exposes this report to the public.

- The Higgsfield usage read verifies the analytics scope. Generation and account credit still need separate confirmation.
- Use a separate OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN for OPERATOR_TEST_GHL_LOCATION_ID when the normal private integration belongs to another location. The private GHL integration must be bound to an allowed test location and return that same location. The account guard remains in force. A saved OAuth connection is tested separately.
- A Commas merchant check reads webhook registrations for the configured environment. Follow the [billing guide](COMMAS_BILLING.md) before switching purchases.
- The remaining platform reads verify configured provider identities or scopes. The platform vault then runs the regular owner read checks on saved cards. Those checks can refresh OAuth grants and record health. Client workspaces are never enumerated. An app registration alone cannot establish a member's access.
- The check does not submit paid jobs, create orders, send messages, or publish content.
