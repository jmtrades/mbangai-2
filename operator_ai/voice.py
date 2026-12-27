"""Voice for the chat agent: speech-to-text and text-to-speech through xAI (STT: grok-voice-transcribe; TTS: a stock neutral voice).
Rules: a stock voice only (never cloned / custom voices, never anyone's real voice); a daily character cap on TTS; nothing is stored
except a per-day usage counter. The browser's own speech APIs are the first choice; these endpoints are the fallback and the
better-sounding option."""
import json, math, os, re, subprocess, tempfile, threading, time
from pathlib import Path
from . import config, llm

BASE = "https://api.x.ai/v1"
STT_WIRE_MODEL = "grok-voice-transcribe-2.0"
STT_MODEL = STT_WIRE_MODEL + "#rest"   # pricing-table keys (operator_ai/ai_pricing.json)
TTS_MODEL = "xai-tts-stock-voice"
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

def _speech_ready(model, unit, purpose):
    """Read-only preflight. A key alone does not authorize a voice request."""
    if not available():
        return False
    try:
        from . import ai_ledger
        if not ai_ledger.pricing_verified(model, unit):
            return False
        b = ai_ledger.current_binding(purpose)
        ai_ledger.check(ai_ledger.estimate_units(model, 1), b["purpose"], provider="xai", model=model,
                        unit=unit, tenant=b["tenant"], member=b["member"], run=b.get("run"), ad=b.get("ad"))
        return True
    except Exception:
        return False


def status():
    u = _usage()
    return {"server": available(), "voice": VOICE,
            "transcription": u.get("stt_s", 0) < STT_DAILY_S and _speech_ready(STT_MODEL, "audio_second", "stt"),
            "playback": u.get("tts_chars", 0) < TTS_DAILY and _speech_ready(TTS_MODEL, "tts_kchar", "tts"), "tts_left": max(0, TTS_DAILY - u.get("tts_chars", 0)), "stt_left_s": max(0, STT_DAILY_S - int(u.get("stt_s", 0)))}

EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/mp4": "m4a",
       "audio/x-m4a": "m4a", "audio/aac": "m4a", "video/webm": "webm", "video/mp4": "mp4", "video/quicktime": "mov"}

def _to_mp3(data, ext):
    """Anything the browser recorded (Safari gives mp4/aac) -> 16k mono mp3, which the STT accepts everywhere."""
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / f"in.{ext}", Path(d) / "out.mp3"; src.write_bytes(data)
        r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-protocol_whitelist", "file", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", "-t", "900", str(dst)],
                           capture_output=True, timeout=180)
        if r.returncode != 0 or not dst.exists(): raise VoiceError("Couldn't read that recording. Try again, or type it.")
        return dst.read_bytes()

# Domain hint so marketing terms (VSL, CPA, webinar, Meta ads) aren't misheard as everyday words.
STT_TERMS = ("MBang AI", "GoHighLevel", "Higgsfield", "Commas", "ROAS", "CRM", "VSL", "webinar", "Meta Ads")


def _transcript(r):
    try:
        j=r.json()
        duration=float(j["duration"])
        text=j["text"]
        if not isinstance(text,str) or not math.isfinite(duration) or not 0<duration<=905:
            raise ValueError()
        return text.strip(), duration
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise VoiceError("The recording could not be verified. Try a shorter voice note.") from None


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
    def call(blob, e, c, prompt=True):
        # Package 42: every speech-to-text request is a paid provider call behind the mandatory spend gate. Worst case is
        # reserved from the upload size (>= 2 kB per second of any supported audio); the actual seconds are committed.
        from . import ai_ledger
        with ai_ledger.charge("xai", STT_MODEL, "audio_second", max(1.0, len(blob) / 2000.0), purpose="stt") as ch:
            ch.sent()
            try:
                r = httpx.post(f"{BASE}/stt", headers={"Authorization": f"Bearer {llm._load_key()}"}, timeout=120,
                               data={"model": STT_WIRE_MODEL, **({"keyterm": list(STT_TERMS), "vad_threshold":"0.25"} if prompt else {})},
                               files={"file": (f"voice.{e}", blob, c)})
            except (httpx.ConnectError, httpx.ConnectTimeout) as ex:
                ch.not_billed(f"connection never established ({type(ex).__name__})"); raise
            if r.status_code >= 500: ch.outcome_unknown(f"HTTP {r.status_code}")
            elif r.status_code >= 400: ch.not_billed(f"HTTP {r.status_code}: refused")
            else:
                try: _, secs = _transcript(r)
                except VoiceError: secs = 0.0
                if secs > 0: ch.settle(ai_ledger.estimate_units(STT_MODEL, secs), {"seconds": secs})
                else: ch.outcome_unknown("no duration in the reply: cannot price")
            return r
    try:
        r = call(data, ext, ct)
        if r.status_code in (400,422) and re.search("keyterm|vad_threshold",r.text or "",re.I):   # older API without prompt: refused (not billed), retry plain
            r = call(data, ext, ct, prompt=False)
    except VoiceError: raise
    except Exception as e:
        from . import ai_ledger
        if isinstance(e, ai_ledger.LedgerHeld): raise VoiceError(ai_ledger.blocked_message(e) + ". Type it instead.") from None
        raise VoiceError("Voice typing hit a snag. Try again, or type it.") from e
    if r.status_code >= 400: raise VoiceError("Voice typing hit a snag. Try again, or type it.")
    text, seconds = _transcript(r)
    # Drop pure noise / filler-only transcripts so the chat doesn't send garbage
    if text and re.fullmatch(r"(?:\.+|uh+|um+|erm+|hmm+|ah+|oh+)[.!?\s]*", text, re.I):
        text = ""
    _bump(stt_s=seconds, stt_n=1)
    return {"text": text, "duration": seconds}

_MD = [(re.compile(r"```.*?```", re.S), " "), (re.compile(r"(?:\s*\[(?:[A-Z]{1,2}\d+)\])+"), ""), (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "), (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
       (re.compile(r"https?://\S+"), " link "), (re.compile(r"[#*_`>|~]+"), " "), (re.compile(r"^\s*[-•]\s+", re.M), ""), (re.compile(r"\s+"), " ")]
def speakable(text, limit=TTS_MAX_CHARS):
    t = text or ""
    for rx, rep in _MD: t = rx.sub(rep, t)
    t = re.sub(r"\b(?:CRM|ASR|VSL|CPM|CTR|CPA|B2B|B2C|GHL)\b",lambda m:" ".join(m.group()),t.strip())
    if len(t) > limit:
        cut = t[:limit]
        end=max(cut.rfind(mark) for mark in (". ","? ","! ","。","！","？"))
        if end<min(200,limit//2): end=cut.rfind(" ")
        t=cut[:end+1].strip() if end>0 else cut
    return t

def tts(text: str, *, stock_voice=None):
    import httpx
    selected=VOICE if stock_voice is None else stock_voice
    if selected not in STOCK_VOICES:
        raise VoiceError("Choose a stock voice.")
    t = speakable(text)
    if not t: raise VoiceError("Nothing to read out.")
    if not available(): raise VoiceError("offline")
    if _usage().get("tts_chars", 0) + len(t) > TTS_DAILY: raise VoiceError("cap")
    from . import ai_ledger
    try:
        # Package 42: paid text-to-speech behind the mandatory spend gate (priced per 1,000 characters).
        with ai_ledger.charge("xai", TTS_MODEL, "tts_kchar", len(t) / 1000.0, purpose="tts") as ch:
            ch.sent()
            try:
                r = httpx.post(f"{BASE}/tts", headers={"Authorization": f"Bearer {llm._load_key()}", "Content-Type": "application/json"}, timeout=90,
                               json={"text": t, "voice_id": selected, "language": "auto"})
            except (httpx.ConnectError, httpx.ConnectTimeout) as ex:
                ch.not_billed(f"connection never established ({type(ex).__name__})"); raise
            if r.status_code >= 500: ch.outcome_unknown(f"HTTP {r.status_code}")
            elif r.status_code >= 400: ch.not_billed(f"HTTP {r.status_code}: refused")
            else: ch.settle(None, {"chars": len(t)})
    except ai_ledger.LedgerHeld as e: raise VoiceError(ai_ledger.blocked_message(e)) from None
    except Exception as e: raise VoiceError("snag") from e
    if r.status_code != 200 or not r.content or len(r.content) < 100 or not (r.headers.get("content-type") or "audio/mpeg").lower().startswith("audio/"): raise VoiceError("snag")
    _bump(tts_chars=len(t), tts_n=1)
    return r.content, (r.headers.get("content-type") or "audio/mpeg").split(";")[0]


# ====================================================================================================================
# Package 40: capability flags, the spoken-output policy and call sessions bound to member / tenant / consent / quota.
#
# What is REAL here and what is not (the flags below say the same thing to the UI):
#   typed_turn    available   - a typed caller turn answered from the course material; exercised end to end by the tests.
#   audio_in/out  unverified  - the transport exists in code (voice_agent.STT / provider TTS) but no provider is wired here and no
#                               Builder has verified real audio; 'unsupported' while the live switch is OFF or no key is in the vault.
#   realtime_call unsupported - there is no live/real-time call path in this build; nothing may describe one as working.
#   local audio   (voice_audio.py) push-to-talk audio sessions over HTTP segments, three evidence levels kept apart:
#                 audio_controlled_test controlled_tested - the full loop (WAV in -> transcript -> agent reply -> WAV out, interruption,
#                                    cancel, quota, format checks) runs against a labelled FIXTURE adapter in tests/test_voice_audio.py;
#                 audio_local_engine available on Windows when System.Speech (SAPI, offline, stock system voices) is detected,
#                                    on Linux only when voice_audio.LinuxLocalAdapter's probe passes (exercised against stand-ins only), 'unsupported' otherwise;
#                 audio_real_device  not_verified - no human has spoken into a real microphone through the browser UI yet.
# Every spoken line goes through spoken(): the caller never hears a [S#] ref or a 'the lesson says' pointer, and the meaning guard
# puts back any negation / opt-out / number a pointer removal would have taken with it (Package 03's strip_pointers + preserve_final).
# The minutes quota is a durable per-(tenant, member, month) ledger row; a start reserves its slice with ONE conditional UPDATE, so
# two concurrent starts can never together exceed the quota.
# ====================================================================================================================
import hashlib as _hashlib

CAP_AVAILABLE, CAP_UNVERIFIED, CAP_UNSUPPORTED = "available", "unverified", "unsupported"
TRANSPORTS = ("typed", "audio", "local_audio")   # local_audio = voice_audio.py push-to-talk sessions on a local engine
CAP_CONTROLLED, CAP_NOT_VERIFIED = "controlled_tested", "not_verified"
RESERVE_S = int(os.environ.get("OPERATOR_VOICE_RESERVE_S", "300"))          # one start reserves this many seconds of the monthly quota
CALL_CONSENT = "I agree that this call is transcribed, saved as a transcript and answered by an AI assistant, not a person."
_FORBIDDEN_CAP_TEXT = re.compile(r"\blive\s+call\b|\breal[- ]time\s+call\b|\bphone\s+call\s+(?:is\s+)?(?:live|working|available)\b", re.I)

CALL_SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_call_consents(id INTEGER PRIMARY KEY, tenant TEXT, username TEXT, statement TEXT, sha256 TEXT, created REAL, revoked REAL);
CREATE TABLE IF NOT EXISTS voice_calls(id INTEGER PRIMARY KEY, tenant TEXT, username TEXT, consent_id INTEGER, mode TEXT, transport TEXT, status TEXT,
  reserved_s REAL DEFAULT 0, used_s REAL DEFAULT 0, transcript TEXT, started REAL, ended REAL, ended_reason TEXT);
CREATE TABLE IF NOT EXISTS voice_minutes(tenant TEXT, username TEXT, month TEXT, quota_s REAL, used_s REAL DEFAULT 0, PRIMARY KEY(tenant, username, month));
"""

class CapabilityError(VoiceError): pass
class QuotaError(VoiceError): pass
class ConsentError(VoiceError): pass

def _db():
    from . import db
    return db

def init_calls():
    db = _db()
    for s in CALL_SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)

def _tenant_id():
    """The bound tenant id, or 'owner' for the owner's own database (legacy single-file mode included)."""
    try:
        from . import tenancy
        t = tenancy.current()
        return t["id"] if t and not t.get("legacy") else "owner"
    except Exception:
        return "owner"

def _tenant_active():
    try:
        from . import tenancy
        t = tenancy.current()
        return True if not t else (t.get("status") == "active")
    except Exception:
        return True

# ---------------------------------------------------------------- capability flags
def capabilities():
    """Honest flags for the UI and the tests. Only typed turns are 'available'. Audio transport is 'unverified' at best (a provider
    key and the live switch are present, but no Builder has verified real audio in or out); a real-time call is never offered."""
    from . import settings
    live = settings.get("live_voice_enabled", False) is True
    try:
        from . import connections
        wired = bool(connections.has("voice"))
    except Exception:
        wired = False
    verified = settings.get("voice_audio_builder_verified", False) is True
    audio = CAP_AVAILABLE if (live and wired and verified) else (CAP_UNVERIFIED if (live and wired) else CAP_UNSUPPORTED)
    caps = {"typed_turn": CAP_AVAILABLE, "audio_in": audio, "audio_out": audio, "realtime_call": CAP_UNSUPPORTED,
            "text": {"typed_turn": "Type a question; the assistant answers (tested).",
                     "audio_in": {CAP_AVAILABLE: "Speech in via the wired provider (Builder-verified).",
                                  CAP_UNVERIFIED: "A speech provider is wired but real audio in has not been verified by the Builder.",
                                  CAP_UNSUPPORTED: "Speech in is not wired in this workspace: type instead."}[audio],
                     "audio_out": {CAP_AVAILABLE: "Spoken replies via the wired provider's stock voice (Builder-verified).",
                                   CAP_UNVERIFIED: "A speech provider is wired but spoken replies have not been verified by the Builder.",
                                   CAP_UNSUPPORTED: "Spoken replies are not wired in this workspace: replies are text."}[audio],
                     "realtime_call": "No real-time or phone call runs from this build."}}
    eng = _local_engine_info()
    caps.update({"audio_controlled_test": CAP_CONTROLLED, "audio_local_engine": CAP_AVAILABLE if eng else CAP_UNSUPPORTED,
                 "audio_real_device": CAP_NOT_VERIFIED, "grok_voice_embedding": CAP_UNSUPPORTED, "local_engine": eng})
    caps["text"].update({
        "audio_controlled_test": "Push-to-talk audio sessions are tested end to end against a labelled synthetic-audio test double (controlled evidence, not a real voice).",
        "audio_local_engine": (f"Local speech engine detected on this server: {eng['label']}. Offline, stock system voices only; recognition accuracy is "
                               "the engine's own and it can mishear words." if eng else
                               "No local speech engine is available on this server: type instead."),
        "audio_real_device": "Not yet verified with a real microphone in a browser: a person with a mic still has to try it.",
        "grok_voice_embedding": "No third-party voice product is embedded and no voice-embedding rights are claimed."})   # P2-4: no provider names to members
    for v in caps["text"].values():
        if _FORBIDDEN_CAP_TEXT.search(v): raise CapabilityError("capability text must never claim a live call")
    return caps

def _local_engine_info():
    """{'name','label','voices'} for the detected local engine, or None. Detection is cached in voice_audio (one probe per process)."""
    try:
        from . import voice_audio
        e = voice_audio.local_engine()
        return {"name": e.name, "label": e.label, "voices": list(e.voices())} if e else None
    except Exception:
        return None

def transport_allowed(transport):
    """'typed' always; 'audio' only when both audio flags are 'available' (Builder-verified)."""
    if transport not in TRANSPORTS: raise CapabilityError(f"unknown transport {transport!r}")
    if transport == "typed": return True
    if transport == "local_audio":
        from . import voice_audio
        return voice_audio.engine() is not None
    c = capabilities()
    return c["audio_in"] == CAP_AVAILABLE and c["audio_out"] == CAP_AVAILABLE

# ---------------------------------------------------------------- spoken-output policy
def has_pointers(text):
    """True when the text still carries a [S#] ref or a 'the lesson says' / 'as explained in your SOP' pointer phrase."""
    from . import meaning_guard as mg
    t = text or ""
    if mg.REF.search(t) or re.search(r"\[(?:[SEX]|SOP|L|R)\d{1,3}\]", t): return True
    return any(rx.search(t) for rx in mg.POINTERS)

def spoken(answer, question=None):
    """The text handed to TTS / the browser voice. Source-free unless the caller asked where it comes from (agents.coach.visible_refs),
    with every negation / opt-out / number / duration of `answer` kept (meaning_guard.preserve_final), then voice_agent.speakable."""
    from . import meaning_guard as mg, voice_agent
    from .agents.coach import visible_refs
    src = answer or ""
    show = visible_refs(question)
    t = src if show else mg.strip_pointers(src)
    t = mg.preserve_final(src, t)
    if not show: t = mg.strip_pointers(t)     # preserve_final restores clauses with pointers already removed; belt and braces
    out = voice_agent.speakable(t)
    if not show and has_pointers(out): raise VoiceError("spoken text still carried a source pointer")
    return out

# Secrets a caller might read out or paste (keys, bearer tokens, card numbers, "my password is ...") never reach a stored transcript.
_SECRET_PATTERNS = [
    (re.compile(r"\b(?:sk|xai|pk|rk|ghp|gho|glpat|AKIA|EAA)[-_A-Za-z0-9]{12,}\b"), "[secret removed]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"), "bearer [secret removed]"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "[number removed]"),
    (re.compile(r"(?i)\b(password|passcode|passphrase|pin|api key|secret key|token)(\s+(?:is|was|=|:)\s*)\S+"), r"\1\2[secret removed]"),
]
def scrub_secrets(text):
    t = text or ""
    for rx, rep_ in _SECRET_PATTERNS: t = rx.sub(rep_, t)
    try:
        from .live import net
        t = net.redact(t)
    except Exception:
        pass
    return t

def disclosed(text):
    """The AI disclosure a greeting must carry before anything else is said."""
    return bool(re.search(r"\b(?:I'm|I am|this is) an AI\b|\ban AI assistant\b|\bAI and this call\b|\b, an AI\b", text or ""))

# ---------------------------------------------------------------- consent, account state
def record_call_consent(user, statement):
    """The caller's typed consent to a transcribed, AI-answered call. Bound to this tenant and member and to the statement's sha256."""
    init_calls(); db = _db()
    if re.sub(r"\s+", " ", (statement or "").strip()) != CALL_CONSENT: raise ConsentError("Type the call consent statement exactly as shown.")
    sha = _hashlib.sha256(CALL_CONSENT.encode()).hexdigest()
    cid = db.x("INSERT INTO voice_call_consents(tenant,username,statement,sha256,created) VALUES(?,?,?,?,?)", (_tenant_id(), user["username"], CALL_CONSENT, sha, time.time()))
    db.audit(user["username"], "voice_call_consent", f"voice_call_consent:{cid}", sha[:12])
    return {"id": cid, "sha256": sha}

def revoke_call_consent(user, cid):
    db = _db()
    n = db.xn("UPDATE voice_call_consents SET revoked=? WHERE id=? AND tenant=? AND username=? AND revoked IS NULL", (time.time(), cid, _tenant_id(), user["username"]))
    if not n: raise KeyError("consent not found")
    for c in db.q("SELECT id FROM voice_calls WHERE consent_id=? AND status='live'", (cid,)): _close(c["id"], "consent revoked")
    return {"ok": True}

def _consent_row(user, cid):
    r = _db().q("SELECT * FROM voice_call_consents WHERE id=?", (cid,), one=True)
    if not r or r["tenant"] != _tenant_id() or r["username"] != user["username"]: raise ConsentError("No call consent on record for you in this workspace.")
    if r["revoked"]: raise ConsentError("That consent was revoked: record it again to start a call.")
    if r["sha256"] != _hashlib.sha256(CALL_CONSENT.encode()).hexdigest(): raise ConsentError("The consent record does not match the current statement.")
    return r

def account_state(user):
    """Account/connection state a call start is bound to: the member row still exists in THIS workspace's database, the tenant is
    active, and the role may use the voice agent. A removed member or a suspended tenant never starts a call."""
    from . import auth
    row = _db().q("SELECT username, role FROM users WHERE username=?", (user["username"],), one=True)
    allowed = auth.ACCESS.get("voice_agent", {"owner", "coach", "setter", "closer", "student"})
    return {"exists": bool(row), "role": (row or {}).get("role"), "tenant_active": _tenant_active(), "voice_allowed": (row or {}).get("role") in allowed}

# ---------------------------------------------------------------- durable, atomic minutes quota
def _month(): return time.strftime("%Y-%m")

def quota(user):
    """The member's ledger for this month in this tenant (seconds). The row is created on first use with the tenant's quota setting."""
    from . import settings
    init_calls(); db = _db()
    q_s = float(settings.get("voice_minutes_quota", 60) or 0) * 60
    tid, m = _tenant_id(), _month()
    db.x("INSERT OR IGNORE INTO voice_minutes(tenant,username,month,quota_s,used_s) VALUES(?,?,?,?,0)", (tid, user["username"], m, q_s))
    r = db.q("SELECT quota_s, used_s FROM voice_minutes WHERE tenant=? AND username=? AND month=?", (tid, user["username"], m), one=True) or {"quota_s": q_s, "used_s": 0}
    left = max(0.0, r["quota_s"] - r["used_s"])
    return {"quota_s": r["quota_s"], "used_s": r["used_s"], "left_s": left, "quota_min": round(r["quota_s"] / 60, 1), "used_min": round(r["used_s"] / 60, 1), "left_min": round(left / 60, 1)}

def reserve(user, seconds):
    """Atomically take `seconds` from the member's ledger: ONE conditional UPDATE (used_s + ? <= quota_s) decides, so two concurrent
    reservations can never together exceed the quota. Returns the seconds taken, or raises QuotaError."""
    db = _db(); quota(user)
    n = db.xn("UPDATE voice_minutes SET used_s=used_s+? WHERE tenant=? AND username=? AND month=? AND used_s+?<=quota_s",
              (float(seconds), _tenant_id(), user["username"], _month(), float(seconds)))
    if n != 1: raise QuotaError("Monthly voice minutes used up.")
    return float(seconds)

def release(user, seconds):
    """Give back the unused part of a reservation when a call ends (never below zero)."""
    if seconds <= 0: return
    _db().xn("UPDATE voice_minutes SET used_s=MAX(0, used_s-?) WHERE tenant=? AND username=? AND month=?", (float(seconds), _tenant_id(), user["username"], _month()))

# ---------------------------------------------------------------- bound call sessions
def start_call(user, consent_id, mode="coach", transport="typed", reserve_s=None):
    """A call bound to (tenant, member, consent record, quota slice, account state). Typed transport only until audio is Builder-verified."""
    from . import voice_agent
    init_calls(); db = _db()
    if mode not in voice_agent.MODES: raise ValueError("mode must be coach or setter")
    st = account_state(user)
    if not st["tenant_active"]: raise PermissionError("This workspace is suspended.")
    if not st["exists"] or not st["voice_allowed"]: raise PermissionError("Your account can't start a call in this workspace.")
    if mode == "setter" and st["role"] not in ("owner", "setter", "closer", "coach"): raise PermissionError("setter mode is for the sales team")
    if not transport_allowed(transport):
        if transport == "local_audio": raise CapabilityError("No local speech engine on this server: type instead.")
        raise CapabilityError(f"audio transport is {capabilities()['audio_in']} here: typed turns only until the Builder verifies real audio")
    c = _consent_row(user, consent_id)
    took = reserve(user, RESERVE_S if reserve_s is None else reserve_s)
    greet = voice_agent.greeting(mode)
    if not disclosed(greet): release(user, took); raise VoiceError("greeting lost its AI disclosure")
    tr = [{"who": "coach", "text": greet, "label": "greeting", "t": time.time()}]
    sid = db.x("INSERT INTO voice_calls(tenant,username,consent_id,mode,transport,status,reserved_s,used_s,transcript,started) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (_tenant_id(), user["username"], c["id"], mode, transport, "live", took, 0.0, json.dumps(tr), time.time()))
    db.audit(user["username"], "voice_call_started", f"voice_call:{sid}", json.dumps({"tenant": _tenant_id(), "consent": c["id"], "transport": transport, "reserved_s": took}))
    return {"call_id": sid, "mode": mode, "transport": transport, "greeting": greet, "speak": spoken(greet), "reserved_s": took,
            "quota": quota(user), "capabilities": capabilities()}

def _call(sid, user):
    r = _db().q("SELECT * FROM voice_calls WHERE id=?", (sid,), one=True)
    if not r or r["tenant"] != _tenant_id() or r["username"] != user["username"]: raise KeyError("call not found")
    return r

def _close(sid, reason):
    db = _db(); r = db.q("SELECT * FROM voice_calls WHERE id=?", (sid,), one=True)
    if not r or r["status"] != "live": return r
    db.x("UPDATE voice_calls SET status='ended', ended=?, ended_reason=? WHERE id=?", (time.time(), reason, sid))
    release({"username": r["username"]}, max(0.0, (r["reserved_s"] or 0) - (r["used_s"] or 0)))
    return db.q("SELECT * FROM voice_calls WHERE id=?", (sid,), one=True)

def _setter_state(tr):
    st = next((t.get("state") for t in reversed(tr) if t.get("who") == "state"), None)
    return st or {"stage": 0, "fields": {}, "slots": [], "booked": None, "done": False}

class Interrupted(VoiceError): pass

def typed_turn(sid, user, text):
    """One TYPED caller turn. The answer comes from voice_agent.coach_brain / setter_brain, passes the spoken guardrail groups, and
    reaches `speak` source-free with its negations and numbers intact."""
    return _turn(sid, user, text, "typed")

def audio_turn(sid, user, text, audio_s, abort=None):
    """One caller turn that arrived as AUDIO on a local_audio call (voice_audio.py recognised it). Same brain, guardrails, spoken-text
    policy and quota ledger as a typed turn; the minutes charged are the caller's audio length plus the spoken reply. `abort()` returning
    True after the brain ran (barge-in / interrupt) records the caller's line, drops the reply and raises Interrupted."""
    return _turn(sid, user, text, "speech", audio_s=float(audio_s or 0), abort=abort)

def _turn(sid, user, text, source, audio_s=0.0, abort=None):
    from . import voice_agent, guardrails, voice_style, translate
    from .runtime import scrub
    db = _db(); r = _call(sid, user)
    if r["status"] != "live": raise ValueError("call has ended")
    want = "typed" if source == "typed" else "local_audio"
    if r["transport"] != want: raise CapabilityError("this call is not a typed-turn call" if want == "typed" else "this call is not an audio call")
    c = db.q("SELECT revoked FROM voice_call_consents WHERE id=?", (r["consent_id"],), one=True)
    if not c or c["revoked"]: _close(sid, "consent revoked"); raise ConsentError("Consent was revoked: the call has ended.")
    text = scrub(scrub_secrets((text or "").strip()))[:2000]
    if not text: raise ValueError("I didn't catch anything: try again.")
    lang = translate.detect(text)
    tr = json.loads(r["transcript"] or "[]"); tr.append({"who": "caller", "text": text, "source": source, "lang": lang, "t": time.time()})
    if r["mode"] == "setter":
        state = _setter_state(tr)
        out = voice_agent.setter_brain(state, text, lang, user)
        if out["_state"].get("outcome") == "opted out":
            tr = [t for t in tr if t.get("who") != "state"]
            tr.insert(0, {"who": "state", "state": out["_state"]})
    else:
        out = voice_agent.coach_brain(text, lang, form="recorded_voice")
    flags = [f for f in guardrails.scan(voice_style.brand_safe(out["answer"])) if f["group"] in voice_agent.SPOKEN_GROUPS]
    if flags:
        out["answer"] = "I'd rather not answer that one on a call. Please raise it on your next call."; out["citations"] = []; out["label"] = "held by guardrails"
    out["speak"] = spoken(out["answer"], text)
    if abort and abort():      # barge-in / interrupt while the brain ran: bill the caller's audio, keep their line, drop the reply
        tr[-1]["interrupted"] = True
        db.x("UPDATE voice_calls SET used_s=MIN(reserved_s, used_s+?), transcript=? WHERE id=?", (audio_s, json.dumps(tr, default=str), sid))
        raise Interrupted("interrupted before the reply was spoken")
    secs = (audio_s + len(out["speak"].split()) / 2.5) if source != "typed" else (len(text.split()) + len(out["speak"].split())) / 2.5
    used = (r["used_s"] or 0) + secs
    if used > (r["reserved_s"] or 0):      # the slice is spent: take another or end the call honestly
        try: more = reserve(user, RESERVE_S)
        except QuotaError:
            db.x("UPDATE voice_calls SET used_s=?, transcript=? WHERE id=?", (r["reserved_s"], json.dumps(tr, default=str), sid)); _close(sid, "quota exhausted")
            raise QuotaError("Monthly voice minutes used up: the call has ended.")
        db.x("UPDATE voice_calls SET reserved_s=reserved_s+? WHERE id=?", (more, sid))
    if r["mode"] == "setter":
        if flags:
            out.pop("_pending", None)
        else:
            voice_agent.complete_setter(out, user)
            out["speak"] = spoken(out["answer"], text)
        tr = [t for t in tr if t.get("who") != "state"] + [{"who": "state", "state": out.pop("_state", state)}]
    tr.append({"who": "coach", "text": out["answer"], "speak": out["speak"], "citations": out.get("citations", [])[:4], "label": out.get("label", ""), "t": time.time()})
    db.x("UPDATE voice_calls SET used_s=?, transcript=? WHERE id=?", (used, json.dumps(tr, default=str), sid))
    return {**out, "heard": text, "source": source, "lang": lang, "quota": quota(user), "capabilities": capabilities()}

def end_call(sid, user):
    _call(sid, user)
    r = _close(sid, "ended by caller")
    _db().audit(user["username"], "voice_call_ended", f"voice_call:{sid}", json.dumps({"used_s": round(r["used_s"] or 0, 1)}))
    return {"call_id": sid, "status": r["status"], "used_s": round(r["used_s"] or 0, 1), "quota": quota(user)}

def call_transcript(sid, user):
    r = _call(sid, user)
    return [t for t in json.loads(r["transcript"] or "[]") if t.get("who") != "state"]
