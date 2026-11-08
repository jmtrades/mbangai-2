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

## 4. Workload model (explicit table for owner review, A15)

Added 2026-11-08 against candidate `ce9851ce`. Every row marked **(A)** is an assumption to confirm, not a measurement. The only
measurements in this document are the transport probes in section 2 (Windows, one uvicorn process, public endpoints, no AI, no
browser, no voice). Code references give the bound that exists today.

| Dimension | Model value | Marked | Code bound / where to measure | Notes |
|---|---|---|---|---|
| Registered members | 700 | target | | |
| Active fraction (peak hour) | 20 % = 140 | (A) | `audit` action `login` in pilot | daily active 45 % (A) |
| Arrival burst | 3x hourly mean for 10 min after a launch message = 7/min; worst case 25 % of registered in 30 min = 6/min sustained (A) | (A) | Caddy access log | `public_proxy` RPM per IP 900; sign-up cap 150/IP/h |
| Session length | median 12 min, p95 45 min | (A) | | Little's law: 28 concurrent typical, ~85 at spike, ceiling 140 |
| Task mix per active member-hour | 12 reads, 2 writes, 3 AI turns (1 streamed), 0.3 builds (funnel/site/creative), 0.15 browser tasks, 0.1 voice turns, 0.05 uploads (PDF/image) | (A) | per-route counts (`metrics` per-route buckets are **missing**, see docs/OBSERVABILITY.md) | |
| AI tokens per turn | chat: 6k in / 600 out; review/draft: 12k in / 1.5k out; builds: 20k in / 4k out | **(A) assumption**; measure in the USD 15 smoke slice before any planning number is used | `ai_ledger.estimate_request()` records estimates; `summary()` records actuals | the runbook forbids guessing prices |
| AI latency | TTFT 1-3 s, stream 8-25 s, non-stream 10-40 s | **(A) assumption** | smoke slice | `OPERATOR_LLM_TIMEOUT`=75 s; Caddy read_timeout 300 s |
| Concurrent AI calls | mean 2.3, spike 7 | (A) | `llm.inflight()`; `OPERATOR_LLM_MAX_INFLIGHT`=32, `OPERATOR_LLM_PER_WORKSPACE`=3, `OPERATOR_LLM_SLOT_WAIT`=40 s then "AI busy" | daily platform cap `OPERATOR_GLOBAL_DAILY_TOKENS` 60M |
| Concurrent browser sessions (member computer) | 7 typical, 15 spike; each 1 Chromium (+ Xvfb for desktop) ~400-600 MB RSS, 0.5-1 vCPU while acting | (A) | `agentpc_max_concurrent` default 3 (clamp 1-6) **per host**; `agentpc_browser_mem_mb` 1024; `SESSION_TTL_S` 1800 | **today's code caps concurrent sandbox jobs at 3-6, below the spike model**: a product decision |
| Concurrent voice sessions | 4 typical, 10 spike; STT ~1 vCPU per stream (faster-whisper small, CPU int8) | (A) | **no Linux engine exists** (`voice_audio.local_engine()` is Windows-only); `MAX_UTTERANCE_S` 60, `MAX_SEGMENT_BYTES` 1.1 MB | capacity for voice is undefined until an engine is chosen (docs/LINUX_RUNTIME_REQUIREMENTS.md 4.6-4.7) |
| Streams open | SSE progress/chat: 1 per active tab, <= 55 s windows then reconnect (~1.1 reconnects/min/tab); frames: 2-4 polls/s per open computer pane | by code | `progress_stream max_s<=55`; frame polling in `api_browser` | 140 tabs -> ~2.5 SSE reconnects/s + up to 60 frame requests/s at 15 panes: the frame path dominates request rate |
| WebSocket reconnects | 0 (no WebSocket in this build) | by code | `requirements.lock` has no websockets/wsproto | |
| Background flows | job queue (leader only), schedules, goal ticker, webinar tasks, email sequences, KB builder (`OPERATOR_KB_BUILDER=spawn`), 6-hourly backup, hourly log rotation, 30 s health timer | by code | queue alert at depth > 200 (`OPERATOR_ALERT_QUEUE`); exactly one leader (`leader.py`) | jobworker process (`OPERATOR_ROLE=jobs`) exists only in the box layout |
| Storage growth | DB ~2 MB/member/month; uploads + deliverables ~20 MB/member/month -> ~15 GB/month at 700; backups: GFS keeps 20 + 14 + 8 + 12 archives (reference archives are small; `--ks full` archives ~1.9 GB each) | (A) | `du` of a pilot workspace | voice audio 24 h retention; browser artifacts 24 h |
| Provider quotas | xAI RPM/TPM of the activated model; Meta/Google ads API per account; mail provider daily cap; Twilio per-number rate | **unknown here**; owner reads from the accounts | | |
| CPU / RAM (one host) | web 2 x ~350 MB, jobworker ~300 MB, embeddings warm-up at start, browsers 15 x 500 MB = 7.5 GB spike, STT 10 vCPU at voice spike -> 16 vCPU / 32 GB, or browsers + STT on a second host | (A) | `scripts/workers.sh status` RSS (box) | README minimum 2 vCPU / 4 GB is for the app without browsers/voice |
| Disk | 40 GB system + data; 100 GB if `--ks full` daily archives are kept locally for 14 days | (A) | `_sys_metrics.disk_free_mb`; `OPERATOR_READY_MIN_DISK_MB`=500 | |
| Network | HTML/JS bundle once per session; frames 30-80 KB JPEG x 2-4/s per pane = 1-2.5 Mbit/s per open pane; SSE negligible; AI egress small | (A) | Caddy access log bytes | 15 panes ~ 40 Mbit/s outbound |
| Queue / backpressure | AI: slot wait 40 s then labelled "AI busy"; jobs: bounded workers + queue alert; HTTP: anyio thread limiter `OPERATOR_THREADS`=120 then queueing; browser: per-member one live session, host slot queue `agentpc_queue_wait_s` 240; login: shared `login_fails.db` | by code | | at 700 concurrent connections the Windows probe saw accept-backlog overflow (section 2); Linux backlog and `LimitNOFILE=65536` untested |

### 4.1 Proposed acceptance thresholds (for owner review; none agreed)

| Measure | Proposed pass | How it is read |
|---|---|---|
| 2xx share, non-AI routes, at the spike arrival curve | >= 99.5 % (only 2xx counts; status 0 and 5xx fail) | `scripts/load_probe.py` accounting |
| p95 page read | <= 800 ms; p95 write <= 1500 ms | per-route metrics (to be added) |
| Chat TTFT p95 | <= 4 s with the real model; "AI busy" fallback rate <= 2 % of AI turns over any 10 min | smoke slice + ledger |
| Progress SSE | reconnect success 100 %; no event gaps (`seq` contiguous per member) | client log vs `task_events` |
| Frames | p95 frame fetch <= 400 ms at 15 panes; zero cross-member frame leaks (viewer-token tests) | `api_browser` timings |
| Browser sessions | started -> running within 20 s p95; `failed/runtime_unavailable` 0 on the target host | `browser_sessions` |
| Voice | not accepted until a Linux engine exists; then recognise <= 2 s p95 for a 10 s utterance | `voice_audio_turns.ms` |
| Job queue | depth < 200 sustained; leader heartbeat < 60 s at all times | `/api/owner/command/system` |
| Memory | web worker RSS plateau < 1.5 GB over 2 h; browser host RSS < 80 % of RAM at spike | `workers.sh status`, `_sys_metrics` |
| Disk | > 15 % free on every volume at the end of the run | `_sys_metrics` |
| Spend | `unknown_usd` = 0 after reconciliation; total within the ledger cap; no chain break | `python -m operator_ai.ai_ledger status` |
| Recovery | forced restart mid-run: `/readyz` 200 within 10 min, no duplicated external effect, every in-flight action held as unknown and listed | `RESTORED_FROM.json`, `browser_sessions`, `ex_actions` |

### 4.2 Statement of what was measured

The local probes in section 2 measured **HTTP transport only** (public, cheap endpoints on one Windows uvicorn process with
`OPERATOR_DISABLE_LLM=1`). They measured **no** AI capacity, **no** browser or desktop session capacity, **no** voice capacity, no
writes, no provider quotas and no multi-process Linux behaviour. The workload table above is a model; its (A) rows have not been
confirmed by any pilot data, and the AI token/latency rows are assumptions that the USD 15 smoke slice must replace before any
capacity claim is made.
