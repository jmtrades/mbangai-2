# Copy guardrails (internal)

`operator_ai/guardrails.py` checks every queued item on enqueue and again on approval, and the same checks run in the self-critique (`critique.guard_failures`), the coaching line-fixes (`coaching.line_fixes`) and `POST /api/guard`. Groups:

| Group | Blocks | Where |
|---|---|---|
| pricing | yes | prospect outreach only (client assets may state the offer price, Junior 21 Oct 10:59) |
| money | yes | prospect outreach: the only figure allowed is "$50k-$100k a month", hedged |
| claims | yes | everywhere: guarantees, income claims, unsourced or invented past results |
| style | yes | everywhere: house banned phrases, unfilled placeholders |
| identity | yes | everywhere: banned names and impersonation |
| **deception** | **yes** | **everywhere, including client assets** (below) |
| **review** | no: a person checks | everywhere: a deadline or limited capacity with no stated reason |

## Deceptive tactics (added 21 Oct 11:57, Junior via Grok Bot)

Source: `refs/mbang_kajabi/videos/live_26_full-live-webinar-breakdown-160-calls-booked/breakdown.md` lines 4, 7, 49-52, 62 (Kajabi Live #26, a host commenting over a recording of a client's live webinar). Line 4 is the integrity flag: planted "spies" in the chat [02:35], making up booking names [30:30], coach incomes marketed as "100 plus" when "obviously it's not true" [26:54], "always guarantee" [32:41], "can't move forward without buying" [34:44], untrue origin stories [17:10]. Line 7 is the reject list; lines 49-52 the tactics we refuse; line 62 the verbatim "make up some names" quote. The same practices recur in other lives (planted questioners in live_21 and the "Messaging Mastery" breakdown; "leveraging a fake testimonial"; "dummy account").

The assistant never generates these for students, even where the source material teaches them. Each blocks in self-critique and in the queue guardrail, in every mode:

| Tactic (flag label) | Examples that block | Fix shown to students |
|---|---|---|
| fake chat or audience accounts / planted questioners | "spies in the chat", "have your team in the chat asking questions", "planted questions", "pretend to be an attendee" | ask real attendees real questions |
| made-up names in booking or sale shout-outs | "make up some names", "fake bookings", "invented buyer names" | real bookings only: first names with consent, or "three people just booked" |
| false or unverified income claim | "100K+", "our coaches make $100k a month", "students are all making..." | remove, or a real verifiable result with permission |
| blanket guarantee | "always guarantee", "we guarantee you...", "100% guaranteed", "or your money back" (plus the older generic "guarantee" claim rule) | a real guarantee must be conditional and written |
| invented deadline or fake scarcity | "first 10 people get $2,000 off", "doors are closing", "won't last", "selling fast", "never offered again", "can't move forward without" | a real deadline or capacity, with the reason |
| testimonial, client or result that isn't real | "fake testimonials", "made-up case study", "write some reviews", "even if it's not true", "obviously not true" | real, permissioned testimonials and case studies only |

Negated wording ("never plant questions", "no made-up names") does not trigger. The fixed prospect range "$50k-$100k a month" is left to the money rule.

**Real deadlines and real limited capacity stay allowed** when stated truthfully with a verifiable basis: "Registration closes Friday 6 November because the cohort starts Monday" passes. A deadline or capacity line with no stated reason ("Registration closes Friday", "We only take 8 clients a month", "offer expires at midnight") gets a non-blocking **review** flag: the queue item stays pending, the critique and coaching mark it "needs a person", and the audit line lists the wording to check. The older "only N spots left" block moved to this review path; "last chance" still blocks.

## Retrieved passages that teach a tactic

`guardrails.teaches_tactic` runs on retrieval results before they reach any prompt, answer or draft:
- **Coach answers** (`agents/coach.py`): `screen_results` drops the passage before evidence is built, the run notes how many were left out, and the output has `excluded: [{title, file, lines, tactic, note}]`. Replayed saved answers are screened the same way (citations and related passages), and `redact_deceptive` removes any generated sentence that recommends a tactic.
- **Webinar chain** (`webinar_chain._evidence` and the step's rule citations): excluded passages are listed per step under `excluded`.
- **Coaching** (`coaching._cites`): a fix never cites a passage that teaches a tactic; `review()` returns `excluded`.

The note is neutral and names no one: "Not used: this passage describes {tactic}. The assistant never turns that into advice." Income figures alone don't exclude a lesson (lessons quote real numbers). On the current index this screens 42 of 9,076 chunks.

Tests: `tests/test_deception.py` (a positive and a negative per tactic in outreach, client-asset and plain modes; critique + queue block; the deadline review path; a retrieved planted-questioner passage excluded from the coach answer and the chain evidence; redaction; the source lines above).

## AI budget gate (21 Oct)

`settings.ai_token_budget` defaults to 0 and fails closed. While it is 0, `llm._off()` refuses every xAI call from any thread, so each agent runs rules-only or replays a saved AI output, and `/api/health` reports "AI off (budget 0)". The student Ask button replays the saved answer to the same question (labelled with its run and date) or answers rules-only, with a note that no AI call was made. `tests/test_access_and_budget.py` fakes a reachable xAI and asserts that no request goes out. The budget is not editable from `/api/settings`; changing it is an owner decision outside the app.

## Provenance: no ownership claims on unconfirmed methods (21 Oct)

Kajabi Live #39 [0:42:17]: "some of the methods of like my mentors… the hammer dam… That's all for my mentor. I just took them." Every KB document and chunk carries `provenance` (`mbang_confirmed` / `source_unconfirmed`, default unconfirmed; `operator_ai/provenance.py`). Student-facing citations show "Programme method" only for confirmed material and the neutral method name otherwise. `runtime.scrub` (and `web/src/lib/scrub.ts`) remove "MBang's …" / "his own …" / "created by …" claims on unconfirmed methods and SOP "Presented By …" bylines. Tests: `tests/test_provenance.py`. Open question for MBang: SPEC §10 Q10.

## Safety rules and KB exclusions (21 Oct 2026, 14:49 and 15:07 UK)

Source: `operator_ai/content_policy.py`, wired into `guardrails.deception_flags` (group `safety`) and the KB build and retrieval.

| Rule | Draft guardrail | KB build | Retrieval (BM25 + dense) | Answers |
|---|---|---|---|---|
| Promoting drugs, stimulants or prescription medication | blocks | chunk dropped | skipped | redacted |
| Evading platform bans or enforcement (gray/black-hat accounts, cloaking, account farming, "WAP" accounts, dodging restrictions) | blocks | chunk dropped | skipped | redacted |
| Stereotyping or demeaning remarks about a group | blocks | chunk dropped | skipped | redacted |
| Pushing Base44, or quoting "$250 per sign-up" | blocks | chunk dropped | skipped | redacted |
| Affiliate or referral link or code with no clear disclosure line | **review**: a person checks it (non-blocking) | n/a | n/a | n/a |

Negated mentions ("never use gray-hat accounts") don't count. Ad-policy discussion ("Meta restricts ads that reference prescription drugs") isn't promotion and isn't matched.

**Excluded sources:**
- Kajabi **weekly_20** (Wistia `aw3z5n2vo4`), the whole video: a long segment promoting stimulants and prescription drugs [0:14:07-0:19:49] (batch_17.md item 5). The 10-minute Kajabi cron skips `videos/weekly_20_*`, so it never comes back.

**Excluded segments** (by time range; the rest of the video stays). A copy with no timestamps, such as the old course transcript, is excluded whole. Breakdown chunks that cite a time inside a range are dropped.
- **weekly_21** (`8xsfb6vgag`) [0:45:32-0:53:51]: evading ad bans with gray/black-hat accounts and "WAP", plus income-claim ads.
- **weekly_24** (`cqjizpq7tm`), the stereotyping and demeaning remarks: [0:27:50-0:28:40], [0:37:06-0:37:54], [0:44:12-0:45:01] and [0:51:27-0:52:19].

Any change to the policy changes the index cache key, so the next build is a clean one. Older index and vector snapshots were deleted after the rebuild. Tests: `tests/test_content_policy.py`.

### Added 21 Oct 15:23 UK (batch_18 part 2)

**Segments** (by time range):
- **weekly_23** (`c6ylwiroxn`) [0:04:15-0:08:36]: insults aimed at coaches ("stupid", "idiots", "hurt some feelings") and slurs.
- **weekly_26** (`pf380rhvuj`) [0:31:06-0:31:59]: "Drug them bro" (stimulants for a client).
- **weekly_28** (`e97a6x1ust`) [0:21:44-0:23:43]: black-hat ad accounts after bans.

**Rules** (blocking; they also screen retrieved passages and are redacted from answers):
- **Planted Q&A questions.** Planting, seeding or staging questions or objections; asking "as an anonymous person in the Q&A"; posting from a second or fake account. This extends the planted-questioner rule.
- **Made-up client stories.** "Pick a random name"; made-up, fictional or fabricated client stories, results or examples.
- **Deceptive subject lines.** A "Re:"/"Fwd:" subject with no real prior thread, or "following up", "as discussed" or "circling back" on a first touch (an opener, or prior_contact=False). Advice to add a fake "Re:" is caught too. Real replies carry `meta.prior_contact`, a thread id or a chat id.
- **Invented or exaggerated sales backgrounds and credentials.** Pretending, claiming, inflating or making up a background, experience, track record, closing rate or years; "say you've closed $X even if you haven't".
- **Base44 payouts.** No payout figure is ever quoted: "$150-250", "150 to 250 dollars a sign-up", "$250 per sign-up/referral" and "$250 payout/commission/CPA". This is on top of the ban on promoting Base44.

### Added 21 Oct 15:45 UK (Kajabi library final summary, all 101 videos)

Source: `/workspace/refs/mbang_kajabi/reports/FINAL_SUMMARY.md` §3.4 and §5. These are the last Kajabi exclusions; no further batches are coming.

**Segments** (by time range; on the exclusion list that `kb_build.py`, the index and the 10-minute Kajabi cron all read from `operator_ai/content_policy.py`):
- **weekly_29** (`28bli82xop`): [0:10:21-0:11:43], [0:24:20-0:26:47], [0:28:39-0:29:33] and [0:37:51-0:40:00], slurs and insults taught as "personality"; [0:27:37-0:28:39], the "abuse supplements" hiring profile.
- **weekly_31** (`zpym3px9df`) [0:25:38-0:26:27]: stereotyping.
- **weekly_32** (`otf8md29en`): [0:47:04-0:50:00], slurs about clients and prospects; [0:55:32-0:57:57], stereotyping leads.

The weekly_31 and weekly_32 course copies have no timestamps, so they are excluded whole until the Kajabi copies (with timestamps) supersede them.

**Rules** (blocking in outputs; matching passages are dropped at build and skipped at retrieval):
| Rule | Examples caught | Passes |
|---|---|---|
| Slurs or insults presented as personality or brand voice | slur words; "call people gay sometimes"; "insulting your audience is your brand voice"; "roast your prospects, it's your style" | "never use slurs or insults as personality"; "joke about the problem, not the person" |
| Hiring profile that references substance abuse | "hire setters who abuse supplements"; "closers on adderall"; "ideal hire is hooked on pre-workout" | "hire setters who show up on time" |

The existing stereotyping rule covers the weekly_31/32 lead stereotyping, and the drug rule covers stimulant advice. **Base44 stays blocked**: no promotion and no payout figure.

**Identity:** the owner's display name stays configurable (`personality.owner_display_name`, default "MBang"). No first name of anyone on the programme team is hard-coded in the UI, copy or pitch. `tests/test_identity.py` scans `web/src`, `web/public`, `operator_ai`, `pitch/` and the pitch docs. Weekly_30 shows the account "David Mbang · Owner", but which brother is Junior's contact is still unconfirmed (SPEC §10).

Tests: `tests/test_content_policy.py` (segments, cron and index, both rules, summary provenance) and `tests/test_identity.py`.


## Live (owner) workspace: third-party data stays owner-only (21 Oct)
The outreach logs and the Skool log contain real third parties (prospects, members). They appear only in **Live (owner)**, which requires role owner on a non-demo account (`operator_ai/api_v3.py` `LIVE`).
- They are never shown in the pitch, the screenshots (`scripts/web_shots.py`, `web_flows.py`), student-facing views or the MCP server's tools.
- Prospects appear as opaque ids, and personal details never reach logs.
- Skool free-text notes are never read.
- The Demo workspace stays fictional and clearly labelled.
- Enforced by `tests/test_live.py`.
