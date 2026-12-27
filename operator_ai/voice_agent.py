"""AI voice agent (28 Oct parity build): talk to it in the browser, or (behind a switch) over a phone line.

  speech in  -> local speech-to-text (faster-whisper 'base', multilingual, kept warm in one worker process; zero AI spend, no network)
  brain      -> 'coach' (answer from the programme knowledge base, verified against its sources, short enough to say out loud) or
                'setter' (qualifies an inbound lead: goal, situation, obstacle, timeline, decision; offers two real free slots;
                 a booking is a DRAFT in the approval queue, never sent)
  speech out -> the browser's own stock voice (speechSynthesis, neutral, no provider), or a provider's STOCK voice when the
                tenant's live_voice_enabled switch is ON and a key is in the vault. A cloned voice exists only behind the owner
                consent gate in voice_clone.py.

Every turn records stt_ms / brain_ms / total_ms so latency is measured, not guessed (GET /api/voice/metrics).
Language: auto-detected (whisper's language id for audio, translate.detect for text); the answer comes back in that language when
the AI layer is on. Outgoing anything (recap, booking) goes to the approval queue.
Package 03: citations are verified internally and returned in `citations` (owner/provenance view); the spoken/typed text carries no
[S#] refs or 'the lesson says' pointers unless the caller asks where something comes from (agents.coach.visible_refs), and the
meaning guard runs on the final text so a dropped ref never takes a condition, opt-out or number with it."""
import math
import json, os, re, subprocess, tempfile, threading, time
from pathlib import Path
from . import db, settings, guardrails, translate
from .runtime import scrub

ROOT = Path(__file__).resolve().parent.parent
WHISPER_PY = os.environ.get("WHISPER_PY") or next((c for c in ("/workspace/editor2/.venv/bin/python", "/workspace/.venv_whisper/bin/python",
              "/workspace/.whisper_venv/bin/python", "/workspace/.venv-whisper/bin/python") if os.path.exists(c)), "/workspace/editor2/.venv/bin/python")
SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_agent(sid INTEGER PRIMARY KEY, mode TEXT, lang TEXT, state TEXT, created REAL);
CREATE TABLE IF NOT EXISTS voice_metrics(id INTEGER PRIMARY KEY, sid INTEGER, mode TEXT, source TEXT, lang TEXT, audio_s REAL,
  stt_ms INTEGER, brain_ms INTEGER, total_ms INTEGER, words INTEGER, created REAL);
"""
MODES = {"coach": "Student coach (answers questions about your business)", "setter": "Appointment setter (qualifies an inbound lead, offers a call)"}
MAX_AUDIO = 6 * 1024 * 1024   # ~2-3 min of compressed speech per turn
TURN_HOLD_MIN = 3             # billing v2: each turn holds the worst case (3 started minutes of voice_minute), then settles the minutes used

def init():
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)

# ------------------------------------------------------------------ speech-to-text (warm local worker)
class _Stt:
    def __init__(self): self.p, self.lock, self.model = None, threading.Lock(), None
    def available(self): return Path(WHISPER_PY).exists() and (ROOT / "scripts" / "stt_worker.py").exists()
    def _start(self):
        if self.p and self.p.poll() is None: return
        env = {**os.environ, "STT_THREADS": os.environ.get("STT_THREADS", "3")}
        self.p = subprocess.Popen(["nice", "-n", "5", WHISPER_PY, str(ROOT / "scripts" / "stt_worker.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        hello = self._read(180)
        if not hello or not hello.get("ready"): self.stop(); raise RuntimeError("speech-to-text worker did not start")
        self.model = hello.get("model")
    def _read(self, timeout):
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("l", self.p.stdout.readline()), daemon=True); th.start(); th.join(timeout)
        if th.is_alive() or not box.get("l"): return None
        return json.loads(box["l"])
    def stop(self):
        try:
            if self.p: self.p.kill()
        except Exception: pass
        self.p = None
    def warm(self):
        with self.lock: self._start(); return {"model": self.model}
    def transcribe(self, data: bytes, suffix=".webm", lang=None):
        if not self.available(): raise ValueError("local speech-to-text isn't installed on this server: type instead")
        with self.lock, tempfile.TemporaryDirectory() as tmp:
            self._start()
            f = Path(tmp) / ("turn" + suffix); f.write_bytes(data)
            self.p.stdin.write(json.dumps({"path": str(f), "lang": lang}) + "\n"); self.p.stdin.flush()
            out = self._read(90)
            if out is None: self.stop(); raise ValueError("speech-to-text timed out: try a shorter turn or type it")
            if out.get("error"): raise ValueError("couldn't read that audio: " + out["error"][:120])
            return out
STT = _Stt()

def stt_status():
    return {"engine": "On-server speech recognition (local, CPU)", "installed": STT.available(), "warm": bool(STT.p and STT.p.poll() is None), "model": STT.model or "base (multilingual)",
            "cost": "0 (runs on this server, no network)"}

# ------------------------------------------------------------------ sessions
def start(user, consent, mode="coach"):
    from . import channels
    init()
    if mode not in MODES: raise ValueError("mode must be coach or setter")
    if mode == "setter" and user["role"] not in ("owner", "setter", "closer", "coach"): raise PermissionError("setter mode is for the sales team")
    sid = channels.voice_start(user, consent)
    greet = greeting(mode)
    state = {"stage": 0, "fields": {}, "slots": [], "booked": None, "done": False}
    db.x("INSERT OR REPLACE INTO voice_agent(sid,mode,lang,state,created) VALUES(?,?,?,?,?)", (sid, mode, "en", json.dumps(state), time.time()))
    _append(sid, "agent", greet, {"label": "greeting"})
    threading.Thread(target=lambda: _try_warm(), daemon=True).start()   # first spoken turn shouldn't pay the model load
    return {"session_id": sid, "mode": mode, "greeting": greet, "speak": greet, "quota": channels.voice_quota(user["username"]), "stt": stt_status(), "tts": tts_status()}

def _try_warm():
    try: STT.warm()
    except Exception: pass

def greeting(mode):
    brand = settings.get("brand") or ""
    if mode == "setter":
        return (f"Hi, you're through to the assistant{' for ' + brand if brand else ''}. Just so you know, I'm an AI and this call is saved as a transcript. "
                "What made you reach out today?")
    return f"Hi, I'm {'the ' + brand if brand else 'your'} coaching assistant, an AI. Ask me anything about your business and I'll help."

def _sess(sid, user):
    s = db.q("SELECT * FROM voice_sessions WHERE id=?", (sid,), one=True)
    if not s or (s["username"] != user["username"] and user["role"] != "owner"): raise KeyError("call not found")
    a = db.q("SELECT * FROM voice_agent WHERE sid=?", (sid,), one=True) or {"mode": "coach", "lang": "en", "state": json.dumps({"stage": 0, "fields": {}})}
    return s, a

def _append(sid, who, text, extra=None):
    s = db.q("SELECT transcript FROM voice_sessions WHERE id=?", (sid,), one=True)
    tr = json.loads((s or {}).get("transcript") or "[]")
    tr.append({"who": "caller" if who == "caller" else "coach", "text": text, "t": time.time(), **(extra or {})})
    db.x("UPDATE voice_sessions SET transcript=? WHERE id=?", (json.dumps(tr, default=str), sid))

def speakable(md):
    t = re.sub(r"\s*\[(?:[SEX]\d+)(?:\s*[,;]\s*[SEX]\d+)*\]", "", md or "")
    t = re.sub(r"\*\*|__|`|^#+\s*|^\s*[-*]\s+", "", t, flags=re.M)
    return re.sub(r"\s+", " ", t).strip()

SPOKEN_GROUPS = ("claims", "identity", "pricing")
_UNSAYABLE = re.compile(r"\b(fuck\w*|shit\w*|damn|bro|junior|internal|offer docs?)\b|\b(\w+) \2\b|\[\d|\?\s*(\[[SEX]\d+\])?\s*$|^\W*(so |like,? |yeah|um|uh|and )", re.I)
def _sayable(x):
    """Rules-only voice quotes must read as a clean spoken sentence: no swearing, filler-led or stuttered transcript bits,
    questions, internal notes or names, and 7-45 words."""
    t = speakable(x); n = len(t.split())
    return 7 <= n <= 45 and not _UNSAYABLE.search(t)


# demo AI pass: see demo_ai.py (owner's existing approved budget, daily cap, deadline, OPERATOR_VOICE_DEMO_AI=0 off)
from .demo_ai import on as _demo_ai_on, call as _ai_call  # noqa: E402

# ------------------------------------------------------------------ one turn
def turn(sid, user, text=None, audio=None, suffix=".webm"):
    from . import channels
    t0 = time.time()
    s, a = _sess(sid, user)
    if s["status"] != "live": raise ValueError("call has ended")
    if channels.voice_quota(user["username"])["left_min"] <= 0: raise ValueError("Monthly voice minutes used up.")
    stt, source, audio_s = None, "typed", 0.0
    if audio:
        if len(audio) > MAX_AUDIO: raise ValueError("that turn is too long: keep each turn under about two minutes")
        stt = STT.transcribe(audio, suffix=suffix)
        text, source, audio_s = stt.get("text", ""), "speech", float(stt.get("duration") or 0)
        lang = stt.get("lang") if (stt.get("lang") in translate.NAMES and (stt.get("lang_prob") or 0) >= 0.6) else translate.detect(text)
    else:
        lang = translate.detect(text or "")
    text = scrub((text or "").strip())[:2000]
    if not text: raise ValueError("I didn't catch anything: try again a little closer to the mic")
    t1 = time.time()
    from . import credits, usage
    hid = credits.reserve_action("voice_minute", TURN_HOLD_MIN, detail=f"voice call {sid}"[:80])   # billing v2; None when not charged
    _append(sid, "caller", text, {"source": source, "lang": lang})
    state = json.loads(a["state"] or "{}"); billed = int(state.get("billed_min") or 0)
    try:
        with usage.action("voice_minute"):   # the model tokens of this turn are cost-only; the call is billed per started minute
            if a["mode"] == "setter": out = setter_brain(state, text, lang, user)
            else:
                # Only the owner's typed review can include internal reference IDs.
                from . import tenancy
                review = source == "typed" and user.get("role") == "owner" and not tenancy.is_client()
                out = coach_brain(text, lang, form="recorded_voice" if review else "voice")
    except BaseException:
        if hid: credits.release(hid, "turn failed")
        raise
    t2 = time.time()
    from . import voice_style as _vs   # owner instance: the product name "MBang AI" is not a names violation; client tenants unchanged
    flags = [f for f in guardrails.scan(_vs.brand_safe(out["answer"])) if f["group"] in SPOKEN_GROUPS]
    if flags:   # the guardrails screen every spoken line too; a flagged line is replaced, never said
        out["answer"] = "I'd rather not answer that one on a call. Please raise it on your next call."; out["citations"] = []; out["label"] = "held by guardrails"
    if flags: out.pop("_pending", None)
    else: complete_setter(out, user)
    new_state = out.pop("_state", state); new_state["billed_min"] = billed
    db.x("UPDATE voice_agent SET state=?, lang=? WHERE sid=?", (json.dumps(new_state), lang, sid))
    out["speak"] = speakable(out["answer"])
    _append(sid, "agent", out["answer"], {"citations": out.get("citations", [])[:4], "label": out.get("label", ""), "lang": lang})
    secs = audio_s + len(out["speak"].split()) / 2.5 if audio_s else (len(text.split()) + len(out["speak"].split())) / 2.5
    db.x("UPDATE voice_sessions SET seconds=seconds+? WHERE id=?", (secs, sid))
    started = math.ceil((float(s["seconds"] or 0) + secs) / 60.0 - 1e-9)   # started minutes of the whole call so far
    delta = max(0, min(TURN_HOLD_MIN, int(started) - billed))
    if hid:
        credits.settle(hid, delta, detail=f"voice {sid}: minute {billed + 1}-{billed + delta}" if delta else f"voice {sid}: same minute")
        new_state["billed_min"] = billed + delta
        db.x("UPDATE voice_agent SET state=? WHERE sid=?", (json.dumps(new_state), sid))
    timings = {"stt_ms": int((t1 - t0) * 1000) if audio else 0, "stt_worker_ms": (stt or {}).get("ms"), "brain_ms": int((t2 - t1) * 1000), "total_ms": int((time.time() - t0) * 1000)}
    db.x("INSERT INTO voice_metrics(sid,mode,source,lang,audio_s,stt_ms,brain_ms,total_ms,words,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (sid, a["mode"], source, lang, audio_s, timings["stt_ms"], timings["brain_ms"], timings["total_ms"], len(out["speak"].split()), time.time()))
    return {**out, "heard": text, "source": source, "lang": lang, "language": translate.NAMES.get(lang, lang), "timings": timings,
            "thinking": "One moment…" if a["mode"] == "coach" else "", "quota": channels.voice_quota(user["username"]), "tts": tts_status()}

def end(sid, user):
    from . import channels
    _sess(sid, user)
    return channels.voice_end(sid, user)

# ------------------------------------------------------------------ coach brain (fast, cited, short enough to say)
def coach_brain(text, lang="en", form="voice"):
    # The private call record and legacy text review keep opaque evidence IDs.
    # Always use the spoken-answer constraints on recorded calls.
    keep_refs = form in ("text", "recorded_voice")
    if form == "recorded_voice":
        form = "voice"
    from . import tools, index, llm, console, voice_style
    if voice_style.is_identity_question(text):   # disclosure: fixed answer, no retrieval, no model call
        ans = voice_style.identity_answer(console.personality().get("assistant_name"))
        from .voice import disclosed
        if form == "voice" and not disclosed(ans):   # Package 40: on a call the answer to "are you a person?" says so in plain words first
            ans = "No, I'm an AI assistant, not a person. " + ans
        return {"answer": ans, "covered": "yes", "citations": [], "label": "AI assistant disclosure"}
    q = text
    demo_ai = (not llm.available()) and _demo_ai_on(); ai = llm.available() or demo_ai
    if lang != "en":
        try: _, q, _ = _ai_call(lambda: translate.to_english_query(text), demo_ai)
        except Exception: _, q, _ = translate.to_english_query(text)
    res = tools.search([q], k=6)
    res, _ex = guardrails.screen_results(res)
    bm = index.get_index().search(q, k=3)
    top, cov = max([x["score"] for x in bm] or [0]), max([x.get("coverage", 1) for x in bm] or [0])
    ev = tools.evidence_from(res[:5], query=[q])
    # spoken answers are stricter than the text coach: without the AI judge, every key term of the question must be in the passage
    if not res or top < 4.2 or cov < (0.34 if ai else 0.75):
        gap = _gap(q, form)
        if gap: return gap
        return _unanswered()
    answer, covered, label = None, "partial", "Quick answer"
    if ai:
        try:
            persona = tools.persona()
            shape = ("ON A VOICE CALL. Answer ONLY from the numbered SOURCES in 2-3 short spoken sentences (under 60 words), no lists, no markdown." if form == "voice" else
                     "in a chat message. Answer ONLY from the numbered SOURCES in 3-6 short sentences or up to 4 short bullets (under 140 words), plain text.")
            out, _ = _ai_call(lambda: llm.chat(persona + "\nYou are the coaching assistant " + shape + " Explain it as practical advice in plain words: never name the "
                              "author of the material or any person, never say 'the lesson says'. Mark each claim with the ref of the source that supports it, e.g. [S2]: the refs are "
                              "checked internally and removed before the caller hears the answer, so every sentence must read cleanly without them and keep its own conditions, "
                              "exceptions, opt-outs and numbers in the words. "
                              "If the sources don't answer it, set covered to no and leave answer empty. Never say what the material does or doesn't cover. Never fill gaps from general knowledge. "
                              'Return JSON: {"covered": "yes|partial|no", "answer": "..."}',
                              f"QUESTION: {q}\n\nSOURCES:\n{tools.fmt_evidence(ev, 700)}", json_mode=True, max_tokens=260 if form == "voice" else 520, temperature=0.1), demo_ai)
            j = out if isinstance(out, dict) else json.loads(out); answer, covered, label = j.get("answer") or "", j.get("covered") or "partial", "Answer"
        except Exception:
            answer = None
    if not answer and covered != "no":
        # spoken lines must pass the same claims/identity/pricing screen as turn(): drop flagged quotes, keep the next clean ones
        picks = [x for x in (tools.extractive(q, ev, n=10) or []) if _sayable(x) and not [f for f in guardrails.scan(x) if f["group"] in SPOKEN_GROUPS]][:2]
        if not picks: return _unanswered()
        answer = " ".join(re.sub(r"^\s*(?:(?:week|module|lesson|part|section|chapter)\s+\d+\s*[:.–—-]\s*)+", "", p.lstrip("- ").replace('"', ""), flags=re.I) for p in picks)   # 18e: no lesson heading read out
    from . import source_net as _snv
    if covered == "no" or not _snv.no_coverage(answer, text):
        gap = _gap(q, form)
        if gap: return gap
        return _unanswered()
    clean, used, _bad = tools.verify_citations(voice_style.depersonalise(answer), ev)
    from . import meaning_guard as _mg
    clean = _mg.preserve_final(answer, clean, rescrub=voice_style.depersonalise)   # Package 03: a stripped ref never takes its clause with it (guarded before any translation)
    from .agents.coach import visible_refs
    show_refs = form == "text" and visible_refs(text)
    if not show_refs:
        clean = _mg.strip_pointers(clean)
    if lang != "en":
        try: tr, ok = _ai_call(lambda: translate.translate_answer(lang, clean), demo_ai) if ai else (clean, False)
        except Exception: tr, ok = clean, False
        clean = tr if ok else clean; label += f" · {'answered in ' + translate.NAMES.get(lang, lang) if ok else translate.NAMES.get(lang, lang) + ' detected; translation needs AI budget'}"
    clean = _snv.clean(clean if show_refs else _mg.strip_pointers(clean), text)
    if not clean.strip():
        return _unanswered()
    cites = [{"ref": e["ref"]} for e in ev if e["ref"] in used] if keep_refs else []
    return {"answer": clean, "covered": covered, "citations": cites, "label": label}

def _unanswered():
    from . import notifications, voice_style
    label = "Unanswered"
    try:
        if notifications.add("owner", "A voice question needs review", kind="voice"):
            label = "flagged for the team"
    except OSError:
        # The caller still gets an honest answer if local storage is unavailable.
        label = "Unanswered"
    return {"answer": voice_style.NEUTRAL_NO_ANSWER, "covered": "no", "citations": [], "label": label}


def _gap(q, form):
    """Chat form, owner instance: a labelled best-practice answer when the lessons don't cover it (agents/coach.py BP_PROMPT).
    Voice calls and client tenants keep the plain not-covered line."""
    if form != "chat": return None
    from .agents import coach
    bp = coach._best_practice(q)
    return {"answer": bp, "covered": "no", "best_practice": True, "citations": [], "label": "Answer"} if bp else None

# ------------------------------------------------------------------ setter brain (qualify > offer two real slots > booking draft)
STEPS = [("goal", "Got it. If we fast-forward ninety days and this has worked, what's different for you?"),
         ("situation", "And where are things right now? What are you doing at the moment to get there?"),
         ("obstacle", "What's been the main thing getting in the way so far?"),
         ("timeline", "How soon do you want this sorted: straight away, in the next few months, or are you just looking around?"),
         ("decision", "If it looks like a fit, is anyone else involved in the decision, or is it just you?")]
STOP_RX = re.compile(
    r"^\s*(?:please )?stop[.!, ]*$|\b(?:no more (?:calls|texts|messages)|stop sending (?:messages|texts|emails)|"
    r"remove my (?:number|email)|ret[ií]ra(?:me|nos) de (?:tu|su|la) lista|no (?:quiero|deseo) m[aá]s llamadas)\b|"
    r"\b(?:not interested|not for me|stop (?:calling|contacting|messaging|texting|emailing)|no thanks|leave me alone|"
    r"unsubscribe|(?:do not|don['’]?t) (?:call|contact|message|text)|take me off (?:your|the) list|remove me from (?:your|the) list|"
    r"arr[eê]te[zr]? de me (?:contacter|appeler|[eé]crire|envoyer)|ne m['’](?:appelez|appelle|écrivez) plus|ne me contactez plus|retirez-moi de (?:votre|la) liste|"
    r"no me (?:llames|llamen|contactes|contacten|escribas)(?: más)?|dame de baja|no gracias|baja de la lista)\b", re.I)
PICK_RX = re.compile(
    r"(?:(?:yes|ok|i['’]ll take|i prefer|let['’]s do|can do) )?(?:(?:the|la|el|le|option|slot) )?"
    r"(?:(first|1st|one|1|primera?|primero|première?|premier)|(second|2nd|two|2|segunda?|segundo|deuxième))"
    r"(?: (?:one|slot|option|time))?(?: (?:works(?: for me)?|is fine|please|por favor|merci|thanks))?", re.I)


def _pick(slots, text):
    """Only an affirmative choice or one exact, unique time can advance the call."""
    msg = " ".join(text.casefold().strip(" .!").replace(",", " ").split())
    if not msg or "?" in msg or re.search(r"\b(?:no|not|neither|instead|maybe|another|can't|cannot|repeat|again)\b", msg):
        return None
    match = PICK_RX.fullmatch(msg)
    if match:
        i = 0 if match[1] else 1
        return slots[i] if i < len(slots) else None
    def time_label(t):
        return " ".join(t.casefold().replace(",", " ").split()).removesuffix(" please")
    matches = [s for s in slots if time_label(s["label"]) == time_label(msg)]
    return matches[0] if len(matches) == 1 else None


def _localized_pick(slots, text, translated):
    direct = _pick(slots, text)
    if not translated:
        return direct
    english = _pick(slots, translated)
    if direct:
        return direct if english == direct else None
    # A translation may omit a question or negation. Require an independent
    # affirmative in the original language before advancing the call.
    words = " ".join(text.casefold().strip(" .!").replace(",", " ").split())
    match = re.fullmatch(r"(?:(?:den|die|das|der|de|il|o|a) )?"
                         r"(erste[nrs]?|eerste|prima|primo|primeir[oa]|zweite[nrs]?|tweede|second[oa]|segund[oa])"
                         r"(?: (?:bitte|alstublieft|per favore|por favor))?", words)
    if not match:
        return None
    index = int(match[1].startswith(("zwei", "twee", "sec", "seg")))
    return english if index < len(slots) and english == slots[index] else None


def complete_setter(out, user):
    """Consume a choice once, after interruption, moderation and quota checks."""
    pick = out.pop("_pending", None)
    if not pick:
        return
    state = out["_state"]
    booking = _booking_draft(dict(state, booked=pick), user)
    if not booking or not booking.get("queue_id"):
        out.update(answer="I couldn't save that request. Please try again.", label="waiting for a time")
        return
    state.update(booked=pick, done=True, outcome="booked (pending approval)")
    out.update(booking=booking, label="booking requested: draft in the approval queue")


NOT_NOW_RX = re.compile(r"\b(just looking|no rush|not (?:right )?now|next year|maybe later)\b", re.I)

def setter_brain(state, text, lang, user):
    from . import llm
    st = dict(state or {}); st["fields"] = dict(st.get("fields") or {}); stage = int(st.get("stage", 0))
    translated = None
    if lang and lang != "en" and not STOP_RX.search(text):
        try: translated = translate.translate_query(lang, text)
        except llm.LLMError: translated = None
    if STOP_RX.search(text) or (translated and STOP_RX.search(translated)):
        if st.get("email"):
            from .areas import email_send
            email_send.run_suppress(None, {"emails": [st["email"]]}, {})
        st.update(done=True, outcome="opted out")
        reply = {"fr": "Bien compris. Au revoir.", "es": "Entendido. Hasta luego."}.get(lang, "Understood. Goodbye.")
        if lang and lang not in ("en", "es", "fr"):
            localized, ok = translate.translate_answer(lang, reply)
            if ok: reply = localized
        return {"answer": reply, "citations": [], "label": "opt-out respected", "stage": "opted out", "_state": st}
    if st.get("done"):
        return {"answer": "Thanks again. Goodbye.", "citations": [], "label": "call wrapped", "stage": "done", "_state": st}
    pick = None
    if stage < len(STEPS):
        key = ["opener", *[k for k, _ in STEPS]][stage]
        st["fields"][key] = text[:400]
        if stage < len(STEPS):
            nxt_key, line = STEPS[stage]
            st["stage"] = stage + 1
            reply = _setter_llm(line, st, text) if llm.available() else line
        label = f"qualifying: {nxt_key}"
    elif stage == len(STEPS):
        st["fields"]["decision"] = text[:400]
        if NOT_NOW_RX.search(st["fields"].get("timeline", "")):
            st["done"] = True; st["outcome"] = "nurture"
            reply = "Totally fair. You can book whenever it suits."
            label = "nurture (not ready yet)"
        else:
            st["slots"] = _slots()
            reply = ("Thanks, that's really clear. The best next step is a short call with the team. I have "
                     + " or ".join(s["label"] for s in st["slots"]) + ". Which works better?") if st["slots"] else "The best next step is a short call with the team; please suggest a time."
            st["stage"] = stage + 1; label = "offering two free slots"
    else:
        slots = st.get("slots") or []
        pick = _localized_pick(slots, text, translated)
        if not pick:
            reply = "No time selected. " + (" or ".join(s["label"] for s in slots) + ". Which time suits you?" if slots else "Please suggest another time.")
            label = "waiting for a time"
        else:
            reply = f"I've pencilled in {pick['label']} for approval. No invite has been sent."
            label = "time selected"
    if lang != "en":
        tr, ok = translate.translate_answer(lang, reply)
        if ok: reply = tr
    out = {"answer": reply, "citations": [], "label": label, "stage": label, "fields": st["fields"], "_state": st}
    if pick: out["_pending"] = pick
    return out

def _setter_llm(line, st, said):
    from . import llm
    try:
        out, _ = llm.chat("You are an AI appointment-setting assistant on a phone call for a business. You already said you're an AI. "
                          "Reply in ONE or TWO short spoken sentences: briefly acknowledge what the caller just said (no flattery, no promises, no income "
                          "or results claims, no prices, no pressure, never claim to be a person), then ask exactly this next question in your own words: "
                          f"\"{line}\". Return only the spoken reply.", f"Caller just said: {said[:600]}", max_tokens=120, temperature=0.4)
        out = (out or "").strip()
        return out if out and not [f for f in guardrails.scan(out) if f["group"] in ("claims", "pricing", "identity")] else line
    except Exception:
        return line

def _slots():
    from . import calendar_port
    return [{"start": s.start, "end": s.end, "tz": s.tz, "label": s.label, "calendarId": s.calendar_id, "demo": s.demo, "source": s.source}
            for s in calendar_port.free_slots(n=2)]

def _booking_draft(st, user):
    f, pick = st["fields"], st["booked"]
    body = (f"Booking request from the voice assistant.\n\nSlot: {pick['label']}\n\nWhat they said:\n"
            + "\n".join(f"- {k}: {v[:200]}" for k, v in f.items())
            + "\n\nApproving books the slot on the calendar adapter. No invite is sent before approval.")
    qid = db.enqueue(None, "voice_setter", "ghl-change", (pick.get("source") or "Calendar") + " (approval first)", "Caller", f"Book call: {pick['label']}", body,
                     {"slot": pick, "fields": f, "prospect_facing": False}, True)
    db.audit(user["username"], "voice_setter_booking_draft", f"queue:{qid}", pick["label"])
    return {"queue_id": qid, "slot": pick}

# ------------------------------------------------------------------ text-to-speech
def tts_status():
    from . import connections
    live = settings.get("live_voice_enabled", False) is True
    try: has = connections.has("voice")
    except Exception: has = False
    return {"engine": "provider stock voice" if (live and has) else "browser stock voice (speechSynthesis)", "live": bool(live and has),
            "gates": [] if (live and has) else [r for r, ok in (("owner switch live_voice_enabled is OFF", live), ("no voice provider key in this tenant's vault", has)) if not ok],
            "voice": "neutral stock voice; no cloned or imitated voice"}

def metrics(limit=200):
    init()
    rows = db.q("SELECT * FROM voice_metrics ORDER BY id DESC LIMIT ?", (limit,))
    def pct(xs, p):
        xs = sorted(x for x in xs if x is not None)
        return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None
    out = {"turns": len(rows), "stt": stt_status()}
    for k in ("stt_ms", "brain_ms", "total_ms"):
        xs = [r[k] for r in rows if r[k] and (k != "stt_ms" or r["source"] == "speech")]
        out[k] = {"p50": pct(xs, 50), "p95": pct(xs, 95), "n": len(xs)}
    return out
