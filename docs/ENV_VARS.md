# Environment variables

Every environment variable read in `operator_ai/` and `scripts/`: its name, the default the code uses when it is unset, and what it is
for. `tests/test_audit_596_infra.py::test_env_vars_documented_and_test_switches_block_ready` scans the code for reads
(`os.environ[...]`, `os.environ.get`, `os.getenv`, the `_env(...)` helpers, and `${NAME:-default}` in the shell scripts) and fails when
a name is missing from this file, so a new variable is added here in the same change that adds it.

How to read the tables:

- **Default** is what the code does with the variable unset. "unset" means there is no default: the feature is off, or the value is
  simply absent. A default written as `<repo>/...` or `<data>/...` is relative to the checkout or to `OPERATOR_DATA_DIR`.
- Values are never listed here. Secrets (keys, tokens, passwords) are marked **secret**: set them in the host's environment (Render) or
  in the secrets file, never in the repository.
- `deploy/.env.template` is the Shape A (systemd) starting set; `docs/DEPLOYMENT_LINUX.md` section 2 compares Shape A, Docker Compose and
  the code defaults for the deployment paths.

## 1. Must be right in production

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_ENV` | unset (development) | `production`, `prod` or `live` turns production on (`live_ops.production()`): development / seed / simulate routes answer 403, cookies are secure, password hashing is at full strength, `/readyz` adds its production checks, and anonymous `/api/health` answers `{"ok": true}` only. |
| `OPERATOR_SECRET_KEY` | unset | **secret**, required for Google sign-in. Signs the sign-in state cookie (`google_signin._sign`). There is no fallback: without it Google sign-in is off (button hidden, start route answers "off"). Any long random value; changing it only invalidates sign-ins in progress. |
| `OPERATOR_ALLOWED_ORIGINS` | unset | Comma-separated extra origins (scheme://host) accepted by the member-computer viewer's origin check for cookie-authenticated requests (`agentpc/viewer_auth.py`), next to the app's own origin. The CSRF guard's allowed origins are fixed in code (`csrf_guard.ALLOWED_ORIGINS`: mbangai.com and www). Leave unset unless the app is served from a second origin. |
| `OPERATOR_ALLOWED_HOSTS` | `` (empty) | Comma-separated hosts the app is served on besides `OPERATOR_PUBLIC_URL`. Used to recognise the www / bare-domain twin for Google sign-in. |
| `OPERATOR_DRAFT_PREVIEW_OPEN` | unset | Test switch: `1` lets anyone open a draft page preview without signing in (the offline suite sets it). Must never be set in production: `/ready` answers 503 (`test_switch_on`) while it is on with `OPERATOR_ENV=production`. |
| `OPERATOR_LLM_STUB` | unset | Load-test switch: `1` answers every model call locally with a canned reply (staging only). Must never be set in production: `/ready` answers 503 (`test_switch_on`) while it is on with `OPERATOR_ENV=production`. |
| `OPERATOR_LLM_STUB_MS` | `1500` | Simulated provider latency in ms for the load-test stub above. |
| `OPERATOR_PUBLIC_URL` | `` (empty) | The public https origin of the app. Builds the Google redirect URI and mail links; an https value also makes cookies secure. |
| `OPERATOR_COOKIE_SECURE` | `0` | `1` sends session cookies over HTTPS only. Must be 1 when hosted. |
| `OPERATOR_PUBLIC_EDGE` | unset | `1` marks this process as the public host when it is not on Render: short probe bodies, no API docs, provider keys from the environment only. |
| `OPERATOR_PUBLIC_DOCS` | unset | `1` re-opens `/docs`, `/redoc` and `/openapi.json` on the public host (404 otherwise). |
| `OPERATOR_HSTS_INCLUDE_SUBDOMAINS` | unset | `1` / `true` adds `includeSubDomains` to the HSTS header. Off until every subdomain is on HTTPS. |
| `OPERATOR_DATA_DIR` | `<repo>/data` | Where all state lives: databases, logs, index and pack caches, uploads, ledger. On Render the persistent disk. |
| `OPERATOR_BACKUP_DIR` | `<repo>/backups` | Where backups are written (`scripts/backup.sh`, upkeep, restore drill). |
| `OPERATOR_KNOWLEDGE_STORE` | `<repo>/data/knowledge_store` | The permanent knowledge store the app reads its course, SOP and KB material from (read-only to the app). |
| `OPERATOR_PORT` | `8850` | Port uvicorn binds; also read by the health check and the box scripts. |
| `OPERATOR_BUILD_SHA` | unset | Release commit for `/health`, `/healthz` and `/readyz` when the deployed tree has no git (the Docker image). |
| `OPERATOR_BUILD_STAMP` | unset | Free-text build stamp used to identify the candidate when there is no commit (else a `BUILD_STAMP` file). |
| `OPERATOR_SECRETS_FILE` | `/etc/operator-ai/secrets.env` | Optional file holding `XAI_API_KEY=...` and other keys (mode 600). Not read on the public host unless set on purpose. |
| `OPERATOR_SECRETS_FILE_OFF` | unset | `1` never reads the secrets file anywhere (keys from the environment only). |
| `XAI_API_KEY` | `` (empty) | **secret**. The model provider key. Unset (and no secrets file) means AI is off and saved answers are replayed. |
| `OPERATOR_DISABLE_LLM` | `` (empty) | `1` turns every model call off (the offline test suite and rules-only running). |
| `OPERATOR_SUPPORT_EMAIL` | unset | Support address shown to members; launch readiness reports it missing. |

## 2. Health, readiness and process lifecycle

| Variable | Default | Purpose |
|---|---|---|
| `THROTTLE_MIN_FREE_MB` | `2048` | The box's minimum-free number. Long ingest loops pause while free memory is below it (`throttle.py`, `scripts/throttle.sh`). When set, it is also the free-disk floor for `/ready`: below it in the data directory `/ready` answers 503 `storage_low` (unset: `OPERATOR_READY_MIN_DISK_MB`). |
| `THROTTLE_MAX_LOAD` | 1.5 x CPU count | Long ingest loops pause while the 1-minute load is above this. |
| `OPERATOR_READY_MIN_DISK_MB` | `500` | `/readyz` is 503 below this much free disk in the data directory; also the `/ready` floor when `THROTTLE_MIN_FREE_MB` is unset. |
| `OPERATOR_READY_MIN_MEM_MB` | `300` | `/readyz` is 503 below this much available memory (not measured on Windows). |
| `OPERATOR_STORAGE_FULL_MB` | `16` | Below this much free disk the data directory counts as full: POST / PUT / PATCH requests answer 507 "storage full" before writing (`storage_guard.py`). |
| `OPERATOR_INDEX_BACKGROUND` | unset | `1` builds the knowledge index on a thread at start (port opens first, `/ready` 503 "building index"); `0` keeps the blocking start. Unset: on in production, including Render. On Render the service Health Check Path is `/ready`, so the previous instance keeps the traffic until the build finishes. |
| `OPERATOR_INDEX_BUILD_MAX_S` | `600` | Wall-clock ceiling for the startup index build. A build that finishes after this many seconds is marked failed so `/ready` does not stay on "building index" forever. |
| `OPERATOR_READY_NO_GIT` | unset | `1` skips `git rev-parse` when identifying the running candidate (tests, images without git). |
| `OPERATOR_PROBE_MAX_AGE_S` | `600` | A cached `/ready` or `/readyz` answer older than this whose refresh is not returning is answered 503 "stale". |
| `OPERATOR_KB_BUILDER` | `spawn` | `off` stops a worker from starting `scripts/kb_pack.py` for a new KB signature or missing embeddings. The builder it starts is ended when the app stops. |
| `OPERATOR_KB_PACK` | `1` | `0` turns the shared memory-mapped index pack off (each worker holds its own heap index). |
| `OPERATOR_KB_PACK_PATH` | unset | Proof runs only: open one existing built pack directory as-is and never rebuild. Leave unset on a serving deploy. |
| `OPERATOR_KB_INLINE_MAX` | `20000` | Corpora up to this many chunks are packed and embedded inside the worker; larger ones go to the separate builder. |
| `OPERATOR_KB_BLOCKED` | `0` | `1` scores with the packed index's full block bitmap (default: the bitmap is only a pre-filter). |
| `OPERATOR_INDEX_MIGRATE` | `1` | `0` reads a legacy pickle index in memory only; nothing is converted or renamed. |
| `OPERATOR_TENANT_IX_MAX` | `256` | How many member-workspace indexes are kept in memory at once. |
| `OPERATOR_TURN_LEDGER` | `on` | The check that every figure, action and "you told me" in a reply is backed by this turn's evidence. `shadow` records what it would change and changes nothing, `off` switches it off (`turn_evidence.py`). |
| `OPERATOR_ROLE` | unset (`all`) | Process role in the multi-process layout: `all`, `web` or `jobs` (`jobworker.py` sets `jobs`). |
| `OPERATOR_LEADER` | `auto` | `off` disables leader election (a single process does the background work regardless). |
| `OPERATOR_LEADER_HB_S` | `15` | Seconds between the leader's heartbeat writes. |
| `OPERATOR_LEADER_HB_STALE_S` | `60` | A leader heartbeat older than this is stale (followers report 0 job workers). |
| `OPERATOR_LEADER_RETRY_S` | `10` | How often a follower retries taking the leader lock. |
| `OPERATOR_WEB_FALLBACK_S` | `90` | A web process takes over background work after the job worker has been gone this long. |
| `OPERATOR_THREADS` | `120` | Worker threads for sync endpoints (anyio's default is 40). |
| `OPERATOR_JOB_STALE_S` | `2700` | A running job with no progress for this long is treated as lost and retried or failed. |
| `OPERATOR_RUN_STALE_S` | `1800` | A chat run still marked running after this many seconds is settled as an error so the page stops polling. |
| `OPERATOR_UPKEEP` | `1` | `0` turns the in-app daily backup, weekly restore drill and store verify loop off. |
| `OPERATOR_UPKEEP_FIRST_S` | `600` | Delay before the first upkeep run after a start. |
| `OPERATOR_UPKEEP_KEEP` | `7` | How many upkeep backups are kept. |
| `OPERATOR_AGENT_SCHEDULES` | `1` | `0` does not start the schedule, goal and ops timer loops in this process. |
| `OPERATOR_FLOWS_WORKER` | `1` | `0` does not start the automation flows worker loop. |
| `OPERATOR_FLOWS_WORKER_S` | `60` | Seconds between flows worker ticks. |
| `OPERATOR_SESSION_CACHE_S` | `5` | Seconds a session check is cached in each worker (cleared on any sign-out). |
| `OPERATOR_SESSION_DAYS` | `30` | Sign-in lifetime in days. |
| `OPERATOR_PW_ITERATIONS` | unset (600,000) | Password hash iterations. Lower values are honoured only outside production (fast tests). |
| `RENDER` | unset | Set by Render. Marks the public host (short probe bodies, env-only keys, boot warm-up of the probes). |
| `RENDER_GIT_COMMIT` | unset | Set by Render on each deploy: the commit reported by `/health` when the image has no git. `SOURCE_COMMIT` and `GIT_COMMIT` are read the same way. |
| `RENDER_EXTERNAL_HOSTNAME` | unset | Set by Render: the default CNAME target for members' custom domains. |
| `PYTEST_CURRENT_TEST` | unset | Set by pytest. Background probes, sweepers and brand fetches do not start under a test. |
| `OPERATOR_TEST` | unset | Truthy marks a test process for the live-data guard (it refuses to touch live data). |
| `OPERATOR_EVAL` | unset | Truthy marks an evaluation process for the live-data guard. |
| `OPERATOR_LIVE_ROOT` | unset | Root whose `data/` is the protected live state (live-data guard). Production only. |
| `OPERATOR_LIVE_DATA_DIRS` | `` (empty) | Extra protected live data directories, separated by the OS path separator. |

## 3. Logging, alerts and limits

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_REQUEST_LOG_MB` | `20` | Size at which `requests.jsonl` rotates. |
| `OPERATOR_REQUEST_LOG_FILES` | `5` | How many rotated request logs are kept. |
| `OPERATOR_ERROR_LOG_MB` | `20` | Size at which `errors.jsonl` rotates. |
| `OPERATOR_ERROR_LOG_FILES` | `5` | How many rotated error logs are kept. |
| `OPERATOR_LOG_DIR` | `<repo>/data/logs` | Log directory for `scripts/ensure_venv.sh` (the app always writes under the data directory). |
| `OPERATOR_LOG_MAX_MB` | `20` | `scripts/rotate_logs.sh`: size at which a service log is rotated. |
| `OPERATOR_LOG_KEEP` | `5` | `scripts/rotate_logs.sh`: rotated copies kept. |
| `OPERATOR_SENTRY_DSN` | unset | **secret**. Turns error reporting to Sentry on (scrubbed, no bodies). `SENTRY_DSN` is read as an alias. |
| `SENTRY_DSN` | unset | **secret**. Alias of `OPERATOR_SENTRY_DSN`. |
| `OPERATOR_ALERT_WEBHOOK` | unset | **secret**. Webhook URL for push alerts (disk, memory, queue, errors, backup age). Off when unset. |
| `OPERATOR_ALERT_EMAIL` | unset | Address for the same alerts by mail. Off when unset. |
| `OPERATOR_ALERT_EVERY_S` | unset (300) | Seconds between alert checks (minimum 60). |
| `OPERATOR_ALERT_COOLDOWN_MIN` | unset (60) | Minutes before the same alert is sent again (minimum 5). |
| `OPERATOR_ALERT_DISK_MB` | `2000` | Alert when free disk drops below this. |
| `OPERATOR_ALERT_MEM_MB` | `1500` | Alert when available memory drops below this. |
| `OPERATOR_ALERT_QUEUE` | `200` | Alert when the job queue is deeper than this. |
| `OPERATOR_ALERT_ERR_PCT` | `2` | Alert when the error rate in percent is above this. |
| `OPERATOR_ALERT_P95_MS` | `5000` | Alert when the p95 response time in ms is above this. |
| `OPERATOR_ALERT_BACKUP_H` | `26` | Alert when the newest backup is older than this many hours. |
| `OPERATOR_LOGIN_FAILS_PER_USER` | `8` | Wrong passwords for one account before it is locked for a while. |
| `OPERATOR_LOGIN_FAILS_PER_IP` | `20` | Wrong passwords from one address before it is locked for a while. |
| `OPERATOR_LOGIN_FAILS_HARD_PER_USER` | `40` | Wrong passwords for one account from anywhere before every new device is locked (spread-out guessing). |
| `OPERATOR_LOGIN_LOCK_ALERT_IPS` | `3` | Alert the owner once this many addresses are locked out at the same time. |
| `OPERATOR_TRUST_PROXY` | unset | `1` trusts `X-Forwarded-*` headers when building OAuth redirect URLs. |
| `OPERATOR_TRUSTED_PROXY_HOPS` | unset | How many proxy hops to trust when reading the client address from `X-Forwarded-For`. |
| `OPERATOR_CLIENT_IP_HEADER` | unset | Name of a header that carries the real client address (set by a trusted edge). |
| `OPERATOR_GLOBAL_DAILY_TOKENS` | `` (empty) | Platform-wide daily token ceiling for members' AI use; empty uses the built-in value, `off` removes it. |
| `OPERATOR_MEMBER_AI_BUDGET` | `500000` | Token budget given to a new member workspace. |
| `OPERATOR_CREDIT_STATE_TTL` | `3` | Seconds a workspace's credit state is cached. |
| `OPERATOR_SAMPLE_BUILD_TTL_H` | `24` | Hours a visitor's builds in the shared sample workspace are kept. |
| `OPERATOR_WIDGET_SESSIONS_PER_DAY` | `500` | New website-chat visitor sessions allowed per workspace key per 24 hours. |
| `OPERATOR_WIDGET_SESSION_TTL_DAYS` | `30` | An idle website-chat visitor session is purged after this many days. |
| `OPERATOR_SUGGESTED_LEAD_DAYS` | unset (90) | Days a suggested lead stays in the suggestions list. |
| `OPERATOR_ERASE_SALT` | `` (empty) | **secret**. Salt for the hashes kept as proof of an erasure request. |

## 4. Model, AI spend and answer behaviour

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_LLM_MODEL` | `grok-4.20-0309-non-reasoning` | The main text model. |
| `OPERATOR_FAST_MODEL` | `grok-4.20-0309-non-reasoning` | Model for short questions (lowest first-token latency). |
| `OPERATOR_LLM_BACKUP_MODEL` | `grok-4` | Second model on the same key, used when the main one is gone or rate limited; empty turns it off. |
| `OPERATOR_VISION_MODEL` | the main model | Model used when a message carries an image. |
| `OPERATOR_LLM_TIMEOUT` | `75` | Seconds before one model call is given up. |
| `OPERATOR_LLM_MAX_INFLIGHT` | `32` | Model calls in flight at once across the process. |
| `OPERATOR_LLM_PER_WORKSPACE` | `3` | Model calls in flight at once for one workspace. |
| `OPERATOR_LLM_SLOT_WAIT` | `40` | Seconds a call waits for a free slot before answering "busy". |
| `OPERATOR_LLM_STREAM_TRIES` | `2` | Attempts for a streamed call that fails before its first token. |
| `OPERATOR_LLM_STREAM_BACKOFF_S` | `1.5` | Seconds between those attempts. |
| `OPERATOR_LLM_CACHE` | `` (empty) | Directory of saved model answers to replay (evaluation and offline runs). |
| `OPERATOR_LLM_CACHE_ONLY` | unset | `1` replays saved answers only; no real model call is made or billed. |
| `OPERATOR_NO_REPLAY` | unset | `1` never replays a saved answer for a repeated question. |
| `OPERATOR_SUPPLIER_RECHECK_S` | `30` | Minimum seconds between on-demand key checks after a failure. |
| `OPERATOR_SUPPLIER_RECHECK_MIN_S` | `1` | Shortest wait, in seconds, before chat retries the AI supplier after one failed call (so one hiccup never pauses AI writing for minutes). |
| `OPERATOR_CONNECTION_TEST_DEADLINE_S` | `20` | A connector's Test button gives up after this many seconds and shows a plain "timed out" reason instead of hanging. |
| `OPERATOR_CONNECTOR_HEALTH` | `1` | Phase H switch. `1`: a connector card says Connected only after a real read-only call passed, a known-bad login stops a job up front, and connections are re-checked on a schedule. `0`: behaves as before Phase H. |
| `OPERATOR_CONNECTOR_RECHECK_S` | `21600` | Seconds between scheduled read-only checks of a healthy connection (hosted server only). |
| `OPERATOR_CONNECTOR_RETRY_S` | `1800` | Seconds before a connection that hit a provider-side problem is checked again. |
| `OPERATOR_CONNECTOR_READBACK` | `1` | Phase H switch. `1`: after a live write the result is read back from the provider before chat says it is done (with a link); an answer with no id is held as unknown. `0`: old wording, no read-back. |
| `OPERATOR_AI_DAILY_CAP_USD` | `1.00` | Ceiling in USD per UTC day for the standing member AI approval. |
| `OPERATOR_AI_TENANT_DAILY_CAP_USD` | `0.25` | The same ceiling for one workspace. |
| `OPERATOR_AI_STANDING_LIFETIME_USD` | `` (built-in maximum) | Lifetime ceiling in USD. Standing approvals use it (default $5, typo-guarded at $2,000). The activation path keeps its $40 ceiling unless this is a higher amount (`70`, `500`, `2000`) or `unlimited` / `none`. |
| `OPERATOR_AI_SPEND_CAP_DISABLED` | unset | `1` turns the activation-path lifetime ceiling off. Per-call maximums still apply. Unset keeps the $40 ceiling. |
| `OPERATOR_AI_STANDING_FILE` | `` (empty) | Path of the standing approval record (else its place in the data directory). |
| `OPERATOR_AI_LEDGER_ACTIVATION` | `` (empty) | Path of the spend ledger activation record. |
| `OPERATOR_AI_PRICING_FILE` | `` (empty) | Path of the verified pricing file the spend gate uses. |
| `OPERATOR_AI_CANDIDATE_COMMIT` | `` (empty) | The commit an AI spend approval is bound to, when git cannot give it. |
| `OPERATOR_GENERAL_CHAT` | `1` | `0` turns general (non-course) chat answers off. |
| `OPERATOR_FULL_BUILD` | `1` | `0` turns the full multi-part build path off. |
| `OPERATOR_BUILDER_AI` | `1` | `0` turns AI off for the builder departments only. |
| `OPERATOR_BUILDER_AI_DEADLINE` | `25` | Seconds a builder waits for its AI call. |
| `OPERATOR_BUILDER_DAILY_CALLS` | `200` | Builder AI calls allowed per day. |
| `OPERATOR_COACH_VISION` | `1` | `0` stops the coach from reading attached images with the vision model. |
| `OPERATOR_COACH_RUNS_PER_WORKSPACE` | `2` | Coach answers running at once for one workspace. |
| `OPERATOR_MEMBER_CITES` | unset | Overrides whether members see source citations (`1` / `0`). |
| `OPERATOR_MEMBER_METHOD` | `1` | `0` hides the programme method from member answers. |
| `OPERATOR_PROGRAMME_RETRIEVAL` | `1` | `0` stops programme members' answers from retrieving the course material. |
| `PROGRAMME_DEFAULT_FOR_NEW_MEMBERS` | `0` | `1` makes new member workspaces programme workspaces by default. |
| `OPERATOR_METHOD_RECALL` | `1` | `0` turns the method recall step off. |
| `OPERATOR_METHOD_SEM` | `1` | `0` turns semantic method routing off (keywords only). |
| `OPERATOR_METHOD_SEM_W` | `20` | Weight of the semantic score in method routing. |
| `OPERATOR_CITE_LESSON_RATIO` | `0.8` | Score ratio at which a lesson citation replaces a weaker one. |
| `OPERATOR_CAPMAP` | `1` | `0` turns the capability map (playbook routing) off. |
| `OPERATOR_CAPMAP_EMB` | `1` | `0` uses keywords only for the capability map. |
| `OPERATOR_CAPMAP_STRONG` | `0.86` | Score at which a request routes straight to a playbook. |
| `OPERATOR_CAPMAP_ATTACH` | `0.84` | Score at which a normal build gets the playbook attached. |
| `OPERATOR_CAPMAP_WEAK` | `0.78` | Score at which a playbook is offered instead of a clarifying question. |
| `OPERATOR_CAPMAP_PHRASE` | `0.9` | Score for an exact phrase match in the capability map. |
| `OPERATOR_CAPMAP_TITLE_BONUS` | `0.03` | Bonus when the request names a playbook's title. |
| `OPERATOR_VOICE_GATE` | `1` | `0` turns the brand-voice check on built copy off. |
| `OPERATOR_VOICE_BAR` | `4` | Score a draft must reach to pass the brand-voice check. |
| `OPERATOR_VOICE_DEMO_AI` | `1` | `0` turns the demo database's AI pass off. |
| `OPERATOR_VOICE_DEMO_CALLS` | `150` | Demo AI calls allowed per day. |
| `OPERATOR_AGENT_RUNS` | `64` | Chat turns doing work at once; the rest wait. |
| `OPERATOR_AGENT_RUNS_PER_WORKSPACE` | `2` | Chat turns running at once for one workspace. |
| `OPERATOR_AGENT_QUEUE_MAX` | `150` | Turns allowed to wait for a slot; past this a new one is refused. |
| `OPERATOR_AGENT_SAVE_GAP_S` | `0.5` | Minimum seconds between saves of a streaming turn. |
| `OPERATOR_TURN_KEEP_S` | `300` | Seconds a finished turn's event stream stays available for reconnects. |
| `OPERATOR_TURN_MAX_S` | `1800` | Longest a chat turn may run. |
| `OPERATOR_TURN_ORPHAN_S` | `900` | A running turn nobody has touched for this long is marked stopped. |
| `OPERATOR_TURN_STALL_S` | `300` | A turn silent for this long is treated as hung. |
| `OPERATOR_CC_BUDGET_S` | `0.25` | Time budget for the owner command centre's live tiles. |
| `OPERATOR_CC_MEMO_S` | `5` | Seconds the command centre answer is memoised. |
| `OPERATOR_CC_STALE_S` | `60` | Age at which a command centre tile is shown as stale. |
| `OPERATOR_CC_RECONCILE_S` | `0.15` | Time budget for the command centre's reconcile step. |

## 5. Knowledge store, corpus and embeddings

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_KB_DIR` | `<data>/kb` | Ingestion write side of the extended knowledge base. Set explicitly, it is also read as-is instead of the store's view. |
| `OPERATOR_HAYNES_PACKS` | `/workspace/haynes-course-packs/packs` | Packed Haynes lessons read by `operator_ai/ingest_haynes.py` (`scripts/ingest_haynes.sh`) for the `ads_packs` corpus. Read-only. |
| `OPERATOR_HAYNES_QUEUE` | `/workspace/course-visual/queue.tsv` | Pack queue (`queue.tsv`) `ingest_haynes.py` reads to find recorded packs. Read-only. |
| `OPERATOR_KB_THIRD_PARTY_PUBLIC` | `1` | `0` switches third-party public material (licence pending) off. |
| `OPERATOR_TRANSCRIPTS` | the store view's `course/transcripts` | Course transcripts directory (read-only). |
| `OPERATOR_SOPS` | the store view's `sops` | SOP directory (read-only). |
| `OPERATOR_COURSE_DIR` | the store view's `course` | Course directory (read-only). |
| `OPERATOR_METHOD_FILE` | the store view's `method/mbang_method.json` | The built method file. |
| `OPERATOR_KS_KB_SRC` | `<repo>/data/kb` | The KB directory the knowledge store syncs from. `OPERATOR_KS_COURSE_SRC`, `_SOPS_SRC`, `_METHOD_SRC`, `_REFS_SRC`, `_HAYNES_SRC` and `_LEGACY_SRC` name the other raw sources the same way (store sync only; no safe default off the original box). |
| `OPERATOR_KS_NO_FLAGS` | unset | `1` skips setting the read-only / immutable flags on store files (Windows, tests). |
| `OPERATOR_KS_SEED` | unset (`/opt/knowledge_store`) | Where the image carries the committed store, copied to the disk on first boot. |
| `OPERATOR_KS_TMP` | unset (system temp) | Scratch directory for store sync and verification. |
| `OPERATOR_KS_EXPECT_LFS` | unset (8) | Expected number of Git LFS payloads; the hydration check fails when one is missing or a pointer. |
| `OPERATOR_KS_LFS_LIST` | unset | File listing the LFS paths when the store is a mount without git. |
| `OPERATOR_KS_LFS_REPO` | unset (the project repository) | Repository `scripts/ks_lfs_fetch.py` downloads missing LFS payloads from. |
| `OPERATOR_KS_LFS_TOKEN` | unset | **secret**. Token for that download when the repository is private. |
| `OPERATOR_KS_REPO_PATH` | `data/knowledge_store` | The store's path inside the repository (hydration check). |
| `OPERATOR_KS_TRUST_STAMP` | unset (the container entrypoint sets `1`) | `1` lets the hydration check skip the sha256 of an LFS payload it already verified on an earlier start and that is unchanged (same oid, size, mtime); `0` hashes every payload on every start. Not set in the Render dashboard: `deploy/entrypoint.sh` defaults it. |
| `OPERATOR_KNOWLEDGE_REPLICA` | `/var/lib/mbang-knowledge/replica` | Second copy of the store kept by the sync. |
| `OPERATOR_KNOWLEDGE_MIRROR` | unset (built-in path) | Off-box mirror directory for the store. |
| `OPERATOR_KNOWLEDGE_MIRROR_VOL_MAX` | 64 MB | Largest mirror volume file. |
| `OPERATOR_KNOWLEDGE_PACK_MAX` | 48 MB | Largest store pack file. |
| `OPERATOR_PROCEDURE_LEDGER` | unset | Path of the procedure (SOP) ledger when it is not in its default place. |
| `OPERATOR_EMB_DIR` | `<repo>/data` | Embedding model and vector cache directory. |
| `OPERATOR_EMB_MODEL_DIR` | `` (empty) | Directory of the embedding model files (else `HF_HOME`/fastembed, else the cache directory). |
| `HF_HOME` | unset | Hugging Face cache root; its `fastembed` folder is used for the embedding model when set. |
| `HF_HUB_OFFLINE` | unset | `1` tells the embedding loader to use the model already on disk and not contact the model host. The offline test suite sets this before it loads the model. |
| `OPERATOR_EMB_THREADS` | `2` | Threads the embedding model may use. |
| `OPERATOR_EMB_BATCH` | `16` | Embedding batch size. |
| `ORT_NUM_THREADS` | `2` | ONNX runtime threads, exported by `scripts/throttle.sh`. |
| `OMP_NUM_THREADS` | `2` | OpenMP threads for background jobs, exported by `scripts/throttle.sh`. |
| `MKL_NUM_THREADS` | `2` | MKL threads for background jobs, exported by `scripts/throttle.sh`. |
| `OPENBLAS_NUM_THREADS` | `2` | OpenBLAS threads for background jobs, exported by `scripts/throttle.sh`. |
| `MALLOC_ARENA_MAX` | `2` | glibc arena limit for the job worker and the pack builder (keeps resident memory down). |

## 6. Sign-up, sign-in, billing and legal

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_GOOGLE_CLIENT_ID` | unset | Google OAuth client id (sign-in and Google connections). |
| `OPERATOR_GOOGLE_CLIENT_SECRET` | unset | **secret**. Google OAuth client secret. It is no longer used to sign the state cookie (see `OPERATOR_SECRET_KEY`). |
| `GOOGLE_OAUTH_READY` | unset | `false` hides the Google button and shows a friendly page (Google console not ready); unset or `true` shows it when configured. |
| `OPERATOR_BUYER_SIGNUP` | `1` | `0` closes self-service sign-up. |
| `OPERATOR_SIGNUP_MAIL` | unset (`off`) | Sign-up and reset mail transport: `off`, `dev` or `provider` (anything else is read as `off`). With `provider`, `OPERATOR_SIGNUP_MAIL_PROVIDER` (`sendgrid` or `smtp`) and that provider's `OPERATOR_SIGNUP_MAIL_*` settings are required. |
| `OPERATOR_SIGNUP_MAIL_FROM` | unset | From address for sign-up and reset mail. |
| `OPERATOR_SIGNUP_PER_IP_HOUR` | `10` | Sign-ups allowed per address per hour. |
| `OPERATOR_SIGNUP_START_PER_IP_HOUR` | `30` | Sign-up starts (mail requests) allowed per address per hour. |
| `OPERATOR_SIGNUP_DAILY_CAP` | `200` | Sign-ups allowed per day across the platform. |
| `OPERATOR_SIGNUP_TOKEN_MIN` | `60` | Minutes a sign-up or reset link stays valid (minimum 5). |
| `OPERATOR_SIGNUP_BLOCKED_DOMAINS` | unset | Comma-separated mail domains refused at sign-up. |
| `OPERATOR_PUBLIC_LOGIN_USERS` | `owner-live` | The real owner's username(s): allowed to sign in through the public proxy, and reserved so a member cannot sign up with them. |
| `OPERATOR_PAID_PLANS_OPEN` | unset | `1` opens member top-ups and subscriptions (closed otherwise). |
| `OPERATOR_BILLING_V2` | unset | `0` forces billing v2 off (the safe direction only: no value turns it on). |
| `OPERATOR_CREDITS_STRIPE_LIVE` | unset | `1` uses live Stripe for credit purchases (blocked otherwise). |
| `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` | unset | **secret**. The platform's Stripe key for credit purchases. |
| `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET` | unset | **secret**. Signing secret for the platform's Stripe webhook. |
| `OPERATOR_LEGAL_COUNTRY` | `England and Wales` | Governing-law country written into the legal pages. |
| `OPERATOR_LEGAL_SHOW_DRAFT` | unset | `1` shows raw `{TOKEN}` placeholders in the legal pages (owner preview only). |
| `OPERATOR_AUTONOMY_AD_CAP_MAX` | `5000` | Highest monthly ad budget (GBP) a member can give the autopilot. |
| `OPERATOR_AD_CAPS_DEFAULT` | unset | Test suite only: default ad spend caps as JSON. Never honoured by a live server. |

## 7. Connections and providers

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_PROVIDERS_READY` | `` (empty) | Comma-separated providers whose OAuth app is approved; others show "rolling out". Gated until named here: google, tiktok, stripe, figma, clickfunnels, square. |
| `OPERATOR_GOOGLE_AREAS` | `sheets,email_send` | Which Google areas a Connect may start (and so which scopes are requested: drive.file and gmail.send by default). Add `booking` (Calendar) or `google_ads` only once Google has verified those scopes. |
| `OPERATOR_OAUTH_REFRESH_ATTEMPTS` | `3` | Consecutive token refresh failures before a connection is marked as needing sign-in. |
| `OPERATOR_OAUTH_REFRESH_BACKOFF_S` | `900` | Seconds between refresh attempts after a failure. |
| `OPERATOR_ADS_MODE` | `mock` | Ads adapter: `mock` or `meta` (real Meta writes also need the allowlist and the live gates). |
| `OPERATOR_META_ALLOWLIST` | `` (empty) | Comma-separated Meta ad account ids real writes are allowed on. Empty = none. |
| `OPERATOR_META_GRAPH_VERSION` | `v26.0` | Meta Graph API version. |
| `OPERATOR_META_APP_ID` | unset | Meta app id for Facebook / Instagram login. |
| `OPERATOR_META_APP_SECRET` | unset | **secret**. Meta app secret. |
| `OPERATOR_META_SYSTEM_USER_TOKEN` | unset | **secret**. Optional Meta system user access token for the read-only identity lookup during a release check. No ad or campaign changes are made. |
| `META_SYSTEM_USER_TOKEN` | unset | **secret**. Existing system user token used for the same check when the prefixed value is absent. |
| `OPERATOR_META_LOGIN_CONFIG_ID` | unset | Meta Login for Business configuration id (full access). |
| `OPERATOR_META_LOGIN_CONFIG_ID_READ` | unset | The read-only Meta login configuration id. |
| `OPERATOR_META_AD_LIBRARY_TOKEN` | unset | **secret**. Token for the Meta Ad Library API (competitor research). |
| `OPERATOR_META_PRACTICE_SECS_PER_DAY` | `60` | Practice mode: real seconds that stand for one simulated day of ad delivery. |
| `OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN` | unset | **secret**, optional. Google Ads developer token for accounts that still need one. |
| `OPERATOR_LINKEDIN_VERSION` | unset (built-in) | LinkedIn API version header. |
| `OPERATOR_MONDAY_VERSION` | unset (built-in) | monday.com `API-Version` header. |
| `OPERATOR_LINKEDIN_ORG_SCOPES` | unset | `1` also asks for LinkedIn organisation scopes. |
| `OPERATOR_MICROSOFT_TENANT` | unset (`common`) | Microsoft sign-in tenant. |
| `OPERATOR_MICROSOFT_AUTHORIZE_ENDPOINT` | unset | Overrides the Microsoft authorize URL. |
| `OPERATOR_CLICKFUNNELS_AUTHORIZE_URL` | unset | ClickFunnels authorize URL (`OPERATOR_CLICKFUNNELS_TOKEN_URL` is read with it). |
| `OPERATOR_SALESFORCE_MODE` | unset (production) | `sandbox` uses test.salesforce.com. |
| `OPERATOR_SALESFORCE_API_VERSION` | unset (built-in) | Salesforce REST API version. |
| `OPERATOR_NOTION_VERSION` | unset (built-in) | Notion API version header. |
| `OPERATOR_KLAVIYO_REVISION` | unset (built-in) | Klaviyo API revision header. |
| `OPERATOR_SQUARE_MODE` | unset (`sandbox`) | `live` uses Square production hosts and keys. |
| `OPERATOR_SQUARE_VERSION` | unset (built-in) | Square API version header. |
| `OPERATOR_PAYPAL_MODE` | unset (`sandbox`) | `live` uses PayPal production. |
| `OPERATOR_QUICKBOOKS_MODE` | unset (`sandbox`) | `live` uses QuickBooks production. |
| `OPERATOR_WHOP_MODE` | unset (production) | `sandbox` uses Whop's sandbox. |
| `OPERATOR_WHOP_SCOPES` | unset (built-in) | Space-separated Whop scopes to ask for. |
| `OPERATOR_XERO_SCOPES` | unset (built-in) | Space-separated Xero scopes to ask for. |
| `OPERATOR_ASANA_SCOPES` | unset (built-in granular list) | Asana scopes to ask for, space- or comma-separated. `default` = an Asana app registered with Full permissions. |
| `OPERATOR_CANVA_SCOPES` | unset (built-in list) | Space-separated Canva scopes to ask for (each must be enabled on the Canva integration). |
| `OPERATOR_CANVA_BRAND_TEMPLATES` | unset | `1` also asks for the Enterprise-only brand-template scopes (enable them on the Canva integration first). |
| `OPERATOR_TIKTOK_CONTENT_MODE` | unset (`sandbox`) | `production` uses TikTok's live content posting app. |
| `OPERATOR_SLACK_SIGNING_SECRET` | unset | **secret**. Verifies Slack event requests. |
| `OPERATOR_TWILIO_ACCOUNT_SID` | unset | Twilio account id; its presence lists Twilio as a sub-processor on the legal pages. `TWILIO_ACCOUNT_SID` is an alias. |
| `TWILIO_ACCOUNT_SID` | unset | Alias of `OPERATOR_TWILIO_ACCOUNT_SID`. |
| `SENDGRID_EVENT_PUBLIC_KEY` | unset | Public key that verifies SendGrid event webhooks (bounces, complaints). |
| `ZOOM_ACCOUNT_ID` | unset | Zoom server-to-server account id for webinar hosting. |
| `ZOOM_CLIENT_ID` | unset | Zoom client id for webinar hosting. |
| `YOUTUBE_OAUTH_TOKEN` | unset | **secret**. YouTube token for live webinar hosting. |
| `OPERATOR_SEARCH_PROVIDER` | unset | Lead search provider name; unset means search is not set up. |
| `OPERATOR_FOREPLAY_API_KEY` | unset | **secret**. Licensed ad-intelligence provider key (funnel research). |
| `OPERATOR_FUNNEL_PAID_RESEARCH` | unset | `1` allows paid research calls for the funnel engine. |
| `OPERATOR_FUNNEL_RESEARCH_BUDGET_USD` | unset (0) | USD budget for that paid research. |
| `OPERATOR_FUNNEL_ENGINE` | `0` | `1` turns the funnel engine on. |
| `OPERATOR_ADLIB_WEB_SCRAPE` | `0` | `1` allows reading the public ad library web page when no API token is set. |
| `OPERATOR_BRAND_FETCH` | `1` | `0` stops the app fetching a member's site to read brand colours. |
| `OPERATOR_SITE_AI_FOOTER` | unset (`0`) | `1` adds the "made with" footer to published pages. |
| `OPERATOR_CUSTOM_DOMAIN_TARGET` | unset | The CNAME target shown to members for custom domains (else Render's hostname). |
| `OPERATOR_PAGES_ORIGIN` | unset | Separate origin that serves members' published pages (sandboxed from the app). |
| `OPERATOR_OFFSITE_BACKUP_KEY` | unset | **secret**. Key that encrypts off-site backup copies. |
| `OPERATOR_OFFSITE_KEEP` | `14` | Off-site backup copies kept. |
| `OPERATOR_OFFSITE_S3_ENDPOINT` | unset | S3-compatible endpoint for off-site backups. |
| `OPERATOR_OFFSITE_S3_BUCKET` | unset | Bucket for off-site backups. |
| `OPERATOR_OFFSITE_S3_PREFIX` | `backups/` | Key prefix for off-site backups. |
| `OPERATOR_OFFSITE_S3_REGION` | `auto` | Region for the off-site bucket. |
| `OPERATOR_OFFSITE_S3_ACCESS_KEY_ID` | unset | **secret**. Access key id for the off-site bucket. |
| `OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY` | unset | **secret**. Secret access key for the off-site bucket. |

## 8. Media, voice, browser and member computer

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_OCR_PY` | `/srv/operator-ai/ocr-venv/bin/python` | Python of a separate venv holding rapidocr for screenshot OCR. A missing path = "OCR not available". |
| `WHISPER_PY` | `/workspace/editor2/.venv/bin/python` | Python of the venv holding Whisper for call review transcription (box default; unset path = unavailable). |
| `WHISPER_THREADS` | `3` | Threads for Whisper in the transcription scripts. |
| `STT_MODEL` | `base` | Whisper model the speech-to-text worker loads. |
| `STT_THREADS` | `3` | Threads for the speech-to-text worker. |
| `AGENT_TTS_VOICE` | `eve` | Stock voice for spoken replies. |
| `AGENT_TTS_DAILY_CHARS` | `60000` | Characters of speech a workspace may generate per day. |
| `AGENT_STT_DAILY_SECONDS` | `5400` | Seconds of speech a workspace may transcribe per day. |
| `OPERATOR_VOICE_PROVIDER` | unset | Voice provider name; unset uses the local engines. |
| `OPERATOR_VOICE_WORKERS` | `2` | Speech engine jobs running at once across all members. |
| `OPERATOR_VOICE_RESERVE_S` | `300` | Seconds of the monthly voice allowance one call start reserves. |
| `OPERATOR_VOICE_LINUX` | `1` | `0` turns the Linux local voice adapter off. |
| `OPERATOR_VOICE_SAPI` | `1` | `0` turns the Windows SAPI voice adapter off. |
| `OPERATOR_VOICE_STT_PY` | unset | Python used for the local speech-to-text worker (else `WHISPER_PY`, else this interpreter). |
| `OPERATOR_VOICE_STT_WORKER` | unset (`scripts/stt_worker.py`) | Path of the speech-to-text worker script. |
| `OPERATOR_VOICE_STT_LANG` | unset | Language hint for speech-to-text. |
| `OPERATOR_VOICE_TTS_BIN` | unset | Path of a local text-to-speech binary. |
| `OPERATOR_VOICE_TTS_KIND` | unset | Kind of that binary (`piper`, `espeak`). |
| `OPERATOR_VOICE_TTS_VOICE` | unset (`en`) | Voice name for the local text-to-speech binary. |
| `OPERATOR_VOICE_PIPER_MODEL` | unset | Piper voice model file. |
| `OPERATOR_FFMPEG_THREADS` | `2` | Threads ffmpeg may use for a render. |
| `OPERATOR_FONT_FILE` | `` (empty) | Font file for text drawn on rendered video. |
| `OPERATOR_INHOUSE_RENDERS` | `2` | In-house motion ad renders running at once. |
| `CREATIVE_IMAGE_SLOTS` | `5` | Image renders running at once across workspaces (clamped to 4–6). |
| `CREATIVE_VIDEO_SLOTS` | `4` | Video renders running at once across workspaces (clamped to 3–4). |
| `OPERATOR_FOOTAGE_RENDERS` | unset | `1` turns footage ad renders on, any other value off. Unset: on everywhere except Render (one render can exhaust a small instance). |
| `OPERATOR_IMAGE_PROVIDER` | `xai` | Image generation provider (exported by the box watchdog). |
| `OPERATOR_VIDEO_PROVIDER` | `xai` | Video generation provider (exported by the box watchdog). |
| `OPERATOR_XAI_VIDEO_DAILY_USD` | `1.0` | AI video spend allowed per day across the server (capped at 50). |
| `OPERATOR_XAI_VIDEO_MEMBER_DAILY` | `3` | AI video clips one workspace may make per day. |
| `OPERATOR_XAI_VIDEO_MAX_S` | `8` | Longest AI video clip in seconds (capped at 15). |
| `OPERATOR_HIGGSFIELD_ENABLED` | unset | `1` turns the Higgsfield creative route on. |
| `OPERATOR_HIGGSFIELD_MEMBER_CAP_USD` | unset (10) | Higgsfield spend allowed per member. |
| `OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD` | unset (40) | Higgsfield spend allowed across the platform. |
| `HIGGSFIELD_DAILY_MAX` | `12` | Higgsfield creative jobs allowed per day outside the member-pro route. |
| `OPERATOR_CHROME` | unset | Path of the Chrome / Chromium binary to use. |
| `PLAYWRIGHT_BROWSERS_PATH` | unset | Where Playwright's browsers are installed. |
| `LOCALAPPDATA` | set by Windows | Searched for an installed Chrome on Windows. |
| `OPERATOR_BROWSERS` | `3` | Research browser sessions running at once. |
| `OPERATOR_MEMBER_BROWSER_CHANNELS` | unset | Comma-separated browser channels the member computer may use. |
| `OPERATOR_BROWSER_LEASE_S` | `45` | Heartbeat lease of a member browser session. |
| `OPERATOR_BROWSER_SESSION_TTL_S` | `1800` | Longest a member browser session lives. |
| `OPERATOR_BROWSER_START_MAX_S` | `150` | A member browser still marked starting after this never got its browser and is ended. |
| `OPERATOR_BROWSER_AGENT_IDLE_S` | `90` | A running member browser with nobody driving it for this long is ended, so it does not keep a slot. |
| `OPERATOR_BROWSER_HANDOFF_WAIT_S` | `900` | How long a session waits for the member to take over (a login, a captcha). |
| `OPERATOR_BROWSER_APPROVAL_TTL_S` | `3600` | How long an approval for a browser action stays valid. |
| `OPERATOR_LINK_READER_NET` | unset | Tests only: lets the link reader (pasted Fathom / Loom / YouTube / Docs / page links) reach the real network when `OPERATOR_ENV=test`. Leave unset in the app. |
| `OPERATOR_BROWSER_DISCONNECT_GRACE_S` | `120` | Grace after the viewer disconnects before the session ends. |
| `OPERATOR_BROWSER_ARTIFACT_TTL_S` | `86400` | Masked screenshots of an ended session are deleted after this. |
| `OPERATOR_BROWSER_ORPHAN_S` | `30` | A session record with no heartbeat for this long, from another process, is reconciled as lost. |
| `OPERATOR_VIEWER_TOKEN_TTL_S` | `90` | Lifetime of a member-computer viewer token. |
| `OPERATOR_WORKER_URL` | `` (empty) | This process's own internal address when several web processes run (browser session forwarding). |
| `OPERATOR_AGENTPC_BASE` | unset | Base directory of the member computers' sandboxes. |
| `OPERATOR_DESKTOP_APPS` | unset | JSON list of desktop apps the member computer may start. |
| `OPERATOR_APPS_MAX_RUNNING` | `4` | Member-built apps running at once (1 to 8). |
| `OPERATOR_APPS_IDLE_S` | `600` | An idle member-built app is stopped after this (30 to 3600). |
| `AGENTPC_REAL` | unset | `1` marks the sandbox as verified on a real Linux host (tests and the status endpoint). |
| `APC_PROXY` | unset | Inside the sandbox: the egress proxy address a browse job forwards through. |
| `SAND_EGRESS_TUNNEL_PROXY_ADDR` | unset | Set on a host whose egress goes through a tunnel proxy; DNS is then resolved over HTTPS. |
| `PORT` | unset | Inside a member-built app: the port it must listen on (named in the build instructions). |
| `HOME` | set by the OS | Printed by `scripts/chrome_check.py` to show whether the browser profile directory is writable. |

## 9. Public proxy (the box's front door, `operator_ai/public_proxy.py`)

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_PUBLIC_UPSTREAM` | `http://127.0.0.1:8850` | The app the proxy forwards to. |
| `OPERATOR_PUBLIC_UPSTREAMS` | `` (empty) | Comma-separated web processes for sticky routing (worker 0 first). |
| `OPERATOR_PUBLIC_UPSTREAM_CONNS` | `400` | Connections the proxy keeps to the app. |
| `OPERATOR_PUBLIC_HC_S` | `3` | Seconds between the proxy's upstream health checks. |
| `OPERATOR_PUBLIC_HC_TIMEOUT` | `4` | Timeout of one upstream health check. |
| `OPERATOR_PUBLIC_RPM` | `900` | Requests per minute allowed per address. |
| `OPERATOR_PUBLIC_APP_WPM` | `120` | Write requests per minute allowed per session. |
| `OPERATOR_PUBLIC_LOGIN_FAILS_IP` | `40` | Failed sign-ins per address per 15 minutes at the proxy. |
| `OPERATOR_PUBLIC_BUYER_PER_HOUR` | `200` | Sign-up requests per address per hour at the proxy. |
| `OPERATOR_PUBLIC_SOURCE_PER_HOUR` | `300` | Source-page reads per address per hour. |
| `OPERATOR_PUBLIC_MAX_BODY` | 25 MB | Largest request body. |
| `OPERATOR_PUBLIC_MAX_JSON` | 2 MB | Largest JSON request body. |
| `OPERATOR_PUBLIC_ALLOW_WEBHOOKS` | `0` | `1` lets provider webhooks through the proxy. |
| `OPERATOR_PUBLIC_TRUST_CF` | `` (empty) | `1` trusts Cloudflare's client address header. |
| `OPERATOR_PUBLIC_SAMPLE` | `0` | `1` offers the shared sample workspace on the landing page. |
| `OPERATOR_PUBLIC_BRAND` | `neutral` | `owner` shows the owner brand on the landing page. |
| `OPERATOR_WEB_DIST` | unset (`<repo>/web/dist`) | The built web app the proxy serves static files from. |

## 10. Owner tools, live data and one-off scripts

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_BRAND` | `MBang AI` | Owner-instance product name override. The customer brand is always "MBang AI". |
| `OPERATOR_LIVE_STRATEGY` | `/workspace/strategy/offer_and_bio_2026-10-18.md` | The owner's strategy document for the owner profile rows (box path; unset path = not available). |
| `OPERATOR_LIVE_STRATEGY_DIR` | `/workspace/strategy` | Directory of the owner's strategy documents (box path). |
| `OPERATOR_LIVE_OWNER_PASSWORD` | unset (random) | **secret**. Password `scripts/create_live_owner.py` gives the owner account. |
| `OPERATOR_VIKTOR_WIPE` | `` (empty) | `1` allows the clean-wipe of a client workspace's data (off by default). |
| `OPERATOR_YT_MAC_DIR` | `/workspace/refs/youtube_mac` | Folder the owner's YouTube captures arrive in (box path). |
| `OPERATOR_YT_MAC_STABLE_SECS` | `20` | A capture file must be unchanged this long before it is read. |
| `OPERATOR_DEMO_DB` | `<data>/demo.db` | The pitch demo database, kept apart from the real one. |
| `OPERATOR_KAJABI_DIR` | `/workspace/refs/mbang_kajabi` | Source folder for `scripts/kb_ingest_kajabi.py` (box path). |
| `OPERATOR_KAJABI_SUMMARY` | `/workspace/refs/mbang_kajabi/reports/FINAL_SUMMARY.md` | Summary file for `scripts/kb_ingest_mbang_all.py` (box path). |
| `OPERATOR_MBANG_ALL_DIR` | `/workspace/refs/mbang_all` | Source folder for `scripts/kb_ingest_mbang_all.py` (box path). |
| `OPERATOR_RULEBOOK` | the course directory's `rulebook.md` | Rulebook file for the same ingest script. |
| `MBANG_COURSE_DIR` | the store view's `course` | Course folder for `scripts/build_method.py`. |
| `MBANG_SOPS_DIR` | the store view's `sops` | SOP folder for `scripts/build_method.py`. |
| `KD_ROOT` | `/workspace/operator-ai/data/knowledge_dataset` | Output root of `scripts/knowledge_dataset.py` (box path). |
| `KD_MIRRORS` | a box store path | Mirror folders for the same script. |
| `KD_TRANSCRIPTS` | `/workspace/course/transcripts` | Transcript source for the same script (box path). |
| `KD_SOPS` | `/workspace/sops` | SOP source for the same script (box path). |
| `KD_METHOD` | `<repo>/operator_ai/method_data/mbang_method.json` | Method file for the same script. |
| `KB_AUTO_PROMOTE` | `1` | `scripts/kb_kajabi_cron.sh`: `0` stops promoting a changed KB into the store. |
| `KB_CONTINUE` | `1` | `scripts/kb_ingest_job.sh`: `0` stops after the first batch. |
| `BATCHES` | `400` | `scripts/kb_podcast_job.sh`: most batches in one run. |
| `PODCAST_BATCH` | `6` | `scripts/kb_podcast_job.sh`: episodes per batch. |
| `GUEST_LIMIT` | `4` | `scripts/kb_guest_job.sh`: guest episodes per batch. |
| `OPERATOR_KB_BACKUP_DIR` | `<repo>/backups/kb` | `scripts/kb_snapshot.sh`: where KB snapshots go. |
| `OPERATOR_KB_MIRROR` | unset | `scripts/kb_snapshot.sh`: second place each snapshot is copied to. |
| `OPERATOR_BACKUP_KS` | `reference` | `scripts/state_backup.py`: `reference` stores a pointer to the knowledge store, `full` includes it. |
| `OPERATOR_BACKUP_VERIFY_KS` | unset | `1` verifies the store's LFS payloads while taking a backup. |
| `OPERATOR_BACKUP_ALLOW_NO_KS` | unset | `1` lets a backup run where no knowledge store exists. |
| `OPERATOR_BACKUP_INCLUDE_VAULT_KEYS` | unset | `1` includes the connection vault keys in a backup (keep such a backup apart). |
| `OPERATOR_PY` | unset | Python interpreter `scripts/backup.sh` uses (else the checkout's venv). |
| `OPERATOR_ROOT` | the script's parent folder | Checkout root for `scripts/public_ts.sh`. |
| `OPERATOR_CRONTAB_CMD` | `crontab` | Crontab command `scripts/ensure_running.sh` uses. |
| `OPERATOR_NO_CRON` | `0` | `1` stops `scripts/ensure_running.sh` installing its cron line. |
| `OPERATOR_WD_INTERVAL` | `10` | Box watchdog: seconds between checks. |
| `OPERATOR_WD_TIMEOUT` | `15` | Watchdog and `deploy/healthcheck.sh`: seconds to wait for `/health`. |
| `OPERATOR_WD_FAST_TIMEOUT` | `5` | Watchdog: timeout of the quick first check. |
| `OPERATOR_WD_FAILS` | `4` | Missed checks in a row before a restart (watchdog and the systemd health timer). |
| `OPERATOR_WD_STARTUP` | `180` | Watchdog: seconds allowed for a start before checks count. |
| `OPERATOR_WD_GRACE` | `60` | Watchdog: grace after a restart. |
| `OPERATOR_WD_JUMP` | `20` | Watchdog: a clock jump larger than this many seconds pauses checks. |
| `OPERATOR_WD_JUMP_HOLD` | `90` | Watchdog: how long checks are paused after a clock jump. |
| `STARTUP_WAIT` | `180` | Internal name the watchdog gives `OPERATOR_WD_STARTUP`. |
| `INTERVAL` | `10` | Internal name the watchdog gives `OPERATOR_WD_INTERVAL`. |
| `CHECK_TIMEOUT` | `15` | Internal name the watchdog gives `OPERATOR_WD_TIMEOUT`. |
| `PUBLIC_CHECK_EVERY` | `10` | `scripts/public_prod.sh`: the public URL is checked every this many ticks. |
| `TUNNEL` | `ngrok cloudflared localtunnel` | `scripts/public_prod.sh`: tunnel tools to try, in order. |
| `TS_HOSTNAME` | `mbang-ai` | `scripts/public_ts.sh`: the Tailscale host name. |
| `EXPORT_DST` | `/workspace/operator-ai-push` | `scripts/export_clean.sh`: the export checkout (box path). |
| `EXPORT_MSG` | "Export: source changes up to <commit>" | `scripts/export_clean.sh`: the export commit message. |
| `EXPORT_README` | unset | `scripts/export_clean.sh`: a README to copy into the export. |
| `SCAN_TOOLS` | `/home/box/tools/scan` | `scripts/export_clean.sh`: where the secret scanners live (box path). |
| `BASE` | `6db2270` | `scripts/export_clean.sh`: the base commit when the export has none recorded. |
| `MAX` | `20` | `scripts/rotate_logs.sh`: internal name for the size limit in MB. |
| `PIP_DEFAULT_TIMEOUT` | `30` | `scripts/ensure_venv.sh`: pip network timeout. |
| `PIP_RETRIES` | `2` | `scripts/ensure_venv.sh`: pip retries (no network fails in minutes, not hours). |
| `PYTHONPATH` | unset | Recorded by `scripts/method_eval.py` to show which code was evaluated. |
| `OPERATOR_TEST_TIMEOUT` | `1500` | `scripts/test_all.sh`: seconds one test file may run. |

## 11. Load tests and end-to-end scripts

| Variable | Default | Purpose |
|---|---|---|
| `OPERATOR_URL` | `http://127.0.0.1:8881` | `scripts/load_1k.py`: the server under test. |
| `OPERATOR_BASE` | `http://127.0.0.1:8787` | `scripts/load700.py`: the server under test. |
| `OPERATOR_LOAD_TOKEN` | unset | **secret**. Session token for `scripts/load700.py`. |
| `OPERATOR_LOAD_OUT` | `docs/load_test_latest.json` | `scripts/load_test.py`: where the result is written. |
| `OPERATOR_LOAD_OK` | unset | Must be `junior-approved` before `scripts/load_prod_readonly.py` will touch production. |
| `OPERATOR_LOAD_TARGET` | unset | Must be `staging` before `scripts/load_staging.py` runs. |
| `OPERATOR_LOAD_REFUSE_HOSTS` | unset | Extra hosts `scripts/load_staging.py` refuses to load. |
| `OPERATOR_STAGING_USER` | unset | Staging member account for the load test. |
| `OPERATOR_STAGING_PASSWORD` | unset | **secret**. Its password. |
| `OPERATOR_STAGING_USERS` | unset | File of staging accounts for the load test. |
| `OPERATOR_STAGING_OWNER` | unset | Staging owner account for the load test. |
| `OPERATOR_STAGING_OWNER_PASSWORD` | unset | **secret**. Its password. |
| `VUSERS` | `40` (`150` in `load_launch.py`) | Virtual users for the load scripts. |
| `LLM_USERS` | `0` | `scripts/load_launch.py`: virtual users that also call the model. |
| `BROWSE_SECS` | `90` | `scripts/load_launch.py`: seconds each virtual user browses. |
| `FORCE` | unset | Any value lets `scripts/load700.py` run against the local app ports. |
| `OPERATOR_E2E_BASE` | `https://mbangai.com` | `scripts/e2e_full_system.py`: the site whose `/health` is read (never in `--offline`). |
| `OPERATOR_E2E_USER` | `` (empty) | Account for the signed-in part of the end-to-end script. |
| `OPERATOR_E2E_PASSWORD` | `` (empty) | **secret**. Its password. |

## 12. Names built at run time (not found by the scan)

These are read through a name assembled in code, so the test's scan cannot see them. They are listed so nothing is undocumented on
purpose; this list is kept by hand.

- `OPERATOR_YTDLP` (`operator_ai/video_links.py`): path of the yt-dlp binary, or `on` for the copy in the image. Unset: public Loom /
  Vimeo links get an honest "upload the file" answer. PATH is never searched.
- `SOURCE_COMMIT`, `GIT_COMMIT` (`readiness.HOST_SHA_ENV`): host-set commit names read like `RENDER_GIT_COMMIT`.
- `OPERATOR_SIGNUP_MAIL_PROVIDER`, `OPERATOR_SIGNUP_MAIL_SENDGRID_KEY` (**secret**), `OPERATOR_SIGNUP_MAIL_SMTP_HOST`, `_SMTP_PORT`
  (587), `_SMTP_USER`, `_SMTP_PASSWORD` (**secret**) (`operator_ai/signup_mail.py`).
- `OPERATOR_KS_COURSE_SRC`, `OPERATOR_KS_SOPS_SRC`, `OPERATOR_KS_METHOD_SRC`, `OPERATOR_KS_REFS_SRC`, `OPERATOR_KS_HAYNES_SRC`,
  `OPERATOR_KS_LEGACY_SRC` (`operator_ai/knowledge_store.py`): raw sources for the store sync.
- `OPERATOR_KS_EXPECT_<KIND>` (`scripts/ks_hydration_check.py`): expected counts per kind, like `OPERATOR_KS_EXPECT_LFS`.
- `OPERATOR_<PROVIDER>_CLIENT_ID` / `OPERATOR_<PROVIDER>_CLIENT_SECRET` (**secret**) for each OAuth provider in
  `operator_ai/oauth_connect.py` (`PROV`), with the provider's unprefixed name accepted as an alias.
- Connector keys listed by name in `operator_ai/env_selfcheck.py` (`EXTRA`, shown in the owner System panel, names only): `OPERATOR_HIGGSFIELD_API_KEY`,
  `OPERATOR_HIGGSFIELD_API_SECRET`, `OPERATOR_HIGGSFIELD_WEBHOOK_SECRET`, `OPERATOR_ACTIVECAMPAIGN_API_URL`, `OPERATOR_ACTIVECAMPAIGN_API_KEY`,
  `OPERATOR_DISCORD_BOT_TOKEN`, `OPERATOR_LIVEKIT_URL`, `OPERATOR_LIVEKIT_API_KEY`, `OPERATOR_LIVEKIT_API_SECRET` (all **secret** except the URLs).
- `OPERATOR_FX_<CUR>_USD` (`operator_ai/billing_metrics.py`): a fixed exchange rate for a currency in the billing figures.
- `OPERATOR_CITE_ALPHA`, `OPERATOR_CITE_BETA`, `OPERATOR_CITE_TAU` (`operator_ai/tools.py`): citation consolidation weights (1.0, 0.7, 0.0).
- Deploy-only names read by `deploy/` files, not by `operator_ai/` or `scripts/`: `OPERATOR_DOMAIN`, `ACME_EMAIL`, `OPERATOR_UPSTREAM`,
  `FORWARDED_ALLOW_IPS`, `OPERATOR_OFFSITE_BACKUP`, `OPERATOR_BACKUP_KEY_FILE`, `OPERATOR_DR_KEEP`, `OPERATOR_HEALTH_BASE`,
  `OPERATOR_HEALTH_STATE`, `OPERATOR_KS_HOST_DIR` (`docs/DEPLOYMENT_LINUX.md` section 2).

## 13. Added after the audit pass (t966u, 6 Dec 2026)

Variables read by code that was added after the tables above were last completed (web tasks, web-app hosting, Whop billing, the public page cache).

| Variable | Default | Purpose |
|---|---|---|
| `CF_ACCOUNT_ID` | unset | Cloudflare account id used by the Cloudflare web-app publishing adapter (`webapp_publish.py`); only read when `OPERATOR_WEBAPP_HOSTING=cloudflare`. |
| `CF_API_TOKEN` | unset | **secret**. Cloudflare API token for the web-app publishing adapter (Workers for Platforms, KV, custom hostnames); only read when hosting is `cloudflare`. |
| `CF_DISPATCH_NAMESPACE` | unset | Workers-for-Platforms dispatch namespace the Cloudflare adapter uploads member web apps into. |
| `CF_ROUTES_KV_ID` | unset | Cloudflare KV namespace id that maps a custom hostname to the member's published app. |
| `CF_SAAS_ZONE_ID` | unset | Cloudflare zone id used to create a custom hostname (SSL for SaaS) for a member's own domain. |
| `OPERATOR_BILLING_PROVIDER` | `whop` | Select `whop`, `commas` or `stripe` for new platform purchases. An unrecognised provider disables new checkout. |
| `OPERATOR_COMMAS_SETUP_SHA` | unset | Explicit one-time opt-in for a matching production revision on mbangai.com. Register a missing Commas webhook and request one signed provider test. Clear after checking the result. See COMMAS_BILLING.md. |
| `OPERATOR_COMMAS_MODE` | unset | Use `sandbox` in an isolated test deployment or `production` for the live merchant. No implicit live mode. |
| `COMMAS_MODE` | unset | Commas uses this value when `OPERATOR_COMMAS_MODE` is unset. |
| `OPERATOR_COMMAS_API_KEY` | unset | Merchant API key for the selected environment. |
| `COMMAS_API_KEY` | unset | Commas uses this value when `OPERATOR_COMMAS_API_KEY` is unset. |
| `OPERATOR_COMMAS_WEBHOOK_SECRET` | unset | Signing secret issued for the Commas webhook subscription. |
| `COMMAS_WEBHOOK_SECRET` | unset | Commas uses this value when `OPERATOR_COMMAS_WEBHOOK_SECRET` is unset. |
| `OPERATOR_COMMAS_ADDONS` | empty catalog | Approved credit and video packs in USD cents. See [Commas setup](COMMAS_BILLING.md). |
| `COMMAS_ADDONS` | unset | Commas uses this value when `OPERATOR_COMMAS_ADDONS` is unset. |
| `OPERATOR_COMMAS_TRIAL_DAYS` | unset | Whole days free before the first monthly charge, 1 to 30. A new monthly Commas checkout is then created with `subscription.free_trial_days`. Unset, `0` or any other value keeps the paid checkout exactly as it is. Yearly never has a trial. See [Commas setup](COMMAS_BILLING.md). |
| `OPERATOR_COMMAS_TRIAL_CREDITS` | `3000` | Credit allowance of a workspace on a Commas free trial. The normal membership allowance applies from the first payment. |
| `OPERATOR_COMMAS_EMBED` | unset | Set to exactly `1` to show the Commas payment form inside `/checkout/commas`. Any other value keeps the hosted checkout only. The hosted checkout remains the fallback when the form cannot load. |
| `OPERATOR_COMMAS_CREATOR_SLUG` | unset | Creator handle for the embedded Commas form when the payment link is `/checkout/<token>`, which carries no handle. An `/agency-checkout/<handle>/<id>` link keeps its own handle. Unset or invalid keeps the hosted checkout. |
| `PUBLIC_URL` | unset | Commas uses this value when `OPERATOR_PUBLIC_URL` is unset. |
| `OPERATOR_BROWSER_CONTROL_TIMEOUT_MS` | `10000` | How long (ms) a click, type or navigation in a member's supervised browser may take before it is reported as not responding. |
| `OPERATOR_BROWSER_INTERNAL_LISTENER` | `1` | `0` stops the per-process loopback listener that lets pane and approve requests reach the web process holding a live browser session. |
| `OPERATOR_BROWSER_MAX_LIVE` | `4` | Most supervised browsers alive at once across the box (sized for the 2 CPU / 4 GB Render instance). |
| `OPERATOR_BROWSER_MIN_FREE_MB` | `450` | A new supervised browser is refused when less than this much memory (MB) is free. |
| `OPERATOR_BROWSER_SHOT_TIMEOUT_MS` | `12000` | How long (ms) one browser screenshot may take; a heavy page that exceeds it is skipped instead of crashing the task. |
| `OPERATOR_CODE_RUN` | `0` | `1` lets chat run safe calculations and small files in the sandbox on this server (only where the network-isolated runner is available). |
| `OPERATOR_GROK_WEB` | unset (on) | `0` turns off the built-in live web lookup that is used when a model is available. |
| `OPERATOR_KEYLESS_SEARCH` | `1` | `0` disables the keyless web search fallback (DuckDuckGo then Bing); search then reports `none`. |
| `OPERATOR_LIBRARY_MAX` | `3` | How many licensed-library passages may feed one answer (the programme's own lessons still lead on a tie). |
| `OPERATOR_PAYPAL_BN_CODE` | unset | PayPal partner attribution (BN) code sent with PayPal onboarding calls; empty means none is sent. |
| `OPERATOR_PAYPAL_PARTNER_ID` | unset | PayPal partner id used when a member connects PayPal through partner onboarding; empty means onboarding is unavailable. |
| `OPERATOR_PAYWALL` | `1` | `0` turns the membership paywall off (unpaid members are no longer blocked). Leave on in production. |
| `OPERATOR_PUBLIC_PAGE_CACHE` | `1` | `0` turns off the in-process copy of the anonymous `/` and `/pricing` pages. Always off under pytest unless set to `1`. |
| `OPERATOR_PUBLIC_PAGE_CACHE_TTL_S` | `60` | Seconds an in-process copy of the anonymous landing or pricing page is served before it is rebuilt. |
| `OPERATOR_SLACK_CHANNEL_SCOPES` | unset | `1` adds the Slack channel-read and channel-write scopes to a new Slack connection. |
| `OPERATOR_STREAM_TAIL_MAX_S` | `1500` | Longest (seconds) one worker keeps tailing a chat turn that another worker is running before it gives up. |
| `OPERATOR_WEBAPP_CNAME_TARGET` | `connect.mbangai.com` | Hostname a member points their own domain's CNAME at to serve a published web app. |
| `OPERATOR_WEBAPP_HOSTING` | unset | Which hosting adapter publishes member web apps (`cloudflare` or `render`); unset means publishing is off. |
| `OPERATOR_WEBAPP_PREVIEW_DIR` | system temp directory | Folder where web-app previews are written while a member tries an app before it is hosted. |
| `OPERATOR_WEB_TASK_MAX_STEPS` | `25` | Most planner steps one supervised web task may take before it stops and summarises. |
| `OPERATOR_WEB_TASK_MAX_VISION` | `3` | Most screenshot-reading (vision) calls one web task may make. |
| `OPERATOR_WEB_TASK_MINUTES` | `8` | Browser minutes a web task is quoted and held for; the task is cut off at this length. |
| `OPERATOR_WEB_TASK_PAGE_CHARS` | `6000` | How many characters of a page the web-task planner reads at once. |
| `OPERATOR_WEB_TASK_QUEUE_WAIT_S` | `900` | How long (seconds) a web task waits for a free browser slot before it gives up. |
| `CHECKOUT_PAUSED` | unset | `1` shows the graceful checkout fallback instead of a live Whop checkout. The code flag wins when it is already on. |
| `WHOP_CREDIT_PACKS` | unset | JSON map or list of Whop plan ids to credit packs (`credits`, `price`, `currency`, `label`); unset or invalid means no packs are sold. |
| `WHOP_VIDEO_AD_PLAN_ID` | unset | Whop plan id that sells a studio video-ad pack instead of chat credits. Ignored unless it starts with `plan_`. |
| `WHOP_VIDEO_AD_COUNT` | `1` | How many studio video ads that plan includes (1 to 100). Used only with `WHOP_VIDEO_AD_PLAN_ID`. |
| `WHOP_VIDEO_AD_PACKS` | unset | JSON map or list of extra Whop plan ids to studio video-ad packs. Invalid JSON or a bad plan id is ignored. |
| `WHOP_PLAN_YEARLY` | built-in plan id | Whop plan id for the yearly membership; unset uses the plan id built into `whop_billing.py`. |
| `WHOP_WEBHOOK_SECRET` | unset | **secret**. Signing secret that verifies Whop webhook calls; without it the webhook answers 503 and nothing is applied. Never rotate or print it. |

## Sandbox test accounts (the owner / test workspace)

Read by `operator_ai/test_accounts.py` through named constants (the scanner above does not see them), and by `scripts/sandbox_check.py`.
They are non-secret public ids except the token file's contents. In the owner workspace and in any workspace the box marked
`use_test_accounts`, these are the ONLY outside accounts the app may operate on; a missing name is a plain BLOCKED state, never a
fallback to a production account.

| Name | Default | What it is for |
|---|---|---|
| `OPERATOR_TEST_GHL_LOCATION_ID` | unset | The one GoHighLevel sandbox location the owner / test workspace may read or write. Every GoHighLevel request goes through `operator_ai/live/ghl_http.py`, which refuses any other location (in the path, the query, the body or the stored card) and fails closed when this is unset. |
| `OPERATOR_TEST_GHL_LOCATION_ALLOWLIST` | unset | Optional extra sandbox locations, comma-separated. A production location listed in `test_accounts.GHL_NEVER` is refused even if it is put here. |
| `OPERATOR_GHL_APP_ID` | unset | Marketplace app ID used to list installations authorized by a company grant if the grant omits appId. |
| `GHL_OAUTH_APP_ID` | unset | Compatibility alias for the marketplace app ID before falling back to the client ID prefix. |
| `OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID` | unset | Preferred location for an agency grant in the restricted test workspace. Must be approved by the sandbox allowlist and verified by the provider. |
| `OPERATOR_TEST_GHL_APP_ID` | unset | GoHighLevel marketplace app id (private draft); never the OAuth client id. |
| `OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID` | unset | Google Ads test MANAGER id, sent as the `login-customer-id` header (digits only). The customer id on the card must be a test CLIENT account under it: a manager id is refused. |
| `OPERATOR_TEST_META_AD_ACCOUNT` | unset | Meta sandbox ad account (`act_...`). Can never be the protected Ramsey Ads account. |
| `OPERATOR_TEST_META_PAGE_ID` | unset | Meta test Page. |
| `OPERATOR_TEST_GHL_TOKEN_FILE` | unset | `scripts/sandbox_check.py` only: path of a file holding the sandbox Private Integration token (**secret**; the file is read, the value is never printed, logged or committed). |
| `OPERATOR_TEST_GHL_CALENDAR_ID` | unset | `scripts/sandbox_check.py` only: the test calendar to book on (optional; the only calendar is used when there is one). |
| `OPERATOR_TEST_GHL_PIPELINE_ID` | unset | `scripts/sandbox_check.py` only: the test pipeline (optional). |
| `CI` | unset | `scripts/sandbox_check.py` refuses to run when this is set: it talks to a real sandbox account and is run by the tester only. |

## Opt-in platform verification on Render

These checks are disabled unless the verification switch matches the exact host revision. Save provider credentials in service secret settings. Never put them in logs, documentation or chat. See [release checks](DEPLOY_SAFETY.md#provider-checks-after-deployment).

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPERATOR_LAUNCH_CHECK_SHA` | unset | Exact 40-character production revision on mbangai.com. Enables one check per release on the leader. Creates temporary Commas checkout links for both plans, checks amounts and removes verified links without charging anyone. Requests a signed webhook test. Tries a stock speech round trip and one five-second silent video at a live quote of at most USD 0.357, subject to existing spend controls. Clear after verification. |
| `OPERATOR_VERIFY_PROVIDERS_SHA` | unset | Full 40-character revision matching `RENDER_GIT_COMMIT`. Requests one leader check per matching process. Clear after verification. |
| `GHL_LOCATION_ID` | unset | Location bound to the platform private integration. Must also pass the owner sandbox allowlist. |
| `GHL_PRIVATE_INTEGRATION_TOKEN` | unset | Secret for the exact platform location read. Never used for customer workspaces. |
| `OPERATOR_ACTIVECAMPAIGN_API_URL` | unset | Platform account HTTPS origin, or the configured ACTIVECAMPAIGN_API_URL alias. |
| `OPERATOR_ACTIVECAMPAIGN_API_KEY` | unset | API key for that same platform account, or the configured ACTIVECAMPAIGN_API_KEY alias. |
| `TELEGRAM_BOT_TOKEN` | unset | Platform bot credential used only for the Telegram getMe identity call in this check. |
| `OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN` | unset | Optional dedicated sandbox credential for `OPERATOR_TEST_GHL_LOCATION_ID`. When present the read uses only that pair and never substitutes the platform credential. |

## Owner creative smoke tests

These optional inputs apply only to the manual smoke script. The offline dry run uses no credentials or network. An operator supplies fictional test media only for an explicitly authorised live run. Keep signed URLs private and out of the command line.

| Variable | Default | Purpose |
|---|---|---|
| `MBANG_SMOKE_STILL` | unset | HTTPS location of the fictional start image for animation, image references and transitions. |
| `MBANG_SMOKE_END` | unset | HTTPS location of the fictional end image for a first and last frame transition. |
| `MBANG_SMOKE_CLIP` | unset | HTTPS location of the fictional source clip for models that require a video reference. |

### Dedicated DEMO model evaluation

These variables belong to the local process running `scripts/live_model_eval.py`. No deployment configuration is needed. By default, use a separately provisioned DEMO account with empty memory and a private DEMO Hooks preview. With `--provision`, use owner authentication instead. The runner creates a disposable DEMO identity and preview, runs scenarios with a separate session and requests removal in a finally block. Public hosts must have separate DEMO storage. Check teardown in the scorecard, especially if a run is interrupted. Keep authentication values in the test environment and out of reports.

| Variable | Default | Purpose |
|---|---|---|
| `MBANG_OWNER_SESSION` | unset | Owner session for provisioning and teardown only. Takes precedence over password authentication. |
| `MBANG_OWNER_USER` | unset | Owner login for `--provision` when an owner session is unavailable. |
| `MBANG_OWNER_PASSWORD` | unset | Password for the owner login when using `--provision` without an owner session. |
| `MBANG_EVAL_USER` | unset | Dedicated DEMO login matching the runner's reserved address format. Required with password authentication. |
| `MBANG_EVAL_PASSWORD` | unset | Secret for that login when no session is provided. |
| `MBANG_EVAL_SESSION` | unset | Optional session cookie for that same dedicated account. Takes precedence over password login. |
| `MBANG_EVAL_MINI` | unset | Required private DEMO Hooks preview slug. The server checks ownership and topics before the test starts. |
| `MBANG_EVAL_ORIGIN` | unset | Optional exact HTTPS staging origin. The runner also accepts loopback and the production HTTPS origin. |
