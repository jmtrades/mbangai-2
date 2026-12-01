# Deploying MBang AI (prepared, NOT deployed)

Nothing here has been run against a real server, domain or certificate. It has been tested **on the box only** with
`deploy/smoke_local.sh` (see "What was tested" at the end). A server and a domain are purchases, so they need Junior's yes first.

Two ways to install. Pick one.

## A. One Linux server with systemd (recommended, simplest)
Needs: Ubuntu 24.04 / Debian 12+, 2 vCPU, 4 GB RAM, 20 GB disk; Python 3.13; Caddy 2.8+; a domain whose DNS A/AAAA record points at the server.

```bash
# 1. user + folders
sudo useradd --system --create-home --home-dir /srv/operator-ai operator
sudo -u operator mkdir -p /srv/operator-ai/{app,data,backups}
# 2. code + the permanent knowledge store: a git checkout of the release pin WITH its LFS payloads
#    (data/knowledge_store is committed; its 8 large payloads are Git LFS objects). App state lives in /srv/operator-ai/data.
sudo -u operator git clone <repo-url> /srv/operator-ai/app
cd /srv/operator-ai/app && sudo -u operator git checkout <release-commit> && sudo -u operator git lfs install --local && sudo -u operator git lfs pull
#    web UI: build once on the server (node 20) or copy web/dist from the box
cd /srv/operator-ai/app/web && npm ci && npm run build
# 3. knowledge store hydration (course transcripts, SOPs, method and KB are read from its views/current; licence: owner tenant only)
#    On Linux views/current is a relative symlink; if a checkout left it as a text file, rebuild the view before starting.
OPERATOR_KNOWLEDGE_STORE=/srv/operator-ai/app/data/knowledge_store .venv/bin/python scripts/ks_hydration_check.py
#      -> "HYDRATED": ledger readable, view complete, counts, and all 8 LFS payloads present (not pointers) with matching sha256.
#         The service runs the same check as ExecStartPre and refuses to start when it fails.
# 4. data: start empty, OR carry the box workspace over with a verified archive
#      on the box:     scripts/backup.sh            -> backups/data_<ts>.tgz  (all DBs + schema versions, tenants/, file sets,
#                                                      encrypted vault.bin files, knowledge-store pointer; 0600)
#      on the server:  OPERATOR_DATA_DIR=/srv/operator-ai/data scripts/restore.sh data_<ts>.tgz --check   (verify only)
#                      OPERATOR_DATA_DIR=/srv/operator-ai/data scripts/restore.sh data_<ts>.tgz           (all-or-nothing)
#      vault KEYS (data/secrets/vault.key, data/tenants/<id>/secrets/vault.key) are NOT in archives unless
#      OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1; they are escrowed separately (Builder-owned). Copy them by hand keeping mode 600,
#      or re-enter the connections (a vault without its key can't be read).
# 5. settings
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env && $EDITOR deploy/.env
python3 scripts/preflight_live.py --env deploy/.env      # lists what is still missing, never prints values
# 6. app + timers
sudo cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now operator-ai.service operator-ai-health.timer operator-ai-backup.timer operator-ai-logrotate.timer
# 7. HTTPS (Caddy gets and renews the Let's Encrypt certificate itself)
sudo install -m 644 deploy/Caddyfile /etc/caddy/Caddyfile
sudo systemctl edit caddy     # add:  [Service]
                              #       Environment=OPERATOR_DOMAIN=ops.example.com ACME_EMAIL=you@example.com
sudo mkdir -p /var/log/caddy && sudo chown caddy /var/log/caddy && sudo systemctl restart caddy
# 8. check
deploy/healthcheck.sh --ready && curl -fsS https://$OPERATOR_DOMAIN/ready
```
The `operator-ai-health` timer restarts the service only after 4 slow checks in a row (a dead process is restarted by systemd at once).
Cold start: with `OPERATOR_ENV=production` the port opens before the knowledge index is built (about four minutes on a fresh disk). `/health` answers at once, so the timer counts no miss; `/ready` answers 503 with the reason "building index" until the build is done (`OPERATOR_INDEX_BACKGROUND=0` restores the old blocking start; details in `docs/DEPLOYMENT_LINUX.md` section 3). `/ready` is also 503 while free disk in the data directory is below `THROTTLE_MIN_FREE_MB`, or while `OPERATOR_DRAFT_PREVIEW_OPEN` / `OPERATOR_LLM_STUB` is on in production. Every variable is listed in `docs/ENV_VARS.md`.
Firewall: open 80 and 443 only. Port 8850 listens on 127.0.0.1.

## B. Docker Compose
```bash
git lfs install && git lfs pull && python scripts/ks_hydration_check.py             # the store the container will mount, hydrated
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env    # fill OPERATOR_DOMAIN, ACME_EMAIL, XAI_API_KEY
OPERATOR_KS_HOST_DIR=$PWD/data/knowledge_store \
  docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```
The knowledge store is mounted read-only at `/knowledge_store`; the container runs `scripts/ks_hydration_check.py` before uvicorn
and exits when the store is not hydrated (no LFS pointers, view complete, 8 payload hashes match).
Services: `app` (not published, `FORWARDED_ALLOW_IPS=*` so sign-in throttling sees real client IPs through Caddy),
`caddy` (80/443, automatic HTTPS), `backup` (backup every 6 h into the `opai-backups` volume, plus off-site if set).
Docker is not installed on the box, so the Dockerfile and compose file are **syntax-checked only, not built**.
Image OCR uses a separate OCR venv on the box and is not in the image (screenshot reading falls back to "not available").

## Optional units (off by default; none has run on a Linux host)
`sudo cp deploy/systemd/*` also copies these. Nothing enables them unless you do.
- Weekly full backup + restore rehearsal: `sudo systemctl enable --now operator-ai-dr.timer` (`docs/BACKUP_RESTORE_DR.md` section 8).
- Several web processes: `operator-ai-web@<port>`, `operator-ai-jobworker`, `operator-ai-proxy`, instead of `operator-ai` and its health timer (`docs/DEPLOYMENT_LINUX.md` section 6).

## Day-2 operations
| Task | Command |
|---|---|
| Health | `deploy/healthcheck.sh` (liveness) · `deploy/healthcheck.sh --ready` |
| Logs | `journalctl -u operator-ai -f` · Caddy: `/var/log/caddy/operator-ai.log` (rolled at 20 MB × 5) |
| Backup now | `scripts/backup.sh` (operator.db + every tenant DB, online SQLite backup, keeps 20, 0600) |
| Off-site copy | set `OPERATOR_OFFSITE_BACKUP=remote:path` (rclone) or `user@host:path` (rsync) |
| Check a backup | `scripts/restore.sh backups/data_<ts>.tgz --check` (every file's sha256, DB integrity, schema versions, knowledge-store pointer; changes nothing) |
| Restore | `systemctl stop operator-ai && scripts/restore.sh backups/data_<ts>.tgz && systemctl start operator-ai` (all-or-nothing; replaced files kept as `.pre_restore_<ts>`; refuses partial/legacy archives) |
| Knowledge store | `scripts/ks_hydration_check.py [--deep] [--json]` (read-only; also runs before every start) |
| Release, rollback, restore rehearsal, load plan | `docs/RELEASE_RUNBOOK.md` |
| Disk | `scripts/prune_caches.py` (dry run) · `--apply` removes stale index/embedding caches |
| Update | `git pull` (or rsync) → `npm run build` in web/ → `systemctl restart operator-ai` (ensure_venv rebuilds the venv if requirements.lock changed) |

## Live switches
Meta and Calendar switches are NOT environment settings. They are per-workspace, default OFF, and are changed only on the server with
`scripts/tenant_admin.py ... --juniors-yes "<the recorded yes>"`. See docs/LIVE_READINESS.md.

## What was tested (on the box, 25 Oct 2026)
`deploy/smoke_local.sh` (also run by `tests/test_deploy_bundle.py`): the app started exactly as `operator-ai.service` starts it,
with a temp data dir and secure cookies → Caddy using this Caddyfile (site address overridden to local http) → /health, /ready,
security headers, Server header removed, compression, Secure+HttpOnly session cookie, signed-in request through the proxy,
access log → healthcheck.sh (healthy, ready, counts misses on a dead port) → backup.sh + restore.sh --check →
`caddy validate` for a real domain → `systemd-analyze --user verify` on all units → compose YAML parse → .env template keys.
Not tested: a real certificate (needs a public domain), Docker build (no Docker on the box), systemd running as root.

## Paths and environment (Package 43)
No deployment path is assumed by the deploy files or by the backup, restore, hydration and load scripts; each path comes from an
environment variable with a documented default:

| Variable | Default | Used by |
|---|---|---|
| `OPERATOR_DATA_DIR` | `<repo>/data` | app, backup.sh, restore.sh |
| `OPERATOR_BACKUP_DIR` | `<repo>/backups` | backup.sh, retention, restore drill |
| `OPERATOR_KNOWLEDGE_STORE` | `<repo>/data/knowledge_store` in the scripts; set it explicitly for the app (deploy/.env does) | app, hydration check, backup pointer, restore check |
| `OPERATOR_KS_HOST_DIR` | `../data/knowledge_store` (compose, relative to deploy/) | docker compose mount |
| `OPERATOR_KS_EXPECT_LFS` | `8` | hydration check |
| `OPERATOR_KS_LFS_LIST` | unset (`git lfs ls-files` is used); `/app/.gitattributes` in the image | hydration check when the store is a mount |
| `OPERATOR_AGENTPC_BASE` / `OPERATOR_AGENTPC_STAGE_BASE` | `/var/lib/mbang-agentpc` / `/var/lib/mbang-agentpc-stage` | agentpc_install.sh, agentpc sandbox |
| `OPERATOR_BACKUP_INCLUDE_VAULT_KEYS` | `0` | backup.sh (vault keys travel only when 1) |
| `OPERATOR_BACKUP_ALLOW_NO_KS` | `0` | backup.sh (records the store's absence instead of refusing) |

## Render (one Docker service, one disk)

UNBUILT: no Docker build or Render deploy has run yet. Dockerfile path `deploy/Dockerfile`, build context the repo root, disk mounted at `/data`.

- The image carries the committed knowledge store at `/opt/knowledge_store`. On first boot `deploy/entrypoint.sh` copies it to `$OPERATOR_KNOWLEDGE_STORE` (default `/data/knowledge_store`) when that path does not exist yet. Later boots never overwrite it.
- The entrypoint starts as root only to give the disk to the `operator` user (uid 10001), then runs everything as that user.
- Git LFS: the knowledge store's 8 large payloads are Git LFS objects. On a fresh clone run `git lfs install && git lfs pull` (the two together: without `git lfs install` git leaves ~130-byte pointer files and the pull does nothing useful). `/ready` reports it: `ks_hydration` is `ok`, `pointer_files` or `missing_files`, `lfs` carries the counts, and pointer files make `/ready` answer 503 with the reason and the fix. The startup log says the same. `scripts/ks_hydration_check.py` is the full check (it also hashes every payload).
- If Render's clone did not include the Git LFS payloads, the build logs say so, and on first boot `scripts/ks_lfs_fetch.py` downloads the 8 payloads from GitHub's LFS service and checks each sha256. That needs `OPERATOR_KS_LFS_TOKEN`, a read-only token for the repository, set as a Render secret. With no pointers it makes no request.
- The store is about 2.3 GB (1.0 GB of LFS payloads). Size the disk for that, the embedding cache, the databases and `/data/backups`.
- Render health check path: `/health`. The app listens on `$PORT` (8850 when set so).
