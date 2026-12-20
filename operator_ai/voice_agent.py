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
MODES = {"coach": "Coach (talk through a decision or next step)", "setter": "Appointment setter (qualifies an inbound lead, offers a call)"}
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
    brand = settings.get("brand") or "the team"
    if mode == "setter":
        return (f"Hi, you're through to the assistant for {brand}. Just so you know, I'm an AI and this call is saved as a transcript. "
                "What made you reach out today?")
    return f"Hi, I'm the {brand} coaching assistant, an AI. This conversation is saved as a transcript. What would you like to work on today?"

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
    state = json.loads(a["state"] or "{}"); state["review_source"] = f"Voice session {sid}"; billed = int(state.get("billed_min") or 0)
    try:
        with usage.action("voice_minute"):   # the model tokens of this turn are cost-only; the call is billed per started minute
            if a["mode"] == "setter": out = setter_brain(state, text, lang, user)
            else: out = coach_brain(text, lang)
    except BaseException:
        if hid: credits.release(hid, "turn failed")
        raise
    new_state = out.pop("_state", state); new_state["billed_min"] = billed
    db.x("UPDATE voice_agent SET state=?, lang=? WHERE sid=?", (json.dumps(new_state), lang, sid))
    t2 = time.time()
    from . import voice_style as _vs   # owner instance: the product name "MBang AI" is not a names violation; client tenants unchanged
    flags = [f for f in guardrails.scan(_vs.brand_safe(out["answer"])) if f["group"] in SPOKEN_GROUPS]
    if flags:   # the guardrails screen every spoken line too; a flagged line is replaced, never said
        out["answer"] = "I'd rather not answer that one on a call. Please check with the team directly."; out["citations"] = []; out["label"] = "held by guardrails"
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
            "thinking": "One moment, checking the details…" if a["mode"] == "coach" else "", "quota": channels.voice_quota(user["username"]), "tts": tts_status()}

def end(sid, user):
    from . import channels
    _sess(sid, user)
    return channels.voice_end(sid, user)

# ------------------------------------------------------------------ coach brain (fast, cited, short enough to say)
def coach_brain(text, lang="en", form="voice"):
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
        msg = console.personality().get("no_answer_message") or "Good one to put to the team directly. I've flagged it so someone comes back to you on it."
        return {"answer": msg, "covered": "no", "citations": [], "label": "flagged for the team"}
    answer, covered, label = None, "partial", "Practical guidance"
    if ai:
        try:
            persona = tools.persona()
            shape = ("ON A VOICE CALL. Answer ONLY from the numbered SOURCES in 2-3 short spoken sentences (under 60 words), no lists, no markdown." if form == "voice" else
                     "in a chat message. Answer ONLY from the numbered SOURCES in 3-6 short sentences or up to 4 short bullets (under 140 words), plain text.")
            out, _ = _ai_call(lambda: llm.chat(persona + "\nYou are the coaching assistant " + shape + " Explain it as the programme's practical method in plain words: never name the "
                              "author of the material or any person, never say 'the lesson says'. Mark each claim with the ref of the source that supports it, e.g. [S2]: the refs are "
                              "checked internally and removed before the caller hears the answer, so every sentence must read cleanly without them and keep its own conditions, "
                              "exceptions, opt-outs and numbers in the words. "
                              "If the sources don't answer it, say exactly 'The course material doesn't cover that.' Never fill gaps from general knowledge. "
                              'Return JSON: {"covered": "yes|partial|no", "answer": "..."}',
                              f"QUESTION: {q}\n\nSOURCES:\n{tools.fmt_evidence(ev, 700)}", json_mode=True, max_tokens=260 if form == "voice" else 520, temperature=0.1), demo_ai)
            j = out if isinstance(out, dict) else json.loads(out); answer, covered, label = j.get("answer") or "", j.get("covered") or "partial", "Coaching guidance"
        except Exception:
            answer = None
    if not answer:
        # spoken lines must pass the same claims/identity/pricing screen as turn(): drop flagged quotes, keep the next clean ones
        picks = [x for x in (tools.extractive(q, ev, n=10) or []) if _sayable(x) and not [f for f in guardrails.scan(x) if f["group"] in SPOKEN_GROUPS]][:2]
        if not picks: return {"answer": "Good one to put to the team directly. I've flagged it so someone comes back to you on it.", "covered": "no", "citations": [], "label": "flagged for the team"}
        answer = " ".join(p.lstrip("- ").replace('"', "") for p in picks)
    if covered == "no" or answer.strip().lower().startswith("the course material doesn't cover"):
        gap = _gap(q, form)
        if gap: return gap
        return {"answer": "Good one to put to the team directly. I've flagged it so someone comes back to you on it.", "covered": "no", "citations": [], "label": "flagged for the team"}
    clean, used, _bad = tools.verify_citations(voice_style.depersonalise(answer), ev)
    from . import meaning_guard as _mg
    from .agents.coach import visible_refs as _visible_refs
    clean = _mg.preserve_final(answer, clean, rescrub=voice_style.depersonalise)   # Package 03: a stripped ref never takes its clause with it (guarded before any translation)
    if not _visible_refs(text): clean = _mg.strip_pointers(clean)   # source-free by default; `citations` below carry the provenance
    if lang != "en":
        try: tr, ok = _ai_call(lambda: translate.translate_answer(lang, clean), demo_ai) if ai else (clean, False)
        except Exception: tr, ok = clean, False
        clean = tr if ok else clean; label += f" · {'answered in ' + translate.NAMES.get(lang, lang) if ok else translate.NAMES.get(lang, lang) + ' detected; translation needs AI budget'}"
    cites = [{k: e[k] for k in ("ref", "title", "lines", "kind") if k in e} | ({"method": e["method"]} if e.get("method") else {}) for e in ev if e["ref"] in used]
    return {"answer": clean, "covered": covered, "citations": cites, "label": label}

def _gap(q, form):
    """Chat form, owner instance: a labelled best-practice answer when the lessons don't cover it (agents/coach.py BP_PROMPT).
    Voice calls and client tenants keep the plain not-covered line."""
    if form != "chat": return None
    from .agents import coach
    bp = coach._best_practice(q)
    return {"answer": bp, "covered": "no", "best_practice": True, "citations": [], "label": "General guidance"} if bp else None

# ------------------------------------------------------------------ setter brain (qualify > offer two real slots > booking draft)
STEPS = [("goal", "Got it. If we fast-forward ninety days and this has worked, what's different for you?"),
         ("situation", "And where are things right now? What are you doing at the moment to get there?"),
         ("obstacle", "What's been the main thing getting in the way so far?"),
         ("timeline", "How soon do you want this sorted: straight away, in the next few months, or are you just looking around?"),
         ("decision", "If it looks like a fit, is anyone else involved in the decision, or is it just you?")]
STOP_RX = re.compile(r"\b(?:no thanks|no thank you|do not ring|don[’']?t ring|remove my number|take me off (?:the|your) list|end (?:the|this) call|hang up)\b", re.I)
NOT_NOW_RX = re.compile(r"\b(just looking|no rush|not (?:right )?now|next year|maybe later)\b", re.I)


def _choice(text, slots):
    """Only an affirmative, single selection. 'Neither one', 'later?' and a shared weekday are not consent."""
    low = " ".join(text.lower().strip(" .!,").split())
    match = re.fullmatch(
        r"(?:(?:yes|ok|okay)[, ]+)?(?:(?:i(?:'ll| will) (?:take|do)|i(?:'d like| want| prefer)|please (?:book|pick)|book|choose|take) )?"
        r"(?:the )?(?:option |slot |number )?(first|1st|one|1|earlier|second|2nd|two|2|later)"
        r"(?: (?:one|slot|time|option))?(?: (?:is good|works|works best|is fine|sounds good|is perfect)(?: for me)?)?(?:,? (?:please|thanks))?", low)
    if match and len(slots) <= 2:
        word = match[1]
        if word in ("earlier", "later") and not re.search(r"\b(?:one|slot|time|option)\b", low):
            return None
        index = int(word in ("second", "2nd", "two", "2", "later"))
        return slots[index] if index < len(slots) else None
    if len(slots) == 1 and low in ("yes", "yes please", "that works", "that works for me"):
        return slots[0]
    labels = [s for s in slots if s.get("label") and s["label"].strip().lower() == low]
    return labels[0] if len(labels) == 1 else None


def _review(st, user, subject):
    # An internal note has no adapter, address or auto-send path. Don't quote an untrusted transcript.
    field = st.get("review_source") or "Conversation"
    label = (st.get("booked") or {}).get("label")
    body = (f"Requested time: {label}. " if label else "") + (
        "Please review the conversation and confirm the contact and their permission before following up. "
        "Acknowledging this note sends nothing and books nothing.")
    body = f"{field}. {body}"
    return db.enqueue(None, "setter_review", "internal-review", "Team review", "Workspace owner",
                      subject, body, {"prospect_facing": False, "review_only": True,
                      "source": st.get("review_source") or field, "requested_by": user.get("username")}, False)


def _withdraw(st):
    qid = st.pop("pending_id", None)
    if qid and db.xn("""UPDATE queue SET status='rejected', decided=?, decided_by='voice_setter', note='Caller withdrew the request'
                         WHERE id=? AND agent IN ('voice_setter','setter_review') AND status IN ('pending','blocked_guardrail')""",
                     (time.time(), qid)):
        db.audit("voice_setter", "withdrawn", f"queue:{qid}", "Caller withdrew the request")
    st["slots"] = []
    st["booked"] = None


def setter_brain(state, text, lang, user):
    from . import llm, dm_setter
    st = dict(state or {})
    st["fields"] = dict(st.get("fields") or {})
    stage = int(st.get("stage", 0))
    booking = None
    if STOP_RX.search(text) or dm_setter.STOP.search(text):
        _withdraw(st)
        st.update(done=True, outcome="opted out")
        reply, label = "Understood. I'll stop here.", "opt-out respected"
    elif st.get("done"):
        reply, label = "This conversation has ended. Thank you.", "call wrapped"
    elif dm_setter.HUMAN.search(text) or re.search(r"\b(?:speak|talk) (?:with|to) (?:the |your )?(?:team|staff|advisor|a rep)\b", text, re.I):
        st.update(done=True, outcome="human requested", slots=[])
        st["pending_id"] = _review(st, user, "A caller asked for a person")
        reply = ("I've left a request for the team to review. I can't transfer a live call here." if st["pending_id"]
                 else "I couldn't save that request. Please contact the team directly.")
        label = "human review requested" if st["pending_id"] else "human review unavailable"
    elif stage < len(STEPS):
        key = ["opener", *[k for k, _ in STEPS]][stage]
        st["fields"][key] = text[:400]
        nxt_key, line = STEPS[stage]
        st["stage"] = stage + 1
        reply = _setter_llm(line, st, text) if llm.available() else line
        label = f"qualifying: {nxt_key}"
    elif stage == len(STEPS) and NOT_NOW_RX.search(st["fields"].get("timeline", "")):
        st.update(done=True, outcome="nurture")
        reply = "That's fine. You can request a call whenever you're ready."
        label = "nurture (not ready yet)"
    else:
        slots = st.get("slots") or []
        pick = _choice(text, slots) if stage > len(STEPS) else None
        if stage == len(STEPS):
            st["fields"]["decision"] = text[:400]
        if pick and not _still_free(pick):
            slots, pick = [], None
        if not slots:
            try: slots = _slots()
            except Exception: slots = []
            st.update(slots=slots, stage=len(STEPS)+1)
            if slots:
                source = "For practice, I have " if slots[0].get("demo") else "The available times I found are "
                reply = source + " or ".join(s["label"] for s in slots) + (". Which works better?" if len(slots)>1 else ". Does that work?")
                label = "offering two free slots" if len(slots)>1 else "offering one free slot"
            else:
                reply, label = "I couldn't find an available time. Nothing is booked. We can check again or you can ask for a person.", "no times available"
        elif not pick:
            reply = ("Please say the first or second option, or ask for a person." if len(slots)>1 else
                     f"Does {slots[0]['label']} work for you?") + " Nothing is booked yet."
            label = "waiting for a time"
        else:
            st["booked"] = pick
            booking = _booking_draft(st, user)
            if booking and booking.get("queue_id"):
                st.update(done=True, outcome="requested", pending_id=booking["queue_id"])
                label = "booking requested: draft in the approval queue"
                reply = (f"I've pencilled in a practice request for {pick['label']}. No real appointment has been booked." if pick.get("demo")
                         else f"I've requested {pick['label']} for the team to review. It isn't confirmed yet.")
            else:
                booking, st["booked"] = None, None
                label, reply = "request not saved", "I couldn't save that request. Nothing is booked."
    if lang != "en":
        tr, ok = translate.translate_answer(lang, reply)
        if ok: reply = tr
    step = {"opt-out respected":"opted out", "call wrapped":"done"}.get(label, label)
    out = {"answer": reply, "citations": [], "label": label, "stage": step, "fields": st["fields"], "_state": st}
    if booking: out["booking"] = booking
    return out


def _still_free(pick):
    from . import calendar_port as cal
    try:
        a, slot = cal.for_tenant(), cal.as_slot(pick)
        return (slot.source == a.source_label() and slot.demo == a.demo
                and cal._parse(slot.start) > cal._now() and a.is_free(slot))
    except Exception:
        return False


def _setter_llm(line, st, said):
    from . import llm
    try:
        out, _ = llm.chat("You are an AI appointment-setting assistant on a phone call for a coaching programme. You already said you're an AI. "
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
    # A transcript is not a verified CRM contact. Never use the empty contact id for a real booking.
    if not pick.get("demo"):
        qid = _review(st, user, "Check a requested appointment time")
        return {"queue_id": qid, "slot": pick, "review_only": True}
    body = (f"Booking request from the AI voice setter (DEMO caller).\n\nSlot: {pick['label']}\n\nWhat they said:\n"
            + "\n".join(f"- {k}: {v[:200]}" for k, v in f.items())
            + "\n\nApproving records a practice booking only. Nobody is invited.")
    qid = db.enqueue(None, "voice_setter", "ghl-change", "Practice calendar", "DEMO caller", f"Book call: {pick['label']}", body,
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
