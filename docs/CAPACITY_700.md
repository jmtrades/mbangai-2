# 700-member capacity model and controlled local probe (addendum section 17)

Status: **model written; controlled local HTTP probe run (raw results in `docs/capacity_700_raw/`); representative AI load NOT
run** (it is paid and needs separate approval under the ledger rule in `docs/RELEASE_RUNBOOK.md` section 10). Nothing here is
700-member capacity evidence. Date 2026-11-08, Europe/London. Candidate: `windows-local-setup` working tree on e7770a99.

## 1. Workload model (assumptions to confirm with Builder/Junior; each is a parameter, not a measurement)

| Quantity | Model value | Basis / how to confirm |
|---|---|---|
| Registered members | 700 | target |
| Peak-hour active share | 20 % = 140 members | confirm from pilot sign-in logs (`audit` action `login`) |
| Arrivals | Poisson, mean 140/h at peak; launch spike 3x mean for 10 min (7 arrivals/min) | launch email/community post pattern |
| Session length | lognormal, median 12 min, p95 45 min | pilot |
| Concurrent active sessions | 140 x 12/60 = 28 typical, 3x spike = ~85, planning ceiling 140 | Little's law L = lambda x W |
| Page reads / writes per active member-hour | 12 reads, 2 writes | UI telemetry in pilot |
| AI requests per active member-hour | k = 3 (chat, review, draft), 1 streamed | `llm` run log |
| Representative AI latency | first token 1-3 s, completion 8-25 s (streamed), non-stream drafts 10-40 s | **measure in the smoke slice**; not assumed for capacity |
| Concurrent AI calls at peak | 140 x 3 / 3600 x 20 s = 2.3 mean; spike ~7; bounded by `OPERATOR_LLM_MAX_INFLIGHT`=32, `OPERATOR_LLM_PER_WORKSPACE`=3, slot wait 40 s then "AI busy" | `llm.py:223-225` |
| Browser (member computer) concurrency | 5 % of active members run a browser task: 7 typical, 15 spike; each 1 Chromium + Xvfb, ~400-600 MB RSS, 0.5-1 vCPU while acting | `agentpc` quotas; measure on Linux target |
| Voice concurrency | push-to-talk: 3 % of active = 4 typical, 10 spike; STT CPU-bound ~1 vCPU per stream for faster-whisper small | needs the STT runtime (missing here, see deploy_prereqs) |
| Storage growth | ~2 MB/member/month DB + uploads/deliverables 20 MB/member/month: ~15 GB/month for 700; backups x (20 + 14 + 8 + 12 retained) archives | `du` of a pilot workspace |
| CPU / RAM (single host) | web: 2 workers x ~350 MB; jobworker ~300 MB; browsers 15 x 500 MB = 7.5 GB at spike; STT 10 vCPU at voice spike. Plan 16 vCPU / 32 GB, or move browsers/STT to a second host | measure in pilot |
| Queues | job queue alert at depth > 200 (`OPERATOR_ALERT_QUEUE`); AI slots as above; sync thread pool `OPERATOR_THREADS`=120 | `metrics.LIMITS`, `app.py` |
| Failure rates to plan for | provider 429/5xx 1-3 %; network timeouts producing **unknown** outcomes 0.1-0.5 % of external writes (held, never retried: `exec_hub` 'unknown', restore holds in-flight rows) | provider status history |
| Provider quotas | requests/min and tokens/min of the activated model; Meta/Google ad API rate limits per ad account; email provider daily send caps | **Builder reads from the provider accounts**; not known here |
| Backpressure | AI: slot wait then "AI busy" fallback (rules answer, labelled); jobs: bounded workers + queue alert; HTTP: thread limiter 120 then queueing; browsers: per-member quota in `agentpc` | existing code |

Cost of a representative run follows the formula in `docs/RELEASE_RUNBOOK.md` section 10.3 inside the USD 40 total cap
(USD 15 smoke included). No paid load is authorised by this document.

## 2. Controlled local probe (run)

Setup: a **separate** server started for this probe only: `uvicorn operator_ai.app:app --host 127.0.0.1 --port 8873`,
`OPERATOR_DATA_DIR` = a fresh temp dir under the session scratchpad, `OPERATOR_DISABLE_LLM=1` (no AI, no provider), knowledge
store read-only. Never port 8850. Windows 11, 14 logical CPUs, one uvicorn process (leader, 12 job workers). Started and
stopped by me; the server process is gone and port 8873 is closed.

Probe: `scripts/load_probe.py` / `scripts/load700.py` (2xx-only success; status 0/3xx/4xx/5xx and `{"ok": false}` fail;
every requested worker must start and the peak in-flight count must reach the requested level; no hidden worker cap).
Paths: `/healthz,/api/health,/api/config,/api/door` (public, cheap: this is an HTTP/plumbing probe, not member or AI load).

| Run | Requested / started / achieved concurrency | Requests | 2xx | Status 0 | Other | Req/s | p50 ms | p95 ms | Result |
|---|---|---|---|---|---|---|---|---|---|
| `probe_c50_public` 20 s | 50 / 50 / 50 | 588 | 588 | 0 | 0 | 24.0 | 1407 | 5397 | PASS |
| `probe_c200_public` 20 s | 200 / 200 / 200 | 1600 | 1600 | 0 | 0 | 46.6 | 4134 | 5684 | PASS |
| `load700_public` 30 s | 700 / 700 / 700 | 9400 | 2576 | 6824 | 0 | 202.3 | 2053 | 5263 | **FAIL** (96 % failed transactions: connection refused) |
| `probe_c20_readyz` 8 s | 20 / 20 / 20 | 252 | 126 | 0 | 126 x 503 | 30.8 | 415 | 2076 | **FAIL** (`/readyz` 503 on Windows, see F-15) |

Reading the results honestly:
* A single uvicorn process on this Windows box serves 200 concurrent clients of trivial endpoints without errors but slowly
  (p50 4.1 s at 200): throughput is ~25-50 req/s while the startup background work (embeddings warm-up, index load, demo
  seeding of the 2,000-student load cohort in the demo DB) competes for the GIL. That is far below what 140 active members
  need for anything but idle traffic, and it is not a Linux multi-worker measurement.
* At 700 concurrent connections the listener refused ~73 % of connection attempts (WinError 10061): the accept backlog
  overflowed. The probe counted those as failures (status 0) and failed the run, as required. The server stayed up.
* `/readyz` answered 503 on every call because the old handler counts unmeasurable memory as 0 MB. The section-17
  `readiness.ready_report` fixes that (unmeasured is reported, not failed) once the app.py patch is applied.
* None of this exercised AI paths, browsers, voice, provider quotas or writes: it says nothing about 700-member AI capacity.

## 3. What would make it capacity evidence (steps, not run)

1. Linux target host with the production layout (split DB, `OPERATOR_ENV=production`, 2+ web workers + jobworker), restored
   from a production-shaped archive (`scripts/state_backup.py rehearse`).
2. Member-shaped scripted sessions (sign-in, dashboard, chat, build, approval) at the arrival curve above, using test member
   accounts created for the run and labelled; browsers and voice at their modelled concurrency against test-owned fixtures.
3. AI: the approved smoke slice first, then a bounded paid sample under the ledger cap; the rest served by a labelled stub, and
   the report says which share was real.
4. Pass criteria per measure (2xx share, p95 per path, AI busy rate, queue depth, RSS plateau, unknown outcomes held, zero
   duplicated external effects after a forced restart), recorded with the candidate SHA from `/readyz`.
