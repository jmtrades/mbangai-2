"""fix6: a MEMBER's inbound lead (e.g. an expat asking a Spanish coach 'how much is it all?') is qualified and answered as THAT member's
business, not with the owner's agency outreach house style ('Let me help your programme grow through ads...').
  * score: fit to the member's ICP, stated problem, buying intent (asked price / how it works / to join), timeline. Transparent breakdown.
  * reply: written in the member's voice, answers what the lead actually asked using ONLY the member's saved offer and price; no results,
    guarantees or testimonials. Shown in chat AND queued as a draft (this app never sends to leads; approved = ready to send yourself).
  * booking: the time the member asked for ('book them a call for Thursday at 3pm'), else two proposed slots for warm/hot leads."""
from . import plurals as _pl
import json, re
from . import db

STOP = set("a an the and or of to in for on with at by from as is are was were be been it its this that they them their you your we our i me my "
           "who what when how so but not no just still last year years month months moved move into than then there here have has had do does did "
           "can can't cannot could would will like apps app all also very really get got".split())
INTENT_RX = re.compile(r"\bhow much\b|\b(?:price|prices|cost|costs|fee|fees)\b|\bhow (?:does|do) (?:it|this|the \w+) work\b|\b(?:sign up|join|enrol|enroll|start|book|buy|spaces?|places?|availab\w+)\b|\bis (?:the|it|this) [\w ]{0,30}\blive\b|\binterested\b|\bdoes (?:the|it|this|your) [\w ]{0,30}\bwork\b", re.I)
PAIN_RX = re.compile(r"\b(?:can'?t|cannot|still|struggl\w*|stuck|freez\w*|tried|frustrat\w*|embarrass\w*|nervous|don'?t know how|no idea|keep failing|gave up|avoid\w*|scared|anxious|afraid|worr(?:y|ied|ies)|dread\w*|fed up|exhausted|overwhelm\w*|desperate|nightmare|every (?:time|day|dog|walk)|won'?t stop|keeps? \w+ing)\b", re.I)
TIME_NOW = re.compile(r"\b(?:now|asap|this week|next week|soon|straight away|right away|ready to start|this month)\b", re.I)
TIME_LATER = re.compile(r"\b(?:next month|in (?:a|1|2|3|one|two|three) months?|after (?:the )?summer|in the new year|later this year)\b", re.I)
BOOK_RX = re.compile(r"\bbook\b[^.\n]{0,60}\b(?:call|chat|consult\w*|session|meeting)\b|\b(?:call|chat|session)\b[^.\n]{0,20}\bfor\b[^.\n]{0,30}\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|\d{1,2}\s*(?:am|pm))\b", re.I)

def _stem(w):   # t214: "lunges"/"lunge", "dogs"/"dog", "barking"/"bark" are the same word for fit
    for suf in ("ing", "ies", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3: return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w
def _words(t): return {_stem(w) for w in re.findall(r"[a-z][a-z'-]{2,}", (t or "").lower()) if w not in STOP}

def lead_text(text):
    """The lead's own words: the quoted part after 'Name:' (drops the member's instructions around it)."""
    t = text or ""
    m = re.search(r"[\"“]([^\"”]{12,})[\"”]", t) or re.search(r"(?:^|\s)['‘](.{12,}?)['’](?=\s*(?:[A-Z]|$))", t, re.S) \
        or re.search(r":\s*(.+?)\s*(?:Qualify|Score|Assess|Draft|Book)\b", t, re.S)
    out = (m.group(1) if m else t).strip()
    return re.sub(r"^(?:DEMO\s+)?[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*)?\s*:\s*", "", out).strip(" '‘’\"")

DEFAULT_QUESTIONS = ["When would you like to start?", "What would make this a clear yes for you?", "Is there anyone else who'd be part of the decision?"]
def member_questions(biz):
    """The member's OWN qualifying questions (saved on their business profile / funnel copy as 'questions'), else three neutral ones.
    Never the owner agency's revenue/capital script: a Spanish coach's lead is not asked about monthly revenue and ad budget."""
    qs = (biz or {}).get("questions")
    if isinstance(qs, str): qs = [q.strip() for q in re.split(r"\n|\?\s+", qs) if q.strip()]
    qs = [str(q).strip().rstrip("?") + "?" for q in (qs or []) if str(q).strip()]
    return qs[:5] or list(DEFAULT_QUESTIONS)

def score(msg, biz):
    """Fit / problem / intent / timeline from the lead's own words, in the member's business. Negation is read: 'not ready to buy',
    'just looking', 'not now' are negative signals, never buying intent or 'start now'. Contradictions are listed, not resolved."""
    from .agents.sales import negated_at, WAIT_RX
    b = biz or {}; t = msg or ""
    fit_words = _words(" ".join(str(b.get(k) or "") for k in ("icp", "audience"))) - {"demo"}
    hit = sorted(_words(t) & fit_words)
    pts, why, contradictions = 0, [], []
    def add(n, reason): nonlocal pts; pts += n; why.append(f"{'+' if n >= 0 else ''}{n} {reason}")
    add(30 if len(hit) >= 2 else 15 if hit else 0, f"matches who you serve ({', '.join(hit[:4])})" if hit else "no clear match to who you serve yet")
    pm = PAIN_RX.search(t)
    add(25 if pm else 0, "states the problem you solve" if pm else "problem not stated")
    intents = [m for m in INTENT_RX.finditer(t)]
    pos_i = [m for m in intents if not negated_at(t, m.start())]
    neg_i = [m for m in intents if negated_at(t, m.start())]
    waits = [m.group(0) for m in WAIT_RX.finditer(t) if not negated_at(t, m.start())]
    holding = bool(neg_i) or any(w in ("just looking", "just browsing", "browsing", "not ready", "not interested") for w in waits) or bool(re.search(r"\bnot interested\b", t, re.I))
    if pos_i and holding:
        contradictions.append(f"intent: asked '{pos_i[0].group(0)}' but also said '{(neg_i[0].group(0) if neg_i else waits[0])}'")
        add(10, f"mixed buying signal: asked '{pos_i[0].group(0)}' but also '{(neg_i[0].group(0) if neg_i else waits[0])}'")
        im = None
    elif pos_i: im = pos_i[0]; add(30, f"buying intent: asked '{im.group(0)}'")
    elif holding: im = None; add(0, f"not buying yet: said '{(neg_i[0].group(0) if neg_i else waits[0])}'")
    else: im = None; add(0, "no buying signal yet")
    nows = [m for m in TIME_NOW.finditer(t) if not negated_at(t, m.start())]
    laters = [m.group(0) for m in TIME_LATER.finditer(t)] + [w for w in waits if w not in ("just looking", "just browsing", "browsing")]
    if nows and laters:
        tl = ""; contradictions.append(f"timeline: says '{nows[0].group(0)}' and '{laters[0]}'")
        add(0, f"timeline unclear: both '{nows[0].group(0)}' and '{laters[0]}'")
    else:
        tl = "now" if nows else "later" if laters else ""
        add(15 if tl == "now" else 5 if tl == "later" else 0, f"timeline: {tl or 'unknown (not said)'}")
    tier = "hot" if pts >= 70 else "warm" if pts >= 40 else "cold"
    if tier == "hot" and contradictions: tier = "warm"; why.append("held at warm: mixed answers above need clearing up first")
    missing = [] if tl else ["when they'd like to start"]
    if not im: missing.append("whether they're ready to buy or just looking")
    route = "closer" if tier == "hot" else "setter" if tier == "warm" else "nurture"
    return {"score": pts, "tier": tier, "breakdown": why, "missing": missing, "timeline": tl, "contradictions": contradictions,
            "questions": member_questions(b), "route": {"route": route, "reasons": [f"{tier} tier -> {route}"] + [f"clear up: {c}" for c in contradictions] + ([f"ask: {', '.join(missing)}"] if missing else [])}}

LEAD_NOT_NAMES = {"lead", "leads", "test", "prospect", "client", "customer", "contact", "unknown", "new", "enquiry", "inquiry", "person", "someone"}


def first_name(name):
    """P1-5 (fix-all 81b79317, R9): the lead's real first name for a greeting, else "there". Never a placeholder word ("Lead 2",
    "Test", "Prospect", "Client"), an email address or anything with digits ("Hi Lead," / "Hi sam@x.com,")."""
    try:
        from .office import _NOT_NAMES
    except Exception:
        _NOT_NAMES = set()
    n = re.sub(r"^\s*DEMO\s+", "", str(name or "")).strip()
    w = (n.split() or [""])[0].strip(".,:;!()'\"")
    if not w or "@" in w or not re.fullmatch(r"[^\W\d_][\w'’-]*", w) or any(c.isdigit() for c in w): return "there"
    if w.lower() in LEAD_NOT_NAMES or w.lower() in _NOT_NAMES: return "there"
    return w

def offer_short(biz):
    o = str((biz or {}).get("offer") or "").strip()
    o = o.split(":", 1)[1].strip() if ":" in o[:60] else o
    return re.split(r",?\s+so (?:that )?(?:they|you)\b", o)[0].strip().rstrip(".")

_SAID_TIME = re.compile(
    r"\b(?:tomorrow|today|(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))(?:\s+(?:morning|afternoon|evening))?\b", re.I)

def _said_times(text, limit=3):
    """Times the lead or member already named. Never invents a slot and never reads a calendar."""
    out = []
    for m in _SAID_TIME.finditer(text or ""):
        s = re.sub(r"\s+", " ", m.group(0)).strip()
        if s.lower() not in {x.lower() for x in out}:
            out.append(s)
        if len(out) >= limit: break
    return out


def requested_slot(text, iso=False):
    if not BOOK_RX.search(text or ""): return None
    from .sites import parse_when
    t = text or ""; lt = lead_text(t)   # fix6 t214: the lead's own words ("walking her at 5am") must never set the booking time ("Thursday at 3pm")
    if lt and len(lt) < len(t) and lt in t: t = t.replace(lt, " ")
    w = parse_when(t)
    if iso: return w.get("iso") if w.get("picked") else None   # G21: the member's own time, as the start a calendar booking needs
    return w["label"].replace(" · ", " at ").replace(" UK time", " (UK time)") if w.get("picked") else None

def fallback_reply(lead_name, msg, biz, slot):
    b = biz or {}; fn = first_name(lead_name); brand = b.get("name") or "the team"
    lines = [f"Hi {fn},", "", f"Thanks for getting in touch. What I run is {offer_short(b)}."]
    if b.get("price") and INTENT_RX.search(msg or "") and re.search(r"how much|price|cost|fee", msg or "", re.I): lines.append(f"It's {b['price']}.")
    lines.append(f"A short call is the easiest way for me to hear where you are now and tell you honestly whether it fits. {slot} works on my side, if that suits you." if slot
                 else "If it helps, reply with a time that suits you and we'll have a short call so I can tell you honestly whether it fits.")
    return "\n".join(lines + ["", "Speak soon,", brand])

def ai_reply(lead_name, msg, biz, slot):
    from . import llm
    b = biz or {}
    sys = ("You write ONE reply from a small business owner to a person who messaged them, for the owner to approve and send themselves. "
           "Answer exactly what the person asked, using ONLY the BUSINESS facts given (offer, price). If they asked something the facts don't cover, say you'll confirm it on the call; never guess. "
           "Warm, plain, human, UK English, contractions, under 110 words. Start 'Hi <first name>,'. Acknowledge what they said in their own terms in one line. "
           "If a CALL TIME is given, offer exactly that time once, as a question they can say yes to. If none, invite them to reply with a time for a short call. "
           "Never invent results, student numbers, testimonials, guarantees, discounts, bonuses or deadlines. No placeholders or brackets. No emoji. Sign off 'Speak soon,' then the business name on its own line. "
           "Return JSON {\"reply\": \"...\"}.")
    usr = (f"BUSINESS: {json.dumps({k: b.get(k) for k in ('name', 'offer', 'price', 'icp')})}\nPERSON: {first_name(lead_name)}\nTHEIR MESSAGE: {msg}\n"
           f"CALL TIME: {slot or 'none'}")
    out, _ = llm.chat(sys, usr, json_mode=True, max_tokens=500)
    r = str((out or {}).get("reply") or "").strip()
    return r

def clean_reply(r, biz):
    from . import guardrails as G
    if not r or "[" in r or "{" in r or len(r.split()) > 160 or G.check(r, client_asset=True)["blocked"]: return None
    return r

def followups(lead_name, biz, slot, link=""):
    b = biz or {}; fn = first_name(lead_name); brand = b.get("name") or "the team"
    ask = (f"{slot} is still free for a short call if you'd like it." if slot else f"You can pick a time for a short call here: {link}" if link
           else "Reply with a time that suits you and we'll have a short call.")
    return [f"Hi {fn},\n\nJust making sure my reply reached you. {ask}\n\nSpeak soon,\n{brand}",
            f"Hi {fn},\n\nLast note from me on this. If now isn't the right time, no problem at all. Whenever you're ready, reply here and I'll pick it up.\n\nSpeak soon,\n{brand}"]

def run(lead, _started=None):
    from .runtime import Run
    from . import settings
    biz = settings.get("business", {}) or {}
    if lead.get("_username"):
        try:
            from .roles import core as _c; f = _c.facts(lead["_username"])
            fb = {"name": f.get("business") or None, "offer": None if f["offer"] == "your programme" else f["offer"], "price": f.get("price") or None,
                  "icp": None if f["niche"] == "business owners" else f["niche"]}
            biz = {**{k: v for k, v in fb.items() if v}, **{k: v for k, v in biz.items() if v}}
        except Exception: pass
    lead = {k: v for k, v in lead.items() if k != "_username"}
    msg = lead_text(lead.get("message") or "")
    r = Run("sales", f"Lead: {lead.get('name', '?')}", {k: v for k, v in lead.items() if k != "answers"}, subject=lead.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Score the lead against who you serve", "Draft the reply in your voice from your offer", "Line up the call", "Queue everything for your approval"])
    from . import optout as _oo
    if _oo.lead_opted_out(lead):   # P6 item 2: their message is an opt-out: no reply, no follow-ups
        r.note(_oo.PLAN_NOTE)
        return r.finish({"opted_out": True, "reply": "", "followups": [], "queued": [], "note": _oo.PLAN_NOTE})
    sc = r.tool("score_lead", {"message": msg[:200]}, lambda: score(msg, biz), plan_idx=0)
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'),?)",
               (lead.get("name"), lead.get("email"), "chat", msg[:1500], json.dumps({"breakdown": sc["breakdown"], "qualification": {   # P1-5: what the Leads panel shows
                   "score": sc["score"], "tier": sc["tier"], "breakdown": sc["breakdown"], "unknown": sc["missing"], "status": "qualified",
                   "next_step": {"closer": "Propose a time for a call.", "setter": "Send the drafted reply and offer a call."}.get(sc["route"]["route"], "Keep them on your nurture list for now.")}}),
                sc["score"], sc["tier"], "qualified", int(lead.get("demo", 0))))
    from . import member_booking as _mb, followup_cadence as _fc
    asked = requested_slot(lead.get("request") or "")
    # G21: a time is only offered when it is the member's own ('book them Thursday 3pm') or read from their connected calendar; otherwise
    # their own booking link, otherwise the reply asks the lead for a time and the member is told booking isn't connected. Never invented.
    if asked:
        iso = requested_slot(lead.get("request") or "", iso=True)
        live = bool(iso) and _mb.calendar_live()
        book = {"mode": "calendar" if live else "asked", "slots": [asked.replace(" (UK time)", "")], "starts": [iso] if live else [], "minutes": 30,
                "tz": "Europe/London", "zone": "UK", "link": "",
                "note": "Your time, checked against your calendar again when you approve the booking." if live else
                        "Booking isn't connected, so this time isn't on a calendar yet: add it to your calendar yourself, or connect your Google Calendar (Connections > Calendar booking)."}
    elif sc["tier"] == "cold": book = _mb.none("cold lead: no call offered yet")
    else: book = _mb.offer(n=2)
    slots = book["slots"]
    slot = f"{slots[0]} {book['zone']}" if slots else None
    if book["mode"] in ("link", "none", "asked") and book.get("note"): r.note(book["note"])
    reply = None
    try:
        reply = clean_reply(r.tool("llm.reply", {"tier": sc["tier"]}, lambda: ai_reply(lead.get("name"), msg, biz, slot), plan_idx=1), biz)
        if reply: r.llm_used.append("reply")
    except Exception as e:
        r.note(f"AI reply unavailable ({type(e).__name__}); used the plain version")
    reply = reply or fallback_reply(lead.get("name"), msg, biz, slot)
    if book.get("link") and book["link"] not in reply:   # G21: their own booking link, never an invented time
        cut = reply.rfind("\nSpeak soon")
        line = f"You can pick a time that suits you here: {book['link']}"
        reply = (reply[:cut].rstrip() + "\n\n" + line + "\n" + reply[cut:]) if cut > 0 else reply.rstrip() + "\n\n" + line
    fus = followups(lead.get("name"), biz, slot, book.get("link") or "")
    demo = bool(lead.get("demo")); to = lead.get("email") or lead.get("name")
    base = {"lead_id": lid, "prior_contact": "they messaged you", "prospect_facing": False, "opener": False, "client_asset": True, "member_lead": True}
    held = {}
    def queue():
        ids = [db.enqueue(r.id, "lead_reply", "reply", "email or DM", to, f"Your message to {biz.get('name') or 'us'}", reply, dict(base), demo)]
        bq = _mb.queue_draft(r.id, "lead_reply", lead.get("email"), f"Call with {lead.get('name') or 'your lead'}", book, {**base, "slots": slots}, demo)
        if bq: ids.append(bq); held["booking_qid"] = bq
        for i, (f, day) in enumerate(zip(fus, _fc.days())):   # G22: the shared cadence
            ids.append(db.enqueue(r.id, "lead_reply", f"follow-up {i + 1}", "email or DM", to, "Re: your message", f, {**base, "day": day}, demo))
        return ids
    qids = r.tool("queue_for_approval", {"items": "reply, booking, follow-ups"}, queue, plan_idx=3)
    status = "draft" if held.get("booking_qid") else book["mode"]
    note = ("a booking draft in your approval queue: it is booked only once your calendar confirms it" if held.get("booking_qid") else
            "no email address for this lead, so no calendar invite can be drafted yet" if book["mode"] == "calendar" else book.get("note") or "no call offered")
    return r.finish({"lead_id": lid, "score": sc, "reply": reply, "slots": slots, "requested_slot": asked, "followups": fus, "queued": qids,
                     "questions": sc.get("questions") or member_questions(biz), "route": sc.get("route"), "followup_days": list(_fc.days()[:len(fus)]),
                     "booked": False, "booking": {"status": status, "mode": book["mode"], "link": book.get("link") or "", "note": note}})

def t_member_lead(turn, sid, lead):
    from .agent import _tail, safe
    from . import member_booking as _mb
    lead = {**lead, "request": turn.user_text}
    out, rid = _tail(turn, sid, f"Qualifying {lead['name']}", run, lead)
    sc = out.get("score") or {}
    q = db.q("SELECT id, kind, subject, status FROM queue WHERE run_id=? ORDER BY id", (rid,)) if rid else []
    turn.step(sid, label=f"Qualified {lead['name']}: {sc.get('tier')} ({sc.get('score')} pts)", status="done", run_id=rid)
    turn.emit({"t": "card", "kind": "lead", "lead_id": out.get("lead_id"), "name": lead["name"], "tier": sc.get("tier"), "score": sc.get("score"),
               "breakdown": sc.get("breakdown") or [], "queued": [{"id": x["id"], "kind": x["kind"], "subject": x["subject"]} for x in q],
               "contradictions": sc.get("contradictions") or [], "route": (sc.get("route") or {}).get("route"), "booked": False,
               "label": "Saved to your pipeline. The reply, the call and the follow-ups are drafts in your approval queue; nothing is sent and nothing is booked yet."})
    why = "; ".join(re.sub(r"^\+?-?\d+\s+", "", w) for w in (sc.get("breakdown") or []) if not w.startswith(("+0", "0")))
    asked = out.get("requested_slot"); slots = out.get("slots") or []; bk = out.get("booking") or {}
    if bk.get("status") == "draft":
        call = (f"Call lined up for **{asked}**, as you asked" if asked else f"I've offered **{slots[0]}** from your calendar") + \
               " (a booking draft in your approval queue: approving it puts it on your calendar and sends the invite)."
    elif asked: call = f"Call lined up for **{asked}**, as you asked. {bk.get('note') or ''}".strip()
    elif bk.get("mode") == "link": call = "The reply includes your booking link so they can pick a time. Your calendar isn't connected, so nothing is booked from here."
    elif bk.get("mode") == "none":
        said = _said_times(turn.user_text)
        if said:
            call = "Suggested times from what they said: " + ", ".join(said) + ". Calendar booking isn't connected yet, so nothing is booked and these are only suggestions in the draft."
        else:
            call = "Calendar booking isn't connected yet, so no call time was offered: the reply asks them for a time. Connect your Google Calendar or add your booking link to your Business profile."
    else:
        said = _said_times(turn.user_text)
        if said and not _mb.calendar_live():
            call = "Suggested times from what they said: " + ", ".join(said) + ". Calendar booking isn't connected yet, so nothing is booked and these are only suggestions in the draft."
        elif said:
            call = "Suggested times from what they said: " + ", ".join(said) + ". Nothing is booked until you approve it."
        else:
            call = "No call offered yet: tell me a time and I'll line one up."
    fd = out.get("followup_days") or []
    fdays = " and ".join(f"day {d}" for d in fd) if fd else "later"
    contra = sc.get("contradictions") or []
    blocked = [x for x in q if x["status"] == "blocked_guardrail"]
    s = (f"**{lead['name']}** is a **{sc.get('tier')}** lead ({sc.get('score')}/100): {why or 'not much to go on yet'}.\n\n"
         f"Here's the reply I've drafted in your voice:\n\n> " + "\n> ".join((out.get("reply") or "").splitlines()) + "\n\n"
         f"{call} Two short follow-ups ({fdays}) are drafted in case they go quiet.\n\n"
         "Everything is in your approval queue and nothing has been sent. This app doesn't message leads itself: once you approve, send the reply from your own inbox or DMs."
         + (f"\n\n{_pl.n(len(blocked), 'item')} {_pl.verb(len(blocked), 'was', 'were')} held by the safety check; open them in the queue to edit." if blocked else "")
         + (f"\n\nMixed signals to clear up before you treat them as ready: {'; '.join(contra)}." if contra else "")
         + (f"\n\nWorth asking them: {', '.join(sc.get('missing'))}." if sc.get("missing") else "")
         + (f"\n\nYour qualifying questions for them: {' '.join(out.get('questions') or [])}" if out.get("questions") else ""))
    turn.say(safe(s))
    return {"tool": "qualify_lead", "tier": sc.get("tier"), "final": True}
