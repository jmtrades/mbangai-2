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
| 22 | Speed | 8 → 8.5 | n/a | Time to first token about 0.05s, API endpoints under 100ms (/api/live/summary up to 561ms). Long builds take 25–45s, with streamed steps. |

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
