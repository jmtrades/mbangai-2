# Operator AI: MBang spec v2 (knowledge base, capability map, build plan)

Written 21 Oct 2026 for Junior. Internal: it names the real sources. The MBang-facing product, its marketing and anything students see must never show "Jeremy Haynes", "Haynes", "Jason Fladlien", "Fladlien" or "Devin" (enforced in code, §5).

Inputs: MBang's ask from the 20 Oct 1-on-1 (`/workspace/strategy/mbang_1to1_playbook_2026-10-20.md` §10; transcript `/workspace/refs/mbang_1to1_2026-10-20/transcript.md` from 27:19), plus Junior's instructions of 21 Oct (09:55 to 10:22). Sources and prices: `docs/SOURCES.md`.

## 1. What MBang asked for, in his words

- "Trained on all my shit": all his trainings and webinars. It trains his students on his behalf, answers questions, can "call", and does agentic work (27:50-28:36).
- "Every single book from Jason Fladlien in that shit as well… everything in terms of webinars… then boom, we just have a webinar engine."
- He compared it to Jeremy AI. Next step: Junior comes back "when it's fully done" and they "slap a price on it". He floated "training for free, then a month retainer" (unclear in the transcript).

Junior's bar (21 Oct): be dramatically better than the competitor. The competitor answers and trains; **ours does the work**, for students and for MBang, following MBang's methods first and other methods where they apply.

## 2. Knowledge-base scope

| Corpus id | What | Author (internal) | licence_status | Live by default | Weight |
|---|---|---|---|---|---|
| `course` | 100 MGO lesson transcripts (whisper "base") | MBang programme | owner | yes | 1.0 |
| `sops` | 29 SOPs + 4 course PDFs | MBang programme (some docs are Haynes SOPs and book digests bundled in his portal) | owner | yes | 1.0 (×1.15 SOP) |
| `kajabi` | **MBang's full Kajabi library: 102 lessons / 101 videos (~60-80 h)**, per-video breakdowns, learnings, SOPs, assets | MBang | owner (only for MBang: "not for resale") | yes | **1.35, the top weight** |
| `owner_public` | MBang's YouTube (55 videos, ~39 h) | MBang | owner | yes | 1.1 |
| `ref_webinars` | Fladlien public YouTube + talks/interviews | Jason Fladlien | public_unlicensed | **no** (switch) | 0.85 |
| `ref_ads_funnels` | Haynes YouTube | Jeremy Haynes | public_unlicensed | **no** (switch) | 0.85 |
| `ref_ads_funnels_web` | Haynes blog (575 posts), glossary, Skills Library | Jeremy Haynes | public_unlicensed | **no** (switch) | 0.85 |
| (purchase) | Fladlien: One to Many ($9.99 Kindle) + GOAT Webinars (~$1,497); Haynes paid programmes | n/a | would be `purchased_unlicensed` | no | n/a |

**Licence rule.** Public does **not** mean licensed for a paid product. Third-party material sits behind `OPERATOR_KB_THIRD_PARTY_PUBLIC` (OFF). Switching it on for MBang's paid product is Junior's decision, ideally with written creator permission. Buying a book or course gives Junior a copy to read; it does not give him the right to put it inside someone else's paid AI. Until that's resolved, the honest route to "every Fladlien book in it" is a **method layer we write ourselves**: our own summaries of public talks and of the book Junior owns, tagged `Webinar method`. That's a judgement call for Junior to make with the risk in view.

**Kajabi is first-class.** It's MBang's paid core method, so it gets the top retrieval weight (1.35, above his YouTube at 1.1 and the older course transcripts at 1.0). A Kajabi transcript replaces the older whisper-base copy of the same lesson (matched on Wistia id), and SOPs already indexed from `/workspace/sops` aren't indexed twice. A test proves Kajabi ranks first for a MBang-method question (`tests/test_kb_sources.py::test_kajabi_ranks_first_for_mbang_method_questions`).

## 3. How ingestion and retrieval work (plain words)

1. **Getting text.**
   - *Course and SOPs:* existing transcript and text files, read-only.
   - *Kajabi:* Grok Bot writes `videos/<slug>/transcript.md` (timestamped), `breakdown.md` (SOPs, scripts, numbers) and `frames/` into `/workspace/refs/mbang_kajabi/`. I only read that folder and never touch the portal.
   - *YouTube:* yt-dlp downloads only the **original English caption file**, never video or audio, and never machine-translated captions.
   - *Blog:* the public page text, at the crawl delay the site asks for.
2. **Cleaning.** Rolling auto-captions are de-duplicated into ~45-90-word lines. A sidecar `.times.json` keeps the start second of every line. Kajabi paragraph stamps (`[0:12:34]`) are kept the same way.
3. **Metadata per document:** `corpus, source, author, url, licence_status, method_label` (student-facing), `method_internal` (owner-facing), plus for Kajabi `section, product, lesson index, wistia_id, duration, frames path`. It's all stored in `data/kb/<corpus>/manifest.jsonl`.
4. **Chunking.** Unchanged from v0: consecutive lines are grouped into ~180-word chunks with a 2-line overlap. Each chunk keeps its file and line range, so a citation opens the exact passage.
5. **Retrieval.** Unchanged pipeline with source weights:
   - question decomposition, then BM25 (local) plus local CPU embeddings (bge-small), fused with reciprocal-rank fusion;
   - weights by quality (garbled ×0.5) and by source (table above);
   - optional AI rerank, then answer only from the retrieved passages.
   No paid embeddings: everything is local.
6. **Citations.**
   - Kajabi video: lesson title @ h:mm:ss.
   - Kajabi breakdown: lesson title.
   - Third-party: neutral label ("Webinar method · reference 012").
   - Invented references are stripped (v0 behaviour). Speaker names in third-party quotes are scrubbed.
7. **Going live safely.** Ingestion only writes files. `scripts/kb_build.py` pre-builds the index and embeddings for a snapshot (re-using vectors for unchanged chunks), then promotes `data/kb/ACTIVE.json`, which pins each document's file version. The running app swaps to the new snapshot within 30 s, with no cold rebuild and no restart.
8. **Kajabi incremental ingest.**
   - `scripts/kb_ingest_kajabi.py` is idempotent, keyed on path + SHA-256: unchanged files are skipped, and changed files get a new pinned version. It honours `transcripts_status.csv` (done only).
   - Cron runs it every 10 minutes: `*/10 * * * * …/scripts/kb_kajabi_cron.sh … # operator-ai kajabi ingest`. It runs under `flock` (runs never overlap), logs to `data/logs/kb_kajabi.log`, and promotes automatically when something changed.
   - The crontab was backed up first: `data/crontab.before_kajabi_cron_*.bak`.
9. **Stops on block.** Any 429 or bot check from YouTube stops the job and writes `data/kb/BLOCKED`. There are no cookies, proxies or workarounds.

## 4. Gap check: README status vs MBang's spec

| MBang wants | Today (README status) | Gap |
|---|---|---|
| Trained on all his trainings + webinars | 100 lessons + 33 SOPs indexed; Kajabi ingest built (3/101 videos transcribed so far, auto-ingested every 10 min); his YouTube 53/55 ingested | Kajabi transcription is still running (Grok Bot); his live webinar recordings aren't in the library |
| Every Fladlien book, everything on webinars | 37 public Fladlien videos ingested but switched off; no books | Licence decision + purchase decision (Junior) |
| Trains students on his behalf | Coach answers with citations; Onboarding builds 30/60/90 plans | No curriculum progression, quizzes or "next lesson" tracking per student |
| Answers questions | Working (eval: hit@10 0.978, citation precision ~0.64-0.73, provisional) | Fresh paid eval needed after the KB grows (xAI spend: Junior) |
| Takes calls | **None.** Web app only | Voice: call-in coach + call review. Needs a telephony/voice provider (spend) |
| Agentic work | 9 agents, plan/tool traces, approval gate, mock ads/CRM | Outputs are drafts and plans, not full deliverables (pages, slide scripts, sequences) |
| "Webinar engine" | Webinar Ops: forecast, run-of-show, show-up/replay sequences, chat prompts, heat scoring | No offer → title → full slide script → reg/thank-you pages chain |
| In his voice | White-label brand; provider name scrubbed | "His style" profile not built; clearly-an-AI disclosure + consent flow needed |

## 5. Naming and voice rules (enforced)

- **Method tags.** Every output records which method it follows. Stored internally: `method_internal` (e.g. "Fladlien webinar method"), visible only in internal docs and the owner's view (`/api/kb`, owner-only). Students see `method_label` only: "Programme method", "Webinar method", "High-ticket ads method", "High-ticket funnel method".
- **Scrubbing.** `runtime.SOURCE_SCRUB` removes Jeremy Haynes, Haynes, Jeremy AI, Jason Fladlien, Fladlien, Rapid Crush, Devin, Megalodon and jeremyhaynes.com from every student-facing string. First names (Jeremy/Jason) are also scrubbed in third-party quotes. Tests cover it.
- **"MBang's voice"** means a white-label assistant written in his style. It is clearly an AI assistant, never claims to be him, and goes live only with his written consent. No cloned voice of a real person without consent.
- **Guardrails stay.** Approval for any external-account action; platform safety limits (DM caps, rate limits); no ad spend without a yes; ads are built PAUSED; no fake claims, testimonials or income figures; demo data labelled.

## 6. Capability map

Effort is focused build days for one builder agent, plus Junior's review. "Built" means working today per the README status table.

| # | Capability | Status | What exists / what's missing | Effort |
|---|---|---|---|---|
| 1a | Webinar: offer | partial | Fulfilment money model + Sales scoring; no offer builder | 1 d |
| 1b | Webinar: title / hook | partial | Fulfilment ad hooks; no webinar title generator with rubric | 0.5 d |
| 1c | Webinar: full slide script | to build | Run-of-show only | 2 d |
| 1d | Webinar: registration + thank-you pages | to build | Rules in SOPs (two-page mobile reg, confirmation video); no page output | 1.5 d |
| 1e | Webinar: reminder sequence | built | Webinar Ops show-up sequences (queued for approval) | 0.5 d polish |
| 1f | Webinar: replay + follow-up | built | Webinar Ops replay sequence + hand-off to sales | 0.5 d polish |
| 2a | Ads: angles + copy | built | Fulfilment hooks + Reviewer audit; Ads Ops build | 0.5 d |
| 2b | Ads: creative scripts | partial | Hooks + VSL outline; no per-creative script pack | 1 d |
| 2c | Ads: targeting + campaign structure, built PAUSED | built (mock) | Ads Ops on the MOCK adapter; the real Meta adapter is hard-gated off | real adapter: 2 d + Junior's go |
| 3a | Funnel pages + copy | to build | Reviewer rubric for funnel pages exists | 2 d |
| 3b | VSL / webinar flow | partial | VSL outline (Fulfilment) | 1 d |
| 3c | Email / SMS sequences | partial | Webinar show-up/replay; no full nurture builder | 1 d |
| 3d | Booking | partial | Sales proposes slots; calendar is a placeholder | 1.5 d (calendar connector, approval-only) |
| 4a | Outbound: ICP list building | to build | Prospect files outside the app (`/workspace/prospects`) | 2 d (no scraping beyond platform rules) |
| 4b | Outbound: deep per-prospect research (outreach_v4) | to build | Method in `/workspace/outreach_v4/method.md`; not in app | 2 d |
| 4c | Outbound: unique openers, follow-ups, booking | partial | Sales line-1 rule + value-only follow-ups | 1 d |
| 4d | Outbound: stage tracking (sent, opened, quality conversation, link sent, booked, showed, closed) | to build | leads table has status only | 1.5 d |
| 5a | Coaching + Q&A in his voice | partial | Coach working; style profile + consent missing | 1.5 d |
| 5b | Roasting / feedback on content + outreach | partial | Work Reviewer: ad, VSL, funnel page, DM script, Loom pitch, sales call rubrics with line quotes, fixes and citations. Missing: profile + content-post rubrics from Kajabi SOPs | 2 d |
| 5c | Calls (voice) | to build | none | 4-6 d + provider spend |
| 5d | Agentic task execution | built | Runtime, job queue, approval gate, audit | n/a |
| 6 | **Synthesis layer** (MBang vs Fladlien vs Haynes: pick the best move for the situation, explain why, cite) | to build | Retrieval already weights MBang first; needs a "play card" per method, a conflict table and a chooser that names the situation and the reason | 3 d |
| 7 | **Full execution chain** (offer → webinar script + slides → reg + thank-you pages → ad angles + creative brief → email/SMS show-up → sales follow-up → outbound openers), end to end for one student, every step behind the approval gate | to build | Individual pieces exist (rows 1-4); no chain runner with hand-offs and one approval timeline | 4 d after rows 1-4 |
| 8 | **Diagnostic engine** (funnel numbers → single bottleneck → MBang's fix, cited) | partial | Fulfilment does bottleneck-from-metrics vs SOP thresholds; needs the full stage set (sent/open/QC/link/booked/showed/closed, webinar reg/show/close, CPL/CPA), deterministic maths first, AI only for the prescription | 2 d |
| 9 | **Self-critique pass** (score vs MBang standards rubric, rewrite until pass, max 2 rewrites + token budget, else flag for a human) | partial | Reviewer scores; Fulfilment regenerates hooks under 60 once. Needs a generic loop + budget + "needs human" queue state | 1.5 d (+ xAI spend to tune) |
| 10 | **Student coaching mode** (DMs, scripts, profile, content vs Kajabi SOPs, line-level fixes) | partial | Work Reviewer already does line quotes, exact fixes and SOP citations for 6 asset types | 2 d (profile + content rubrics, Kajabi SOP evidence) |
| 11 | **Feedback loop** (real results re-rank plays; consent; minimum sample; demo never feeds it) | to build | eval_runs + audit exist; no outcome store | 2.5 d design + build; needs a real pilot to mean anything |
| 12 | Knowledge base (this task) | built | Corpora, metadata, licence switch, Kajabi slot + cron, weights, tests | done |
| 13 | UI rebuild with 21st.dev | to build | §8 | 6-8 d |

Detail on the new layers:
- **Synthesis (6).**
  - Each method gets "play cards": situation, move, numbers, source chunk.
  - When cards conflict (e.g. webinar length, pitch timing, reminder cadence), the chooser scores them against the student's situation (price point, audience temperature, list size, current bottleneck). It picks one and explains why in plain words, citing both sides.
  - MBang's play wins ties.
  - Students see neutral method names; the owner view shows the real source.
- **Execution chain (7).**
  - One `chain` run with a step per asset. Each step's output feeds the next (offer → promise in title → slide script beats → page copy → ad angles → reminders → follow-ups → openers).
  - Every step lands in the approval queue as its own item, linked to one chain id. Nothing sends.
  - Re-running one step re-runs only what depends on it.
- **Diagnostic engine (8).**
  - Pure maths: stage conversion rates against MBang's SOP thresholds, then "cost of not fixing" per stage; the bottleneck is the stage with the largest money impact that's realistic to double.
  - Then one AI call writes the prescription from retrieved MBang passages, cited.
  - Deterministic and testable, and it works with the AI off (the prescription falls back to the SOP passage).
- **Self-critique (9).**
  - Score with the asset rubric. If under the bar, rewrite with the failing criteria as instructions.
  - Max 2 rewrites, plus a per-run token budget (settings: `critique_max_rewrites=2`, `critique_token_budget`).
  - Still failing means queue status `needs_human` with the scores attached.
- **Feedback loop (11).**
  - Outcomes are logged per play: reply rate, show rate, close rate, CPL, from real student data with the student's consent flag.
  - A play's ranking only moves once n ≥ 30 outcomes (configurable). Bayesian shrinkage toward the prior, so one lucky student doesn't flip it.
  - `demo=1` rows are excluded in SQL and in a test.
  - The owner sees the change log.

## 7. Build plan (ordered milestones)

| M | Milestone | Contents | Effort | Depends on |
|---|---|---|---|---|
| M0 | KB foundation | Corpora + metadata + licence switch + Kajabi slot/cron + weights + tests | **done 21 Oct** | n/a |
| M1 | Kajabi complete | All 101 videos transcribed (Grok Bot) and auto-ingested; spot-check 10 citations | ~0.5 d mine; transcription time is the long pole | Grok Bot pipeline |
| M2 | Diagnostic engine | Row 8 + tests (pure maths) | 2 d | n/a |
| M3 | Self-critique pass | Row 9 with caps + `needs_human` state | 1.5 d | small xAI spend to tune: Junior OK |
| M4 | Webinar engine chain | Rows 1a-1f + 3a-3c + 7 for one DEMO student | 6-7 d | M3 |
| M5 | Coaching mode + synthesis | Rows 10 + 6 (profile/content rubrics from Kajabi SOPs; play cards; owner-only source view) | 5 d | M1 |
| M6 | UI rebuild (first 4 screens) | §8 order 1-4 on 21st.dev components | 4-5 d | n/a (can run in parallel) |
| M7 | Eval + QA | Fresh answer eval on the new KB + chain QA + name-leak sweep | 1-2 d | paid eval: Junior OK |
| **Demo gate** | **Ready to show MBang and set a price** | M1 (≥ 60 lessons in) + M2-M7 | **~20-23 build days ≈ 4-5 weeks** | Junior's OKs on spend |
| M8 | Outbound engine | Rows 4a-4d with stage tracking | 6 d | after demo |
| M9 | Calls (voice) | Call-in coach + call review; generic voice, consent before any likeness | 4-6 d + provider cost | Junior's spend + MBang's consent |
| M10 | Feedback loop | Row 11 | 2.5 d + a real pilot | real students, consent |
| M11 | White-label deploy | MBang's brand, hosted, auth for his students, backups | 3-4 d + hosting cost | MBang yes |

The demo gate is a real product on MBang's own material that does the webinar chain end to end, diagnoses a funnel, coaches line by line and looks premium. Voice, outbound and the learning loop come after he says yes, and they're good reasons for the retainer he floated.

## 8. UI rebuild with 21st.dev (plan only; no rebuild in this task)

What the connector really offers (checked 21 Oct with `get_usage` and `search`):
- **Search** across 21st's React/shadcn component, theme and template catalogue: free metadata, previews.
- **`get_component`** fetches the code. **Free tier: 2 retrievals a day.**
- **`get_theme`** returns free CSS tokens.
- **21st AI generation is OFF** on this plan (0 credits), so no AI-generated screens. We pick real components and adapt them by hand.
- Also: bookmarks/lists for a curated kit, `get_inspiration` (free reranked metadata), logo search, and Remotion video blocks.

Constraint: today's UI is one static `index.html` with vanilla JS. 21st components are React + Tailwind + shadcn, so the rebuild means a small React (Vite) front-end served by the same FastAPI app. That's the main effort, not the components.

| Order | Screen | 21st components found (catalogue ids) | Effort |
|---|---|---|---|
| 1 | Owner command centre | "App Dashboard Layout" (28770, sidebar + stat cards), "Charts & KPI Cards" (33507, KPI cards with up-is-good logic, Recharts, a11y tables), "Efferd Dashboard 2" (13985, dense grid + activity feed) | 1.5 d incl. React scaffold |
| 2 | Coach answer with citations | "AI Citations" (39090, inline source chips + hover preview + sources list), "Cited Answer AI Chat Input with Sources" (37528, sentence-level chips, "reading sources" state), "AI Sources" (23817) | 1 d |
| 3 | Approval queue | Data-table/list + diff components (to pick from search; shadcn data table as base) | 1 d |
| 4 | Diagnostic view | "Funnel Chart" (28422 / 10127), "Conversion Funnel Area Chart" (7122), "Pipeline Sankey" (30455) for stage drop-off | 1 d |
| 5 | Execution-chain timeline, student workspace, settings | to pick | 2-3 d |

At 2 free retrievals a day, the first four screens need about 8-10 component pulls, so 4-5 days of quota or a paid 21st plan (Junior's spend decision). Pitch visuals and creatives go through Canva, not 21st.

## 9. Not done / open decisions for Junior

1. Licence: switch on third-party public material for MBang's paid product? (Default OFF.)
2. Purchases: One to Many ($9.99 Kindle) and GOAT Webinars (~$1,497). Neither has been bought.
3. Paid xAI spend for the self-critique tuning and the fresh eval.
4. Voice provider, and MBang's consent for "his style" (and for any voice likeness).
5. 21st paid plan, or a 2-components-a-day pace.
6. YouTube blocked the box at 10:14 (bot check). Haynes' YouTube is not ingested. Retry later, or skip it.
