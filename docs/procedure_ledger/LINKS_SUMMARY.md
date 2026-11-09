# Procedure-to-code links

Model review of 969 procedures in 17 bounded batches: keyword candidates, then a read of the candidate code. Not a wholesale re-read of the teaching text, not legal review, and not proof that anything works in a real account.

| Disposition | Count | Meaning |
|---|---:|---|
| implemented | 60 | code and a test both exist and cover the procedure |
| partial | 515 | code covers part of it; the note says what's missing |
| gap | 41 | the product should do this and doesn't |
| human_only | 160 | a person's job; nothing to automate |
| policy_only | 59 | a rule or guidance, not a feature |
| rejected | 48 | unsafe or unlawful as taught; refused |
| not_applicable | 86 | not a procedure this product can act on |

Merge check: 0 link(s) to something that doesn't exist were removed (0 code, 0 test), and 0 row(s) were downgraded because of that or because no test exists.

## Refusal triage: 967 refused strings

| Class | Count |
|---|---:|
| not_a_tactic | 262 |
| lawful_keep | 198 |
| unlawful_or_regulated | 162 |
| deception | 147 |
| harassment_or_coercion | 144 |
| unsafe_finance | 39 |
| discrimination | 15 |

`links/refusal_guards.json` records, per class, which sample phrases the guardrails stop and which they don't. Those are self-written samples, so they show gaps but can't show coverage.

## Gaps (41)

- `C/38dh0v08n4.txt#p03`: No code re-segments a lead between warm, lukewarm and cold from changes in responsiveness.
- `C/38dh0v08n4.txt#p04`: No private Q&A invite or recurring call for unclosed warm leads found.
- `C/38dh0v08n4.txt#p05`: sales_cycle_days is a typed input. Nothing computes it from first-booked-call and payment dates.
- `C/3crgnbco77.txt#p01`: No minimum-ticket rule that declines deals below a floor, and no Trello or ClickUp task board.
- `C/3l3vz6szha.txt#p04`: No booking flow opens slots about three days out after pre-call communication.
- `C/3l3vz6szha.txt#p05`: No pre-frame message generator for each pre-selling video sent to a lead was verified.
- `C/40tunn7q56.txt#p06`: No code computes a financed monthly figure from principal and rate for a prospect quote.
- `C/6dq3y5u1oj.txt#p07`: No engage-or-cancel rule for unresponsive booked leads. Pressure wording needs review before building it.
- `C/8ovmnzgkhm.txt#p02`: No check of whether a seller is at scale before allowing automated pre-call follow-up.
- `C/8u9a7a9vkb.txt#p02`: No condensed pre-call sequence with video notes for calls one to three days out.
- `C/8ynlh2b7rv.txt#p03`: No check that judges a webinar deck by the creator's retention figures.
- `C/9sx5ncmpfy.txt#p03`: Nothing checks for or helps build five landing pages and five offers when scaling ads.
- `C/9sx5ncmpfy.txt#p06`: No wrapper message links a prospect pain to a client result around a reusable video.
- `C/9yrxycmzu5.txt#p03`: No tool identifies or names back-end delivery mechanisms.
- `C/as6456f843.txt#p04`: Nothing forecasts rev-share cash lag or factors it into pricing or client expectations.
- `C/c6ylwiroxn.txt#p09`: No setter flow collects webinar questions and blockers from prospects and sends matching assets.
- `C/cfceu5s2ie.txt#p03`: No cross-model pass that sends a draft between two AI models for improvement.
- `C/cfceu5s2ie.txt#p08`: No testimonial target or library flow found. Only permissioned, real proof may be used in copy.
- `C/cqjizpq7tm.txt#p03`: No code defines webinar retention from peak concurrent attendance as the source requires.
- `C/cqjizpq7tm.txt#p08`: No opt-in call task or script for webinar registrants found.
- `C/cqjizpq7tm.txt#p11`: No open-loop step or retention-based script check in webinar planning.
- `C/eazh0497l6.txt#p01`: No first-contact text template with rep first name and availability question, then immediate call.
- `C/gpibz1r8w2.txt#p02`: No reply-ready confirmation or check-your-spam-tab step for webinar deliverability found.
- `C/h3yyg3jm1u.txt#p06`: No diagnosis of replies that do not book, or tool to revise the bridge to booking.
- `C/hq1iux85k9.txt#p10`: No planned co-host re-pitch segment in the webinar run of show.
- `C/impbk3d8kd.txt#p06`: No project percentage waterfall per department and role.
- `C/iqh40dwkvy.txt#p04`: No 72-hour calendar embargo. Retargeting bookers exists only as a manifest with no production caller.
- `C/j2ksbuu0nw.txt#p08`: No check suggests a price review when close rate stays above about 30%.
- `C/jjyz4kofzx.txt#p03`: No attribution method for organic webinar content metrics; summary raises the question only.
- `C/vllamdis19.txt#p03`: No per-prospect setter-closer group chat or video intro path seen. 'Never a problem' claim rejected.
- `C/w36u8a19vo.txt#p03`: No processor viewer-access request path found by grep. Refusal-means-fraud framing rejected.
- `C/w36u8a19vo.txt#p07`: No VoIP call reporting found by grep; review covers transcripts only.
- `S/ai_prompting_ad_scripts.txt#p05`: No nostalgia ad structure exists; grep for the Remember-when hook finds nothing. Example claims must stay out.
- `S/email_matrix.txt#p10`: No dynamic-image overlay (grep empty). Any engagement-bait reply trick would need review before building.
- `S/emergency_revenue.txt#p06`: No presale flow with a delivery date, refund terms and paid-readback; only a ledger record was found.
- `S/forester.txt#p07`: No cold DR control stage or warm-versus-cold comparison was found in ad_strategies (grep empty outside the ledger).
- `S/if_this_then_that.txt#p15`: No time-on-page audiences exist; dwell is explicitly not a watch signal. watch_event has no production caller.
- `S/if_this_then_that.txt#p18`: No generator for 5-10 variations per placement was found; only general creative variants exist.
- `S/mastering_vsls.txt#p04`: No length rule by audience affluence was found. support.target_minutes and cold_pitch length are unrelated.
- `S/mastering_vsls.txt#p05`: No play-rate or VSL watch metric exists (grep for play rate is empty).
- `S/social_media_content.txt#p07`: No perpetual tweet-recycling queue was found. Any build must respect platform rules on repeated posts.
