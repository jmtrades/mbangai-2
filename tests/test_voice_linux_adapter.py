"""voice_audio.LinuxLocalAdapter against STAND-INS.

EVIDENCE LEVEL: the worker and the TTS binary here are small Python scripts written to a temp dir, so this runs on Windows and needs no engine. It
proves the adapter's plumbing (probe logic, argv, stdin text, WAV conversion, limits, kills, temp-file clean-up). It does NOT prove that real
faster-whisper, piper or espeak-ng work, that they hear or say anything correctly, or that a POSIX process-group kill reaches an ffmpeg grandchild.
That needs a real Linux host with a real microphone."""
import json, re, sys, threading, time, uuid
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from operator_ai import auth, db, settings, voice as V, voice_audio as VA, voice_clone as VC

Q_IDENTITY = "Are you a real person?"
# The stand-ins are stdlib-only. On Windows a venv python.exe is a launcher that spawns the real interpreter, so killing it would leave the real one running.
PY = getattr(sys, "_base_executable", None) or sys.executable

FAKE_STT = r'''
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).parent
with open(HERE / "stt_started", "a") as f: f.write("x")
(HERE / "stt_env.json").write_text(json.dumps(sorted(os.environ)))
if (HERE / "stt_refuse_start").exists(): sys.exit(3)
print("some library chatter on stdout", flush=True)
print(json.dumps({"ready": True, "model": "stand-in"}), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    with open(HERE / "stt_requests.log", "a") as f: f.write(line)
    if (HERE / "stt_grandchild").exists():      # like stt_worker.py running ffmpeg
        import subprocess
        code = "import itertools, time; [(open(%r, 'a').write('x'), time.sleep(0.02)) for _ in itertools.count()]" % str(HERE / "grandchild_beat")
        subprocess.run([sys.executable, "-c", code])
    while (HERE / "stt_hold").exists():
        with open(HERE / f"stt_beat_{os.getpid()}", "a") as f: f.write("x")
        time.sleep(0.02)
    if (HERE / "stt_error").exists():
        print(json.dumps({"error": "CalledProcessError: " + req["path"]}), flush=True); continue
    assert Path(req["path"]).read_bytes()[:4] == b"RIFF"
    print(json.dumps({"text": (HERE / "transcript.txt").read_text(encoding="utf-8"), "lang": "en", "lang_prob": 1.0, "duration": 1.0, "ms": 1}), flush=True)
'''

FAKE_TTS = r'''
import json, os, struct, sys, time
from pathlib import Path
HERE = Path(__file__).parent
with open(HERE / "tts_started", "a") as f: f.write("x")
args = sys.argv[1:]
(HERE / "tts_argv.json").write_text(json.dumps(args))
out = args[args.index("--output_file") + 1] if "--output_file" in args else args[args.index("-w") + 1]
said = sys.stdin.buffer.read()
(HERE / "tts_stdin.bin").write_bytes(said)
if (HERE / "tts_fail").exists():
    sys.stderr.write("stand-in voice data missing\n"); sys.exit(1)
while (HERE / "tts_hold").exists():
    with open(HERE / f"tts_beat_{os.getpid()}", "a") as f: f.write("x")
    time.sleep(0.02)
if (HERE / "tts_flood").exists():
    with open(out, "wb") as f:
        while True:
            f.write(b"\0" * 65536); f.flush()
            with open(HERE / f"tts_beat_{os.getpid()}", "a") as b: b.write("x")
            time.sleep(0.01)
if (HERE / "tts_garbage").exists():
    Path(out).write_bytes(b"not audio at all, sorry" * 10); sys.exit(0)
if (HERE / "tts_silent").exists(): sys.exit(0)
rate = int((HERE / "tts_rate").read_text()) if (HERE / "tts_rate").exists() else 22050
pcm = struct.pack("<h", 1000) * (rate // 2)
Path(out).write_bytes(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
                      + b"data" + struct.pack("<I", len(pcm)) + pcm)
'''

def _stand_ins(root):
    d = root / "standin"; d.mkdir()
    (d / "fake_stt.py").write_text(FAKE_STT, encoding="utf-8"); (d / "fake_tts.py").write_text(FAKE_TTS, encoding="utf-8")
    (d / "transcript.txt").write_text(Q_IDENTITY, encoding="utf-8")
    return d

@pytest.fixture()
def si(tmp_path):
    """A LinuxLocalAdapter wired straight to the stand-ins (no probe), one for each TTS kind's flags, and a private session-like dir."""
    d = _stand_ins(tmp_path)
    wd = tmp_path / "session"; wd.mkdir()
    stt, tts = [PY, str(d / "fake_stt.py")], [PY, str(d / "fake_tts.py")]
    return NS(d=d, wd=wd, adapter=VA.LinuxLocalAdapter(stt, tts, "espeak-ng", "en"),
              piper=VA.LinuxLocalAdapter(stt, tts, "piper", "stand-in-voice", piper_model=str(d / "stand-in-voice.onnx")))

def _input_wav(wd, seconds=1.0):
    p = wd / f"in_{uuid.uuid4().hex[:6]}.wav"
    p.write_bytes(VA.tone_wav("DEMO-input", seconds))
    return p

def _scratch_left(wd): return [f.name for f in wd.iterdir() if f.name.startswith(".")]

def _wait_file(pattern, d, t=20):
    end = time.time() + t
    while time.time() < end:
        hit = sorted(d.glob(pattern))
        if hit and hit[0].stat().st_size > 0: return hit[0]
        time.sleep(0.02)
    raise AssertionError(f"the stand-in never wrote {pattern}")

def _assert_stopped(beat):
    """The stand-in appends to its heartbeat file while it runs, so a file that stops growing means the process is gone (OS-independent)."""
    n = beat.stat().st_size
    time.sleep(0.4)
    assert beat.stat().st_size == n, f"{beat.name} is still growing: the child survived"

# ================================================================ probe through local_engine(), as a Linux host would
@pytest.fixture()
def linux(tmp_path, monkeypatch):
    """Pretend to be Linux with every piece present: stand-in worker, importable stand-in module, ffmpeg stub, stand-in TTS. Tests take pieces away."""
    d = _stand_ins(tmp_path)
    binp = tmp_path / "bin"; binp.mkdir()
    for n in ("ffmpeg", "ffmpeg.cmd"):
        (binp / n).write_text("stand-in", encoding="utf-8")
        (binp / n).chmod(0o755)   # 15 Nov fix lane: shutil.which() needs the execute bit on POSIX (the stub was Windows-only)
    mods = tmp_path / "mods"; mods.mkdir()
    (mods / "stand_in_stt_module.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(VA.sys, "platform", "linux")
    monkeypatch.setattr(VA, "_PROBE", {"done": False, "engine": None})
    monkeypatch.setattr(VA, "STT_MODULE", "stand_in_stt_module")
    monkeypatch.setenv("PATH", str(binp))
    monkeypatch.setenv("PYTHONPATH", str(mods))
    monkeypatch.setenv("OPERATOR_VOICE_STT_PY", PY)
    monkeypatch.setenv("OPERATOR_VOICE_STT_WORKER", str(d / "fake_stt.py"))
    monkeypatch.setenv("OPERATOR_VOICE_TTS_CMD", json.dumps([PY, str(d / "fake_tts.py")]))
    monkeypatch.setenv("OPERATOR_VOICE_TTS_KIND", "espeak-ng")
    for k in ("OPERATOR_VOICE_LINUX", "OPERATOR_VOICE_TTS_BIN", "OPERATOR_VOICE_TTS_VOICE", "OPERATOR_VOICE_PIPER_MODEL", "OPERATOR_VOICE_STT_LANG", "WHISPER_PY"):
        monkeypatch.delenv(k, raising=False)
    return NS(d=d, mods=mods, binp=binp, tmp=tmp_path, env=monkeypatch)

def _report():
    assert VA.local_engine() is None
    return VA.linux_engine_report()

def test_the_real_default_is_faster_whisper_and_the_shipped_worker():
    assert VA.STT_MODULE == "faster_whisper"
    src = (VA.config.ROOT / "scripts" / "stt_worker.py").read_text(encoding="utf-8")
    assert '"ready": True' in src and 'req["path"]' in src                 # the line protocol the adapter speaks

def test_probe_both_present_offers_the_engine(linux):
    eng = VA.local_engine()
    assert isinstance(eng, VA.LinuxLocalAdapter) and eng.name == "linux_local" and eng.voices() == ["en"] and eng.controlled is False
    r = VA.linux_engine_report()
    assert r["available"] is True and r["stt"]["ok"] and r["tts"]["ok"] and r["tts"]["kind"] == "espeak-ng" and "stand-in" in r["evidence"]
    assert (linux.d / "tts_stdin.bin").read_bytes() == b"Testing.\n"       # the probe really synthesised, and only a fixed word
    assert VA.local_engine() is eng                                        # one probe per process
    assert not _scratch_left(VA._engine_dir())

def test_probe_missing_stt_module_names_it(linux):
    (linux.mods / "stand_in_stt_module.py").unlink()
    r = _report()
    assert r["available"] is False and r["tts"]["ok"] is True and r["stt"]["ok"] is False
    assert "python module stand_in_stt_module is not importable" in r["stt"]["missing"][0]

def test_probe_missing_tts_names_it(linux):
    linux.env.delenv("OPERATOR_VOICE_TTS_CMD"); linux.env.delenv("OPERATOR_VOICE_TTS_KIND")
    r = _report()
    assert r["available"] is False and r["stt"]["ok"] is True and r["tts"]["ok"] is False
    assert "neither piper nor espeak-ng" in r["tts"]["missing"][0]

def test_probe_both_missing_reports_both(linux):
    (linux.mods / "stand_in_stt_module.py").unlink()
    linux.env.delenv("OPERATOR_VOICE_TTS_CMD"); linux.env.delenv("OPERATOR_VOICE_TTS_KIND")
    r = _report()
    assert r["stt"]["missing"] and r["tts"]["missing"]

@pytest.mark.parametrize("break_it, where, expect", [
    (lambda L: [(L.binp / n).unlink() for n in ("ffmpeg", "ffmpeg.cmd")], "stt", "ffmpeg is not on PATH"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_STT_PY", str(L.tmp / "nope" / "python")), "stt", "interpreter was not found"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_STT_WORKER", str(L.tmp / "nope.py")), "stt", "worker script was not found"),
    (lambda L: (L.d / "stt_refuse_start").touch(), "stt", "did not report ready"),
    (lambda L: (L.d / "tts_fail").touch(), "tts", "failed a test synthesis"),
    (lambda L: (L.d / "tts_garbage").touch(), "tts", "failed a test synthesis"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_TTS_CMD", "piper --model; rm -rf /"), "tts", "not a JSON list"),
    (lambda L: (L.env.delenv("OPERATOR_VOICE_TTS_CMD"), L.env.setenv("OPERATOR_VOICE_TTS_BIN", str(L.tmp / "nope"))), "tts", "binary was not found"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_TTS_KIND", "festival"), "tts", "piper or espeak-ng"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_TTS_KIND", "piper"), "tts", "no voice model"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_TTS_VOICE", "--help"), "tts", "not usable"),
    (lambda L: L.env.setenv("OPERATOR_VOICE_TTS_VOICE", "Morgan-Hormozi"), "tts", "names a real person"),
], ids=["ffmpeg", "interpreter", "worker", "worker_not_ready", "tts_exit_1", "tts_bad_wav", "tts_cmd_not_json", "tts_bin", "tts_kind", "piper_model", "voice_flag", "voice_named"])
def test_probe_names_each_missing_piece_and_stays_honest(linux, break_it, where, expect):
    break_it(linux)
    r = _report()
    assert r["available"] is False and expect in " ".join(r[where]["missing"])
    other = "tts" if where == "stt" else "stt"
    assert r[other]["ok"] is True
    assert str(linux.tmp) not in json.dumps(r)                              # members can read this report: no server paths

def test_probe_piper_uses_its_model_and_voice_name(linux):
    model = linux.tmp / "en_US-stock-low.onnx"; model.write_bytes(b"stand-in")
    linux.env.setenv("OPERATOR_VOICE_TTS_KIND", "piper"); linux.env.setenv("OPERATOR_VOICE_PIPER_MODEL", str(model))
    eng = VA.local_engine()
    assert eng.tts_kind == "piper" and eng.voices() == ["en_US-stock-low"]
    argv = json.loads((linux.d / "tts_argv.json").read_text())
    assert argv[:2] == ["--model", str(model)] and argv[2] == "--output_file"

def test_kill_switch(linux, monkeypatch):
    calls = []
    monkeypatch.setattr(VA, "linux_probe", lambda: calls.append(1))
    linux.env.setenv("OPERATOR_VOICE_LINUX", "0")
    assert VA.local_engine() is None and calls == []
    r = VA.linux_engine_report()
    assert r["available"] is False and r["disabled"] is True and "OPERATOR_VOICE_LINUX=0" in r["stt"]["missing"][0]

@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_other_platforms_never_run_the_linux_probe(monkeypatch, platform):
    monkeypatch.setattr(VA, "linux_probe", lambda: pytest.fail("the Linux probe ran on " + platform))
    monkeypatch.setattr(VA.sys, "platform", platform)
    monkeypatch.setenv("OPERATOR_VOICE_SAPI", "0")                          # win32: the existing switch still short-circuits, no PowerShell here
    assert VA.local_engine() is None and VA.linux_engine_report() is None

def test_sapi_switch_does_not_govern_the_linux_engine(linux):
    linux.env.setenv("OPERATOR_VOICE_SAPI", "0")
    assert isinstance(VA.local_engine(), VA.LinuxLocalAdapter)

# ================================================================ round trip and format
def test_round_trip_with_stand_ins_gives_the_transport_format(si):
    (si.d / "transcript.txt").write_text("  hello from the stand-in  ", encoding="utf-8")
    wav = _input_wav(si.wd)
    assert si.adapter.recognise(str(wav), threading.Event(), 30) == "hello from the stand-in"
    req = json.loads((si.d / "stt_requests.log").read_text().splitlines()[0])
    assert Path(req["path"]) == wav.resolve() and req["lang"] is None        # stt_worker.py's request shape; audio goes by file
    assert wav.exists()                                                     # the caller of recognise() owns deleting the upload
    out = si.wd / "reply.wav"
    si.adapter.synthesise("Do not call before ten.", str(out), "en", threading.Event(), 30)
    pcm, secs = VA.parse_wav(out.read_bytes())                              # 22050 Hz from the binary, 16 kHz for the transport
    assert secs == pytest.approx(0.5, abs=0.01) and set(pcm[:200:2]) == {1000 & 0xFF}
    argv = json.loads((si.d / "tts_argv.json").read_text())
    assert argv[0] == "--stdin" and argv[1] == "-w" and argv[3:] == ["-v", "en"]
    assert _scratch_left(si.wd) == []

@pytest.mark.parametrize("rate", [16000, 22050, 48000])
def test_tts_rates_convert_to_16k(si, rate):
    (si.d / "tts_rate").write_text(str(rate))
    out = si.wd / "r.wav"
    si.piper.synthesise("Hello.", str(out), None, None, 30)
    assert VA.parse_wav(out.read_bytes())[1] == pytest.approx(0.5, abs=0.01)
    assert "--output_file" in json.loads((si.d / "tts_argv.json").read_text())

def test_stt_stand_in_setting_language_and_error_reporting(si):
    si.adapter.stt_lang = "en"
    wav = _input_wav(si.wd)
    si.adapter.recognise(str(wav), None, 30)
    assert json.loads((si.d / "stt_requests.log").read_text().splitlines()[0])["lang"] == "en"
    (si.d / "stt_error").touch()
    with pytest.raises(VA.EngineError) as e: si.adapter.recognise(str(wav), None, 30)
    assert str(si.wd) not in str(e.value) and "<session>" in str(e.value)
    assert _scratch_left(si.wd) == []

@pytest.mark.parametrize("flag, match", [("tts_fail", "voice data missing"), ("tts_garbage", "did not produce a WAV"), ("tts_silent", "produced no audio")])
def test_bad_tts_output_fails_and_leaves_nothing(si, flag, match):
    (si.d / flag).touch()
    out = si.wd / "r.wav"
    with pytest.raises(VA.EngineError, match=match): si.adapter.synthesise("Hello.", str(out), "en", None, 30)
    assert not out.exists() and _scratch_left(si.wd) == []

def test_runaway_tts_output_is_killed(si, monkeypatch):
    monkeypatch.setattr(VA, "MAX_TTS_RAW_BYTES", 200_000)
    (si.d / "tts_flood").touch()
    out = si.wd / "r.wav"
    with pytest.raises(VA.EngineError, match="too much output"): si.adapter.synthesise("Hello.", str(out), "en", None, 30)
    _assert_stopped(_wait_file("tts_beat_*", si.d))
    assert not out.exists() and _scratch_left(si.wd) == []

def test_unknown_voice_refused_before_any_child(si):
    with pytest.raises(VA.EngineError, match="stock voices"): si.adapter.synthesise("Hello.", str(si.wd / "r.wav"), "someone-else", None, 30)
    assert not (si.d / "tts_started").exists()

# ================================================================ limits
def test_oversized_and_overlong_audio_refused_before_any_child(si):
    big = si.wd / "big.wav"; big.write_bytes(VA.make_wav(b"\0" * (VA.MAX_RECOGNISE_BYTES + 2)))
    with pytest.raises(VA.TooLarge): si.adapter.recognise(str(big), None, 30)
    long_ = si.wd / "long.wav"; long_.write_bytes(VA.make_wav(b"\0" * (int(VA.MAX_UTTERANCE_S) * VA.SAMPLE_RATE * VA.SAMPLE_WIDTH + 2000)))
    assert long_.stat().st_size <= VA.MAX_RECOGNISE_BYTES                   # within the byte limit, over the duration limit
    with pytest.raises(VA.TooLarge): si.adapter.recognise(str(long_), None, 30)
    junk = si.wd / "junk.wav"; junk.write_bytes(b"ID3" + b"\0" * 100)
    with pytest.raises(VA.FormatError): si.adapter.recognise(str(junk), None, 30)
    assert not (si.d / "stt_started").exists()

def test_overlong_text_refused_not_truncated(si):
    with pytest.raises(VA.AudioError, match="too long"): si.adapter.synthesise("x" * (VA.MAX_SPEAK_CHARS + 1), str(si.wd / "r.wav"), "en", None, 30)
    assert not (si.d / "tts_started").exists()

# ================================================================ text never reaches a shell
def test_shell_metacharacters_reach_the_tts_literally_on_stdin_and_never_on_argv(si, tmp_path):
    canary = tmp_path / "CANARY"
    text = f"""He said "hi"; touch {canary} && echo $(whoami) `id` | cat > {canary} %PATH% 'q' \\ ${{HOME}} <y> & ñ € --help"""
    for ad in (si.adapter, si.piper):
        out = si.wd / "r.wav"
        ad.synthesise(text, str(out), None, None, 30)
        assert (si.d / "tts_stdin.bin").read_bytes().decode("utf-8") == text + "\n"
        argv = " ".join(json.loads((si.d / "tts_argv.json").read_text()))
        assert "whoami" not in argv and "touch" not in argv and "%PATH%" not in argv
        assert not canary.exists()

def test_newlines_collapse_so_no_line_of_the_reply_can_be_dropped(si):
    si.piper.synthesise("Do not call.\nUnless you opt out.\r\n\r\nIt costs 497.", str(si.wd / "r.wav"), None, None, 30)
    assert (si.d / "tts_stdin.bin").read_bytes() == b"Do not call. Unless you opt out. It costs 497.\n"

def test_children_do_not_inherit_server_secrets(si, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-reach-the-engine")
    si.adapter.recognise(str(_input_wav(si.wd)), None, 30)
    env = json.loads((si.d / "stt_env.json").read_text())
    assert "ANTHROPIC_API_KEY" not in env and "HF_HUB_OFFLINE" in env        # and the model may never download itself

# ================================================================ timeouts and cancellation kill the child
def test_stt_timeout_kills_the_child(si):
    (si.d / "stt_hold").touch()
    with pytest.raises(VA.EngineError, match="timed out"): si.adapter.recognise(str(_input_wav(si.wd)), threading.Event(), 2)
    _assert_stopped(_wait_file("stt_beat_*", si.d))
    assert _scratch_left(si.wd) == []

def test_tts_timeout_kills_the_child_and_leaves_no_reply(si):
    (si.d / "tts_hold").touch()
    out = si.wd / "r.wav"
    with pytest.raises(VA.EngineError, match="timed out"): si.adapter.synthesise("Hello.", str(out), "en", threading.Event(), 2)
    _assert_stopped(_wait_file("tts_beat_*", si.d))
    assert not out.exists() and _scratch_left(si.wd) == []

@pytest.mark.skipif(sys.platform == "win32" or not hasattr(__import__("os"), "killpg"), reason="process-group kill is POSIX-only; on Windows the adapter kills the direct child only")
def test_timeout_also_kills_the_workers_own_child(si):
    (si.d / "stt_grandchild").touch()
    with pytest.raises(VA.EngineError, match="timed out"): si.adapter.recognise(str(_input_wav(si.wd)), threading.Event(), 2)
    _assert_stopped(_wait_file("grandchild_beat", si.d))

@pytest.mark.parametrize("which", ["stt", "tts"])
def test_cancel_kills_the_child_before_the_call_returns(si, which):
    (si.d / f"{which}_hold").touch()
    cancel, box = threading.Event(), {}
    def run():
        try:
            if which == "stt": si.adapter.recognise(str(_input_wav(si.wd)), cancel, 60)
            else: si.adapter.synthesise("Hello.", str(si.wd / "r.wav"), "en", cancel, 60)
        except BaseException as e: box["e"] = e
    th = threading.Thread(target=run); th.start()
    beat = _wait_file(f"{which}_beat_*", si.d)
    cancel.set(); th.join(15)
    assert not th.is_alive() and isinstance(box.get("e"), VA.Canceled)
    _assert_stopped(beat)
    assert _scratch_left(si.wd) == []

def test_already_canceled_starts_nothing(si):
    c = threading.Event(); c.set()
    with pytest.raises(VA.Canceled): si.adapter.recognise(str(_input_wav(si.wd)), c, 30)
    assert not (si.d / "stt_started").exists()

# ================================================================ honesty
def test_docstring_and_label_say_stand_ins_and_never_claim_a_call():
    doc = " ".join(VA.LinuxLocalAdapter.__doc__.split())
    assert "only been exercised against stand-ins" in doc and "real Linux host with a real microphone" in doc
    label = VA.LinuxLocalAdapter(["s"], ["t"], "piper", "v").label
    assert "stand-in" in label and "real microphone" in label and not re.search(r"telephone|phone call", label, re.I)
    assert not V._FORBIDDEN_CAP_TEXT.search(label)

# ================================================================ the real session machinery on the stand-ins
@pytest.fixture(scope="module")
def _app():
    from tests.test_parity_v3 import client
    c = client(None)
    yield
    try: c.__exit__(None, None, None)
    except Exception: pass

@pytest.fixture()
def base(_app):
    with db.use(db.DB):
        db.init(); auth.init(); V.init_calls(); VC.init(); VA.init(); settings._init()
        yield

@pytest.fixture()
def eng(si, base):
    VA.use_adapter(si.adapter)
    yield si
    VA.use_adapter(None)

def _user():
    name = f"vl{uuid.uuid4().hex[:8]}"
    auth.create_user(name, "student", name.title())
    return {"username": name, "role": "student", "display": name.title()}

def _turn(st, tid): return next(t for t in st["turns"] if t["id"] == tid)

def _wait(sid, u, pred, t=30):
    end = time.time() + t
    while time.time() < end:
        st = VA.status(sid, u)
        if pred(st): return st
        time.sleep(0.02)
    raise AssertionError(f"timed out; last status {json.dumps(VA.status(sid, u), default=str)[:800]}")

def _session(u):
    s = VA.create_session(u, V.record_call_consent(u, V.CALL_CONSENT)["id"])
    g = s["turns"][0]["id"]
    st = _wait(s["session_id"], u, lambda st: _turn(st, g)["state"] in ("ready", "failed"))
    assert _turn(st, g)["state"] == "ready", _turn(st, g)
    VA.played(s["session_id"], u, g)
    return s["session_id"]

def _dir(u, sid): return VA.session_dir(V._tenant_id(), u["username"], sid)

def test_session_full_loop_on_stand_ins(eng):
    u = _user(); sid = _session(u)
    assert VA.status(sid, u)["engine"] == "linux_local"
    r = VA.upload_segment(sid, u, VA.tone_wav("DEMO-input", 1.2))
    st = _wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] in ("ready", "failed"))
    t = _turn(st, r["turn_id"])
    assert t["state"] == "ready", t
    assert t["heard"] == Q_IDENTITY and V.disclosed(t["speak"]) and not V.has_pointers(t["speak"])
    said = (eng.d / "tts_stdin.bin").read_bytes().decode("utf-8")
    assert said == re.sub(r"\s+", " ", t["speak"]).strip() + "\n"           # exactly the policy-checked text, one line
    assert VA.parse_wav(VA.reply_audio(sid, u, r["turn_id"]).read_bytes())[1] > 0.3
    d = _dir(u, sid)
    assert not list(d.glob("in_*.wav")) and _scratch_left(d) == []          # caller audio gone once recognised
    VA.end(sid, u)
    assert not d.exists()

def test_interrupt_during_recognition_kills_the_worker(eng):
    u = _user(); sid = _session(u)
    (eng.d / "stt_hold").touch()
    r = VA.upload_segment(sid, u, VA.tone_wav("DEMO-input", 1.0))
    beat = _wait_file("stt_beat_*", eng.d)
    st = VA.interrupt(sid, u)
    assert st["state"] == "interrupted" and _turn(st, r["turn_id"])["state"] == "interrupted"
    _assert_stopped(beat)
    d = _dir(u, sid)
    assert not list(d.glob("in_*.wav")) and _scratch_left(d) == []
    (eng.d / "stt_hold").unlink()                                           # the session keeps working
    r2 = VA.upload_segment(sid, u, VA.tone_wav("DEMO-next", 1.0))
    assert _turn(_wait(sid, u, lambda st: _turn(st, r2["turn_id"])["state"] == "ready"), r2["turn_id"])["has_audio"]

def test_barge_in_during_synthesis_then_cancel_kill_each_child(eng):
    u = _user(); sid = _session(u)
    (eng.d / "tts_hold").touch()
    r1 = VA.upload_segment(sid, u, VA.tone_wav("DEMO-barge-1", 1.0))
    first = _wait_file("tts_beat_*", eng.d)
    r2 = VA.upload_segment(sid, u, VA.tone_wav("DEMO-barge-2", 1.0))        # caller talks over the reply being synthesised
    st = VA.status(sid, u)
    assert _turn(st, r1["turn_id"])["state"] == "interrupted" and st["current_turn"] == r2["turn_id"]
    _assert_stopped(first)
    end = time.time() + 30
    while time.time() < end and len(list(eng.d.glob("tts_beat_*"))) < 2: time.sleep(0.02)
    second = [b for b in eng.d.glob("tts_beat_*") if b != first]
    assert second, "the barge-in turn never reached synthesis"
    st = VA.cancel(sid, u)
    t2 = _turn(st, r2["turn_id"])
    assert st["state"] == "canceled" and t2["state"] == "interrupted" and not t2["has_audio"]    # the worker stops first, as on every engine
    _assert_stopped(second[0])
    assert not _dir(u, sid).exists()

def test_engine_error_fails_the_turn_and_the_session_recovers(eng):
    u = _user(); sid = _session(u)
    (eng.d / "stt_error").touch()
    r = VA.upload_segment(sid, u, VA.tone_wav("DEMO-err", 1.0))
    st = _wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] == "failed")
    assert st["state"] == "failed" and "recogniser failed" in _turn(st, r["turn_id"])["error"]
    (eng.d / "stt_error").unlink()
    r2 = VA.upload_segment(sid, u, VA.tone_wav("DEMO-ok", 1.0))
    assert _turn(_wait(sid, u, lambda st: _turn(st, r2["turn_id"])["state"] == "ready"), r2["turn_id"])["has_audio"]

# ================================================================ capabilities say which piece is missing
def test_capabilities_name_the_missing_piece_and_refuse_sessions(linux, base):
    linux.env.delenv("OPERATOR_VOICE_TTS_CMD"); linux.env.delenv("OPERATOR_VOICE_TTS_KIND")
    c = VA.capabilities()
    assert c["engine_in_use"] is None and c["audio_local_engine"] == V.CAP_UNSUPPORTED
    assert c["linux_engine_probe"]["tts"]["ok"] is False and c["linux_engine_probe"]["stt"]["ok"] is True
    txt = c["text"]["audio_local_engine"]
    assert "neither piper nor espeak-ng" in txt and "Type instead" in txt and not V._FORBIDDEN_CAP_TEXT.search(txt)
    assert not V.transport_allowed("local_audio")
    u = _user()
    with pytest.raises(V.CapabilityError, match="No local speech engine"): VA.create_session(u, V.record_call_consent(u, V.CALL_CONSENT)["id"])

def test_capabilities_when_available_stay_honest_about_real_device_and_calls(linux, base):
    c = VA.capabilities()
    assert c["audio_local_engine"] == V.CAP_AVAILABLE and c["engine_in_use"]["name"] == "linux_local" and c["engine_in_use"]["controlled"] is False
    assert c["audio_real_device"] == V.CAP_NOT_VERIFIED and c["realtime_call"] == V.CAP_UNSUPPORTED
    assert "stand-in" in c["text"]["audio_local_engine"] and "real microphone" in c["text"]["audio_real_device"]
    for txt in c["text"].values(): assert not V._FORBIDDEN_CAP_TEXT.search(txt)
    assert c["linux_engine_probe"]["available"] is True and "stand-in" in c["linux_engine_probe"]["evidence"]
