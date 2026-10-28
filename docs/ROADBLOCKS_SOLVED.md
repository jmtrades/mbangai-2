# Why in-house AI coach builds stall, and how this one got past each wall

One screen. Every number below was measured on this build (27-28 Oct 2026, UK). Demo data is labelled DEMO.

| Wall an in-house build hits | What happens when it is skipped | What we built | Evidence (real) |
|---|---|---|---|
| 1. Made-up answers | Bot answers confidently from nowhere; one bad answer kills trust | Answers only from the course material; every claim must carry a citation that is checked against the retrieved passage; uncited answers are downgraded; "not covered" instead of guessing | Coach tests (`test_parity_*`), voice "not covered" label; off-topic ("capital of France") returns not covered |
| 2. Retrieval at real scale | Works on 20 docs, falls apart on thousands; first search takes ages | Hybrid keyword + embedding index, lazy policy filter, warm start | 4,187 docs / 86,104 passages; cold search 23 s -> 0.3 s; answer-path eval: right doc in top 5 = 0.857, right passage 0.802, 190 ms/query (n=91) |
| 3. Safety and approvals | Bot messages leads or members directly; one wrong send is public | Every outward message (SMS, Telegram, Slack, WhatsApp, email, CRM write, booking) becomes a draft in an approval queue; live senders behind switches that default OFF | `test_switches_default_off`, `test_twilio_live_sms_send_blocked_when_switch_off`, `test_widget_is_setter_only_and_approval_first`, GHL writes only via approval |
| 4. Multi-tenant and roles | Course content leaks to the wrong client or student | Tenant-scoped DB, owner/coach/student roles; course knowledge stays owner-tenant; workspace runs/files private per user | `test_workspace_other_users_cannot_read_runs_or_files`, `test_student_cannot_use_setter_mode` |
| 5. Cost control | Token bill grows with no ceiling | Hard AI budget setting; budget 0 = no AI calls (saved answers or rules-only); DEMO pass capped at 150 calls/day with a deadline and an off switch; public lead-magnet never spends | Demo proxy test; tests never spend (`PYTEST_CURRENT_TEST` gate) |
| 6. Channels | Each channel is a separate half-finished integration | One inbox: Telegram, SMS, Slack, WhatsApp, web widget, email, phone; signed webhooks; same cited brain on every channel | Simulators for each; French Telegram question -> cited French answer queued for approval in 3.4 s |
| 7. Voice latency and consent | Voice bots lag or clone voices without permission | Browser speech in/out, neutral stock voice; cloning only from the owner's own sample with an explicit consent box; phone behind a switch, OFF | Voice brain p50 18 ms / p95 876 ms (rules path); AI turns over HTTP 1.0-2.4 s typical, 5.6 s for a Spanish turn; `test_voice_clone_needs_owner_own_voice_and_exact_consent` |

Load: search held 105 requests/s, p95 271 ms (`docs/load_test_latest.json`).

## Honest caveats (do not overclaim)
- Retrieval gold set has stale ids for part of it: raw keyword hit@5 0.571 / hybrid 0.516 on that set. Quote the 0.857 answer-path figure, not older 0.95+ numbers.
- Text coach answers in the DEMO take 6-12 s (full cited pipeline on a real model).
- Live provider keys (phone, voice clone, messaging) are not connected; everything outward is mock or draft until switched on and approved.

## Not solved yet
- Public hosting with real users.
- Native mobile app (we ship an installable web app).
- Mini lead-magnet abuse: per-visitor cap, per-minute rate and a per-network daily cap (hashed IP); no email code or VPN block yet.
