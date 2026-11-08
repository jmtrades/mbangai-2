# One member journey, walked end to end (2026-11-09)

Goal in the member's words: "Get me 12 booked discovery calls a month for my physio clinic by 31 March."

**This is not live-account proof.** Two separate layers were run, and neither touched a real account, a real recipient or a paid service.

| Layer | What ran | What it proves |
|---|---|---|
| Actual UI | A browser through the real public door (`public_proxy`) to the real app on localhost, temp data dir, AI off, no secrets file, nothing connected | The screens, routes and orchestration work with a real session and report missing connections honestly |
| Controlled | `tests/test_member_journey_controlled.py`: real goal engine and real adapter code, fake Google and GoHighLevel at the network boundary | The orchestration reaches the adapters, writes once after the owner's card, doesn't replay, and rejected cards write nothing |

## What happened at each step

| Step | Actual UI result | Evidence level |
|---|---|---|
| Public signup with no invite | Worked after a fix | Controlled locally; real mail not sent (dev transport) |
| Email link, password, recovery code | Worked | Controlled locally |
| Chat request becomes a goal | Worked after a fix; goal card rendered | Controlled locally |
| Open the goal, answer the question | Worked after a fix | Controlled locally |
| Plan proposed, owner approves | Worked; with no calendar it chose an owner call-back rather than inventing times | Controlled locally |
| Safe steps run: inspect, questions, field mapping, disabled flow, dry run | Passed their checks | Controlled locally |
| Calendar times | Blocked: "no calendar is connected" | Correctly refused |
| CRM field creation | Fixed so it blocks with "no CRM connected", and no card is raised | Controlled test only since the fix; not re-walked in the browser |
| Flow stays disabled and appears in Automations | Confirmed on screen | Controlled locally |
| Real calendar read, real CRM write and read-back | Fake providers only | **Not live** |
| Booking, confirmation, reminders, attendance, a real lead | Not reached | **Not exercised** |

## Defects this journey found (all fixed, each with a regression test unless noted)

1. **Public signup was impossible.** The public door refused `/api/signup/start`, `/verify` and the password reset routes with 401.
2. **Any unfinished goal blanked the Goals screen.** The API returned `evaluation: {}` and the screen crashed.
3. **"Booked discovery calls" wasn't recognised,** so the engine asked which result the member wanted right after being told.
4. **The owner was asked to approve a CRM write that couldn't happen.** With no CRM connected, the card was raised, and approval led to "accepted, not yet visible".
5. **The approval screen misdescribed that card** as an ad-account change on a practice account. Fixed in `Queue.tsx` and the delivery message; no automated test covers the copy, and it wasn't re-viewed in the browser.
6. **Unclear labels:** a raw `NEEDS_INPUT` status on the goal card, and questions shown without their options. Fixed; no automated test.

## Noted, not fixed
- After approval, a waiting step re-checks after up to 60 seconds, so it reads "Waiting for approval" for about a minute.
- Progress says steps 8 and 9 wait "in the approval queue" while the action is actually in Flows.
- Addresses starting `demo.` are silently refused at signup, which could confuse a real person with such an address.
- With the dev mail transport, the link isn't shown on the public door's page, so the test link came from the local outbox.
- The flow's name shows the internal goal id.

## What separates this from a live journey

| Missing | Kind | Owner |
|---|---|---|
| Real mail for signup: the provider adapter raises NotConfigured | Missing implementation plus credentials | Claude Code, then Builder |
| Google Calendar: OAuth client, refresh token, `live_calendar_enabled` | Credentials and approval; the adapter exists | Junior, Builder |
| GoHighLevel: token, location id, `live_ghl_enabled` | Credentials and approval; the adapter exists | Junior, Builder |
| HubSpot as a CRM | Read-only export built and tested against a fake; CRM writes still a mock | Claude Code for writes; real-account check needs authorisation |
| A real consented lead, booking webhook, reminders, attendance | Approval, and untested beyond fixtures | Junior, Builder |
| AI-written answers | Ledger HELD; no paid calls authorised | Builder, Junior |
| Hosting on a public domain | Approval and infrastructure | Builder, Junior |
