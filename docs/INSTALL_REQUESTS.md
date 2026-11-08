# Install requests: one consolidated approval form (A6/A15)

Status: **nothing here has been executed.** Every row is a request for the owner's yes/no. Commands are the exact ones that
would be run; none has been run. Disk figures are approximate and must be confirmed on the target (`apt-get install --dry-run
<pkg>` prints the exact download/installed sizes; `pip download <pkg> -d /tmp/x` prints wheel sizes). Cost is 0 where the software is
free of charge; infrastructure (server, domain) is listed separately at the end because it is a purchase, not an install.

Rules observed: no installs, no network calls, no paid AI in this session (user rules). Rows are grouped by platform. "Unblocks" names
the test id or capability row that is gated today, read from `scripts/deploy_prereqs.py`, `operator_ai/readiness.py`,
`docs/TEST_EXCLUSIONS_WINDOWS.md` and the test files.

Legend for "Privilege": `user` = the normal account can do it; `admin` = Windows administrator / `sudo` on Linux.

## A. This Windows 11 development box (reported absent this session)

| # | Item | Version | Licence | Privilege | Disk (approx.) | Cost | Unblocks | Exact command that WOULD be run | Decision |
|---|---|---|---|---|---|---|---|---|---|
| W1 | poppler-utils (`pdftoppm`, full `pdftotext`) | poppler 24.x (choco `poppler` / winget `oschwartz10612.Poppler`) | GPL-2 / GPL-3 | `user` for a portable zip on PATH; `admin` for choco | ~40 MB | 0 | `tests/test_uploads_scan.py::test_scanned_pdf_is_read_with_vision` (section D of TEST_EXCLUSIONS_WINDOWS.md); `uploads._pdf_pages`; `deploy_prereqs.py` rows "pdftotext (poppler)", "pdftoppm (poppler)" | `winget install --id oschwartz10612.Poppler -e` (or `choco install poppler`) then add its `Library\bin` to PATH | [ ] yes [ ] no |
| W2 | Tesseract OCR | 5.x (UB Mannheim build) | Apache-2.0 | `admin` (installer) or `user` (portable) | ~100 MB with eng traineddata | 0 | `deploy_prereqs.py` REQUIRED row "tesseract (OCR)"; `readiness.py` capability `tesseract`. **Note:** no app code calls the binary (screenshot OCR uses rapidocr via `OPERATOR_OCR_PY`); alternative is to demote the row | `winget install --id UB-Mannheim.TesseractOCR -e` | [ ] yes [ ] no [ ] demote the row instead |
| W3 | Playwright Chromium build for `playwright==1.64.0` | the build pinned by Playwright 1.64.0 (downloaded from Microsoft's CDN) | Chromium BSD-3 + bundled third-party notices | `user` (installs to `%LOCALAPPDATA%\ms-playwright`) | ~350 MB | 0 | `deploy_prereqs.py` REQUIRED row "chromium for playwright"; the `real` browser cases in `tests/test_member_computer_lifecycle.py` and `tests/test_browser_handoff.py`; `browser_session.capabilities()["member_browser"]` moving from `unverified` to a launched probe. Does **not** unskip `tests/test_browser_watchdog.py` (needs `google-chrome`/`chromium` on PATH) | `.venv\Scripts\python.exe -m playwright install chromium` | [ ] yes [ ] no |
| W4 | rapidocr_onnxruntime in a separate OCR venv (what `threads.py` actually calls) | rapidocr_onnxruntime 1.3.x | Apache-2.0 (models bundled, Apache-2.0) | `user` | ~150 MB (venv + onnxruntime + models) | 0 | screenshot OCR in chat uploads (`threads.py:103`); otherwise "OCR not available" | `python -m venv %USERPROFILE%\.venvs\ocr && %USERPROFILE%\.venvs\ocr\Scripts\pip install rapidocr_onnxruntime` then set `OPERATOR_OCR_PY=%USERPROFILE%\.venvs\ocr\Scripts\python.exe` | [ ] yes [ ] no |
| W5 | ffmpeg / ffprobe (status on this box not re-checked this session) | 7.x (Gyan build) | GPL-3 build | `user`/`admin` | ~120 MB | 0 | `deploy_prereqs.py` REQUIRED rows ffmpeg, ffprobe; video ads, creative renders, STT decode | `winget install --id Gyan.FFmpeg -e` | [ ] yes [ ] no [ ] already present |

## B. Linux production/staging host (shape A systemd; Debian 12 / Ubuntu 24.04)

| # | Item | Version | Licence | Privilege | Disk (approx.) | Cost | Unblocks | Exact command that WOULD be run | Decision |
|---|---|---|---|---|---|---|---|---|---|
| L1 | Python 3.13 + venv + build deps | 3.13.x | PSF | `sudo` | ~60 MB | 0 | `scripts/ensure_venv.sh` (`command -v python3.13`), unit `ExecStartPre` | `sudo apt-get install -y python3.13 python3.13-venv` (Debian 12 ships 3.11: `missing: needs a 3.13 source, deadsnakes PPA on Ubuntu or a pyenv build`) | [ ] yes [ ] no |
| L2 | Node 20 (web build only) | 20.x LTS | MIT | `sudo` | ~100 MB | 0 | `cd web && npm ci && npm run build` (Dockerfile does the same) | `curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt-get install -y nodejs` (or build `web/dist` elsewhere and copy) | [ ] yes [ ] no |
| L3 | Caddy | 2.8+ | Apache-2.0 | `sudo` | ~40 MB | 0 | shape A TLS/proxy; `deploy/Caddyfile` | `sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https && ... caddy` per Caddy's apt instructions | [ ] yes [ ] no |
| L4 | git + git-lfs | current | GPL-2 / MIT | `sudo` | ~30 MB | 0 | checkout of the pin and the 8 LFS payloads; `ks_hydration_check.py` | `sudo apt-get install -y git git-lfs && git lfs install` | [ ] yes [ ] no |
| L5 | curl, rsync (optional rclone) | current | MIT / GPL-3 / MIT | `sudo` | ~10 MB (+ rclone ~50 MB) | 0 | `deploy/healthcheck.sh`, `deploy/offsite_backup.sh` | `sudo apt-get install -y curl rsync` (`rclone` only if `OPERATOR_OFFSITE_BACKUP` uses a remote) | [ ] yes [ ] no |
| L6 | ffmpeg | 5.x/6.x | LGPL/GPL | `sudo` | ~80 MB | 0 | `deploy_prereqs.py` REQUIRED ffmpeg/ffprobe; desktop grabber fallback; STT decode | `sudo apt-get install -y ffmpeg` | [ ] yes [ ] no |
| L7 | poppler-utils | 22.x/24.x | GPL | `sudo` | ~10 MB | 0 | `deploy_prereqs.py` REQUIRED pdftotext/pdftoppm; `uploads.py` | `sudo apt-get install -y poppler-utils` | [ ] yes [ ] no |
| L8 | tesseract-ocr | 5.x | Apache-2.0 | `sudo` | ~30 MB | 0 | `deploy_prereqs.py` REQUIRED row (not called by app code; see W2) | `sudo apt-get install -y tesseract-ocr` | [ ] yes [ ] no [ ] demote |
| L9 | rapidocr OCR venv | 1.3.x | Apache-2.0 | `operator` user | ~150 MB | 0 | screenshot OCR (`OPERATOR_OCR_PY`) | `python3 -m venv /srv/operator-ai/ocr && /srv/operator-ai/ocr/bin/pip install rapidocr_onnxruntime`; set `OPERATOR_OCR_PY=/srv/operator-ai/ocr/bin/python` in `deploy/.env` | [ ] yes [ ] no |
| L10 | Desktop runtime packages | distro | MIT/BSD/GPL (see LINUX_RUNTIME_REQUIREMENTS.md 4.1) | `sudo` | ~150 MB incl. GTK | 0 | `desktop_runtime.probe()` -> `unverified`; `OPERATOR_DESKTOP_REAL=1 pytest -q tests/test_member_computer_lifecycle.py::test_linux_desktop_real`; `deploy_prereqs.py` REQUIRED "Xvfb" | `sudo apt-get install -y xvfb xauth xdotool x11-apps ffmpeg mousepad galculator` (the list in `desktop_runtime.DEB_PACKAGES`) | [ ] yes [ ] no |
| L11 | Browser engine: option (a) Playwright Chromium | pinned by 1.64.0 | BSD-3 | `operator` user (+ `sudo` for `--with-deps`) | ~400 MB | 0 | `deploy_prereqs.py` REQUIRED "chromium for playwright"; real browser tests on Linux | `/srv/operator-ai/app/.venv/bin/python -m playwright install --with-deps chromium` | [ ] yes [ ] no |
| L12 | Browser engine: option (b) Google Chrome stable | current | proprietary EULA, free | `sudo` | ~300 MB | 0 | `browser_service.CHROME=/usr/bin/google-chrome`; `tests/test_browser_watchdog.py` | add Google's apt repo, then `sudo apt-get install -y google-chrome-stable` | [ ] yes [ ] no |
| L13 | bubblewrap + agentpc launcher | distro | LGPL-2.0+ | `sudo` (installer creates user `mbagent`, `/opt/mbang-agentpc`, `/var/lib/mbang-agentpc*`) | ~1 MB + launcher venv ~400 MB (pandas, matplotlib, playwright, ...) | 0 | `sandbox.capabilities()` from `unsupported`/`access_blocked` to `unverified`; `AGENTPC_REAL=1 pytest -q tests/test_agentpc.py::test_real_sandbox_escapes`; `deploy_prereqs.py` REQUIRED "bubblewrap launcher" and "unprivileged user namespaces" | `sudo apt-get install -y bubblewrap && deploy/agentpc_install.sh` (plus `sudo sysctl kernel.unprivileged_userns_clone=1` or an AppArmor profile if the probe fails) and a `sudoers` line for the app user (`missing: needs the exact sudoers rule written down`) | [ ] yes [ ] no |
| L14 | VNC/websockify (ONLY if the owner chooses the VNC transport; no code uses it today) | distro | GPL-2+ / LGPL-3 | `sudo` | ~10 MB | 0 | clears `deploy_prereqs.py` REQUIRED rows "VNC server", "websockify"; no product capability until a transport is written | `sudo apt-get install -y x11vnc websockify` | [ ] yes [ ] no [ ] demote the rows |
| L15 | WebSocket support for uvicorn (ONLY if chosen) | websockets 13.x or wsproto 1.2 | BSD-3 / MIT | `operator` user; **changes requirements.lock** | ~1 MB | 0 | a WebSocket frame/input route (not written) | `.venv/bin/pip install websockets` then re-lock | [ ] yes [ ] no |
| L16 | STT engine (ONLY if chosen; adapter not written) | faster-whisper 1.x + model `base`/`small` | MIT / MIT weights | `operator` user; **changes requirements.lock** | ~100 MB + 150-500 MB model | 0 | `readiness.py` `stt_runtime`; `scripts/stt_worker.py`; Linux voice once a `voice_audio` adapter exists | `.venv/bin/pip install faster-whisper` then first run downloads the model (network) | [ ] yes [ ] no |
| L17 | TTS engine (ONLY if chosen; adapter not written) | piper 1.2.x + 1-2 voices | MIT / per-voice | `operator` user | ~20 MB + 20-100 MB per voice | 0 | `readiness.py` `tts_runtime` | download the piper release tarball and voice `.onnx` + `.json` into `/srv/operator-ai/piper`, add to PATH | [ ] yes [ ] no |
| L18 | Docker Engine + Compose plugin (shape B only) | 27.x | Apache-2.0 | `sudo` | ~400 MB | 0 | building the never-built image; compose smoke | Docker's apt instructions, then `docker compose -f deploy/docker-compose.yml --env-file deploy/.env build` | [ ] yes [ ] no |

## C. Purchases and accounts (not installs; listed so the form is complete)

| # | Item | Cost | Privilege | Unblocks | Decision |
|---|---|---|---|---|---|
| P1 | Linux server (README minimum 2 vCPU / 4 GB / 20 GB; `docs/CAPACITY_700.md` plans 16 vCPU / 32 GB for 700 members with browsers + voice) | provider price (not 0) | owner | every BLOCKED row in `docs/DEPLOYMENT_LINUX.md` section 7 | [ ] |
| P2 | Domain + DNS A/AAAA (+ CAA) | registrar price | owner | `OPERATOR_DOMAIN`, Let's Encrypt certificate | [ ] |
| P3 | Off-site backup target (rclone remote or rsync host) + encryption key custody | provider price or 0 if self-hosted | owner | `OPERATOR_OFFSITE_BACKUP`; DR (docs/BACKUP_RESTORE_DR.md) | [ ] |
| P4 | xAI API key with budget (already governed by `operator_ai/ai_ledger.py`: USD 40 total cap incl. USD 15 smoke) | per the ledger activation record | owner | REAL_OK AI rows; smoke slice | [ ] |

## D. Verification after any approved install (read-only; no network)

```bash
.venv/bin/python scripts/deploy_prereqs.py --target linux --json      # on Linux; exit 0 when nothing REQUIRED is missing
.venv/bin/python -c "from operator_ai.agentpc import desktop_runtime as d; print(d.probe())"
.venv/bin/python -c "from operator_ai.agentpc import sandbox as s; print(s.capabilities())"
```
On Windows: `.venv\Scripts\python.exe scripts\deploy_prereqs.py --target windows --json`.
