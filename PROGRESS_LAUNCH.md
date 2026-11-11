# Launch progress (CLAUDE_LAUNCH_FINAL_PROMPT.md)

**Branch:** `windows-local-setup`. Per Junior's rules this is the branch Render auto-deploys. There is no master, no merge and no force-push, and this overrides the prompt's "master". Times are UK.

## L0 baseline (11 Nov 2026)
- **Live:** `/health` and `/readyz` 200, deployed sha `97deb761` (billing v2 complete).
- **Missing on the live site:** `/robots.txt`, `/sitemap.xml`, `/refunds`, `/acceptable-use`, `/cookies`, `/apple-touch-icon.png`, `/icon.svg` and `/manifest.webmanifest` all returned 404. `/favicon.ico` returned 301.
- **Root cause of the robots 404:** Render runs `operator_ai.app:app` directly. The `/robots.txt` handler lives in `public_proxy.py`, which only the VPS deploy (Caddy + systemd) uses.
- **Linux suite:** not run. No Docker or Linux box here, and installing one needs approval. The last Windows full run was 5,656 passed, 33 failed (Windows/order effects), 31 skipped, 1 error.
- **Tooling:** Gitleaks and Playwright are not installed (installs need approval). `scripts/secret_scan.py` is used before every push.

## Package A (billing)
Done before this prompt: commits `0c2c367f` … `97deb761` (see `docs/billing/REPORT.md`). Still open:
- A8 pause/resume at 0 credits;
- `CostPreview` wiring into every action button.

## Package C (legal): in progress, uncommitted
- **Pages:** new `/refunds`, `/acceptable-use` and `/cookies`. Terms and Privacy rewritten to match the code.
- **Placeholders:** visible `[[...]]` placeholders plus the banner "Draft: pending legal review. Business details to be confirmed."
- **Support email:** the support address is the fallback (`legal.SUPPORT_EMAIL_DEFAULT`).
- **Versions:** `legal.VERSION`, a per-page sha256 in `legal_versions`, and `terms_accepted` audit rows at both sign-up paths.
- **Readiness:** reports `missing_env`, `optional_missing`, `solicitor_reviewed` and `launch_ready`.
- **Pixel consent:** funnel-engine pages load pixels only after the visitor clicks Allow (`generate._consented`). VSL pages already had a consent gate.
- **Box-only sign-offs:** `settings.SIGNOFF_FLAGS`, set through `scripts/tenant_admin.py signoff`. Also added `tenant_admin.py billing-flag`, the command the billing docs referenced but the script didn't have.
- **Tests:** `tests/test_legal_pages.py`, `tests/test_tenant_admin_flags.py`.

## Package D (polish): in progress, uncommitted
- **`operator_ai/public_site.py`:** robots (Disallow-all outside production; production allow-list plus sitemap), sitemap, favicon (200), apple-touch icon, 192/512 icons, `og-image.png` (1200×630, from `scripts/make_brand_assets.py`) and the root manifest.
- **Member domains:** their own robots and sitemap, served via `HostRouter`.
- **Error pages:** branded HTML 404/500 for browser page requests. API JSON is unchanged.
- **Meta tags:** OG, canonical and twitter tags in `web/index.html` and `web/door.html`. The home page becomes `index,follow` only in production.
- **AI footer:** `sites.ai_footer_on()` reads the workspace setting `site_ai_footer`, else `OPERATOR_SITE_AI_FOOTER` (default 0). The label is off on live pages, kept on previews, and also applied to VSL pages.
- **Tests:** `tests/test_public_site.py`. Updated `test_favicon_route`, `test_legal` and `test_build1`.

## Package G (readiness): in progress, uncommitted
- **Readiness check:** `operator_ai/launch_readiness.py` provides `report()`, used by `GET /api/owner/launch/readiness` (owner) and `scripts/prod_readiness.py` (dry run, exits 1 when not ready).
- **Docs:** `docs/launch/PRODUCTION_FLIP.md`, `docs/launch/RUNBOOK.md`, `docs/legal/README.md`. The old checklist now points to the new one.
- **Tests:** `tests/test_launch_readiness.py`, written but not yet run.

## Package E (connectors): done this pass
- `operator_ai/connector_states.py`: E1 states, the E2 known-issue table (clears on the first successful sign-in), live rejection recording in the OAuth callback, and `env_notes()`.
- Inventory rows now carry `launch_state`, `launch_reason`, `missing_env` and `last_read`.
- Docs: `docs/connectors/CONNECTOR_STATUS.md`, `REDIRECT_URIS.md` (generated from code), `ROTATION.md`. Tests: `tests/test_connector_states.py`.

## Package A: pause/resume (media jobs)
- `creative_jobs`: `paused_for_credits` with `need_credits`. `resume_paused()` runs from `credits.fulfil` and the ops worker tick. Tests: `tests/test_paused_for_credits.py`.

## Package B (custom domains)
- `operator_ai/custom_domains.py` and `api_custom_domains.py`: one state machine for Netlify and built-in hosting, member approval cards, an owner Render step, daily re-verification, and a neutral 404 for non-live hosts. Doc: `docs/hosting/CUSTOM_DOMAINS.md`. Tests: `tests/test_custom_domains.py` (14).
- Blocked: the real domain run (needs a test domain).

## Not done
A pause for webinar and browser runs, `CostPreview` wiring, H (blocked), L0 inventory, E4, F. See `docs/launch/REPORT.md`.
