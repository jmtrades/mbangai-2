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
| 15 | Phone voice and SMS | **Missing**: needs a voice provider and a number | — | — |
| 16 | Telegram bot | **Built (mock): needs a Telegram bot token**. Uses Telegram's Update shape, one-time link codes, group mode (answers only when addressed), `/ask`, `/checkin`, `/profile`; every reply is a queue draft; approving it delivers on the mock transport | Channels (simulator), `/api/channels/telegram/*` | Check-ins straight into accountability; per-member identity in groups |
| 17 | Slack bot | **Missing** | — | — |
| 18 | Email channel | **Missing** (low priority) | — | — |
| 19 | MCP server | **Have**: local, read-only, owner-minted bearer tokens (hashed, revocable), each acting as one user's role. Tools: ask_coach, search_library, list_skills, run_skill (read-only skills), get_business_profile | `POST /mcp`, Owner console → Connectors and MCP | Scrub rules and citations apply. Nothing is queued (tested) |
| 20 | Meta Ads connection | **Built (fixtures): needs credentials + approval**. Read-only: verify, campaigns, insights (CTR, CPL, cost per call, ROAS) | Owner console → Connectors | Writes stay on the existing gated action path (mock, approval, rollback) |
| 21 | GoHighLevel | **Built (fixtures): needs credentials + approval**. Read-only: pipeline, contacts, setters, calendar; feeds lead rescue and setter audit | Owner console → Connectors | — |
| 22 | App marketplace | **Missing** by design (curated list only) | — | — |
| 23 | General sandbox (slides, docs…) | **Partial**: voice note → cited slide outline → webinar slide script and Canva brief (text only) | Voice note to deck | Tied to the programme's webinar segments, not a generic tool |
| 24 | KB admin | **Have**: sources with whose method, licence label, docs ingested and live, words; content priority (0.5-1.5×); browse docs; add an owner note (live at the next build) | Owner console → Knowledge base | Licence and provenance labels. No bulk import, "convert to skill" or summary editing |
| 25 | Source sync (Drive, YouTube) | **Partial**: Kajabi and public web cron. YouTube is blocked by the bot check (not bypassed). No Drive | — | — |
| 26 | Personality config | **Partial: needs AI budget**. Owner display name, assistant name, instructions, style, 20 rules, 30 examples and the no-answer message are stored and enforced as limits; the no-answer message is applied | Owner console → Personality | Configurable owner name (shared brand) |
| 27 | Branding and embed | **Partial** (brand setting; no embed widget) | Settings | — |
| 28 | Access modes and roles | **Have (ahead)** | — | — |
| 29 | Members and payment webhooks | **Built (mock payments): needs credentials + approval**. A signed, Stripe-shaped webhook: purchase → member, student record, onboarding run and welcome draft; cancel or refund → access revoked; CSV invites as drafts | Owner console → Members, `/api/payments/mock/webhook` | Payment starts the onboarding plan automatically |
| 30 | Analytics and Recent Queries | **Have**: Recent Queries, an unanswered list (the KB to-do), replay count; outcome KPIs in Command centre | Owner console → Recent queries | Student outcomes, not just usage |
| 31 | Engagement notifications | **Have**: one risk score from app use plus check-ins and business numbers; owner digest drafted to the queue | Owner console → Engagement alerts | Business results in the same score. No webhook or DLQ |
| 32 | Onboarding | **Have (ahead)** | Day one, Onboarding | — |
| 33 | Lead-magnet mini instances | **Missing** | — | — |
| 34 | Auto-translation | **Missing** (needs AI budget) | — | — |
| 35 | Prompt guide / brief builder | **Partial**: structured forms with DEMO pre-fill | — | — |
| 36 | Approvals | **Have (ahead)**: enforced in code; every new outgoing path (Telegram, voice recap, invites, welcome, digests, worker reports, lead drafts) goes to the queue | Approval queue | — |
| 37 | Accountability and check-ins | **Have (ahead)**; also via Telegram `/checkin` | — | — |
| 38 | Mobile app | **Missing** (the UI is responsive; no PWA) | — | — |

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
5. **YouTube:** the bot check blocked the box (10:14 and again at 13:15). The remaining Haynes channel, the clips and the rest of Fladlien's channel are not ingested. The block is not bypassed: no cookies, no proxies.
6. **Paid sources** (One to Many, GOAT Webinars): not bought; listed in `docs/SOURCES.md` as "needs purchase".
