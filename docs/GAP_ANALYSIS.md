# Gap analysis: launch 2 Nov 2026 (written 1 Nov, GMT)

Legend: **Complete** = built, tested, and verified live via :8860 with a fresh member · **Half-built** = works in-app/practice, the
real-world leg needs an account or decision · **Missing**. Evidence paths are relative to `/workspace/launch-e2e/` unless noted.
Nothing below was bought, sent or posted.

## Component status

| # | Component | Status | Evidence | Gap / fix |
|---|---|---|---|---|
| 1 | Custom agents (assistants) | Complete | live run `final/final_final_member.json` step `custom_agent` | None for launch |
| 2 | Funnels (build, edit, live page) | Complete | steps `funnel`, `live_funnel`; tests/test_funnel_live.py | Own domains need the member's DNS (by design) |
| 3 | Ads research (Ad Library, analysis) | Complete | steps `ad_analysis`, `research`; browser pool fix 4d5f2b0 | Search burst may throttle DDG → paid search API is optional (LAUNCH_BLOCKERS §5) |
| 4 | Coaching with citations | Complete | step `coach`; tests/test_content_policy.py (23), docs/CITATIONS.md | None |
| 5 | Review ads / funnels / VSLs / Looms | Complete | steps `review_ad`, `review_funnel`, `review_vsl`, `review_loom` | None |
| 6 | Qualify + book leads | Complete in-app; Half-built real calendar | steps `qualify_leads`, `book_call`; calendar invites only after owner approval (chain.execute_booking) | Real invites need the member's Google Calendar/Calendly connect |
| 7 | Onboarding | Complete | steps `signup`, `quickwin_*`, `profile_saved` | None |
| 8 | Accountability + follow-ups | Complete (drafts + reminders); sends are approval-only | step `accountability`; command centre follow-ups section | Real delivery needs the member's email/SMS connection |
| 9 | Fulfilment | Complete | step `fulfilment`; deliverables 1-42 kept | None |
| 10 | Reporting (+ export) | Complete | step `reporting`; `/api/owner/command/export.csv` | Google Sheets push needs the owner's Google connect |
| 11 | Owner command centre | Complete (promoted 12:00, 344271a) | owner_command.py; tests/test_owner_command.py (owner-only 403s); screenshots `final_owner_command_centre_*.png` | None |
| 12 | Per-action automation settings | Complete | automation.py; live step `automation` (5 locked PUTs → 403, ask-first pause works) | None |
| 13 | Meta ads (owner act_2947906705578457 only) | Half-built by rule | every launch/scale/**pause** waits for approval (0a17dd3); auto-optimise cap LOCKED | Real use needs the FB Page (hooplyfe_rams) linked; owner approves each card |
| 14 | Google / TikTok ads, GHL, email/SMS send, Stripe | Half-built (practice mode) | tests/test_exec_*.py; tests/test_outgoing_paths.py | Each needs the member's own account; Stripe needs the owner's live key for real top-ups |
| 15 | Video ads (Higgsfield) | Half-built | step `video_ads` (in-house render path) | Higgsfield credits (purchase, not done) |
| 16 | Public URL capacity | Half-built | LAUNCH_BLOCKERS §1 | ngrok Pay-as-you-go (~$30-42/mo) or Tailscale Funnel (free); owner decision |
| 17 | Backups | Was half-built → **built**: scheduled every 2h + verify | scripts/backup.sh, scripts/backup_verify.sh (a60da0a), cron line | **Offsite copy missing** (needs an S3/B2/Drive account) |
| 18 | Legal footer | Missing values | LAUNCH_BLOCKERS §3 | Set LEGAL_ENTITY/ADDRESS/COUNTRY/COMPANY_NO (owner info) |
| 19 | MBang voice | Missing by rule | LAUNCH_BLOCKERS §4 | Needs MBang's written consent; not to be built without it |

## Approval guarantee (outgoing / money)
Audited every outgoing path (channels_ext.deliver, twilio SMS, calendar invites, all executor senders, timed email/social ticks,
Meta actions). All sends, posts, bookings, ad-account changes (launch, budget, **pause**) and money ops wait for the owner's tap;
standing permission is hard-off; Meta auto-optimise is locked. `tests/test_outgoing_paths.py` fails if a new ungated op appears,
if any gated op runs before approval, or if a direct sender gains a new call site (mutation-checked: un-gating Google pause fails 2 tests).

## Built in this pass (no accounts needed)
- 0a17dd3: approval gate on ad pauses (Google/TikTok/Meta) and GHL tags (they can fire CRM automations); Meta auto-cap locked; regression test.
- 795eb62: credits atomic debit + idempotent top-ups (multi-process test).
- 4d5f2b0/4db4e7c: browser pool of 3 with hard-kill watchdog + plain-fetch fallback (the SPOF found on live).
- a60da0a: backup verification; 2-hourly scheduled backups (cron).
