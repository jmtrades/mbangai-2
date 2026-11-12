# MBang AI launch report

## Launch v2 (12 Nov 2026): status after this pass

Live on mbangai.com (master auto-deploys; each commit below was tested before push):

| Commit | What | Live evidence |
|---|---|---|
| 58e52513 | **CP-01 lockdown.** Demo sign-in route and flags deleted; seeded demo and sample sign-in closed on the public host; drafts at `/s/`, `/p/k…`, `/w/…/room` need the owner's login; `/api/config` needs sign-in; probe bodies are short. "DEMO" UI wording is now "Practice". | `scripts/live_lockdown_check.py`: 0 GAPs. Leftovers `/s/e67e00667ee5`, `/s/78de02c28b76`, `/p/kb9b9fd762025/`, `/p/k9df3fce2a45d/` and both webinar rooms are 404 to strangers. `/readyz` 30/30 200. |
| 58e52513 | **CP-02 never refuse.** No "AI is off", "I haven't built anything", "Fill this part in" or "I can't answer". With AI off, builds return a labelled draft from the member's answers and the programme material; the QA gate still blocks publishing weak copy. The canned "Highest revenue-driving action" card is gone from off-topic questions (method cards are business-only and labelled). | Tests `test_always_answer.py`, `test_copy_gate.py`. |
| 367fa22a, 8f83358f | **AI on, capped at $5.** `scripts/ai_activate.py` writes the activation record bound to ledger `ldg-4ce26e16…`, cap $5 shared by all models, $0.25 per call. **Backup model**: `grok-4` on the same xAI key, tried only after an outcome xAI cannot have billed (never sent, 404, 429). A possibly billed 5xx/timeout and a spend block never fall through. | Tests `test_llm_backup.py`, `test_ai_activate.py`. Live coach answers not yet confirmed (needs Ramsey's signed-in check). |
| 5cd7727a | **CP-03 first slice.** One-time autonomy setup (monthly ad cap, credits cap, channels, standing approval) on the Approval rules page; `/api/mbang/autonomy`, `/kill`, `/resume`. With standing approval, gated actions run without a tap **in practice mode only**; live accounts and ad writes still wait for the tap (AU-20). Kill switch pauses running goal runs. Per tenant. | Test `test_autonomy.py` (practice auto-runs, live never, unticked channel waits, kill stops, owner-only resume, tenant isolation). |
| 7713d507, f8a3783d | `/health` shows the deployed commit again. Search model cache follows `HF_HOME`. | `curl https://mbangai.com/health` |

| 2ae85bc3 | **CP-05 part.** The onboarding pop-up only shows while the business and audience facts are missing (or the member reopens it); Goals stays on Profile. Greeting uses the first name, or the business name when the display name is a label like "TEST". Nav "Onboarding" is now "Client onboarding". | Tests `test_ux1_onboard.py`. |
| 7da3afaf | **C1 / C6 / CP-10.** `#/connectors`, `#/integrations`, `#/creatives`, `#/billing` open real pages. An unknown link shows "choose where to go" instead of starting an "I tried to open X" chat thread. The mic only shows when the server's speech-to-text is installed. | tsc clean. |
| (this commit) | **300-question always-answer eval** (`scripts/always_answer_eval.py`, rules-only, no AI spend): **300 questions, 0 dead ends** (270 business across 20 topics x 5 niches, 30 off-topic). Covers the no-AI fallback; the AI-on run needs Ramsey's OK before spending. **Readiness pack** run locally: `docs/launch/readiness_local_2026-11-12.txt` (NOT READY, not flipped; blockers are legal values, solicitor/accountant/Stripe sign-offs, backups, E-007; mail and ledger rows read Render env, so re-run there). | `docs/launch/always_answer_eval.json` |

### Ramsey: do these
1. Re-run the activation so the backup model is approved too (same $5 cap), in the Render shell:
   `python scripts/ai_activate.py --approver "Junior" --price-verified-by "Ramsey" --cap 5 --expect-ledger ldg-4ce26e16266246f89f466c604d9f3b22 --candidate launch-v2`
   Env vars (if not already): `OPERATOR_AI_LEDGER_ACTIVATION=/data/ai_activation/activation.json`, `OPERATOR_AI_PRICING_FILE=/data/ai_activation/pricing.json`, `OPERATOR_AI_CANDIDATE_COMMIT=launch-v2`. Then `python -m operator_ai.ai_ledger status` should say ACTIVE.
2. Add `HF_HOME=/data/.cache` in Render > Environment so the search model stays on the persistent disk (needs a disk mounted at `/data`).
3. Stripe Dashboard: statement descriptor / account name "MBang AI" (checkout still says the personal name).

### Junior: decide or supply
- CP-04 legal values: company legal name, registered address, company number, VAT number (or "none"). Pages still show `{COMPANY_LEGAL_NAME}` etc. and "Draft: pending legal review"; launch stays EARLY ACCESS.
- Second AI provider for the backup chain: none is in the code or the spend ledger. Adding one needs a key, verified pricing in `ai_pricing.json` and an approval in the activation record. Same-provider backup (`grok-4`) is live meanwhile.
- Support address for the launch host (not a personal Gmail).

### Not done yet (honest)
- CP-05: owner listed as a student, the single "Draft my first VSL" button with the autonomy setup on Get started, and offer-based first prompts.
- CP-06 real ads (needs Meta access), CP-07 brief-driven webinar/VSL output (the apply-URL concatenation was not reproducible from the code: send the live example), CP-08 to CP-12.
- C6 Ads ops layout; A2 embeddings RuntimeError (needs Render logs; `HF_HOME=/data/.cache` may fix the re-download side).
- Run `python scripts/prod_readiness.py` in the Render shell for the real env picture.

### Older not-done list
- CP-03: account audit (AU-02), 90-day plan from Ad Library research (AU-03), re-plan loop on results (AU-06), daily/weekly reports (AU-10), sandbox battery on live (AU-19).
- CP-05 to CP-12, waves W2 onward, the 300-question eval, the readiness pack, and stress-test leftovers C1, C6, A2 (see the sections below as they land).

## Earlier: launch pass report (11 Nov 2026)

**Branch:** `windows-local-setup`. Render auto-deploys it. There was no master, no merge and no force-push.
**Gates:** no gated switch was flipped. `OPERATOR_ENV` is untouched, Stripe stays in TEST, nothing was sent, and no caps were raised.

## What's live after this push
| Area | What | Check |
|---|---|---|
| D polish | `/robots.txt` (Disallow-all until production), `/sitemap.xml`, `/favicon.ico` (200), `/apple-touch-icon.png`, `/icon-192.png`, `/icon-512.png`, `/og-image.png`, `/manifest.webmanifest`; OG, canonical and twitter tags; branded 404/500 pages for browsers (API JSON unchanged); member domains serve their own robots and sitemap | `curl -I https://mbangai.com/robots.txt` |
| D polish | "Page drafted with AI" is off on live member pages by default (`OPERATOR_SITE_AI_FOOTER`, or per-workspace setting `site_ai_footer`) and kept on previews | — |
| C legal | `/refunds`, `/acceptable-use` and `/cookies` are new; `/terms` and `/privacy` were rewritten to match the code's numbers. Pages are versioned (`legal_versions` hashes), and `terms_accepted` is audited at every sign-up path | pages show the DRAFT banner and `{COMPANY_LEGAL_NAME}`-style placeholders until Junior's details are set |
| C consent | Funnel-engine pages load the Meta pixel or GTM only after the visitor clicks **Allow**; "No thanks" carries equal weight | — |
| C/G tooling | `tenant_admin.py billing-flag` and `tenant_admin.py signoff` (box only, need `--juniors-yes`) | — |
| G readiness | `GET /api/owner/launch/readiness` (owner) and `scripts/prod_readiness.py` (dry run, prints NOT READY plus blockers). Runbooks: `docs/launch/PRODUCTION_FLIP.md`, `docs/launch/RUNBOOK.md` | — |
| E connectors | One launch state per connector (`connector_states.py`), shown in the inventory as `launch_state`, `launch_reason` and `missing_env`. Whop, Salesforce and Square show `provider_rejected` with the exact reason; Stripe and Close show `redirect_not_registered`; Netlify and TikTok Ads show `setup_required`. Each clears on the first successful sign-in. Docs: `docs/connectors/CONNECTOR_STATUS.md`, `REDIRECT_URIS.md`, `ROTATION.md` | — |
| B domains | Members can connect their own domain through their Netlify account or MBang AI hosting. One state machine covers both: approval card, then exact DNS records, then checks, then HTTPS confirmed, then live. Domains in any other state get a plain 404. Plan limits are enforced, cross-workspace claims refused, live domains re-checked daily. Doc: `docs/hosting/CUSTOM_DOMAINS.md` | — |
| Phase 4 legal | Placeholders are now `{COMPANY_LEGAL_NAME}`, `{REGISTERED_ADDRESS}`, `{COMPANY_NUMBER}`, `{VAT_NUMBER}`. New `/ai-disclaimer` page. Support email `davidmbangelemva@gmail.com`. The readiness check fails while any placeholder is still on a page (company and VAT number count: set the number, or `none`). Landing footer links seven of them (Data deletion is linked from Privacy); every sign-up form (email, invite code, join code) has an unticked terms box linking Terms, Privacy and the AI disclaimer, and `/api/join` now requires it server-side | `curl https://mbangai.com/ai-disclaimer` |
| Phase 4 access | Visitors without a session get only the landing page at `/` and `/preview/`, now also on Render (which serves the app without the public proxy). The app bundle is 404 until sign-in; only the landing page's own files load. The "Pitch demo" button is no longer on the public page | open mbangai.com signed out |
| Phase 4 connectors | Members see one of three states per connector: **Connected**, **Not connected** (can connect), or **Coming soon** (no platform keys yet, provider rejects our app, redirect not registered, or waiting on review). Members no longer see env names or redirect URIs; the platform owner's own workspace still does. `scripts/connector_status.py` prints the full list (names only) | run it in the Render shell |
| Phase 4 sign-up mail | New blocking readiness item `signup_mail`: email verification and password-reset links need `OPERATOR_SIGNUP_MAIL=provider` plus a provider. The default is `off`, which means no verification or reset email leaves the server | `GET /api/owner/launch/readiness` |
| Phase 1B own video: upload | Members attach their own video (MP4/MOV/M4V/MKV/WebM, up to 1 GB; the first 15 minutes are used) with an upload progress bar, or paste a Google Drive, Dropbox, Vimeo, Loom or direct video link with "cut this into ads". Links download into that member's own upload folder in their own workspace. Every address and every redirect hop must be public (no internal, loopback or metadata addresses), downloads stop at 1 GB, and a link that opens a web page instead of the file gets a plain "share it as anyone with the link, or upload it" answer | chat: attach a video, say "cut this into ads" |
| Phase 1B own video: ads | Reading the video and finding hooks is free. Then the card shows the ad count, the cost (40 credits per finished ad, new `footage_ad` price) and options: intro (a still from their video plus the hook as text), music (none / a quiet generated bed / their own track), b-roll (only their own uploads), end-card text, their logo. Nothing renders until **Go ahead**; 100+ credits go through the cost dialog. Credits are held, then charged only for ads that really rendered; failed ads are refunded. A progress bar shows N of M ads. Cuts are 15/30/60 s where the footage supports it, in 9:16, plus 4:5 and 1:1 for the top hook. Their voice and face are only cut (hook first, fillers and pauses out), never re-voiced or re-generated | — |
| Phase 1B own vs AI | Each finished ad lists its parts with a **Yours** / **Made by MBang AI** / **Yours + MBang AI** badge and times (e.g. "15 s of your own footage; added by MBang AI: Intro, Music, End card") | — |
| Phase 1B filming help | "What should I film?", "give me a script to record", "shot list": a script for one of five angles (common mistake, story, myth, 3 steps, objection), a 4-shot list and filming tips, from their profile. No AI cost; the lines are prompts to say in their own words | — |
| Phase 1B sample pack | Built from a clearly labelled synthetic SAMPLE clip (test pattern and tone, not a real person): 3 ads (9:16, 1:1, 4:5), 19.2 s each, 120 credits charged after the confirm step. Contact sheet and summary: `docs/launch/phase1b_sample/`. Rebuild: `python scripts/sample_footage_pack.py` | open `contact_sheet.jpg` |
| A billing | A media job at 0 credits now **pauses** (`paused_for_credits`, "About N credits to finish") and **resumes by itself** after a top-up, a grant or the worker tick. Both steps are audited | — |

## What Junior needs to set or do
1. **Render env:**
   - `OPERATOR_LEGAL_ENTITY` ({COMPANY_LEGAL_NAME}), `OPERATOR_LEGAL_ADDRESS` ({REGISTERED_ADDRESS}), `OPERATOR_PUBLIC_URL=https://mbangai.com` and `OPERATOR_SUPPORT_EMAIL`;
   - `OPERATOR_LEGAL_COMPANY_NO` ({COMPANY_NUMBER}) and `OPERATOR_LEGAL_VAT_NO` ({VAT_NUMBER}): the number, or `none` if not incorporated / not VAT-registered.
   - **Sign-up email (Phase 4):** `OPERATOR_SIGNUP_MAIL=provider`, `OPERATOR_SIGNUP_MAIL_PROVIDER` (`sendgrid` or `smtp`), `OPERATOR_SIGNUP_MAIL_FROM` and that provider's key or host. Without it the email sign-up and password-reset links are never sent.

   Until these are set, the legal pages keep the DRAFT banner and the readiness check stays NOT READY.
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
- **Phase 4, not done or not verified:**
  - **Live click-through:** not done. It needs a member account on the live site, and I can't create accounts on production. Checked live without signing in: the landing page, the legal pages and that the app bundle is refused.
  - **Email verification on invite-code and join-code sign-ups:** not added. Those codes come from you or a workspace owner; making them wait for an email would lock everyone out while sign-up mail is `off`. The public email sign-up path already verifies by email, but only once the mail provider above is set.
  - **Connector status on live:** depends on which app keys Render has, which I can't see. Run `python scripts/connector_status.py` in the Render shell for the real list. Locally: 16 can connect (paste a key), 43 show Coming soon.
  - **Custom domains acceptance:** still pending (below).
- **Phase 1B, not done or not verified:**
  - **Higgsfield b-roll, generated scenes, statics from frames:** not wired for members. Higgsfield creatives are stored platform-wide and owner-only today, so using them as member b-roll would cross workspaces. B-roll comes only from the member's own uploads. The only AI-made pieces are the intro text, the end card and the optional generated music bed, each labelled.
  - **A brand-new hook intro (item 25):** done only as their own frame plus the hook as text. No AI-generated video scene.
  - **Vimeo and Loom page links:** need `yt-dlp` on the server, which is not installed (install approval). Without it members get "download it and upload the file here". Drive, Dropbox and direct links work without it. Large Drive files (about 100 MB+) open Google's warning page, which is refused with the same advice.
  - **ffmpeg and a font on Render:** not verified. `deploy/Dockerfile` installs ffmpeg, but I can't see what the live service has. Without ffmpeg, video ads answer "blocked" (never faked); without a font, captions and cards are skipped with a warning.
  - **The sample transcript is scripted:** the synthetic clip has no speech, so word timings were injected instead of calling speech-to-text. With a real upload the words come from xAI speech-to-text.
  - **Live click-through:** not done (no member account on the live site).
  - **Found and fixed while testing:** if a member rendered only some ads, the rest were still queued and would have rendered without being charged; and on Windows the app's `nice` wrapper mangled ffmpeg filter quoting, which broke b-roll renders (Render runs Linux and wasn't affected).
- **H, live E2E H1–H16:** blocked. It needs account creation and test purchases on production; that needs a staging copy or your go-ahead.
- **Linux/Docker suite, Gitleaks, Playwright:** blocked on install approval. The Windows runs used per-file and subset batches (`OPEN_ERRORS.md` E-007, E-008).
- **L0 `SYSTEM_INVENTORY.md`, E4 provider review pack refresh, F open items:** not done in this pass.
- **Full one-process suite (Windows, on Phase 4 `b86a46dc`, 1 h 41 min):** 5,199 passed, 29 failed, 1 error, 25 skipped; it stopped at the 30-failure cap, so the rest of the suite did not run. Rerun file by file: 6 files passed on their own (tests interfering in one process). 9 fail only on Windows: POSIX file modes, symlinks need admin rights, SQLite file locks, `.sh` scripts, and `pdftoppm` not installed. One was real: since Phase 4 the signed-out landing page didn't link the app manifest. Fixed in `bc1b5141`. A full Linux run is still needed (blocked on install approval). Earlier: Verified instead: the C/D subset (640 passed; the one failure was a leak-regex false positive, now fixed), every new test file, and every test that crawls the whole source tree or all routes. Details and counts are in the commit messages.

See `OPEN_ERRORS.md` E-013 … E-020 and `PROGRESS_LAUNCH.md`.

## Stress test fix list (12 Nov 2026, against b86a46dc)

Code fixed in this push. "Live" means checked on mbangai.com after deploy; everything else is local tests only.

| Item | State | Evidence |
|---|---|---|
| A1 mail honesty | Fixed in code | With mail off, sign-up and reset now answer 503 "Email isn't set up on this server yet" and issue no token; the forms say so up front (`GET /api/signup/mail`). tests/test_signup_nocode.py. **Side effect: nobody can sign up on the live site until a mail provider is set.** |
| A1 3-member E2E (verify, email reset, recovery reset) | Not done | Needs a mail provider and TEST inboxes, and account creation on production, which my standing rules forbid. Needs a staging host or Ramsey's go-ahead. |
| A2 ledger init, embeddings, citations | Not done | Ledger init needs the Render shell. Embeddings RuntimeError not investigated yet. With AI off, builds now refuse (B1). |
| A3 sample workspace | Partly | The "Explore sample" tab only shows when a sample exists (`GET /api/auth/sample`). Provisioning needs the Render shell. Stripe TEST path not run (needs account + test cards on a test host). |
| A4 /readyz under load | Fixed | Unique probe file per call. tests/test_readyz_concurrency.py (200 probes on 20 threads; 40 requests at concurrency 10). |
| B1 no template fallback | Fixed | `copy_gate.require_ai`: VSL funnel, webinar (both builders) and assistant deliverables refuse with 503 `ai_writing_off` when AI is off or fails. No template copy. **On live today AI is off, so every build will show that error until the ledger and budget are set.** |
| B2 member's own business only | Fixed in code | One gate (operator_ai/copy_gate.py) for leftovers ("Fill this part in", "template copy"), filler ("people like you", "the result you want", "a predictable way to win clients", "your core offer", "your ideal client", bare "Free workshop", Ecom Academy), machine slots and income claims. QA hard-fails on any hit and on a missing business name. Public /s/ pages with leftovers are held ("This page isn't ready yet"); that covers the Apex page. Webinar asks now read the audience ("for busy dads over 35") instead of filling "people like you". |
| B3 ad creatives | Partly | Shared demo pack never shown to members or client workspaces. A generate with no brief builds from the member's own ad copy, or asks. agentpc base falls back to the data dir when /var/lib isn't writable (the /api/studio/ads, /api/agentpc/status and /api/agentpc/files 500s). Ads adapter is still "mock": a real path needs Meta keys and Junior's sign-off. |
| B4 tests | Done (offline) | tests/test_copy_gate.py: 3 TEST members (TEST Iron Dad Fitness, TEST Ledgerline Advisory, TEST Brushwork Studio) in 3 workspaces. Each names its own brand, offer and audience and none of the others'. Pages differ (similarity under 0.85). No gate hits on go-live pages. All 12 banned phrases rejected. QA fails on injected leftovers. AI off gives a 503 and no build. Template pages are held on the public route. These ran on the offline template path, not real AI output. |
| C1 member pages #/credits #/connectors #/creatives, OAuth | Not done | |
| C2 custom domain, domain alone | Fixed | One page: it uses that page. None: 400 "Build a page first". Several: 400 with the choices. |
| C3 login rate limit | Fixed | Behind Render the real client IP is used (last X-Forwarded-For hop). The per-IP limit is now 20, so the 21st wrong password gets 429. Test included. |
| C4 legal and cookies | Partly | /ai-disclaimer is in the sitemap. "Data deletion" and "AI disclaimer" are in the landing footer. UK cookie notice added (essential cookie only, so information, not consent). Legal placeholders untouched; the readiness check still fails until they are set. |
| C5 docs gate | Fixed | /docs, /redoc and /openapi.json are 404 on the public host. demo_login and OPERATOR_ENV not touched. |
| C6 smaller fixes | Mostly | CSP font-src 'self' on /s/ pages. HSTS on every answer. Branded HTML 404, plus /login and /signup redirect to the sign-in and sign-up forms. Signed-out /api/me is now just `{"user": null, "features": []}`. Members can take a page offline and back ("Take offline" on the site card; `/sites/{slug}/unpublish` and `/republish`). /ready "tenants: 0" is accurate: no member workspaces are registered yet. Not done: the Ads ops layout and the mic shown when voice is off. |
| D live re-test as TEST members | Not done | Blocked on account creation, mail and AI, as above. |

Test artefacts from the stress test (webinar ce38a37eb58c1f, VSL e67e00667ee5, the "TEST only, 12 Nov" chat, job hf1794448259012501, the waitlist row, the test-*-20261112@example.invalid sign-ups) are **not deleted yet**. The owner can now take the two pages offline from their site cards. The rest needs an owner session on live.
