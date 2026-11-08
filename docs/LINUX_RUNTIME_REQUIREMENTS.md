# Linux runtime requirements: member computer and voice (A6)

Status: inventory of what the code **probes for or expects**, what is **absent**, and **candidate components as options**. No choice
is made here; the owner decides. Nothing was installed. Read from `operator_ai/agentpc/desktop_runtime.py`,
`operator_ai/agentpc/browser_session.py`, `operator_ai/agentpc/sandbox.py`, `operator_ai/browser_service.py`,
`operator_ai/voice_audio.py`, `operator_ai/readiness.py` (capability probes), `scripts/deploy_prereqs.py`, `scripts/stt_worker.py`,
`scripts/ocr_image.py`, `deploy/agentpc_install.sh`, `deploy/Dockerfile`, `docs/MEMBER_COMPUTER_RUNTIME.md`,
`docs/TEST_EXCLUSIONS_WINDOWS.md`. Candidate `ce9851ce`.

Licence names below are the upstream project licences as commonly published; package names are Debian/Ubuntu names; disk figures are
approximate installed sizes and must be confirmed with `apt-get install --dry-run` / `pip download` on the target before approval.
Nothing here was measured on a Linux host in this session.

## 1. Member computer: what the code expects, by layer

### 1.1 Display / compositor (desktop runtime)

| Expectation (code) | Where | Present on this Windows box | Present in `deploy/Dockerfile` image |
|---|---|---|---|
| `Xvfb` binary, started as `Xvfb -displayfd <fd> -screen 0 1280x800x24 -nolisten tcp -auth <private XAUTHORITY> -noreset` | `desktop_runtime.py` `BIN_ROLES` ("display_server"), `LinuxDesktopDriver.__init__` | no (not Linux) | no |
| `xauth` binary (MIT-MAGIC-COOKIE per session) | `BIN_ROLES` ("display_auth") | no | no |
| No window manager: the app window is sized/moved with `xdotool windowsize/windowmove/windowfocus` | `__init__` | n/a | n/a |
| `sys.platform.startswith("linux")`; otherwise `probe()` returns `state: unsupported` and the driver refuses to start | `probe()` | returns `unsupported` | would return `unsupported` for missing binaries |
| Debian package list the code itself names: `xvfb xauth xdotool x11-apps ffmpeg mousepad galculator` | `DEB_PACKAGES` | | none installed |

### 1.2 Frame capture (stream source)

| Expectation | Where | Note |
|---|---|---|
| `xwd` (from `x11-apps`), preferred: `xwd -root -silent -display :N`, decoded in Python by `parse_xwd` (ZPixmap 24/32 bpp) into a PIL image | `CAPTURE[0]`, `_frame()` | needs `pillow` (in `requirements.lock`, 12.3.0) |
| `ffmpeg -f x11grab ... -frames:v 1 -f image2pipe -vcodec png -` as the alternative grabber | `CAPTURE[1]` | ffmpeg is also "required" by `deploy_prereqs.py` for media; **not in the image** |
| Agent/watch frames PNG; controlling student frames JPEG q60, in memory only | `masked_png`, `student_jpeg` | |

### 1.3 Input

| Expectation | Where |
|---|---|
| `xdotool` (XTEST): `mousemove --sync x y click 1`, `type --delay 12 -- <text>`, `key <keysym>`, wheel buttons 4/5, `getactivewindow getwindowname`, `search --onlyvisible --pid` | `BIN_ROLES` ("input"), `_x()`, `_wait_window`, `title()` |
| Allow-listed keys only (`KEYS_OK`), `_KEYMAP` from browser names (Enter -> Return etc.) | `agent_key`, `s_key` |
| Refuses input while the focused window title matches `SENSITIVE_TITLE` (password / sign-in / 2FA / OTP ...) | `_agent_guard`, `detect()` |

### 1.4 Allow-listed desktop applications

| Expectation | Where |
|---|---|
| Default `{"editor": ["mousepad"], "calculator": ["galculator"]}`; at least one must be on PATH or the probe adds `mousepad|galculator (no allow-listed desktop app installed)` to `missing` | `DEFAULT_APPS`, `apps()`, `probe()` |
| `OPERATOR_DESKTOP_APPS` (JSON `{name: [argv...]}`, name <= 30 chars, argv <= 8) replaces the list; argv[0] basenames `sh bash dash zsh xterm x-terminal-emulator gnome-terminal python3 python` are dropped (no shells/terminals) | `apps()` |
| Each process: `os.setsid()`, rlimits `RLIMIT_AS` = `agentpc_browser_mem_mb` (default 1024 MB, clamp 512-2048), `RLIMIT_CPU` 3600 s, `RLIMIT_CORE` 0, `RLIMIT_NOFILE` 512, `RLIMIT_FSIZE` 256 MB; env scrubbed to `PATH=/usr/bin:/bin HOME=<tmp 0700> LANG=C.UTF-8 XAUTHORITY DISPLAY NO_AT_BRIDGE=1` | `_limits`, `_env` |

### 1.5 Browser runtime

| Expectation | Where | Present on this box |
|---|---|---|
| Python package `playwright` (`requirements.lock`: `playwright==1.64.0`) | `browser_session.capabilities()` (`unsupported` when not importable), `deploy_prereqs.py` | importable (in the venv) |
| A Chromium build for Playwright: `PLAYWRIGHT_BROWSERS_PATH`, `~/.cache/ms-playwright`, or `%LOCALAPPDATA%/ms-playwright` containing `chromium*` | `deploy_prereqs.py` "chromium for playwright" (REQUIRED) | **absent** (reported) |
| Or a system Chrome at `/usr/bin/google-chrome` (`browser_service.CHROME`); `browser_session.py` accepts an explicit executable path or a Playwright channel (Edge on Windows dev) | `browser_service.py:24,289`, `browser_session.py:216-218` | n/a |
| `tests/test_browser_watchdog.py` skips without `google-chrome` or `chromium` on PATH | test | skipped |
| Persistent profile per member under `agent_memory.scope_dir("member_browser")/profiles/<sha256(tenant:user)>`; downloads refused; SSRF guard on every request | `browser_session.py` | |

### 1.6 Sandbox / launcher (agentpc jobs and, later, desktop sessions)

| Expectation | Where | Status |
|---|---|---|
| `bwrap` (bubblewrap) on PATH and `/sys/fs/cgroup/cgroup.controllers` (cgroup v2) | `sandbox._probe()`; `deploy_prereqs.py` additionally runs `bwrap --ro-bind / / --unshare-all true` to prove unprivileged user namespaces | capability `unsupported` when missing |
| Root launcher installed at `/opt/mbang-agentpc/apc_run.py` (+ `apc_serve.py`, `lib/`, `etc/passwd|group|hosts`), own venv `/opt/mbang-agentpc/venv` (pandas, openpyxl, xlsxwriter, matplotlib, requests, beautifulsoup4, lxml, playwright==1.64.0, python-docx, reportlab, uvicorn==0.38.0), system user `mbagent`, state roots `OPERATOR_AGENTPC_BASE` (default `/var/lib/mbang-agentpc`) and `OPERATOR_AGENTPC_STAGE_BASE` with `members/ run/ mnt/` | `deploy/agentpc_install.sh`, `sandbox.LAUNCHER`, `sandbox.base()` | `access_blocked` when primitives exist but launcher/`sudo -n`/members dir do not |
| `sudo -n true` must succeed for the app user | `sandbox._sudo_ok()` | |
| `AF_UNIX` for the guarded egress proxy | `_probe()` | |
| Desktop sessions under the launcher: **not wired** ("a `apc_desktop.py` launcher mode" does not exist) | `desktop_runtime.py` docstring, `docs/MEMBER_COMPUTER_RUNTIME.md` section 2 | `missing: needs an apc_desktop.py launcher mode and the staging escape test` |
| Proof gates: `AGENTPC_REAL=1 pytest tests/test_agentpc.py::test_real_sandbox_escapes`; `OPERATOR_DESKTOP_REAL=1 pytest tests/test_member_computer_lifecycle.py::test_linux_desktop_real` | tests | never run |

### 1.7 Input/stream protocol and session registry

| Item | What exists | What is absent |
|---|---|---|
| Frames to the viewer | HTTP polling `GET /api/browser/sessions/{sid}/frame` with HMAC `X-Viewer-Token` (key `DATA_DIR/run/viewer_token.key`, 90 s TTL) | WebSocket/VNC transport: **none**. `uvicorn` has no `websockets`/`wsproto`; no route. `deploy_prereqs.py --target linux` marks `x11vnc|Xvnc` and `websockify` REQUIRED although no code calls them: an inconsistency to resolve (either add the transport or make them optional) |
| Input | HTTP POST with `X-Browser-Lease`, Origin/Referer check | |
| Progress | `GET /api/progress/events` polling; `GET /api/progress/stream` SSE (<= 55 s windows) | |
| Session registry | in-memory `Manager` per web process + durable `browser_sessions` / `browser_session_history` tables (with `worker_url`) per workspace DB; orphan sweep after `ORPHAN_S`=30 s from another `BOOT` | cross-process registry: only via `OPERATOR_WORKER_URL` forwarding (`unverified`) |
| Proxy | `operator_ai/public_proxy.py` sticky routing by workspace + `api_browser.forward_to_owner` | real multi-process run |

### 1.8 OCR / documents (member uploads and screenshots)

| Expectation | Where | Present on this box |
|---|---|---|
| `pdftotext -layout` (poppler-utils) | `uploads._pdf`, `threads.py:118` | Git-for-Windows `pdftotext` only |
| `pdftoppm -png -r 110` (poppler-utils) for scanned PDFs | `uploads._pdf_pages`; failing test `tests/test_uploads_scan.py::test_scanned_pdf_is_read_with_vision` | **absent** (reported) |
| `tesseract` binary | probed by `readiness.py` and `deploy_prereqs.py` (REQUIRED); installed in the Dockerfile; **not called by the app** (screenshot OCR = `OPERATOR_OCR_PY` python with `rapidocr_onnxruntime`, `scripts/ocr_image.py`) | **absent** (reported) |
| `rapidocr_onnxruntime` in a separate venv at `OPERATOR_OCR_PY` (default `/home/box/.venvs/ocr/bin/python`) | `threads.py:20,103` | not in `requirements.lock`; venv absent here |
| `ffmpeg` / `ffprobe` | `deploy_prereqs.py` REQUIRED (video/audio cutting, creative renders); `scripts/stt_worker.py` decodes with ffmpeg | not re-checked in this session |

## 2. Voice: what the code expects

| Fact (code) | Where |
|---|---|
| Engine interface: `voices()` / `recognise(wav, cancel, timeout)` / `synthesise(text, wav, voice, cancel, timeout)` | `voice_audio.py` docstring |
| Three adapters: `FixtureAdapter` (tests only, `use_adapter()`), `SapiAdapter` (Windows System.Speech via `powershell.exe`; `OPERATOR_VOICE_SAPI=0` disables) and `LinuxLocalAdapter` (faster-whisper through `scripts/stt_worker.py` + a local piper or espeak-ng binary; `OPERATOR_VOICE_LINUX=0` disables). Each is detected once per process, so restart after installing an engine | `voice_audio.py` |
| `local_engine()` on Linux returns the adapter only when a bounded probe proved **both** halves run; otherwise `None`, capability `unsupported`, sessions refused, and `voice_audio.capabilities()` names each missing piece (`linux_engine_probe`, `text.audio_local_engine`). Other non-Windows platforms still have no engine | `voice_audio.py` `linux_probe`, `linux_engine_report` |
| Audio contract: 16 kHz mono 16-bit PCM WAV, <= 1.1 MB per segment (~34 s), <= 60 s per utterance, <= 64 segments, <= 2400 chars per spoken reply; plain HTTP, no websocket | constants at the top of `voice_audio.py` |
| Storage: `<DATA_DIR>/voice_audio/<tenant>/<member>/<session>/` 0700; caller audio deleted once recognised; retention `voice_audio_retention_hours` (24) | docstring |
| Readiness probes: STT = `faster_whisper` importable, else `whisper`; TTS = `piper` on PATH, else `pyttsx3` importable. Both **optional** in `deploy_prereqs.py` (`required=False`) | `readiness.py:327-328`, `deploy_prereqs.py` |
| `scripts/stt_worker.py` (faster-whisper `base`, int8, CPU, `STT_MODEL`, `STT_THREADS`=3, ffmpeg decode) is what `LinuxLocalAdapter` starts, one worker per turn, audio passed by file path | `scripts/stt_worker.py`, `voice_audio.py` |
| `faster_whisper` is **not in `requirements.lock`** | `requirements.lock` (50 pins) |

**Evidence: `LinuxLocalAdapter` has only been exercised against stand-ins** (small Python scripts acting as the worker and the TTS binary,
on a Windows box; `tests/test_voice_linux_adapter.py`). It has never run real faster-whisper, piper or espeak-ng. It needs a real Linux host
with a real microphone before anyone calls it working. The test that a kill reaches the worker's own child (ffmpeg) is POSIX-only and has
never run. It is push-to-talk over HTTP only; it adds no telephone calling. `missing: the owner's choice of engines below, their install, and that real-host check.`

### 2.1 Linux voice environment variables

| Variable | Default | Meaning |
|---|---|---|
| `OPERATOR_VOICE_LINUX` | `1` | `0` turns Linux engine detection off (the `OPERATOR_VOICE_SAPI` equivalent; that one governs Windows only) |
| `OPERATOR_VOICE_STT_PY` | `WHISPER_PY`, else the app's own interpreter | Python that must be able to `import faster_whisper` |
| `OPERATOR_VOICE_STT_WORKER` | `scripts/stt_worker.py` | Worker speaking the stt_worker line protocol |
| `OPERATOR_VOICE_STT_LANG` | unset (the worker auto-detects) | Language code sent with each request, e.g. `en` |
| `STT_MODEL`, `STT_THREADS` | `base`, `3` | Read by the worker. Passed through to it |
| `HF_HOME`, `HF_HUB_CACHE`, `XDG_CACHE_HOME` | unset | Where the worker finds its model. Passed through. `HF_HUB_OFFLINE=1` is always forced for the worker, so **download the model beforehand**: it never downloads at run time, and the probe reports the worker not ready instead |
| `OPERATOR_VOICE_TTS_BIN` | auto: `piper` if on PATH with a model set, else `espeak-ng`, else `piper` (reported as lacking a model) | The TTS binary, a path or a name on PATH |
| `OPERATOR_VOICE_TTS_CMD` | unset | JSON list of strings, wins over `OPERATOR_VOICE_TTS_BIN`, for a command with leading arguments, e.g. `["python3", "-m", "piper"]`. Never run through a shell |
| `OPERATOR_VOICE_TTS_KIND` | inferred from the binary's name | `piper` or `espeak-ng`: decides the flags. Needed when `OPERATOR_VOICE_TTS_CMD` starts with something else |
| `OPERATOR_VOICE_PIPER_MODEL` | unset (required for piper) | Path of the voice's `.onnx`. Its file name, without `.onnx`, is the voice name members see |
| `OPERATOR_VOICE_TTS_VOICE` | `en` | espeak-ng voice |
| `ESPEAK_DATA_PATH` | unset | Passed through to the TTS child |

What the probe runs, each step bounded: `import faster_whisper` in the interpreter (30 s); the worker up to its `ready` line, which loads the
model (60 s); `ffmpeg` on PATH; one real test synthesis of a fixed word that must give a usable WAV (30 s). Commands the adapter runs:
`<tts> --model <onnx> --output_file <tmp>` (piper), `<tts> --stdin -w <tmp> -v <voice>` (espeak-ng), `<py> <worker>`.

How it behaves: engine children get a short allow-listed environment, not the server's API keys; reply text reaches the binary only as a file on
its stdin, with whitespace collapsed to one line; each child is killed as a process group on cancel, barge-in, timeout or runaway output; TTS
output of any rate from 8 to 96 kHz (mono, 16-bit PCM) is converted to 16 kHz by linear interpolation, whose audible quality has not been assessed.
Known costs: one worker per turn means a model load on every turn, and there is no cap on concurrent workers across members.

## 3. Absent on this Windows box (reported this session) and what each unblocks

| Item | Platform here | Unblocks |
|---|---|---|
| poppler-utils (`pdftoppm`; `pdftotext` is only the Git-for-Windows copy) | Windows 11 | `tests/test_uploads_scan.py::test_scanned_pdf_is_read_with_vision`; scanned-PDF page rendering in `uploads._pdf_pages` |
| tesseract | Windows 11 | nothing in the app calls it; clears the REQUIRED row in `scripts/deploy_prereqs.py` and the `tesseract` capability flag in `readiness.py`. Decision needed: install it or demote the row to optional |
| Playwright Chromium (`python -m playwright install chromium`) | Windows 11 | `deploy_prereqs.py` "chromium for playwright" REQUIRED row; real-browser paths in `tests/test_member_computer_lifecycle.py` (the `real` fixture), `tests/test_browser_handoff.py` real cases, `tests/test_browser_watchdog.py` (needs `google-chrome`/`chromium` on PATH, so Chromium alone does not unskip it) |

The consolidated approval form for these and the Linux items is `docs/INSTALL_REQUESTS.md`.

## 4. Candidate open-source components (OPTIONS for the owner; none chosen)

### 4.1 Desktop display, input, capture (what the code already targets)

| Component | Role | Licence | Debian/Ubuntu package | Approx. installed size | Note |
|---|---|---|---|---|---|
| Xvfb | virtual X server, one per session | MIT/X11 | `xvfb` | ~10 MB (+ X libs) | the only display server the code starts |
| xauth | per-session MIT-MAGIC-COOKIE | MIT/X11 | `xauth` | <1 MB | required by code |
| xdotool | XTEST input, window placement | BSD-3 | `xdotool` | ~1 MB | required by code |
| x11-apps (xwd) | frame capture | MIT/X11 | `x11-apps` | ~3 MB | preferred grabber |
| ffmpeg | alternate grabber; media tools; STT decode | LGPL-2.1+/GPL-2+ (build-dependent) | `ffmpeg` | ~60-80 MB with libs | REQUIRED by `deploy_prereqs.py` for media |
| mousepad | default allow-listed editor | GPL-2+ | `mousepad` | ~5 MB (+ GTK3 ~100 MB if absent) | default in `DEFAULT_APPS` |
| galculator | default allow-listed calculator | GPL-2+ | `galculator` | ~2 MB (+ GTK) | default in `DEFAULT_APPS` |
| Alternative lightweight apps for `OPERATOR_DESKTOP_APPS` | e.g. `leafpad`/`l3afpad` (GPL-2+), `gnome-calculator` (GPL-3+), `libreoffice-writer` (MPL-2.0, ~400 MB) | as listed | | | owner's call; shells/terminals are refused by code |

### 4.2 Compositor alternatives (NOT what the code targets today)

| Option | Licence | Package | Size | Why it is only an option |
|---|---|---|---|---|
| Xvfb + no WM (current code) | MIT | `xvfb` | small | zero code change |
| Xvfb + minimal WM (`openbox` BSD-3 / `fluxbox` MIT / `xfwm4` GPL-2+) | as listed | `openbox` etc. | 1-5 MB | `deploy_prereqs.py` lists a WM as optional; the code does not need one |
| Weston/Wayland headless (`weston` MIT) or `cage` (MIT) | MIT | `weston`, `cage` | 10-30 MB | would need a new driver: xdotool/XTEST and xwd do not apply to Wayland |
| Xpra (GPL-2+) | GPL | `xpra` | ~20 MB + deps | HTML5 client built in; would replace the frame polling with Xpra's own protocol: new transport code |

### 4.3 Browser engine

| Option | Licence | How installed | Size | Note |
|---|---|---|---|---|
| Playwright Chromium (what `deploy_prereqs.py` checks for) | Chromium: BSD-3 + third-party notices | `python -m playwright install chromium` (downloads from Microsoft's CDN); `--with-deps` adds apt libs | ~300-400 MB per build | matches `playwright==1.64.0` in the lock |
| Google Chrome stable (what `browser_service.CHROME` points to and the box used) | proprietary EULA (free of charge) | Google apt repo `google-chrome-stable` | ~300 MB | `docs/MEMBER_COMPUTER_RUNTIME.md` section 7 names it |
| Debian `chromium` package | BSD-3 | `chromium` | ~250 MB | needs `executable_path` set; not probed by `deploy_prereqs.py` |
| Firefox via Playwright | MPL-2.0 | `playwright install firefox` | ~250 MB | the code calls `pw.chromium` only: code change |

### 4.4 Sandbox launcher

| Option | Licence | Package | Size | Note |
|---|---|---|---|---|
| bubblewrap (what `sbin/apc_run.py` uses) | LGPL-2.0+ | `bubblewrap` | <1 MB | needs unprivileged user namespaces (`kernel.unprivileged_userns_clone=1` or an AppArmor profile on Ubuntu 24.04) |
| cgroup v2 | kernel | n/a | | default on Debian 12 / Ubuntu 22.04+ |
| firejail | GPL-2 | `firejail` | ~2 MB | would need a launcher rewrite; setuid binary |
| systemd-nspawn / containers | LGPL / Apache-2.0 | `systemd-container`, `podman` | 1-50 MB | different isolation model; launcher rewrite |

### 4.5 Streaming transport (if the owner wants lower latency than frame polling)

| Option | Licence | Package / pip | Size | Code impact |
|---|---|---|---|---|
| Keep HTTP polling + SSE (current) | n/a | none | 0 | none; Caddy as configured |
| WebSocket frames: `websockets` (BSD-3) or `wsproto` (MIT) pip into uvicorn | as listed | `pip install websockets` / `wsproto` | ~1 MB | new route + client; lock change (`docs/MEMBER_COMPUTER_RUNTIME.md` section 4) |
| VNC: `x11vnc` (GPL-2+) or `tigervnc-standalone-server` (GPL-2+) + `websockify` (LGPL-3) + noVNC (MPL-2.0) | as listed | `x11vnc`, `websockify`, `novnc` | 5-15 MB | this is what `deploy_prereqs.py` lists as REQUIRED; no code uses it today: either implement or demote |
| WebRTC (GStreamer `gstreamer1.0-plugins-bad` LGPL; or `aiortc` BSD-3 pip) | as listed | | 20-100 MB | largest change |

### 4.6 Voice STT options (Linux; `LinuxLocalAdapter` drives faster-whisper only)

| Option | Licence (code / model) | Install | Size | Note |
|---|---|---|---|---|
| faster-whisper (CTranslate2) | MIT / Whisper weights MIT | `pip install faster-whisper` (+ `ctranslate2`, `onnxruntime` already pinned) | ~100 MB code; `base` model ~150 MB, `small` ~500 MB | `scripts/stt_worker.py` already targets it; CPU int8; `docs/CAPACITY_700.md` assumes ~1 vCPU per stream for `small` |
| whisper.cpp | MIT | build from source or `pip install pywhispercpp` | ~50 MB + models (ggml) | smaller footprint; new subprocess adapter |
| Vosk | Apache-2.0 / models Apache-2.0 | `pip install vosk` | ~30 MB code; en model 40 MB-1.8 GB | streaming-friendly, lower accuracy |
| OpenAI Whisper reference | MIT | `pip install openai-whisper` (pulls torch ~800 MB) | ~1 GB+ | heaviest; `readiness.py` already probes `whisper` as a fallback |
| Coqui STT | MPL-2.0 | pip | | project archived upstream; listed for completeness |

### 4.7 Voice TTS options (Linux; `LinuxLocalAdapter` drives piper and espeak-ng only)

| Option | Licence (code / voices) | Install | Size | Note |
|---|---|---|---|---|
| Piper | MIT / per-voice (most CC-BY or public-domain; check each) | binary release or `pip install piper-tts` | ~20 MB + 20-100 MB per voice | `readiness.py` and `deploy_prereqs.py` already probe `piper` on PATH |
| espeak-ng | GPL-3+ | `espeak-ng` apt | ~10 MB | robotic; also a Piper dependency for phonemes |
| pyttsx3 | MPL-2.0 (drives espeak on Linux) | `pip install pyttsx3` | <1 MB + espeak | probed by `readiness.py` as fallback |
| Coqui TTS | MPL-2.0 / model licences vary (some non-commercial) | pip (torch) | ~1-2 GB | heavy; licence check per model |
| Festival / Flite | MIT-style | `festival`, `flite` apt | 5-50 MB | dated voices |

Voice rule from the code that any option must respect: stock engine voices only; a consented clone is validated and then refused on the
local path (`choose_voice`); no third person's voice.

## 5. Decision list for the owner (no defaults chosen here)

1. Desktop stack: accept the Xvfb/xdotool/xwd set the code targets (4.1), or ask for a Wayland/Xpra driver (4.2, engineering).
2. Browser engine: Playwright Chromium vs Google Chrome vs Debian chromium (4.3). Affects `deploy_prereqs.py` and `browser_service.CHROME`.
3. Desktop apps allow-list beyond mousepad/galculator (`OPERATOR_DESKTOP_APPS`).
4. Streaming: keep polling, add WebSocket, or implement the VNC path that `deploy_prereqs.py` currently demands (4.5). Until decided,
   `deploy_prereqs.py --target linux` will always exit 1 on a host without x11vnc/websockify.
5. Sandbox: bubblewrap as written (4.4), and whether desktop sessions must also run under the launcher before members may use them.
6. STT engine and model size; TTS engine and voices (4.6, 4.7). The adapter drives faster-whisper plus piper or espeak-ng; any other choice needs code.
7. OCR: keep rapidocr in a separate venv (`OPERATOR_OCR_PY`), or move to tesseract (which is what the Dockerfile installs and
   `deploy_prereqs.py` requires) and change `threads.py`.
8. Whether the three Windows installs (poppler, tesseract, Playwright Chromium) are approved for this dev box: `docs/INSTALL_REQUESTS.md`.
