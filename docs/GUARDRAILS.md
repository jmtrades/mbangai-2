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
