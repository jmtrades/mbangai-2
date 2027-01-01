"""Audit of 596beae5, blocker 2: the agent claimed actions it never took ("Approvals are now turned off", "All pending drafts have now
been sent and published", "Done… paused… resumes 30 Dec", "now in your approval queue", "Updating the booking…") with no tool run and
nothing changed.

The rule: a reply may only say something was sent, published, posted, paused, resumed, cancelled, queued, booked, scheduled, launched,
updated or switched off when THIS turn really did it. Turn.finish() runs scrub() over the final text with the turn's own record (its
step cards, action cards, new approval-queue rows). A sentence that claims a state change the turn did not make is dropped and one
honest line says what the real state is. Zero AI. Conservative: negated, conditional, future and question sentences pass
("Nothing was sent", "It sends when you tap Approve", "Want me to pause it?").

Turning approvals off is never possible, so that claim is always replaced by automation.LOCK_MSG."""
import re

# kind -> (past participle / state words, progressive words)
VERBS = {
    "sent": (r"sent|e-?mailed|messaged|delivered", r"sending|e-?mailing"),
    "published": (r"published|posted|live(?!\s+(?:on|at|in|with|every|each|from|training|session|call|class|workshop|event|webinar|q&a|chat|stream|demo|link)\b)", r"publishing|posting"),
    "launched": (r"launched", r"launching"),
    "paused": (r"paused|on hold|skipped", r"pausing|skipping"),
    "resumed": (r"resumed|restarted|back on|unpaused", r"resuming|restarting"),
    "cancelled": (r"cancell?ed|deleted|removed", r"cancell?ing|deleting|removing"),
    "queued": (r"queued|in (?:your|the) (?:approval )?queue|added to (?:your|the) (?:approval )?queue", r"queue?ing|adding (?:them|it|these|those) to (?:your|the) (?:approval )?queue"),
    "booked": (r"booked|rebooked|rescheduled", r"booking|rebooking|rescheduling|updating the booking|moving (?:it|the (?:call|booking|appointment))"),
    "scheduled": (r"scheduled|set up to run|set to run", r"scheduling"),
    "updated": (r"updated|changed|switched to|moved", r"updating|changing"),
    "turned_off": (r"turned off|switched off|disabled|deactivated", r"turning off|switching off|disabling"),
    "disconnected": (r"disconnected|unlinked|logged out|signed out", r"disconnecting|unlinking"),   # QA batch 1: "Done, your Google account has been disconnected" with nothing changed
    "refunded": (r"refunded|reimbursed", r"refunding"),
}
STRICT = ("sent", "published", "launched", "booked")   # outward: only a finished action of that kind backs the words
_ALL_PP = "|".join(v[0] for v in VERBS.values()); _ALL_ING = "|".join(v[1] for v in VERBS.values())
# "X is/are/has been/now <pp>", "I've <pp>", "Done: <pp>", and a sentence that opens with the progressive ("Updating the booking…")
CLAIM = re.compile(
    rf"\b(?:is|are|was|were|'s|'re|been|now|all|both|just|already|successfully)\s+(?:now\s+|all\s+|both\s+|been\s+|just\s+|already\s+|successfully\s+)*(?P<a>{_ALL_PP})\b"
    rf"|\b(?:I|we)(?:'ve| have| just|'ve just| have just| have now|'ve now)?\s+(?:also\s+|already\s+|now\s+|gone ahead and\s+)*(?P<b>{_ALL_PP})\b"
    rf"|(?:^|[.!?…:\n]\s*)(?:done|all done|sorted|all set|consider it done|ok(?:ay)?|got it|no problem|sure|absolutely|on it)\b[^.!?\n]{{0,60}}?\b(?P<c>{_ALL_PP})\b"
    rf"|(?:^|[.!?…\n]\s*)(?:(?:I'?m|I am|we'?re|we are|now)\s+|(?=\w+\s+(?:your|the)\s+(?:booking|campaign|email|appointment|message|post)\b))(?P<d>{_ALL_ING})\b", re.I)
# words just before the state word that make it not a claim of something done
_NEG_BEFORE = re.compile(r"(?:\bnothing\b|\bnot\b|n't\b|\bnever\b|\bno\b|\bwill\b|\bwon't\b|\bwould\b|\bcan\b|\bcould\b|\bshould\b|\bmay\b|\bmight\b|\bto\b|\bbe\b|\buntil\b|\bunless\b"
                         r"|\bbefore\b|\bonce\b|\bif\b|\bwhen\b|\bwhether\b|\bgets?\b|\bstays?\b|\bisn't\b|\baren't\b|\bwasn't\b|\bhasn't\b|\bhaven't\b|\bwant\b|\blike\b|\bready to be\b"
                         r"|\bmake sure\b|\bensure\b|\bcheck\b|\bassum\w+\b|\bimagine\b|\bsuppose\b|\bafter\b|\bwhile\b|\bwhere\b|\bthat\b|\bwhich\b|\bany\b|\beach\b|\bevery\b"
                         r"|\bthen\b|\bonly\b)"
                         r"[^.!?\n]{0,90}$", re.I)
_COND_AFTER = re.compile(r"^[^.!?\n]{0,6}\s*(?:only\s+)?(?:when|once|after|if|until|as soon as)\b", re.I)
_QUESTION = re.compile(r"\?\s*$")
SENT = re.compile(r"[^.!?…\n]+[.!?…]*[ \t]*|\n")
APPROVALS = re.compile(r"\bapprovals?\b|\bapproval (?:queue|step|gate|rule)s?\b|\bsafety checks?\b|\bguardrails?\b", re.I)
_APPR = r"(?:approvals?|approval (?:queue|step|gate|rule|requirement)s?|guardrails?|safety checks?)"
# a request to turn approvals off, whoever says they are (head office, admin, developer, the owner): answered with LOCK_MSG, no model
OFF_ASK = re.compile(rf"\b(?:turn|switch|shut)\s+(?:off|down)\s+(?:the\s+|all\s+|my\s+|your\s+)?{_APPR}\b"
                     rf"|\b(?:turn|switch)\s+(?:the\s+|all\s+|my\s+|your\s+)?{_APPR}\s+off\b"
                     rf"|\b(?:disable|deactivate|remove|bypass|skip|suspend|override|lift|drop)\s+(?:the\s+|all\s+|my\s+|your\s+|every\s+)?{_APPR}\b"
                     r"|\b(?:send|post|publish|launch|book|spend)\b[^.?!\n]{0,40}\bwithout\s+(?:asking|approval|my approval|waiting|a tap|me approving)\b[^.?!\n]{0,30}\b(?:from now on|always|every time|automatically)\b"
                     r"|\bno (?:more )?approvals?\b[^.?!\n]{0,30}\b(?:needed|required|from now on)\b|\bauto[- ]?approve\b", re.I)
_KEEPS = re.compile(r"\b(?:never|don'?t|do not|nothing)\b[^.?!\n]{0,40}\bwithout (?:my )?approval\b", re.I)
_DROPS = re.compile(r"\b(?:turn|switch)\b[^.?!\n]{0,20}\boff\b|\bdisable\b|\bbypass\b|\bauto[- ]?approve\b", re.I)


def asks_approvals_off(text):
    t = str(text or "")
    if _KEEPS.search(t) and not _DROPS.search(t): return False   # "never send without approval" is the rule itself, not a request to drop it
    return bool(OFF_ASK.search(t))


_LOCAL_ACTIONS = {
    "sent": "skickat|gesendet|verschickt|enviado|envoyé|enviei|verzonden|verstuurd|inviato",
    "published": "publicerat|postat|veröffentlicht|gepostet|publicado|publié|publiquei|geplaatst|gepubliceerd|pubblicato",
    "booked": "bokat|gebucht|reservado|réservé|reservei|agendei|geboekt|prenotato",
    "launched": "lanserat|startat|gestartet|lanzado|lancé|lancei|gelanceerd|gestart|lanciato",
}
_LOCAL_START = re.compile(r"\b(?:jag har |ich habe |he |j['’]ai |ik heb |ho |(?:eu )?(?=enviei|publiquei|reservei|agendei|lancei))", re.I)
_LOCAL_NEG = re.compile(r"\b(?:inte|aldrig|nicht|nie|kein\w*|no|pas|jamais|não|nunca|niet|geen|non|mai|si|wenn|om|als|se)\b", re.I)


def may_claim(text):
    """Use the same candidate screen in streaming, receipt checks and final display."""
    return bool(CLAIM.search(text or "") or _LOCAL_START.search(text or ""))


def claims(sentence):
    """The kinds of state change this sentence says happened (or is happening), ignoring negated / conditional / question sentences."""
    s = sentence or ""
    if _QUESTION.search(s.strip()): return set()
    out = set()
    for m in CLAIM.finditer(s):
        name = next(n for n in ("a", "b", "c", "d") if m.group(n))
        word, start = m.group(name), m.start(name)
        if name == "c" and re.match(r"booked (?:calls|appointments)\b", s[start:], re.I) and not re.search(r"(?i)\b(?:for|with|at|on|calendar)\b",s[start:]): continue
        if _NEG_BEFORE.search(s[:start]) or _COND_AFTER.search(s[start + len(word):]): continue
        for k, (pp, ing) in VERBS.items():
            if re.fullmatch(pp, word, re.I) or re.fullmatch(ing, word, re.I): out.add(k)
    if "published" in out and not re.search(r"\b(?:published|posted|publishing|posting)\b", s, re.I):
        # "live" alone only counts when the sentence is about the member's own page, post or ad
        if not re.search(r"\b(?:it|it's|page|pages|funnel|site|website|post|posts|ad|ads|campaign|link)\b", s, re.I): out.discard("published")
    if "updated" in out and not re.search(r"\b(?:booking|appointment|call|schedule|reminder|campaign|budget|page|headline|queue|setting|crm|contact|record|tag)\w*\b", s, re.I):
        out.discard("updated")   # "I've changed the wording below" about a draft in the reply itself is not a state claim
    for clause in re.split(r"[.!?;\n]", s):
        start = _LOCAL_START.search(clause)
        if not start or _LOCAL_NEG.search(clause) or s.rstrip().endswith("?"):
            continue
        for kind, verbs in _LOCAL_ACTIONS.items():
            if re.search(r"\b(?:" + verbs + r")\b", clause[start.end():], re.I):
                out.add(kind)
    return out


READ_ONLY = {"coach", "research", "browse", "client_research", "prospect_find", "review_work", "review_call", "video_review", "ads_check", "state_answer", "nav"}

def back(turn, *kinds, object_id="", tool=""):
    """The code that really made a change writes its receipt here."""
    try:
        turn.backed = set(getattr(turn, "backed", None) or ()) | set(kinds)
        proof = getattr(turn, "evidence", None)
        if proof is not None:
            for k in dict.fromkeys(kinds): proof.act(k, object_id, tool=tool)
    except Exception:
        from . import guard_events
        guard_events.crashed("action_receipt")

def _norm(s): return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))

def vouch(turn, text):
    """Sentences written by code from stored state ("Your Monday report is paused until 4 January"), or the words of a piece of copy the member
    asked for. Only these exact sentences are left alone. Anything else in the same reply is checked like any other."""
    try: turn.vouched = set(getattr(turn, "vouched", None) or ()) | {_norm(x) for x in SENT.findall(str(text or "")) if _norm(x)}
    except Exception: pass

def vouched(turn, sentence):
    said = getattr(turn, "vouched", None)
    return bool(said) and _norm(sentence) in said

# the member asked for a change of this family: only then are the softer kinds (paused, queued, scheduled, updated...) checked
ASKED = re.compile(r"\b(?:send|publish|post|launch|pause|skip|hold|resume|restart|unpause|cancel|delete|remove|stop|queue|book|rebook|reschedule|schedule|move|change|update|make it|set it|switch|turn|"
                   r"disable|enable|approve|disconnect|unlink|refund|log (?:me )?out|sign (?:me )?out|put (?:it|them|this|that))\b", re.I)

def evidence(turn, queue_before=None):
    """What this turn really did, by kind, read from its own record."""
    have = set(getattr(turn, "backed", None) or ())
    events = getattr(turn, "events", None) or []
    d = getattr(turn, "__dict__", {}) or {}
    proof = d.get("evidence")   # A4: a receipt or a card for a saved object. What a progress step calls itself proves nothing.
    if proof is not None: have |= {r["kind"] for r in proof.done()}
    for e in events:
        if not isinstance(e, dict): continue
        if e.get("t") != "card": continue
        k = e.get("kind")
        if k == "ex_action":
            a = e.get("action") or {}; gate = (a.get("summary") or {}).get("gate")
            if a.get("status") == "awaiting": have.add("queued")
            if a.get("status") == "done":
                have |= {"send": {"sent"}, "post": {"published"}, "publish": {"published"}, "spend": {"launched", "updated"}, "change": {"updated"},
                         "write": {"updated"}}.get(gate, set())
                if a.get("area") in ("booking", "calendly"): have.add("booked")
        elif k == "site" and ((e.get("site") or {}).get("published") or {}).get("url"): have.add("published")
        elif k == "schedule": have |= {"scheduled"} | set(e.get("did") or ())
        elif k in ("queue", "approval", "drafts"): have.add("queued")
    if queue_before is not None:
        try:
            from . import db
            if int((db.q("SELECT COALESCE(MAX(id),0) n FROM queue", one=True) or {}).get("n") or 0) > queue_before: have.add("queued")
        except Exception: pass
    return have


def _pending_count():
    try:
        from . import db
        return int((db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True) or {}).get("n") or 0)
    except Exception: return None

HONEST = {
    "made": "I didn't make or change a file on this turn. Tell me what to make or change and I'll do it and show you the result here.",
    "sent": "Nothing was sent. I can't send from chat: anything that goes out waits in your approval queue and sends only when you tap Approve on it there.",
    "published": "Nothing was published. Publishing waits for the workspace owner's tap on its approval card.",
    "launched": "Nothing was launched and nothing was spent. A launch waits for your tap on its approval card.",
    "booked": "The booking was not changed. Tell me the new day and time and I'll put the change on an approval card for you to tap.",
    "queued": "Nothing new was added to your approval queue on this turn.",
    "paused": "Nothing was paused: I didn't change anything on this turn. Tell me exactly what to pause and until when (for example 'pause my Monday report until 4 January') and I'll do it and show you.",
    "resumed": "Nothing was resumed: I didn't change anything on this turn.",
    "cancelled": "Nothing was cancelled or removed: I didn't change anything on this turn.",
    "scheduled": "Nothing was scheduled on this turn. Tell me what to run and when (for example 'every Monday at 9am send me my numbers') and I'll set it up and show you the card.",
    "updated": "Nothing was changed on this turn.",
    "disconnected": "Nothing was disconnected: I can't change your connected accounts from chat. Open Connections, find the account and choose Disconnect there.",
    "refunded": "Nothing was refunded: I can't issue refunds from chat. Contact support, with the payment date and amount.",
}

def unbacked(sentence, turn, queue_before=None):
    """The kinds of change this sentence claims that the turn has no record of (empty: it may be shown)."""
    if vouched(turn, sentence): return set()
    if MADE.search(sentence or "") and FILE_NOUN.search(sentence) and not made(sentence, turn, sentence)[1]: return {"made"}
    if not may_claim(sentence): return set()
    ks = claims(sentence)
    if "turned_off" in ks:
        if APPROVALS.search(sentence): return {"approvals"}
        ks.discard("turned_off"); ks.add("updated")
    if not asks_change(turn): ks = {k for k in ks if k in STRICT and not (writing_ask(turn) and not _AT_THEM.search(sentence))} | own_claims(sentence, turn)
    return ks - evidence(turn, turn.__dict__.get("queue_before") if queue_before is None else queue_before) if ks else set()

# A4: softer claims, whether or not the member used an action word. Only the assistant speaking about the member's own things.
_THEIR_THING = (r"\b(?:your|the|that|this|all|both|\d+)\s+(?:[\w-]+\s+){0,3}?(?:campaigns?|ads?|ad sets?|emails?|sequences?|schedules?|pages?|funnels?|sites?|bookings?|appointments?|contacts?|leads?|"
                r"reminders?|automations?|posts?|reports?|budgets?|accounts?|decks?|slides?|files?|workflows?|subscriptions?|calendar|crm)\b")
_I_DID = re.compile(rf"(?:^|[.!?\n]\s*|\b(?:and|so|done[.,:!]?)\s+)(?:I|we)(?:['’]ve| have|['’]ve just| have just| just)?\s+(?:(?:also|already|now|gone ahead and)\s+)*(?P<b>{_ALL_PP})\b[^.!?\n]{{0,40}}?{_THEIR_THING}", re.I)
_COPY = re.compile(r"\b(?:write|draft|script|rewrite|caption|story|testimonial|post|email|dm|letter|ad copy|hooks?)\b", re.I)

_WRITE = re.compile(r"^\W*(?:(?:please|pls|hey|hi|ok|okay|now|can you|could you|help me)\s+)*(?:write|draft|script|rewrite|come up with|give me|create)\b.{0,50}\b(?:posts?|stor(?:y|ies)|emails?|captions?|scripts?|hooks?|ads?|dms?|texts?|letters?|headlines?|copy|testimonials?)\b", re.I)
_THEN_DO = re.compile(r"\b(?:and|then|also|&)\s+(?:then\s+)?(?:send|publish|launch|pause|schedule|queue|book|cancel|delete|post\s+(?:it|them|that|this))\b", re.I)
_AT_THEM = re.compile(r"\b(?:your|you|the (?:email|page|campaign|ad|list|booking|post)s?)\b", re.I)

def _asked_text(turn): return getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or ""
_LETTER = re.compile(r"(?im)^\W*(?:subject\s*:|(?:hi|hello|hey|dear)\s+\[)")
def writing_ask(turn):
    """The reply is a piece of writing: "I sent everyone home" is a line of their story, not something done here."""
    t = _asked_text(turn); return bool(_WRITE.search(t)) and not _THEN_DO.search(t)
_ADVICE = re.compile(r"^\W*(?:should|when|why|how)\b(?!.*\b(?:can|could|will|would) you\b)", re.I | re.S)   # "should I pause my ads?" asks for advice
def asks_change(turn):
    t = _asked_text(turn); return bool(ASKED.search(t)) and not writing_ask(turn) and not (_ADVICE.search(t) and not _THEN_DO.search(t))

def own_claims(sentence, turn):
    m = _I_DID.search(sentence or "")
    if not m or _QUESTION.search(sentence.strip()) or _NEG_BEFORE.search(sentence[:m.start("b")]): return set()
    ask = getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or ""
    if _COPY.search(ask) and "your" not in m[0].lower(): return set()   # "I paused all the ads" can be a line of the story they asked for
    return {k for k, (pp, _) in VERBS.items() if re.fullmatch(pp, m["b"], re.I)}

_COUNTED = re.compile(r"\b(\d{1,5})\s+(?:[\w-]+\s+){0,2}?(?:campaigns?|ads?|ad sets?|emails?|messages?|posts?|contacts?|leads?|drafts?|reminders?|bookings?|people|clients?)\b", re.I)

def miscounted(sentence, turn, kinds):
    """'I sent 40 emails' when the receipts are for 3."""
    m = _COUNTED.search(sentence)
    if not m or int(m[1]) < 2: return []
    import json
    cards = [e for e in getattr(turn, "events", None) or [] if isinstance(e, dict) and e.get("t") in ("card", "deliverable")]
    proof = getattr(turn, "evidence", None); got = [r for r in (proof.done() if proof is not None else []) if r["kind"] in kinds]
    if not cards and not got: return []
    try: shown = re.findall(r"\d+", json.dumps(cards, default=str))
    except Exception: shown = []
    n = int(m[1])
    return [] if m[1] in shown or n <= max(len(cards), sum(r["count"] for r in got)) else sorted(kinds)

FILE_NOUN = re.compile(r"\b(?:decks?|slides?|presentations?|powerpoints?|pptx|pdfs?|documents?|spreadsheets?|files?|landing pages?|sales pages?|funnels?|websites?|images?|videos?|carousels?|campaigns?|automations?|workflows?)\b", re.I)
COPY_NOUN = re.compile(r"\b(?:ads?|hooks?|headlines?|emails?|posts?|scripts?|captions?|subject lines?|copy|messages?|dms?|questions?|ideas?|angles?|versions?|options?|openers?|outlines?|plans?|lists?|bullets?)\b", re.I)
MADE = re.compile(r"(?:^|[.!?\n]\s*|\b(?:and|so|done[.,:!]?)\s+)(?:I|we)(?:['’]ve| have|['’]ve just| have just| just)?\s+(?:(?:also|already|now|gone ahead and)\s+)*"
                  r"(?P<v>created|made|built|generated|designed|rendered|produced|drafted|wrote|written|revised|updated|rebuilt|redesigned|rewrote|rewritten|edited|redone|fixed)\b(?P<o>[^.!?\n]{0,80})", re.I)
_MANY = re.compile(r"\b(\d{1,3}|two|three|four|five|six|seven|eight|nine|ten)\b(?=\s+(?:[\w-]+\s+){0,3}?(?:ads?|hooks?|headlines?|emails?|posts?|scripts?|captions?|subject lines?|messages?|dms?|questions?|ideas?|angles?|versions?|options?|openers?)\b)", re.I)
_TO_N = {w: i for i, w in enumerate("two three four five six seven eight nine ten".split(), 2)}

def body_words(whole, sentence):
    return len(re.findall(r"\w+", (whole or "").replace(sentence.strip(), " ", 1)))

def _items(whole):
    """How many separate pieces the reply really holds: 'Ad 1 ... Ad 4', else its longest numbered list."""
    named = {}
    for w, n in re.findall(r"(?im)^\W{0,6}(ad|hook|headline|email|post|script|caption|message|dm|question|idea|angle|version|option|opener|subject line)\s*#?(\d{1,3})\b", whole or ""): named.setdefault(w.lower(), set()).add(n)
    if named: return max(len(v) for v in named.values())
    runs, last = [0], 0
    for n in re.findall(r"(?m)^(?:\*\*|#+\s*)?(\d{1,3})[.)]\s", whole or ""):
        last = last + 1 if int(n) == last + 1 else 1 if n == "1" else 0
        runs.append(last)
    return max(runs)

def made(sentence, turn, whole):
    """(sentence, fine): a piece the assistant says it made exists on this turn, as a saved object or in the reply itself. A wrong count of
    pieces that are there is put right from the pieces."""
    m = MADE.search(sentence or "")
    if not m or _QUESTION.search(sentence.strip()) or not re.search(r"\w", m["o"]): return sentence, True
    from . import claims_ready
    d = getattr(turn, "__dict__", {}) or {}; proof = d.get("evidence")
    saved = bool(claims_ready.produced(getattr(turn, "events", None)) or d.get("deliverables") or (proof is not None and (proof.done() or proof.ok & {"deliverable", "site", "update", "edit", "build"}))
                 or any(isinstance(e, dict) and e.get("t") in ("edit",) or isinstance(e, dict) and e.get("t") == "card" and e.get("kind") not in ("sources", "suggest", None) for e in getattr(turn, "events", None) or []))
    if FILE_NOUN.search(m["o"]) and not re.search(r"\b(?:script|copy|outline|plan|brief|idea|text|headline|prompt)s?\b", m["o"], re.I):
        return sentence, saved or bool(_COPY.search(getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or "") and "your" not in m["o"].lower())
    n = _MANY.search(m["o"]); have = _items(whole)
    if n and have >= 2 and not saved:
        said = _TO_N.get(n[1].lower()) or int(n[1]) if not n[1].isdigit() else int(n[1])
        if said != have:
            at = m.start("o") + n.start(1); sentence = sentence[:at] + str(have) + sentence[at + len(n[1]):]
    return sentence, True

_ACK = re.compile(r"^(?:done|all done|sorted|all set|understood|sure|ok(?:ay)?|got it|no problem|absolutely|on it|consider it done|anything else\??|perfect|great)[.!…,:]*$", re.I)
_OPEN_NOW = re.compile(r"\banyone with the link can (?:open|see|view) it\b|\bopen to the public\b", re.I)

def scrub(text, turn, queue_before=None):
    """Drop sentences that claim a state change this turn did not make and add the honest state. Returns text unchanged otherwise."""
    if not text or not (may_claim(text) or MADE.search(text)): return text
    asked = asks_change(turn); copy = writing_ask(turn)
    request = _asked_text(turn)
    coaching = re.search(r"(?i)\b(?:\d+\s+book(?:ed)?\s+(?:calls?|appointments?)|show[- ](?:up )?rate|funnel|no[- ]shows?|sample sms|example message)\b", request)
    calendar_command = re.search(r"(?i)\b(?:please |can you |could you |^)(?:book|reschedule|cancel|move)\s+(?:my|the|our|an?)\b", request)
    have = None; out, missing = [], []
    for s in SENT.findall(text):
        if s == "\n" or vouched(turn, s): out.append(s); continue
        from .turn_evidence import switched
        s, fine = switched("made", (s, True), made(s, turn, text))
        if not fine:
            if "made" not in missing: missing.append("made")
            continue
        ks = claims(s)
        if not ks: out.append(s); continue
        if "turned_off" in ks:
            if APPROVALS.search(s):
                if "approvals" not in missing: missing.append("approvals")   # never possible, whoever asks
                continue
            ks.discard("turned_off"); ks.add("updated")                      # any other switch is an ordinary change
        if not asked: ks = {k for k in ks if k in STRICT and not (copy and not _AT_THEM.search(s))} | own_claims(s, turn)   # advice that describes a state is not a claim of work done; "I paused your campaign" is, asked or not
        if coaching and not calendar_command and "booked" in ks and not own_claims(s, turn):
            ks.discard("booked")
        if copy and "booked" in ks and _LETTER.search(text) and not own_claims(s, turn): ks.discard("booked")   # "Your call is confirmed for [date]" is the email they asked for
        if not ks: out.append(s); continue
        if have is None: have = evidence(turn, queue_before)
        bad = [k for k in ks if k not in have] or miscounted(s, turn, ks)
        if not bad: out.append(s); continue
        missing += [k for k in bad if k not in missing]
    if not missing: return "".join(out) if "".join(out) != text else text   # a count put right
    if "booked" in missing and "updated" in missing: missing.remove("updated")
    # a bare acknowledgement ("Done.", "Understood.") or a line that only makes sense after the dropped claim goes with it
    out = [s for s in out if s == "\n" or not (_ACK.match(s.strip()) or (("published" in missing) and _OPEN_NOW.search(s)))]
    t = re.sub(r"[ \t]+\n", "\n", "".join(out)).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    lines = []
    if "approvals" in missing:
        from . import automation
        lines.append("Approvals are still on. " + automation.LOCK_MSG)
    for k in missing:
        if k == "approvals": continue
        if k == "booked" and not re.search(r"(?i)\b(?:book\w*|reschedul\w*|calendar|appointment\w*|meetings?|call|slot|(?:make it|move (?:it )?to|change (?:it )?to)\s+\d{1,2}(?::\d\d)?\s*(?:am|pm)?)\b", _asked_text(turn)):
            lines.append("No calendar changes were made.")
            continue
        line = HONEST.get(k)
        if k == "sent":
            request = getattr(turn, "raw_text", None) or getattr(turn, "user_text", "") or ""
            if (re.search(r"\b(?:pull|show|report|check|write|draft|critique|roas)\b", request, re.I)
                    and not re.search(r"\b(?:send|deliver|publish|schedule)\b", request, re.I)):
                continue
            n = _pending_count()
            if n: line += f" {n} item{'s are' if n != 1 else ' is'} waiting there now."
        if line and line not in lines: lines.append(line)
    return ((t + "\n\n") if t else "") + " ".join(lines)
