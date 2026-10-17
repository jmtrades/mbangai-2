# Operator AI: pitch pack

Status: draft for Junior. **Nothing here has been sent to anyone.**
House rules applied: dollar figure is the first token, hedged (never "we're going to add"), lever on line 2, short lines, no pricing/setup/fee wording, no guarantees, no past results, no named people in client-facing copy (see `research/haynes_pitch_style.md` §7).
**Money rule (Junior, 17 Oct):** in client-facing copy the ONLY dollar figure is the income we could add, **$50k-$100k a month**, hedged (`~$X`, "could add", "likely", "is sitting in"). No price for the service, no leak sizes, no offer prices, no illustrative revenue. Internal maths below is exempt. Enforced by `guardrails.check(text, prospect=True, opener=True)`.

> **Before use: fill in X.** X must land between **$50k and $100k a month**, worked out from the prospect's *public* numbers (prospect research is being done separately), rounded **down** to the nearest $5k. If the public numbers can't support $50k, don't use a figure.

---

## 1. Pitch angle (client-facing, 4 sentences)

~$X a month is likely sitting in your programme.
It comes from the students who stall in weeks 3-6 and quietly cancel, and from booked calls that never show.
Operator AI runs your curriculum as a team of agents: a coach that cites your own lessons, a reviewer that scores student work against your SOPs, a sales desk, onboarding and an accountability agent that flags at-risk students early.
Every message it drafts waits for your approval, under your brand. Want the 3-minute walkthrough with your numbers?

## 2. INTERNAL ONLY: how X is worked out (never shown to the prospect)

Formula, one lever at a time, conservative inputs, rounded down:
- **Retention lever:** active paying students × monthly churn × share saved by early at-risk flags (use 20%) × monthly value per student.
- **Show-rate lever:** booked sales calls/month × show-rate lift (use 5 points) × close rate × cash collected per sale.
- X = the sum of the levers the public numbers support, rounded down to the nearest $5k, then capped at $100k.
- **Allowed range: $50k-$100k a month.** If X comes out under $50k, there's no figure: lead with the lever instead. Never inflate the inputs to reach the floor.

Every input is an assumption until it's replaced with a public or stated number. Keep the worked maths here (internal); none of it goes into the opener.

## 3. INTERNAL ONLY: sourced comparison vs Jeremy AI
"Publicly shown" = on the cited page on 17 Oct 2026. "Not publicly shown" means not found, not that it doesn't exist.

| Capability | Jeremy AI (public sources) | Operator AI v0 (verifiable in the app) |
|---|---|---|
| Knowledge base | Claims 11,400+ hrs calls, 85k+ DMs, 400+ SOPs, 1,200+ audits [1] | 100 lessons + 33 SOPs of the owner's own course |
| Answer grounding | "Not a ChatGPT wrapper", private training data [1] | Passage-level citations (file + lines), invented refs stripped, explicit "not covered" |
| Agentic work | Workers, skills, triggers, integrations [3][4]; "runs ad accounts, edits CRMs" claimed [2] | 6 role agents with visible plan → tool calls → result on every run |
| Channels | Telegram, web, SMS, phone voice, team chats [1]; MCP [4] | Web app only (v0) |
| Human approval / audit log | Not publicly shown | Every outbound item is guardrail-checked → approval queue → audit log; nothing auto-sends |
| Student/cohort ops (onboarding, check-ins, churn flags, owner digest) | Not publicly shown | Built (scaffold, DEMO data) |
| Scored work review against the programme's own SOPs | Asset/ad reviews in chat [1][4] | Rubric per asset type, scores, exact fixes, SOP citations |
| White-label for a course owner's own curriculum | Separate clone-building service, by application [2][3] | Brand-configurable; runs on the owner's corpus |
| Integrations live | "Thousands of native connections" [2] | None yet (calendar/send are placeholders) |
| Proven usage | 400k+ messages claimed [3] | None. Don't claim any |

Sources: [1] https://www.jeremyhaynesai.com/ · [2] https://www.utari.ai/ · [3] https://jeremyhaynes.com/the-best-agentic-ai-tool-for-marketing-sales-utari-walkthrough/ · [4] https://support.utari.ai/en/articles/16949723-what-is-jeremyai-and-how-to-use-it and https://docs.utari.ai/create-a-focused-jeremy-ai-worker

**Our honest edge:** it's built for the *programme owner*. It runs on their curriculum under their brand, shows its work, cites its sources, and nothing leaves without their approval. **Their edge:** data scale, channels, live integrations, proof of usage. Don't pitch against those.

## 4. Loom script (6-8 min, Junior records it; screen = the live app)

**0:00-0:30 Open (camera + app)**
"~$X a month is likely sitting in [Programme].
It comes from students who stall and cancel, and calls that don't show.
I'll show you six agents doing real jobs on your own course material. Live, nothing staged."
*(Note on screen: student/lead names are fictional DEMO data.)*

**0:30-1:45 Student Coach** (tab: Student Coach)
Ask: "What are the rules for a Thunder Dome creative test campaign?"
Point at the right panel: "It plans, rewrites the question, searches your transcripts and SOPs, checks coverage, answers, then verifies every citation."
Click a citation chip → the SOP opens at the exact lines.
Ask something off-curriculum: "How do I set up TikTok Shop affiliate campaigns?" → "It says your material doesn't cover it. It doesn't make things up."

**1:45-3:15 Work Reviewer** (tab: Work Reviewer → "Load DEMO sample ad" → Review)
"A student pastes an ad. It loads the ad rubric from your direct-response SOP and runs rule checks: hook length, one CTA, AI-sounding words, compliance."
Show the score /100, a criterion with the weak quote → exact fix → citation. Click the citation.
"Your coaches stop rewriting the same feedback. Students get it in seconds, in your method."

**3:15-4:30 Sales Agent** (tab: Sales Agent → Jordan Blake (DEMO) → Run agent)
"It scores the lead with transparent rules, works out a conservative, hedged target, pulls your setter and show-rate guidance, drafts the reply, setter script and pre-call brief, and proposes two times."
"The reply, booking and follow-ups go to the approval queue. Nothing is sent."

**4:30-5:15 Onboarding** (tab: Onboarding → Fill DEMO student → Onboard)
"New student in. A 30/60/90 plan built from your launch-roadmap lessons, with citations. Welcome and kickoff drafted for approval."

**5:15-6:00 Accountability** (tab: Accountability → Run weekly sweep)
"Every check-in is scored: outreach, show rate, confidence, days since last check-in. It flags who's at risk *before* they cancel, drafts a nudge for each and writes your weekly digest."

**6:00-6:40 Client Fulfilment** (tab: Client Fulfilment → Run)
"For a student's client: the money model in three scenarios, a launch plan, ad hooks and a client update. Anything that breaks your copy rules, like an unproveable claim in a hook, is held back before it reaches you."

**6:40-7:30 Command Centre + Approval Queue**
Show KPIs (DEMO), agent activity, the approval queue: edit → approve → "ready to send, nothing auto-sends", and the audit log.
"Every agent, every action, every approval in one place. Under your brand."

**7:30-7:50 Close**
"~$X a month is likely sitting in student retention and show rate.
If it's useful, reply 'model' and I'll send the numbers behind it."

*(Script check: dollar figure is the first token, hedged, $50k-$100k a month only ✔ · lever line 2 ✔ · no money-ask wording ✔ · no promises or past results ✔ · no named people ✔ · DEMO labelled ✔ · small ask ✔. Checked with `guardrails.scan`.)*
