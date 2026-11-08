# Observability, alerting and incident playbooks (A15)

Status: inventory of what exists in the code at candidate `ce9851ce`, what production would need, and playbooks written against
the code's own mechanisms. **No notification of any kind was sent while writing this; no alert channel exists in the repository.**
Read from `operator_ai/app.py` (health routes, error log, metrics middleware, `/api/owner/command/system`), `operator_ai/metrics.py`,
`operator_ai/readiness.py`, `operator_ai/notifications.py`, `operator_ai/llm.py`, `operator_ai/ai_ledger.py`,
`operator_ai/global_cap.py`, `operator_ai/spend_guard.py`, `operator_ai/exec_hub.py`, `operator_ai/leader.py`,
`operator_ai/task_events.py` (via `docs/MEMBER_COMPUTER_RUNTIME.md` section 6), `operator_ai/lifecycle.py`,
`operator_ai/areas/email_send.py`, `operator_ai/connections.py`, `operator_ai/tenancy.py`, `operator_ai/goals.py`,
`operator_ai/live_ops.py`, `scripts/watchdog.sh`, `scripts/rotate_logs.sh`, `deploy/healthcheck.sh`, `deploy/Caddyfile`,
`docs/RELEASE_RUNBOOK.md` section 7.

**Update (engineering pass, 2026-11-08, not yet committed):** the request log, route p95, `errors.jsonl` rotation, budget status and
config digest now exist; each row below says what changed. Section 2.1 lists the one-line hooks still waiting in files outside that
pass, so a counter or field that depends on one is reported as not wired, not as closed. Still nothing leaves the server.

## 1. What exists today

### 1.1 Logs

| Log | Producer | Format | Redaction | Rotation |
|---|---|---|---|---|
| `DATA_DIR/logs/errors.jsonl` | `app.py` unhandled-exception handler: one JSON line per 500 (`ts, ref, method, path[:200], who (member/owner-staff), type, msg[:300], at file:line`); the user receives the `ref` | structured JSON | **no secret scrubbing of `msg`** (exception text could carry a URL or token fragment); bodies/headers never logged. **`path` is the raw path, so it can also hold an email or id** (hook H6) | **Rotated at 20 MB, 5 old files kept** (`errors.jsonl.1` to `.5`, `OPERATOR_ERROR_LOG_MB` / `OPERATOR_ERROR_LOG_FILES`) by `request_log.rotate_errors_if_large()`, run from the request middleware on every API 5xx and at most every 60 s otherwise. The write site is unchanged. `/api/ops/errors` reads the active file only |
| `DATA_DIR/logs/requests.jsonl` | `operator_ai/request_log.py` middleware, added last in `app.py` so it wraps every other user middleware: one line per request to `/api/`, `/t/`, `/mcp` | JSON lines, exactly `time, method, route, status, duration_ms, tenant, request_id` | fields come from a closed list: route is the template (`(unmatched)/api` when no route matched), method is allow-listed, tenant is an HMAC of the workspace id under a per-install key (`DATA_DIR/run/request_log.salt`, null for owner, anonymous and 401). No query string, body, cookie, token, email or member name. The id is returned as `X-Request-ID`; a client's own value is ignored. An unhandled exception's 500 is answered outside this middleware, so it has a line but no header | 20 MB, 5 old files (`OPERATOR_REQUEST_LOG_MB` / `OPERATOR_REQUEST_LOG_FILES`). A failed write costs the line, never the request (`request_log.STATS["dropped"]`, in-process only) |
| uvicorn stdout/stderr (access log on by default in `scripts/run.sh` and the systemd unit) | uvicorn | text lines | none | journald (systemd) or `data/logs/server*.log` via the box watchdog, rotated by `rotate_logs.sh` (20 MB x 5) |
| `data/logs/watchdog.log`, `backup.log`, `jobworker.log`, `venv_build.log` | bash scripts | text | none | `rotate_logs.sh` |
| Caddy access log `/var/log/caddy/operator-ai.log` | Caddy | JSON (Caddy default) | none | 20 MiB x 5 (Caddyfile) |
| `DATA_DIR/ad_safety_audit.jsonl` | `spend_guard.py` (every ad-spend request/approval/refusal/execution) | JSON lines, append-only | n/a | none; not backed up (see docs/BACKUP_RESTORE_DR.md) |
| `DATA_DIR/ai_ledger/ledger.jsonl` | `ai_ledger.py` (reserve/commit/release/unknown/reconcile/hold/note), hash-chained | JSON lines | key never written (sha256 prefix only via `supplier()`) | never rotated by design |
| `audit` table per workspace DB | many modules (`db.audit`), incl. restore holds, drill migrations | rows | | DB |
| `browser_session_history`, `task_events` (typed progress with completion-word guard and secret stripping) | `agentpc/browser_session.py`, `task_events.py` | rows | secrets/codes/query strings stripped by design | DB |
| Python `logging` | **almost unused**: 3 files import `logging`; there is no `basicConfig` and no JSON formatter; request ids exist in `requests.jsonl` only, `errors.jsonl` lines do not carry one yet (hook H6) | | `llm.redact()` (xai-/Bearer tokens, 300 chars) is applied to AI error strings only | |

### 1.2 Metrics

| Metric | Source | Exposure |
|---|---|---|
| Requests, 5xx count, error-rate %, p95 ms over a 5-minute window, per worker and aggregated | `metrics.record()` from the `_metrics_mw` middleware (every path except `/assets/`, `/static/`); snapshots `DATA_DIR/run/metrics-<pid>.json` every 10 s; `aggregate()` merges fresh (<120 s) snapshots | `GET /api/owner/command/system` (owner, `usage_admin`), owner command centre UI |
| Per-route p95 for the top 10 routes (`tiles.top_routes`: route template, samples, p95 ms; 5-minute window, merged across workers). Memory bound: 64 routes x 256 samples per worker, least recently used route dropped; the 20 busiest per worker go in the snapshot. A stream's duration is its full length, so read streaming routes accordingly | `metrics.record_route()` from the request log middleware | `GET /api/owner/command/system` JSON; no UI tile yet (`web/` unchanged) |
| Event counters `ai_slot_waits`, `ai_busy_fallbacks`, `provider_429s`, `unknown_outcome_holds` (`tiles.counters`, summed across reporting workers since each started). `null` means none recorded **or the call site is not wired**, never a measured zero | `metrics.incr()`, **no call site wired yet: hooks H1 to H4** | same JSON |
| AI budget: spent, reserved, unknown (amount and count), used %, flags at 50/80/100 %, state ACTIVE/HELD (`tiles.ai_budget`). HELD with null amounts and flags when no ledger exists or it fails its check. Read-only; with no ledger it creates no file | `ai_ledger.budget_status()` | same JSON; in-app status data only |
| Config digest (`tiles.config_digest`): sha256 over the names and non-secret values of the app's environment variables and the `config` module | `metrics.config_digest()` | same JSON; `/readyz` needs hook H5 |
| Disk free/used %, `/proc/meminfo` available (Linux only; `None` elsewhere), job queue depth (`jobs` queued/running), job workers (leader-aware), leader lock + heartbeat age (`leader.cluster()`) | `app._sys_metrics()` | same endpoint; `/readyz` |
| Backup age (newest file under `DATA_DIR/backups` or `BACKUP_DIR`), knowledge store `integrity.json` + `restore_drill.json` age, newest `restore_drill_*.json` | `metrics._backup_age_h`, `_knowledge_store`, `_restore_drill` | same endpoint |
| AI in-flight slots (`max`, `free`, `per_workspace`, `workspaces_busy`) | `llm.inflight()` | `/api/...` system status (app.py line 1233), `/api/health` includes `llm.status()` |
| AI provider state `checking | connected | degraded(kind) | out_of_credits | spend_blocked | disabled`, with background 1-token probe every 120 s while unhealthy | `llm.status()` / `_status_core()`; `_kind()` classifies 402/401/403/429/timeout | `/api/health`, `/ready` (`probe=False`), header in the UI |
| Spend ledger: health, activation ACTIVE/HELD, cap, reserved/committed/unknown USD, remaining, per-approval totals, open and unknown reservation ids, chain verification | `ai_ledger.summary()`, `ledger_status()` | `llm.status()["ledger"]`, `python -m operator_ai.ai_ledger` CLI |
| Platform daily member token cap (`OPERATOR_GLOBAL_DAILY_TOKENS`, default 60M; `global_usage.db`) | `global_cap.status()` / `over()` | app.py line 1233 |
| Login throttling counters (`DATA_DIR/run/login_fails.db`, shared across workers) | `auth.py` | not exposed as a metric |
| Media caps (images 50/day server, 20/day member; video USD 1/day, 3 clips/member) | `xai_image_usage.json`, `xai_video_usage.json` | not exposed as a metric |

### 1.3 Alerts (all in-app; none leave the server)

| Alert | Rule (`metrics.LIMITS`, env-tunable) | Where it is shown |
|---|---|---|
| red `errors` | error rate > `OPERATOR_ALERT_ERR_PCT` (2 %) with >= 20 requests in 5 min | owner command centre only |
| amber `latency` | p95 > `OPERATOR_ALERT_P95_MS` (5000) with >= 20 requests | same |
| amber `queue` | queue depth > `OPERATOR_ALERT_QUEUE` (200) | same |
| red `workers` | no leader lock held; leader heartbeat missing or > 60 s; leader without job workers | same |
| red `disk`, amber `memory` | free < `OPERATOR_ALERT_DISK_MB` (2000); available < `OPERATOR_ALERT_MEM_MB` (1500) | same |
| amber `backup` | none found, or age > `OPERATOR_ALERT_BACKUP_H` (26) | same |
| knowledge dataset/store integrity (red on fail, amber when unchecked > 50 h; drill missing/failed/> 8 d) | files under the store | same |
| amber/red `restore_drill` | no drill, failed, or > 8 days | same |
| amber `ai_budget` at 50 % and 80 %, red at 100 % of the ceiling (spent + reserved + unknown); amber `ai_unknown` when any unknown outcome is held; red `ai_ledger` when the ledger exists but fails its check. A missing ledger shows HELD in the tile and raises no alert | `ai_ledger.budget_status()` (fixed thresholds) | same |
| In-app notification bell (`notifications.add`): per user JSON under `agent_memory/notifications/`, 60 kept | product events (browser `login_required`, approvals) | member/owner UI |
| Liveness restart | `deploy/healthcheck.sh --restart` (systemd timer) or `scripts/watchdog.sh`: 4 consecutive missed `/health` -> restart; frozen-process fast path on the box | no human is told |

Explicitly absent: email, SMS, Slack, pager, webhook or any outbound alert; on-call rota; incident record. `docs/RELEASE_RUNBOOK.md`
section 7 lists the proposed thresholds and says "Builder wires the channel"; that wiring does not exist in the repository.

## 2. What production needs and does not have (engineering list)

| Need | Today | Gap |
|---|---|---|
| Redacted structured request logs with a request id, workspace id, user class, status, latency, upstream (AI/provider) timings | `requests.jsonl` (see 1.1): one redacted line per API request with route template, status, latency, tenant hash and a request id also returned as a header | **Closed for the request log.** Fields are closed-list, so no scrubber was needed there. Still open: user class and upstream timings are not in the line; `errors.jsonl` is not scrubbed and its `ref` is not linked to a request id (hook H6) |
| Latency per route class (chat stream time-to-first-token, frame fetch, progress stream), not a single global p95 | aggregate p95 plus per-route p95 for the top routes (`tiles.top_routes`) | **Per-route p95 closed.** Still `missing: TTFT recorded in api_agent streaming` |
| Queue metrics: job queue depth exists; AI slot wait time, "AI busy" fallback count, per-workspace slot saturation, browser session queue (`agentpc_queue_wait_s`) | depth; `llm.inflight()` snapshot; `ai_slot_waits` and `ai_busy_fallbacks` counters exported in `/api/owner/command/system` | **Counters exist, not wired: hooks H1 and H2 in `llm.py`.** Still `missing: per-workspace slot saturation, browser session queue` |
| Provider failure metrics: 429/5xx/timeouts per provider (xAI, Meta, Google, mail, Twilio), `unknown` outcome counts | `llm._ST` keeps only the last error kind; AI ledger unknowns are now counted in `tiles.ai_budget.unknown_count`; `provider_429s` and `unknown_outcome_holds` counters exist | **AI ledger unknown count closed. Counters not wired: hooks H3 and H4.** Still `missing: per-provider split, 5xx and timeout counts` (the 429 counter is one number across providers) |
| Budget alerts: 50 % / 80 % of cap, any `unknown` ledger entry, chain break, daily platform cap reached, media caps hit | `ai_ledger.budget_status()` with flags at 50/80/100 %, in-app alerts for thresholds, any unknown and a failed chain (1.2, 1.3). The spend gate is unchanged | **Closed for the AI ledger, in-app only.** Still `missing: daily platform cap and media cap alerts from global_cap.status()` |
| Worker/session health: per-worker RSS/CPU, restart count, browser/desktop sessions live per process, orphaned sessions marked `runtime_lost_restart` | `scripts/workers.sh status` (box only); `browser_sessions` rows exist | `missing: needs a sessions tile (live/paused/failed last hour) and worker RSS in _sys_metrics` |
| Disk: data volume, backup volume and knowledge store volume separately; growth rate | one `disk_usage(DATA_DIR)` | `missing: needs per-volume rows (DATA_DIR, BACKUP_DIR, KNOWLEDGE_STORE, voice_audio, member_browser profiles)` |
| Mail bounce/complaint signals | `lifecycle.record_event(..., "bounced"/"complained")` suppresses recipients; `email_send.py` reads IMAP/provider bounce lists | no rate, no alert, no sender-reputation view: `missing: needs bounce/complaint rates per sending identity and an alert threshold` |
| Backup alerts beyond age: last `verify` exit code, off-site copy success/age, `rehearse` result | age only | `missing: needs offsite_backup.sh to write a status file that metrics reads, and the rehearsal report age as a tile` |
| On-call / incident ownership | none | owner decision: who is paged, through what, with what stop authority (`docs/RELEASE_RUNBOOK.md` section 4 names "the stop authority named in the pilot approval") |
| Rollback that distinguishes app / config / schema / data / external effects | `docs/RELEASE_RUNBOOK.md` section 4 covers code revert and data restore; config snapshot is names-only; migrations are additive at first use with one rollback copy (`drill_cards_bak_member_key`); external effects are held `unknown` by `hold_inflight` | **(a) `metrics.config_digest()` exists and is in `tiles.config_digest`; `/readyz` needs hook H5.** Rotating a secret does not change it; adding or removing a secret's name does; the worker port and role, the build identity and `XAI_API_KEY` (written into the environment at runtime by `llm._load_key`) are left out so all workers of one release agree. `missing: needs (b) a per-DB list of `_schema_version` deltas between two archives (restore.sh --check prints one side only), (c) a reconciliation worklist endpoint for held unknown rows after a restore` |
| Outbound alert channel | none | owner decision + `missing: needs a small notifier (email via the already-configured sender, or webhook) fed by metrics.system()["alerts"] with de-duplication` |
| Log shipping / retention policy | local files, 20 MB x 5 | owner decision (where, how long; member-data privacy) |

### 2.1 One-line hooks still needed (files outside the observability pass)

Each is behaviour-free: `metrics.incr` ignores unknown names and takes only a short lock. Line numbers are as of this pass.

| Hook | File and place | Line to add |
|---|---|---|
| H1 slot waits | `operator_ai/llm.py:249`, just before `return self` in `_slot.__enter__` | `if time.time() - (deadline - SLOT_WAIT) > 0.05: metrics.incr("ai_slot_waits")` |
| H2 busy fallbacks | `operator_ai/llm.py:240`, `:245`, `:248`: three raise sites, so no single call site | `metrics.incr("ai_busy_fallbacks")` before each `raise LLMError(...)` |
| H3 provider 429s | xAI: one place, `operator_ai/ai_ledger.py:992` in `failed()`, above `if http_status in NEVER_BILLED_HTTP:` (`llm.py:308` and `:360` both pass through it). Other providers: `operator_ai/exec_hub.py:306` | `if http_status == 429: metrics.incr("provider_429s")`. `failed()` sits in the settlement path, so it was left for an explicit decision |
| H4 unknown holds | `operator_ai/exec_hub.py:579`, after the `UPDATE ... status='unknown'`. AI ledger unknowns need no hook (`tiles.ai_budget.unknown_count`) | `metrics.incr("unknown_outcome_holds")` |
| H5 readiness digest | `operator_ai/readiness.py:370`, after `cfg = configuration(); cand = candidate()` | `from . import metrics; cfg["config_digest"] = metrics.config_digest()["digest"]` (digest only: `/readyz` is a public probe) |
| H6 errors.jsonl content (optional) | `operator_ai/app.py:283` and `:285` | Not built. `path` and `msg` are still unscrubbed, and a line has `ref` but no request id. Needs a scrubber and the id on the scope; say if wanted |

The UI shows the new alerts already (the alert list is generic). New tiles are in the JSON only: showing them needs a change in `web/src/views/OwnerCommand.tsx`.

## 3. Playbooks (written against existing mechanisms; every command exists)

Conventions: record every step with time and operator name in the incident note; never claim a notification was sent unless the
channel in section 2 exists; prefer read-only commands first.

### 3.1 Key or account revocation (xAI key, a vault connection, a member account)

1. **xAI key compromised or revoked**: remove/replace `XAI_API_KEY` in `deploy/.env` (or the 0600 file named by
   `OPERATOR_SECRETS_FILE`); `systemctl restart operator-ai` (key is read at start by `llm._load_key()`). Confirm
   `curl -fsS https://$OPERATOR_DOMAIN/api/health` shows `ai.state` `checking` then `connected`, or `disabled` if deliberately off.
   The ledger does not need a reset: a new key is a new `supplier()` fingerprint; the activation record binds provider and model, not the key.
   If spend must stop entirely: remove the key or set `OPERATOR_DISABLE_LLM=1` and restart. **`python -m operator_ai.ai_ledger hold "<reason>"` now exists but does not stop spend:** it appends a `hold` entry to the chain as a record, and the gate (`check()`, driven by `health()` and `activation()`) does not read hold entries. An earlier version of this page said chargeable calls are denied after a hold; the code never did that, and a test now pins the actual behaviour. The command prints `"stops_spend": false`. Making a hold deny calls would be a spend gate change: owner decision. Moving the activation file (named by `OPERATOR_AI_LEDGER_ACTIVATION`) away does stop new spend without a restart: the gate reads that file on every check and denies with `not_activated`.
2. **Vault connection (Meta, Google, GHL, Twilio, ...) revoked at the provider**: in the owner UI remove or re-enter the connection
   (`connections.py` stores fields in `vault.bin`); running sequences re-check the connection generation at the moment they act
   (`exec_hub` `conn_gen`/`conn_account`), so a changed account **stops** the step instead of acting on the new one. Browser sessions
   bound to that connection move to `failed / connection_revoked`. Verify with `scripts/preflight_live.py --json` (set / not set only).
3. **Live switches**: `scripts/tenant_admin.py switch <tenant> meta|calendar off` (OFF never needs the approval text).
4. **Member or workspace account**: `tenancy.suspend(tid)` (via the owner UI or `scripts/tenant_admin.py`, see its usage) sets
   `status='suspended'`; sign-out everywhere by clearing that workspace's sessions (`db.sessions_changed` cache) - `missing: needs a
   scripts/ command for "sign out every session of workspace X"`. Rotate `DATA_DIR/run/viewer_token.key` only if viewer tokens are
   suspected: deleting it invalidates every open frame viewer (file is recreated on first use).
5. Write the incident note: what was revoked, when, which ledger/audit rows show use after the suspected time
   (`sqlite3 <db> "SELECT ts,actor,action,target FROM audit WHERE ts> <epoch> ORDER BY ts"`).

### 3.2 Tenant isolation incident (a member saw or changed another workspace's data)

1. Freeze: `spend_guard` kill switch for ad writes (owner UI; `spend_guard.frozen()` is read on every check); suspend the affected
   workspaces (`tenancy.suspend`); do **not** restart (in-memory evidence: metrics snapshots, browser session registry).
2. Capture: `scripts/backup.sh` immediately (consistent online copy of every DB); copy `DATA_DIR/logs/errors.jsonl*` and `requests.jsonl*` (both rotate), Caddy access log
   and the uvicorn access log for the window; note `/readyz` `candidate.sha`.
3. Determine the path: `tests/test_tenant_isolation_matrix.py` is the canary-based crawler of every route; run it against the
   candidate SHA on a scratch checkout (not on the live data dir) to confirm whether the route leaks in code or whether the data was
   mis-bound (`tenants/<id>/` vs owner DB; `db.is_tenant_db()`).
4. Decide with the owner: rollback the code (section 4 of the runbook) or restore data for the affected workspaces (`restore.sh`
   restores **all** files of the archive; per-workspace restore is `missing: needs a --only tenants/<id> option in state_backup.restore`).
5. Member communication is the owner's decision; nothing in the app sends it.

### 3.3 Failed stream or event delivery (chat SSE, progress SSE, browser frames)

1. Confirm scope: `curl -N -H "Cookie: opai_session=..." https://$OPERATOR_DOMAIN/api/progress/stream?max_s=5` should return
   `retry: 2000` then `: keep-alive` lines; `GET /api/progress/events?after=0` must return the same events (polling is the fallback the
   chat UI already uses). If polling works and SSE does not, the proxy buffers or times out: check Caddy `read_timeout 300s` and that
   `X-Accel-Buffering: no` reaches the client; Caddy needs no extra config, other proxies may.
2. Frames: `GET /api/browser/sessions/{sid}/frame` with `X-Viewer-Token`: 401/403 = token expired (90 s) or another sign-in;
   503 `worker_elsewhere` = the owning web process is unreachable (multi-process). Check `browser_sessions.worker_url` for the sid and
   whether that process answers `/health`.
3. Lost events after a restart: `task_events` are durable rows with per-member `seq`; a client resends `Last-Event-ID`/`after` and
   gets only newer rows. A browser/desktop session cannot survive a restart: expect `failed / runtime_lost_restart` and one
   `outcome_unknown` for an in-flight action; nothing is replayed. Tell the member to start again; do not re-run the step by hand
   without checking the provider.
4. If `/health` answers but everything else is slow: thread limiter `OPERATOR_THREADS` (120) saturated or SQLite lock contention;
   `/api/owner/command/system` p95 and `queue_depth`; `scripts/workers.sh status` RSS per port (box). Restart only after the 4-miss policy.

### 3.4 Failed migration (a module's first-use `ALTER TABLE` / rename fails, or a start refuses)

1. Symptom: 500s with `ref`s in `errors.jsonl` naming the module, or `/readyz` 503 `reasons`. There is no separate migration command;
   migrations run at first use per workspace DB (`docs/RELEASE_RUNBOOK.md` section 3).
2. Stop the app (`systemctl stop operator-ai`); back up (`scripts/backup.sh`); `scripts/restore.sh <archive> --check` prints every
   DB's `user_version`, `_schema_version` and table count so the half-migrated DB can be identified.
3. `drill_cards`: the migration keeps `drill_cards_bak_member_key` in each touched DB; the exact SQL to put it back is in the runbook
   section 4 step 2. Every other change is additive and ignored by older code: a code rollback needs no schema rollback.
4. If a DB is corrupt (`PRAGMA integrity_check` != ok), restore the pre-release archive into **an empty data dir** first and compare
   (`rehearse`), then restore for real with the app stopped. Held in-flight rows (`RESTORED_FROM.json`) must be reconciled by read-back.
5. Start, `deploy/healthcheck.sh --ready`, open each area once (or `scripts/restore_drill.py`), record the `schemas` delta.

### 3.5 Provider outage (xAI, Meta/Google ads, mail, Twilio, Telegram)

1. **AI**: `llm.status()` moves to `degraded (timeout|rate_limit|error)` or `out_of_credits (402)` and probes every 120 s; callers fall
   back to labelled rules/replayed answers ("AI busy"/"AI offline"), never silence. Watch `remaining_usd`, `unknown_usd` and `open`
   reservations in `ledger_status()`: a timeout after the request left is recorded as **unknown** and counts against the cap until a
   human reconciles it with provider evidence (`python -m operator_ai.ai_ledger pending`, then `... reconcile <rid> <usd> "<evidence>"`). Do not "free" it. If the outage persists, stop new spend by removing the key or `OPERATOR_DISABLE_LLM=1` (the CLI `hold` only records a note, see 3.1).
2. **Ads / external writes**: `exec_hub` marks requests whose answer never came as `unknown` (no automatic retry; `reconcile()` only
   reads back); `spend_guard` marks `executing` requests whose worker is gone as `interrupted`. Before any manual retry, read back the
   provider (campaign/budget state) and record the result in the request row.
3. **Mail**: sequences re-check suppression (`lifecycle.SUPPRESSING`: opted_out/bounced/complained/revoked/never_contact) at send
   time; an SMTP outage leaves steps `sending`/queued. Do not hand-resend; let the worker resume. `missing: needs a visible count of
   steps waiting on the provider.`
4. Communicate the degraded state in the UI (already automatic for AI via the header label); owner decides on member messaging.
5. After recovery: `python -m operator_ai.ai_ledger` summary (reconcile unknowns), check `browser_sessions` for `paused`/`failed`
   rows from the window, and append the incident note with start/end times from `errors.jsonl*`, `requests.jsonl*` and the Caddy log.

## 4. Minimal production monitoring plan proposed for owner review (not implemented)

| Signal | Threshold (proposed) | Source available today | Delivery (owner decision) |
|---|---|---|---|
| `/health` misses | 4 consecutive (existing restart) + page a human on the 2nd restart in 30 min | `deploy/healthcheck.sh`, `watchdog.log` | none exists |
| 5xx share | > 1 % over 5 min with >= 50 requests | `metrics.aggregate()` | none exists |
| p95 | > 3000 ms per route class (chat stream TTFT > 5 s) | `tiles.top_routes` per route; TTFT missing | none exists |
| AI spend | 50 %, 80 %, 100 % of `cap_usd`; any `unknown` > 0; chain not ok | `ai_ledger.budget_status()`, in-app alerts exist | none exists outside the app |
| Daily member tokens | 80 % of `OPERATOR_GLOBAL_DAILY_TOKENS` | `global_cap.status()` | none exists |
| Backups | newest archive > 13 h (2 x timer); `verify` != 0; off-site age > 26 h; `rehearsal.json.ok` false | files | none exists |
| Disk | < 15 % free on data, backups, store volumes | `_sys_metrics` (data only) | none exists |
| Workers | leader heartbeat > 60 s; job workers 0; any web process RSS > 1.5 GB | `leader.cluster()`, `workers.sh status` | none exists |
| Sessions | browser/desktop `failed` > 20 % of started in 1 h; `worker_elsewhere` 503s > 0 | `browser_sessions` | none exists |
| Mail | bounce rate > 2 % or complaint > 0.1 % per day per sender | `lifecycle` events | none exists |

## Hooks applied 2026-11-08
H1 slot waits, H2 busy fallbacks (`llm.py`), H3 provider 429s (`exec_hub.py`, `ai_ledger.failed`), H4 unknown holds (`exec_hub.py`) and H5 the readiness digest (`readiness.py`) are in. Each counter is wrapped so it can't change a call's outcome. `ai_ledger.hold()` stays informational: making it deny calls is a spend-gate change that also needs a release path, left for Builder's review; to stop spend, move the activation record away.
