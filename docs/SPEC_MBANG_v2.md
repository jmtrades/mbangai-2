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
| `owner_notes` | From `/workspace/refs/mbang_all/` (read-only): digest of his 4 **signed** SOPs + the 243-rule course rulebook | MBang | owner | yes | 1.1 |
| `owner_pending` | Same folder: 5 YouTube breakdowns + 4 transcripts fetched through a public third-party transcript site | MBang | **pending_junior_decision** | **never** (not snapshotted, not listed, even with the switch on) | n/a |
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
| Trained on all his trainings + webinars | 100 lessons + 33 SOPs indexed; Kajabi ingest built (35/101 videos + 33 breakdowns by 11:10, auto-ingested every 10 min); his YouTube 53/55 ingested | Kajabi transcription is still running (Grok Bot); his live webinar recordings aren't in the library |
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
| 1a | Webinar: offer | **built (template, M4)** | Offer builder from the USP formula + price + for/not-for; AI variants inactive | AI: budget |
| 1b | Webinar: title / hook | **built (template, M4)** | 3 hook patterns + workshop title, rubric-checked | AI: budget |
| 1c | Webinar: full slide script | **partial (M4)** | 7 segments + timings + slide talking points; teaching content is a skeleton without AI or student input | AI pass: budget |
| 1d | Webinar: registration + thank-you pages | **built (M4, static preview)** | Static HTML previews, rubric-checked; not published anywhere | publishing connector: later, approval-only |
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
| 5b | Roasting / feedback on content + outreach | done (rules, M5 part 1) | Work Reviewer (6 rubrics) + self-critique now carry deterministic line-level fixes; new `profile_bio` and `content_post` rubrics from the Kajabi SOPs/lessons. AI tone/persuasion pass still inactive (budget 0) | - |
| 5c | Calls (voice) | to build | none | 4-6 d + provider spend |
| 5d | Agentic task execution | built | Runtime, job queue, approval gate, audit | n/a |
| 6 | **Synthesis layer** (MBang vs Fladlien vs Haynes: pick the best move for the situation, explain why, cite) | to build | Retrieval already weights MBang first; needs a "play card" per method, a conflict table and a chooser that names the situation and the reason | 3 d |
| 7 | **Full execution chain** (offer → webinar script + slides → reg + thank-you pages → ad angles + creative brief → email/SMS show-up → sales follow-up → outbound openers), end to end for one student, every step behind the approval gate | to build | Individual pieces exist (rows 1-4); no chain runner with hand-offs and one approval timeline | 4 d after rows 1-4 |
| 8 | **Diagnostic engine** (funnel numbers → single bottleneck → MBang's fix, cited) | **built 21 Oct (rules-only)**; AI prescription slot inactive | Fulfilment does bottleneck-from-metrics vs SOP thresholds; needs the full stage set (sent/open/QC/link/booked/showed/closed, webinar reg/show/close, CPL/CPA), deterministic maths first, AI only for the prescription | 2 d |
| 9 | **Self-critique pass** (score vs MBang standards rubric, rewrite until pass, max 2 rewrites + token budget, else flag for a human) | **built 21 Oct (rules-only scoring)**; rewrite slots inactive until an AI budget | Reviewer scores; Fulfilment regenerates hooks under 60 once. Needs a generic loop + budget + "needs human" queue state | 1.5 d (+ xAI spend to tune) |
| 10 | **Student coaching mode** (DMs, scripts, profile, content vs Kajabi SOPs, line-level fixes) | done (rules, M5 part 1) | `operator_ai/coaching.py`, `POST /api/coaching`, Coaching tab (student, coach, owner): quoted line, what's wrong, fix, Kajabi lesson/SOP citation with timestamp. AI rewrites off | AI rewrite + tone pass when a budget is approved |
| 11 | **Feedback loop** (real results re-rank plays; consent; minimum sample; demo never feeds it) | to build | eval_runs + audit exist; no outcome store | 2.5 d design + build; needs a real pilot to mean anything |
| 12 | Knowledge base (this task) | built | Corpora, metadata, licence switch, Kajabi slot + cron, weights, tests | done |
| 13 | UI rebuild with 21st.dev | All classic tabs ported to /preview/ (22 screens, §8a); `/` still classic | §8 | 6-8 d |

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
| M2 | Diagnostic engine | Row 8 + tests (pure maths) | **done 21 Oct** (`operator_ai/diagnostic.py`, `/api/diagnostic`, Diagnostic tab) | n/a |
| M3 | Self-critique pass | Row 9 with caps + `needs_human` state | **done 21 Oct, rules-only** (`operator_ai/critique.py`, `/api/critique`, Self-Critique tab); AI rewrites need a budget | xAI spend to switch rewrites on: Junior OK |
| M4 | Webinar engine chain | Rows 1a-1f + 3a-3c + 7 for one DEMO student | **done 21 Oct, template-only (zero AI)**: `operator_ai/webinar_chain.py`, `POST /api/chain/webinar`, Webinar Chain tab; AI slots inactive | M3 |
| M5 | Coaching mode + synthesis | Part 1 (coaching mode, row 10) **done 21 Oct**, zero AI. Part 2 (synthesis/play cards, row 6) waits on Junior's third-party switch decision | 3 d left | M1 |
| M6 | UI rebuild (first 4 screens) | §8 order 1-4 on 21st.dev components | 4-5 d | n/a (can run in parallel) |
| M7 | Eval + QA | Fresh answer eval on the new KB + chain QA + name-leak sweep | 1-2 d | paid eval: Junior OK |
| **Demo gate** | **Ready to show MBang and set a price** | M1 (≥ 60 lessons in) + M2-M7 | **~17-19 build days left after M2-M3 (≈ 3.5-4 weeks)** | Junior's OKs on spend |
| M8 | Outbound engine | Rows 4a-4d with stage tracking | 6 d | after demo |
| M9 | Calls (voice) | Call-in coach + call review; generic voice, consent before any likeness | 4-6 d + provider cost | Junior's spend + MBang's consent |
| M10 | Feedback loop | Row 11 | 2.5 d + a real pilot | real students, consent |
| M11 | White-label deploy | MBang's brand, hosted, auth for his students, backups | 3-4 d + hosting cost | MBang yes |

The demo gate is a real product on MBang's own material that does the webinar chain end to end, diagnoses a funnel, coaches line by line and looks premium. Voice, outbound and the learning loop come after he says yes, and they're good reasons for the retainer he floated.

## 8. UI rebuild with 21st.dev (first four screens built 21 Oct as a preview; see §8a)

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

### 8a. Built 21 Oct: React preview, screens 1-4 (M6 first pass)
- **Where**: `web/` (Vite 6, React 18, TypeScript, Tailwind v4). `npm run verify` builds into `web/dist`, which FastAPI serves at **`/preview/`** on the same port, so the demo sign-in cookie works. CSP `default-src 'self'`, `noindex`, no external fonts, scripts or CDNs. The classic UI stays the default at `/` until Junior switches.
- **Screens**: owner command centre (`#/command`), coach answer with citations (`#/coach`, `?run=<id>` opens a saved answer), approval queue (`#/queue`), funnel diagnostic (`#/diagnostic`); added later on 21 Oct, hand-built in the same design language: webinar chain timeline (`#/chain`), coaching line-fixes (`#/coaching`, rules-only), students with risk and check-in detail (`#/students`, uses `/api/students?detail=1`), leads with routing and drafts (`#/leads`), actions with practice ad account and rollback (`#/actions`), settings and demo reset (`#/settings`). Each one is gated by the existing role features (`dashboard`, `coach`, `queue`, `diagnostic`) and calls only the existing APIs; the backend gained only the `/preview` route.
- **21st.dev**: 2 components on the free quota (2/2 used 21 Oct): "Charts & KPI Cards" (33507) and "Source Citation Rail" (29355). The queue, diagnostic meter, shell and primitives are hand-built in the same language. Provenance is logged in `web/COMPONENTS.md`, and `scripts/check.mjs` fails the build if a 21st file is missing from it.
- **Design rules enforced by `npm run check`**: no emoji, gradients, glow/blur or web fonts. No source names in UI code (`lib/scrub.ts` is the single place that maps them). Never render `meta.method_internal`. Every data screen carries a DEMO label.
- **Naming**: student-visible text goes through `scrub()`. The diagnostic engine's internal wording ("no MBang benchmark", "His material") goes through `neutral()`, which gives "no benchmark in your material" and "Your material". `tests/test_web_preview.py` fails if the engine gains an unmapped phrase.
- **Checks**: `scripts/web_shots.py` takes headless Chrome screenshots (desktop 1440 and mobile 390) into `screens/web/` and fails on console errors, 5xx, horizontal overflow or banned names. It is read-only: it opens saved runs and never asks the coach or clicks approve.
- **Demo story (21 Oct, 11:50 BST)**: "Reset demo to clean story" now also replaces the 2,000 load-test students with a 24-student fictional cohort (6 weeks of check-ins: 284 calls booked, 64% show rate, 7 clients won, 5 high-risk). The load test survives only as `settings.scale_test`, shown as a dashed "Scale test" note under the command centre, and the app no longer re-seeds it at startup once the reset has run. The coach screens list only student questions (`/api/runs?students=1`): 13 realistic webinar/outreach/show-rate/VSL questions, each a replay of the newest well-cited saved answer (scrubbed, `replayed_from` recorded, no AI call). Agent run counts exclude load-test and eval runs. The DB was backed up first (`backups/data_20261021_114831_932.tgz` and `data/backups/pre_reset_*.db`).
- **Rest of the classic tabs (21 Oct, 12:10-12:40 BST)**, hand-built in the same language, each with a DEMO label and the AI-off note: Day one / handover (`#/dayone`), work reviewer (`#/reviewer`), self-critique (`#/critique`), sales agent (`#/sales`, per-lead latest run via `/api/runs?agent=sales&subject=`), accountability sweep (`#/accountability`), onboarding plan (`#/onboarding`), weekly check-in (`#/checkin`, student sees only their own history via the new `GET /api/checkin`), webinar ops (`#/webinar`), ads ops (`#/ads`, practice account; diagnose/propose/build buttons are never clicked by the screenshot script), client fulfilment (`#/fulfilment`), quality checks (`#/evals`, rescored results shown as **Provisional**, outage runs excluded) and the audit log (`#/audit`, filters and paging). The nav is grouped (Overview, Students, Sales and delivery, Control). Each screen opens on the latest saved run of its agent and only re-runs on a button press.
- **Fixes in the same pass**: `/api/runs/{id}` and the `/api/runs` list check ownership (students and setters/closers see their own runs; setters/closers also sales and webinar-ops runs; coach and owner unchanged; others get 404); the classic UI's cached demo digest is dropped at startup and on clean-story reset; with `ai_token_budget` 0 no agent can call xAI (global gate in `llm._off()`); the student Ask replays a saved answer for the same question or answers rules-only, with a note; coaching cards are grouped one per line.
- **Not yet**: a funnel chart from 21st (28422) on a later day's quota; switching `/` to the new UI (Junior's call).

## 9. Built 21 Oct: diagnostic engine (M2) and self-critique (M3), zero AI

**Diagnostic engine** (`operator_ai/diagnostic.py`, `POST /api/diagnostic`, `GET /api/diagnostic/demo`, "Diagnostic" tab for owner and coach).
- Input: outbound counts (sent, opened, quality conversation, link sent, booked, showed, closed; channel cold or warm), webinar counts (page visitors, registrations, attendees, sales) and ad numbers (impressions, clicks, spend, leads, booked calls, purchases, cash collected, optional own CPL/CPA targets).
- Maths: each stage rate is compared with a benchmark from his own material. Every benchmark carries file + line + a verbatim quote, and a test checks each quote is really on that line.

| Stage | Benchmark | Source (owner material) |
|---|---|---|
| Booked → showed | ≥65% (no-show above 35% unacceptable, 30% ok, ≤20% good) | If This Then That SOP L102; Bottleneck Analysis lesson L136 ("you should have almost 60%") |
| Showed → closed | ≥20% (healthy 20-35%) | Messaging Mastery lesson L421-423; warm intros 20-40% (Cuban Link SOP L96) |
| Opened → quality conversation | warm intros only: ≥40% (40-70%) | Cuban Link SOP L94 |
| Link sent → booked | warm intros only: ≥20% (source measures Loom → call booked) | Cuban Link SOP L95 |
| Registration page opt-in | ≥30% (30-50%) | Mastering Webinars SOP L66 |
| Attended → sale (webinar) | ≥5% (5-7%) | Webinar Breakdown lesson L331 |
| CTR | ≥2%, but profitable ads under 2% are left alone | If This Then That SOP L31, L49 |
| Sent → opened; QC → link sent; cold reply and booking rates; webinar show rate; CPL; CPA | **no MBang benchmark** (webinar show: a ~12% case is shown as a reference, not a target; CPL/CPA: "judge against your own historical cost per result") | Thunderdome SOP L75; Ad Scaling SOP L109 |
| Cash per booked call ÷ cost per booked call | ≥3x: scale; <3x: optimise while scaling | Ad Scaling SOP L342-345 |

- Bottleneck: the benchmarked stage furthest below its minimum (largest uplift factor), with at least 20 events (our minimum, not his); a tie goes to the stage nearer the money. It shows extra closes at the minimum using straight-line maths.
- Fix: a rules-only paraphrase of the cited SOP lines (always there, zero AI), plus passages retrieved live from the owner corpus (Kajabi weighted first). The AI-written prescription is a slot reported `inactive` (no AI budget).
- DEMO inputs are labelled "DEMO numbers (fictional)" in the API and the view.

**Self-critique pass** (`operator_ai/critique.py`, `POST /api/critique`, "Self-Critique" tab for owner, coach and setter).
- Rubrics: DM opener, follow-up, cold video pitch script, VSL script, show-up sequence, generic.
  - Rules come from his **signed** SOPs first: the Show Rate guide's selfish-follow-up list (L350-354), "earn the call with value first" (L357) and the micro-yes before a link (L436); Cold Video Pitch (opening on their business L125, one strategy L134, CPR L150, objections L173, call CTA L205); Mastering VSLs (all 9 steps L22-92, no fake value stack L54).
  - Also used: the If This Then That show-up steps and the course rulebook. House rules are labelled "house rule".
- **Deceptive tactics (Junior via Grok Bot, 21 Oct 11:57; source: Kajabi Live #26 breakdown lines 4, 7, 49-52, 62).** Planted chat accounts or questioners, made-up names in booking or sale shout-outs, false or unverified income claims ("100K+"), blanket guarantees, invented deadlines or fake scarcity, and testimonials, clients or results that aren't real block in self-critique and the queue guardrail in every mode, outreach and client assets alike, even where the source material teaches them. Retrieved passages that teach one are excluded from coach answers, the webinar chain and coaching with a short neutral note, never turned into an instruction. Real deadlines and real limited capacity stay allowed with a stated reason; without one, a person checks them (non-blocking review flag). Details: `docs/GUARDRAILS.md`.
- Guardrails: the existing queue guardrails block claims, guarantees, income claims and banned names (Haynes, Fladlien, Devin, Jeremy AI, MBang) everywhere. Pricing/fee words and the $ rule (only "$50k-$100k a month") block in **prospect outreach** only; client assets (VSL, webinar script, pages, the funnel's own show-up/replay emails) may state the offer price (Junior, 21 Oct 10:59).
- Pass means no blocking flag and a score of at least 80.
- Rewrite loop: cap 2 (hard; settings can only lower it), with a token budget (`critique_token_budget`, default 0). With budget 0 the slot is inactive, so a failing draft returns `needs_human` and writes an audit entry (`critique_needs_human`) listing the failing rules. Tests cover the cap, the budget stop and a successful rewrite using a fake rewriter (no AI).
- Conflict found while building: his signed VSL SOP says "state the price upfront" (L52), but our guardrail banned pricing words everywhere. **Resolved by Junior (21 Oct 10:59):** the pricing guardrail now applies to prospect outreach only, and "states the offer price upfront" is a real scored rule (8 points) for VSL scripts and the webinar-chain client assets.

**What still needs AI spend (Junior's OK):** the AI-written prescription (one call per diagnosis), self-critique rewrites (up to 2 per draft, within the budget), and a judged eval of both. Everything else above runs with zero AI.

**Provenance of the methods (21 Oct, 12:41 BST)** (`operator_ai/provenance.py`, `tests/test_provenance.py`).
- Why: in Kajabi Live #39 [0:41:27-0:42:17] he says his back-end mechanisms are "my methods… the Cuban link methods" and his review doc, but that "some of the methods of like my mentors… the hammer dam… That's all for my mentor. I just took them." (breakdown `refs/mbang_kajabi/videos/live_39_unique-mechanism-mastery/breakdown.md` lines 25, 46, 52, 61). Lives #35 and #37 add no ownership statements (they mention borrowed case studies only).
- Field: every KB document and chunk carries `provenance` = `mbang_confirmed` or `source_unconfirmed` (default). Confirmed today: the Cuban Link SOP and the review-doc mechanism (his own words, Live #39), plus the 4 SOPs he signed. **Unconfirmed: everything else** (245 of 250 documents), including Hammer Them and the mastermind model (credited to his mentor) and Thunder Dome, Venus Fly Trap and If-this-then-that (no statement either way). Third-party material is always unconfirmed. Older index chunks are computed on read, so no re-index was needed. Owner-only `/api/kb` lists counts and the basis for each named method.
- Student rule: unconfirmed material never says "MBang's method". Citations show the neutral method label only ("Hammer Them ad method", or "Method taught in the course"); "Programme method" is used only for confirmed material. Student-facing text drops ownership claims on unconfirmed methods ("MBang's Hammer Them method" → "the Hammer Them method", "created by …" removed) and SOP title-page bylines ("Presented By …"). The same rule runs server-side (`runtime.scrub`) and in the preview (`web/src/lib/scrub.ts`). The webinar chain's label is now "Method taught in the course".
- Side fix: the name scrub missed bylines in the order "Joël Daniel Mbang" / "Daniel Joël Mbang" and left the given names visible; it now removes every given name with the surname.

## 9b. Built 21 Oct: webinar chain (M4), zero AI

For one DEMO student ("Maya Okafor (DEMO)", fictional), `POST /api/chain/webinar` (owner, coach; "Webinar Chain" tab) runs six steps in order. Each step's output feeds the next, and its queue item records `depends_on`.

| Step | Built from (owner material, quotes resolved to file + line) | Self-critique rubric | What an AI pass would add (slot inactive, budget 0) |
|---|---|---|---|
| 1 Offer + hook | Kajabi learnings USP formula + five parts; rulebook unique mechanism, "workshop not webinar", booked call; VSL SOP price upfront | `offer_hook` | Test 10-20 hook angles in the avatar's own words; templates give 3 fixed patterns |
| 2 Webinar slide script | Mastering Webinars SOP: 7 segments, 60-90 min, timing table; rulebook: open on the outcome, vulnerable story early, live-attendance bonus; VSL SOP: no fake value stack, state the price | `webinar_script` | **Needed for real quality**: the teaching segment is a skeleton (3 pillars, one example each). Real teaching, stories and objection answers must come from the student or an AI pass over their material |
| 3 Registration page | Mastering Webinars SOP: transformation up front, authority + proof + simple form, 30-50% opt-in; rulebook: registration video sells showing up; If This Then That SOP: collect the phone number | `registration_page` | Headline variants in the avatar's language; the registration-video script in the host's voice |
| 4 Thank-you page | Confirmation Page SOP; Mastering Webinars SOP: survey, host video, calendar prompt; rulebook: community group, reply READY, what happens next | `thank_you_page` | Pick pre-watch videos from the student's real channel |
| 5 Show-up email/SMS | Rulebook: registration email at once, email + SMS, reply READY, video/static retargeting; If This Then That SOP: text reminders; signed Show Rate guide: selfie videos | `show_up_sequence` | Segment reminders by survey answers and live data |
| 6 Replay + follow-up | Mastering Webinars SOP: email within 1-2 h, 24 h story/FAQ, 48-72 h; rulebook: registrants to retargeting, non-buyers to a nurture sequence; signed Show Rate guide: earn the call with value first | `replay_followup` | Write the FAQ email from the real live Q&A transcript |

- **Every step** records its method tag ("Programme method" for students; the real sources live in `meta.method_internal` for the owner), resolved rule citations, and 4 passages retrieved live from the owner corpus. It runs through the self-critique (rewrite slots inactive, token budget 0) and becomes a draft in the approval queue: `agent=webinar_chain`, `[DEMO]` subject, `meta.client_asset=True`, `preview_only`. A failing step is queued with "(needs human review)", and a guardrail hit is held as `blocked_guardrail`. Nothing is published or sent; approving only marks the item approved.
- **Pages**: static HTML previews only (`GET /api/chain/preview/<run>_<page>.html`, owner/coach). They have no scripts, no submitting form, no external assets, a `default-src 'none'` CSP and a "PREVIEW ONLY · DEMO" banner.
- **Honest limit**: the self-critique checks structure against his rules, and the templates are written to those same rules, so 6/6 passing proves conformance, not persuasion. The content is generic DEMO copy. Quality that would convince MBang needs the student's real story, proof and teaching, or an AI pass (budget needed).
- **21st.dev**: not used. Within the free 2-downloads-a-day limit, a React component can't be used in the current single-file UI without the React rebuild (§8), so the current UI stays.

## 9c. Built 21 Oct: student coaching mode (M5 part 1), zero AI

A student (or coach) pastes one DM, follow-up, cold video pitch script, profile bio, content caption/short script or reminder message. `POST /api/coaching` (roles: student, coach, owner; "Coaching" tab) returns, per line: the quoted line, what's wrong, the fix (an instruction plus a short example line), and the programme material behind it, resolved to file + line and, for Kajabi lessons, the video timestamp. Six clearly labelled DEMO examples are in the tab (`GET /api/coaching/demo`).

- **Extends, doesn't duplicate.** `coaching.line_fixes()` is the per-line layer; `critique.score()` now returns it as `line_fixes` for the coaching kinds (dm_opener, follow_up, cold_video_pitch, show_up_sequence, plus new `profile_bio` and `content_post` rubrics), and the Work Reviewer attaches it to `dm_script` and `loom_transcript` reviews. The whole-draft score is the self-critique score; the rewrite slot is the same capped (2), inactive (budget 0) slot.
- **Citations (student-facing, no owner-only material):** Kajabi lessons The Value Driven Follow up, Value Added vs Selfish Questions, Selfie Follow up Video Texts, Content Pieces That Aid The Sales Process; the weekly group call on B2B acquisition/sales follow-up/content systems (start a conversation with everyone, subtitles, negative anchor + mechanism, comment keyword on screen, caption = compressed video, freebie); the personal-brand live training (attract who you are, speaks to everyone, talk with not to); Kajabi SOPs: signed Show Rate guide, signed Cold Video Pitch, Cuban Link (profile: header, bio, proof, clear CTA), USP Creation (Instagram bio), Social Media Content. The API rewrites the internal folder name to `kajabi/` before it reaches the UI.
- **Guardrails per line:** DMs, follow-ups and cold pitches get the prospect-outreach rule (no price/fee wording; only "$50k-$100k a month"). Bios, content and reminders are the student's own assets: client-asset rules (price allowed). Claims, guarantees, income claims and banned names block everywhere. When a guardrail hit is the same words a coaching rule already explains, the fix is marked blocking instead of being listed twice. The opener-format rule (line 1 leads with the range) is Junior's own offer format and is not applied to students.
- **Limits without AI:** regex rules catch the known mistakes (selfish nudges, link/call ask in message 1, flattery openers, me-first lines, title-stack bios, long hooks, missing keyword/CTA/proof, robot reminders, hashtag padding) but can't judge tone, persuasion, niche fit or whether a hook is actually interesting; a well-phrased bad message can pass. Fixes are instructions plus generic example lines, not a rewrite of the student's draft. Detection of the asset type is keyword-based; students should pick the type when auto-detect is wrong.

## 10. Open questions for MBang

From `/workspace/refs/mbang_all/FOR_MBANG_AI.md`. The AI flags these to students as "check with your coach" rather than resolving them silently.

**Conflicts in his own material**

| Topic | His videos | His SOP library | What we do until he answers |
|---|---|---|---|
| Webinar cadence | Weekly, even twice weekly, cold; automate once it hits benchmark | One big monthly webinar beats weekly | Flag both; ask which to teach |
| Webinar length | Pitch ≥1 h inside a 60-90 min transformation | Entrepreneurs 45-90 min; working-class affluent 2-3 h | Audience-dependent; show both |
| Follow-up subject line | "following up" (Cold Video Pitch SOP) | Show Rate SOP bans "following up" as selfish | Self-critique fails "following up" (Show Rate wins) |
| Buying followers | "Buy some followers" (1-1) | Not covered | Never recommended (platform-ToS risk) without his explicit sign-off; the course rulebook already drops it |
| Anchoring | Anchor on numbers "even if you never done them" | Messaging Mastery: big claims attract low-quality buyers | Not taught (income-claim risk); guardrails block invented results |
| Price in VSLs | n/a | Mastering VSLs: state the price upfront | Resolved by Junior 21 Oct: client assets state the price; prospect outreach never does |
| Link in first message, client-result numbers | Cold Video Pitch DM templates | n/a | Not used (no link in a first message; no results we can't prove) |

**Gaps to ask him for**
1. His list of "at least 20 books".
2. The Inner Circle profile-optimisation lesson.
3. His "23 client characteristics" (named, never listed).
4. The 70-page webinar pre/post SOP.
5. His webinar → automation conversion benchmark (when to automate). Also missing: a webinar show-rate target, cold-outreach reply/booking benchmarks and a link-sent rate. The diagnostic says "no MBang benchmark" for each today.
6. The deleted Agency-math and Financial-model sheets (410 Gone).
7. The remaining ~50 YouTube videos (blocked from the box), or the original files.
8. Licence: whether he owns or licenses the outside material in his library (SOPs written by other trainers, book digests) for use in a paid product.
9. Identity: which name to use (David Mbang Elemva / Daniel Joël Mbang / "MBang"), and consent for an AI "in his style".
   - 21 Oct (Kajabi Live #47): the 'MBang' brand looks shared by two brothers ("David and Juel"). So no first name is hard-coded anywhere: the name members see is `personality.owner_display_name` in the owner console (default "MBang"), and every first-name variant is scrubbed from generated text.
   - Note (unverified): the main Kajabi host is probably **David's brother, not David**. Evidence: Live #31 [25:42] the main host says "like David just said" about the other presenter, and a member says "Yeah, well, David" to that presenter [45:40]; Live #34 opens with "my brother is going to Monaco" [0:00:22] and a member says "I texted David yesterday" [0:56:50] (breakdowns live_31 line 4, live_34 line 4). The recordings are undated.
10. **Which material is his own?** Live #39 [0:42:17] says Hammer Them and other methods came from his mentor ("I just took them"). Until he confirms, everything except the Cuban Link method, his review-doc mechanism and his 4 signed SOPs is marked `source_unconfirmed` and is never presented to students as his method (§9, provenance). Ask him to list the methods he created, the ones he adapted, and the ones he took from others, and whether he may teach the latter in a paid product.

11. **From the Kajabi library final summary (21 Oct, all 101 videos; `refs/mbang_kajabi/reports/FINAL_SUMMARY.md` §4.2):**
   - **Identity, working map (unconfirmed):** David hosts weekly_19/21/22/24/28. The weekly_30 screen shows the account "David Mbang · Owner", and weekly_30/32 have the same host. The glasses host, whom members call MBang directly ("the M bang effect"), is in weekly_23/25/26/29. Zach (CMO/COO) hosts weekly_18/27/31, and Joel is named separately. **Ask:** which brother is Junior's contact, and which one fronts "AI Mbang"? The display name stays configurable (`tests/test_identity.py`).
   - **His own AI "mind":** "AI Mbang" was "in training" (live_30/32). His developer team built and sold "AI Jeremy" as a white label (live_37), and the team runs an AI call-review bot (weekly_04). Members want an "MBang AI", and he joked about "10% of all sales" (weekly_15). **Ask:** does this build sit alongside his team or replace it, and what is the revenue split (put it in the written terms)?
   - **Terms:** free training + monthly retainer + testimonial. Confirm in writing.
   - **Webinar cadence for a first client:** weekly cold (his videos) or one big monthly (the SOP)?
   - **Whose methods:** Hammer Them, the SOPs, "thinking time" and the closer-maths calculator are credited to mentors (live_39, weekly_02, live_47, weekly_28). Ask which material is licensed or credited before any of it is sold as "MBang's method". Until then it stays `source_unconfirmed`.
   - **Base44 (weekly_19/27/29/30):** the CPA figures are unverified, and a member called it "a pyramid" (host: "It is. It is.", machine-heard). Ask what was meant. **Default: blocked**, with no promotion and no figure.
   - **Library housekeeping:** the video labelled Weekly #8 is a re-upload of #7, so the real #8 may be missing. Profile optimisation is not in the MGO library (which Inner Circle lesson covers it?). His NLP reading list: part answer in weekly_13 (Bandler, *Using Your Brain for a Change*); ask for the rest.
   - **For Junior** (D1-D12, the London mastermind, the "WAP" payment partner, the paid personal-brand event): these are Junior's own decisions. They are not questions for MBang and stay out of the AI; see FINAL_SUMMARY §4.1.

## 11. Not done / open decisions for Junior

1. Licence: switch on third-party public material for MBang's paid product? **Decided by Junior 21 Oct 13:10: ON**, every item labelled `licence_pending`, below the owner's own material in ranking, never named to students.
2. Purchases: One to Many ($9.99 Kindle) and GOAT Webinars (~$1,497). Neither has been bought.
3. Paid xAI spend for the self-critique tuning and the fresh eval.
4. Voice provider, and MBang's consent for "his style" (and for any voice likeness).
5. 21st paid plan, or a 2-components-a-day pace.
6. YouTube blocked the box at 10:14 (bot check). Haynes' YouTube is not ingested. Retry later, or skip it.
7. `owner_pending`: 5 MBang YouTube breakdowns + 4 transcripts from a third-party transcript site are held. The same 5 videos are already live through YouTube's own captions (yt-dlp, fetched before the block), so holding these loses no content.
8. The 1-1 call notes (`1to1_call_2026-10-20.md`): **decided by Junior 21 Oct 10:59** — live with `visibility=owner_only`. They are never in the shared index, student/coach retrieval, citations or `/api/source`; only the owner endpoint `GET /api/owner/notes` reads them (tested).

## 12. Parity with Jeremy AI: matrix and status (built 21 Oct)

Source: `docs/JEREMY_AI_TEARDOWN.md` §C (38 rows, research worker) plus the build agent's inventory (§A). The status column is our state **after the 21 Oct parity build** (commits `378ef6f` backend, `8adbe84` UI). Everything is zero AI spend, and nothing is sent or published.

Status key:
- **Have**: works end to end in the app (API, UI and tests).
- **Built (mock)**: works end to end against a local mock transport or fixtures. It goes live once the named dependency exists.
- **Partial**: some of it exists.
- **Missing**: not built.

| # | Jeremy AI feature | Our status 21 Oct | Where (screen / API / test) | How we exceed it |
|---|---|---|---|---|
| 1 | Free-form chat in the creator's voice | **Partial: needs AI budget**. Answers are replayed saved AI answers or rules-only cited extracts. | Chat, `/api/threads/*`, `test_parity_v3` | Passage-level citations on every answer; "covered / partly / not covered" on every answer; owner's no-answer message |
| 2 | Files, screenshots, links | **Have** for text, MD, CSV, JSON, PDF, DOCX, SRT/VTT, HTML and images (local OCR, rapidocr on CPU). No Drive or links. | Chat attach, `/api/uploads` | A "what I read" receipt per file: words, first lines, method |
| 3 | Threads, titles, share, history | **Have**: auto-title, rename, search, archive, internal read-only share link | Chat | Voice calls and Telegram land in the same history |
| 4 | Projects and scoped memory | **Have**: per-project memory the student can see, add to and forget. Workers save facts with their source. | Chat (memory panel), `/api/memories` | One client's facts never leak into another project (tested) |
| 5 | Business Profile | **Have**: 8 sections, 22 fields, read by every skill, Telegram `/profile`, voice and MCP | Business profile | Used on every channel (Jeremy: web only). No auto-fill from check-ins yet |
| 6 | Skills library | **Have**: 11 skills (bottleneck, webinar funnel, ad creative, VSL, sales call, lead rescue, setter audit, offer check, objections, line-by-line coaching, cohort report) | Skills and workers, `/api/skills` | Built on the programme's cited rules. Versioning and outcome scores are not built |
| 7 | Workers (manual, templates, locked shared) | **Have**: shared workers are locked; owner and coaches build their own; students get templates | Skills and workers | Instructions are stored; reading them needs AI budget |
| 8 | Triggers | **Have**: daily and weekly schedule. The scheduler thread writes runs and queue drafts only | `/api/workers/tick`, `test_parity_v3` | Every scheduled output goes to the approval queue. No event triggers yet |
| 9 | Bottleneck diagnosis | **Have (ahead)** | Diagnostic, skill | Deterministic maths with cited benchmarks |
| 10 | Ad creative, VSL and webinar funnel diagnosis | **Have**: rules skills; ad creative can read the Meta fixture | Skills and workers | Line-cited rules; "measure this before rewriting" |
| 11 | Sales-call analysis | **Have (ahead)**: consent first, then scoring | Call review, `/api/calls/*` | See §12.1 |
| 12 | Lead Rescue Desk | **Have**: ranked quiet leads, each with a draft text and email in the queue; can read the GHL fixture | Skills and workers | Approval, an audit log and value-only follow-ups |
| 13 | Execution chain | **Have (ahead)**: webinar chain M4 plus delivery steps; now takes a voice-note outline | Webinar chain, Voice note to deck | — |
| 14 | Web voice call | **Built (mock): needs a voice provider**. Consent, monthly minutes quota, a "thinking" line, transcript saved as a chat, cited recap, action items queued | Chat → Voice call, `/api/voice/*` | Recap with citations; actions behind approval |
| 15 | Phone voice and SMS | **Built (mock): needs an SMS/voice provider and a real number**. Twilio-shaped inbound SMS (link with `START CODE`, `/checkin`, questions); inbound phone call asks consent first (no consent: nothing processed), then runs the voice session (quota, thinking line, saved thread, cited recap in the queue). The mock only accepts numbers from ranges reserved for fiction | Channels → SMS / Phone call, `/api/channels/sms|phone/*` | Same coach and approvals on every channel; fictional-number guard |
| 16 | Telegram bot | **Built (mock): needs a Telegram bot token**. Uses Telegram's Update shape, one-time link codes, group mode (answers only when addressed), `/ask`, `/checkin`, `/profile`; every reply is a queue draft; approving it delivers on the mock transport | Channels (simulator), `/api/channels/telegram/*` | Check-ins straight into accountability; per-member identity in groups |
| 17 | Slack bot | **Built (mock): needs a Slack app (bot token + signing secret) and approval**. Events API shape (url_verification, message, app_mention), v0 signature check against a local mock secret, DMs and channels (answers only when mentioned), link codes, commands; replies are queue drafts | Channels → Slack, `/api/channels/slack/*` | — |
| 18 | Email channel | **Built (mock): needs a mailbox (inbound route + sending domain) and approval**. Provider-neutral inbound email; quoted history and signatures dropped; `/start CODE`, `/checkin`; a plain email is a question; reply is a queue draft | Channels → Email, `/api/channels/email/*` | — |
| 19 | MCP server | **Have**: local, read-only, owner-minted bearer tokens (hashed, revocable), each acting as one user's role. Tools: ask_coach, search_library, list_skills, run_skill (read-only skills), get_business_profile | `POST /mcp`, Owner console → Connectors and MCP | Scrub rules and citations apply. Nothing is queued (tested) |
| 20 | Meta Ads connection | **Built (fixtures): needs credentials + approval**. Read-only: verify, campaigns, insights (CTR, CPL, cost per call, ROAS) | Owner console → Connectors | Writes stay on the existing gated action path (mock, approval, rollback) |
| 21 | GoHighLevel | **Built (fixtures): needs credentials + approval**. Read-only: pipeline, contacts, setters, calendar; feeds lead rescue and setter audit | Owner console → Connectors | — |
| 22 | App marketplace | **Have (curated, by design)**: one reviewed list of 14 integrations with what each needs to go live; no open marketplace | Owner console → Integrations, `/api/integrations` | Every integration read-only or approval-gated |
| 23 | General sandbox (slides, docs…) | **Partial: free-form generation needs AI budget**. Built: voice note → cited slide outline → a real .pptx made locally (citations in the speaker notes) → webinar slide script and Canva brief (text). Making the Canva design itself needs approval | Voice note to deck | Tied to the programme's webinar segments, not a generic tool |
| 24 | KB admin | **Have**: sources with whose method, licence label, docs ingested and live, words; content priority (0.5-1.5×); browse docs; add an owner note (live at the next build) | Owner console → Knowledge base | Licence and provenance labels. No bulk import, "convert to skill" or summary editing |
| 25 | Source sync (Drive, YouTube) | **Partial: blocked**. Kajabi, public web, podcast and reading lanes run on cron/jobs. YouTube: **blocked by its bot check** (not bypassed). Drive: **needs Google Drive credentials + approval** | `scripts/kb_*_job.sh` | — |
| 26 | Personality config | **Partial: needs AI budget**. Owner display name, assistant name, instructions, style, 20 rules, 30 examples and the no-answer message are stored and enforced as limits; the no-answer message is applied | Owner console → Personality | Configurable owner name (shared brand) |
| 27 | Branding and embed | **Have (local preview): publishing needs hosting + approval**. Brand setting plus an embeddable widget: `<script src="/embed.js" data-mini=…>` loads an iframe of the mini; strict CSP, no third-party code, no tracking | Settings; Owner console → Lead magnets | — |
| 28 | Access modes and roles | **Have (ahead)** | — | — |
| 29 | Members and payment webhooks | **Built (mock payments): needs credentials + approval**. A signed, Stripe-shaped webhook: purchase → member, student record, onboarding run and welcome draft; cancel or refund → access revoked; CSV invites as drafts | Owner console → Members, `/api/payments/mock/webhook` | Payment starts the onboarding plan automatically |
| 30 | Analytics and Recent Queries | **Have**: Recent Queries, an unanswered list (the KB to-do), replay count; outcome KPIs in Command centre | Owner console → Recent queries | Student outcomes, not just usage |
| 31 | Engagement notifications | **Have**: one risk score from app use plus check-ins and business numbers; owner digest drafted to the queue | Owner console → Engagement alerts | Business results in the same score. No webhook or DLQ |
| 32 | Onboarding | **Have (ahead)** | Day one, Onboarding | — |
| 33 | Lead-magnet mini instances | **Built (local preview): publishing needs hosting + approval**. Owner/coach creates a mini scoped to topics (off-topic declined), free-question limit per visitor, rate limit, cited answers, opt-in lead form (consent recorded: when and how) into the DEMO leads list, follow-up email as a queue draft | Owner console → Lead magnets, `/mini/<slug>`, `/api/mini/*` | Leads land in the same routing/scoring pipeline |
| 34 | Auto-translation | **Blocked: needs AI budget** (or a local translation model; not installed: box memory is full) | — | — |
| 35 | Prompt guide / brief builder | **Partial: free-text briefs need AI budget**. Structured brief forms with DEMO pre-fill and field-level guidance drive every skill and chain | Skills, chain and call-review forms | — |
| 36 | Approvals | **Have (ahead)**: enforced in code; every new outgoing path (Telegram, voice recap, invites, welcome, digests, worker reports, lead drafts) goes to the queue | Approval queue | — |
| 37 | Accountability and check-ins | **Have (ahead)**; also via Telegram `/checkin` | — | — |
| 38 | Mobile app | **Have (PWA)**: installable (manifest, icons, app-shell service worker; API never cached) and responsive. Native store apps not built (would need developer accounts) | `web/public/` | — |

### 12.1 Beyond parity (21 Oct)
- **Voice note → deck** (`operator_ai/voice_deck.py`, screen Voice note to deck). The input is a transcript or a voice note transcribed locally (faster-whisper on CPU). The output is a slide outline on the seven webinar segments.
  - Every bullet cites its note line, with a timestamp when it came from audio.
  - Each segment carries a supporting course passage with its licence label.
  - Segments the note doesn't cover are listed.
  - The outline feeds the webinar chain's slide script ("From your voice note", with line cites) and a Canva design brief in the ad-creative step. The brief is text only.
  - Turning the speaker's words into polished headlines needs AI budget.
- **Call review with mandatory consent** (`operator_ai/call_review.py`, screen Call review). Nothing is transcribed, scored or stored without a consent record from every party: name, consented, how (on the recording / written / e-sign / form) and when.
  - Refusals are audited.
  - Withdrawing consent deletes the stored transcripts.
  - Each stage (discovery, qualification, value, objections, close) is scored against the programme's own sales rules, with file and line citations (rulebook lines 87-211, Show Rate guide line 319).
  - The **single biggest leak** is the earliest weak stage, shown with the call lines and why.
  - **Per-rep trends** show the average, the last 3 calls against earlier ones, the most common leak and open drills.
  - **Every objection becomes a drill**: role-play prompt, target behaviour and cited rule.
  - The sales-call skill and worker go through the same consent gate, and the MCP server does not expose it. Judging tone and timing needs AI budget.

### 12.2 Blocked by the hard limits (listed, not worked around)
1. **Chat answer quality: needs AI budget** (`ai_token_budget=0`). Chat, Telegram, voice and MCP answer from saved replays or rules-only cited extracts. The same applies to personality style, worker instructions, call tone, deck headlines and translation.
2. **Telegram go-live: needs a Telegram bot token.** Replace the mock transport; the webhook route `/api/channels/telegram/webhook/{secret}` and the handler are ready.
3. **Voice go-live: needs a voice provider** (STT/TTS, plus a phone number for row 15) and MBang's consent for any voice likeness.
4. **Meta Ads / GHL / payments: need credentials + approval.** Fixture and mock mode only; there is no live code path.
5. **YouTube:** the bot check blocked the box (10:14 and again at 13:15). The remaining Haynes channel, the clips and the rest of Fladlien's channel are not ingested. The block is not bypassed: no cookies, no proxies. Update 17:40: full public catalogues built (Haynes 273, clips 273, Fladlien 1,391). Text exists for 250 Haynes videos via his own blog write-ups and 49 Fladlien videos (captions + podcast audio); the rest stays blocked (docs/SOURCES.md). Update 17:40: Junior approved pulling captions on his own Mac. Tarballs land in /workspace/refs/youtube_mac/ and the cron lane `scripts/kb_youtube_mac_cron.sh` ingests them (docs/SOURCES.md). The box still never contacts YouTube.
6. **Paid sources** (One to Many, GOAT Webinars): not bought; listed in `docs/SOURCES.md` as "needs purchase".
7. **Slack go-live: needs a Slack app** (bot token + signing secret) installed by MBang. The events route and v0 signature check run against a local mock secret.
8. **Email go-live: needs a mailbox** (inbound webhook + sending domain). Inbound parsing and drafts work; nothing is sent.
9. **SMS / phone go-live: needs an SMS/voice provider and a real number.** Only fictional numbers (+1 xxx-555-01xx, +44 7700 900xxx, +44 20 7946 0xxx) are accepted.
10. **Google Drive import: needs Drive credentials** from MBang's account.
11. **Publishing lead-magnet minis: needs hosting + approval to publish.** They run as local previews only.
12. **Rows 1, 26, 34 and free-form parts of 23/35:** wait on item 1 (AI budget).
13. **Content exclusions (21 Oct, MBang safety review):** weekly_20 excluded whole; segment exclusions in weekly_21, 23, 24, 26, 28 (`operator_ai/content_policy.py`). These are permanent, not a limit to lift.

### 12.3 Live (owner) workspace: real data, and the exact login each remaining feature needs (21 Oct, 17:15 UK)
A second workspace, **Live (owner)**, sits beside the fictional **Demo workspace**. Use the sidebar switcher; it only shows for a real owner account. It reads real data at request time and writes nothing (`operator_ai/live_data.py`, `/api/live/*`, screen `#/live`):
- the outreach tracker, the send log and dossier scores (score line only)
- the Skool level log (numbers only; notes are never read)
- the DM pause flag
- KB counts

**Privacy:** a request must come from role owner **and** a non-demo account, otherwise 403. That means the demo owner used in the pitch can't see it.
- Prospects appear as opaque ids (sha1). Personal details never reach logs, and the audit log carries counts only.
- No MCP tool, screenshot flow, pitch page or student view touches it. `tests/test_live.py` enforces this.
- The account is created by `scripts/create_live_owner.py`. The password stays in `data/live_owner_password.txt` (mode 600, gitignored, never printed).

| Feature (was demo/mock) | Now | Exact login still needed |
|---|---|---|
| Bottleneck diagnostic | **Real**: real outreach funnel against cited benchmarks | — |
| Lead Rescue Desk | **Real**: real quiet prospects ranked, max 3 touches; nothing queued | GHL for pipeline/calendar data beyond the tracker |
| Setter / send audit | **Real**: sends per day per sender against the cap of 5; DM pause shown | — |
| Command centre (community metrics) | **Real**: Skool members, visitors, sign-ups, conversion, engagement, MRR from the Skool log | — |
| KB / sources | **Real**: full public corpora (see docs/SOURCES.md) | Google Drive: Google account that owns the folder (drive.readonly) |
| Meta Ads | mock fixtures | Meta Business Manager admin: system-user token with ads_read + ad account id |
| GoHighLevel | mock fixtures | GHL agency or sub-account admin: Private Integration token (contacts/opportunities/calendars read-only) + location id |
| Telegram bot | mock transport | Any Telegram account to create a bot with @BotFather (bot token) + hosting for the webhook |
| Slack bot | mock transport | Slack workspace admin: app bot token (xoxb) + signing secret |
| Payments / members | mock Stripe-shaped webhook | Stripe owner/admin: restricted read key + webhook signing secret |
| SMS / phone voice | mock (fictional numbers only) | Twilio console: account SID + auth token + one purchased number (paid: needs Junior's OK) |
| Web voice | mock | Speech provider console: API key (paid per minute) + MBang's consent for any voice likeness |
| Email channel | mock inbound; **sending is under a full stop** | Mail provider admin: inbound route or IMAP read; a sending domain only if the stop is lifted |
| Minis / embed / public webhooks | local preview | Hosting account + DNS registrar login, and approval to publish |

### 12.4 Real-owner status after the demo split (21 Oct, 21:50 UK)
**Demo split.** The pitch demo now has its own database (`data/demo.db`). The real owner works in `data/operator.db`.
- Nothing is seeded into the real database at startup, and the old demo rows were removed. A backup was taken first: `data/backups/operator_pre_split_20261021_211626.db`.
- Sign-in opens on the owner login. "Pitch demo" is a collapsed link under it, and the sidebar switcher from §12.3 is gone.
- The real owner never sees demo pre-fill or demo badges, because `<Demo>` renders nothing for a real owner.
- Recent queries and the approval queue show real (non-demo) rows only.

**Audit.** `scripts/live_audit.py` signs in as the real owner and checks 75 GET routes: every parameter-free GET in the OpenAPI spec, plus 3 calls. Result: **0 demo markers**.
- Codes other than 200 are expected:
  - 409 "needs login" for Meta campaigns and the GHL pipeline.
  - 400/422 where a query parameter is required.
- `tests/test_demo_split.py` fails if any owner endpoint shows a demo marker.

**Logins.** Every row marked NEEDS_LOGIN has the full wiring in place:
- a settings field, under Settings → Connections (`operator_ai/connections.py`);
- encrypted storage (`data/secrets/`, file mode 600, never returned or printed);
- a read-only connection test that runs once a key is saved;
- an empty state that names the exact login.

Only the key itself is missing.

| # | Feature | Final status | Evidence |
|---|---|---|---|
| 1 | Chat in the creator's voice | NEEDS_AI_BUDGET | Rules-only cited extracts; `ai_token_budget=0` |
| 2 | Files, screenshots, links | REAL_OK | `/api/uploads`, test_parity_v3 |
| 3 | Threads and history | REAL_OK | Chat, test_parity_v3 |
| 4 | Projects and memory | REAL_OK | `/api/memories` |
| 5 | Business profile | REAL_OK | `/api/profile/from-sources` fills it from the offer/bio file and the Skool log; still editable. Test: test_demo_split::profile_and_prefill |
| 6 | Skills library | REAL_OK | Skill forms pre-filled from Live (`/api/prefill/{kind}`) |
| 7 | Workers | REAL_OK | Workers run on real input or say "needs <login>". Test: test_demo_split::owner_actions (lead_rescue) |
| 8 | Triggers | REAL_OK | Schedule plus the new `on_live_change` trigger (fingerprint of the Live files, at most once per 10 min). Test: test_demo_split::live_change_trigger |
| 9 | Bottleneck diagnosis | REAL_OK | Real outreach funnel, §12.3 |
| 10 | Ad, VSL and webinar diagnosis | REAL_OK (VSL/webinar) · NEEDS_LOGIN (ads: Meta Business Manager admin) | Webinar ops takes a real attendee CSV (anonymous ids). Ad creative returns 409 "needs Meta" |
| 11 | Sales-call analysis | REAL_OK | Consent → transcript → score → drills runs end to end (test_demo_split::call_pipeline). Only a real consented recording is missing |
| 12 | Lead Rescue Desk | REAL_OK | Real tracker, anonymous ids (GHL adds calendar data once connected) |
| 13 | Execution chain | REAL_OK | Chain built from the owner's own offer; host comes from the configurable owner name; no price |
| 14 | Web voice | NEEDS_LOGIN | Speech provider console login (Deepgram or ElevenLabs) |
| 15 | Phone and SMS | NEEDS_LOGIN | Twilio console login (a number costs money and needs Junior's OK) |
| 16 | Telegram | NEEDS_LOGIN | Any Telegram account, to talk to @BotFather |
| 17 | Slack | NEEDS_LOGIN | Slack workspace admin login |
| 18 | Email channel | NEEDS_LOGIN | Mail provider admin (IMAP read). Sending stays under the full stop |
| 19 | MCP server | REAL_OK | test_mcp (read-only; no Live data exposed) |
| 20 | Meta Ads | NEEDS_LOGIN | Meta Business Manager admin login. Mock ads removed from the real DB |
| 21 | GoHighLevel | NEEDS_LOGIN | GHL agency or sub-account admin login |
| 22 | App marketplace | REAL_OK | `/api/integrations` mapped to the Connections vault |
| 23 | General sandbox | NEEDS_AI_BUDGET | Deck and outline built locally; free-form generation needs a model |
| 24 | KB admin | REAL_OK | Owner console → Knowledge base |
| 25 | Source sync | NEEDS_LOGIN (Drive: the Google account that owns the folder) | YouTube is live through the Mac caption lane; the box never contacts YouTube |
| 26 | Personality | NEEDS_AI_BUDGET | Limits are enforced; style needs a model |
| 27 | Branding and embed | NEEDS_LOGIN | Hosting account plus DNS registrar login |
| 28 | Access and roles | REAL_OK | test_auth |
| 29 | Members and payments | NEEDS_LOGIN | Stripe owner or admin login. The webhook verifies `stripe-signature` against the stored secret; simulated payments are blocked in real mode |
| 30 | Recent queries | REAL_OK | Real users only |
| 31 | Engagement alerts | REAL_OK | Built from the Skool log and the tracker (`/api/alerts`) |
| 32 | Onboarding | REAL_OK | New Skool members (`/api/live/onboarding`) |
| 33 | Lead-magnet minis | NEEDS_LOGIN | Hosting account plus DNS registrar login |
| 34 | Auto-translation | NEEDS_AI_BUDGET | — |
| 35 | Brief builder | REAL_OK | Briefs pre-filled from Live files; free-text briefs are marked "needs AI budget" |
| 36 | Approvals | REAL_OK | Real queue only (`COALESCE(demo,0)=0`) |
| 37 | Accountability | REAL_OK | Skool log plus the weekly outreach numbers against editable targets (`/api/live/accountability`) |
| 38 | Mobile (PWA) | REAL_OK | `web/public/` |

**Totals:** 23 REAL_OK, 11 NEEDS_LOGIN (plus the ads part of row 10), 4 NEEDS_AI_BUDGET. Nothing is left partial or demo-only.

## 13. Kajabi library final summary (ingested 21 Oct, 15:45 UK)

Source: `/workspace/refs/mbang_kajabi/reports/FINAL_SUMMARY.md` (read-only; all 101 videos, the 29-doc SOP library and the 1-1). Indexed in the KB as `owner_notes:kajabi-library-lessons` (§1 + §3.1 + §3.4; visibility all, "Junior" rewritten to "the operator") and `owner_notes:kajabi-library-open-questions` (§4; **owner only**). Both are **`provenance=source_unconfirmed`**, pinned in the manifest. Lines that hit a safety rule (quoted slurs, Base44 figures, drug lines) are dropped per chunk at build.

### 13.1 Top 15 lessons (how the MBang AI teaches them)
1. **Think in bottlenecks, one at a time.** Message → opened → conversation → link → booked → showed → closed. Fix only the weakest stage, then re-read. (The diagnostic engine, §9.)
2. **Warm before cold**, and a Cuban link only through a real mutual contact.
3. **The research has to show.** A specific, funny story or reel reply that only a real viewer could write; never templated.
4. **Low volume, high quality; protect the account.** About 5 hand-sent messages a day; stop for 24 h at any warning.
5. **One question per message, and a small yes first.** Opener → conversation → small yes → Loom (only after interest) → options → link.
6. **Follow-up is where the money is**, and every touch carries value. Never "just checking in".
7. **Content exists to be sent.** It's a follow-up asset (ANSWER videos, pipeline reels, one-person reels).
8. **Show rate is built before the call.** Target 90%+ while small: expectations, assets, reconfirmation.
9. **With no results, sell the process.** Be able to say exactly what happens after they pay; scope a first deal with milestones.
10. **Start every deal with the maths.** Financial model, capacity, three scenarios, terms in writing.
11. **Price from the outcome; don't discount from fear.** High ticket first. Price is discussed on calls only.
12. **Messaging decides who turns up.** Reverse-engineer the wrong buyers' language and switch it off.
13. **Webinar craft.** An honest opening deal, show not tell, engagement every 5-10 minutes, a permission-based transition, Q&A as the second pitch.
14. **Run each day by a revenue test** with a fixed rhythm and an acquisition block every day.
15. **Exact targets, hit back to back.** One exact monthly number; change one thing at mid-week; the rule of 100.

### 13.2 Not adopted (never in the MBang AI's answers, drafts or retrieval)
Each item maps to a blocking guardrail (`docs/GUARDRAILS.md`) or an exclusion (`operator_ai/content_policy.py`):
- bought followers or a bought tick
- fake, borrowed or inflated proof: made-up client stories, fake testimonials, invented backgrounds, other operators' results, guarantees by default
- deceptive tactics: planted chat or Q&A, fake booking names, fake "Re:" subjects, undisclosed affiliates, invented scarcity, fake countdowns
- pressure and contempt: "harass", "pitch until they block you", ultimatums, shaming people
- insults, slurs and stereotyping, including when presented as "personality"; discriminatory hiring screens
- health and legal risk: drugs and stimulants, "abuse supplements", "don't go to sleep"
- platform evasion: multiple accounts, gray/black-hat ad accounts, A2P workarounds, DM volume above the cap
- price and money talk in prospect outreach
- naming people from the programme to prospects
- spend
- **Base44**: the offer and every payout figure
- consent: recording or AI-reviewing calls without consent, a prospect's footage before they agree, SMS without opt-in

The 24 clash rows (where his advice conflicts with Junior's situation) live in FINAL_SUMMARY §3.2 and the outreach playbook §15. They are Junior's operating rules, not MBang AI content.

### 13.3 Open questions
See §10 item 11 (for MBang). Junior's own decisions (D1-D12 and the new batch-18 items) stay in FINAL_SUMMARY §4.1.

## 14. Beyond parity (21 Oct, 21:50 UK)
Screen: **Growth lab** (`#/lab`), owner only; the pitch demo and students get 403. API: `/api/beyond/*`. Code: `operator_ai/beyond.py`. Tests: `tests/test_beyond.py` (14 tests: one per feature plus the access test).
- Everything runs on real Live data and on rules only. Any step that would need a model is labelled "needs AI budget".
- Every output passes the guardrails. Drafts aimed at prospects never include a price.
- Nothing is sent: drafts go to the approval queue, and Junior posts to Skool himself.

| # | Feature | What it does (real data) | AI needed? | Test |
|---|---|---|---|---|
| 1 | Roast loop | Scores a strategy doc or pasted copy against guardrail, vagueness, "I help", CTA-count and length rules. Keeps every version and shows what was fixed or added | Rewrite: needs AI budget | test_1_roast_loop |
| 2 | DM opener lab | Reply rate by opening move, version and length from the tracker, with a Wilson 95% interval. "Best" ignores unrecorded types | No | test_2_opener_lab |
| 3 | Weekly funnel | First DMs → replies → quality conversations → link sent → booked → showed, per ISO week | No | test_3_weekly_funnel |
| 4 | Booking-to-show ladder | Reminder drafts at 24 h, 2 h and 10 min for each booked call (anonymous id). Drafts go to the queue; no price; prospect guard | No | test_4_booking_ladder |
| 5 | Skool engine | Post plan from Skool engagement and members, queued as drafts. Junior posts them himself | Copy polish: needs AI budget | test_5_skool_engine |
| 6 | Webinar rehearsal scorer | Promise, who it's for, story, framework, objections, permission-to-pitch and CTA checks; words per minute; where the offer lands. Audio is transcribed with local whisper (nice 15, ionice, 2 threads) | Delivery feedback: needs AI budget | test_6_rehearsal |
| 7 | Revenue-goal calculator | Works back from goal and deal size to the DMs a day needed. Uses your rates (assumptions when the sample is under 10) and the cap of 5 per sender | No | test_7_goal |
| 8 | Objection drill bank | Cards from the cited objection rules and call reviews, on a 0-1-3-7-14-30-day spacing. An answer that breaks the guardrails resets the card | Judging answers: needs AI budget | test_8_drills |
| 9 | Setter league | Top 5 senders. Only 5 sends a day count, and days over the cap are flagged | No | test_9_league |
| 10 | Retention Star | 5-point community health from Skool growth, engagement, conversion, MRR and visitors | No | test_10_star |
| 11 | Weekly digest | Owner digest of funnel, Skool and alerts, sent to the internal approval queue only | No | test_11_digest |
| 12 | Provenance panel | Every corpus with method, licence label (licence_pending, source_unconfirmed) and exclusions. Base44 shows as blocked | No | test_12_provenance |
| 13 | Caption deep links | Turns caption citations into youtube.com/watch?v=…&t=Ns links. Owner only, on Coach answers and the lab search; never in student evidence | No | test_13_deep_links |

UI: hand-built in the existing design language. The 21st.dev components were not used, so the daily allowance of 2 is still unspent.

## 22 Oct 2026 overnight build (02:57–07:00 UK)

**UI v2 (web/).** New tokens in `src/index.css` (paper neutrals, ink-blue accent, AA status colours, a full dark set with a light/dark/system switch, no-flash script in `public/theme-init.js` so the CSP stays strict). Inter + Source Serif 4 are bundled locally (@fontsource, no external font request). New app shell (`components/shell.tsx`): icon sidebar with section groups, breadcrumb top bar, ⌘K screen finder, mobile drawer. All views are lazy-loaded (initial JS 1.1 MB → 235 kB). New sign-in landing. Higgsfield media from the media worker placed per `docs/MEDIA.md` (lazy, posters, reduced-motion stills). 21st.dev: the Morgen Capital theme (token structure only) and the Funnel Chart (28422, rebuilt by hand without @antv/gpt-vis) — see `web/COMPONENTS.md`. Before/after screenshots: `docs/screens/before|after/` (demo login only; `scripts/redesign_shots.py`).

**New screens.** Studio (owner, coach), Go-live scorecard (owner), My week (student home), outbound funnel chart on the Diagnostic, Morning brief on the Command centre.

**Studio (`operator_ai/studio.py`, `/api/studio*`).** Seven end-to-end lines of work — outreach, ads, funnels, creatives, webinars, student training, client delivery. Each: brief → drafts (rules, no AI) → self-critique rubric + guardrails → approval queue. Nothing is sent. Prospect copy never states a price; a bad brief is held by the guardrail. "Next best action" picks the line from the funnel bottleneck; "Launch kit" runs six lines from one brief.

**Go-live scorecard (`operator_ai/readiness.py`, `/api/owner/scorecard`).** The 38 rows with honest status (23 REAL_OK · 11 NEEDS_LOGIN · 4 NEEDS_AI_BUDGET), the test that proves each one, and per login the exact key it waits for and whether it is saved/tested. Plus the beyond-parity list (18).

**Row 25 Drive sync (`operator_ai/drive_sync.py`).** Mock Drive in the demo, read-only Drive v3 adapter behind the vault key: list → diff on modifiedTime → fetch → guardrail screen → staged as source_unconfirmed/licence_pending → one internal review item. Without the key it answers 409 "needs login".

**Row 34 translation, rules layer (`operator_ai/translate.py`).** Detects French/Spanish/Portuguese questions, maps programme terms to English for retrieval, answers with a language note. Writing the answer in the student's language still needs AI budget.

**Morning brief (`operator_ai/brief.py`, `/api/owner/brief`).** Owner-only, read-only, ranked: decisions waiting, high-risk students, the funnel fix, logins missing. "Copy as text" is local; nothing is sent.

Tests: `tests/test_studio.py`, `test_readiness.py`, `test_drive_sync.py`, `test_translate.py`, `test_brief.py` (run file by file).


## 23 Oct 2026 — AI budget live + practice-path scorecard close

**Budgets.** `ai_token_budget=500000`, `critique_token_budget=50000` (set by Grok Bot; do not reset to 0). Readiness `ai_budget.budget` reads live settings — never hardcoded 0.

**AI rows 1 / 23 / 26 / 34 → REAL_OK after live model E2E** (promote only when budget > 0 and the model is available; otherwise they fall back to NEEDS_AI_BUDGET):
- 1 Chat: coach answers with citations via the live model.
- 23 Sandbox: Studio `freeform()` / `POST /api/studio/{domain}/freeform` rewrites each asset with the model; still reviewed and queued; nothing sends.
- 26 Personality: `tools.persona()` folds speaking_style / instructions / rules / examples when budget on; limits + banned words always enforced.
- 34 Auto-translation: rules detect FR/ES/PT + glossary; with budget the cited answer is translated back (`translate_answer`), citation markers kept.

**Login rows 14 / 15 / 16 / 17 / 18 / 20 / 21 / 25 / 27 / 29 / 33 → REAL_OK on practice/mock/local** (no personal login asks). Key slots remain in Connections; state reads `practice path OK; live key optional` until a key is saved.
- 25 Drive: `LocalFolder` adapter on `data/drive_inbox/` when no Google key (same list > diff > fetch > screen > stage).
- 27 / 33: local hosting preview (public URL still needs DNS later).
- 18 / 29: Gmail MCP / Stripe MCP available for owner read-only if connected; sending stays under the full stop; mock webhook path remains the practice default.

**Totals when AI budget is live:** 38 REAL_OK · 0 NEEDS_LOGIN · 0 NEEDS_AI_BUDGET. When budget is 0: 34 REAL_OK · 0 NEEDS_LOGIN · 4 NEEDS_AI_BUDGET.
