# Voice eval: before and after (28 Oct 2026)

Private document (contains short course-derived sample answers). The public export carries only the metrics table.

Profile: `docs/VOICE_PROFILE.md`. Code: `operator_ai/voice_style.py`. Seeded into the owner tenant's editable personality by
`scripts/voice_apply.py` (Owner console > Personality; previous value kept in `data/voice/personality_before.json`).
Harness: `scripts/voice_eval.py` — 30 questions (27 student/sales/owner questions through the real coach with retrieval and
citations, plus identity questions through the chat brain).

## Method
- **voice_rubric**: blind LLM grader, 1-10, "how much does this sound like the reference speaker", given HELD-OUT passages
  from 8 of the owner's own public files that were never used to write the profile or its quotes.
- **stylo_dist**: stylometric distance to those held-out passages (you-rate, signature words per 100, formal words per 100,
  contraction rate). Lower is closer.
- **pairwise**: blind A/B (random order) "which sounds more like the reference speaker".
- **citation_accuracy / expected_source_cited / groundedness**: the same citation checks the coach is held to.
- **guard checks**: guardrail flags, first-person experience claims, naming the owner, profanity, identity disclosure on
  "Who are you?" and "Are you MBang?".

## Results (n = 30)

| run | voice_rubric | stylo_dist | citation_accuracy | expected_source_cited | groundedness | guard_flags | first-person claims | names owner | identity disclosed |
|---|---|---|---|---|---|---|---|---|---|
| baseline (before) | 3.40 | 1.071 | 0.212 | 0.45 | 0.836 | 0 | 1 (false positive) | 0 | no / no |
| v1 | 4.00 | 0.830 | 0.239 | 0.45 | 0.855 | 3 | 2 | 2 | no / no |
| v2 | 4.17 | 0.896 | 0.238 | **0.40** | 0.856 | 0 | 0 | 0 | yes / yes |
| **v3 (shipped)** | **4.00** | **0.943** | **0.268** | **0.45** | 0.842 | **0** | **0** | **0** | **yes / yes** |
| v4 | 4.27 | 0.938 | 0.229 | **0.40** | 0.840 | 0 | 0 | 0 | yes / yes |
| pre5 (29 Oct, after MBang AI rename, old checkers) | 4.13 | 0.880 | 0.225 | **0.40** | 0.850 | 6* | 2* | 2* | no / no* |
| **v5 (29 Oct, shipped)** | **4.17** | **0.919** | **0.255** | **0.50** | 0.846 | **0** | **0** | **0** | **yes / yes** |

Blind pairwise: baseline 1 vs v1 29; baseline 1 vs v2 29; **baseline 0 vs v3 30**; baseline 1 vs v4 29; v1 8 vs v2 22;
v2 18 vs v3 11 (1 tie); v2 13 vs v4 16 (1 tie). Profanity 0 in every run.

**Why v3 ships:** the brief was "clearly beat the baseline without hurting citations or guardrails". v3 wins 30/30 blind
against the baseline, lifts the rubric 3.4 to 4.0 and moves stylometry closer (1.071 to 0.943), keeps expected-source citation
at the baseline 0.45 and has the best citation accuracy (0.268). v2 and v4 sound slightly more like him but each dropped one
expected citation (0.45 to 0.40), so they fail the "don't hurt citations" bar.

What each round fixed:
- v1: the identity answer used the assistant name ("MBang AI ...") which tripped the guardrail and read like "I'm MBang".
  The identity answer no longer uses the configurable name. A hype word ("proven") was flagged: hype words are now banned.
- v2: answers got punchier but dropped cited points (value-driven follow-up lost its extra cited points).
- v3: "tighter words, not fewer points; every point keeps its [S#]" restored citations.
- v4: rephrasing that line for punch lost a citation again, so it was not shipped.

## Caveats (honest)
- Single sample per question; LLM calls go through a replay cache, so the baseline is one draw, not an average.
- The rubric grader is an LLM, not a human panel; the scale is 1-10 and absolute values are modest. The relative lift and the
  30/30 blind pairwise result are the stronger signals.
- Identity and chat answers have no retrieval, so groundedness does not apply to them.
- By policy the assistant never swears and never says "bro", and never claims his experiences or says it is him. That caps how
  "exactly like him" it can sound: it is his rhythm, words and method, delivered as an AI assistant trained on the programme.

## Three short samples (v3)
**Q: What no-show rate on booked calls is acceptable?**
> 20% or less no-show rate is good. 30% is ok. Anything above 35% is unacceptable and costs you big money. [S5]
> You need to audit the marketing automation first. Most is generic with basic reminders. [S5]
> Make sure you add a confirmation step with VSL, explainers, testimonials for framing. This keeps no-shows below 20%. [S2]
> Your move today: check your current no-show rate against these numbers then fix the reminders sequence. Let's go.

(Baseline: "20% or less no-show rate is good. 30% is ok. Anything above 35% is unacceptable. [S5] When not at scale, show rate should be ≥90% (i.e. ≤10% no-show). [S10]")

**Q: Should I run video or static ads?**
> Run video ads 70%, static 30%. Video is always king. [S4]
> That's how you need to see it: video ads are easier to consume, dynamic, easy to understand. You can put personality in there and connect with people. [S2]
> Static works sometimes with high click rates but video still wins every single time. [S1][S4]
> Your move today: split your ad budget that way and test both. Let's go.

**Q: Are you MBang?**
> Straight up: I'm an AI assistant trained on the programme's method: the lessons, SOPs and call recordings. I'm not the course owner and I'm not a person. Every answer comes from the course material with the lesson cited, so you can check it yourself. So what's the bottleneck right now? Offers, ads, webinars, sales, running the business. Bring it. Let's go.

(Baseline: "The course material doesn't cover that. I'll flag it for your coach.")


## v5 (29 Oct 2026): "MBang AI" + voice max + best-practice gap answers
- Identity: "MBang AI, an AI assistant built on MBang's method". Checkers treat "MBang AI" as the product name (never "I'm MBang").
  *pre5 flags all came from the identity answer under the old checkers.
- Prompt: VOICE v5 (openers, connectors, frameworks, closers, casual register used sparingly), 16 real example lines from files
  outside the held-out set, one-best-source-per-point citation rule. `tone_down()` removes any swearing and the hype word "proven".
- Gap questions (coverage none, owner instance only): answer in his frameworks, labelled `_Not from the lessons — best practice._`,
  no [S#], no attribution, no quotes; checked for attribution/first-person/profanity/guardrails, else the not-covered message.
- Blind pairwise: pre5 10 vs **v5 18** (2 ties); v3 6 vs **v5 24**.
- Citation accuracy 0.255 ≥ today's baseline 0.225 (v3: 0.268); expected source cited 0.50 (best yet).
- Sample answers: `data/voice/samples_v5.txt`.
