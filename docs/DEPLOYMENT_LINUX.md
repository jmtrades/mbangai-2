# Linux deployment as the repository defines it (A5)

Status: **prepared, never deployed.** Candidate `ce9851ce` on branch `windows-local-setup` (Windows 11 box). Nothing below has
run against a Linux host, a public domain, a certificate or a real multi-process layout. Every command named here exists in the
repository at this commit; where the repository has no command, the line says `missing: needs <X>`. The units, template lines, Caddyfile
comments and Dockerfile packages added on 8 Nov 2026 (sections 2, 3, 4 and 6) are checked by reading them in `tests/test_dr_gaps.py`; **none of it has run on a
Linux host, and `systemd-analyze` and `caddy validate` were not available to check them.** Evidence labels as in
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
and the leader lock all in that process. The multi-process layout (section 6) has run only in the box scripts; Shape A now also defines it in
optional units that have not run. The compose file still defines one web process.

## 2. Paths and environment (no path is assumed by the code; each has a documented default)

| Variable | systemd (deploy/.env.template) | compose | Code default | Used by |
|---|---|---|---|---|
| `OPERATOR_DATA_DIR` | `/srv/operator-ai/data` | `/data` (volume `opai-data`) | `<repo>/data` | app (`config.DATA_DIR`), backup/restore, metrics, ledger |
| `OPERATOR_BACKUP_DIR` | `/srv/operator-ai/backups` | `/backups` (volume `opai-backups`) | `<repo>/backups` | `scripts/backup.sh`, retention, restore drill |
| `OPERATOR_EMB_DIR` | `/srv/operator-ai/data` | `/data` | `<repo>/data` | `operator_ai/embeddings.py` (model + vector cache) |
| `OPERATOR_KNOWLEDGE_STORE` | `/srv/operator-ai/app/data/knowledge_store` | `/knowledge_store` (read-only bind of `OPERATOR_KS_HOST_DIR`, default `../data/knowledge_store`) | `<repo>/data/knowledge_store` (`config.py` and the scripts) | app read view, hydration check, backup pointer |
| `OPERATOR_KS_EXPECT_LFS` | `8` | `8` | `8` | `scripts/ks_hydration_check.py` |
| `OPERATOR_KS_LFS_LIST` | unset (uses `git lfs ls-files`) | `/app/.gitattributes` | unset | hydration check when the store is a mount without git |
| `OPERATOR_KB_PACK_PATH` | unset | unset | unset | proof runs only: the directory of one existing built pack (`.../kbpack_<sig>`), opened as it is and never rebuilt (`operator_ai/index.py`, `scripts/e2e_http_goals.py --pack-path`). Leave unset on a serving deploy: new documents are not picked up while it is set |
| `OPERATOR_PORT` | `8850` | `8850` | `8850` | uvicorn bind, healthcheck |
| `OPERATOR_COOKIE_SECURE` | `1` | from `.env` | unset | session cookies (must be 1 behind HTTPS) |
| `OPERATOR_SESSION_DAYS` | `30` | from `.env` | | sign-in lifetime |
| `OPERATOR_KB_THIRD_PARTY_PUBLIC` | `1` | from `.env` | `1` | third-party KB material switch |
| `XAI_API_KEY` or `OPERATOR_SECRETS_FILE` | one of them | one of them | `XAI_API_KEY` unset; `config.SECRETS_FILE` = `/etc/operator-ai/secrets.env` (optional; not read on the public host unless set on purpose) | `operator_ai/llm.py` reads the key from env, else the file |
| `OPERATOR_LOG_DIR` | `/srv/operator-ai/data/logs` (unit `Environment=`) | unset | `<repo>/data/logs` | `scripts/ensure_venv.sh` only; the app writes `DATA_DIR/logs/errors.jsonl` regardless |
| `OPERATOR_DOMAIN`, `ACME_EMAIL` | required | required (`:?` in compose) | | Caddy site address and ACME account |
| `OPERATOR_UPSTREAM` | `127.0.0.1:8850` (Caddyfile default) | `app:8850` | | Caddy `reverse_proxy` |
| `FORWARDED_ALLOW_IPS` | n/a (`--forwarded-allow-ips 127.0.0.1` in the unit) | `*` (image ENV) | | uvicorn proxy headers; sign-in throttling sees the real client IP |
| `OPERATOR_ENV` | `production` | from `.env` | unset | `live_ops.production()` is true only for `production|prod|live`; it switches on the DEV_ONLY route guard (403) and the production reasons in `/readyz`, including the refusal of the single-file database layout (`db.split()`) |
| `OPERATOR_BUILD_SHA` / `OPERATOR_BUILD_STAMP` / `BUILD_STAMP` file | `OPERATOR_BUILD_SHA=` blank | from `.env`; **must be filled for the image**, which has no git | git `rev-parse HEAD` when the checkout has git | `readiness.candidate()`; in production an unidentified candidate makes `/readyz` 503 |
| `OPERATOR_WORKER_URL` | blank; `operator-ai-web@.service` sets it per process | blank | empty | `agentpc/browser_session.py` (section 6) |
| `OPERATOR_PUBLIC_UPSTREAMS` | blank; multi-process only | blank | empty | `operator_ai/public_proxy.py` |
| `OPERATOR_BACKUP_KEY_FILE`, `OPERATOR_DR_KEEP` | blank, `4` | not used | no encryption, 4 | `deploy/dr_weekly.sh` |
| `OPERATOR_OFFSITE_BACKUP` | optional | optional | empty = no copy | `deploy/offsite_backup.sh` (rclone if it contains `:` and rclone exists, else rsync) |
| `OPERATOR_WD_*` | box watchdog tuning | n/a | | `scripts/watchdog.sh`, `deploy/healthcheck.sh` (`OPERATOR_WD_FAILS`, `OPERATOR_WD_TIMEOUT`) |
| `OPERATOR_AGENTPC_BASE` / `_STAGE_BASE` | not in the template | not in compose | `/var/lib/mbang-agentpc` / `-stage` | `deploy/agentpc_install.sh`, `operator_ai/agentpc/sandbox.py` |
| `OPERATOR_OCR_PY` | `/srv/operator-ai/ocr-venv/bin/python` | same value from `.env`; no such path in the image, so "OCR not available" | `/srv/operator-ai/ocr-venv/bin/python` | `operator_ai/threads.py` screenshot OCR (rapidocr in its own venv) |

Template gap closed: `tests/test_dr_gaps.py` checks that every variable in `deploy/.env.template` appears in the code, scripts or deploy files.
Fill `OPERATOR_BUILD_SHA` at release time where there is no git. Nothing writes it automatically, so the release procedure must.

Git LFS: the knowledge store's 8 large payloads are Git LFS objects. On a fresh clone run `git lfs install && git lfs pull` (the two together: without `git lfs install` git leaves ~130-byte pointer files and the pull does nothing useful). `/ready` reports it: `ks_hydration` is `ok`, `pointer_files` or `missing_files`, `lfs` carries the counts, and pointer files make `/ready` answer 503 with the reason and the fix. The startup log says the same. `scripts/ks_hydration_check.py` is the full check (it also hashes every payload).

## 3. Shape A, step by step (verbatim from `deploy/README.md`; every command exists)

```bash
# host: Ubuntu 24.04 / Debian 12+, 2 vCPU, 4 GB RAM, 20 GB disk (README minimum; see docs/CAPACITY_700.md for the 700-member sizing)
sudo useradd --system --create-home --home-dir /srv/operator-ai operator
sudo -u operator mkdir -p /srv/operator-ai/{app,data,backups}
sudo -u operator git clone <repo-url> /srv/operator-ai/app
cd /srv/operator-ai/app && sudo -u operator git checkout <release-commit> && sudo -u operator git lfs install --local && sudo -u operator git lfs pull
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
`ExecStartPre=.venv/bin/python scripts/ks_hydration_check.py` (start refused on an unhydrated store), `ExecStart=/bin/sh -c` setting the two paths below, then
`exec .venv/bin/uvicorn operator_ai.app:app --host 127.0.0.1 --port ${OPERATOR_PORT} --proxy-headers --forwarded-allow-ips 127.0.0.1`, `Restart=always`,
`RestartSec=5`, `TimeoutStartSec=600` (first start builds the index and loads embeddings), `TimeoutStopSec=30`, `LimitNOFILE=65536`,
hardening `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=strict`, `ProtectHome=true`, `ReadWritePaths=/srv/operator-ai/data
/srv/operator-ai/backups /srv/operator-ai/app`, `ReadOnlyPaths=-/srv/operator-ai/app/data/knowledge_store`, `UMask=0077`.

Timers: `operator-ai-health.timer` (every 30 s after 3 min boot delay) runs `deploy/healthcheck.sh --restart` (restart only after
`OPERATOR_WD_FAILS`=4 consecutive missed `/health`; state file `/run/operator-ai-health.fails`); `operator-ai-backup.timer`
(`00/6:15`, persistent) runs `deploy/offsite_backup.sh` as `operator`; `operator-ai-logrotate.timer` (hourly) runs
`scripts/rotate_logs.sh` (copy-truncate, 20 MB x 5 gzipped).

Cold start and the health timer (audit of 596beae5, item 28). On a fresh disk the knowledge index is built at the first start, which
took about four minutes on the audit run. The health timer's first check is 3 minutes after boot and it restarts the service after 4
missed `/health` answers 30 seconds apart, so a start that kept the port closed for the build was restarted at about five minutes. With
`OPERATOR_ENV=production` the build now runs on a background thread: the port opens at once, `/health` answers (so the timer counts no
miss), and `/ready` answers 503 with `"status": "building_index"` and a reason that starts "building index" until the build is done,
then 200. A request that needs the index before then waits for it. `OPERATOR_INDEX_BACKGROUND=1` / `0` forces this on / off; unset it
is on in production and on Render (B-02, 2 Dec 2026). A start no longer builds the big index inside the web process: with no pack for
the store's signature it serves the newest pack there is (the previous signature) or, on a disk with no pack at all, an empty index that
makes chat say "The lesson library is warming up after an update. Try again in a minute." and `/ready` answer 503 `"warming_index"`,
while `scripts/kb_pack.py` builds the new pack in its own low-memory process (it streams the documents; no Counter per chunk). Stores of
at most `OPERATOR_KB_INLINE_MAX_DOCS` documents (default 1000: tests, sandboxes) are still built in-process. The start prints one line,
`INFO index ready: kind=... sig=... chunks=... rss_mb=... peak_rss_mb=...`. On Render, a health check path of `/ready` keeps traffic on
the previous instance until the library is loaded. `/ready` also answers 503 while
free space in the data directory is below `THROTTLE_MIN_FREE_MB` (`"status": "storage_low"`), and in production while
`OPERATOR_DRAFT_PREVIEW_OPEN` or `OPERATOR_LLM_STUB` is on (`"status": "test_switch_on"`). Not run on a Linux host.

Note on the hardening lines: `ProtectHome=true` and `ProtectSystem=strict` mean the service can only write under the three
`ReadWritePaths`. The code's defaults are `/srv/operator-ai/ocr-venv/bin/python` for `OPERATOR_OCR_PY` (`operator_ai/threads.py`) and
`/etc/operator-ai/secrets.env` for `config.SECRETS_FILE` (`operator_ai/config.py`); neither is under a home directory, and `/etc` is
readable under this unit. **The units still set both explicitly:** `operator-ai.service`,
`operator-ai-web@.service` and `operator-ai-jobworker.service` use `/srv/operator-ai/secrets.env` and `/srv/operator-ai/ocr-venv/bin/python` when
`deploy/.env` leaves those blank, and a value in `deploy/.env` still wins. They do this in the `ExecStart` shell because systemd lets an `EnvironmentFile`
override `Environment=`, and a blank `KEY=` line counts. The template's `OPERATOR_SECRETS_FILE=` stays blank on purpose: a filled value would make
`preflight_live.py` report a key that may not exist. Not run on a Linux host.
`missing: needs an OCR venv step in the deploy procedure (rapidocr_onnxruntime is not in requirements.lock).` No `/home/box` default is left in the `operator_ai` package: the video downloader is read from `OPERATOR_YTDLP` only (unset = public Loom / Vimeo links get an honest "upload the file" answer; PATH is never searched). The box-only scripts still name box paths and are not part of a deployment: `scripts/kb_ingest.py` (`YTDLP`), `scripts/public_prod.sh`, `scripts/public_ts.sh`, `scripts/export_clean.sh`.

Optional weekly DR: `sudo systemctl enable --now operator-ai-dr.timer` (off by default; `docs/BACKUP_RESTORE_DR.md` section 8).

## 4. Shape B, step by step (verbatim; never built)

```bash
git lfs install && git lfs pull && python scripts/ks_hydration_check.py
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env
OPERATOR_KS_HOST_DIR=$PWD/data/knowledge_store docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Image (`deploy/Dockerfile`): stage 1 `node:20-bookworm-slim` runs `npm ci` + `npm run build`; stage 2 `python:3.13-slim-bookworm`
installs `curl` and `tesseract-ocr` via apt, builds `/app/.venv` from `requirements.lock`, copies `operator_ai/`, `scripts/`,
`.gitattributes`, `deploy/healthcheck.sh`, `deploy/offsite_backup.sh` and `web/dist`; runs as uid 10001 `operator`; `VOLUME /data
/backups`; `HEALTHCHECK` every 30 s with a 600 s start period calling `/app/deploy/healthcheck.sh`; `CMD` runs
`scripts/ks_hydration_check.py` then `uvicorn ... --host 0.0.0.0 --port 8850 --proxy-headers --forwarded-allow-ips "*"`.
**The Dockerfile is UNBUILT.** Its apt line now also has `ffmpeg`, `poppler-utils` and `desktop_runtime.DEB_PACKAGES` (`xvfb`, `xauth`, `xdotool`, `x11-apps`,
`mousepad`, `galculator`), since the Debian bookworm base makes those plain apt packages. Whether they all resolve is unproven until a build runs. Still missing from the image:
| Missing | Why it is not an apt line | What it needs |
|---|---|---|
| Chromium for the member browser | `playwright==1.64.0` drives its own build; `deploy_prereqs.py` looks in `ms-playwright`, and `browser_session._channels()` uses a distro binary only through `OPERATOR_MEMBER_BROWSER_CHANNELS` | as root before `USER operator`: set `PLAYWRIGHT_BROWSERS_PATH` to a shared path, then `.venv/bin/python -m playwright install --with-deps chromium` |
| `bwrap` + agentpc launcher | installed by `deploy/agentpc_install.sh`, and a container needs extra privileges for namespaces | a decision on whether shape B serves the sandbox at all |
| faster-whisper, rapidocr | not in `requirements.lock` | reviewed wheels, then a lock change or OCR venv |

(The apt line also installs `tesseract-ocr`, which the app does not call: screenshot OCR goes through `OPERATOR_OCR_PY` + `scripts/ocr_image.py`, rapidocr. `deploy_prereqs.py` still requires it.)
`deploy_prereqs.py --target linux` no longer asks for VNC or websockify: its desktop rows now come from `desktop_runtime.py` (`BIN_ROLES`, `CAPTURE`, `apps()`), and frames reach the viewer by HTTP polling. Tested with a stubbed PATH on Windows, not on a Linux host.

Compose: `app` exposes 8850 to the compose network only; `caddy` publishes 80/443; `backup` reuses the app image and loops
`deploy/offsite_backup.sh` every 21600 s; the knowledge store is a read-only bind mount; the ledger pointer in each backup needs the
same mount. `OPERATOR_DOMAIN` and `ACME_EMAIL` are mandatory (`${VAR:?...}`).

## 5. Proxy, TLS, long-lived responses

`deploy/Caddyfile`: automatic HTTPS for `{$OPERATOR_DOMAIN}`, HTTP->HTTPS redirect, `encode zstd gzip`, headers HSTS (1 year),
`X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`, `X-Frame-Options SAMEORIGIN` (removed for
`/embed*`, `/m/*`, `/mini/*`), `-Server`; `request_body max_size 60MB`; `reverse_proxy {$OPERATOR_UPSTREAM:127.0.0.1:8850}` with
`transport http { read_timeout 300s }`; no active health checks; access log to `/var/log/caddy/operator-ai.log` rolled at 20 MiB x 5.
A comment block at the top holds the multi-process options (section 6).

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

Pieces added for shape A (config only; **none of it has run on a Linux host**):

* `deploy/systemd/operator-ai-web@.service`: one process per port; `%i` sets `OPERATOR_PORT`, `OPERATOR_ROLE=web` and `OPERATOR_WORKER_URL=http://127.0.0.1:%i`
  in the `ExecStart` shell, because `deploy/.env` carries `OPERATOR_PORT` and would override `Environment=`. Also reads `deploy/scale.env` if present, like `scripts/run.sh`.
* `deploy/systemd/operator-ai-jobworker.service`: `python -m operator_ai.jobworker`, restarted by systemd (`scripts/jobworker.sh` is the box's nohup supervisor).
  It runs `ensure_venv.sh`; web units start after it, so they don't rebuild the venv at the same time.
* `deploy/systemd/operator-ai-proxy.service`: `public_proxy.py` on 127.0.0.1:8860. Added beyond the web and jobworker units because the per-workspace routing lives there.
  It is also the box's access lockdown, with its own defaults (for example, webhooks are refused unless `OPERATOR_PUBLIC_ALLOW_WEBHOOKS=1`); check those before using it for a public site.
* `deploy/Caddyfile`: comment block with option A (through the proxy) and option B (`lb_policy cookie`, per browser rather than per workspace).

```bash
# instead of operator-ai.service. In deploy/.env: OPERATOR_PUBLIC_UPSTREAMS=http://127.0.0.1:8850,http://127.0.0.1:8851
sudo systemctl disable --now operator-ai.service operator-ai-health.timer
sudo systemctl enable --now operator-ai-jobworker.service operator-ai-web@8850.service operator-ai-web@8851.service operator-ai-proxy.service
sudo systemctl edit caddy      # [Service] Environment=OPERATOR_UPSTREAM=127.0.0.1:8860
```

Still missing:

* `missing: needs a hang check for this layout.` `healthcheck.sh --restart` can only restart `operator-ai.service`, which would stop the web units, so `operator-ai-web@` declares
  `Conflicts=` with that timer. Crashes restart through `Restart=always`, and the proxy fails a frozen worker over, but nothing restarts a frozen process.
* `missing: needs compose replicas for shape B.`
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
| 5 | Required binaries and limits (now also: every `vault.bin` has its key) | `.venv/bin/python scripts/deploy_prereqs.py --target linux --json` | `missing_required: []` | BLOCKED; on Windows: poppler, tesseract, Playwright Chromium absent |
| 6 | Settings present, no values printed | `.venv/bin/python scripts/preflight_live.py --env deploy/.env` | exit 0 | BLOCKED (no deploy/.env) |
| 7 | Production switches | `grep -E '^(OPERATOR_ENV|OPERATOR_BUILD_SHA|OPERATOR_COOKIE_SECURE)=' deploy/.env` | `OPERATOR_ENV=production`, SHA set or git present, cookie secure = 1 | all three are in the template (section 2); BLOCKED on a host |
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
  the box's cron layout. Shape A now defines it in units that have never run; shape B does not define it.
* The weekly DR timer, the `ExecStart` shell change in `operator-ai.service` and the new template lines have never run on a host.
* The member computer (browser/desktop) and voice have no Linux runtime proof: see `docs/LINUX_RUNTIME_REQUIREMENTS.md`.
* `OPERATOR_ENV=production` has never been set on a running instance; the production branch of `/readyz` (candidate identified,
  split database layout, guard installed) is CONTROLLED by unit tests only.
* The Caddyfile's `read_timeout 300s` and the SSE 55 s window have not been exercised through a real Caddy on a public address.
* Capacity: `docs/CAPACITY_700.md` measured transport on Windows only; no AI, browser or voice capacity figure exists.
