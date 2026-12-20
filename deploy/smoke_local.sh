#!/usr/bin/env bash
# LOCAL test of the deploy bundle (nothing public, nothing bought, the live app and data are not touched):
#  1. app started exactly as operator-ai.service starts it (proxy headers, secure cookies) on a free port with a TEMP data dir
#  2. Caddy (deploy/Caddyfile, site address overridden to plain http on localhost) reverse-proxies to it
#  3. through Caddy: /health, /ready, security headers, Secure session cookie, password sign-in round trip
#     (a real, non-demo owner account made in the TEMP data dir with a random password; /api/auth/demo does not exist and stays gone)
#  4. healthcheck.sh: healthy / ready / counts failures on a dead port without restarting anything
#  5. backup.sh + restore.sh --check on the temp data dir
#  6. systemd units parse (systemd-analyze verify, syntax errors only), compose file parses, Caddyfile validates for a real domain
# Usage: deploy/smoke_local.sh   (needs caddy on PATH or ~/.local/bin/caddy; exit 0 = all passed)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
CADDY="$(command -v caddy || echo "$HOME/.local/bin/caddy")"; [ -x "$CADDY" ] || { echo "SKIP: caddy not installed"; exit 3; }
TMP=$(mktemp -d /tmp/opai_deploy_smoke.XXXX); PIDS=()
cleanup() { for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; sleep 1; for p in "${PIDS[@]}"; do kill -9 "$p" 2>/dev/null; done; rm -rf "$TMP"; }
trap cleanup EXIT
free_port() { python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])'; }
APORT=$(free_port); CPORT=$(free_port); fails=0
ok()   { echo "  PASS  $*"; }
bad()  { echo "  FAIL  $*"; fails=$((fails+1)); }
check(){ local d="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$d"; else bad "$d"; fi; }

echo "1. app as the systemd unit runs it (port $APORT, temp data dir)"
mkdir -p "$TMP/data" "$TMP/backups" "$TMP/ks/views/current/sops"
# /ready needs a non-empty index (app.py _ready_compute). A fresh box has no knowledge store, so the smoke brings its own one-document
# store instead of leaning on whatever the checkout happens to hold: same result on a bare clone and on a hydrated one.
printf 'Smoke test SOP\n\nThis file exists only so the deploy smoke has a one-document index.\nStep 1: open the checklist. Step 2: confirm the booking. Step 3: log the call outcome.\n' > "$TMP/ks/views/current/sops/smoke_sop.txt"
export OPERATOR_KNOWLEDGE_STORE="$TMP/ks"
# The isolated one-document fixture has its own payloads, just like the
# hydrated_store fixture in test_release_prep. Never point the test instance
# at a production data directory. Verify missing-file detection before boot.
export OPERATOR_KS_LFS_LIST="$TMP/fixture.gitattributes"
"${VENV:-.venv}"/bin/python - <<'PYFIXTURE' || exit 1
import hashlib
import os
from pathlib import Path

from operator_ai import lfs_check
from scripts.ks_hydration_check import DEFAULT_EXPECT_LFS

root = Path(os.environ["OPERATOR_KNOWLEDGE_STORE"])
manifest = Path(os.environ["OPERATOR_KS_LFS_LIST"])
payloads = {}
for i in range(DEFAULT_EXPECT_LFS):
    blob = (f"DEMO local smoke payload {i}".encode() + b"\n") * 64
    digest = hashlib.sha256(blob).hexdigest()
    payloads[Path("blobs") / digest[:2] / digest] = blob
manifest.write_text("".join(f"data/knowledge_store/{rel.as_posix()} filter=lfs diff=lfs merge=lfs -text\n"
                            for rel in payloads), encoding="utf-8")
before = lfs_check.state(root, fresh=True)
if before["ok"] or before["missing"] != DEFAULT_EXPECT_LFS:
    raise SystemExit("Incomplete smoke store was not detected")
for rel, blob in payloads.items():
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(blob)
    if hashlib.sha256((root / rel).read_bytes()).hexdigest() != rel.name:
        raise SystemExit("Invalid smoke payload")
after = lfs_check.state(root, fresh=True)
if not after["ok"] or after["required"] != DEFAULT_EXPECT_LFS:
    raise SystemExit("Could not hydrate the smoke fixture")
PYFIXTURE
SMOKE_USER="smoke-owner-$$"; SMOKE_PW=$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')
( export OPERATOR_DATA_DIR="$TMP/data" OPERATOR_BACKUP_DIR="$TMP/backups" OPERATOR_PORT="$APORT" OPERATOR_COOKIE_SECURE=1 \
         OPERATOR_SESSION_DAYS=30 OPERATOR_DISABLE_LLM=1 OPERATOR_LOG_DIR="$TMP/data/logs"
  exec "${VENV:-.venv}"/bin/uvicorn operator_ai.app:app --host 127.0.0.1 --port "$APORT" --proxy-headers --forwarded-allow-ips 127.0.0.1 ) \
  > "$TMP/app.log" 2>&1 & PIDS+=($!)
for i in $(seq 1 120); do curl -fsS -m 5 "http://127.0.0.1:$APORT/ready" 2>/dev/null | grep -Eq '"ready"[[:space:]]*:[[:space:]]*true' && break; sleep 2; done
check "app reaches /ready" bash -c "curl -fsS -m 5 http://127.0.0.1:$APORT/ready | grep -Eq '\"ready\"[[:space:]]*:[[:space:]]*true'"
check "smoke owner account created in the temp data dir (after startup built the tables)" env OPERATOR_DATA_DIR="$TMP/data" OPERATOR_LOG_DIR="$TMP/data/logs" OPERATOR_DISABLE_LLM=1 SMOKE_USER="$SMOKE_USER" SMOKE_PW="$SMOKE_PW"   "${VENV:-.venv}"/bin/python -c 'import os; from operator_ai import db, auth; db.use(db.DB).__enter__(); auth.create_user(os.environ["SMOKE_USER"], "owner", "Smoke Owner", pw=os.environ["SMOKE_PW"], demo=False); assert auth.check(os.environ["SMOKE_USER"], os.environ["SMOKE_PW"])'

echo "2. Caddy in front (http://127.0.0.1:$CPORT)"
( export OPERATOR_DOMAIN="http://127.0.0.1:$CPORT" ACME_EMAIL=smoke@localhost OPERATOR_UPSTREAM="127.0.0.1:$APORT" \
         OPERATOR_CADDY_LOG="$TMP/caddy_access.log" XDG_DATA_HOME="$TMP/caddy" XDG_CONFIG_HOME="$TMP/caddy"
  exec "$CADDY" run --config deploy/Caddyfile --adapter caddyfile ) > "$TMP/caddy.log" 2>&1 & PIDS+=($!)
for i in $(seq 1 30); do curl -fsS -m 3 "http://127.0.0.1:$CPORT/health" >/dev/null 2>&1 && break; sleep 1; done
C="http://127.0.0.1:$CPORT"
check "/health through Caddy" curl -fsS -m 10 "$C/health"
check "/ready through Caddy" bash -c "curl -fsS -m 10 $C/ready | grep -q '\"ready\":true'"
H=$(curl -sS -m 10 -D - -o /dev/null "$C/")
check "security headers (nosniff, HSTS, referrer, frame)" bash -c "grep -qi 'x-content-type-options: nosniff' <<<'$H' && grep -qi 'strict-transport-security' <<<'$H' && grep -qi 'referrer-policy' <<<'$H' && grep -qi 'x-frame-options' <<<'$H'"
check "Server header removed" bash -c "! grep -qi '^server:' <<<'$H'"
check "gzip/zstd encoding" bash -c "curl -sS -m 10 -H 'Accept-Encoding: gzip' -D - -o /dev/null $C/ | grep -qi 'content-encoding: gzip'"
CK=$(printf '{"username":"%s","password":"%s"}' "$SMOKE_USER" "$SMOKE_PW" | curl -sS -m 20 -D - -o /dev/null -H 'Content-Type: application/json' --data-binary @- "$C/api/auth/login")
check "password sign-in answers 200" bash -c 'head -1 | grep -q " 200"' <<<"$CK"
check "/api/auth/demo is not a sign-in (no session cookie)" bash -c "! curl -sS -m 20 -D - -o /dev/null -H 'Content-Type: application/json' -d '{\"role\":\"owner\"}' $C/api/auth/demo | grep -qi 'set-cookie: opai_session'"
cookie_flags() {
  local line
  line=$(grep -i 'set-cookie: opai_session=' <<<"$CK") || return 1
  grep -qi secure <<<"$line" && grep -qi httponly <<<"$line" && grep -qi max-age <<<"$line"
}
check "session cookie is Secure + HttpOnly + has Max-Age" cookie_flags
TOK=$(grep -i 'set-cookie: opai_session=' <<<"$CK" | sed 's/.*opai_session=\([^;]*\).*/\1/I' | tr -d '\r')
authenticated() {
  [ -n "$TOK" ] && printf 'Cookie: opai_session=%s\n' "$TOK" | curl -fsS -m 20 -H @- "$C/api/me" | grep -q '"role":"owner"'
}
check "signed-in request works through the proxy" authenticated
unset CK SMOKE_PW TOK
check "access log written" test -s "$TMP/caddy_access.log"

echo "3. healthcheck.sh"
check "liveness healthy" env OPERATOR_PORT="$APORT" OPERATOR_HEALTH_STATE="$TMP/hc" deploy/healthcheck.sh
check "readiness ready" env OPERATOR_PORT="$APORT" deploy/healthcheck.sh --ready
DEAD=$(free_port)
env OPERATOR_PORT="$DEAD" OPERATOR_WD_TIMEOUT=1 OPERATOR_HEALTH_STATE="$TMP/hc2" deploy/healthcheck.sh >/dev/null 2>&1
env OPERATOR_PORT="$DEAD" OPERATOR_WD_TIMEOUT=1 OPERATOR_HEALTH_STATE="$TMP/hc2" deploy/healthcheck.sh >/dev/null 2>&1; rc=$?
check "dead port fails and counts consecutive misses (2/4, no restart)" bash -c "[ $rc = 1 ] && [ \"\$(cat $TMP/hc2)\" = 2 ]"

echo "4. backup + restore check on the temp data dir"
# The smoke store has no ledger. A backup refuses that by default (the rule for a real store); here its absence is recorded on purpose.
check "backup.sh refuses a store with no ledger unless told to record its absence" bash -c "! env OPERATOR_DATA_DIR='$TMP/data' OPERATOR_BACKUP_DIR='$TMP/backups_refused' scripts/backup.sh"
check "backup.sh" env OPERATOR_DATA_DIR="$TMP/data" OPERATOR_BACKUP_DIR="$TMP/backups" OPERATOR_BACKUP_ALLOW_NO_KS=1 scripts/backup.sh
ARC=$(ls -1t "$TMP"/backups/data_*.tgz 2>/dev/null | head -1)
check "restore.sh --check (integrity ok, nothing changed)" env OPERATOR_DATA_DIR="$TMP/data" scripts/restore.sh "$ARC" --check --allow-no-ks

echo "5. config files"
check "Caddyfile valid for a real domain" env OPERATOR_DOMAIN=ops.example.com ACME_EMAIL=a@example.com OPERATOR_CADDY_LOG="$TMP/caddy_validate.log" XDG_DATA_HOME="$TMP/caddy" XDG_CONFIG_HOME="$TMP/caddy" "$CADDY" validate --config deploy/Caddyfile --adapter caddyfile
if command -v systemd-analyze >/dev/null; then
  # --user mode needs no root; only "binary not installed here" lines (paths under /srv) are expected and filtered
  mkdir -p "$TMP/rt" && chmod 700 "$TMP/rt"
  out=$(XDG_RUNTIME_DIR="$TMP/rt" systemd-analyze --user verify deploy/systemd/*.service deploy/systemd/*.timer 2>&1 | grep -vE "Command /srv/operator-ai/.* is not executable" || true)
  check "systemd units: no syntax errors" test -z "$out"; [ -n "$out" ] && echo "$out" | head -5
fi
check "docker-compose.yml parses with app + caddy + backup" "${VENV:-.venv}"/bin/python -c "import yaml,sys; d=yaml.safe_load(open('deploy/docker-compose.yml')); assert {'app','caddy','backup'} <= set(d['services'])"
check ".env.template has every key preflight needs" bash -c "for k in OPERATOR_DOMAIN ACME_EMAIL OPERATOR_COOKIE_SECURE XAI_API_KEY OPERATOR_SECRETS_FILE OPERATOR_OFFSITE_BACKUP; do grep -q \"^\$k=\" deploy/.env.template || exit 1; done"
check "deploy/.env is gitignored" git check-ignore -q deploy/.env

echo; [ $fails = 0 ] && echo "deploy smoke: ALL PASSED" || { echo "deploy smoke: $fails FAILED"; echo "See failed check names above. Server and proxy logs stay private."; }
exit $(( fails > 0 ))
