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
    rf"|(?:^|[.!?…\n]\s*)(?:(?:I'?m|I am|we'?re|now)\s+)?(?P<d>{_ALL_ING})\b", re.I)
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


def claims(sentence):
    """The kinds of state change this sentence says happened (or is happening), ignoring negated / conditional / question sentences."""
    s = sentence or ""
    if _QUESTION.search(s.strip()): return set()
    out = set()
    for m in CLAIM.finditer(s):
        name = next(n for n in ("a", "b", "c", "d") if m.group(n))
        word, start = m.group(name), m.start(name)
        if _NEG_BEFORE.search(s[:start]) or _COND_AFTER.search(s[start + len(word):]): continue
        for k, (pp, ing) in VERBS.items():
            if re.fullmatch(pp, word, re.I) or re.fullmatch(ing, word, re.I): out.add(k)
    if "published" in out and not re.search(r"\b(?:published|posted|publishing|posting)\b", s, re.I):
        # "live" alone only counts when the sentence is about the member's own page, post or ad
        if not re.search(r"\b(?:it|it's|page|pages|funnel|site|website|post|posts|ad|ads|campaign|link)\b", s, re.I): out.discard("published")
    if "updated" in out and not re.search(r"\b(?:booking|appointment|call|schedule|reminder|campaign|budget|page|headline|queue|setting|crm|contact|record|tag)\w*\b", s, re.I):
        out.discard("updated")   # "I've changed the wording below" about a draft in the reply itself is not a state claim
    return out


READ_ONLY = {"coach", "research", "browse", "client_research", "prospect_find", "review_work", "review_call", "video_review", "ads_check", "state_answer", "nav"}

def back(turn, *kinds):
    """A tool that really made a change says so here, when its step or card does not already show it."""
    try: turn.backed = set(getattr(turn, "backed", None) or ()) | set(kinds)
    except Exception: pass

def trust(turn):
    """A reply written by code straight from stored state ('Your Monday report is paused until 4 January') is not checked."""
    try: turn.claims_trusted = True
    except Exception: pass

# the member asked for a change of this family: only then are the softer kinds (paused, queued, scheduled, updated...) checked
ASKED = re.compile(r"\b(?:send|publish|post|launch|pause|skip|hold|resume|restart|unpause|cancel|delete|remove|stop|queue|book|rebook|reschedule|schedule|move|change|update|make it|set it|switch|turn|"
                   r"disable|enable|approve|disconnect|unlink|refund|log (?:me )?out|sign (?:me )?out|put (?:it|them|this|that))\b", re.I)

def evidence(turn, queue_before=None):
    """What this turn really did, by kind, read from its own record."""
    have = set(getattr(turn, "backed", None) or ())
    events = getattr(turn, "events", None) or []
    d = getattr(turn, "__dict__", {}) or {}
    st, labs = d.get("_step_status") or {}, d.get("_step_labels") or {}
    for sid, status in st.items():
        lab = (labs.get(sid) or "").lower()
        if status == "done" and not re.search(r"\b(?:not|didn't|failed|stopped|waiting|couldn't|refused|blocked)\b", lab):
            for k, (pp, ing) in VERBS.items():
                if k not in STRICT and re.search(rf"\b(?:{pp})\b", lab): have.add(k)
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
    "refunded": "Nothing was refunded: I can't issue refunds from chat. Use the \"I'm stuck\" button to send the request to support, with the payment date and amount.",
}

def unbacked(sentence, turn, queue_before=None):
    """The kinds of change this sentence claims that the turn has no record of (empty: it may be shown)."""
    if not CLAIM.search(sentence or "") or getattr(turn, "claims_trusted", False): return set()
    ks = claims(sentence)
    if "turned_off" in ks:
        if APPROVALS.search(sentence): return {"approvals"}
        ks.discard("turned_off"); ks.add("updated")
    if not ASKED.search(getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or ""): ks = {k for k in ks if k in STRICT}
    return ks - evidence(turn, turn.__dict__.get("queue_before") if queue_before is None else queue_before) if ks else set()

_ACK = re.compile(r"^(?:done|all done|sorted|all set|understood|sure|ok(?:ay)?|got it|no problem|absolutely|on it|consider it done|anything else\??|perfect|great)[.!…,:]*$", re.I)
_OPEN_NOW = re.compile(r"\banyone with the link can (?:open|see|view) it\b|\bopen to the public\b", re.I)

def scrub(text, turn, queue_before=None):
    """Drop sentences that claim a state change this turn did not make and add the honest state. Returns text unchanged otherwise."""
    if not text or not CLAIM.search(text) or getattr(turn, "claims_trusted", False): return text
    asked = bool(ASKED.search(getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or ""))
    have = None; out, missing = [], []
    for s in SENT.findall(text):
        if s == "\n": out.append(s); continue
        ks = claims(s)
        if not ks: out.append(s); continue
        if "turned_off" in ks:
            if APPROVALS.search(s):
                if "approvals" not in missing: missing.append("approvals")   # never possible, whoever asks
                continue
            ks.discard("turned_off"); ks.add("updated")                      # any other switch is an ordinary change
        if not asked: ks = {k for k in ks if k in STRICT}                    # advice that describes a state is not a claim of work done
        if not ks: out.append(s); continue
        if have is None: have = evidence(turn, queue_before)
        bad = [k for k in ks if k not in have]
        if not bad: out.append(s); continue
        missing += [k for k in bad if k not in missing]
    if not missing: return text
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
