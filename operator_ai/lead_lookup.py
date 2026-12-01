"""Audit of 596beae5, item 5: the chat looks up the leads it is asked about instead of asking for what is already stored.

  named(text)         the stored leads a message names (full name, any case, this workspace's leads table only)
  note(lead)          what is recorded for a lead: their message and the notes typed on them, nothing else
  last_outbound(lead) when something was last really sent to them (None = never contacted; the day they were added is not contact)
  read(lead)          what the record says they asked, quoted, with negation read ("has not asked about booking" is not a booking ask)
  chat_turn(...)      "book Jane Smith in ..." resolves the stored lead; "qualify Jane Smith and Tom Reed from their enquiry notes"
                      reads both stored notes. Neither asks who the person is or for the notes to be pasted.
  scrub_intent(text)  a reply never states what a stored lead asked or wants unless their record says so, and never calls a recorded
                      question vague: such a sentence is replaced by the recorded note, quoted.

Nothing here calls a model, sends, books or charges."""
import json, re

from . import db

_SENT = re.compile(r"(?<=[.!?;])\s+|\n+")
_NEG = re.compile(r"\b(?:not|never|no|hasn'?t|haven'?t|didn'?t|doesn'?t|don'?t|isn'?t|wasn'?t|without|yet to|nor)\b", re.I)
PRICE = re.compile(r"\bhow much\b|\b(?:price|prices|pricing|cost|costs|fee|fees|rates?|charge|charges)\b", re.I)
BOOKING = re.compile(r"\b(?:book|booking|booked|appointment|appointments|availability|slot|slots|come in|get (?:in|seen))\b", re.I)
QUALIFY = re.compile(r"\b(?:qualify|qualification|score|assess|triage|rate|rank)\b", re.I)
BOOK_ASK = re.compile(r"\b(?:book|schedule|arrange|set up|pencil in|put)\b", re.I)
NOT_A_BOOKING = re.compile(r"\b(?:follow[- ]?up|draft|write|email|sequence|remind|qualify|score|tag|crm|workflow|nurture|page|post|ad|ads)\b|^\s*(?:did|has|have|is|was|when|what|who|why|how|should|do|does)\b", re.I)


def _answers(lead):
    try: a = json.loads(lead.get("answers") or "{}") if isinstance(lead.get("answers"), str) else (lead.get("answers") or {})
    except Exception: a = {}
    return a if isinstance(a, dict) else {}


def _has_table():
    try: return bool(db.q("SELECT name FROM sqlite_master WHERE name='leads'"))
    except Exception: return False


def named(text, limit=6):
    """The stored leads this message names, in the order they are named. A full name only (two words or more, 5+ characters): a first
    name alone or a common word never matches. The newest row wins when a name is stored twice."""
    t = " " + re.sub(r"\s+", " ", str(text or "")).lower() + " "
    if len(t) < 7 or not _has_table(): return []
    try: rows = db.q("SELECT * FROM leads WHERE name IS NOT NULL AND name LIKE '% %' ORDER BY id DESC LIMIT 5000")
    except Exception: return []
    seen, hits = set(), []
    for r in rows:
        n = re.sub(r"\s+", " ", str(r.get("name") or "")).strip().lower()
        n = re.sub(r"^demo\s+", "", n)
        if len(n) < 5 or " " not in n or n in seen: continue
        m = re.search(r"(?<![\w'-])" + re.escape(n) + r"(?![\w-])", t)
        if not m: continue
        seen.add(n); hits.append((m.start(), r))
    return [r for _at, r in sorted(hits, key=lambda x: x[0])][:limit]


def first(text):
    rows = named(text, 1)
    return rows[0] if rows else None


def note(lead):
    """The lead's recorded words: their message and the notes on the record (no duplicates). '' when nothing is recorded."""
    a = _answers(lead)
    parts = []
    for v in (lead.get("message"), a.get("notes"), a.get("observation")):
        v = re.sub(r"\s+", " ", str(v or "")).strip()
        if v and v not in parts: parts.append(v)
    return " ".join(parts)


def quote(lead, n=300):
    t = note(lead)
    return (t[:n].rstrip() + ("…" if len(t) > n else "")) if t else ""


def last_outbound(lead):
    """When a message last really went to this lead (a sent queue item with a delivery record), or None: never contacted."""
    try:
        from . import lead_followups as LF
        ts = LF.last_contact(lead, LF._rows_for(lead["id"]))
        return ts or None
    except Exception: return None


def _positive(rx, text):
    """The sentences of `text` where `rx` is found and not negated earlier in the same sentence -> (said, denied)."""
    said, denied = [], []
    for s in _SENT.split(text or ""):
        s = s.strip()
        if not s: continue
        m = rx.search(s)
        if not m: continue
        (denied if _NEG.search(s[:m.start()]) else said).append(s)
    return said, denied


def read(lead):
    """What the record says, and only that: {"note", "price": [sentences], "booking": [...], "no_price": [...], "no_booking": [...], "question": [...]}"""
    t = note(lead)
    price, no_price = _positive(PRICE, t)
    booking, no_booking = _positive(BOOKING, t)
    booking = [s for s in booking if s not in price or re.search(r"\bbook|appointment|availab", s, re.I)]
    q = [s.strip() for s in _SENT.split(t) if "?" in s or re.search(r"\b(?:wants? to know|asked|asking|wonder\w*|would like to know)\b", s, re.I)]
    q = [s for s in q if s not in no_price and s not in no_booking]
    return {"note": t, "price": price, "booking": booking, "no_price": no_price, "no_booking": no_booking, "question": q}


def _biz(user):
    try:
        from . import member_context as _mc
        p = _mc.profile((user or {}).get("username")) or {}
    except Exception: p = {}
    return {"name": p.get("business_name"), "offer": p.get("offer"), "icp": " ".join(str(p.get(k) or "") for k in ("avatar", "niche")), "price": p.get("price")}


def qualify(lead, user=None):
    """Score a stored lead from its own recorded note (member_lead.score: fit, stated problem, buying signal, timeline, negation read),
    save the score on the lead, and say what the record does and does not show. -> dict for the reply and the card."""
    from . import member_lead as ML
    rec = read(lead); t = rec["note"]
    if not t: return {"lead": lead, "empty": True}
    sc = ML.score(t, _biz(user))
    a = _answers(lead)
    import time as _t
    a["qualification"] = {"score": sc["score"], "tier": sc["tier"], "breakdown": sc["breakdown"], "unknown": sc["missing"], "from": "recorded enquiry note", "at": _t.time(),
                          "status": lead.get("status") or "new",
                          "next_step": _next(rec, sc)}
    try:
        db.x("UPDATE leads SET answers=?, score=?, tier=? WHERE id=?", (json.dumps(a), sc["score"], sc["tier"], lead["id"]))
        db.audit((user or {}).get("username") or "chat", "lead_qualified", f"lead:{lead['id']}", f"from the recorded note ({sc['tier']}, {sc['score']}); nothing sent")
    except Exception: pass
    return {"lead": lead, "rec": rec, "score": sc, "next": a["qualification"]["next_step"]}


def _next(rec, sc):
    if rec["price"]: return "Answer their price question with your real prices, then offer a time."
    if rec["booking"]: return "Offer them a time."
    if rec["question"]: return "Answer the question they asked; don't push a booking they haven't asked for."
    return "Ask what they need help with."


def _q(s): return "“" + s.strip().strip('"').rstrip(" ;") + "”"

ABOUT = re.compile(r"\bwhat (?:did|has|have|does|do)\b[^?\n]{0,60}\b(?:ask\w*|say|said|want\w*|enquir\w+|inquir\w+|need\w*)\b|\btell me about\b|\bwhat do (?:we|i|you) (?:know|have)\b"
                   r"|\bwhat(?:'s| is) (?:on record|recorded|on file)\b", re.I)
_DOING = re.compile(r"\b(?:draft|write|tag|add|book|send|email|create|build|make|schedule|qualify|score|follow[- ]?up)\b", re.I)


def t_about(turn, sid, leads, user):
    """'What did Jane Smith ask about?' is answered from her record, quoted. Nothing is inferred."""
    import datetime as _dt
    blocks = []
    for l in leads:
        rec = read(l); ts = last_outbound(l)
        head = f"**{l.get('name')}**" + (f" (came from: {l['source']})" if l.get("source") else "") + (f", status: {l['status']}" if l.get("status") else "")
        if not rec["note"]: blocks.append(head + "\n- Nothing is recorded about what they asked: there is no note or message on this lead."); continue
        blocks.append(head + f"\n- Recorded note: {_q(quote(l))}\n" + "\n".join(f"- {x}" for x in recorded_lines(rec))
                      + "\n- Last message sent to them: " + (_dt.datetime.fromtimestamp(ts).strftime("%d %b %Y") if ts else "none yet (never contacted)"))
    turn.step(sid, label="Read their lead records", status="done", tool="leads")
    turn.say("From your leads list, exactly as recorded:\n\n" + "\n\n".join(blocks))
    return {"tool": "leads", "final": True}


def recorded_lines(rec):
    """Plain statements of what the record shows, each one quoting the record."""
    out = []
    if rec["price"]: out.append("Asked a clear price question: " + _q(rec["price"][0]))
    elif rec["no_price"]: out.append("No price question on record: " + _q(rec["no_price"][0]))
    if rec["booking"]: out.append("Asked about booking: " + _q(rec["booking"][0]))
    elif rec["no_booking"]: out.append("Has not asked to book: " + _q(rec["no_booking"][0]))
    else: out.append("Nothing on record about booking.")
    other = [s for s in rec["question"] if s not in rec["price"] and s not in rec["booking"]]
    if other: out.append("Their question: " + _q(other[0]))
    return out


def t_qualify_stored(turn, sid, leads, user):
    rows = [qualify(l, user) for l in leads]
    names = " and ".join(str(r["lead"].get("name")) for r in rows)
    turn.step(sid, label=f"Read the enquiry notes on file for {names}", status="done", tool="qualify_lead")
    blocks = []
    for r in rows:
        l = r["lead"]; nm = str(l.get("name"))
        if r.get("empty"):
            blocks.append(f"**{nm}**: there is no enquiry note or message recorded on this lead, so there is nothing to qualify them from yet. Add what they said on their lead record (Leads) and ask again.")
            continue
        sc, rec = r["score"], r["rec"]
        turn.emit({"t": "card", "kind": "lead", "lead_id": l["id"], "name": nm, "tier": sc["tier"], "score": sc["score"], "breakdown": sc["breakdown"], "queued": [],
                   "label": "Scored from the enquiry note on this lead's record. Nothing was drafted or sent."})
        src = f" (came from: {l['source']})" if l.get("source") else ""
        blocks.append(f"**{nm}**{src}: **{sc['tier']}** ({sc['score']}/100).\n"
                      f"- Recorded note: {_q(quote(l))}\n" + "\n".join(f"- {x}" for x in recorded_lines(rec)) + f"\n- Next step: {r['next']}")
    turn.say("I read the enquiry notes stored on " + ("these leads" if len(rows) > 1 else "this lead") + " and scored each one from what is recorded, nothing else.\n\n"
             + "\n\n".join(blocks) + "\n\nThe scores are saved on their lead records. Nothing was drafted or sent.")
    return {"tool": "qualify_lead", "final": True}


def chat_turn(turn, tid, user, text):
    """True when this turn was about named stored leads and was handled here (booking or qualifying). False: not ours."""
    t = (text or "").strip()
    if not t or len(t) > 600 or "[Attached " in t or (user or {}).get("role") not in ("owner", "coach"): return False
    if not (QUALIFY.search(t) or BOOK_ASK.search(t) or ABOUT.search(t)): return False
    leads = named(t)
    if not leads: return False
    if ABOUT.search(t) and not _DOING.search(t):
        turn.emit({"t": "plan", "how": "rules", "tools": ["Leads"]})
        turn.step("s1", label="Leads", tool="leads", status="running")
        t_about(turn, "s1", leads, user); return True
    if QUALIFY.search(t) and re.search(r"\b(?:qualify|qualification|score|assess|triage)\b", t, re.I) and len(re.findall(r"[\"“:]", t)) < 2:
        turn.emit({"t": "plan", "how": "rules", "tools": ["Qualify lead"]})
        turn.step("s1", label="Qualify lead", tool="qualify_lead", status="running")
        t_qualify_stored(turn, "s1", leads, user); return True
    if BOOK_ASK.search(t) and not NOT_A_BOOKING.search(t) and not re.search(r"[\w.+-]+@[\w-]+\.\w", t):
        from . import agent
        tool = agent.TOOLS.get("booking_book")
        if not tool: return False
        turn.emit({"t": "plan", "how": "rules", "tools": ["Calendar"]})
        turn.step("s1", label=f"Booking for {leads[0].get('name')} (from your leads)", tool="booking_book", status="running")
        tool(turn, "s1", {"lead_id": leads[0]["id"]}, user); return True
    return False


# ------------------------------------------------------------------ reply guard: no intent a lead's record does not show
_INTENT = re.compile(r"\b(?:explicitly|specifically|clearly|already|directly)?\s*(?:asked|asks|asking|enquired|inquired|requested|wants?|wanted|is ready|was ready|is keen|keen|interested|looking)\b[^.!?\n]{0,60}?"
                     r"\b(?P<what>book\w*|appointments?|availability|a slot|pric\w+|costs?|fees?|how much)\b", re.I)
_VAGUE = re.compile(r"\b(?:vague|unclear|not (?:very )?(?:clear|specific)|too general|hard to (?:tell|read)|ambiguous)\b", re.I)


def scrub_intent(text, context=""):
    """A sentence that says a stored lead asked about / wants booking or prices when their record does not say so, or that calls their
    recorded question vague, is replaced by their recorded note, quoted. Leads are the ones named in the reply or in `context`."""
    if not text or not (_INTENT.search(text) or _VAGUE.search(text)): return text
    leads = named(f"{text}\n{context}", 8)
    if not leads: return text
    out, done = [], set()
    for para in text.split("\n"):
        keep = []
        for s in re.split(r"(?<=[.!?])\s+", para):
            hit = None
            for l in leads:
                nm = str(l.get("name") or ""); fn = re.sub(r"^DEMO\s+", "", nm).split()[0]
                if not re.search(r"(?<![\w-])" + re.escape(fn) + r"(?![\w-])", s): continue
                rec = read(l)
                m = _INTENT.search(s)
                if m:
                    w = m.group("what").lower()
                    backed = rec["booking"] if re.match(r"book|appoint|avail|a slot", w) else rec["price"]
                    if not backed: hit = l; break
                if _VAGUE.search(s) and (rec["price"] or rec["booking"] or any("?" in q for q in rec["question"])): hit = l; break
            if hit is None: keep.append(s); continue
            if hit["id"] not in done:
                done.add(hit["id"])
                keep.append((f"{hit['name']}'s recorded note says: {_q(quote(hit))}" if note(hit) else f"Nothing is recorded about what {hit['name']} asked.")
                            + " " + " ".join(recorded_lines(read(hit))[:2]))
        out.append(" ".join(k for k in keep if k))
    return "\n".join(out)
