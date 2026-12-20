#!/usr/bin/env bash
# Install / refresh the MBang AI Computer sandbox host pieces (idempotent). Needs sudo. Never touches the app data dir or the knowledge store.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/../operator_ai/agentpc" && pwd)"
OPT=/opt/mbang-agentpc
id mbagent >/dev/null 2>&1 || sudo useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --user-group mbagent
sudo mkdir -p $OPT/lib $OPT/etc
# An existing venv may only contain the original data and spreadsheet packages.
# Verify the imports used by generated apps on refreshes as well as new hosts.
[ -x "$OPT/venv/bin/python" ] || sudo python3 -m venv "$OPT/venv"
worker_imports() {
  "$OPT/venv/bin/python" -I - <<'PY'
import pandas, numpy, openpyxl, xlsxwriter, matplotlib, docx, pptx, reportlab, PIL
import bs4, lxml, requests, fastapi, starlette, uvicorn, pydantic, email_validator
import multipart, sqlalchemy, sqlite3, flask, werkzeug, jinja2, dotenv, yaml, dateutil, httpx, pytest, playwright
if sqlalchemy.__version__.split(".")[0] != "2":
    raise SystemExit("Member apps require SQLAlchemy 2")
PY
}
if ! worker_imports 2>/dev/null; then
  sudo "$OPT/venv/bin/python" -I -m pip install -q -r "$(dirname "$0")/requirements-agentpc.txt"
  worker_imports
fi
sudo install -o root -g root -m 0755 "$SRC/sbin/apc_run.py" $OPT/apc_run.py
sudo install -o root -g root -m 0755 "$SRC/sbin/apc_serve.py" $OPT/apc_serve.py   # grokparity2-v1: member web apps (live /p/<token>/ links)
sudo install -o root -g root -m 0644 "$SRC/sandbox_lib/"*.py $OPT/lib/
printf 'root:x:0:0:root:/root:/usr/sbin/nologin\nagent:x:1000:1000:MBang AI computer:/home/agent:/bin/bash\nnobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n' | sudo tee $OPT/etc/passwd >/dev/null
printf 'root:x:0:\nagent:x:1000:\nnogroup:x:65534:\n' | sudo tee $OPT/etc/group >/dev/null
printf '127.0.0.1 localhost mbang-computer\n' | sudo tee $OPT/etc/hosts >/dev/null
sudo chown -R root:root $OPT; sudo chmod 0755 $OPT $OPT/lib $OPT/etc
# sandbox state roots: OPERATOR_AGENTPC_BASE is what operator_ai/agentpc/sandbox.py reads (documented default below)
for B in "${OPERATOR_AGENTPC_BASE:-/var/lib/mbang-agentpc}" "${OPERATOR_AGENTPC_STAGE_BASE:-/var/lib/mbang-agentpc-stage}"; do
  sudo mkdir -p $B/members $B/run $B/mnt; sudo chown root:root $B; sudo chmod 0755 $B
  sudo chown "$(id -u):$(id -g)" $B/members $B/run; sudo chmod 0700 $B/members; sudo chmod 0711 $B/run; sudo chmod 0711 $B/mnt
done
echo "agentpc host pieces installed"
