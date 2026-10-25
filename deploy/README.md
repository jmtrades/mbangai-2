# Deploying Operator AI (prepared, NOT deployed)

Nothing here has been run against a real server, domain or certificate. It has been tested **on the box only** with
`deploy/smoke_local.sh` (see "What was tested" at the end). A server and a domain are purchases, so they need Junior's yes first.

Two ways to install. Pick one.

## A. One Linux server with systemd (recommended, simplest)
Needs: Ubuntu 24.04 / Debian 12+, 2 vCPU, 4 GB RAM, 20 GB disk; Python 3.13; Caddy 2.8+; a domain whose DNS A/AAAA record points at the server.

```bash
# 1. user + folders
sudo useradd --system --create-home --home-dir /srv/operator-ai operator
sudo -u operator mkdir -p /srv/operator-ai/{app,data,backups,course,sops}
# 2. code (git clone or rsync of the repo, WITHOUT data/ and .venv/)
sudo -u operator rsync -a --exclude data --exclude .venv --exclude backups ./ /srv/operator-ai/app/
#    web UI: build once on the server (node 20) or copy web/dist from the box
cd /srv/operator-ai/app/web && npm ci && npm run build
# 3. read-only course material (licence: owner tenant only)
sudo -u operator rsync -a /workspace/course/ /srv/operator-ai/course/ ; sudo -u operator rsync -a /workspace/sops/ /srv/operator-ai/sops/
# 4. data: start empty, OR carry the box workspace over (DBs via backup, KB as files; caches rebuild themselves)
#      on the box:     scripts/backup.sh            -> backups/data_<ts>.tgz  (operator.db + tenant DBs, 0600)
#      on the server:  OPERATOR_DATA_DIR=/srv/operator-ai/data scripts/restore.sh data_<ts>.tgz
#      KB files:       rsync -a data/kb/ server:/srv/operator-ai/data/kb/
#      connection secrets (data/secrets/ and each data/tenants/<id>/ vault + key) are deliberately NOT in backups:
#      re-enter them in Connections on the server, or copy them by hand keeping mode 600 (a vault without its key can't be read).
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
Firewall: open 80 and 443 only. Port 8850 listens on 127.0.0.1.

## B. Docker Compose
```bash
cp deploy/.env.template deploy/.env && chmod 600 deploy/.env    # fill OPERATOR_DOMAIN, ACME_EMAIL, XAI_API_KEY
OPERATOR_COURSE_HOST_DIR=/path/to/course OPERATOR_SOPS_HOST_DIR=/path/to/sops \
  docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```
Services: `app` (not published, `FORWARDED_ALLOW_IPS=*` so sign-in throttling sees real client IPs through Caddy),
`caddy` (80/443, automatic HTTPS), `backup` (backup every 6 h into the `opai-backups` volume, plus off-site if set).
Docker is not installed on the box, so the Dockerfile and compose file are **syntax-checked only, not built**.
Image OCR uses a separate OCR venv on the box and is not in the image (screenshot reading falls back to "not available").

## Day-2 operations
| Task | Command |
|---|---|
| Health | `deploy/healthcheck.sh` (liveness) · `deploy/healthcheck.sh --ready` |
| Logs | `journalctl -u operator-ai -f` · Caddy: `/var/log/caddy/operator-ai.log` (rolled at 20 MB × 5) |
| Backup now | `scripts/backup.sh` (operator.db + every tenant DB, online SQLite backup, keeps 20, 0600) |
| Off-site copy | set `OPERATOR_OFFSITE_BACKUP=remote:path` (rclone) or `user@host:path` (rsync) |
| Check a backup | `scripts/restore.sh backups/data_<ts>.tgz --check` (integrity check, changes nothing) |
| Restore | `systemctl stop operator-ai && scripts/restore.sh backups/data_<ts>.tgz && systemctl start operator-ai` (old DBs kept as `.pre_restore_<ts>`) |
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
