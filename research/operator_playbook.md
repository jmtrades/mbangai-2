# Operator playbook: where the Sales Agent's lines come from

INTERNAL. Each row of `operator_ai/agents/sales.py: PLAYBOOK` maps a lead's stated bottleneck to a channel, a starting point and two lines (diagnosis, mechanism). This file traces every row to the course (SOP files in `/workspace/sops`, read-only) and to outside evidence (`research/external_best_practice.md`, `[X#]`).
Rules that apply to every row: line 1 is "Let me make [Brand] $50k-$100k a month through ads/webinars, starting with ...". The range is fixed (Junior, 18 Oct; not computed per lead) and is the only $. Qualified (hot/warm) leads get it; cold leads get the no-figure line "Let me help [Brand] grow through ads/webinars, starting with ..." and no $ at all. No questions, pleasantries, prices, fees or past results. When the AI is available, it may replace the mechanism line with one drawn from retrieved course passages; code keeps it only if it is 6-20 words, a statement, $-free and guardrail-clean (`shape_reply`).

| Bottleneck keyword | Channel | Starting with | Diagnosis line, in short | Course basis | Outside evidence |
|---|---|---|---|---|---|
| no-show / show | webinars | the booked calls that never show up | trust gap before the call, not a lead problem | `show_rate_sales_guide.txt` (acceptable no-show rate, urgency before the call), `confirmation_page.txt` (videos on the booking confirmation page) | Reminders lift attendance: X10, X11, X13 (healthcare, directional) |
| attendance | webinars | the registrants who never turn up live | the first 24 hours after sign-up, not the ads | `mastering_webinars.txt` (registration page opt-in, cadence, slide structure), `confirmation_page.txt` | Show-up benchmarks ~40-60%: X5, X6, X7, X14 |
| close | webinars | the sales calls you're already taking but not closing | the call is doing the selling the webinar should have done | `mastering_webinars.txt`, `messaging_mastery.txt`, `show_rate_sales_guide.txt` (closing call, fat-cat closers) | Talk-to-listen on won calls: X18 |
| cold | ads | the leads that go cold after they fill in the form | they go cold in the first five minutes, not five days | `if_this_then_that.txt` (form-only inbound leads), `hammer_them.txt` (15-20 impressions per lead in the retargeting window) | Speed to lead: X8, X9, X12 |
| stopped working | ads | the campaigns that stalled after the update | broad targeting + strong creative beats tight audiences post-update | `ad_diversification.txt` (Andromeda: 15-20 fresh, diverse videos a week or 50+ creatives), `if_this_then_that.txt` (what to do when ads stop working) | X1-X4, X15, X16 |
| not enough booked / booked calls from ads | ads | the ad traffic that isn't turning into booked calls | the page asks for the call too early | `if_this_then_that.txt` (application-form questions), `venus_fly_trap.txt` (warm-up video sequence before direct response) | X16 (multiple creatives), X12 |
| unqualified | ads | the unqualified leads clogging your calendar | the ad and the form aren't doing the filtering | `if_this_then_that.txt` (which form questions to ask and avoid), `direct_response_ad_creation.txt` (in-market vs needs-convinced messaging) | n/a (course-led) |
| find clients | ads | one clear offer that books qualified calls | an offer problem dressed up as a traffic problem | `usp_creation.txt` (USP formula, unique mechanism), `cold_video_pitch.txt` | n/a (course-led) |
| anything else / blank | ads | the leads already sitting in your pipeline | quickest win is in leads you already have | `emergency_revenue.txt` (old open leads, feedback emails), `email_matrix.txt` (segmentation) | X17 (segmentation), X12 |

## Follow-ups (value only, deterministic)
Day 4: a map of where that bottleneck usually breaks ("Reply 'map'"). Day 11: the model on their own numbers, kept conservative ("Reply 'model'"). Day 18: last note plus a two-minute walkthrough on demo data ("Reply 'clip'"). Each offer is real: the map is the playbook row, the model is the internal target maths, the clip is the Loom on DEMO data. Basis: house-style rule 9 (`haynes_pitch_style.md` §7), course value-driven follow-up guidance (`show_rate_sales_guide.txt`, gold question "value-driven follow up").

## What the agent must never do (enforced in code + tests)
- Use any dollar amount other than the fixed range (including the old per-lead '~$X a month' form), the range twice, or definitive wording ('will add', 'adds') (`guardrails.money_flags`, `opener_flags`).
- Ask a question or open with a pleasantry in line 1 (`opener_flags`, `PLEASANTRY`).
- Claim a past result ("last month we booked 47 calls"); Reviewer fixes are replaced with "[insert a real, verifiable result]" (`strip_invented_results`).
- Send anything: every draft is queued; approval only marks it approved for the owner to send manually.

## Burst evidence (17 Oct 2026, 15:0x UK time, burst_26f1f1, 500 DEMO leads, AI on; recorded under the earlier per-lead figure rule, superseded 18 Oct)
476/500 replies had the exact line 1 format; 24 were small leads (< $40k/month stated revenue) held with the "[TARGET: no figure ...]" placeholder by design; 0 replies contained a question; all 476 had the five-line shape; 469/500 drafts used the AI, and 389 kept an AI-written, course-grounded mechanism line.
