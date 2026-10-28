# Operator AI: pitch pack

Status: draft for Junior. **Nothing here has been sent to anyone.**
House rules applied: line 1 is "Let me make [Brand] $50k-$100k a month through ads/webinars, starting with [specific]." (one sentence, the fixed range is the only $, no question or pleasantry), diagnosis on line 2, short lines, no pricing/setup/fee wording, no guarantees, no past results, no named people in client-facing copy (see `research/haynes_pitch_style.md` §7).
**Money rule (Junior, 18 Oct):** in client-facing copy the ONLY dollar figure is the fixed income-added range **$50k-$100k a month**, said as a target ("Let me make ..."), never "will add" or "adds". No per-lead figure, no price for the service, no leak sizes, no offer prices, no illustrative revenue. Enforced by `guardrails.check(text, prospect=True, opener=True)`: any other amount blocks.

> **Before use:** the range is fixed, so there is nothing to fill in. Only use it if the prospect's *public* numbers make it plausible (sanity check in §2); if they don't, use the no-figure line: "Let me help [Brand] grow through webinars, starting with [specific]."

---

## 1. Pitch angle (client-facing, 4 sentences)

Let me make your programme $50k-$100k a month through your webinars, starting with the no-shows.
It comes from the students who stall in weeks 3-6 and quietly cancel, and from booked calls that never show.
Operator AI runs your curriculum as a team of agents: a coach that cites your own lessons, a reviewer that scores student work against your SOPs, a sales desk, onboarding and an accountability agent that flags at-risk students early.
Every message it drafts waits for your approval, under your brand. Want the 3-minute walkthrough with your numbers?

## 2. INTERNAL ONLY: plausibility check for the range (never shown to the prospect)

The range in line 1 is fixed. This check only decides whether to use it or the no-figure line:
- **Retention lever:** active paying students × monthly churn × share saved by early at-risk flags (use 20%) × monthly value per student.
- **Show-rate lever:** booked sales calls/month × show-rate lift (use 5 points) × close rate × cash collected per sale.
- If the levers the public numbers support reach roughly 50k a month or more, the range is plausible. If not, use the no-figure line. Never inflate the inputs to reach it.

Every input is an assumption until it's replaced with a public or stated number. Keep the worked maths here (internal); none of it goes into the opener.

## 3. INTERNAL ONLY: sourced comparison vs Jeremy AI
"Publicly shown" = on the cited page on 17 Oct 2026. "Not publicly shown" means not found, not that it doesn't exist. **Correction vs v0:** Jeremy AI's public pages *claim* agentic actions such as running ad accounts and editing CRMs [2]. Don't pitch "we act, they only chat". We compete on citations, approvals/audit, cohort management and white-label.

| Capability | Jeremy AI (public sources) | Operator AI (verifiable in the app today) |
|---|---|---|
| Knowledge base | Claims 11,400+ hrs calls, 85k+ DMs, 400+ SOPs, 1,200+ audits [1] | The owner's own course: 100 lessons + 33 SOPs, plus 11 labelled external best-practice sources |
| Answer grounding | "Not a ChatGPT wrapper", private training data [1] | Passage-level citations (file + line range), invented refs stripped, explicit "not covered"; evals (Evals page, 17 Oct 2026): right lesson in top 5 for 0.956 and top 10 for 0.978 of 91 gold questions; says "not covered" correctly on 0.955 of 22 off-curriculum questions; groundedness 0.843 (below the 0.85 target); citation precision 0.730 and expected source cited 0.943 are **provisional** (an offline re-score of recorded answers with the current citation logic, 70 of 91 questions, not a fresh run; the 18 Oct fresh run was cut short by the xAI spend limit and excluded) |
| Agentic actions | Workers, skills, triggers, integrations [3][4]; claims it runs ad accounts and edits CRMs [2] | 9 agents with visible plan → tool calls → result. Ads + CRM actions run through an action gate: created PAUSED, owner approval for spend/activation, one-click rollback. Mock adapters only so far (real Meta adapter built, hard-gated off) |
| Human approval + audit trail | Not publicly shown | Every outbound item is guardrail-checked → approval queue → audit log; nothing auto-sends |
| Cohort ops (onboarding, check-ins, churn risk, coach escalations) | Not publicly shown | Built and runs at 2,000 DEMO students: check-in form, risk + trend, nudges, coach tasks, owner digest |
| Roles | Not publicly shown | Owner / setter / closer / coach / student with access control |
| Scored work review against the programme's own SOPs | Asset/ad reviews in chat [1][4] | Rubric per asset type, scores, exact fixes, SOP citations (audit eval on the Evals page: flaws caught 0.833 (below the 0.85 target), fixes cited 1.0. A deterministic call-to-action check added since scores 1.0 when replayed over the recorded reviewer outputs; the page stays at 0.833 until a fresh audit run, which needs AI credits) |
| White-label for the owner's own curriculum | Separate clone-building service, by application [2][3] | Brand set in Settings; runs on the owner's corpus |
| Channels / live integrations | Telegram, web, SMS, voice, team chats [1]; "thousands of native connections" [2] | Web app only; no live sends or live ad accounts yet |
| Proven usage | 400k+ messages claimed [3] | None. Don't claim any |

Sources: [1] https://www.jeremyhaynesai.com/ · [2] https://www.utari.ai/ · [3] https://jeremyhaynes.com/the-best-agentic-ai-tool-for-marketing-sales-utari-walkthrough/ · [4] https://support.utari.ai/en/articles/16949723-what-is-jeremyai-and-how-to-use-it and https://docs.utari.ai/create-a-focused-jeremy-ai-worker

**Our edge:** built for the *programme owner*. It runs on their curriculum under their brand, cites to the line, manages the whole cohort, and nothing leaves (or spends) without their approval, with a full audit trail and rollback. **Their edge:** data scale, channels, live integrations, usage. Don't pitch against those.

## 4. Loom script
The current script is **`LOOM_SCRIPT.md`** (about 5 minutes, built around the one-button Demo run). The v0 six-tab script has been retired.
