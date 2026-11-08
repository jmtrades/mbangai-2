# Linux deployment as the repository defines it (A5)

Status: **prepared, never deployed.** Candidate `ce9851ce` on branch `windows-local-setup` (Windows 11 box). Nothing below has
run against a Linux host, a public domain, a certificate or a real multi-process layout. Every command named here exists in the
repository at this commit; where the repository has no command, the line says `missing: needs <X>`. Evidence labels as in
`docs/RELEASE_RUNBOOK.md`: BUILT (code present), CONTROLLED (exercised against a local fixture), BLOCKED (needs a host, money or a
decision this session does not have).

Sources read for this document: `deploy/Dockerfile`, `deploy/docker-compose.yml`, `deploy/Caddyfile`, `deploy/systemd/*`,
`deploy/README.md`, `deploy/healthcheck.sh`, `deploy/offsite_backup.sh`, `deploy/scale.env.example`, `deploy/.env.template`,
`deploy/smoke_local.sh`, `deploy/agentpc_install.sh`, `scripts/run.sh`, `scripts/workers.sh`, `scripts/jobworker.sh`,
`scripts/watchdog.sh`, `scripts/ensure_running.sh`, `scripts/ensure_venv.sh`, `scripts/ks_hydration_check.py`,
`scripts/deploy_prereqs.py`, `scripts/preflight_live.py`, `operator_ai/public_proxy.py`, `operator_ai/api_browser.py`,
`operator_ai/agentpc/browser_session.py`, `operator_ai/leader.py`, `operator_ai/jobworker.py`, `operator_ai/live_ops.py`,
`operator_ai/readiness.py`, `requirements.lock`, `web/package.json`.

## 1. Two supported shapes

The repository defines two installation shapes and one box-style process manager. They are not interchangeable; pick one per host.

| Shape | Defined by | Process manager | Proxy / TLS | Status |
|---|---|---|---|---|
| A. systemd on one Linux server | `deploy/systemd/operator-ai.service` + 3 timers, `deploy/Caddyfile`, `deploy/.env.template` | systemd (`Restart=always`) | Caddy 2.8+ installed on the host, Let's Encrypt | CONTROLLED on the box with `deploy/smoke_local.sh` (temp data dir, local http Caddy, `systemd-analyze --user verify`); never run as root on a Linux server |
| B. Docker Compose | `deploy/Dockerfile`, `deploy/docker-compose.yml` (services `app`, `caddy`, `backup`) | Docker `restart: unless-stopped` + image `HEALTHCHECK` | `caddy:2.8` container, ports 80/443(+udp) | syntax-checked only; **Docker is not installed on the box, the image has never been built** |
| Box watchdog (not a server shape) | `scripts/ensure_running.sh` -> `scripts/watchdog.sh` via cron, `scripts/workers.sh`, `scripts/public_prod.sh` | cron + bash watchdog, `pkill`, `/proc` | `operator_ai/public_proxy.py` on :8860 behind a free tunnel (cloudflared / ngrok / localtunnel) | the only layout that has actually run (on the Linux "box", not here). Hard-codes `/home/box/...` and `/workspace/...` paths |

Shape A and B run **one** uvicorn process (`operator_ai.app:app`) with the default `OPERATOR_ROLE=all`: HTTP, job workers, schedules
and the leader lock all in that process. The multi-process layout (section 6) exists only in the box scripts and in
`operator_ai/public_proxy.py`; neither the systemd unit set nor the compose file defines a second web process or a jobworker unit.

## 2. Paths and environment (no path is assumed by the code; each has a documented default)

| Variable | systemd (deploy/.env.template) | compose | Code default | Used by |
|---|---|---|---|---|
| `OPERATOR_DATA_DIR` | `/srv/operator-ai/data` | `/data` (volume `opai-data`) | `<repo>/data` | app (`config.DATA_DIR`), backup/restore, metrics, ledger |
| `OPERATOR_BACKUP_DIR` | `/srv/operator-ai/backups` | `/backups` (volume `opai-backups`) | `<repo>/backups` | `scripts/backup.sh`, retention, restore drill |
| `OPERATOR_EMB_DIR` | `/srv/operator-ai/data` | `/data` | `<repo>/data` | `operator_ai/embeddings.py` (model + vector cache) |
| `OPERATOR_KNOWLEDGE_STORE` | `/srv/operator-ai/app/data/knowledge_store` | `/knowledge_store` (read-only bind of `OPERATOR_KS_HOST_DIR`, default `../data/knowledge_store`) | `/workspace/operator-ai/data/knowledge_store` in `config.py`; `<repo>/data/knowledge_store` in the scripts | app read view, hydration check, backup pointer |
| `OPERATOR_KS_EXPECT_LFS` | `8` | `8` | `8` | `scripts/ks_hydration_check.py` |
| `OPERATOR_KS_LFS_LIST` | unset (uses `git lfs ls-files`) | `/app/.gitattributes` | unset | hydration check when the store is a mount without git |
| `OPERATOR_PORT` | `8850` | `8850` | `8850` | uvicorn bind, healthcheck |
| `OPERATOR_COOKIE_SECURE` | `1` | from `.env` | unset | session cookies (must be 1 behind HTTPS) |
| `OPERATOR_SESSION_DAYS` | `30` | from `.env` | | sign-in lifetime |
| `OPERATOR_KB_THIRD_PARTY_PUBLIC` | `1` | from `.env` | `1` | third-party KB material switch |
| `XAI_API_KEY` or `OPERATOR_SECRETS_FILE` | one of them | one of them | `SECRETS_FILE=/home/box/.config/growthops/secrets.env` | `operator_ai/llm.py` reads the key from env, else the file |
| `OPERATOR_LOG_DIR` | `/srv/operator-ai/data/logs` (unit `Environment=`) | unset | `<repo>/data/logs` | `scripts/ensure_venv.sh` only; the app writes `DATA_DIR/logs/errors.jsonl` regardless |
| `OPERATOR_DOMAIN`, `ACME_EMAIL` | required | required (`:?` in compose) | | Caddy site address and ACME account |
| `OPERATOR_UPSTREAM` | `127.0.0.1:8850` (Caddyfile default) | `app:8850` | | Caddy `reverse_proxy` |
| `FORWARDED_ALLOW_IPS` | n/a (`--forwarded-allow-ips 127.0.0.1` in the unit) | `*` (image ENV) | | uvicorn proxy headers; sign-in throttling sees the real client IP |
| `OPERATOR_ENV` | **not in the template** | not in compose | unset | `live_ops.production()` is true only for `production|prod|live`; it switches on the DEV_ONLY route guard (403) and the production reasons in `/readyz` |
| `OPERATOR_BUILD_SHA` / `OPERATOR_BUILD_STAMP` / `BUILD_STAMP` file | not in the template | not in the image | git `rev-parse HEAD` when the checkout has git | `readiness.candidate()`; in production an unidentified candidate makes `/readyz` 503 |
| `OPERATOR_OFFSITE_BACKUP` | optional | optional | empty = no copy | `deploy/offsite_backup.sh` (rclone if it contains `:` and rclone exists, else rsync) |
| `OPERATOR_WD_*` | box watchdog tuning | n/a | | `scripts/watchdog.sh`, `deploy/healthcheck.sh` (`OPERATOR_WD_FAILS`, `OPERATOR_WD_TIMEOUT`) |
| `OPERATOR_AGENTPC_BASE` / `_STAGE_BASE` | not in the template | not in compose | `/var/lib/mbang-agentpc` / `-stage` | `deploy/agentpc_install.sh`, `operator_ai/agentpc/sandbox.py` |
| `OPERATOR_OCR_PY` | not in the template | not in the image | `/home/box/.venvs/ocr/bin/python` | `operator_ai/threads.py` screenshot OCR (rapidocr in its own venv) |

Gaps in the templates: `OPERATOR_ENV=production` and `OPERATOR_BUILD_SHA` (or a `BUILD_STAMP` file) are needed for the production
readiness contract described in `docs/RELEASE_RUNBOOK.md` section 11 but appear in neither `deploy/.env.template` nor the image.
`missing: needs the two lines added to deploy/.env.template and a BUILD_STAMP step in the deploy procedure.`

## 3. Shape A, step by step (verbatim from `deploy/README.md`; every command exists)

```bash
# host: Ubuntu 24.04 / Debian 12+, 2 vCPU, 4 GB RAM, 20 GB disk (README minimum; see docs/CAPACITY_700.md for the 700-member sizing)
sudo useradd --system --create-home --home-dir /srv/operator-ai operator
sudo -u operator mkdir -p /srv/operator-ai/{app,data,backups}
sudo -u operator git clone <repo-url> /srv/operator-ai/app
cd /srv/operator-ai/app && sudo -u operator git checkout <release-commit> && sudo -u operator git lfs pull
cd /srv/operator-ai/app/web && npm ci && npm run build          # node 20; web/dist is not committed (Dockerfile builds it the same way)
cd /srv/operator-ai/app && scripts/ensure_venv.sh               # python3.13 venv from requirements.lock, stamped with the lock hash
OPERATOR_KNOWLEDGE_STORE=/srv/operator-ai/app/data/knowledge_store .venv/bin/python scripts/ks_hydration_check.py   # must print HYDRATED
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env && $EDITOR deploy/.env
.venv/bin/python scripts/preflight_live.py --env deploy/.env     # names what is missing, never prints values
.venv/bin/python scripts/deploy_prereqs.py --target linux        # exit 1 lists every missing REQUIRED binary/limit (see docs/LINUX_RUNTIME_REQUIREMENTS.md)
sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now operator-ai.service operator-ai-health.timer operator-ai-backup.timer operator-ai-logrotate.timer
sudo install -m 644 deploy/Caddyfile /etc/caddy/Caddyfile
sudo systemctl edit caddy      # [Service] Environment=OPERATOR_DOMAIN=... ACME_EMAIL=...
sudo mkdir -p /var/log/caddy && sudo chown caddy /var/log/caddy && sudo systemctl restart caddy
deploy/healthcheck.sh --ready && curl -fsS https://$OPERATOR_DOMAIN/ready
```

What the unit does (read from `deploy/systemd/operator-ai.service`): `User=operator`, `WorkingDirectory=/srv/operator-ai/app`,
`EnvironmentFile=/srv/operator-ai/app/deploy/.env`, `ExecStartPre=scripts/ensure_venv.sh` then
`ExecStartPre=.venv/bin/python scripts/ks_hydration_check.py` (start refused on an unhydrated store), `ExecStart=.venv/bin/uvicorn
operator_ai.app:app --host 127.0.0.1 --port ${OPERATOR_PORT} --proxy-headers --forwarded-allow-ips 127.0.0.1`, `Restart=always`,
`RestartSec=5`, `TimeoutStartSec=600` (first start builds the index and loads embeddings), `TimeoutStopSec=30`, `LimitNOFILE=65536`,
hardening `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=strict`, `ProtectHome=true`, `ReadWritePaths=/srv/operator-ai/data
/srv/operator-ai/backups /srv/operator-ai/app`, `ReadOnlyPaths=-/srv/operator-ai/app/data/knowledge_store`, `UMask=0077`.

Timers: `operator-ai-health.timer` (every 30 s after 3 min boot delay) runs `deploy/healthcheck.sh --restart` (restart only after
`OPERATOR_WD_FAILS`=4 consecutive missed `/health`; state file `/run/operator-ai-health.fails`); `operator-ai-backup.timer`
(`00/6:15`, persistent) runs `deploy/offsite_backup.sh` as `operator`; `operator-ai-logrotate.timer` (hourly) runs
`scripts/rotate_logs.sh` (copy-truncate, 20 MB x 5 gzipped).

Note on the hardening lines: `ProtectHome=true` and `ProtectSystem=strict` mean the service can only write under the three
`ReadWritePaths`. `OPERATOR_OCR_PY`'s default (`/home/box/.venvs/ocr/...`) and `config.SECRETS_FILE`'s default
(`/home/box/.config/growthops/secrets.env`) are unreachable under this unit; set `XAI_API_KEY` in `deploy/.env` or point
`OPERATOR_SECRETS_FILE` at a 0600 file under `/srv/operator-ai/`, and set `OPERATOR_OCR_PY` or accept "OCR not available".
`missing: needs an OCR venv step in the deploy procedure (rapidocr_onnxruntime is not in requirements.lock).`

## 4. Shape B, step by step (verbatim; never built)

```bash
git lfs pull && python scripts/ks_hydration_check.py
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env
OPERATOR_KS_HOST_DIR=$PWD/data/knowledge_store docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Image (`deploy/Dockerfile`): stage 1 `node:20-bookworm-slim` runs `npm ci` + `npm run build`; stage 2 `python:3.13-slim-bookworm`
installs `curl` and `tesseract-ocr` via apt, builds `/app/.venv` from `requirements.lock`, copies `operator_ai/`, `scripts/`,
`.gitattributes`, `deploy/healthcheck.sh`, `deploy/offsite_backup.sh` and `web/dist`; runs as uid 10001 `operator`; `VOLUME /data
/backups`; `HEALTHCHECK` every 30 s with a 600 s start period calling `/app/deploy/healthcheck.sh`; `CMD` runs
`scripts/ks_hydration_check.py` then `uvicorn ... --host 0.0.0.0 --port 8850 --proxy-headers --forwarded-allow-ips "*"`.
The image has **no** ffmpeg, poppler, Xvfb, xdotool, Chromium or faster-whisper: `scripts/deploy_prereqs.py --target linux` would
report ffmpeg, pdftotext, pdftoppm, chromium, Xvfb, VNC, websockify and bwrap as MISSING inside it. (The apt line installs
`tesseract-ocr`, which the app does not call: screenshot OCR goes through `OPERATOR_OCR_PY` + `scripts/ocr_image.py`, rapidocr.)
`missing: needs a Dockerfile revision for the media/browser/desktop binaries before shape B can serve the member computer.`

Compose: `app` exposes 8850 to the compose network only; `caddy` publishes 80/443; `backup` reuses the app image and loops
`deploy/offsite_backup.sh` every 21600 s; the knowledge store is a read-only bind mount; the ledger pointer in each backup needs the
same mount. `OPERATOR_DOMAIN` and `ACME_EMAIL` are mandatory (`${VAR:?...}`).

## 5. Proxy, TLS, long-lived responses

`deploy/Caddyfile`: automatic HTTPS for `{$OPERATOR_DOMAIN}`, HTTP->HTTPS redirect, `encode zstd gzip`, headers HSTS (1 year),
`X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`, `X-Frame-Options SAMEORIGIN` (removed for
`/embed*`, `/m/*`, `/mini/*`), `-Server`; `request_body max_size 60MB`; `reverse_proxy {$OPERATOR_UPSTREAM:127.0.0.1:8850}` with
`transport http { read_timeout 300s }`; no active health checks; access log to `/var/log/caddy/operator-ai.log` rolled at 20 MiB x 5.

What the app needs from the proxy, read from the code:

| Path | Transport in this build | Proxy requirement | Where |
|---|---|---|---|
| `GET /api/progress/stream` | Server-Sent Events (`text/event-stream`), `retry: 2000`, `id:` = seq, honours `Last-Event-ID`, keep-alive comment every 5 s, **ends after `max_s` <= 55 s** then the client reconnects | no response buffering (`X-Accel-Buffering: no` is set by the app; Caddy streams by default), read timeout >= 60 s (300 s configured) | `operator_ai/api_browser.py` `progress_stream` |
| `GET /api/progress/events?after=<seq>` | plain JSON polling (used by the chat UI) | none | same file |
| `GET /api/browser/sessions/{sid}/frame` | **HTTP polling**, PNG/JPEG per request, `X-Viewer-Token` (or `?vt=`) HMAC token, 90 s TTL | none beyond normal proxying; per-frame request rate = viewers x poll rate | `api_browser.py` line 152; `docs/MEMBER_COMPUTER_RUNTIME.md` section 4 |
| `POST /api/browser/...` control/input | HTTP POST with `X-Browser-Lease`, Origin/Referer checked | pass `Origin`/`Referer` through unchanged (Caddy does) | same |
| chat turn streaming (`api_agent.py`) | SSE `StreamingResponse` | as the progress stream | `operator_ai/api_agent.py` line 144 |
| WebSocket | **none**: `uvicorn` in `requirements.lock` has no `websockets`/`wsproto`, and no route uses it (`voice_audio.py`: "There is no websocket in this build") | nothing to configure; `443/udp` in compose is Caddy's HTTP/3, not WebSocket | `requirements.lock`, `docs/MEMBER_COMPUTER_RUNTIME.md` section 4 |

Caddy does not need an explicit WebSocket or SSE stanza for any of this. The one real constraint is `read_timeout 300s` >= the
longest SSE window (55 s) and the longest AI turn (`OPERATOR_LLM_TIMEOUT` default 75 s). `public_proxy.py` (box layout) sets
`httpx.Timeout(300, connect=5, pool=30)` and streams `aiter_raw()` chunks for the same reason.

TLS: Caddy obtains and renews the certificate; nothing in the repo manages certificates by hand. DNS A/AAAA and CAA are owner tasks
(BLOCKED here). `smoke_local.sh` validated the Caddyfile with `caddy validate` for a real domain string but never obtained a certificate.

## 6. Multi-process layout as the code defines it (BUILT; never run on a real multi-process host)

Pieces that exist:

* **Leader lock**: `operator_ai/leader.py` holds an exclusive `fcntl` lock on `DATA_DIR/run/leader.lock`; only the holder runs job
  workers, schedules, goal ticker, scheduler. `OPERATOR_ROLE=web` (from `deploy/scale.env`, sourced by `scripts/run.sh`) makes a
  process HTTP-only and never a leader; `python -m operator_ai.jobworker` (`scripts/jobworker.sh start|stop|status`) runs the background
  loops in a process with role `jobs`. Default role `all` = single-tier.
* **Per-process sticky routing**: `operator_ai/public_proxy.py` reads `OPERATOR_PUBLIC_UPSTREAMS="http://127.0.0.1:8850,http://127.0.0.1:8851,..."`.
  A member session token `T.<workspace>.<...>` is routed to worker `crc32(workspace) % N` (stable across restarts); the owner, sign-in,
  sign-up and anything without a member token go to worker 0 (started first, so it takes the leader lock). A background `/health` probe
  every 3 s marks a worker down after 2 misses and its members fail over to the next healthy worker; a connect error fails over at once
  (bodies are buffered). Rationale in the code: live chat turns stream from the memory of the process that started them.
* **Browser/desktop session ownership**: a live member-computer runtime lives in the process that started it (in-memory registry).
  Each web process sets `OPERATOR_WORKER_URL` to its own internal address (e.g. `http://127.0.0.1:8851`); the owning process's URL is
  stored in `browser_sessions.worker_url`. `operator_ai/api_browser.py` `browser_user` raises `WorkerElsewhere` for a `/api/browser/*`
  request that reaches a non-owner; `forward_to_owner` re-sends it (only to a local URL, with an HMAC `x-browser-forwarded` mark that
  stops loops) and the owner signs the member in again. Unreachable owner -> 503 `worker_elsewhere` with `Retry-After: 3`, never a
  second session or a false 404. Status in `capabilities()`: `multi_worker: unverified` ("tested against a stand-in process").
* **Box orchestration**: `scripts/workers.sh set N` starts :8851.. via `OPERATOR_PORT=<port> scripts/ensure_running.sh` (each with
  its own `scripts/watchdog.sh` and cron line), writes `data/public_prod/upstreams`, and restarts the :8860 proxy; `scripts/workers.sh
  status` prints RSS and `/readyz` per port. Followers answer `/ready` 503 by design (no job workers); wait on `/readyz`.

Pieces that do **not** exist for shapes A/B:

* `missing: needs a systemd template unit (operator-ai@<port>.service) or compose replicas that set OPERATOR_PORT, OPERATOR_ROLE=web
  and OPERATOR_WORKER_URL per process, plus an operator-ai-jobworker.service for python -m operator_ai.jobworker.`
* `missing: needs Caddy configured to route via public_proxy.py (OPERATOR_UPSTREAM=127.0.0.1:8860 with OPERATOR_PUBLIC_UPSTREAMS set)
  or a Caddy-level equivalent of the per-workspace sticky rule; the Caddyfile today has a single upstream.`
* `missing: needs OPERATOR_WORKER_URL in deploy/.env.template (documented in docs/MEMBER_COMPUTER_RUNTIME.md section 7 only).`
* `missing: needs a real multi-process run of tests/test_ent_multiprocess.py and the browser forwarding path on Linux (the Windows
  run of test_ent_multiprocess is listed as not passable in docs/TEST_EXCLUSIONS_WINDOWS.md section C).`

## 7. Readiness checklist bound to candidate SHA + config digest

The deployment is "ready to be attempted" only when every line below is recorded against the same candidate and the same config digest.

Candidate identity: `git rev-parse HEAD` on the deployed checkout, or `OPERATOR_BUILD_SHA` / `BUILD_STAMP` when there is no git
(`readiness.candidate()`; shown by `/healthz` and `/readyz`). Config digest: `sha256sum deploy/.env` **is not usable** (it contains the
key); use the names-only snapshot the backup writes (`MANIFEST.json` -> `config.names` + allow-listed values, from
`scripts/state_backup.py config_snapshot()`), or `missing: needs a scripts/ command that prints sha256 over sorted OPERATOR_* names +
allow-listed values without secrets.`

| # | Check | Command (exists) | Pass condition | Evidence today |
|---|---|---|---|---|
| 1 | Release pin recorded | `git rev-parse HEAD`, `git lfs ls-files --long` | SHA written in the release ticket; 8 LFS oids listed | `ce9851ce`, 8 payloads expected (`OPERATOR_KS_EXPECT_LFS=8`) |
| 2 | Knowledge store hydrated on the target | `.venv/bin/python scripts/ks_hydration_check.py --deep` | prints `HYDRATED`, exit 0 | BLOCKED (no target) |
| 3 | Venv matches lock | `scripts/ensure_venv.sh` | exit 0 | BLOCKED (POSIX venv) |
| 4 | Web UI built from this pin | `cd web && npm ci && npm run build` | `web/dist/door.html` and `door-assets.json` present | web/dist exists on the box from an earlier build; not tied to a SHA |
| 5 | Required binaries and limits | `.venv/bin/python scripts/deploy_prereqs.py --target linux --json` | `missing_required: []` | BLOCKED; on Windows: poppler, tesseract, Playwright Chromium absent |
| 6 | Settings present, no values printed | `.venv/bin/python scripts/preflight_live.py --env deploy/.env` | exit 0 | BLOCKED (no deploy/.env) |
| 7 | Production switches | `grep -E '^(OPERATOR_ENV|OPERATOR_BUILD_SHA|OPERATOR_COOKIE_SECURE)=' deploy/.env` | `OPERATOR_ENV=production`, SHA set or git present, cookie secure = 1 | template lacks the first two (section 2) |
| 8 | Units parse | `systemd-analyze verify deploy/systemd/*.service deploy/systemd/*.timer` | no errors | CONTROLLED (`--user verify` in smoke_local.sh) |
| 9 | Caddyfile valid for the domain | `OPERATOR_DOMAIN=<d> ACME_EMAIL=<e> caddy validate --config deploy/Caddyfile` | `Valid configuration` | CONTROLLED locally; certificate BLOCKED |
| 10 | Liveness / readiness | `deploy/healthcheck.sh` and `deploy/healthcheck.sh --ready`; `curl -fsS https://$OPERATOR_DOMAIN/readyz` | `healthy`, `ready`, `/readyz` 200 with `candidate.sha` = #1 | BLOCKED |
| 11 | DEV_ONLY guard live | `curl -s -o /dev/null -w '%{http_code}' https://$OPERATOR_DOMAIN/api/auth/demo` | 403 in production | CONTROLLED by `tests/test_production_isolation.py` |
| 12 | Backup + verified restore on the target | `scripts/backup.sh` then `scripts/restore.sh <archive> --check` | both exit 0 | CONTROLLED on a temp dir here (see docs/BACKUP_RESTORE_DR.md) |
| 13 | Full DR rehearsal | `.venv/bin/python scripts/state_backup.py backup --data $OPERATOR_DATA_DIR --out $OPERATOR_BACKUP_DIR --ks full`, then `... rehearse <archive> --dest $(mktemp -d)/rh` | `full disaster recovery proven: True` | not run with a store (see docs/BACKUP_RESTORE_DR.md) |
| 14 | Linux-only suites pass on the target | `pytest -q tests/test_deploy_bundle.py tests/test_reliability.py tests/test_watchdog_policy.py tests/test_ent_multiprocess.py tests/test_backup_restore.py`; `OPERATOR_DESKTOP_REAL=1 pytest -q tests/test_member_computer_lifecycle.py::test_linux_desktop_real`; `AGENTPC_REAL=1 pytest -q tests/test_agentpc.py::test_real_sandbox_escapes` | all pass | **never run anywhere this session**; listed as not passable on Windows in docs/TEST_EXCLUSIONS_WINDOWS.md |
| 15 | Firewall | host firewall rules | only 80 and 443 open; 8850/8860 on 127.0.0.1 | BLOCKED |
| 16 | Off-site backup target and vault key escrow decided | `OPERATOR_OFFSITE_BACKUP` set; escrow location recorded | owner decision | BLOCKED (see docs/BACKUP_RESTORE_DR.md) |
| 17 | Rollback rehearsed | `docs/RELEASE_RUNBOOK.md` section 4 | revert order + pre-release archive named | not rehearsed |

## 8. What is NOT yet proven (honest list)

* No deployment has happened: no Linux host, domain, certificate, DNS, firewall, or systemd-as-root run.
* The Docker image has never been built; the compose file has only been parsed.
* The Linux-only tests (`docs/TEST_EXCLUSIONS_WINDOWS.md` sections A, B, D) have not run on any host during this work.
* The multi-process layout (web x N + jobworker + sticky proxy + browser forwarding) has only been exercised against stand-ins and on
  the box's cron layout; shapes A and B do not define it at all.
* The member computer (browser/desktop) and voice have no Linux runtime proof: see `docs/LINUX_RUNTIME_REQUIREMENTS.md`.
* `OPERATOR_ENV=production` has never been set on a running instance; the production branch of `/readyz` (candidate identified,
  split database layout, guard installed) is CONTROLLED by unit tests only.
* The Caddyfile's `read_timeout 300s` and the SSE 55 s window have not been exercised through a real Caddy on a public address.
* Capacity: `docs/CAPACITY_700.md` measured transport on Windows only; no AI, browser or voice capacity figure exists.
