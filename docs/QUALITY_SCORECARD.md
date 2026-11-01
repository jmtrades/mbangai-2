# Quality scorecard: 10/10 + agentic pass (1 Nov 2026)

Scores are honest 1-10 against best-in-class: Viktor (agentic office), Jeremy AI (coach), and top SaaS (Linear/Notion-level polish).
**Quality** = how good the output and screen are. **Agentic** = can a user get the outcome from ONE plain-English chat request? The agent plans, uses tools, chains steps, recovers from errors and finishes, and the user only approves sends and spend.
Before = first measurement of this pass (03:30 GMT). After = live master after the last promote, measured on :8860 (never ngrok).

Evidence (all on the box):
- Agentic per area: `/workspace/launch-e2e/ten/agentic_{member,owner}_before.json`, `agentic_member_after.json`, `agentic_member_after2.json`
- Coach, 20 real member questions: `/workspace/launch-e2e/ten/coach20_{member,owner}_*.json`
- Speed: `/workspace/launch-e2e/ten/speed_*_before.json`
- Final E2E: `/workspace/launch-e2e/ten/ten_e2e_{member,owner}.json` and screenshots `agent11/ten_*.png`

| # | Area | Quality before→after | Agentic before→after | Why it isn't 10 yet |
|---|------|---------------------|----------------------|----------------------|
| 1 | Signup / onboarding (first 5 min) | 6 → 9 | 6 → 9.5 | The first-win form saves the profile and writes 3 hooks, a post and a DM opener: 16.7s from signup, 6.6s to generate. To reach 10 it would import the member's existing website/Instagram at signup and publish a page in the same step. |
| 2 | Home / Today | 8 → 8.5 | 8 → 9 | The day plan ranks in-app items only. Members have no calendar or inbox connected, so the plan can't see their real day (needs their own connections). |
| 3 | Coach chat | 7.5 → 8.5 | 8 → 9.5 | Member coach20: accuracy 8.05→7.85, usefulness 7.65→8.35, tone 8.1→8.35, routing 17→19/20 (the 20th was then fixed live), 0 leaks. Answers are AI-disclosed. Member workspaces have no programme material by design (course KB is owner-only), so answers are labelled general guidance. The judge flags rule-of-thumb stats stated as fact. Median 6.2s. |
| 4 | Funnel builder output | 7.5 → 8 | 8 → 9.5 | One request builds and publishes (16–38s). The page is clean and mobile-safe, with a clear CTA and steps (`ten_member_live_funnel.png`). It isn't top direct-response: there's no proof or testimonial block (we never fabricate, so the member must supply real ones), and the long-form sales copy is short. The public link uses the app's configured base URL. |
| 5 | Ads, static (no photo) | 6.5 → 8.5 | 9 → 9 | Four in-house layouts with real type (`ten_ads_nophoto_DEMO.png`). Fixed: the "the programme" placeholder, clipped step text, and a misleading "Higgsfield couldn't render it" label. Real photos or Higgsfield renders still beat typographic layouts. |
| 6 | Video ads | 7.5 → 8 | 9 → 9 | 3 scripts and hooks plus a render in about 40s. Neutral voice only (no voice cloning without consent, by rule). |
| 7 | Ad analysis | 7 → 7 | 8 → 8.5 | **Blocked:** no live campaigns on Junior's act_2947906705578457 and no member Meta connections, so it can honestly only say "nothing is running". It will score once real spend exists. |
| 8 | Research | 8.5 → 8.5 | 9 → 9 | Cited web research in about 40s, streamed step by step. Slow compared with a 10. |
| 9 | Prospects | 8 → 8.5 | 9 → 9 | Finds and ranks 5 real public prospects. Drafts go to Approvals and nothing is sent. No enrichment of emails by design. |
| 10 | Hiring | 8 → 8.5 | 9 → 9 | Writes a JD plus a scorecard table. No posting to job boards (that would be an external send). |
| 11 | Goals / swarms | 8 → 8.5 | 9 → 9.5 | One request makes a 9-step, 8-agent plan. Live progress only updates while the app is open. |
| 12 | Client memory | 6 → 9 | 7 → 9 | Fixed the add-with-note crash (KeyError 'history', regression test). Add, note, recall and forget all work from chat. |
| 13 | Credits / usage | 7 → 9 | 3 → 9 | Before, chat said "I can't see your balance". Now it gives the balance and 30-day spend from chat. |
| 14 | Approvals | 8 → 9 | 3 → 9 | Before, chat gave generic Q&A. Now it lists what's waiting, with links. |
| 15 | Pipeline / finance | 7 → 8 | 4 → 9 | Honest empty state, and deals can be added from chat. **Blocked for 9+ quality:** Stripe isn't connected, so there's no real revenue (Junior must connect it). |
| 16 | Mini-tools | 8 → 9 | 8 → 9.5 | The calculator is built from chat. NEW: optional logins switched on from chat (`ten_member_live_mini_app_login.png`). |
| 17 | Board pack / investor update | 4 → 8.5 | 5 → 9 | NEW: dedicated template tool (headline, numbers, wins, risks, asks). Numbers are only as good as the connected data (see 15). |
| 18 | Team directory | 3 → 8.5 | 3 → 9 | NEW: roles, ownership and time off, available from chat and as a screen. Members add people by hand; there's no HRIS sync. |
| 19 | Schedules / recurring reports | 8.5 → 9 | 9 → 9.5 | "Every Monday 8am…" is created in one request. |
| 20 | Mobile (390px) | 7 → 9 | n/a | 19 app screens, the live funnel and the mini-app login show no horizontal overflow (`ten_*_mobile_*.png`). Dense tables still scroll sideways inside their own container. |
| 21 | Error / empty states | 7 → 8.5 | 7 → 9 | Honest empty states for pipeline, ads, approvals and team. Fixed: fast navigation could show a raw "Too many requests". Assets no longer count toward the per-IP budget, reads retry quietly with backoff, and a friendly "busy" message is the last resort. A failed step says what didn't finish and that nothing was sent, then reruns only that part. No fault-injection suite yet. |
| 22 | Speed | 8 → 8.5 | n/a | Time to first token about 0.05s, API endpoints under 100ms (/api/live/summary up to 561ms). Long builds take 25–45s, with streamed steps. Scale pass (staging, 5,128 workspaces): 150 members chatting at once now get a first reply in 4.4s p50 with 0 errors (was 63s, 17 failed). 300 at once all finish with 0 errors but queue ~2.5 min; that's the one-process ceiling (see `docs/SCALE_REPORT.md`). |

## Still below 9, and exactly why
- **Ad analysis (7):** needs real running campaigns on Junior's own Meta account. No code fix can create data honestly.
- **Pipeline / finance (8):** needs Stripe (or a CRM) connected by Junior to show real revenue.
- **Funnel (8):** needs real proof (testimonials, results) from the member; we won't fabricate it. A longer-form sales page variant is the next code improvement.
- **Video ads / research / speed (8–8.5):** render and research latency of 25–45s is bound by external model and render time.
- **Home/Today, prospects, hiring, goals (8.5):** good, but a 10 needs the member's own calendar/inbox/CRM connections.

## Final E2E (after the last promote, 38cfae5, on :8860)
- **Fresh member** (`ten_e2e_member.json`, DEMO tenant `demo-ten-qa-coaching-f46b`):
  - UI signup, then QuickWin first win (16.7s from signup).
  - **One chat request per area, all 18 finished with real tools and no blocked steps:** today, coach, funnel (live page 200), static ads, video ads, ad analysis, research, prospects, hiring, goals, client memory, credits, approvals, pipeline, mini-tool, board pack, team, schedule. Mini-app sign-in was also switched on from chat and its login page renders.
  - All 19 screens are clean on desktop and at 390px (no error text, no horizontal overflow).
  - 0 leaks. The only console messages are the intentional sandbox on display-only page thumbnails.
- **Owner** (`ten_e2e_owner.json`):
  - 9 read-only chat requests passed: today, coach, coach with citations ([S1]/[S2] plus a "Grounded in 3 sources" panel), ad analysis, credits, approvals, pipeline, team, research.
  - 24 screens are clean on desktop and at 390px. 0 issues, 0 console errors.
- Screenshots: `/workspace/strategy/MBANG_PITCH/redesign/progress/agent11/ten_{member,owner}_*.png`

## Launch-readiness pass for 100+ members (1 Nov 2026, branch launch-v1)
Scores in the table above are unchanged except where noted here: this pass was about running 100+ members at once safely, not new features.

**Fixes in this pass**
- Ads (5) and video ads (6): rendered ad copy now drops weight-loss, body-change, before/after and "fix it in N days" wording (Meta personal-health policy), and falls back to neutral copy instead of shipping it. Motion-ad lines now come from the member's own hook, split at natural pauses into short beats, instead of the generic "Still posting and hoping" lines. No more lines cut mid-word or wrapped in stray quotes, and the copy uses the member's niche, not a raw "avatar" field. Quality is still 8.5 / 8. A real photo or brand kit from the member is what lifts it further.
- Coach (3): answers stay tidy markdown after the claim filters run (no orphan bullets or empty bold).
- Credits / top-up (13): "buy more credits" now gives the real balance and the three packs (1,000 for £15, 5,000 for £65, 20,000 for £240). While Stripe is in setup mode it says payments open soon, not a raw error.
- Cost control: LLM calls are capped at 32 in flight and 3 per workspace, renders at 2, with per-plan credit budgets (starter 5,000 / growth 20,000 / scale 60,000). A member at zero credits is stopped with a friendly message.
- Shared venue wifi: the per-IP proxy limit is now 900 requests a minute, buyer actions 200 an hour and login failures 40 per IP per 15 min (still 8 per username, still 6 for the owner name from any IP). registry.db uses WAL and busy_timeout. Backups now include member files and exclude secrets.
- ngrok budget: the notification bell polls every 60s, and only while the tab is visible (it used to poll constantly).
- Two stale tests were updated to the current behaviour: the `site_page` signature and the 40-per-IP login limit.

**Staging evidence** (worktree `/workspace/operator-ai-launch`, :8873, data `/workspace/stage-data`)
- Targeted member E2E, `/workspace/launch-e2e/final/final_stage2_member.json` and `stage3_member.log`:
  - signup, then QuickWin (27.7s)
  - static ads: 4 creative cards (30.5s)
  - video ads: 4 cards (37.9–43.4s)
  - hooks (20.6–22.8s)
  - top-up shows the real balance and packs (5.1s)
  - all screens clean on desktop and 390px, 0 issues, 0 console errors
- Load test, `/workspace/launch-e2e/final/load_stage.log`:
  - **120 signups at once:** 120/120 returned 200, with p50 30.4s and p95 31.5s.
    - Tenant creation is serialised, about 0.26s each.
    - That is fine for real arrivals spread over minutes, but a room all hitting "join" in the same second waits up to about 30s.
  - **60s of browsing:**
    - 2,621 requests, all returned 200, with 0 server errors.
    - p50 25ms, p95 3.0s, max 4.4s, about 41 req/s, load average 2.7.
  - **15 concurrent coach chats:**
    - all 15 replies were persisted.
    - first event p50 4.5s, done p50 8.1s.
    - The script counted 3 as empty because of a stream-timing race in the harness, not the app.
- **Unit tests (per-file run):** all suites pass except two environment-only cases. They fail in the worktree but pass on master:
  - `test_content_policy` needs `data/kb/kajabi`.
  - `test_deploy_bundle` needs `.venv` in the repo root. With the venv linked in, all 5 pass.
- **Secret scan of logs:** 0 matches.

**Known, not fixed (honest)**
- Signup is serialised (see above). Splitting the lock is possible but risky the day before launch.
- Backups live on the same disk as the app. `deploy/offsite_backup.sh` exists but needs a destination from Junior.
- Stray `web/dist.bak-prelaunch-0432/0454` folders remain, and so does a stale `health_until_0930.sh` cron entry. Both are harmless, and were left for Junior to remove.
- On ngrok free, about 100 members can use up the 20k requests a month cap. See `docs/LAUNCH_BLOCKERS.md` §1 for the recommendation.

## Scale pass (1 Nov 2026, 14:21 UK; live at 1fdf9c3, tag pre-promote-1420)
Full numbers, bottlenecks and costed roadmap: `docs/SCALE_REPORT.md`. Chart: `agent11/final_scale_ramp.png`.
- **Agents under load (staging, stub AI):** at 50 members at once, first reply p50 went 12.4s → 0.86s; at 150, 63.3s → 4.4s with 150/150 finished (was 133/150). At 300, 300/300 finish with 0 errors but queue ~2.5 min. At 500 most chats don't finish within 40s. **Honest score for "thousands of members at once": 5/10.** It's built for one box and one process. **For the 100+ member launch: 8.5/10.**
- **Owner dashboard at 5k workspaces:** warm p50 78 ms with exact counts (9/10). Cold for the first minute after a restart: 330–800 ms.
- **Credits under concurrency:** atomic, never negative, no double charges across processes (9.5/10, test-proven).
- **Approval gate:** every outward and spend path is gated and test-enforced, mutation-checked (10/10 for the rule "nothing sends without the owner").
- **Single points of failure still open:** one box, SQLite, free ngrok, one uvicorn worker, in-process queues, provider rate limits, and backups on the same disk. None is fixable without infrastructure spend or a migration, and there are no migrations during launch week.
- Tests run for this promote, one file group at a time (the full 121-file suite was not rerun in one go, to protect live memory): db_conn_cache+pathlock 6, schema_stamp 1, credits 7, credits_concurrency 1, viktor_credits 1, creative_jobs_view 1, public_proxy 7, outgoing_paths 7, automation 3, agent 24, agent_exec 5, crm_read 2, tenancy 8. **73/73 passed.** Some files abort *after* passing, when daemon job threads hit a deleted temp DB at interpreter exit. That's pre-existing teardown noise, not a failure.
