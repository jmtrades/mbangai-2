# MBang AI launch runbook

Read this with `PRODUCTION_FLIP.md`, which covers the gated steps. Deeper procedures live in `docs/RELEASE_RUNBOOK.md`: migrations, rollback, backups, the restore rehearsal and observability.

## Go-live order (one sitting)
1. Run `python scripts/prod_readiness.py`. The only failing items should be the ones you are about to supply.
2. Set the legal details and support email in Render. Record the solicitor, accountant, Stripe account and Stripe Tax sign-offs with `scripts/tenant_admin.py signoff`.
3. Turn on billing v2 in Stripe TEST, then run the migration (`PRODUCTION_FLIP.md` section 1).
4. Production mode (section 2, GATED).
5. AI budget activation (section 3, GATED).
6. Stripe live (section 4, GATED).
7. First invite wave (below).

## First-hour checks
- **Health:** `/health` returns `ok: true` and its `sha` equals the Render deploy. `/readyz` returns 200.
- **Public pages:** `/robots.txt`, `/sitemap.xml`, `/favicon.ico`, `/terms`, `/privacy`, `/refunds`, `/acceptable-use` and `/cookies` all return 200 with no DRAFT banner.
- **Owner System panel:** every required env name is present (names only). Approvals load.
- **Errors:** `GET /api/ops/errors` (owner) shows no new 5xx refs. The `metrics.LIMITS` alerts are quiet: error rate under 2%, p95 under 5 s, queue under 200, backup under 26 h.
- **Billing:** for one real pack bought by Junior, the webhook is verified, credits are added once, and `verify_ledger()` passes.

## Launch credits for new members (owner click, C-01)
Without a grant, a new member has only the free plan's monthly credits and can't afford a funnel or webinar build. Nothing creates a grant by
itself: credits cost real AI money, so the platform owner decides.
1. Sign in as the platform owner. Open **Control > Client credits**. The **Launch credits** card's first line says whether a new member is covered
   (the same line as `GET /api/owner/credit-grants/health`).
2. Either press the template **Free monthly allowance** (programme members, every month) or fill the form: **Who gets it** = New members,
   **Credits per member** = at least the "needed" figure in that line, **Days until it ends** = 30.
3. Press **Check what it costs**, read the worst-case cost in the confirm line, then **Yes, create it**.
4. Check: `GET /api/owner/credit-grants/health` says `new_member_covered: true`; a member's `GET /api/credits` shows `launch_grant`.
To stop it: **Pause** on the grant's row. Credits already given stay until their end date.

## Wave plan for the 700-person waitlist
- **Basis:** `docs/CAPACITY_700.md`. It is a model, not a measured load test; the representative AI load has not been run.
- **Waves:**
  - Wave 1: 25 members. Watch them for one hour.
  - Wave 2: 75 more, next day.
  - Then 150 a day while error rate stays under 2% and p95 under 5 s.
- **Watch:** AI slot waits (`OPERATOR_LLM_MAX_INFLIGHT`) and browser-agent concurrency. Both are the first limits to hit.

## Pause sign-ups
Set `OPERATOR_BUYER_SIGNUP=0` in Render and redeploy. New sign-ups get a clear "closed" message, and existing members aren't affected. Invites can still be issued for later.

## Roll back a deploy on Render
In Render, open service `mbang-ai`, then **Deploys**, pick the last good deploy, and choose **Rollback**. Or push a `git revert` commit (never force-push). Confirm that `/health` `sha` shows the old commit. Data on `/data` is not touched by a rollback; schema rollbacks follow `docs/RELEASE_RUNBOOK.md` section 4.

## Maintenance
To stop all paid work at once, set `OPERATOR_DISABLE_LLM=1` (rules-only answers). The `spend_guard` freeze stops ad writes.

## Who to contact
- **Junior:** product and business decisions, and every GATED step.
- **Ramsey:** provider consoles and keys (Stripe, Render, Cloudflare, connector apps), DNS and rotation.
- **Support inbox:** the address in `OPERATOR_SUPPORT_EMAIL` (receiving only; the app never mails it).
