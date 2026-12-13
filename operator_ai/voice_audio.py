"""Package 40: push-to-talk AUDIO sessions for the voice agent (speech in -> agent turn -> speech out), over plain HTTP.

There is no websocket in this build: the browser records one utterance, encodes it as 16 kHz mono 16-bit PCM WAV and uploads it as one
or more segments; the reply comes back as a WAV fetched by URL. Everything between is the SAME typed-turn agent (voice.audio_turn ->
voice_agent.coach_brain / setter_brain), so the AI disclosure, guardrails, genuine-uncertainty holds and the source-free spoken-text rule
(voice.spoken: meaning_guard keeps every negation, condition, price, unit and opt-out) apply to audio exactly as they do to typed turns.

Session states: listening -> recognising -> thinking -> speaking (synthesising, then reply ready to play) -> listening.
  interrupted  a new utterance (barge-in) or an explicit interrupt stopped the in-flight recognition / agent turn / synthesis / playback;
  failed       the last turn failed (engine error, nothing heard); the session stays usable and the next upload starts a new turn;
  canceled     the caller canceled: in-flight work killed, call closed, all session audio deleted (terminal);
  ended        hung up normally, quota exhausted, consent revoked or retention expired (terminal; audio deleted).

Engines (one interface: voices() / recognise(wav, cancel, timeout) / synthesise(text, wav, voice, cancel, timeout)):
  FixtureAdapter  CONTROLLED test double, never offered to members: transcripts are looked up by the sha256 of known fixture WAVs and the
                  "speech" it produces is a deterministic synthetic tone. Installed only by test code through use_adapter().
  SapiAdapter     Windows' built-in offline System.Speech via powershell.exe in a subprocess with a timeout. User text never reaches a
                  command line: it is written to a file in the member's session dir and the script reads that file. Stock system voices
                  only (e.g. 'Microsoft Zira Desktop', generic voices, not real people). Detected once per process.
  LinuxLocalAdapter  faster-whisper through scripts/stt_worker.py + a local piper or espeak-ng binary, each in a killable subprocess. Only
                  offered when a bounded probe proved BOTH can run. EXERCISED ONLY AGAINST STAND-INS so far: see its docstring.
  Anything else (mac, or Linux without those engines): no engine, capability 'unsupported', sessions refused with an honest message.

Binding, quota, privacy:
  * a session is a voice.py call with transport 'local_audio': bound to tenant + member + the member's typed call consent + account
    state, and its minutes come from the durable atomic ledger (voice.reserve); each turn charges caller audio seconds + reply words.
  * raw audio lives only in <data>/voice_audio/<tenant>/<member>/<session>/ (0700). Caller audio is deleted as soon as it is
    recognised (unless the owner sets voice_audio_keep_caller_audio); reply audio is deleted when the session ends or is canceled, and
    anything older than voice_audio_retention_hours (default 24) is purged. Transcripts are scrubbed of secrets (voice.scrub_secrets).
  * every read and write checks tenant AND member: another member (the owner included) or another tenant gets 'not found'.
  * voices: the engine's stock voices only. A consented clone (voice_clone.py: consent bound to the sample hash and the member's own
    name) is validated and then refused here, because no local engine can voice it; a named third person is never accepted.
  * no Grok / xAI voice product is embedded or claimed."""
import array, atexit, contextlib, contextvars, hashlib, json, logging, math, os, queue, re, shutil, signal, struct, subprocess, sys, threading, time, uuid, weakref
from pathlib import Path
from . import config

SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH = 16000, 1, 2
MAX_SEGMENT_BYTES = 1_100_000          # ~34 s of 16 kHz mono 16-bit PCM per upload
MAX_UTTERANCE_S = 60.0                 # one push-to-talk turn
MIN_UTTERANCE_S = 0.25
MAX_SEGMENTS = 64
VOICE_WORKERS = max(1, int(os.environ.get("OPERATOR_VOICE_WORKERS", "2") or 2))   # speech engine jobs at once across all members; each keeps its model loaded
ENGINE_WAIT_S = 30.0                   # a turn waits this long for a free engine, then says so
MAX_SPEAK_CHARS = 2400                 # longer replies are refused, never silently truncated (a cut could drop a negation)
STATES = ("listening", "recognising", "thinking", "speaking", "interrupted", "canceled", "ended", "failed")
TERMINAL = ("canceled", "ended")
_IN_FLIGHT = ("recognising", "thinking", "speaking", "ready")
_TURN_FINAL = ("spoken", "interrupted", "canceled", "failed")

class AudioError(ValueError): pass
class FormatError(AudioError): pass             # not a 16 kHz mono 16-bit PCM WAV
class TooLarge(AudioError): pass
class Gone(AudioError): pass                    # audio interrupted / deleted / expired
class EngineError(RuntimeError): pass
class Canceled(Exception): pass

SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_audio_sessions(id TEXT PRIMARY KEY, tenant TEXT, username TEXT, call_id INTEGER, mode TEXT, engine TEXT,
  voice TEXT, state TEXT, current_turn TEXT, error TEXT, ended_reason TEXT, pending_s REAL DEFAULT 0, pending_n INTEGER DEFAULT 0,
  n_turns INTEGER DEFAULT 0, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS voice_audio_turns(id TEXT PRIMARY KEY, session_id TEXT, n INTEGER, kind TEXT, state TEXT, heard TEXT, answer TEXT,
  speak TEXT, label TEXT, citations TEXT, audio_s REAL DEFAULT 0, reply_s REAL DEFAULT 0, reply_file TEXT, error TEXT, created REAL, updated REAL);
"""

def _db():
    from . import db
    return db

def init():
    db = _db()
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)
    if not any(c["name"] == "timing" for c in db.q("PRAGMA table_info(voice_audio_turns)")):
        db.x("ALTER TABLE voice_audio_turns ADD COLUMN timing TEXT")

# ================================================================== WAV (16 kHz mono 16-bit PCM only)
def parse_wav(data: bytes):
    """(pcm_bytes, seconds) for a 16 kHz mono 16-bit PCM WAV; FormatError naming the problem otherwise (non-PCM, wrong rate, stereo...)."""
    if not data or len(data) < 44: raise FormatError("That isn't a WAV file (too short).")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE": raise FormatError("That isn't a WAV file: send 16 kHz mono 16-bit PCM WAV.")
    pos, fmt, pcm = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if body + size > len(data): raise FormatError("The WAV file is truncated.")
        if cid == b"fmt ":
            if size < 16: raise FormatError("The WAV format header is damaged.")
            fmt = struct.unpack("<HHIIHH", data[body:body + 16])
        elif cid == b"data":
            pcm = data[body:body + size]
        pos = body + size + (size & 1)
    if fmt is None or pcm is None: raise FormatError("The WAV file has no format or data section.")
    tag, ch, rate, _brate, align, bits = fmt
    if tag != 1: raise FormatError(f"The WAV is not PCM (format tag {tag}): send 16-bit PCM, not float or compressed audio.")
    if ch != CHANNELS: raise FormatError(f"The WAV has {ch} channels: send mono.")
    if rate != SAMPLE_RATE: raise FormatError(f"The WAV is {rate} Hz: send 16000 Hz.")
    if bits != 16 or align != 2: raise FormatError(f"The WAV is {bits}-bit: send 16-bit PCM.")
    if len(pcm) % 2: pcm = pcm[:-1]
    return pcm, len(pcm) / (SAMPLE_RATE * SAMPLE_WIDTH)

def make_wav(pcm: bytes) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, 1, CHANNELS, SAMPLE_RATE, SAMPLE_RATE * SAMPLE_WIDTH, SAMPLE_WIDTH, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)

def tone_wav(seed: str, seconds: float) -> bytes:
    """A deterministic synthetic tone (NOT speech, NOT anyone's voice): the fixture adapter's input and output audio."""
    h = hashlib.sha256((seed or "").encode()).digest()
    f, n = 220 + h[0] * 2, int(SAMPLE_RATE * max(0.05, seconds))
    a = array.array("h", (int(6000 * math.sin(2 * math.pi * f * i / SAMPLE_RATE)) for i in range(n)))
    if sys.byteorder != "little": a.byteswap()
    return make_wav(a.tobytes())

def sha256(b: bytes) -> str: return hashlib.sha256(b or b"").hexdigest()

# ================================================================== engines
class FixtureAdapter:
    """CONTROLLED TEST DOUBLE. Not a speech engine: recognise() looks the WAV's sha256 up in `transcripts`; synthesise() writes a
    deterministic tone and records the exact text it was asked to say (so tests can assert what would have been spoken). `synth_gate`
    (a threading.Event) holds synthesis open until set, so tests can interrupt it mid-way."""
    name = "fixture"
    label = "FIXTURE adapter (CONTROLLED test double: transcripts looked up by WAV hash, output is a synthetic tone, not speech)"
    controlled = True
    def __init__(self, transcripts=None, synth_gate=None, think_gate=None):
        self.transcripts = dict(transcripts or {}); self.synth_gate = synth_gate
        self.spoken, self.canceled, self.recognised = [], [], []
        self.synth_started = threading.Event()
    def voices(self): return ["fixture-tone (DEMO, not a voice)"]
    def recognise(self, wav_path, cancel, timeout):
        if cancel.is_set(): raise Canceled()
        h = sha256(Path(wav_path).read_bytes()); self.recognised.append(h)
        return self.transcripts.get(h, "")
    def synthesise(self, text, out_path, voice, cancel, timeout):
        self.synth_started.set()
        t0 = time.monotonic()
        if self.synth_gate is not None:
            while not self.synth_gate.wait(0.01):
                if cancel.is_set(): self.canceled.append(text); raise Canceled()
                if time.monotonic() - t0 > timeout: raise EngineError("fixture synthesis timed out")
        if cancel.is_set(): self.canceled.append(text); raise Canceled()
        self.spoken.append(text)
        Path(out_path).write_bytes(tone_wav(text, min(8.0, 0.3 + 0.03 * len(text))))

PS_SCRIPT = r'''param([string]$Mode, [string]$In = "", [string]$Out = "", [string]$Voice = "")
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$utf8 = New-Object System.Text.UTF8Encoding($false)
if ($Mode -eq "probe") {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $v = @($s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name })
  $s.Dispose()
  $n = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers().Count
  [System.IO.File]::WriteAllText($Out, (ConvertTo-Json -Compress -InputObject @{ voices = $v; recognizers = $n }), $utf8)
  exit 0
}
if ($Mode -eq "synth") {
  $text = [System.IO.File]::ReadAllText($In, [System.Text.Encoding]::UTF8)
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  if ($Voice) { $s.SelectVoice($Voice) }
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
  $s.SetOutputToWaveFile($Out, $fmt)
  $s.Speak($text)
  $s.SetOutputToNull(); $s.Dispose()
  exit 0
}
if ($Mode -eq "recognize") {
  $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine
  $r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
  $r.SetInputToWaveFile($In)
  $parts = New-Object System.Collections.Generic.List[string]
  for ($i = 0; $i -lt 400; $i++) {
    try { $res = $r.Recognize() } catch [System.InvalidOperationException] { break }
    if ($res -eq $null) { break }
    $parts.Add($res.Text)
  }
  $r.Dispose()
  [System.IO.File]::WriteAllText($Out, ($parts -join " "), $utf8)
  exit 0
}
exit 2
'''
STOCK_SAPI = re.compile(r"Microsoft [A-Z][a-z]+ Desktop")    # Windows' generic stock voices (David, Zira, ...): not real people

def _engine_dir():
    d = Path(config.DATA_DIR) / "voice_audio" / "_engine"
    d.mkdir(parents=True, exist_ok=True)
    return d

def _ps_exe():
    return shutil.which("powershell.exe") or shutil.which("powershell")

def _script_path():
    p = _engine_dir() / f"sapi_{sha256(PS_SCRIPT.encode())[:12]}.ps1"
    if not p.exists() or p.read_text(encoding="utf-8") != PS_SCRIPT: p.write_text(PS_SCRIPT, encoding="utf-8")
    return p

def _run_ps(mode, inp, out, voice, cancel, timeout, workdir):
    """Run the fixed SAPI script. Arguments are a list (no shell); `inp`/`out` are paths this module generated; user text only ever
    travels inside the file at `inp`. Killed on cancel or timeout."""
    exe = _ps_exe()
    if not exe: raise EngineError("PowerShell is not available")
    err = Path(workdir) / f".ps_{uuid.uuid4().hex[:8]}.err"
    args = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(_script_path()), "-Mode", mode,
            "-In", str(inp or ""), "-Out", str(out), "-Voice", voice or ""]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with open(err, "wb") as ef:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=ef, creationflags=flags)
        t0 = time.monotonic()
        try:
            while p.poll() is None:
                if cancel is not None and cancel.is_set(): p.kill(); p.wait(10); raise Canceled()
                if time.monotonic() - t0 > timeout: p.kill(); p.wait(10); raise EngineError(f"the local speech engine timed out after {int(timeout)} s")
                time.sleep(0.03)
        finally:
            if p.poll() is None:
                try: p.kill()
                except Exception: pass
    try:
        msg = err.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        err.unlink()
    except Exception:
        msg = []
    if p.returncode != 0:
        from . import voice as V
        raise EngineError("local speech engine failed: " + V.scrub_secrets((msg[0] if msg else f"exit {p.returncode}"))[:160])

class SapiAdapter:
    name = "windows_sapi"
    label = "Windows System.Speech (SAPI): offline, on this server, stock system voices"
    controlled = False
    def __init__(self, voices, recognizers):
        self._voices = [v for v in voices if STOCK_SAPI.fullmatch(v)]; self.recognizers = recognizers
    def voices(self): return list(self._voices)
    def recognise(self, wav_path, cancel, timeout):
        wd = Path(wav_path).parent; out = wd / f".stt_{uuid.uuid4().hex[:8]}.txt"
        try:
            _run_ps("recognize", wav_path, out, "", cancel, timeout, wd)
            return out.read_text(encoding="utf-8").strip() if out.exists() else ""
        finally:
            if out.exists(): out.unlink()
    def synthesise(self, text, out_path, voice, cancel, timeout):
        if voice and voice not in self._voices: raise EngineError("that voice is not one of this engine's stock voices")
        wd = Path(out_path).parent; tf = wd / f".tts_{uuid.uuid4().hex[:8]}.txt"
        tf.write_text(text, encoding="utf-8")                  # the text travels in a file, never on a command line
        try:
            _run_ps("synth", tf, out_path, voice, cancel, timeout, wd)
        except BaseException:
            if Path(out_path).exists(): Path(out_path).unlink()
            raise
        finally:
            if tf.exists(): tf.unlink()

# ------------------------------------------------------------------ Linux local engine (additive: the Windows path above does not use any of this)
STT_MODULE = "faster_whisper"
_STT_IMPORT_TIMEOUT_S, _STT_READY_TIMEOUT_S, _TTS_PROBE_TIMEOUT_S = 30, 60, 30
MAX_RECOGNISE_BYTES = int(MAX_UTTERANCE_S * SAMPLE_RATE * SAMPLE_WIDTH) + 4096    # one full-length turn plus its WAV header
MAX_TTS_RAW_BYTES = 64_000_000                                                    # far above MAX_SPEAK_CHARS read aloud at 48 kHz; beyond it the child is killed
MAX_ENGINE_STDOUT_BYTES = 1_000_000
_SAFE_VOICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,79}")
# Engines get only what they need to run, never the server's API keys. HF_HUB_OFFLINE is forced in _engine_env: a missing model fails, it never downloads.
_ENGINE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "PYTHONPATH", "PYTHONUTF8", "VIRTUAL_ENV", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT",
               "XDG_CACHE_HOME", "HF_HOME", "HF_HUB_CACHE", "STT_MODEL", "STT_THREADS", "ESPEAK_DATA_PATH")
_log = logging.getLogger(__name__)

def _engine_env():
    env = {k: os.environ[k] for k in _ENGINE_ENV if k in os.environ}
    env["HF_HUB_OFFLINE"] = "1"
    return env

def _rm(*files):
    """Best effort: a failed delete must not turn a cancel into a failure. Whatever is left in a session dir goes with the session."""
    for f in files:
        try: Path(f).unlink(missing_ok=True)
        except OSError: pass

def _kill_tree(p):
    """SIGKILL the engine's whole process group (stt_worker.py runs ffmpeg as a grandchild), then reap it. Windows has no group here: direct child only."""
    try:
        if os.name == "posix": os.killpg(p.pid, signal.SIGKILL)
        else: p.kill()
    except OSError:
        try: p.kill()
        except OSError: pass
    try: p.wait(10)
    except subprocess.TimeoutExpired: pass

def _run_engine(argv, stdin_path, stdout_path, err_path, cancel, timeout, watch=()):
    """Run one engine child: argv list, never a shell; stdin comes from a file this module wrote and stdout/stderr go to files, so no pipe can
    block. Polled like _run_ps; on cancel, timeout or a file in `watch` passing its (path, limit) the child is killed before this returns."""
    stdin_f = open(stdin_path, "rb") if stdin_path else None
    try:
        with open(stdout_path, "wb") as of, open(err_path, "wb") as ef:
            try:
                p = subprocess.Popen([str(a) for a in argv], stdin=stdin_f or subprocess.DEVNULL, stdout=of, stderr=ef, env=_engine_env(), shell=False,
                                     start_new_session=os.name == "posix", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                raise EngineError(f"the local speech engine could not start ({type(e).__name__})")
            t0 = time.monotonic()
            try:
                while p.poll() is None:
                    if cancel is not None and cancel.is_set(): raise Canceled()
                    if time.monotonic() - t0 > timeout: raise EngineError(f"the local speech engine timed out after {int(timeout)} s")
                    for path, limit in watch:
                        if Path(path).exists() and Path(path).stat().st_size > limit: raise EngineError("the local speech engine produced too much output")
                    time.sleep(0.03)
            finally:
                if p.poll() is None: _kill_tree(p)
    finally:
        if stdin_f: stdin_f.close()
    return p.returncode

def _engine_failure(what, detail, wd):
    from . import voice as V
    return EngineError(f"{what}: " + V.scrub_secrets(str(detail or "").replace(str(wd), "<session>"))[:160])

def _first_line(path):
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError: return ""
    return lines[0] if lines else ""

def _resample_pcm16(pcm, rate):
    """Linear interpolation to SAMPLE_RATE. Enough to meet the transport format; its audible quality has not been assessed."""
    if rate == SAMPLE_RATE: return pcm
    a = array.array("h"); a.frombytes(pcm)
    if sys.byteorder != "little": a.byteswap()
    n, step = int(len(a) * SAMPLE_RATE / rate), rate / SAMPLE_RATE
    out = array.array("h", bytes(2 * n))
    for i in range(n):
        pos = i * step; j = int(pos)
        s0 = a[j]; s1 = a[j + 1] if j + 1 < len(a) else s0
        out[i] = int(s0 + (s1 - s0) * (pos - j))
    if sys.byteorder != "little": out.byteswap()
    return out.tobytes()

def _to_transport_wav(data):
    """A TTS binary's mono 16-bit PCM WAV at its own rate (piper voices are often 22050 Hz, espeak-ng is 22050 Hz) -> the 16 kHz WAV the transport serves."""
    if len(data or b"") < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE": raise EngineError("the local speech engine did not produce a WAV file")
    pos, fmt, pcm = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if body + size > len(data): raise EngineError("the local speech engine wrote a truncated WAV file")
        if cid == b"fmt " and size >= 16: fmt = struct.unpack("<HHIIHH", data[body:body + 16])
        elif cid == b"data": pcm = data[body:body + size]
        pos = body + size + (size & 1)
    if fmt is None or not pcm: raise EngineError("the local speech engine produced no audio")
    tag, ch, rate, _brate, _align, bits = fmt
    if tag != 1 or ch != 1 or bits != 16 or not 8000 <= rate <= 96000:
        raise EngineError(f"the local speech engine wrote an unusable WAV (format {tag}, {ch} channels, {bits}-bit, {rate} Hz)")
    return make_wav(_resample_pcm16(pcm[:len(pcm) // 2 * 2], rate))

_ENGINE_SLOTS = threading.BoundedSemaphore(VOICE_WORKERS)

@contextlib.contextmanager
def _engine_slot(cancel=None, wait=None):
    """One of the bounded engine places. Waiting can be canceled, and a full server says so instead of starting another process."""
    deadline = time.monotonic() + (ENGINE_WAIT_S if wait is None else wait)
    while not _ENGINE_SLOTS.acquire(timeout=0.05):
        if cancel is not None and cancel.is_set(): raise Canceled()
        if time.monotonic() > deadline: raise EngineError("The speech engine is busy with other calls: try again in a moment.")
    try: yield
    finally: _ENGINE_SLOTS.release()

_STT_WORKERS = weakref.WeakSet()

@atexit.register
def _stop_stt_workers():
    for w in list(_STT_WORKERS): w.stop()

class _SttWorker:
    """One kept-alive recogniser process (scripts/stt_worker.py): the model loads once, not once per turn. Canceling or timing out kills it,
    and the next turn starts a fresh one, so an interrupted recognition can't answer a later turn."""
    def __init__(self, argv):
        self.argv, self.lock, self.p, self.lines, self.first_err = [str(a) for a in argv], threading.Lock(), None, None, ""
        _STT_WORKERS.add(self)
    def alive(self): return self.p is not None and self.p.poll() is None
    def stop(self):
        p, self.p = self.p, None
        if p is not None and p.poll() is None: _kill_tree(p)
    def _start(self):
        self.stop(); self.first_err = ""; self.lines = queue.Queue()
        try:
            self.p = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_engine_env(), shell=False,
                                      start_new_session=os.name == "posix", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.p = None; raise EngineError(f"the local speech engine could not start ({type(e).__name__})")
        lines, p = self.lines, self.p
        def out():
            for b in iter(p.stdout.readline, b""): lines.put(b)
            lines.put(None)
        def err():
            for b in iter(p.stderr.readline, b""):
                if not self.first_err and b.strip(): self.first_err = b.decode("utf-8", "replace").strip()[:200]
        threading.Thread(target=out, daemon=True).start(); threading.Thread(target=err, daemon=True).start()
    def ask(self, request, cancel, timeout):
        """-> the worker's answer dict, or None when it died without one. The caller holds self.lock."""
        if not self.alive(): self._start()
        try:
            self.p.stdin.write((json.dumps(request) + "\n").encode("utf-8")); self.p.stdin.flush()
        except OSError:
            self.p.wait(timeout=5); return None
        t0, seen = time.monotonic(), 0
        while True:
            if cancel is not None and cancel.is_set(): self.stop(); raise Canceled()
            if time.monotonic() - t0 > timeout: self.stop(); raise EngineError(f"the local speech engine timed out after {int(timeout)} s")
            try: b = self.lines.get(timeout=0.03)
            except queue.Empty: continue
            if b is None: return None
            seen += len(b)
            if seen > MAX_ENGINE_STDOUT_BYTES: self.stop(); raise EngineError("the local speech engine produced too much output")
            try: j = json.loads(b.decode("utf-8", "replace"))
            except ValueError: continue                  # a library's chatter on stdout is not part of the protocol
            if isinstance(j, dict) and ("text" in j or "error" in j): return j

class LinuxLocalAdapter:
    """Linux local engine: speech in through the scripts/stt_worker.py line protocol (faster-whisper), speech out through a local piper or
    espeak-ng binary. Same interface as SapiAdapter.

    EVIDENCE: this adapter has only been exercised against stand-ins (small Python scripts acting as the worker and the TTS binary, on a Windows
    box; tests/test_voice_linux_adapter.py). It has never run real faster-whisper, piper or espeak-ng, and it needs a real Linux host with a real
    microphone before anyone may call it working. The process-group kill of a grandchild (ffmpeg) is POSIX-only and has not been run at all.

    Rules kept: argv lists and no shell; user text travels only in a file fed to the child's stdin, never on a command line; audio goes in by file
    path; size, duration, text length and every child's run time are bounded; temp files are deleted; a canceled, barged-in or timed-out turn has its
    child killed before the call returns. One worker per turn, so nothing is shared between members: the price is a model load on every turn."""
    name = "linux_local"
    controlled = False
    def __init__(self, stt_cmd, tts_cmd, tts_kind, voice, piper_model=None, stt_lang=None):
        self.stt_cmd, self.tts_cmd, self.tts_kind, self.piper_model, self.stt_lang = list(stt_cmd or []), list(tts_cmd), tts_kind, piper_model, stt_lang
        self._voices = [voice]
        self.label = (f"Linux local engine (faster-whisper + {tts_kind}): offline, on this server, stock voice. Checked only against stand-in "
                      "engines so far, not yet on a real Linux host with a real microphone")
    def voices(self): return list(self._voices)
    def _tts_argv(self, raw, voice):
        if self.tts_kind == "piper": return self.tts_cmd + ["--model", str(self.piper_model), "--output_file", str(raw)]
        return self.tts_cmd + ["--stdin", "-w", str(raw), "-v", voice]
    def recognise(self, wav_path, cancel, timeout):
        if cancel is not None and cancel.is_set(): raise Canceled()
        wav = Path(wav_path)
        if wav.stat().st_size > MAX_RECOGNISE_BYTES: raise TooLarge(f"That turn is longer than {int(MAX_UTTERANCE_S)} seconds: keep each turn shorter.")
        _pcm, secs = parse_wav(wav.read_bytes())
        if secs > MAX_UTTERANCE_S: raise TooLarge(f"That turn is longer than {int(MAX_UTTERANCE_S)} seconds: keep each turn shorter.")
        wd, worker, t0 = wav.parent, None, time.monotonic()
        pool = getattr(self, "_stt_pool", None)
        if pool is None: pool = self._stt_pool = [_SttWorker(self.stt_cmd) for _ in range(VOICE_WORKERS)]
        while worker is None:                             # a warm worker first, so a free model is reused before another one loads
            if cancel is not None and cancel.is_set(): raise Canceled()
            for w in sorted(pool, key=lambda w: not w.alive()):
                if w.lock.acquire(blocking=False): worker = w; break
            if worker is None:
                if time.monotonic() - t0 > timeout: raise EngineError(f"the local speech engine timed out after {int(timeout)} s")
                time.sleep(0.03)
        try:
            reply = worker.ask({"path": str(wav.resolve()), "lang": self.stt_lang}, cancel, max(1.0, timeout - (time.monotonic() - t0)))
            if reply is None:
                rc = worker.p.poll() if worker.p is not None else None
                time.sleep(0.05); detail = worker.first_err or f"exit {rc}, no answer"
                worker.stop()
                raise _engine_failure("local speech recogniser failed", detail, wd)
            if "error" in reply: raise _engine_failure("local speech recogniser failed", reply["error"], wd)
            return str(reply["text"] or "").strip()
        finally:
            worker.lock.release()
    def synthesise(self, text, out_path, voice, cancel, timeout):
        voice = voice or self._voices[0]
        if voice not in self._voices: raise EngineError("that voice is not one of this engine's stock voices")
        if len(text or "") > MAX_SPEAK_CHARS: raise AudioError("That reply is too long to read out: it is shown as text instead.")   # refused, never cut
        said = re.sub(r"\s+", " ", text or "").strip()    # one line: piper's C++ CLI rewrites its output file per input line, which would drop words
        if not said: raise EngineError("there was nothing to say")
        out = Path(out_path); wd, tag = out.parent, uuid.uuid4().hex[:8]
        tf, raw, so, err = wd / f".tts_{tag}.txt", wd / f".tts_{tag}.raw.wav", wd / f".tts_{tag}.out", wd / f".tts_{tag}.err"
        try:
            tf.write_bytes((said + "\n").encode("utf-8"))
            rc = _run_engine(self._tts_argv(raw, voice), tf, so, err, cancel, timeout, [(raw, MAX_TTS_RAW_BYTES), (so, MAX_ENGINE_STDOUT_BYTES)])
            if rc != 0: raise _engine_failure("local speech engine failed", _first_line(err) or f"exit {rc}", wd)
            if not raw.exists(): raise EngineError("the local speech engine produced no audio")
            if raw.stat().st_size > MAX_TTS_RAW_BYTES: raise EngineError("the local speech engine produced too much output")
            if cancel is not None and cancel.is_set(): raise Canceled()
            out.write_bytes(_to_transport_wav(raw.read_bytes()))
        except BaseException:
            out.unlink(missing_ok=True)
            raise
        finally:
            _rm(tf, raw, so, err)

def _probe_stt():
    """(stt_cmd, missing[]). Proves the worker can start: interpreter present, faster_whisper really imports there, ffmpeg on PATH, worker says ready."""
    missing = []
    py = os.environ.get("OPERATOR_VOICE_STT_PY") or os.environ.get("WHISPER_PY") or sys.executable
    worker = Path(os.environ.get("OPERATOR_VOICE_STT_WORKER") or (config.ROOT / "scripts" / "stt_worker.py"))
    py_bin = shutil.which(py)
    if not py_bin: missing.append("the STT python interpreter was not found (OPERATOR_VOICE_STT_PY)")
    if not worker.is_file(): missing.append("the STT worker script was not found (OPERATOR_VOICE_STT_WORKER)")
    if not shutil.which("ffmpeg"): missing.append("ffmpeg is not on PATH (the STT worker decodes audio with it)")
    if not py_bin: return None, missing
    wd, tag = _engine_dir(), uuid.uuid4().hex[:8]
    out, err = wd / f".stt_probe_{tag}.out", wd / f".stt_probe_{tag}.err"
    try:
        try:
            rc = _run_engine([py_bin, "-c", f"import {STT_MODULE}"], None, out, err, None, _STT_IMPORT_TIMEOUT_S)
        except EngineError:
            missing.append(f"importing python module {STT_MODULE} in the STT interpreter did not finish within {_STT_IMPORT_TIMEOUT_S} s"); return None, missing
        if rc != 0:
            missing.append(f"python module {STT_MODULE} is not importable in the STT interpreter (OPERATOR_VOICE_STT_PY)"); return None, missing
        if not worker.is_file(): return None, missing
        cmd = [py_bin, str(worker)]
        try:
            rc = _run_engine(cmd, None, out, err, None, _STT_READY_TIMEOUT_S, [(out, MAX_ENGINE_STDOUT_BYTES)])     # stdin is empty: ready, then a clean exit
            ready = any(re.fullmatch(r'\{"ready": true\b.*\}\s*', line) for line in out.read_text(encoding="utf-8", errors="replace").splitlines())
        except EngineError:
            ready, rc = False, None
        if not ready or rc != 0:
            _log.warning("voice: STT worker probe failed: exit %s, %s", rc, _first_line(err)[:200])
            missing.append("the STT worker did not report ready (STT_MODEL may not be downloaded: downloads are off for the worker)")
        return (cmd if not missing else None), missing
    finally:
        _rm(out, err)

def _argv_from_env(name):
    """A JSON list of strings from the environment (no shell quoting to get wrong). None when unset, ValueError when malformed."""
    raw = (os.environ.get(name) or "").strip()
    if not raw: return None
    v = json.loads(raw)
    if not (isinstance(v, list) and v and all(isinstance(x, str) and x for x in v)): raise ValueError(name)
    return v

def _probe_tts():
    """(adapter kwargs, missing[]). Chooses the binary the owner named, else piper (with a model) or espeak-ng from PATH, and proves it with a real
    bounded test synthesis of a fixed word, so a binary without its voice data does not count."""
    from . import voice_clone as VC
    try: cmd = _argv_from_env("OPERATOR_VOICE_TTS_CMD")
    except ValueError: return None, ["OPERATOR_VOICE_TTS_CMD is not a JSON list of strings"]
    model = os.environ.get("OPERATOR_VOICE_PIPER_MODEL") or ""
    if not cmd and os.environ.get("OPERATOR_VOICE_TTS_BIN"):
        cmd = [os.environ["OPERATOR_VOICE_TTS_BIN"]]
    elif not cmd:
        piper, espeak = shutil.which("piper"), shutil.which("espeak-ng")
        found = (piper if piper and model else None) or espeak or piper
        if not found: return None, ["no TTS binary: neither piper nor espeak-ng is on PATH (or set OPERATOR_VOICE_TTS_BIN)"]
        cmd = [found]
    resolved = shutil.which(cmd[0])
    if not resolved: return None, ["the configured TTS binary was not found (OPERATOR_VOICE_TTS_BIN / OPERATOR_VOICE_TTS_CMD)"]
    cmd = [resolved] + cmd[1:]
    base = re.sub(r"\.exe$", "", Path(cmd[0]).name.lower())
    kind = (os.environ.get("OPERATOR_VOICE_TTS_KIND") or base).strip().lower()
    if kind not in ("piper", "espeak-ng"): return None, ["cannot tell whether the TTS binary is piper or espeak-ng (set OPERATOR_VOICE_TTS_KIND)"]
    if kind == "piper":
        if not model or not Path(model).is_file(): return None, ["piper has no voice model (OPERATOR_VOICE_PIPER_MODEL must name an .onnx file)"]
        voice = re.sub(r"\.onnx$", "", Path(model).name)
    else:
        voice = os.environ.get("OPERATOR_VOICE_TTS_VOICE") or "en"
    if not _SAFE_VOICE.fullmatch(voice): return None, ["the configured TTS voice name is not usable"]
    if VC.NAMED.search(voice): return None, ["the configured TTS voice names a real person: only stock voices are used"]
    kw = dict(tts_cmd=cmd, tts_kind=kind, voice=voice, piper_model=model or None)
    trial = _engine_dir() / f".tts_probe_{uuid.uuid4().hex[:8]}.wav"
    try:
        LinuxLocalAdapter(None, **kw).synthesise("Testing.", str(trial), voice, None, _TTS_PROBE_TIMEOUT_S)
        parse_wav(trial.read_bytes())
    except (EngineError, AudioError, OSError) as e:
        _log.warning("voice: %s test synthesis failed: %s", kind, str(e)[:200])
        return None, [f"{kind} is present but failed a test synthesis (check its voice data)"]
    finally:
        trial.unlink(missing_ok=True)
    return kw, []

def linux_probe():
    """(LinuxLocalAdapter or None, report). Runs bounded subprocesses and caches nothing (local_engine() caches). The report goes out to signed-in
    members through capabilities(), so it names the missing piece and its setting, never a path or an engine's error text (those go to the log)."""
    stt_cmd, stt_missing = _probe_stt()
    tts_kw, tts_missing = _probe_tts()
    report = {"platform": "linux", "available": not stt_missing and not tts_missing,
              "stt": {"ok": not stt_missing, "missing": stt_missing}, "tts": {"ok": not tts_missing, "kind": (tts_kw or {}).get("tts_kind"), "missing": tts_missing},
              "evidence": "stand-in engines only: not yet run on a real Linux host with a real microphone"}
    if not report["available"]: return None, report
    return LinuxLocalAdapter(stt_cmd, stt_lang=os.environ.get("OPERATOR_VOICE_STT_LANG") or None, **tts_kw), report

_PROBE = {"done": False, "engine": None}
_PROBE_LOCK = threading.Lock()

def _linux_local_engine():
    """Linux only (a mac still has no adapter). OPERATOR_VOICE_LINUX=0 turns detection off. One probe per process, so restart after installing engines."""
    if not sys.platform.startswith("linux") or os.environ.get("OPERATOR_VOICE_LINUX", "1") == "0": return None
    with _PROBE_LOCK:
        if _PROBE["done"]: return _PROBE["engine"]
        try:
            eng, report = linux_probe()
        except Exception as e:
            _log.warning("voice: Linux engine probe failed: %s", type(e).__name__)
            eng, report = None, {"platform": "linux", "available": False, "stt": {"ok": False, "missing": ["the probe itself failed"]},
                                 "tts": {"ok": False, "kind": None, "missing": ["the probe itself failed"]}}
        _PROBE.update(done=True, engine=eng, report=report)
        return eng

def linux_engine_report():
    """Why the Linux engine is or is not available; None on any other platform (the Windows path reports nothing new)."""
    if not sys.platform.startswith("linux"): return None
    if os.environ.get("OPERATOR_VOICE_LINUX", "1") == "0":
        off = ["turned off by OPERATOR_VOICE_LINUX=0"]
        return {"platform": "linux", "available": False, "disabled": True, "stt": {"ok": False, "missing": off}, "tts": {"ok": False, "kind": None, "missing": off}}
    _linux_local_engine()
    return _PROBE.get("report")

def local_engine():
    """The detected local engine, or None: SapiAdapter on Windows with System.Speech voices AND a recogniser (OPERATOR_VOICE_SAPI=0 turns that off),
    LinuxLocalAdapter on Linux when both of its halves really run (OPERATOR_VOICE_LINUX=0 turns that off). One probe per process."""
    if sys.platform != "win32": return _linux_local_engine()
    if os.environ.get("OPERATOR_VOICE_SAPI", "1") == "0": return None
    with _PROBE_LOCK:
        if _PROBE["done"]: return _PROBE["engine"]
        eng = None
        try:
            if _ps_exe():
                out = _engine_dir() / f"probe_{uuid.uuid4().hex[:8]}.json"
                try:
                    _run_ps("probe", "", out, "", None, 30, _engine_dir())
                    j = json.loads(out.read_text(encoding="utf-8-sig"))
                finally:
                    if out.exists(): out.unlink()
                voices = j.get("voices") or []
                voices = [voices] if isinstance(voices, str) else list(voices)
                a = SapiAdapter(voices, int(j.get("recognizers") or 0))
                if a.voices() and a.recognizers > 0: eng = a
        except Exception:
            eng = None
        _PROBE.update(done=True, engine=eng)
        return eng

_OVERRIDE = {"adapter": None}
def use_adapter(adapter):
    """Install an engine for this process (tests install the FixtureAdapter; None restores detection). Not reachable over HTTP."""
    _OVERRIDE["adapter"] = adapter

def engine():
    return _OVERRIDE["adapter"] if _OVERRIDE["adapter"] is not None else local_engine()

# ================================================================== voices: stock only, never a named third person
def choose_voice(user, voice, eng):
    from . import voice_clone as VC
    v = (voice or "").strip()
    stock = eng.voices()
    if not stock: raise AudioError("This speech engine has no stock voice installed.")
    if not v: return stock[0]
    if v.lower().startswith("clone:"):
        try: cid = int(v.split(":", 1)[1])
        except ValueError: raise AudioError("Unknown voice.")
        VC.init()
        row = _db().q("SELECT * FROM voice_consents WHERE id=?", (cid,), one=True)
        if not row or row.get("username") != user["username"]: raise PermissionError("No voice consent of yours with that id.")
        if row.get("revoked"): raise PermissionError("That voice consent was revoked.")
        VC.consenting_person(user, row.get("person") or user["username"])   # the consenting person must still be the member themself
        from . import voice as V
        raise V.CapabilityError("Your consented voice can only be voiced through the provider path, which this local engine cannot do: "
                                "choose one of the stock voices.")
    v = v.split(":", 1)[1] if v.lower().startswith("stock:") else v
    if VC.NAMED.search(v): raise PermissionError("That names a real person. Only the engine's stock voices are used.")
    if v not in stock: raise AudioError("Only this engine's stock voices can be used: " + ", ".join(stock))
    return v

# ================================================================== session storage (member-scoped)
def _slug(s):
    s = str(s or "")
    return (re.sub(r"[^A-Za-z0-9_.-]+", "_", s)[:40] or "x") + "-" + hashlib.sha1(s.encode()).hexdigest()[:8]

def _tenant():
    from . import voice as V
    return V._tenant_id()

def _root(): return Path(config.DATA_DIR) / "voice_audio"

def session_dir(tenant, username, sid):
    return _root() / _slug(tenant) / _slug(username) / sid

def _mkdir(p):
    p.mkdir(parents=True, exist_ok=True)
    try: os.chmod(p, 0o700)
    except Exception: pass
    return p

SID_RX = re.compile(r"[0-9a-f]{32}")

def _session(sid, user):
    """The session row, only for its own member in the current tenant. Anyone else (another member, the owner, another tenant): KeyError."""
    if not isinstance(sid, str) or not SID_RX.fullmatch(sid): raise KeyError("session not found")
    init()
    r = _db().q("SELECT * FROM voice_audio_sessions WHERE id=?", (sid,), one=True)
    if not r or r["tenant"] != _tenant() or r["username"] != user["username"]: raise KeyError("session not found")
    return r

def _dir_of(r): return session_dir(r["tenant"], r["username"], r["id"])

def _touch(sid, **kw):
    kw["updated"] = time.time()
    cols = ", ".join(f"{k}=?" for k in kw)
    _db().x(f"UPDATE voice_audio_sessions SET {cols} WHERE id=?", (*kw.values(), sid))

def _set_session_state(sid, tid, state, **kw):
    """Move the session only while `tid` is still its current turn and it is not canceled/ended (a late worker never revives it)."""
    sets = ", ".join(["state=?", "updated=?"] + [f"{k}=?" for k in kw])
    _db().x(f"UPDATE voice_audio_sessions SET {sets} WHERE id=? AND current_turn=? AND state NOT IN ('canceled','ended')",
            (state, time.time(), *kw.values(), sid, tid))

def _set_turn(tid, state=None, **kw):
    """Update a turn unless it already reached a final state (interrupted / canceled / failed / spoken). Returns True if it changed."""
    if state: kw["state"] = state
    kw["updated"] = time.time()
    sets = ", ".join(f"{k}=?" for k in kw)
    return _db().xn(f"UPDATE voice_audio_turns SET {sets} WHERE id=? AND state NOT IN ('spoken','interrupted','canceled','failed')", (*kw.values(), tid)) == 1

def _settings(k, d):
    try:
        from . import settings
        return settings.get(k, d)
    except Exception:
        return d

def _retention_s(): return float(_settings("voice_audio_retention_hours", 24) or 24) * 3600

def _wipe_audio(r):
    d = _dir_of(r)
    if d.exists(): shutil.rmtree(d, ignore_errors=True)
    _db().x("UPDATE voice_audio_turns SET reply_file=NULL WHERE session_id=?", (r["id"],))

# ================================================================== in-flight work (one worker per session at a time)
_LIVE, _LIVE_LOCK = {}, threading.Lock()          # sid -> {"tid", "cancel": Event, "thread"}

def _live(sid):
    with _LIVE_LOCK: return _LIVE.get(sid)

def _stop_inflight(sid, join_s=10.0):
    """Cancel the in-flight worker of this session (kills a running engine subprocess) and wait for it to stop."""
    w = _live(sid)
    if not w: return None
    w["cancel"].set()
    th = w.get("thread")
    if th is not None and th is not threading.current_thread(): th.join(join_s)
    return w["tid"]

def _spawn(sid, tid, fn):
    cancel = threading.Event()
    ctx = contextvars.copy_context()            # keeps the tenant / database binding of the request in the worker
    th = threading.Thread(target=lambda: ctx.run(fn, cancel), daemon=True, name=f"voice-audio-{sid[:6]}")
    with _LIVE_LOCK: _LIVE[sid] = {"tid": tid, "cancel": cancel, "thread": th}
    th.start()
    return th

def _done(sid, tid):
    with _LIVE_LOCK:
        if _LIVE.get(sid, {}).get("tid") == tid: _LIVE.pop(sid, None)

# ================================================================== public API
def create_session(user, consent_id, mode="coach", voice=None, reserve_s=None):
    """A push-to-talk audio session = a voice.py call on transport 'local_audio' (consent, account state, quota reservation and the AI
    disclosure greeting all come from voice.start_call) + a member-scoped audio dir. The greeting is synthesised as turn 0."""
    from . import voice as V
    init(); V.init_calls(); purge_expired()
    # The request itself is checked first (mode, then this member's consent record), so a malformed or unauthorised request
    # answers 400/403 rather than the 503 that means "this server has no speech engine" (test_robustness: no 5xx on bad bodies).
    from . import voice_agent
    if mode not in voice_agent.MODES: raise ValueError("mode must be coach or setter")
    V._consent_row(user, consent_id)
    eng = engine()
    if eng is None: raise V.CapabilityError("No local speech engine on this server: type instead.")
    v = choose_voice(user, voice, eng)
    call = V.start_call(user, consent_id, mode=mode, transport="local_audio", reserve_s=reserve_s)
    sid, tid, now = uuid.uuid4().hex, uuid.uuid4().hex, time.time()
    _mkdir(session_dir(_tenant(), user["username"], sid))
    db = _db()
    db.x("INSERT INTO voice_audio_sessions(id,tenant,username,call_id,mode,engine,voice,state,current_turn,n_turns,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
         (sid, _tenant(), user["username"], call["call_id"], mode, eng.name, v, "speaking", tid, 1, now, now))
    db.x("INSERT INTO voice_audio_turns(id,session_id,n,kind,state,answer,speak,label,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (tid, sid, 0, "greeting", "speaking", call["greeting"], call["speak"], "greeting (AI disclosure)", now, now))
    db.audit(user["username"], "voice_audio_session_started", f"voice_audio:{sid}", json.dumps({"call_id": call["call_id"], "engine": eng.name, "voice": v}))
    _spawn(sid, tid, lambda cancel: _work(sid, tid, dict(user), eng, None, 0.0, cancel))
    return status(sid, user)

def upload_segment(sid, user, data: bytes, final=True, seq=None):
    """One WAV segment of the caller's utterance. A first segment while a reply is in flight or playing is a barge-in: that turn is
    interrupted at once. The final segment starts recognition -> agent turn -> synthesis in a worker."""
    from . import member_call, voice as V
    r = _session(sid, user)
    if r["state"] in TERMINAL: raise AudioError("This session has ended.")
    member_call.check_capture(sid)   # muted, paused for a sensitive step or reconnecting: nothing is kept
    if data is not None and len(data) > MAX_SEGMENT_BYTES: raise TooLarge(f"Each audio segment must be under {MAX_SEGMENT_BYTES // 1000} KB (about 30 seconds).")
    pcm, secs = parse_wav(data)
    pend_n, pend_s = int(r["pending_n"] or 0), float(r["pending_s"] or 0)
    if seq is not None and int(seq) != pend_n: raise AudioError(f"Segment {seq} is out of order: expected segment {pend_n}.")
    if pend_n >= MAX_SEGMENTS: raise TooLarge("Too many segments for one turn.")
    d = _mkdir(_dir_of(r)); pend = d / "pending.pcm"
    if pend_n == 0:
        if r["current_turn"] and _turn_state(r["current_turn"]) in _IN_FLIGHT: interrupt(sid, user, reason="barge-in")
        if pend.exists(): pend.unlink()
    if pend_s + secs > MAX_UTTERANCE_S:
        if pend.exists(): pend.unlink()
        _touch(sid, pending_s=0, pending_n=0)
        raise TooLarge(f"That turn is longer than {int(MAX_UTTERANCE_S)} seconds: keep each turn shorter.")
    with open(pend, "ab") as f: f.write(pcm)
    pend_s += secs; pend_n += 1
    if not final:
        _touch(sid, pending_s=pend_s, pending_n=pend_n, state="listening")
        return {"session_id": sid, "state": "listening", "pending_s": round(pend_s, 2), "segments": pend_n}
    _touch(sid, pending_s=0, pending_n=0)
    if pend_s < MIN_UTTERANCE_S:
        pend.unlink(); raise AudioError("I didn't catch anything: hold the button while you speak.")
    call = _db().q("SELECT reserved_s, used_s, status FROM voice_calls WHERE id=?", (r["call_id"],), one=True)
    if not call or call["status"] != "live":
        pend.unlink(); _end_local(r, "ended", "call is no longer live"); raise AudioError("This session has ended.")
    left = max(0.0, (call["reserved_s"] or 0) - (call["used_s"] or 0)) + V.quota(user)["left_s"]
    if pend_s > left:
        pend.unlink(); raise V.QuotaError("Not enough voice minutes left this month for that turn.")
    tid = uuid.uuid4().hex; wav = d / f"in_{tid}.wav"
    wav.write_bytes(make_wav(pend.read_bytes())); pend.unlink()
    now = time.time(); db = _db()
    db.x("INSERT INTO voice_audio_turns(id,session_id,n,kind,state,audio_s,created,updated) VALUES(?,?,?,?,?,?,?,?)",
         (tid, sid, int(r["n_turns"] or 0), "caller", "recognising", pend_s, now, now))
    _touch(sid, state="recognising", current_turn=tid, n_turns=int(r["n_turns"] or 0) + 1, error=None)
    eng = engine()
    if eng is None or eng.name != r["engine"]:
        _set_turn(tid, "failed", error="the speech engine for this session is no longer available")
        _set_session_state(sid, tid, "failed", error="The speech engine for this session is no longer available.")
        if wav.exists(): wav.unlink()
        raise V.CapabilityError("The speech engine for this session is no longer available.")
    _spawn(sid, tid, lambda cancel: _work(sid, tid, dict(user), eng, wav, pend_s, cancel))
    return {"session_id": sid, "turn_id": tid, "state": "recognising", "audio_s": round(pend_s, 2)}

def discard_pending(sid, user):
    """Drop a half-uploaded utterance (mute or capture pause), so words from before it can't join words after it."""
    r = _session(sid, user)
    pend = _dir_of(r) / "pending.pcm"
    if pend.exists(): pend.unlink()
    _touch(sid, pending_s=0, pending_n=0)

def _turn_state(tid):
    t = _db().q("SELECT state FROM voice_audio_turns WHERE id=?", (tid,), one=True)
    return t["state"] if t else None

def _work(sid, tid, user, eng, wav, audio_s, cancel):
    from . import voice as V
    from .runtime import scrub
    db = _db()
    r = db.q("SELECT * FROM voice_audio_sessions WHERE id=?", (sid,), one=True)
    out_path = _dir_of(r) / f"reply_{tid}.wav"
    timing, t0 = {}, time.monotonic()
    def lap(k):
        nonlocal t0
        now = time.monotonic(); timing[k] = int((now - t0) * 1000); t0 = now
    try:
        if wav is not None:                                                  # ---- caller turn: recognise
            try:
                with _engine_slot(cancel):
                    lap("stt_wait_ms")
                    heard = eng.recognise(str(wav), cancel, timeout=20 + 3 * audio_s)
                    lap("stt_ms")
            finally:
                if _settings("voice_audio_keep_caller_audio", False) is not True and Path(wav).exists(): Path(wav).unlink()
            heard = scrub(V.scrub_secrets(re.sub(r"\s+", " ", heard or "").strip()))[:2000]
            _set_turn(tid, heard=heard)
            if cancel.is_set(): raise Canceled()
            if not heard: raise AudioError("I didn't catch anything: try again a little closer to the mic, or type it.")
            if not _set_turn(tid, "thinking"): raise Canceled()
            _set_session_state(sid, tid, "thinking")
            out = V.audio_turn(r["call_id"], user, heard, audio_s, abort=cancel.is_set)   # same brain + spoken-text policy as typed turns
            lap("model_ms")
            speak = out["speak"]
            _set_turn(tid, answer=out["answer"], speak=speak, label=out.get("label", ""), citations=json.dumps(out.get("citations", [])[:4], default=str))
        else:                                                                # ---- greeting
            speak = db.q("SELECT speak FROM voice_audio_turns WHERE id=?", (tid,), one=True)["speak"]
        if cancel.is_set(): raise Canceled()
        if len(speak) > MAX_SPEAK_CHARS: raise AudioError("That reply is too long to read out: it is shown as text instead.")
        if V.has_pointers(speak): raise AudioError("spoken text still carried a source pointer")
        if not _set_turn(tid, "speaking"): raise Canceled()
        _set_session_state(sid, tid, "speaking")
        with _engine_slot(cancel):
            lap("tts_wait_ms")
            eng.synthesise(speak, str(out_path), r["voice"], cancel, timeout=20 + len(speak) / 6)
            lap("tts_ms")
        if cancel.is_set(): raise Canceled()
        _pcm, reply_s = parse_wav(out_path.read_bytes())                     # the engine's output is checked like any upload
        timing["total_ms"] = sum(v for k, v in timing.items())
        if not _set_turn(tid, "ready", reply_file=out_path.name, reply_s=reply_s, timing=json.dumps(timing)): raise Canceled()
        _set_session_state(sid, tid, "speaking")
    except (Canceled, V.Interrupted):
        if out_path.exists(): out_path.unlink()
        _set_turn(tid, "interrupted", error="interrupted")
    except (V.QuotaError, V.ConsentError) as e:
        if out_path.exists(): out_path.unlink()
        _set_turn(tid, "failed", error=str(e)[:200])
        rr = db.q("SELECT * FROM voice_audio_sessions WHERE id=?", (sid,), one=True)
        _end_local(rr, "ended", "quota exhausted" if isinstance(e, V.QuotaError) else "consent revoked")
    except Exception as e:
        if out_path.exists(): out_path.unlink()
        msg = str(e) if isinstance(e, (AudioError, EngineError, V.VoiceError, ValueError)) else "The speech engine hit a snag: try again, or type it."
        msg = V.scrub_secrets(msg)[:200]
        # Session first: a status read between the two writes used to see the turn already failed while the session was still recognising.
        _set_session_state(sid, tid, "failed", error=msg)
        _set_turn(tid, "failed", error=msg)
    finally:
        _done(sid, tid)

def interrupt(sid, user, reason="interrupt"):
    """Barge-in / stop: cancels the in-flight recognition, agent turn or synthesis (a running engine process is killed) and drops a
    reply that is ready but not yet played. The session waits for the next utterance."""
    r = _session(sid, user)
    if r["state"] in TERMINAL: return status(sid, user)
    _stop_inflight(sid)
    tid = r["current_turn"]
    changed = False
    if tid and _turn_state(tid) in _IN_FLIGHT:
        changed = _set_turn(tid, "interrupted", error=reason)
    if tid:
        t = _db().q("SELECT reply_file, state FROM voice_audio_turns WHERE id=?", (tid,), one=True)
        if t and t["state"] == "interrupted":
            f = _dir_of(r) / f"reply_{tid}.wav"
            if f.exists(): f.unlink()
            _db().x("UPDATE voice_audio_turns SET reply_file=NULL WHERE id=?", (tid,))
    if changed or r["state"] in _IN_FLIGHT + ("speaking",):
        _db().x("UPDATE voice_audio_sessions SET state='interrupted', updated=? WHERE id=? AND state NOT IN ('canceled','ended')", (time.time(), sid))
        _db().audit(user["username"], "voice_audio_interrupted", f"voice_audio:{sid}", reason)
    return status(sid, user)

def played(sid, user, tid):
    """The browser finished playing the reply: the turn is 'spoken' and the session listens again."""
    _session(sid, user)
    t = _db().q("SELECT state FROM voice_audio_turns WHERE id=? AND session_id=?", (tid, sid), one=True)
    if not t: raise KeyError("turn not found")
    if t["state"] == "ready":
        _set_turn(tid, "spoken")
        _db().x("UPDATE voice_audio_sessions SET state='listening', updated=? WHERE id=? AND current_turn=? AND state='speaking'", (time.time(), sid, tid))
    return status(sid, user)

def _end_local(r, state, reason):
    from . import voice as V
    if not r: return
    _stop_inflight(r["id"])
    _db().x("UPDATE voice_audio_turns SET state='canceled', updated=? WHERE session_id=? AND state IN ('recognising','thinking','speaking','ready')", (time.time(), r["id"]))
    _db().x("UPDATE voice_audio_sessions SET state=?, ended_reason=?, updated=?, pending_s=0, pending_n=0 WHERE id=? AND state NOT IN ('canceled','ended')",
            (state, reason, time.time(), r["id"]))
    try: V._close(r["call_id"], reason)       # gives the unused quota slice back; no-op when voice already closed it
    except Exception: pass
    _wipe_audio(r)

def cancel(sid, user):
    """Cancel: stop everything in flight, close the call, delete all of this session's audio. Terminal."""
    r = _session(sid, user)
    _end_local(r, "canceled", "canceled by caller")
    _db().audit(user["username"], "voice_audio_canceled", f"voice_audio:{sid}", "")
    return status(sid, user)

def end(sid, user):
    """Hang up normally: same clean-up as cancel, state 'ended'."""
    r = _session(sid, user)
    _end_local(r, "ended", "ended by caller")
    _db().audit(user["username"], "voice_audio_ended", f"voice_audio:{sid}", "")
    return status(sid, user)

def delete_audio(sid, user):
    """Delete every stored audio file of this session now (the transcript text stays, scrubbed)."""
    r = _session(sid, user)
    _stop_inflight(sid)
    _db().x("UPDATE voice_audio_turns SET state='canceled', updated=? WHERE session_id=? AND state IN ('recognising','thinking','speaking','ready')", (time.time(), sid))
    _wipe_audio(r)
    if r["state"] not in TERMINAL: _db().x("UPDATE voice_audio_sessions SET state='listening', updated=? WHERE id=?", (time.time(), sid))
    _db().audit(user["username"], "voice_audio_deleted", f"voice_audio:{sid}", "")
    return status(sid, user)

def purge_expired(now=None):
    """Retention: sessions of this workspace untouched for voice_audio_retention_hours lose their audio and are ended."""
    init()
    cutoff = (now or time.time()) - _retention_s()
    n = 0
    for r in _db().q("SELECT * FROM voice_audio_sessions WHERE updated < ? AND tenant=?", (cutoff, _tenant())):
        if r["state"] not in TERMINAL: _end_local(r, "ended", "retention expired")
        elif _dir_of(r).exists(): _wipe_audio(r)
        else: continue
        n += 1
    return n

def reply_audio(sid, user, tid):
    """Path of the reply WAV for a turn of this member's session; Gone when it was interrupted, canceled, deleted or expired."""
    r = _session(sid, user)
    t = _db().q("SELECT * FROM voice_audio_turns WHERE id=? AND session_id=?", (tid, sid), one=True)
    if not t: raise KeyError("turn not found")
    if t["state"] not in ("ready", "spoken") or not t["reply_file"]: raise Gone(f"No reply audio for that turn ({t['state']}).")
    f = _dir_of(r) / t["reply_file"]
    if not f.exists(): raise Gone("That reply audio was deleted.")
    return f

def _turn_view(t):
    out = {k: t[k] for k in ("id", "n", "kind", "state", "heard", "speak", "label", "error") if k in t}
    out["answer"] = t.get("answer")
    out["audio_s"] = round(t.get("audio_s") or 0, 2); out["reply_s"] = round(t.get("reply_s") or 0, 2)
    try: out["citations"] = json.loads(t.get("citations") or "[]")
    except Exception: out["citations"] = []
    out["has_audio"] = t["state"] in ("ready", "spoken") and bool(t.get("reply_file"))
    return out

def status(sid, user):
    from . import voice as V
    r = _session(sid, user)
    turns = _db().q("SELECT * FROM voice_audio_turns WHERE session_id=? ORDER BY n", (sid,))
    live = _live(sid)
    for t in turns:                       # a worker lost to a restart never leaves a turn 'thinking' forever
        if t["state"] in ("recognising", "thinking", "speaking") and not (live and live["tid"] == t["id"]):
            if _set_turn(t["id"], "failed", error="interrupted by a server restart"):
                t["state"], t["error"] = "failed", "interrupted by a server restart"
                _set_session_state(sid, t["id"], "failed", error="The last turn was lost to a server restart: say it again.")
    r = _session(sid, user)
    # Turns are read again AFTER the session row. A worker writes its turn first and the session second, so turns read after the session
    # are never older than it. Reading them before (as this did) could pair an 'ended' session with a turn still shown as 'thinking'.
    turns = _db().q("SELECT * FROM voice_audio_turns WHERE session_id=? ORDER BY n", (sid,))
    eng = engine()
    return {"session_id": sid, "call_id": r["call_id"], "mode": r["mode"], "state": r["state"], "error": r["error"], "ended_reason": r["ended_reason"],
            "engine": r["engine"], "engine_label": (eng.label if eng and eng.name == r["engine"] else r["engine"]),
            "controlled_fixture": r["engine"] == FixtureAdapter.name, "voice": r["voice"], "current_turn": r["current_turn"],
            "turns": [_turn_view(t) for t in turns], "quota": V.quota(user)}

def capabilities():
    """What audio this server can do, in the same honest vocabulary as voice.capabilities()."""
    from . import voice as V
    c = V.capabilities()
    eng = engine()
    text = {k: c["text"][k] for k in ("audio_controlled_test", "audio_local_engine", "audio_real_device", "grok_voice_embedding", "realtime_call")}
    linux = linux_engine_report()
    if linux and not linux["available"]:
        gaps = list(dict.fromkeys(linux["stt"]["missing"] + linux["tts"]["missing"]))
        text["audio_local_engine"] = "No local speech engine on this server: " + "; ".join(gaps) + ". Type instead."
    return {"audio_controlled_test": c["audio_controlled_test"], "audio_local_engine": c["audio_local_engine"], "audio_real_device": c["audio_real_device"],
            "grok_voice_embedding": c["grok_voice_embedding"], "realtime_call": c["realtime_call"], "text": text, "linux_engine_probe": linux,
            "engine_in_use": ({"name": eng.name, "label": eng.label, "controlled": bool(getattr(eng, "controlled", False)), "voices": eng.voices()} if eng else None),
            "limits": {"format": "WAV, 16 kHz, mono, 16-bit PCM", "max_segment_bytes": MAX_SEGMENT_BYTES, "max_turn_s": MAX_UTTERANCE_S,
                       "min_turn_s": MIN_UTTERANCE_S, "retention_hours": _retention_s() / 3600,
                       "caller_audio": "deleted right after recognition" if _settings("voice_audio_keep_caller_audio", False) is not True else "kept until the session ends or expires"},
            "consent_statement": V.CALL_CONSENT}
