"""methodgap-v1: sales-conversation audit for DMs, setter chats, WhatsApp/SMS exports and call transcripts (text).

audit(text, rep=None, member=None) parses the conversation, works out who the rep is, and measures: talk ratio, questions asked (open vs
closed), qualification coverage (situation, problem, goals, budget, timeline, decision maker), whether it pitched or asked for the call
before qualifying, objections raised and whether each was answered with a question, where the prospect went quiet, follow-ups after that,
walls of text and reply speed (when timestamps exist). -> score 0-100, findings and fixes, plus a suggested next message.

Package 34 fidelity rules (convo_audit@2):
- A question the rep ASKED is not coverage. A topic counts as covered only when the prospect ANSWERED it (a substantive reply to that
  question, or they volunteered it). Asked-but-unanswered topics are listed separately and the next message asks again, with the reason.
- Budget is read factually: "£2k" (stated), "no budget" / "can't afford" (none), "not now" / "£2k but not yet" (deferred). A negated or
  deferred budget is an answer, never "budget known", and is never re-asked as if nothing was said.
- Speaker identity: an explicit rep= wins, then a rep-style label ("Rep:", "Me:", "Setter:"), then the question-count heuristic, which is
  reported as a guess and flagged ambiguous when it is close. A rep= that names nobody in the chat is refused, not guessed around.
- An explicit decline / opt-out / "stop" from the prospect suppresses every follow-up suggestion: the only next message is a polite close,
  no "one last useful message", and messages the rep sent after the no are a finding.
- When budget is still unknown the next message explains WHY the information is needed (the real resource need, in the member's own offer
  terms when a member profile is supplied) before asking; no universal minimum, no loan or credit talk.
- Every quoted line in the output is a verbatim slice of the pasted conversation (verify_quotes checks it).
- Everything here is deterministic ("basis": "rules"); no model judgment is mixed into these findings.
Programme rules applied: run DMs as a structured conversation that uncovers situation, problem and goals before any call ask; never
book an unqualified call just to hit volume; no pressure lines."""
from . import plurals as _pl
import re, statistics
from datetime import datetime

VERSION = "convo_audit@2"
BASIS = "rules"
LINE = [re.compile(r"^\[?(?P<d>\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}),?\s+(?P<t>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)\]?\s*(?:-\s*)?(?P<n>[^:]{1,40}):\s?(?P<m>.*)$", re.I),
        re.compile(r"^\[?(?P<t>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]m)?)\]?\s*(?:-\s*)?(?P<n>[^:]{1,40}):\s?(?P<m>.*)$", re.I),
        re.compile(r"^(?P<n>[A-Za-z][\w .'-]{0,38}):\s?(?P<m>.*)$")]
REP_NAMES = re.compile(r"^(?:me|rep|setter|closer|agent|sales|us|you \(rep\)|coach)$", re.I)
QUAL = {
    "situation": (r"\b(?:what do you do|tell me (?:a bit )?about|currently|right now|at the moment|how (?:long|many)|where are you|what's your (?:business|role|setup)|what (?:made|brought) you)\b", r"\b(?:i run|i own|i'm a|we are|we have|currently|right now|at the moment)\b"),
    "problem": (r"\b(?:struggl|challenge|problem|what's (?:stopping|holding)|biggest|frustrat|not working|issue|why now|what have you tried|tried so far)\w*", r"\b(?:struggl|problem|issue|can't|cannot|not working|frustrat|stuck|hard to|dried up)\w*"),
    "goals": (r"\b(?:goals?|what (?:do|would) you (?:want|like) to|hoping|where do you want|ideal|in (?:\d+|six|twelve) months|achieve|what would .* look like)\b", r"\b(?:i want|goal|hoping|would love|aim|looking to)\b"),
    "budget": (r"\b(?:budget|invest|spend|afford|price range|resources set aside|set aside)\w*", r"\b(?:budget|afford|can spend|invest|\$|£|€)\w*"),
    "timeline": (r"\b(?:when (?:are you|do you|would you)|timeline|how soon|by when|start date|this month|asap)\b", r"\b(?:asap|this month|next month|soon|by (?:the )?(?:end|summer|january|q\d))\b"),
    "decision_maker": (r"\b(?:anyone else|partner|spouse|wife|husband|business partner|decision|who else|just you)\b", r"\b(?:my (?:partner|wife|husband|spouse|cofounder)|just me|i decide)\b"),
}
PITCH = re.compile(r"\b(?:book (?:a|your)|hop on a (?:quick )?call|jump on a (?:quick )?call|schedule a call|calendly|calendar link|link to book|grab a time|strategy call|discovery call|our (?:program|programme|offer|package)|it costs|the price is|investment is)\b", re.I)
OBJ = [("price", r"\b(?:too expensive|can't afford|cost too|price|money's tight|budget)\b"), ("time", r"\b(?:no time|too busy|don't have time)\b"),
       ("think_about_it", r"\b(?:think about it|let me think|get back to you|not sure)\b"), ("partner", r"\b(?:ask my|talk to my|check with my) (?:partner|wife|husband|spouse|cofounder)\b"),
       ("trust", r"\b(?:scam|legit|trust|sounds too good)\b"), ("timing", r"\b(?:not now|not the right time|maybe later|next year)\b"),
       ("tried_before", r"\b(?:tried (?:it|that|this) before|didn't work for me|been burned)\b")]
PRESSURE = re.compile(r"\b(?:last chance|only \d+ spots? left|offer expires (?:tonight|today)|you'll regret|don't miss out|act now|before it's too late)\b", re.I)
# an explicit no: the prospect ends it. Timing ("not now") and price ("can't afford") are objections, not opt-outs.
OPT_OUT = re.compile(r"(?:^\W*stop\W*$|\b(?:please stop|stop (?:messaging|texting|contacting|dming|emailing)(?: me)?|unsubscribe|opt(?:ing)? out|not interested|no thanks|no thank you|"
                     r"don'?t (?:message|contact|text|dm|email) me(?: again)?|do not (?:message|contact|text) me|leave me alone|remove me|take me off|not for me|i'?m (?:out|good thanks)|"
                     r"stop (?:following up|chasing)|no longer interested|please don'?t (?:message|contact|text) me)\b)", re.I)
# a reply that gives no information: the question stays unanswered
DEFLECT = re.compile(r"^\W*(?:why(?: do you (?:ask|need(?: to know)?|want to know))?|why\?*|what do you mean|how come|huh|hm+|lol|haha|idk|i don'?t know|not sure|we'?ll see|depends|"
                     r"(?:i'?d )?rather not(?: say)?|none of your business|that'?s private|pass|next question|let'?s not|(?:i )?don'?t want to (?:say|share|get into that)|"
                     r"what'?s it to you|does it matter|why does that matter)\W*$", re.I)
MONEY = re.compile(r"(?:[£$€]\s?\d[\d,]*(?:\.\d+)?\s*k?\b|\b\d[\d,]*(?:\.\d+)?\s*k?\s*(?:pounds|quid|dollars|euros|gbp|usd|eur)\b|\b\d{1,3}k\b)", re.I)
BUDGET_NONE = re.compile(r"\b(?:no budget|don'?t have (?:a |any |the )?(?:budget|money|funds|cash)|haven'?t (?:set|got|put)|nothing set aside|can'?t afford|cannot afford|no money|no spare|zero budget|"
                         r"not (?:got|have) (?:a |the )?(?:budget|money)|there'?s no budget|skint|broke)\b", re.I)
BUDGET_DEFER = re.compile(r"\b(?:not (?:yet|now|right now|at the moment|this month|this quarter|until)|later|next (?:month|quarter|year)|after (?:the|my|our)|once (?:the|my|our|i|we)|maybe later|down the line|in a few months)\b", re.I)
YES = re.compile(r"^\W*(?:yes|yeah|yep|yup|sure|of course|i do|we do|definitely)\b", re.I)
NO = re.compile(r"^\W*(?:no|nope|nah|not really)\b", re.I)
QUESTION_ONLY = re.compile(r"^[^.!]*\?\s*$")

WHY = {"situation": "so I know what I'm actually working with", "problem": "so I'm not guessing at what's in the way",
       "goals": "so I can tell you honestly whether what we do gets you there", "timeline": "so I can be realistic with you about pace",
       "decision_maker": "so nobody who needs to be in the loop gets left out"}
NEXT_Q = {"situation": "What does your business look like right now?", "problem": "What's the biggest thing getting in the way at the moment?",
          "goals": "Where would you like this to be in six months?", "budget": "Have you set anything aside to fix this, roughly?",
          "timeline": "How soon do you want this sorted?", "decision_maker": "Is anyone else involved in the decision?"}

def _ts(d, t):
    t = (t or "").replace(".", "").upper().strip()
    for f in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%y %I:%M %p", "%m/%d/%y %I:%M %p", "%d/%m/%Y %H:%M:%S", "%H:%M", "%I:%M %p"):
        try: return datetime.strptime(f"{d} {t}".strip() if d else t, f)
        except ValueError: continue
    return None

def parse(text):
    msgs = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line: continue
        m = None
        for rx in LINE:
            m = rx.match(line)
            if m: break
        if m and len(m.group("n").split()) <= 4 and not re.search(r"https?$", m.group("n")):
            msgs.append({"who": m.group("n").strip(), "text": m.group("m").strip(), "ts": _ts(m.groupdict().get("d"), m.groupdict().get("t"))})
        elif msgs: msgs[-1]["text"] += " " + line
    msgs = [x for x in msgs if x["text"] and not re.match(r"^<?(?:media omitted|image omitted|this message was deleted)>?$", x["text"], re.I)]
    return msgs

def _rep(msgs, rep):
    """-> (rep name, basis, ambiguous). basis: 'explicit' (rep= given), 'label' (Rep:/Me:/Setter:), 'question_count' (a guess)."""
    names = list(dict.fromkeys(x["who"] for x in msgs))
    if rep is not None and str(rep).strip():
        want = str(rep).strip().lower()
        hit = next((n for n in names if n.lower() == want), None) or next((n for n in names if want in n.lower() or n.lower() in want), None)
        if hit is None:
            raise ValueError(f"'{str(rep).strip()[:40]}' isn't one of the people in this conversation ({', '.join(names[:6])}). Give the rep's name as it appears in the chat.")
        return hit, "explicit", False
    for n in names:
        if REP_NAMES.match(n): return n, "label", False
    q = {n: sum(x["text"].count("?") for x in msgs if x["who"] == n) for n in names}
    ranked = sorted(names, key=lambda n: (-q[n], names.index(n)))
    top = ranked[0] if ranked else None
    ambiguous = len(ranked) >= 2 and (q[top] == 0 or q[top] - q[ranked[1]] <= 1)
    return top, "question_count", ambiguous

def _norm(s): return re.sub(r"\s+", " ", str(s or "")).strip().lower()

def _money(s):
    m = MONEY.search(s or "")
    return m.group(0).strip() if m else None

def _budget_status(reply):
    """Factual read of what the prospect said about budget: stated / stated_deferred / none / deferred / has_budget / unknown."""
    t = reply or ""
    amt = _money(t)
    if BUDGET_NONE.search(t): return "none", amt
    if amt and (BUDGET_DEFER.search(t) or re.search(r"\bbut\b", t, re.I) and re.search(r"\bnot\b", t, re.I)): return "stated_deferred", amt
    if amt: return "stated", amt
    if BUDGET_DEFER.search(t): return "deferred", None
    if NO.match(t): return "none", None
    if YES.match(t): return "has_budget", None
    return "unknown", None

def _is_answer(reply):
    """A substantive reply: not a deflection, not just a question back, not empty."""
    t = (reply or "").strip()
    if not t or DEFLECT.match(t): return False
    if QUESTION_ONLY.match(t) and len(t.split()) <= 8: return False
    return True

def _fmt_price(p, cur=""):
    """A17: the symbol the member typed, else their profile currency, else none (never an assumed £)."""
    if p in (None, ""): return ""
    try:
        v = float(str(p).replace(",", "").replace("£", "").replace("$", "").replace("€", "").strip())
        c = "£" if "£" in str(p) else "$" if "$" in str(p) else "€" if "€" in str(p) else cur
        return f"{c}{int(v):,}" if v == int(v) else f"{c}{v:,.2f}"
    except ValueError: return str(p).strip()[:40]

def budget_ask(member=None, prospect=None):
    """Why-then-ask budget message (pgdzgtnbry:5-8,15-35): state the actual resource need before asking the private question.
    Member-specific when a profile with offer/price is supplied; otherwise an honest generic reason. Never a universal minimum or a loan/credit line."""
    m = member or {}
    offer = str(m.get("offer") or m.get("core_offer") or "").strip()[:80]
    from .workers import SYMBOL
    price = _fmt_price(m.get("price"), SYMBOL.get(str(m.get("currency") or "").upper(), ""))
    biz = str(m.get("business_name") or "").strip()[:60]
    if offer and price: why = f"Here's why I ask: {offer} is {price}, so I'd rather tell you straight whether it fits than waste your time."
    elif offer: why = f"Here's why I ask: {offer} takes real time and money to do properly, so I'd rather tell you straight whether it fits than waste your time."
    elif biz: why = f"Here's why I ask: what {biz} does takes real time and money to do properly, so I'd rather tell you straight whether it fits than waste your time."
    else: why = "Here's why I ask: fixing this properly takes real time and money, and I'd rather tell you straight whether it fits than waste your time."
    return f"{why} {NEXT_Q['budget']}"

def _close_line(member=None):
    offer = str((member or {}).get("offer") or "").strip()[:80]
    return (f"Sounds like it could be a fit. Would a short call this week to see whether {offer} is right for you be useful?" if offer
            else "Sounds like it could be a fit. Would a short call this week to map out next steps be useful?")

def audit(text, rep=None, member=None):
    msgs = parse(text)
    if len(msgs) < 2: raise ValueError("Paste the conversation with one message per line as 'Name: message' (WhatsApp, Instagram or SMS exports work).")
    r, basis, ambiguous = _rep(msgs, rep); names = list(dict.fromkeys(x["who"] for x in msgs))
    prospect = next((n for n in names if n != r), None)
    R = [i for i, x in enumerate(msgs) if x["who"] == r]; P = [i for i, x in enumerate(msgs) if x["who"] != r]
    rw = sum(len(msgs[i]["text"].split()) for i in R); pw = sum(len(msgs[i]["text"].split()) for i in P)
    talk = round(rw / max(1, rw + pw), 2)
    qs = [(i, s.strip()) for i in R for s in re.findall(r"[^.?!]*\?", msgs[i]["text"])]
    open_q = [q for _, q in qs if re.match(r"^\s*(?:what|how|why|tell me|walk me|where|which)\b", q, re.I)]
    quotes = []
    def Q(i, n=120):
        s = msgs[i]["text"][:n]; quotes.append(s); return s
    # ---- qualification: asked vs answered
    qual = {}
    for k, (qrx, arx) in QUAL.items():
        asked_at = next((i for i in R if re.search(qrx, msgs[i]["text"], re.I) and "?" in msgs[i]["text"]), None)
        reply_at = next((i for i in P if i > asked_at), None) if asked_at is not None else None
        answered_at = reply_at if (reply_at is not None and _is_answer(msgs[reply_at]["text"])) else None
        said_at = next((i for i in P if re.search(arx, msgs[i]["text"], re.I)), None)   # volunteered without being asked
        if answered_at is None and said_at is not None and not DEFLECT.match(msgs[said_at]["text"]): answered_at = said_at
        qual[k] = {"asked": asked_at is not None, "answered": answered_at is not None, "asked_at": asked_at, "answered_at": answered_at,
                   "said": Q(answered_at) if answered_at is not None else None}
    # ---- budget: factual vs negated
    b = qual["budget"]; bstatus, bamount = "unknown", None
    if b["answered"]:
        bstatus, bamount = _budget_status(msgs[b["answered_at"]]["text"])
        if bstatus == "unknown": bstatus = "answered_unclear"
    budget = {"status": bstatus, "amount": bamount, "said": b["said"]}
    covered = [k for k, v in qual.items() if v["answered"]]
    asked_unanswered = [k for k, v in qual.items() if v["asked"] and not v["answered"]]
    core_ok = all(qual[k]["answered"] for k in ("situation", "problem", "goals"))
    pitch_at = next((i for i in R if PITCH.search(msgs[i]["text"])), None)
    core_done_at = max([qual[k]["answered_at"] for k in ("situation", "problem", "goals") if qual[k]["answered_at"] is not None] or [10**9])
    early_pitch = pitch_at is not None and (pitch_at < core_done_at or sum(1 for i in P if i < pitch_at) < 2)
    # ---- explicit decline / opt-out
    optout_at = next((i for i in P if OPT_OUT.search(msgs[i]["text"])), None)
    after_optout = [i for i in R if optout_at is not None and i > optout_at]
    opted_out = optout_at is not None
    # ---- objections
    objections = []
    for i in P:
        for kind, rx in OBJ:
            if re.search(rx, msgs[i]["text"], re.I):
                nxt = next((j for j in R if j > i), None)
                handled = nxt is not None and "?" in msgs[nxt]["text"] and not PRESSURE.search(msgs[nxt]["text"])
                objections.append({"kind": kind, "at": i, "said": Q(i), "answered_with_question": handled}); break
    last_p = P[-1] if P else -1
    trailing = [i for i in R if i > last_p]
    ghost = {"went_quiet_after": Q(last_p) if trailing and last_p >= 0 else None, "follow_ups_after": len(trailing),
             "last_rep_before_silence": Q(trailing[0], 160) if trailing else None}
    walls = [{"starts": Q(i, 80), "words": len(msgs[i]["text"].split())} for i in R if len(msgs[i]["text"].split()) > 60]
    pressure = [Q(i, 100) for i in R if PRESSURE.search(msgs[i]["text"])]
    lat = []
    for i in R:
        prev = i - 1
        if prev >= 0 and msgs[prev]["who"] != r and msgs[i]["ts"] and msgs[prev]["ts"]:
            d = (msgs[i]["ts"] - msgs[prev]["ts"]).total_seconds() / 60
            if 0 <= d < 60 * 24 * 14: lat.append(d)
    med = round(statistics.median(lat), 1) if lat else None
    score, fixes, good, notes = 100, [], [], []
    if ambiguous or basis == "question_count":
        notes.append(f"Who's the rep: I've assumed {r} (whoever asked more questions). " + ("That's a close call, so say" if ambiguous else "Say") + " rep=<name> if that's wrong.")
    if talk > 0.65: score -= 15; fixes.append(f"You did {int(talk*100)}% of the talking. Ask more and say less; aim for under 60%.")
    else: good.append(f"Balanced talk ratio ({int(talk*100)}% you).")
    if len(qs) < 2: score -= 15; fixes.append("Ask more questions. Each reply should end with one question that moves the conversation on.")
    if qs and len(open_q) / len(qs) < 0.4: score -= 5; fixes.append("Most questions were yes/no. Use open questions (what, how, why) to get them talking.")
    miss_core = [k for k in ("situation", "problem", "goals") if k not in covered]
    miss_more = [k for k in ("budget", "timeline", "decision_maker") if k not in covered]
    if opted_out and (miss_core or miss_more):   # no more asking this prospect: a lesson for the next conversation only
        score -= 8 * len(miss_core) + 3 * len(miss_more)
        fixes.append("They opted out before you'd uncovered " + ", ".join(m.replace("_", " ") for m in miss_core + miss_more) + ". Nothing more to ask this prospect; get these earlier next time.")
    else:
        if miss_core: score -= 8 * len(miss_core); fixes.append("Not uncovered yet: " + ", ".join(m.replace("_", " ") for m in miss_core) + ". Get these before any call ask.")
        else: good.append("Covered situation, problem and goals.")
        if miss_more: score -= 3 * len(miss_more); fixes.append("Still unknown: " + ", ".join(m.replace("_", " ") for m in miss_more) + ". Ask before (or on) the call.")
    if asked_unanswered and not opted_out:
        score -= 4 * len(asked_unanswered)
        fixes.append("Asked but never answered: " + ", ".join(m.replace("_", " ") for m in asked_unanswered) + ". A question asked isn't a box ticked; ask again, differently, and say why you need it.")
    if budget["status"] in ("none", "deferred", "stated_deferred"):
        what = {"none": "they said there's no budget", "deferred": "they said not now", "stated_deferred": f"they named {budget['amount']} but not yet"}[budget["status"]]
        notes.append(f"Budget: {what} (\"{budget['said']}\"). That's an answer: don't ask it again as if they hadn't said it; ask what would need to change.")
    if early_pitch: score -= 15; fixes.append("You pitched or asked for the call before you understood their situation, problem and goals. Earn the ask first.")
    elif pitch_at is not None: good.append("Asked for the call after qualifying.")
    if pitch_at is not None and not core_ok: fixes.append("Don't book unqualified calls to hit numbers; they waste closer time and lower show and close rates.")
    if pitch_at is None and core_ok and not trailing and not opted_out: score -= 5; fixes.append("They look qualified but you never invited them to the next step. Make a clear, low-pressure ask.")
    unh = [o for o in objections if not o["answered_with_question"]]
    if unh: score -= 8 * len(unh); fixes.append("Objections answered without a question: " + ", ".join(o["kind"].replace("_", " ") for o in unh) + ". Acknowledge, then ask what's behind it.")
    if opted_out:
        if after_optout:
            score -= 15
            fixes.append(f"They said no at message {optout_at + 1} (\"{Q(optout_at, 80)}\") and you sent {_pl.n(len(after_optout), 'more message')} after it. Stop at the first clear no: one polite close at most, then leave it.")
        else: good.append("You stopped when they said no.")
    else:
        if 2 <= ghost["follow_ups_after"] <= 3 and ghost["went_quiet_after"] is not None: fixes.append("They went quiet. Send one or two value-first follow-ups over the next week, not 'just checking in'.")
        if ghost["follow_ups_after"] >= 4: score -= 6; fixes.append(f"{ghost['follow_ups_after']} follow-ups with no reply. Stop chasing; send one last useful message and park it.")
    if walls: score -= min(10, 4 * len(walls)); fixes.append(f"{_pl.n(len(walls), 'wall-of-text message')}. Keep DMs short: two or three lines.")
    if pressure: score -= 15; fixes.append("Pressure lines found. Remove fake urgency; it breaks trust and platform rules.")
    if med is not None and med > 240: score -= 5; fixes.append(f"Median reply time {med:.0f} min. Faster replies (under an hour in working hours) keep conversations alive.")
    stage = "closed_no" if opted_out else ("qualified" if core_ok and not miss_more else ("discovering" if covered else "opening"))
    # ---- next message
    want = miss_core + miss_more
    pname = (prospect or "").split()[0] if prospect and not REP_NAMES.match(prospect) and re.match(r"^[A-Za-z][a-z'-]+$", prospect.split()[0]) else ""
    if opted_out:
        next_msg = f"Understood{', ' + pname if pname else ''}. I'll leave it there and won't message again. All the best."
        next_kind = "polite_close"
    elif want:
        k = want[0]
        if k == "budget" and budget["status"] in ("none", "deferred", "stated_deferred"): want = want[1:]; k = want[0] if want else None
        if k is None:
            next_msg = "Totally understand this isn't something to spend on right now. Would it help if I sent one thing you can do yourself in the meantime? No pressure either way."
            next_kind = "value_no_pitch"
        elif k == "budget":
            next_msg = f"Thanks for sharing that. {budget_ask(member, prospect)}"; next_kind = "why_then_ask"
        elif k in asked_unanswered:
            next_msg = f"Thanks for sharing that. I asked earlier {WHY[k]}: {NEXT_Q[k][0].lower() + NEXT_Q[k][1:]}"; next_kind = "re_ask_with_reason"
        else:
            next_msg = f"Thanks for sharing that. {NEXT_Q[k]}"; next_kind = "question"
    else:
        next_msg = _close_line(member); next_kind = "call_ask"
    return {"version": VERSION, "basis": BASIS, "model_judgment": None, "score": max(0, score), "stage": stage, "rep": r, "prospect": prospect, "people": names,
            "speaker_basis": basis, "speaker_ambiguous": ambiguous, "messages": len(msgs), "talk_ratio_rep": talk,
            "questions": len(qs), "open_questions": len(open_q), "coverage": {k: v["answered"] for k, v in qual.items()}, "qualification": qual,
            "asked_unanswered": asked_unanswered, "budget": budget,
            "pitched_at_message": (pitch_at + 1) if pitch_at is not None else None, "early_pitch": early_pitch, "objections": objections, "ghost": ghost,
            "opted_out": opted_out, "opted_out_at_message": (optout_at + 1) if optout_at is not None else None, "messages_after_opt_out": len(after_optout),
            "suppress_follow_up": opted_out, "walls_of_text": len(walls), "walls": walls, "pressure_lines": pressure, "median_reply_minutes": med,
            "went_well": good, "fixes": fixes, "notes": notes, "next_message": next_msg, "next_message_kind": next_kind, "quotes": quotes}

def verify_quotes(a, text):
    """Every quoted line the audit reports must be a verbatim slice of the pasted conversation. -> list of quotes that are NOT (empty = clean)."""
    hay = _norm(text)
    return [q for q in (a.get("quotes") or []) if q and _norm(q) not in hay]

def markdown(a):
    qual = a.get("qualification") or {}
    def mark(k):
        v = qual.get(k) or {}
        return "✅ " if v.get("answered") else ("❓ " if v.get("asked") else "⬜ ")
    cov = " · ".join(mark(k) + k.replace("_", " ") for k in a["coverage"])
    who = f"**Who's who:** rep = {a['rep']}" + (f", prospect = {a['prospect']}" if a.get("prospect") else "") + \
          {"explicit": " (as you told me)", "label": " (from the label)", "question_count": " (my guess from who asked more questions" + ("; close call" if a.get("speaker_ambiguous") else "") + ")"}.get(a.get("speaker_basis"), "")
    L = [f"## Conversation audit: {a['score']}/100 ({a['stage'].replace('_', ' ')})", "", f"{a['messages']} messages · you talked {int(a['talk_ratio_rep']*100)}% · {a['questions']} question{'s' if a['questions'] != 1 else ''} ({a['open_questions']} open)"
         + (f" · median reply {a['median_reply_minutes']:.0f} min" if a["median_reply_minutes"] is not None else ""), "", who, "",
         "**Qualification** (✅ answered · ❓ asked, no answer · ⬜ not asked): " + cov, ""]
    b = a.get("budget") or {}
    if b.get("status") not in (None, "unknown"):
        L += ["**Budget:** " + {"stated": f"stated ({b.get('amount')})", "stated_deferred": f"named {b.get('amount')} but not yet", "none": "none (they said so)", "deferred": "not now (they said so)",
                                 "has_budget": "they have one (no figure)", "answered_unclear": "answered, unclear"}.get(b["status"], b["status"]) + (f" · \"{b['said']}\"" if b.get("said") else ""), ""]
    if a.get("opted_out"): L += [f"**They opted out** at message {a['opted_out_at_message']}. No follow-up beyond a polite close; nothing else is suggested.", ""]
    if a["went_well"]: L += ["**Went well**"] + [f"- {g}" for g in a["went_well"]] + [""]
    if a["fixes"]: L += ["**Fix next time**"] + [f"- {f}" for f in a["fixes"]] + [""]
    if a.get("notes"): L += ["**Notes**"] + [f"- {n}" for n in a["notes"]] + [""]
    if a["objections"]: L += ["**Objections**"] + [f"- {o['kind'].replace('_',' ')}: \"{o['said'][:80]}\" " + ("(answered with a question ✅)" if o["answered_with_question"] else "(not explored ⚠️)") for o in a["objections"]] + [""]
    L += ["**Polite close (send this, then nothing more)**" if a.get("opted_out") else "**Suggested next message**", f"> {a['next_message']}", "",
          "_Basis: deterministic checks on the text (rules). No model judgment is included in these findings._"]
    return "\n".join(L) + "\n"
