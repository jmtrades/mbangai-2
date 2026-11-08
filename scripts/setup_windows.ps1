# Reproducible Windows 11 development setup for Operator AI (no secrets, no paid calls).
# Usage (from the repo root):  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
# Requires: Python 3.13 on PATH as `py -3.13`, Node 24 + npm, Git with Git LFS.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
git config core.autocrlf false          # the knowledge store is content-addressed; CRLF conversion breaks its hashes
git lfs pull; git lfs fsck
if (-not (Test-Path .venv)) { py -3.13 -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements-windows.lock
& .\.venv\Scripts\python.exe scripts\install_win_fcntl.py
& .\.venv\Scripts\python.exe scripts\install_win_fcntl.py --check
# views/current is a Git symlink; Windows without symlink privilege checks it out as a text file. Replace it with a junction.
$cur = "data\knowledge_store\views\current"
$target = (Get-Content $cur -Raw -ErrorAction SilentlyContinue)
if ($target -and -not (Get-Item $cur).Attributes.ToString().Contains("ReparsePoint")) {
  $target = $target.Trim(); Remove-Item $cur
  cmd /c mklink /J $cur "data\knowledge_store\views\$target" | Out-Null
}
Push-Location web; npm ci; npm run build; Pop-Location
Write-Host "Setup done. Run the server with scripts\run_local_windows.ps1 (set OPERATOR_SECRETS_FILE to your own secrets file)."
