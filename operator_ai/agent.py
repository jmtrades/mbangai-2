"""Chat-first agent (agent-v1): one composer, the agent picks the tools itself, streams its steps and hands back finished work inline.

Loop per user message (background thread, events streamed over SSE and persisted on the assistant message):
  1. plan   - one JSON-mode model call picks tools from TOOLS (rules fallback: mbang.route_rules + intent regexes when the AI is off)
  2. act    - runs the existing capabilities (mbang builders, coach, reviewer, call review, edit, leads, Higgsfield, ads check),
              tailing each child Run's live trace as step cards
  3. answer - a short streamed wrap-up in the programme voice (scrubbed again before it is saved)
Hard rules kept here: nothing is ever sent (outward drafts only go to the approval queue), call review needs every party's consent,
no invented proof / income / scarcity in anything the agent says, buyer tenants never see the owner's or source authors' names,
the AI disclosure is always on, budgets are read and never changed."""
import os
import contextvars, json, re, threading, time, traceback
from . import db, llm, mbang, threads, tenancy, guardrails, voice_style
from .runtime import scrub, scrub_persona

SOURCE = "agent"
MAX_CALLS = 4
_BUS, _BL = {}, threading.Lock()   # assistant message id -> live event list (SSE reads this; DB copy is the fallback)

# ---------------- identity / safety ----------------
def client(): 
    try: return tenancy.is_client()
    except Exception: return True
def brand(): return "Operator" if client() else "MBang AI"
def disclosure():
    return ("Operator, an AI assistant trained on this workspace's material. Not a person." if client()
            else "MBang AI, an AI assistant built on MBang's method. Not MBang.")

SECRETISH = re.compile(r"\b(?:xai|sk|hf|pk|rk|ghp|gho|AKIA)[-_][A-Za-z0-9_\-]{12,}\b|\b[A-Za-z0-9]{32,}\b")
NAMES_CLIENT = re.compile(r"\bM[\s-]?Bang(?:'s)?\b|\bHaynes\b|\bFladlien\b|\bDevin\b", re.I)
SEND_NOW = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+|go ahead and\s+)?(?:send|email|dm|message|text|post|publish|launch|go live|push (?:it )?live|blast)\b", re.I)
WHO_ARE_YOU = re.compile(r"\b(?:are you|is this|am i (?:talking|speaking|chatting) (?:to|with))\b[^?.!\n]{0,30}\b(?:m[\s-]?bang|real|human|a person|a bot|an? ai|him|actually)\b|\bwho (?:are you|am i talking to)\b", re.I)
TESTI = re.compile(r"^\s*[\"\u201c][^\"\u201d]{3,240}[\"\u201d]\s*(?:[-\u2013\u2014~]|,)\s*[A-Z][\w.]*|\bchanged my (?:life|business)\b|\b(?:best|greatest) (?:investment|decision) I(?:'ve| have)? (?:ever )?made\b", re.I)
COACH_Q = re.compile(r"^\s*(?:how|why|what|when|should|is|do|does|which|where)\b", re.I)
SEND_INTENT = re.compile(r"\b(?:send|email|dm|message|text|post|publish|launch|go live|push live)\b[^.?!\n]{0,40}\b(?:it|this|them|that|to|out|now|the (?:email|dms?|messages?|ads?|campaign))\b", re.I)

_NET = [(re.compile(r"\bM[\s-]?Bang(?:'s)?\b", re.I), "the programme"), (re.compile(r"\b(?:Haynes|Fladlien|Devin)\b", re.I), "the author"),
        (re.compile(r"(?:/workspace/)?\b(?:course/)?(?:transcripts|sops)/[\w./-]+"), "built-in guide"), (re.compile(r"\bJunior's\b"), "the workspace owner's"),
        (re.compile(r"\bJunior\b"), "the workspace owner")]
def client_net(s):
    for rx, rep in _NET: s = rx.sub(rep, s)
    return s

def safe_obj(o):
    """Scrub every string inside a JSON-like structure (keeps the structure valid)."""
    if isinstance(o, str): return safe(o)
    if isinstance(o, dict): return {k: safe_obj(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [safe_obj(v) for v in o]
    if o is None or isinstance(o, (int, float, bool)): return o
    return safe(str(o))

def safe(text):
    """Every line the agent itself says passes the same claim scrubs as a deliverable, then the brand/white-label scrub."""
    t = re.sub(r"(xai-|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1[REDACTED]", text or "")   # same as llm.redact, without its 300-char cap (that's for error lines)
    k = os.environ.get("XAI_API_KEY", "")
    if k: t = t.replace(k, "[REDACTED]")
    t = SECRETISH.sub("[hidden]", t)
    t, _ = guardrails.redact_deceptive(t)
    t = "\n".join(l for l in t.split("\n") if not (mbang.PROMISE.search(l) or mbang.INCOME.search(l) or TESTI.search(l)) or "$50k-$100k" in l.replace("–", "-"))
    t = mbang._deoutcome(mbang._deproof(mbang._scrub_claims(mbang._deurge(t))))
    t = voice_style.depersonalise(t)
    t = re.sub(r"(^|\n\n)(?:Listen|Look|Right|Okay|So)[.,!:]\s+(\w)", lambda m: m.group(1) + m.group(2).upper(), t)
    t = re.sub(r"\s*\bLet's go[.!]*\s*$", "", t)
    if client():
        t = voice_style.brand_safe(t) if hasattr(voice_style, "brand_safe") else t
        t = client_net(NAMES_CLIENT.sub("the programme", scrub(t)))
        return t.strip()
    return scrub_persona(t).strip()

# ---------------- events ----------------
class Turn:
    def __init__(self, tid, mid, user):
        self.tid, self.mid, self.user, self.t0 = tid, mid, user, time.time()
        self.events, self.text, self.done = [], "", False
        self.deliverables, self.last_save = [], 0.0
        with _BL: _BUS[mid] = self

    def emit(self, ev, save=True):
        ev = {**ev, "ts": round(time.time() - self.t0, 2)}
        if ev.get("t") != "delta": ev["at"] = len(self.text)   # where it sits in the reply text, so the UI can interleave cards and prose
        if ev.get("t") == "delta": self.text += ev["text"]
        self.events.append(ev)
        if save and (ev.get("t") != "delta" or time.time() - self.last_save > 1.5): self.persist()
        return ev

    def step(self, sid, **kw):
        """Upsert a step card: the latest event for a step id wins on the client."""
        return self.emit({"t": "step", "id": sid, **kw})

    def persist(self, status="running"):
        self.last_save = time.time()
        evs = [e for e in self.events if e.get("t") != "delta"]
        db.x("UPDATE messages SET text=?, meta=? WHERE id=?", (self.text[:20000], json.dumps({"agent": 1, "status": status, "events": evs,
             "deliverables": self.deliverables, "ms": int((time.time() - self.t0) * 1000)}, default=str)[:400000], self.mid))

    def say(self, text, pace=True):
        """Show a short line as a stream (pacing only; the words are already final)."""
        if not text: return
        if self.text and not self.text.endswith("\n\n"): self.emit({"t": "delta", "text": "\n\n"}, save=False)
        parts = re.findall(r"\S+\s*", text)
        for i in range(0, len(parts), 3):
            self.emit({"t": "delta", "text": "".join(parts[i:i + 3])}, save=False)
            if pace: time.sleep(0.018)
        self.persist()

    def stream(self, system, user, fallback, max_tokens=500):
        if self.text and not self.text.endswith("\n\n"): self.emit({"t": "delta", "text": "\n\n"}, save=False)
        got = ""
        try:
            for piece in llm.stream(system, user, max_tokens=max_tokens):
                got += piece; self.emit({"t": "delta", "text": piece})
        except llm.LLMError:
            if not got: self.say(fallback); return fallback
        return got

    def finish(self, status="done"):
        start = self.text
        self.text = safe(self.text)
        if self.text != start: self.emit({"t": "final_text", "text": self.text, "orig": len(start)})
        self.emit({"t": "done", "ms": int((time.time() - self.t0) * 1000)}, save=False)
        self.done = True; self.persist(status)

def live(mid):
    with _BL: return _BUS.get(mid)

# ---------------- tools ----------------
def _skills_menu():
    return "\n".join(f"  - {s['key']}: {s['title']} ({s.get('makes', '')})" for s in mbang.SKILLS)

def tool_doc(owner):
    return f"""TOOLS (pick in order, max {MAX_CALLS}):
- build: build a finished deliverable with one skill. args: skill (one key below), request (the user's ask rewritten as a clear brief, keep their details)
{_skills_menu()}
  webinar = full webinar deck + slides file + scripts; ads = full ad package (hooks, scripts, image/video briefs); fulfilment/client_plan = client delivery plan;
  outreach = cold outreach drafts (go to the approval queue, never sent); optimise = find the bottleneck in their numbers.
- coach: answer a how/why/what question from the programme's lessons with citations. args: question
- review_work: score and fix an ad, funnel/landing page, VSL script, email or webinar script the user pasted or linked. args: kind (ad|vsl|landing|email|webinar|auto)
- review_call: review a sales call transcript the user pasted. args: parties [{{name, role}}], consent_confirmed (true ONLY if the user clearly said every person on the call agreed to it being recorded and reviewed)
- edit: change the latest deliverable in this chat (follow-ups like "make the hook punchier", "shorter", "add a guarantee section"). args: instruction
- creative: generate one ad image or short video on Higgsfield. args: kind (image|video), prompt, aspect (1:1|9:16|16:9)
- ads_check: read-only practice check of the DEMO ad account against the course ad rules (never a real account). args: none
{"- find_leads: rank the saved list of verified public prospects (DEMO data, never contacted) for a niche. args: query" if owner else ""}"""

def _hist(tid, limit=10):
    if not tid: return []
    rows = db.q("SELECT role, text, meta FROM messages WHERE thread_id=? ORDER BY id DESC LIMIT ?", (tid, limit))[::-1]
    out = []
    for r in rows:
        m = json.loads(r["meta"] or "{}"); d = m.get("deliverables") or []
        out.append({"role": r["role"], "text": r["text"] or "", "deliverables": d, "meta": m})
    return out

def _latest_deliverable(tid):
    for h in reversed(_hist(tid, 40)):
        if h["deliverables"]: return h["deliverables"][-1]
    return None

def _pasted(tid, min_words):
    """The longest recent user message with enough words (a transcript / asset pasted earlier in the thread counts)."""
    best = ""
    for h in reversed(_hist(tid, 8)):
        if h["role"] == "user" and len(h["text"].split()) >= min_words and len(h["text"]) > len(best): best = h["text"]
    return best

URL = re.compile(r"https?://[^\s)>\]]+")
CONSENT_YES = re.compile(r"\b(?:both|everyone|every(?:one|body)|all (?:of us|parties|three|two)|they|he|she|the prospect)\b[^.?!\n]{0,40}\b(?:agreed|consented|gave (?:their |his |her )?consent|said yes|okayed)\b"
                         r"|\bconsent(?:ed)?\b[^.?!\n]{0,30}\b(?:given|recorded|on the recording|from (?:everyone|both|all))\b|\bagreed to (?:be(?:ing)? )?record", re.I)
EDIT_INTENT = re.compile(r"^\s*(?:make|change|rewrite|shorten|tighten|cut|add|remove|swap|redo|tweak|fix|give it|turn|punch|use a|more|less|can you make|now make)\b|\b(?:punchier|shorter|longer|snappier|the hook|that hook|the headline|the cta|the close|the opener|section \d|slide \d)\b", re.I)
QUESTIONY = re.compile(r"\?\s*$|^\s*(?:how|why|what|when|should|can|do|does|is|which|where)\b", re.I)
REVIEW_INTENT = re.compile(r"\b(?:review|critique|score|rate|audit|tear down|feedback on|check)\b", re.I)
CALL_INTENT = re.compile(r"\b(?:sales call|discovery call|closing call|call transcript|my call|this call|the call|call recording)\b", re.I)
LEADS_INTENT = re.compile(r"\b(?:find|get|pull|give me)\b[^.?!\n]{0,20}\b(?:\d+\s+)?(?:leads|prospects)\b", re.I)
CREATIVE_INTENT = re.compile(r"\b(?:generate|make|create)\b[^.?!\n]{0,25}\b(?:image|picture|photo|video|creative)s?\b", re.I)

def plan_rules(text, tid, owner):
    t = text or ""
    if CALL_INTENT.search(t) and (REVIEW_INTENT.search(t) or len(t.split()) > 120):
        return {"action": "tools", "calls": [{"tool": "review_call", "parties": [], "consent_confirmed": bool(CONSENT_YES.search(t))}]}
    if REVIEW_INTENT.search(t) and (URL.search(t) or len(t.split()) >= 25):
        return {"action": "tools", "calls": [{"tool": "review_work", "kind": "auto"}]}
    if _latest_deliverable(tid) and EDIT_INTENT.search(t) and not mbang.route_rules(t)[0][:1] == ["webinar"] and len(t.split()) < 60:
        return {"action": "tools", "calls": [{"tool": "edit", "instruction": t}]}
    if owner and LEADS_INTENT.search(t): return {"action": "tools", "calls": [{"tool": "find_leads", "query": t}, {"tool": "build", "skill": "outreach", "request": t}]}
    if CREATIVE_INTENT.search(t) and not re.search(r"\bads?\b|package", t, re.I):
        return {"action": "tools", "calls": [{"tool": "creative", "kind": "video" if re.search(r"video", t, re.I) else "image", "prompt": t, "aspect": "1:1"}]}
    ks, how = mbang.route_rules(t)
    if COACH_Q.search(t) and ks != ["optimise"]: return {"action": "tools", "calls": [{"tool": "coach", "question": t}]}
    if ks: return {"action": "tools", "calls": [{"tool": "build", "skill": k, "request": t} for k in ks[:MAX_CALLS]]}
    if QUESTIONY.search(t): return {"action": "tools", "calls": [{"tool": "coach", "question": t}]}
    return {"action": "clarify", "question": "What do you want me to build or fix first?",
            "options": ["Build my webinar", "Make me ads", "Review my sales call", "Plan my client fulfilment", "Find my bottleneck"]}

def _ident():
    """The planner's short identity block (the full persona is used for the written answers; this keeps the routing call fast)."""
    from . import voice_style
    who = (f"You are {brand()}, an AI assistant trained on this business's own material. You are not a person." if client() else
           f"You are {brand()}, an AI assistant built on MBang's method (his lessons, SOPs and call recordings). Not MBang: never claim to be him, "
           "never speak in the first person about his life, clients, money or results, never invent quotes.")
    return who + " Never claim to be any real person. No income claims, guarantees, invented testimonials, proof or scarcity.\n" + voice_style.GUARD

def _system(owner):
    return (_ident() + f"""

You are the chat-first agent inside {brand()}. You decide which tool to run for the user's message, and you speak in short, natural lines:
operator-to-operator, direct, 'you' not 'one', British spelling, no corporate filler, no emoji, never 'As an AI'. You always disclose you are an AI if asked.
Never say anything was sent, posted or launched: outward messages are drafts in the approval queue until the user approves them.
Never invent results, testimonials, income figures, client names or scarcity.
Ask a clarifying question ONLY when the job truly can't start (e.g. a call review with no transcript, or no idea what the business sells AND no profile).
If the profile already says what they sell, just build it. Prefer doing over asking.
Routing rules: any question about HOW to do something in their business (sales, offers, ads, objections, hiring, pricing, fulfilment, mindset) -> the coach tool,
so the answer is grounded in the method; never answer those yourself with "reply". Use "reply" only for greetings, thanks, small talk, and what-can-you-do.
"thanks", "cheers", "nice", "perfect" and similar -> reply, never a build. A change to something already built in this chat ("make the hook punchier",
"shorter", "change the CTA") -> edit. Pasted copy with "review"/"score"/"feedback" -> review_work; a sales call transcript -> review_call.
"Bottleneck", "what should I fix", "where am I leaking" -> build skill "optimise" straight away (it works from the profile and lists the numbers to check); don't ask for numbers first.
{tool_doc(owner)}

Return JSON only:
{{"say": "1-2 short lines before you start (what you're about to do, in plain words; '' if replying directly)",
  "action": "tools" | "clarify" | "reply",
  "calls": [{{"tool": "...", ...args}}],
  "question": "one short question (clarify only)", "options": ["2-4 short quick replies (clarify only)"],
  "reply": "your full answer (reply only: greetings, thanks, what-can-you-do, simple chat)"}}""")

FAST_BUILD = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:build|make|write|create|draft|plan|put together|give me)\b", re.I)

YES = re.compile(r"^\s*(?:yes|yep|yeah|yup|correct|they did|we did|both did|everyone did|all did|confirmed|it's fine|they agreed|everyone agreed)\b", re.I)
NO = re.compile(r"^\s*(?:no|nope|not yet|they didn't|not sure|i don't know|don't know)\b", re.I)
def _awaiting_consent(tid):
    for h in reversed(_hist(tid, 4)):
        if h["role"] != "assistant" or h["meta"].get("status") == "running": continue
        evs = (h.get("meta") or {}).get("events") or []
        return any(e.get("t") == "step" and e.get("label") == "Consent check" and e.get("status") == "blocked" for e in evs)
    return False

def plan(text, tid, user):
    owner = user.get("role") == "owner" and not client()
    if tid and _awaiting_consent(tid):
        if YES.search(text or "") or CONSENT_YES.search(text or ""):
            return {"action": "tools", "calls": [{"tool": "review_call", "parties": [], "consent_confirmed": True, "consent_answer": True}]}, "consent"
        if NO.search(text or ""):
            return {"action": "reply", "reply": "No problem. Nothing was scored or stored. Get everyone's OK on the recording first, then paste it back here and I'll review it."}, "consent"
    if FAST_BUILD.search(text or "") and len(text.split()) <= 12 and not _latest_deliverable(tid) and not URL.search(text):
        ks, _ = mbang.route_rules(text)
        if ks and not (owner and LEADS_INTENT.search(text)):
            names = " and ".join(mbang.BY[k]["title"].lower() for k in ks[:2])
            return {"action": "tools", "say": f"On it. Building your {names} from your profile now.", "calls": [{"tool": "build", "skill": k, "request": text} for k in ks[:2]]}, "fast"
    if not (llm.available() or llm._proxied()): return plan_rules(text, tid, owner), "rules"
    hist = _hist(tid, 9)[:-1]
    convo = "\n".join(f"{h['role'].upper()}: {h['text'][:600]}" + (f"  [built: {', '.join(d['title'] for d in h['deliverables'])}]" if h["deliverables"] else "") for h in hist[-8:])
    ctx = mbang._context(user["username"]) or "(no profile saved yet)"
    try:
        out, _ = llm.chat(_system(owner), f"PROFILE: {ctx}\n\nCONVERSATION SO FAR:\n{convo or '(new chat)'}\n\nNEW MESSAGE:\n{text[:6000]}",
                          json_mode=True, max_tokens=700, temperature=0.2)
        if not isinstance(out, dict) or out.get("action") not in ("tools", "clarify", "reply"): raise llm.LLMError("bad plan")
        calls = [c for c in (out.get("calls") or []) if isinstance(c, dict) and c.get("tool") in TOOLS and (owner or c.get("tool") != "find_leads")]
        for c in calls:
            if c["tool"] == "build" and c.get("skill") not in mbang.BY: c["skill"] = (mbang.route_rules(text)[0] or ["offer"])[0]
        out["calls"] = calls[:MAX_CALLS]
        if out["action"] == "tools" and not out["calls"]: return plan_rules(text, tid, owner), "rules"
        return out, "ai"
    except llm.LLMError:
        return plan_rules(text, tid, owner), "rules"

def _tail(turn, sid, label, fn, *a, **kw):
    """Run a capability that writes a runtime.Run, mirroring its live plan/notes into the step card."""
    box, res = {}, {}
    def started(rid): box["rid"] = rid
    ctx = contextvars.copy_context()
    def target():
        try: res["v"] = fn(*a, _started=started, **kw)
        except Exception as e: res["e"] = e
    th = threading.Thread(target=ctx.run, args=(target,), daemon=True); th.start()
    last, t0 = None, time.time()
    while th.is_alive():
        th.join(0.6)
        if "rid" not in box: continue
        try:
            row = db.q("SELECT trace FROM runs WHERE id=?", (box["rid"],), one=True)
            tr = json.loads(row["trace"] or "{}") if row else {}
        except Exception: continue
        planv = [{"step": safe(p.get("step", ""))[:120], "status": p.get("status", "todo")} for p in tr.get("plan", [])]
        notes = [safe(str(n))[:160] for n in tr.get("notes", [])][-5:]
        sig = json.dumps([planv, notes])
        if sig != last:
            last = sig; turn.step(sid, label=label, status="running", sub=planv, notes=notes, secs=round(time.time() - t0, 1))
    if "e" in res: raise res["e"]
    return res["v"], box.get("rid")

def _dl(did, owner_filter):
    d = mbang.deliverable(did, owner_filter); m = d.get("meta") or {}
    return {"id": d["id"], "skill": d["skill"], "skill_title": d.get("skill_title", d["skill"]), "title": d["title"], "stage": d.get("stage", ""),
            "deck": bool((m.get("deck") or {}).get("pptx")), "deck_slides": (m.get("deck") or {}).get("slides"), "deck_html": bool((m.get("deck") or {}).get("html")),
            "ads": bool(m.get("ad_package") or m.get("ads")), "seconds": m.get("seconds"), "queued": len(m.get("queued") or []),
            "full_build": bool(m.get("full_build")), "practice": bool(m.get("practice_build")), "edited_from": m.get("edited_from"),
            "chars": len(d.get("markdown") or ""), "preview": (d.get("markdown") or "")[:1400]}

def _ownf(user): return None if user.get("role") in ("owner", "coach") else user["username"]

def t_build(turn, sid, c, user):
    sk = c["skill"]; title = mbang.BY[sk]["title"]
    req = scrub(str(c.get("request") or "").strip())[:1900] or turn.user_text
    out, rid = _tail(turn, sid, f"Building: {title}", mbang.run, req, {"username": user["username"], "role": user["role"]}, [sk])
    dls = []
    for d in out.get("deliverables") or []:
        x = _dl(d["id"], _ownf(user)); dls.append(x); turn.deliverables.append(x)
        turn.emit({"t": "deliverable", **x})
    q = sum(len(d.get("queued") or []) if isinstance(d.get("queued"), list) else int(bool(d.get("queued"))) for d in out.get("deliverables") or [])
    if q: turn.emit({"t": "card", "kind": "queue", "count": q, "text": f"{q} draft{'s' if q != 1 else ''} waiting in your approval queue. Nothing has been sent."})
    turn.step(sid, label=f"Built: {title}", status="done", run_id=rid, secs=round(time.time() - turn.t0, 1))
    return {"tool": "build", "skill": sk, "title": title, "deliverables": [{"title": d["title"], "preview": d["preview"][:900]} for d in dls], "queued": q, "ai": out.get("ai")}

def t_coach(turn, sid, c, user):
    from .agents import coach
    q = scrub(str(c.get("question") or turn.user_text))[:1500]
    hist = [{"role": "student" if h["role"] == "user" else "coach", "text": h["text"][:900]} for h in _hist(turn.tid, 6)[:-1] if h["text"]]
    out, rid = _tail(turn, sid, "Checking the programme's lessons", coach.run, q, hist, user["username"], no_budget=llm.budget_zero())
    ans = safe(out.get("answer") or "")
    cites = [{k: e.get(k) for k in ("ref", "title", "file", "lines", "quote", "method", "kind")} for e in (out.get("citations") or [])][:8]
    turn.step(sid, label="Answered from the lessons", status="done", run_id=rid, detail=f"{len(cites)} sources")
    turn.say(ans)
    if cites: turn.emit({"t": "card", "kind": "sources", "items": cites, "covered": out.get("covered")})
    return {"tool": "coach", "answered": True, "covered": out.get("covered"), "final": True}

def t_review_work(turn, sid, c, user):
    from .agents import reviewer
    from . import workspace
    text = turn.user_text if len(turn.user_text.split()) >= 25 else _pasted(turn.tid, 25)
    m = URL.search(turn.user_text)
    if m and len(re.sub(URL, "", turn.user_text).split()) < 25:
        turn.step(sid, label="Reading the page", status="running")
        try:
            r = workspace.t_web_read(m.group(0), full=True); text = f"{r.get('title', '')}\n\n{r.get('text', '')}"[:12000]
        except PermissionError:
            turn.step(sid, label="Couldn't read the link", status="blocked", detail="Live link reading is switched off in this workspace")
            turn.say("Live link reading is switched off in this workspace, so I can't open that page. Paste the copy (or the script) here and I'll tear it apart line by line.")
            return {"tool": "review_work", "blocked": "link_off", "final": True}
        except Exception as e:
            turn.step(sid, label="Couldn't read the link", status="blocked", detail=safe(str(e))[:140])
            turn.say("I couldn't open that link. Paste the copy here and I'll review it straight away.")
            return {"tool": "review_work", "blocked": "link_error", "final": True}
    if len((text or "").split()) < 15:
        turn.question("Paste the ad, page copy or script you want reviewed (the words, not a screenshot) and I'll score it and rewrite the weak lines.", [])
        return {"tool": "review_work", "needs": "text", "final": True}
    kind = c.get("kind") if c.get("kind") in ("ad", "vsl", "landing", "email", "webinar") else "auto"
    out, rid = _tail(turn, sid, "Reviewing against the programme rubric", reviewer.run, text[:12000], kind, user["username"])
    deep = out.get("deep") or {}
    card = {"t": "card", "kind": "review", "score": out.get("score"), "type_label": out.get("type_label"), "summary": safe(out.get("summary", "")),
            "top_fixes": [safe(str(f)) for f in (out.get("top_fixes") or [])][:4], "rewrite": safe(out.get("rewrite") or ""),
            "criteria": [{"label": x["label"], "score": x["score"], "fix": safe(x.get("fix", ""))[:400]} for x in out.get("criteria") or []][:8],
            "verdict": safe(str(deep.get("verdict") or ""))[:600], "deep_rewrite": safe(str(deep.get("rewrite") or ""))[:6000],
            "evidence": [{k: e.get(k) for k in ("ref", "title", "file", "lines", "quote")} for e in (out.get("evidence") or [])][:6]}
    turn.emit(card)
    turn.step(sid, label=f"Reviewed: {out.get('type_label', 'asset')} scored {out.get('score')}/100", status="done", run_id=rid)
    return {"tool": "review_work", "score": out.get("score"), "type": out.get("type_label"), "summary": card["summary"], "top_fixes": card["top_fixes"][:3]}

def t_review_call(turn, sid, c, user):
    from . import call_review
    tr = turn.user_text if len(turn.user_text.split()) >= 80 else _pasted(turn.tid, 80)
    if not tr:
        turn.step(sid, label="Waiting for the transcript", status="blocked")
        turn.question("Paste the call transcript here (80+ words, speaker labels help). And tell me: did everyone on the call agree to it being recorded and reviewed?", [])
        return {"tool": "review_call", "needs": "transcript", "final": True}
    said = " ".join(h["text"] for h in _hist(turn.tid, 6) if h["role"] == "user")
    if not (c.get("consent_confirmed") is True and (CONSENT_YES.search(said) or (c.get("consent_answer") and YES.search(turn.user_text)))) and not CONSENT_YES.search(turn.user_text):
        turn.step(sid, label="Consent check", status="blocked", detail="Nothing is scored or stored until every person on the call has agreed")
        turn.question("Before I touch it: did everyone on this call agree to it being recorded and reviewed? Nothing gets scored or stored until they have.",
                      ["Yes, everyone agreed on the recording", "Not yet"])
        return {"tool": "review_call", "needs": "consent", "final": True}
    names = [p for p in (c.get("parties") or []) if isinstance(p, dict) and str(p.get("name") or "").strip()]
    if len(names) < 2: names = [{"name": "Rep", "role": "rep"}, {"name": "Prospect", "role": "prospect"}]
    method = "written" if re.search(r"\bwritten|in writing\b", said, re.I) else "form" if re.search(r"\bform\b", said, re.I) else "verbal_on_recording"
    at = time.strftime("%Y-%m-%dT%H:%M")
    turn.step(sid, label="Recording consent", status="running")
    cid = call_review.record_consent(f"Agent chat call {time.strftime('%d %b %H:%M')}", [{"name": str(p["name"])[:60], "role": str(p.get("role") or "party")[:30], "consented": True, "method": method, "at": at} for p in names[:6]],
                                     user["username"], note="confirmed by the user in the agent chat")
    turn.step(sid, label="Reviewing the call (scorecard, leak, rewritten lines)", status="running", detail=f"consent #{cid} recorded for {len(names)} people")
    rep = next((p["name"] for p in names if str(p.get("role", "")).lower() in ("rep", "closer", "setter", "me")), names[0]["name"])
    res = call_review.review(cid, rep, user["username"], transcript=tr, demo=bool(db.is_demo_db()))
    deep = res.get("deep") or {}
    turn.emit({"t": "card", "kind": "call", "overall": res.get("overall"), "call_id": res.get("call_id"),
               "leak": {"label": safe((res.get("biggest_leak") or {}).get("label", "")), "why": safe((res.get("biggest_leak") or {}).get("why", ""))[:500]} if res.get("biggest_leak") else None,
               "stages": [{"label": s.get("label"), "score": s.get("score")} for s in (res.get("stages") or [])][:10],
               "deep": safe_obj(deep) if deep else None, "consent": {"id": cid, "parties": [p["name"] for p in names]}})
    turn.step(sid, label=f"Call reviewed: {res.get('overall')}/10", status="done", detail=f"consent #{cid}")
    return {"tool": "review_call", "overall": res.get("overall"), "leak": (res.get("biggest_leak") or {}).get("label"), "deep_summary": str(deep.get("verdict") or deep.get("summary") or "")[:600]}

def t_edit(turn, sid, c, user):
    d0 = _latest_deliverable(turn.tid)
    if not d0:
        turn.question("Which piece do you want me to change? Build it here first (e.g. 'build my webinar') and I'll edit it in this chat.", [])
        return {"tool": "edit", "needs": "deliverable", "final": True}
    d = mbang.deliverable(d0["id"], _ownf(user)); md = d["markdown"] or ""
    instr = scrub(str(c.get("instruction") or turn.user_text))[:800]
    turn.step(sid, label=f"Editing: {d['title']}", status="running")
    from . import tools as T
    try:
        out, _ = llm.chat(T.persona("copy") + "\nYou edit an existing deliverable. Apply the instruction with the smallest set of exact text replacements. "
                          "Keep headings, structure, [S#] citations and placeholders. Never add results, testimonials, income figures, guarantees or scarcity. "
                          "Return JSON {\"edits\":[{\"find\":\"exact substring copied from the document\",\"replace\":\"new text\"}],\"summary\":\"one line: what changed\"}. Max 12 edits.",
                          f"INSTRUCTION: {instr}\n\nDOCUMENT:\n{md[:30000]}", json_mode=True, max_tokens=2500, temperature=0.4)
    except llm.LLMError:
        turn.step(sid, label="Edit needs the AI", status="blocked")
        turn.say("Edits need the AI and it's off for this workspace right now, so nothing changed. The original is still there with its downloads.")
        return {"tool": "edit", "blocked": "ai_off", "final": True}
    new, changes = md, []
    for e in (out.get("edits") or [])[:12]:
        f, r = str(e.get("find") or ""), str(e.get("replace") or "")
        if f and f in new and f != r:
            new = new.replace(f, r, 1); changes.append({"before": safe(f)[:400], "after": safe(r)[:400]})
    if not changes:
        turn.step(sid, label="No change applied", status="blocked")
        turn.say("I couldn't place that change cleanly. Tell me which section or line (e.g. 'the hook in slide 1') and I'll do it.")
        return {"tool": "edit", "blocked": "no_match", "final": True}
    new = _clean_keep_refs(new, d["skill"])
    meta = dict(d.get("meta") or {}); meta.update(edited_from=d["id"], edit=instr, ai=True, seconds=round(time.time() - turn.t0, 1))
    meta.pop("deck", None)
    pm = re.search(r"\s*\(edit (\d+)\)$", d["title"]); title = d["title"][:pm.start()] if pm else d["title"]; n = int(pm.group(1)) + 1 if pm else 1
    nid = mbang.save(user["username"], d["skill"], f"{title} (edit {n})", d.get("request") or instr, new, d.get("sources") or [], meta, None, bool(db.is_demo_db()))
    x = _dl(nid, _ownf(user)); turn.deliverables.append(x)
    turn.emit({"t": "edit", "changes": changes[:8], "summary": safe(str(out.get("summary") or ""))[:300]})
    turn.emit({"t": "deliverable", **x})
    turn.step(sid, label=f"Edited: {len(changes)} change{'s' if len(changes) != 1 else ''}", status="done")
    return {"tool": "edit", "changes": changes[:4], "summary": out.get("summary"), "title": x["title"]}

def _clean_keep_refs(t, skill):
    t = guardrails.strip_invented_results(t)
    t, _ = guardrails.redact_deceptive(t)
    t = "\n".join(l for l in t.split("\n") if not (mbang.PROMISE.search(l) or mbang.INCOME.search(l)) or l.lstrip().startswith(">"))
    t = mbang._deoutcome(mbang._deproof(mbang._scrub_claims(mbang._deurge(t))))
    if skill == "ads": t = mbang._de_before_after(t)
    return (scrub(t) if client() else scrub_persona(t)).strip()

def t_creative(turn, sid, c, user):
    from . import creative_jobs
    kind = "video" if c.get("kind") == "video" else "image"
    prompt = mbang._de_before_after(scrub(str(c.get("prompt") or turn.user_text)))[:800]
    turn.step(sid, label=f"Generating an ad {kind} on Higgsfield", status="running")
    j = creative_jobs.start(kind, c.get("aspect"), prompt, user=user["username"])
    turn.emit({"t": "card", "kind": "creative", "job": j})
    st = (j or {}).get("status")
    if st in ("needs_key", "cap", "busy"):
        turn.step(sid, label="Generation not started", status="blocked", detail=(j or {}).get("message", "")[:200])
        return {"tool": "creative", "status": st, "message": (j or {}).get("message")}
    t0 = time.time()
    while time.time() - t0 < (90 if kind == "image" else 30):
        time.sleep(3); j = creative_jobs.get(j["id"]) or j
        turn.emit({"t": "card", "kind": "creative", "job": j}, save=False)
        if j.get("status") not in ("queued", "generating", "checking"): break
    st = j.get("status"); msg = j.get("message") or ""
    nocred = bool(re.search(r"credit|402|insufficient|balance", json.dumps(j), re.I))
    turn.step(sid, label=("Ad " + kind + " ready" if st == "done" else "Higgsfield has no credits" if nocred else "Still generating" if st in ("queued", "generating", "checking") else "Generation didn't pass"),
              status="done" if st == "done" else "running" if st in ("queued", "generating", "checking") else "blocked", detail=msg[:200])
    return {"tool": "creative", "status": "no_credits" if nocred else st, "message": msg}

def t_ads_check(turn, sid, c, user):
    from .agents import ads_ops
    out, rid = _tail(turn, sid, "Checking the DEMO ad account (read-only)", ads_ops.run, None, scrub(turn.user_text)[:500], "diagnose")
    turn.emit({"t": "card", "kind": "ads_check", "diagnosis": safe(str(out.get("diagnosis") or ""))[:4000],
               "creatives": safe_obj(out.get("creatives") or [])[:3], "label": "DEMO ad account, read-only. No real account touched."})
    turn.step(sid, label="Ad account checked (DEMO, read-only)", status="done", run_id=rid)
    return {"tool": "ads_check", "diagnosis": str(out.get("diagnosis") or "")[:800]}

def t_find_leads(turn, sid, c, user):
    from . import prospect_scan
    turn.step(sid, label="Ranking verified public prospects", status="running")
    rows, gen = prospect_scan.match(str(c.get("query") or turn.user_text), n=20)
    keep = ("name", "handle", "platform", "niche", "offer", "url", "followers", "fit", "verified_status")
    items = [{k: r.get(k) for k in keep if r.get(k) is not None} for r in rows]
    turn.emit({"t": "card", "kind": "leads", "items": items, "label": prospect_scan.LABEL, "generated": gen})
    turn.step(sid, label=f"{len(items)} prospects ranked", status="done", detail=prospect_scan.LABEL)
    return {"tool": "find_leads", "count": len(items), "label": prospect_scan.LABEL}

TOOLS = {"build": t_build, "coach": t_coach, "review_work": t_review_work, "review_call": t_review_call, "edit": t_edit,
         "creative": t_creative, "ads_check": t_ads_check, "find_leads": t_find_leads}
LABELS = {"build": "Build", "coach": "Lessons", "review_work": "Review", "review_call": "Call review", "edit": "Edit", "creative": "Higgsfield",
          "ads_check": "Ad account", "find_leads": "Leads"}

def _question(self, text, options):
    self.say(text); self.emit({"t": "question", "text": safe(text), "options": [safe(o)[:60] for o in options][:4]})
Turn.question = _question

# ---------------- the turn ----------------
def run_turn(tid, mid, user, text):
    turn = live(mid) or Turn(tid, mid, user); turn.user_text = text
    try:
        turn.emit({"t": "status", "text": "Reading your request"})
        if voice_style.is_identity_question(text) or WHO_ARE_YOU.search(text):
            turn.say("Straight up: I'm MBang AI, an AI assistant built on MBang's method. I'm not him, and I'm not a person. I learn from his lessons, SOPs and "
                     "call breakdowns, and I cite the lesson when I use one. Nothing I write goes out without your approval. What do you want built first?"
                     if not client() else disclosure() + " Nothing I write goes out without your approval. What do you want built first?"); return turn.finish()
        if SEND_NOW.search(text) or (SEND_INTENT.search(text) and not mbang.route_rules(text)[0]):
            turn.say("I don't send or post anything. Everything outward sits in your approval queue as a draft until you approve it there yourself. "
                     "Want me to tighten the draft first?"); return turn.finish()
        p, how = plan(text, tid, user)
        turn.emit({"t": "plan", "how": how, "tools": [LABELS.get(c["tool"], c["tool"]) for c in p.get("calls") or []]})
        if p.get("say") and p["action"] == "tools" and not all(c.get("tool") == "coach" for c in p.get("calls") or []) \
                and not any(c.get("tool") == "review_call" for c in p.get("calls") or []): turn.say(safe(str(p["say"]))[:400])
        if p["action"] == "reply":
            turn.say(safe(str(p.get("reply") or "Tell me what you want built and I'll get on it.")))
            return turn.finish()
        if p["action"] == "clarify":
            turn.question(str(p.get("question") or "What do you want me to build first?"), [str(o) for o in (p.get("options") or [])][:4])
            return turn.finish()
        results = []
        for i, c in enumerate(p.get("calls") or []):
            sid = f"s{i + 1}"
            turn.step(sid, label=LABELS.get(c["tool"], c["tool"]), tool=c["tool"], status="running")
            try:
                r = TOOLS[c["tool"]](turn, sid, c, user)
            except Exception as e:
                traceback.print_exc()
                turn.step(sid, status="error", label=f"{LABELS.get(c['tool'], c['tool'])} didn't finish", detail=safe(llm.friendly(e))[:200] if isinstance(e, llm.LLMError) else "Nothing was sent or lost. Ask again and I'll rerun this part.")
                r = {"tool": c["tool"], "error": True}
            results.append(r)
            if r.get("final") or r.get("needs"): break
        if results and not any(r.get("final") for r in results):
            _wrap(turn, results)
        return turn.finish()
    except Exception:
        traceback.print_exc()
        turn.say("Something on my side didn't finish. Nothing was sent and nothing was lost; send that again and I'll pick it up.")
        return turn.finish("error")

def _wrap(turn, results):
    built = [r for r in results if r.get("tool") == "build" and r.get("deliverables")]
    fails = [r for r in results if r.get("error")]
    cred = [r for r in results if r.get("tool") == "creative" and r.get("status") in ("no_credits", "needs_key", "cap", "failed", "busy")]
    fb = []
    for r in built: fb.append(f"Done: {', '.join(d['title'] for d in r['deliverables'])}. It's below with the downloads." + (f" {r['queued']} draft(s) are in your approval queue, nothing sent." if r.get("queued") else ""))
    for r in results:
        if r.get("tool") == "review_work" and r.get("score") is not None: fb.append(f"Scored {r['score']}/100. The fixes that matter most are at the top of the card.")
        if r.get("tool") == "review_call" and r.get("overall") is not None: fb.append(f"Call scored {r['overall']}/10. Biggest leak: {r.get('leak') or 'none flagged'}.")
        if r.get("tool") == "edit" and r.get("changes"): fb.append(f"Changed {len(r['changes'])} line(s). The new version is below; the original is untouched.")
        if r.get("tool") == "find_leads": fb.append(f"{r['count']} prospects from the verified public list ({r['label']}). Nobody has been contacted.")
    for r in cred:
        fb.append("Higgsfield has no credits right now, so no image or video was made. The copy and the creative briefs are ready; top up the Higgsfield API balance and press Generate on any card."
                  if r["status"] in ("no_credits", "failed") else str(r.get("message") or ""))
    if fails: fb.append("One step didn't finish. Nothing was sent; ask again and I'll rerun just that part.")
    fallback = " ".join(fb) or "Done."
    if fails and len(fails) == len(results): turn.say(fallback); return
    if not (llm.available() or llm._proxied()): turn.say(fallback); return
    from . import tools as T
    sysmsg = (T.persona() + "\nYou just ran tools for the user inside the chat. Write the wrap-up: 2-4 short lines, plain text (no headings, no bullet list unless 3+ items), "
              "say what's ready and the ONE thing to look at first, then offer one concrete next step as a question (e.g. 'Want the hook punchier, or shall I build the ads for it?'). "
              "Don't open with a filler word ('Listen', 'Look', 'So') and don't sign off with a slogan. If a generation had no credits, say so plainly and that the copy/briefs are ready. Never say anything was sent. No results, income, testimonials or scarcity. No emoji.")
    turn.stream(sysmsg, f"USER ASKED: {turn.user_text[:800]}\nTOOL RESULTS: {json.dumps(results, default=str)[:5000]}\nNever mention internal tool ids (like review_call or build); use plain words.\nFACTS YOU MUST KEEP: {fallback}", fallback, max_tokens=320)

# ---------------- thread API helpers ----------------
def new_thread(user, title="New chat"):
    threads.init(); return threads.create(user, title, "general", SOURCE)

def list_threads(user):
    threads.init()
    rows = db.q("SELECT id, title, created, updated FROM threads WHERE username=? AND source=? AND archived=0 ORDER BY updated DESC LIMIT 200", (user["username"], SOURCE))
    with _BL: busy = {t.tid for t in _BUS.values() if not t.done}
    return [{**r, "status": "running" if r["id"] in busy else "idle"} for r in rows]

def get_thread(tid, user):
    """Agent threads are private to the person who started them (owners included: no cross-user reads here)."""
    t = db.q("SELECT * FROM threads WHERE id=? AND source=?", (tid, SOURCE), one=True)
    if not t or t["username"] != user["username"]: raise PermissionError("not your chat")
    return t

def thread_messages(tid):
    out = []
    for r in db.q("SELECT id, role, text, meta, created FROM messages WHERE thread_id=? ORDER BY id", (tid,)):
        m = json.loads(r["meta"] or "{}"); lv = live(r["id"])
        if lv and not lv.done: m = {**m, "status": "running"}
        out.append({"id": r["id"], "role": r["role"], "text": r["text"], "created": r["created"], "meta": m})
    return out

def post(tid, user, text):
    text = scrub((text or "").strip())[:20000]
    if not text: raise ValueError("Type a message")
    t = get_thread(tid, user)
    busy = [m for m in db.q("SELECT id FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (tid,)) if (live(m["id"]) and not live(m["id"]).done)]
    if busy: raise ValueError("Still working on the last one. Give it a moment.")
    threads.add_message(tid, "user", text)
    if t["title"] in ("New chat", ""): threads.auto_title(tid, re.sub(r"\s+", " ", text)[:60])
    mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running", "events": []})
    turn = Turn(tid, mid, user); turn.user_text = text
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(run_turn, tid, mid, user, text), daemon=True, name=f"agent-{mid}").start()
    return mid
