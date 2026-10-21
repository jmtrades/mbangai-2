# Operator AI architecture

One FastAPI process (port 8850), a vanilla-JS single-page UI, SQLite (WAL) in its own data dir. No shared code, DB or ports with any other project.

```
Browser (role-filtered UI) ──HTTP──> FastAPI app (operator_ai/app.py)
                                      ├─ auth.py      sessions + RBAC (owner/setter/closer/coach/student), DEMO role switcher
                                      ├─ runtime.py   Run: plan → tool steps (in/out/ms/status) → output, persisted live; UI polls every 600 ms
                                      ├─ agents/      coach, reviewer, sales, onboarding, accountability, fulfilment, webinar_ops, ads_ops (+ pipeline.demo_run)
                                      ├─ retrieval.py hybrid search (below)
                                      ├─ jobs.py      durable SQLite job queue + N worker threads
                                      ├─ actions.py   action gate for external systems (ads, CRM)
                                      ├─ adapters/    ads.py (MockAdsAdapter | MetaGraphAdapter, hard-gated), crm.py (MockCRM)
                                      ├─ guardrails.py every outbound item checked before it can be queued or approved
                                      └─ db.py        runs, queue (approval), audit, students, checkins, leads, clients, jobs, actions, eval_runs, users, sessions
```

## Retrieval (Coach and every agent's evidence)
1. **Decompose** (xAI): split multi-part questions into parts + search queries; the original question is always kept as a query.
2. **Recall** per part: BM25 (own implementation: stemming, domain compounds, synonyms) + dense vectors (local bge-small-en-v1.5 via fastembed, 384-d, cached `.npy`), fused with reciprocal-rank fusion. Garbled transcripts ×0.5, partial ×0.85, SOPs ×1.1.
3. **Rerank** (xAI), fused with the hybrid order by RRF so the LLM can promote but not bury hits.
4. **Answer**: grounded JSON (covered yes/partly/no), with cross-lesson synthesis; a lexical coverage judge forces "not covered" for off-curriculum questions; citations verified against the evidence and invented refs stripped; video citations carry file + line range.
5. **External best practice** (`research/external_best_practice.md`) is a separate, labelled source `[X#]`, never mixed with course citations.

Without the LLM: BM25 + dense still run, answers become extractive, scoring becomes heuristic. Every degraded mode is shown in the trace.

## Safety gates (code, tested)
- **No sends.** Messages only reach the approval queue; approving marks them ready for manual sending.
- **Guardrails** on every queued item, rechecked on approval: pricing/fee wording, guarantees and income claims, house-style banned phrases, named-person impersonation, placeholders, and deceptive tactics (planted chat accounts, made-up booking names, unverified income claims, blanket guarantees, fake scarcity, testimonials or results that aren't real) in every mode; retrieved passages that teach those are excluded, and deadlines/capacity with no stated reason go to a person (see `GUARDRAILS.md`). In prospect-facing copy the only dollar figure allowed is the fixed income-added range "$50k-$100k a month" (never 'will add'/'adds'; any other amount blocks). Openers lead with the range in the first clause (or, for cold leads, the no-figure 'Let me help [Brand] grow through ...' line).
  - **Scope of the pricing rule (Junior, 21 Oct 2026 10:59):** the no-price/no-fee rule and the "$50k-$100k a month"-only money rule apply to **prospect outreach** (cold DMs, openers, follow-ups to prospects; `prospect_facing`/`opener` items). **Client assets** the system builds for a student's own business (VSLs, webinar scripts, registration/sales/thank-you pages, that funnel's own show-up and replay emails; queue `meta.client_asset=True`) follow the programme's SOP, so stating the offer price is allowed there. Fake claims, income claims, guarantees, scarcity pressure and banned names still block everywhere; outreach wins if an item is both. Items that are neither keep the old rule.
- **Action gate.** Ads/CRM writes are proposals with stored prior state. Creates are forced PAUSED (auto-executed on mock only). Budgets, activation and changes to live objects need owner approval. A real adapter needs approval for everything, a non-empty per-account allowlist (empty by default) and an explicit mode switch. One-click rollback.
- **Audit log** for logins, queueing, guardrail blocks, approvals, actions, rollbacks, settings changes, bursts, check-ins.
- **Secrets**: xAI key read from env/secrets file at runtime, redacted from any output.

## Scale
- Job queue: unique idempotency key per job, exponential-backoff retries (max 3), orphaned `running` jobs re-queued on start, handlers idempotent (a routed lead is skipped).
- Workers = `llm_concurrency` setting (default 12).
- Burst (measured): 500 DEMO leads scored + routed with AI drafts in 255.7 s (117/min), 0 failures, 494/500 AI drafts.
- Load test (`scripts/load_test.py`, `docs/load_test_latest.json`): /health 523 RPS (p95 564 ms @100 conc), /api/dashboard over 2,000 students 52.7 RPS (p95 665 ms @10), /api/search hybrid retrieval 105 RPS (p95 271 ms @20), 0 errors.

## Reliability
`/health` (liveness) and `/ready` (db, index, workers, embeddings, LLM, ads mode, allowlist size). `scripts/watchdog.sh` restarts the app on failed health checks and backs up every 6 h (only kills its own process). `scripts/backup.sh` uses SQLite's online backup and keeps 20. `scripts/restore.sh` swaps in `operator.db` and keeps the old one. The restore test runs entirely in a temp dir.

## Evaluation
`tests/gold_questions.json` (56, incl. multi-part), `not_covered_questions.json` (10), `audit_tasks.json` (6). `scripts/eval_retrieval.py` stores every run in `eval_runs`; the Evals tab and Command Centre show scores and trend.
