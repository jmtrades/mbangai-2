# Run Operator AI locally on Windows (foreground), the Windows equivalent of scripts/run.sh.
# Secrets live OUTSIDE the repository: set $env:OPERATOR_SECRETS_FILE to your own file before running (XAI_API_KEY=...).
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$env:OPERATOR_KNOWLEDGE_STORE = "$repo\data\knowledge_store"
$env:OPERATOR_KS_NO_FLAGS     = "1"      # no ext4 immutable flags on Windows
$env:PYTHONUTF8               = "1"      # several modules open text files without encoding=
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
if (-not $env:OPERATOR_EMB_THREADS) { $env:OPERATOR_EMB_THREADS = "6" }
if (-not $env:OPERATOR_PORT) { $env:OPERATOR_PORT = "8850" }
& "$repo\.venv\Scripts\python.exe" -m uvicorn operator_ai.app:app --host 127.0.0.1 --port $env:OPERATOR_PORT
