#!/bin/sh
# Container start (deploy/Dockerfile). Starts as root only to make the data disk writable, then drops to the operator user.
#  1. OPERATOR_DATA_DIR (a mounted disk, e.g. Render's) is created and handed to the operator user if it is not already theirs.
#  2. First boot: when OPERATOR_KNOWLEDGE_STORE does not exist yet, the store baked into the image (/opt/knowledge_store)
#     is copied there through a .partial directory and renamed, so an interrupted copy is redone on the next start.
#     An existing store (a later boot, or compose's read-only mount) is never touched.
#  3. scripts/ks_lfs_fetch.py replaces any Git LFS pointer files left by a clone without LFS (no-op when hydrated).
#  4. The command (hydration check, then uvicorn) runs as the operator user.
# Off root (tests, or a platform that already runs as an unprivileged user) the ownership step is skipped.
set -eu
APP_USER="${OPERATOR_APP_USER:-operator}"
[ "$(id -u)" = "0" ] && export HOME=/app USER="$APP_USER"   # what the image's former `USER operator` gave the app
DATA="${OPERATOR_DATA_DIR:-/data}"
KS="${OPERATOR_KNOWLEDGE_STORE:-$DATA/knowledge_store}"
SEED="${OPERATOR_KS_SEED:-/opt/knowledge_store}"
PY="${OPERATOR_PY:-/app/.venv/bin/python}"
APP_DIR="${OPERATOR_APP_DIR:-/app}"

as_app() {
  if [ "$(id -u)" = "0" ]; then
    exec_uid=$(id -u "$APP_USER"); exec_gid=$(id -g "$APP_USER")
    setpriv --reuid="$exec_uid" --regid="$exec_gid" --clear-groups -- "$@"
  else
    "$@"
  fi
}

mkdir -p "$DATA"
if [ "$(id -u)" = "0" ]; then
  want="$(id -u "$APP_USER")"
  if [ "$(stat -c %u "$DATA")" != "$want" ]; then
    echo "entrypoint: giving $DATA to $APP_USER (first boot on this disk)"
    chown "$(id -u "$APP_USER"):$(id -g "$APP_USER")" "$DATA"
  fi
  # Fix known root-created state files without scanning uploads or following symlinks.
  for file in "$DATA"/*.db "$DATA"/*.db-wal "$DATA"/*.db-shm "$DATA"/*.json "$DATA"/*.jsonl "$DATA"/logs "$DATA"/tenants; do
    if [ -e "$file" ] && [ ! -L "$file" ] && [ "$(stat -c %u "$file")" != "$want" ]; then
      chown -h "$want:$(id -g "$APP_USER")" "$file"
    fi
  done
  [ -n "${OPERATOR_BACKUP_DIR:-}" ] && mkdir -p "$OPERATOR_BACKUP_DIR" && chown "$(id -u "$APP_USER"):$(id -g "$APP_USER")" "$OPERATOR_BACKUP_DIR" || true
fi

# 14 Dec (deploy downtime): the start command's hydration check does not re-hash the ~1 GB of LFS payloads it already verified on an
# earlier boot and that have not changed (scripts/ks_hydration_check.py --trust-stamp). OPERATOR_KS_TRUST_STAMP=0 hashes every time.
export OPERATOR_KS_TRUST_STAMP="${OPERATOR_KS_TRUST_STAMP:-1}"

# The web process opens the port first. Its supervised child enters here again
# with --hydrate and no privileges. Maintenance commands keep synchronous setup.
case "${1:-}" in
  --serve) shift ;;
  *)
    if [ "${1:-}" = "--hydrate" ]; then shift; fi
if [ ! -e "$KS" ] && [ -d "$SEED" ]; then
  echo "entrypoint: seeding the knowledge store into $KS from the image"
  as_app sh -c 'rm -rf "$1.partial" && mkdir -p "$(dirname "$1")" && cp -a "$2" "$1.partial" && mv "$1.partial" "$1"' _ "$KS" "$SEED"
  echo "entrypoint: knowledge store seeded"
fi

if [ -d "$KS" ] && [ -d "$SEED" ] && [ "${OPERATOR_KS_PROMOTE:-1}" != "0" ]; then
  # P-1 (17 Nov): an EXISTING store (persistent disk) gets the image's newer entries: chain-verified, append-only, >=1 GiB left free,
  # previous view kept. Refuses (and logs why) on a diverged store; never fails the boot. OPERATOR_KS_PROMOTE=0 turns it off.
  as_app "$PY" "$APP_DIR/scripts/ks_promote_seed.py" --fast --store "$KS" --seed "$SEED" || echo "entrypoint: knowledge store promote step failed (store left as it was)"
fi

if [ -d "$KS" ]; then
  as_app "$PY" "$APP_DIR/scripts/ks_lfs_fetch.py" --store "$KS" || echo "entrypoint: LFS payloads still missing (the hydration check below will refuse the start)"
  # Option B (16 Nov): the visual-frame stills are optional; fetched in the background, best effort, never blocking the start.
  (as_app "$PY" "$APP_DIR/scripts/ks_lfs_fetch.py" --store "$KS" --optional-only >"$DATA/ks_lfs_optional.log" 2>&1 &) || true
fi

    ;;
esac

if [ "$(id -u)" = "0" ]; then
  exec setpriv --reuid="$(id -u "$APP_USER")" --regid="$(id -g "$APP_USER")" --clear-groups -- "$@"
fi
exec "$@"
