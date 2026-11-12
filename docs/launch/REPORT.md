# MBang AI launch pass: report (11 Nov 2026)

**Branch:** `windows-local-setup`. Render auto-deploys it. There was no master, no merge and no force-push.
**Gates:** no gated switch was flipped. `OPERATOR_ENV` is untouched, Stripe stays in TEST, nothing was sent, and no caps were raised.

## What's live after this push
| Area | What | Check |
|---|---|---|
| D polish | `/robots.txt` (Disallow-all until production), `/sitemap.xml`, `/favicon.ico` (200), `/apple-touch-icon.png`, `/icon-192.png`, `/icon-512.png`, `/og-image.png`, `/manifest.webmanifest`; OG, canonical and twitter tags; branded 404/500 pages for browsers (API JSON unchanged); member domains serve their own robots and sitemap | `curl -I https://mbangai.com/robots.txt` |
| D polish | "Page drafted with AI" is off on live member pages by default (`OPERATOR_SITE_AI_FOOTER`, or per-workspace setting `site_ai_footer`) and kept on previews | — |
| C legal | `/refunds`, `/acceptable-use` and `/cookies` are new; `/terms` and `/privacy` were rewritten to match the code's numbers. Pages are versioned (`legal_versions` hashes), and `terms_accepted` is audited at both sign-up paths | pages show the DRAFT banner and `[[...]]` placeholders until Junior's details are set |
| C consent | Funnel-engine pages load the Meta pixel or GTM only after the visitor clicks **Allow**; "No thanks" carries equal weight | — |
| C/G tooling | `tenant_admin.py billing-flag` and `tenant_admin.py signoff` (box only, need `--juniors-yes`) | — |
| G readiness | `GET /api/owner/launch/readiness` (owner) and `scripts/prod_readiness.py` (dry run, prints NOT READY plus blockers). Runbooks: `docs/launch/PRODUCTION_FLIP.md`, `docs/launch/RUNBOOK.md` | — |
| E connectors | One launch state per connector (`connector_states.py`), shown in the inventory as `launch_state`, `launch_reason` and `missing_env`. Whop, Salesforce and Square show `provider_rejected` with the exact reason; Stripe and Close show `redirect_not_registered`; Netlify and TikTok Ads show `setup_required`. Each clears on the first successful sign-in. Docs: `docs/connectors/CONNECTOR_STATUS.md`, `REDIRECT_URIS.md`, `ROTATION.md` | — |
| B domains | Members can connect their own domain through their Netlify account or MBang AI hosting. One state machine covers both: approval card, then exact DNS records, then checks, then HTTPS confirmed, then live. Domains in any other state get a plain 404. Plan limits are enforced, cross-workspace claims refused, live domains re-checked daily. Doc: `docs/hosting/CUSTOM_DOMAINS.md` | — |
| A billing | A media job at 0 credits now **pauses** (`paused_for_credits`, "About N credits to finish") and **resumes by itself** after a top-up, a grant or the worker tick. Both steps are audited | — |

## What Junior needs to set or do
1. **Render env:**
   - `OPERATOR_LEGAL_ENTITY`, `OPERATOR_LEGAL_ADDRESS`, `OPERATOR_PUBLIC_URL=https://mbangai.com` and `OPERATOR_SUPPORT_EMAIL`;
   - optionally `OPERATOR_LEGAL_COMPANY_NO` and `OPERATOR_LEGAL_VAT_NO`.

   Until these are set, the legal pages keep the DRAFT banner.
2. **Solicitor review** of all seven legal pages, then run `python scripts/tenant_admin.py signoff legal_reviewed_at "<firm, date>" --juniors-yes "<when you confirmed>"`.
3. **Accountant VAT/breakage sign-off, Stripe account verification and Stripe Tax registrations:** record each the same way (`accountant_vat_signoff_at`, `stripe_account_verified_at`, `stripe_tax_confirmed_at`).
4. **Decide** whether live member pages say "Page drafted with AI" (`OPERATOR_SITE_AI_FOOTER=1`). The default is off.
5. **Billing v2 in TEST:** follow `docs/launch/PRODUCTION_FLIP.md` section 1. It is not gated.
6. **Every GATED step** (production mode, AI budget activation, Stripe live, connector live modes, first sends) waits for your written go-ahead, one step at a time.
7. **Own domains on built-in hosting:** when a member approves one, you get a notification. Add the domain (and `www.`) under Render → mbang-ai → Settings → Custom Domains, then mark it done (`POST /api/owner/domains/{domain}/done`). Also name a test domain for the acceptance run.
8. **Connector consent clicks** on your own test workspace (`CONNECTOR_STATUS.md`, last section). Rows turn green only after those clicks.
9. **Provider reviews** (Meta, Google, TikTok, Microsoft, Slack, HighLevel) are yours to submit.

## What Ramsey needs to do in provider consoles
- **Whop:** turn on the `oauth:token_exchange` permission for the client secret.
- **Salesforce:** re-copy the consumer key and secret from the Connected App.
- **Square sandbox:** register `https://mbangai.com/oauth/square/callback` and `http://localhost:8850/oauth/square/callback`.
- **Stripe Connect (test):** register `https://mbangai.com/api/oauth/callback/stripe`.
- **Close:** register `https://mbangai.com/oauth/close/callback`.
- **Netlify:** create the OAuth app and set `OPERATOR_NETLIFY_CLIENT_ID` / `_SECRET`.
- **TikTok Ads:** after approval, set `OPERATOR_TIKTOK_APP_ID` / `_SECRET`.
- **Rotate every key pasted in chat:** `docs/connectors/ROTATION.md`. No code change is needed.
- **Optional cleanup:** remove `MONDAY_CLIENT_ID` (the canonical `OPERATOR_MONDAY_CLIENT_ID` wins).

## Not done, or blocked (honest list)
- **B acceptance run (PENDING):** test domain `member.mbangai.com` is set up. The Cloudflare CNAME `member` → `mbang-ai.onrender.com` is DNS-only, Render's custom domain is added, and HTTPS answers 200 with a valid certificate (checked 11 Nov 2026). The app-side run (request → approve → live, with screenshots) is pending: the live site has no owner account yet. Next: create it with `scripts/create_live_owner.py` from the Render Shell, sign in, then run the flow. Proven with mocks only so far.
- **A, pause/resume and the cost dialog:** done in Phase 2 (11 Nov 2026). Builds pause at 0 credits and resume once; browser runs reserve what the balance covers. Every 100+ credit build or browser run asks first, from a tap (dialog) or from chat (cost card). Not yet clicked through on the live site.
- **H, live E2E H1–H16:** blocked. It needs account creation and test purchases on production; that needs a staging copy or your go-ahead.
- **Linux/Docker suite, Gitleaks, Playwright:** blocked on install approval. The Windows runs used per-file and subset batches (`OPEN_ERRORS.md` E-007, E-008).
- **L0 `SYSTEM_INVENTORY.md`, E4 provider review pack refresh, F open items:** not done in this pass.
- **Full one-process suite:** not run (about 2.5 h on Windows). Verified instead: the C/D subset (640 passed; the one failure was a leak-regex false positive, now fixed), every new test file, and every test that crawls the whole source tree or all routes. Details and counts are in the commit messages.

See `OPEN_ERRORS.md` E-013 … E-020 and `PROGRESS_LAUNCH.md`.
