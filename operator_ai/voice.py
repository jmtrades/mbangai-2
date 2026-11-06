"""Voice for the chat agent: speech-to-text and text-to-speech through xAI (STT: grok-voice-transcribe; TTS: a stock neutral voice).
Rules: a stock voice only (never cloned / custom voices, never anyone's real voice); a daily character cap on TTS; nothing is stored
except a per-day usage counter. The browser's own speech APIs are the first choice; these endpoints are the fallback and the
better-sounding option."""
import json, os, re, subprocess, tempfile, threading, time
from pathlib import Path
from . import config, llm

BASE = "https://api.x.ai/v1"
STOCK_VOICES = ("eve", "ara", "rex", "sal", "leo")   # xAI stock voices only. /v1/custom-voices is never used.
VOICE = os.environ.get("AGENT_TTS_VOICE", "eve") if os.environ.get("AGENT_TTS_VOICE", "eve") in STOCK_VOICES else "eve"
MAX_AUDIO = 15 * 1024 * 1024
TTS_MAX_CHARS = 1500                                  # per request: spoken replies are summaries, not whole deliverables
TTS_DAILY = int(os.environ.get("AGENT_TTS_DAILY_CHARS", "60000"))
STT_DAILY_S = int(os.environ.get("AGENT_STT_DAILY_SECONDS", "5400"))
_LOCK = threading.Lock()

class VoiceError(Exception): pass

def _usage_path(): return Path(config.DATA_DIR) / "voice_usage.json"
def _usage():
    try: d = json.loads(_usage_path().read_text())
    except Exception: d = {}
    day = time.strftime("%Y-%m-%d")
    return d if d.get("day") == day else {"day": day, "tts_chars": 0, "stt_s": 0.0, "stt_n": 0, "tts_n": 0}
def _bump(**kw):
    with _LOCK:
        d = _usage()
        for k, v in kw.items(): d[k] = d.get(k, 0) + v
        try: _usage_path().write_text(json.dumps(d))
        except Exception: pass
def usage(): return _usage()

def available(): return (not config.DISABLE_LLM) and bool(llm._load_key())

def status():
    u = _usage()
    return {"server": available(), "voice": VOICE, "tts_left": max(0, TTS_DAILY - u.get("tts_chars", 0)), "stt_left_s": max(0, STT_DAILY_S - int(u.get("stt_s", 0)))}

EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/mp4": "m4a",
       "audio/x-m4a": "m4a", "audio/aac": "m4a", "video/webm": "webm", "video/mp4": "mp4", "video/quicktime": "mov"}

def _to_mp3(data, ext):
    """Anything the browser recorded (Safari gives mp4/aac) -> 16k mono mp3, which the STT accepts everywhere."""
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / f"in.{ext}", Path(d) / "out.mp3"; src.write_bytes(data)
        r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", "-t", "900", str(dst)],
                           capture_output=True, timeout=180)
        if r.returncode != 0 or not dst.exists(): raise VoiceError("Couldn't read that recording. Try again, or type it.")
        return dst.read_bytes()

# Domain hint so marketing terms (VSL, CPA, webinar, Meta ads) aren't misheard as everyday words.
STT_PROMPT = ("MBang AI voice note from a UK business owner. Likely words: webinar, VSL, funnel, Meta ads, Facebook, Instagram, "
              "CPA, ROAS, CPM, CTR, booking call, show rate, high ticket, application, opt-in, CRM, ClickFunnels, GoHighLevel.")

def stt(data: bytes, content_type: str = "audio/webm"):
    import httpx
    if not data or len(data) < 200: raise VoiceError("I didn't catch anything. Try again a little closer to the mic.")
    if len(data) > MAX_AUDIO: raise VoiceError("That recording is too long for one message. Keep voice notes under about 10 minutes.")
    if not available(): raise VoiceError("Voice typing isn't connected right now. Type it instead and I'll take it from there.")
    if _usage().get("stt_s", 0) >= STT_DAILY_S: raise VoiceError("Today's voice-typing allowance is used up. Typing still works.")
    ct = (content_type or "").split(";")[0].strip().lower()
    ext = EXT.get(ct, "webm")
    # Always normalise to 16 kHz mono mp3 — browser containers (esp. Safari mp4/aac and Chrome webm) otherwise mis-transcribe.
    try:
        data, ext, ct = _to_mp3(data, ext), "mp3", "audio/mpeg"
    except VoiceError:
        if ext not in ("mp3", "wav", "ogg", "webm"): raise
    def call(blob, e, c):
        return httpx.post(f"{BASE}/stt", headers={"Authorization": f"Bearer {llm._load_key()}"}, timeout=120,
                          data={"model": "grok-voice-transcribe-2.0", "language": "en", "prompt": STT_PROMPT},
                          files={"file": (f"voice.{e}", blob, c)})
    try:
        r = call(data, ext, ct)
        if r.status_code >= 400 and "prompt" in (r.text or "").lower():   # older API without prompt: retry plain
            r = httpx.post(f"{BASE}/stt", headers={"Authorization": f"Bearer {llm._load_key()}"}, timeout=120,
                           data={"model": "grok-voice-transcribe-2.0", "language": "en"}, files={"file": (f"voice.{ext}", data, ct)})
    except VoiceError: raise
    except Exception as e: raise VoiceError("Voice typing hit a snag. Try again, or type it.") from e
    if r.status_code >= 400: raise VoiceError("Voice typing hit a snag. Try again, or type it.")
    j = r.json(); text = (j.get("text") or "").strip()
    # Drop pure noise / filler-only transcripts so the chat doesn't send garbage
    if text and re.fullmatch(r"(?:\.+|uh+|um+|erm+|hmm+|ah+|oh+)[.!?\s]*", text, re.I):
        text = ""
    _bump(stt_s=float(j.get("duration") or 0), stt_n=1)
    return {"text": text, "duration": j.get("duration")}

_MD = [(re.compile(r"```.*?```", re.S), " "), (re.compile(r"(?:\s*\[(?:[A-Z]{1,2}\d+)\])+"), ""), (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "), (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
       (re.compile(r"https?://\S+"), " link "), (re.compile(r"[#*_`>|~]+"), " "), (re.compile(r"^\s*[-•]\s+", re.M), ""), (re.compile(r"\s+"), " ")]
def speakable(text, limit=TTS_MAX_CHARS):
    t = text or ""
    for rx, rep in _MD: t = rx.sub(rep, t)
    t = t.strip()
    if len(t) > limit:
        cut = t[:limit]; t = cut[:max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "), 200) + 1].strip()
    return t

def tts(text: str):
    import httpx
    t = speakable(text)
    if not t: raise VoiceError("Nothing to read out.")
    if not available(): raise VoiceError("offline")
    if _usage().get("tts_chars", 0) + len(t) > TTS_DAILY: raise VoiceError("cap")
    try:
        r = httpx.post(f"{BASE}/tts", headers={"Authorization": f"Bearer {llm._load_key()}", "Content-Type": "application/json"}, timeout=90,
                       json={"text": t, "voice_id": VOICE, "language": "en"})
    except Exception as e: raise VoiceError("snag") from e
    if r.status_code >= 400 or not r.content or len(r.content) < 100: raise VoiceError("snag")
    _bump(tts_chars=len(t), tts_n=1)
    return r.content, (r.headers.get("content-type") or "audio/mpeg").split(";")[0]
