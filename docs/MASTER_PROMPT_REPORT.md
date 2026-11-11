# MBang AI: master prompt completion report

Date/time (UK): 10 Nov 2026, evening. Branch: `windows-local-setup` (Render auto-deploys it; no master, no merge, by Junior's chat rule).
Deployed SHA: `dc66a331` confirmed by `/health` (`sha_source: RENDER_GIT_COMMIT`); later pushes `cc0a4ebf` deploy the same way.
Linux test suite: not run here (no local Linux/Docker by rule). Windows, one file at a time: every file touched passes; see `OPEN_ERRORS.md`.

## 1. Deploy and plumbing (P1)
- `/health` reports the real deployed commit: done (4d93c1da). Persistence marker on `/data`: survives deploys (20 deploys, 30 boots seen).
- Tunnel/ngrok fallbacks removed (d0f83c55). Channels say "not connected" instead of mock success (69b4fb76).
- Junior in Render: `OPERATOR_PUBLIC_URL`, `OPERATOR_ALLOWED_HOSTS`, `OPERATOR_TRUST_PROXY=1`; delete the stale `OPERATOR_BUILD_SHA`.
- AI budget: `/ready` shows `llm: disabled` live. The AI ledger needs Junior's activation record (`OPERATOR_AI_LEDGER_ACTIVATION`) and budget: a spend decision, not done by Claude.

## 2. Connectors (P2-P4)
- Env alias audit + names-only self-check in the owner System panel (dfb6204b). 12 connectors added (Discord, Pinterest, LinkedIn, PayPal,
  Square, Whop, QuickBooks, Xero, Canva, Vimeo, TikTok Content, Figma). Commas blocked: no public API docs.
- `docs/CONNECTOR_STATUS.md`, `docs/REDIRECT_URIS.md`, `docs/CONSENT_LINKS.md`. None green until Junior connects real accounts.

## 3. Provider reviews (P5)
- `docs/PROVIDER_REVIEW_PACK.md`. Public pages live: /privacy, /terms, /data-deletion, /support (added in P8) all 200.
- Legal pages show "Draft, not yet published" until Junior sets `OPERATOR_LEGAL_ENTITY`, `OPERATOR_LEGAL_ADDRESS`, `OPERATOR_SUPPORT_EMAIL`.

## 4. Funnel engine (P6)
- `operator_ai/funnel_engine/` (research, teardown, blueprint, generation, gate, capture), wired behind `OPERATOR_FUNNEL_ENGINE=1` (default off).
- Open: live vision scores, blind panel, 5-niche eval (needs `OPERATOR_META_AD_LIBRARY_TOKEN`), VSL/opt-in routing. Ad Library web scrape OFF.

## 5. Higgsfield (P7)
- `operator_ai/higgsfield.py` (estimate, approval card, caps, webhook, degraded mode). Live estimate not run (keys only in Render).
- Webhook URL: `https://mbangai.com/api/higgsfield/webhook` (doc typo fixed in P8). AI test spend by Claude: $0.

## 6. Whole-system pass (P8)
- Fixed: flows date bomb, UI emoji, 29 unreviewed read ops, capture SSRF guard, Higgsfield cross-tenant approval, /support 404, /favicon.ico 404.
- Git-history secret scan: 15 flagged lines, all fakes/URLs; nothing to rotate. Dependency audit not run (needs pip-audit install: ask first).
- Not run from here: role x viewport crawl, load test, error tracker and alerts (needs a staging copy / Linux host).

## 7. Open items
- `OPEN_ERRORS.md`: E-007 (single-process test pollution, Claude) open; E-008/E-009 blocked on a Linux/staging go-ahead.

## 8. Production flip
- `docs/PRODUCTION_FLIP_CHECKLIST.md` ready. Flipped: NO. No production flag changed (env diff: only new default-off names added).
