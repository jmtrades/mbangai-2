# Demo → real (W7, branch `w7-realify`, 31 Oct 2026)

Rule now in code: on a real database (`live_ops.real()`) or any non-legacy tenant (`live_ops.no_fakes()`), nothing fictional is
written or shown. Fixtures live only in `tests/` and the pitch demo DB (`DEMO_DB`). Where an outside connection is missing, the app
says so ("NOT RUNNING · connect it first") instead of simulating. Practice stays available only as an explicit, labelled opt-in.

Status key: **converted** · **blocked-on-credentials** · **blocked-on-approval** · **blocked-on-payment** ·
**must-stay-as-practice-until-user-connects**

| Item | Where | What real requires | Status |
|---|---|---|---|
| Sample workspace files (demo_faq, hype page, web page, leads CSV, onboarding) | `operator_ai/workspace.py` (`_hide_demo`, no seeding on real) | Nothing: real workspaces start empty and only show files the owner made | converted (722aee9) |
| Sample outreach prospects | `operator_ai/outreach_loop.py` | Nothing: real workspaces get an honest empty state; `start()` without a brand raises instead of inventing one | converted (722aee9) |
| Mock CRM (MockGHL) fake contacts/opportunities | `operator_ai/adapters/ghl.py`, `agent_ops.py` | On real it is now a labelled **local pipeline** (`local_*` ids, demo=0, demo rows filtered). A real HighLevel sync needs the HighLevel OAuth app (`OPERATOR_GHL_*`) + Junior's login | converted (local) / blocked-on-credentials (HighLevel sync) |
| Old demo rows already in live DBs (178 rows) | `scripts/purge_demo_rows.py` | Dry run by default; `--apply` backs up first. **Integration worker runs `--apply`** (W7 did not touch live data). 5 `demo=1` queue rows in operator.db (ids 7–10, 21) are listed but deliberately left (approval history) | converted (script) – apply pending |
| Executor areas (Google Ads, TikTok, Stripe, email, booking, Calendly, sheets, social, notify, publish, GHL) silently simulating when unconnected | `exec_hub.py`, `api_exec.py`, `agent_exec.py`, `web/src/components/ExecCards.tsx` | New **setup** mode: on real, an unconnected area runs nothing and records a failed action ("isn't connected yet, so nothing ran"). Practice only via the card toggle `POST /api/mbang/exec/areas/{aid}/practice` (owner-only, audited, labelled "PRACTICE") | converted (a7a1513) |
| Meta Graph v19.0/v20.0 hard-coded (both retired) | `connectors.py`, `connections.py`, `areas/social_meta.py`, `areas/notify.py`, `channels_ext.py` | `OPERATOR_META_GRAPH_VERSION`, default v26.0 | converted (ad72191) |
| Privacy / Terms / Data deletion (needed by Meta, Google, TikTok reviews) | `operator_ai/legal.py`: `/privacy`, `/terms`, `/data-deletion`, `POST /meta/data-deletion` (signed_request verified, real erase + `DEL-…` code), `/data-deletion/status`, `/api/legal/readiness` | Real pages now. DRAFT banner until Junior gives `OPERATOR_LEGAL_ENTITY`, `OPERATOR_LEGAL_ADDRESS`, `OPERATOR_SUPPORT_EMAIL`, `OPERATOR_PUBLIC_URL` (https) (+ optional company no.) | converted (a84efdd) – entity details blocked-on-credentials |
| Google Ads "developer token required" | `areas/google_ads.py`, `oauth_connect.py`, `docs/CONNECT_SETUP.md` | Google retired developer tokens on 9 Sep 2026; now optional, header only sent if set. Real access = Cloud project Explorer → Basic | converted (a6e72f8) |
| Google Ads real reads/writes | `areas/google_ads.py` | Google Cloud project with billing on, OAuth client (`OPERATOR_GOOGLE_CLIENT_ID/SECRET`), Explorer access (automatic), Basic after brand verification; Junior signs in | blocked-on-credentials → blocked-on-approval (Basic) |
| Meta ad-account analysis (fixture `meta_ads_demo.json`, practice Graph) | `connectors.py` (fixture only when not real), `meta_ads.py` / `meta_graph.py` practice account | For **Junior's own** ad account: a system-user token from his Business Manager (Limited access is enough, no review) + `OPERATOR_META_APP_ID/SECRET`, owner switch + allowlist. For other businesses' accounts: Business Verification + App Review (see `APP_REVIEW/META.md`) | must-stay-as-practice-until-user-connects (own account) / blocked-on-approval (client accounts) |
| Ads Ops "Thunder Dome" test budget (practice money) | `agents/ads_ops.py` | Live Meta connection; any spend still needs Junior's approval per action | must-stay-as-practice-until-user-connects |
| TikTok Ads | `areas/tiktok_ads.py`, `oauth_connect.py` | TikTok API for Business developer app approved (2–3 business days), `OPERATOR_TIKTOK_APP_ID/SECRET` | blocked-on-approval |
| Gmail send + reply detection | `areas/email_send.py` | `gmail.send` (sensitive) + `gmail.metadata` (restricted → CASA) verification; up to 100 test users meanwhile | blocked-on-approval |
| Calendar / Sheets | `areas/booking.py`, `areas/sheets.py` | Google OAuth client + Junior's consent (sensitive scope verification for others) | blocked-on-credentials |
| Stripe, Netlify, Calendly, HighLevel, Slack | `areas/*` | Each provider's OAuth app + Junior's login (see CONNECT_SETUP.md) | blocked-on-credentials |
| Higgsfield creatives (app falls back to in-house render) | `agent.py`, `creative_jobs` | Prepaid **Higgsfield API** balance at open.higgsfield.ai (separate from the website subscription). ~$2.10 per 5 s 4K video variant | blocked-on-payment |
| Pitch demo database, demo fixtures | `seed.py`, `pipeline.seed_scale`, `fixtures/` | Stay as-is: only ever written to `DEMO_DB`, used by the pitch demo and tests | must-stay-as-practice-until-user-connects (by design) |
