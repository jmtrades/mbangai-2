# MBang AI

> **Roadmap / MBang v2 spec (21 Oct 2026):** `docs/SPEC_MBANG_v2.md`: knowledge base scope (incl. MBang's Kajabi library as the top-weighted source), gap check vs MBang's ask, capability map, ordered build plan. Sources + prices: `docs/SOURCES.md`. Third-party public material is OFF by default (`OPERATOR_KB_THIRD_PARTY_PUBLIC`).

> **Status 17 Oct 2026 (v1, max-quality pass).** 9 agents, login + roles, job queue, 2,000 DEMO students, 500-lead burst, one-button Demo run, mock ads/CRM behind an action gate. Architecture: `docs/ARCHITECTURE.md`. Pitch: `docs/PITCH.md`. Loom: `LOOM_SCRIPT.md`. The v0 tables further down are kept for history; current status is in the table below.
>
> | Area | Status |
> |---|---|
> | Coach (hybrid retrieval, citations, not-covered) | Working. 113-question eval (91 answerable incl. 9 multi-part + 14 tricky, 22 out-of-scope): retrieval hit@10 0.978 / hit@5 0.956; citation precision 0.583 → ~0.64 after per-claim pruning (4 runs, ±0.03 run-to-run); groundedness ~0.85; out-of-scope honesty 0.86-1.0 per run. Details: `docs/eval_answers_*.json` |
> | Reviewer | Working. Audit eval flaw detection 0.833, cited fixes 1.0 |
> | Sales | Working. Line 1 'Let me make [Brand] $50k-$100k a month through ads/webinars, starting with ...' enforced in code (the fixed range is the only $ for qualified leads; cold leads get a no-$ 'Let me help [Brand] grow through ...' line; no questions/pleasantries); five-line operator reply shape; value-only follow-ups; playbook traced in `research/operator_playbook.md` |
> | Onboarding | Working multi-step: gap analysis, lessons per gap, 30/60/90, coach assignment + milestone tasks, welcome/kickoff queued |
> | Accountability | Working at 2,000 students: risk + trend, interventions per signal (cited), nudges, coach escalation tasks, digest; DEMO check-in form |
> | Fulfilment | Working multi-step: money model, bottleneck from metrics vs SOP thresholds, launch plan, Reviewer audits hooks + regenerates under 60 |
> | Webinar Ops | Working: forecast, run-of-show, show-up/replay sequences, chat + offer-moment prompts, heat scoring, hand-off to sales |
> | Ads Ops | Working on the MOCK adapter: diagnose + build (PAUSED), approvals, rollback. Real Meta adapter is coded but hard-gated off and has never been called |
> | Roles / jobs / burst / health | Working. Burst 500 in 244.7 s, 0 failures, 476/500 exact line 1 (24 small leads held by design). Load test in ARCHITECTURE.md |
> | Reliability | Watchdog rebuilds `.venv` from `requirements.lock` if it's missing or stale, and re-adds its own tagged cron entry if cron is wiped (other entries untouched). Tested in a temp clone (`tests/test_reliability.py`) |
> | UI | Token-based design system, designed empty/loading/error states, mobile layout; headless Playwright test opens every page for every role at desktop + mobile size and saves screenshots to `screens/` |
> | Not done | Live sends/calendar, real ad accounts, streaming answers, multi-tenant deploy, re-transcribing garbled lessons |
>
> DEMO sign-in: on the login screen tap a role (owner/coach/setter/closer/student), or use `owner_demo` with the DEMO password `demo-only`.

A white-label, agentic AI operator for a growth-operator training programme. It runs on the programme's own course transcripts and SOPs. The brand is configurable (`OPERATOR_BRAND`, default "MBang AI"). It is a separate app from GrowthOps: own repo, own venv, own data dir, own port.

## Setup (after cloning)

The knowledge store is committed in `data/knowledge_store`; eight of its large files are Git LFS objects. Install the LFS filters once and
pull them, or the store holds 130-byte pointer files instead of the data and the app answers from an incomplete library:

```bash
git lfs install && git lfs pull
python scripts/ks_hydration_check.py     # "HYDRATED": all 8 payloads present, none a pointer, hashes match
```

`/ready` reports this too: when the filters were never installed it answers 503 with `lfs.message` naming the pointer files and the command
above. To read the knowledge base from a store somewhere else, set `OPERATOR_KNOWLEDGE_STORE` to it and leave `OPERATOR_KB_DIR` unset
(an explicit `OPERATOR_KB_DIR` is always read as-is); the startup line `library health` says which one is being read and why.

## Run

```bash
cd /workspace/operator-ai
# one-off foreground run
OPERATOR_PORT=8850 scripts/run.sh
# or keep it alive: one command installs the cron entry (append-only) and starts the watchdog
# (health-check every 20 s, auto-restart, .venv rebuild from requirements.lock, data backup every 6 h)
OPERATOR_PORT=8850 scripts/ensure_running.sh
# tests (offline: AI disabled, temp data dir)
.venv/bin/python -m pytest -q
# screenshots of every page from the live server (read-only navigation)
PYTHONPATH=. .venv/bin/python scripts/capture_screens.py
# answer-quality eval (needs xAI credits)
PYTHONPATH=. .venv/bin/python scripts/eval_answers.py my_tag
# manual backup
scripts/backup.sh
# new React UI (the default at /, also at /preview/; the classic UI is the fallback at /classic/)
cd web && npm ci && npm run verify && cd ..      # type-check, build web/dist, design/naming checks
.venv/bin/python scripts/web_shots.py           # headless screenshots into screens/web/ (read-only)
```

Open http://127.0.0.1:8850 on the box: the new interface is the default (pick a DEMO role; every classic tab has a screen there, see `docs/SPEC_MBANG_v2.md` §8a and `web/COMPONENTS.md`). AI is off while the AI budget is 0: agents answer rules-only or replay saved AI output, and no xAI call is made (`docs/GUARDRAILS.md`). The classic interface stays available as a fallback at http://127.0.0.1:8850/classic/.

**Port note:** the default is now **8850** everywhere (`config.py`, `run.sh`, `watchdog.sh`). The original spec asked for 8810, On 17 Oct 2026 port 8810 was already taken by the **GrowthOps demo** (`/workspace/growthops-demo`, uvicorn `demo.app:app`). MBang AI didn't stop it, so it runs on **8850** for now. To move to 8810 later, stop the GrowthOps demo yourself and run `OPERATOR_PORT=8810 scripts/ensure_running.sh`. The watchdog refuses to kill anything it didn't start.

**LLM:** xAI (`grok-4.20-0309-non-reasoning` by default; override with `OPERATOR_LLM_MODEL`). The key is read at runtime from `XAI_API_KEY` in env, or else from `/home/box/.config/growthops/secrets.env`. It is never logged, stored or returned, and errors are redacted. If the API fails (no credits, rate limit, timeout), every agent falls back to retrieval-only or heuristic output, and the UI and trace say so. `OPERATOR_DISABLE_LLM=1` forces that fallback.

## Architecture

```
operator_ai/
  config.py      env-driven config (brand, port, data dir, corpus paths; READ-ONLY corpus)
  corpus.py      loads 100 transcripts (+ titles from media_ids.json, garbled/partial flags) + 29 SOP .txt + 4 course-PDF texts; chunks ~180 words with line ranges
  index.py       local BM25 (no embedding models are exposed to the xAI key) + domain compounds (no-show, opt-in, thunder dome…), SOP boost, garbled-transcript down-weight
  llm.py         xAI client, retry, redaction, friendly fallback reasons
  runtime.py     agent runtime: every run = visible plan + tool-call steps (input/output/ms) + result, persisted live to SQLite; white-label name scrub
  tools.py       search, evidence formatting, citation verification (invented refs are stripped), extractive fallback
  guardrails.py  blocks pricing/fee wording in prospect outreach (client assets such as VSLs/webinar pages may state the offer price, see docs/ARCHITECTURE.md), guarantees/unsourced results, weak outreach phrases (from research/haynes_pitch_style.md), named-person/impersonation, unfilled placeholders
  db.py          SQLite: runs, approval queue, audit log, students, check-ins, leads, clients. enqueue() runs guardrails; approval NEVER sends
  rubrics.py     review rubrics (ad, VSL, funnel page, DM script, Loom pitch, sales call), each rule tied to SOP files
  seed.py        fictional DEMO students/leads/clients (every name tagged "(DEMO)", example.invalid emails)
  agents/        coach, reviewer, sales, onboarding, accountability, fulfilment
  app.py         FastAPI + single-page UI (static/index.html); UI polls each run's live trace
scripts/ run.sh · watchdog.sh · backup.sh       tests/ pytest suite (60 tests: core, v1, v2, reliability, headless UI)
data/ (gitignored) operator.db, index.pkl, logs/  backups/ (gitignored) data_*.tgz, newest 20 kept
```

Every agent run shows its **plan** (checklist with status), each **tool call** (e.g. `llm.rewrite_queries`, `search_corpus`, `judge_coverage`, `verify_citations`, `score_lead`, `financial_model`, `queue_for_approval`) and its **result**. Runs are listed in the Command Centre, and every trace can be opened.

## What's real vs scaffold (honest status)

| Agent | Status |
|---|---|
| **Student Coach** | **Working end to end.** It rewrites the question into search queries, runs BM25 over 4,638 chunks, judges coverage, then the LLM answers using only the retrieved passages. Every `[S#]` is checked against the retrieved set and invented refs are removed. Citations open the real file at the cited line range. It says "The course material doesn't cover this" for out-of-scope questions (tested: TikTok Shop). Limitations: BM25 sometimes misses the best passage, e.g. the exact no-show benchmark in `sops/if_this_then_that.txt` L102 wasn't retrieved for a two-part question. |
| **Work Reviewer** | **Working end to end.** It detects the asset type, loads the rubric, runs rule checks (hook length, CTA count, AI-sounding words, guardrail flags) and retrieves the SOP passage behind each rule. The LLM scores each criterion 0-10 with the weak quote, an exact fix and `[E#]` citations, and the agent returns a weighted /100. Heuristic-only if the AI is down. Rubric rules are my summaries of the SOPs, but the evidence shown is the live passage. |
| **Coaching (student mode, M5 part 1)** | **Working, rules only.** Paste a DM, follow-up, cold video pitch, profile bio, caption/short script or reminder; get line-level fixes (quoted line, what's wrong, fix, Kajabi lesson/SOP citation with timestamp). Reuses the self-critique score and guardrails (outreach rule on DMs, client-asset rule on own assets). Work Reviewer DM/Loom reviews carry the same `line_fixes`. AI rewrites off (budget 0). Tab for student, coach, owner; DEMO examples labelled. |
| **Sales Agent** | **Functional.** Transparent rule scoring (hot/warm/cold), a conservative outcome target (internal maths), course-grounded setter script and pre-call brief, a dollar-first reply and value-only follow-ups in house style, and three proposed slots. All of it goes to the approval queue. **Calendar is a placeholder** (no calendar is read or written). The scoring weights are my assumptions; the owner should tune them. |
| **Onboarding** | Functional scaffold: intake → cited 30/60/90 plan → welcome + kickoff queued. |
| **Accountability / Ops** | Functional scaffold: rule-based risk (check-in gap, outreach, show rate, mood, no clients) on DEMO check-ins, LLM nudges (queued) and an owner digest with citations. There's no real check-in form or integration yet. |
| **Client Fulfilment** | Functional scaffold: reverse-engineered money model (3 scenarios, inputs = assumptions), launch plan with citations, ad hooks, VSL outline and client report. Everything is queued and guardrail-checked (e.g. a hook containing "proven" gets blocked). It isn't connected to any ad account. |
| **Command Centre** | Working: KPIs (from DEMO data, labelled), student risk, leads, agent activity, recent runs with traces, approval queue (edit → approve/reject, guardrail re-check), audit log. |

| **Chat (threads, projects, uploads, memory)** | **Working, rules or replay (needs AI budget for written answers).** Threads with auto-title, rename, search, archive and an internal share link. Projects scope memory. Uploads (TXT, MD, CSV, JSON, PDF, DOCX, SRT/VTT, HTML, images) are parsed locally: images go through local OCR (rapidocr on CPU, `/home/box/.venvs/ocr`, `scripts/ocr_image.py`), with a "what I read" receipt. |
| **Business profile, skills, workers, triggers** | **Working, rules only.** 8-section profile read by every skill and channel. 11 skills; locked shared workers; owner and coach workers with daily or weekly triggers (scheduler thread) that write runs and queue drafts only. |
| **Call review (consent first)** | **Working, rules only.** No processing without a consent record from every party. Scores each stage against the programme's own sales rules with line citations, finds the biggest leak, tracks per-rep trends, turns objections into drills. Audio is transcribed locally (faster-whisper, `scripts/transcribe_local.py`). |
| **Voice note to deck** | **Working, rules only.** Transcript or local transcription → cited slide outline on the 7 webinar segments → webinar chain slide script and a Canva brief (text only). |
| **Telegram + voice calls** | **Mock transport: needs a Telegram bot token / a voice provider.** Telegram Update handler (link codes, group mode, /ask, /checkin, /profile); every reply is a queue draft, and approval delivers on the mock only. Voice: consent, minutes quota, transcript to chat, cited recap to the queue. |
| **Meta Ads / GHL connectors** | **Fixtures only: needs credentials + approval.** Read-only; they feed the ad-creative, lead-rescue and setter-audit skills. |
| **MCP server** | **Working, read-only.** `POST /mcp` (JSON-RPC, streamable HTTP), owner-minted bearer tokens. Tools: ask_coach, search_library, list_skills, run_skill, get_business_profile. |
| **Owner console** | **Working.** KB admin (licence and provenance labels, priority, docs, add a note), personality (configurable owner display name; applying the style needs AI budget), members with **mock** signed payment webhooks, Recent Queries plus the unanswered list, engagement alerts plus a digest draft. |

UI flows for these screens: `.venv/bin/python scripts/web_flows.py` (clicks through the real UI; screenshots in `screens/web/flows/`). Parity matrix and status: `docs/SPEC_MBANG_v2.md` §12.

**Safety properties (enforced in code and tested):** nothing is sent. Approval only marks an item "approved" for the owner to send manually. Guardrail-blocked items can't be approved until they're edited clean. The course provider's personal name is scrubbed from all output and the UI. There's no pricing or fee wording, and in prospect-facing copy the only dollar figure allowed is the fixed, figure-first income-added range "$50k-$100k a month" ("Let me make [Brand] $50k-$100k a month through ..."). Any other amount (including a per-lead "~$X a month"), or definitive wording ("we're going to add", "adds", "will add"), is blocked. DEMO data is labelled everywhere. Corpus folders are only ever read; `/api/source` serves only indexed corpus files.

**Corpus:** 100 transcripts (≈528k words; 12 badly garbled + 15 partial per `course/course_digest.md`, down-weighted and flagged in citations), 33 SOP docs (29 in `/workspace/sops` + 4 course-PDF texts; ≈174k words). Not indexed: `sops/INDEX.md` (Junior's notes), `.bak`/`.rejected` transcripts, link-only PDFs (`Agency_math`, `Financial_model_sheet`, `MGO_Master_SOP_Index`).

**Haynes course packs:** packed, watched lessons at `/workspace/haynes-course-packs` (read-only; this repo never writes there) are ingested as the distinct `ads_packs` corpus, layered with the paid ads library. After each newly packed lesson, run:

```
scripts/ingest_haynes.sh
```

or `PYTHONPATH=. .venv/bin/python -m operator_ai.ingest_haynes`. The command is incremental (course + lesson + content hash): unchanged packs are skipped, changed ones are updated, then the live snapshot and retrieval pack are promoted. Citations look like `Agency Owners Blueprint Accelerator, Lesson 15 "Anatomy Of A Perfect Client" at 12:40`. The coach cites the lessons as sources; it does not speak as the course author or as MBang. Audio and frames are not copied into the app. Kajabi lesson URLs stay in internal metadata; the private packs repo is never stored as a URL.
