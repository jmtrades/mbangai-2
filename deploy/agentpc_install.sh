#!/usr/bin/env bash
# Install / refresh the MBang AI Computer sandbox host pieces (idempotent). Needs sudo. Never touches the app data dir or the knowledge store.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/../operator_ai/agentpc" && pwd)"
OPT=/opt/mbang-agentpc
id mbagent >/dev/null 2>&1 || sudo useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --user-group mbagent
sudo mkdir -p $OPT/lib $OPT/etc
[ -x $OPT/venv/bin/python ] || { sudo python3 -m venv $OPT/venv && sudo $OPT/venv/bin/pip install -q pandas openpyxl xlsxwriter matplotlib requests beautifulsoup4 lxml playwright==1.64.0 python-docx reportlab; }
sudo install -o root -g root -m 0755 "$SRC/sbin/apc_run.py" $OPT/apc_run.py
sudo install -o root -g root -m 0755 "$SRC/sbin/apc_serve.py" $OPT/apc_serve.py   # grokparity2-v1: member web apps (live /p/<token>/ links)
$OPT/venv/bin/python -c "import uvicorn" 2>/dev/null || sudo $OPT/venv/bin/pip install -q "uvicorn==0.38.0"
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
