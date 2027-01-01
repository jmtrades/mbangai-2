"""t980u hunt: three coach-side fixes that share one place.

1. A short follow-up ("which one should I do first?", "and the second one?") is answered from the message before it. The coach used to get
   the bare words and answered a generic bottleneck question instead of the comparison it had just made.
2. A vague "help me get clients" gets a balanced plan across outreach, content and ads, fitted to the channels on the member's profile,
   not a single-channel (Meta ads) answer.
3. A rate the member never gave ("assuming a 25% close rate") is never stated as if it were theirs: it becomes a clearly labelled example."""
import math
import re

FOLLOWUP = re.compile(
    r"^\W*(?:ok(?:ay)?\W+|so\W+|and\W+|but\W+)?(?:which|what)(?:\s+(?:one|of (?:those|these|them|the two)))\s*(?:(?:should|do|would|shall|to|is|first|then|i|we|you|u|better|best|would you)\b\s*){0,6}(?:first|start|pick|choose|do|go|better|best|begin)?\W*$"
    r"|^\W*(?:ok(?:ay)?\W+|so\W+|and\W+)?(?:what about|and|how about|why|how)\s+(?:the\s+)?(?:first|second|third|last|other|1st|2nd|3rd)\s+(?:one|option|idea|approach)\W*$"
    r"|^\W*(?:which|what)\s+(?:should|do|would)\s+(?:i|we)\s+(?:do|start|begin|pick|choose|go)(?:\s+with)?(?:\s+first)?\W*$"
    r"|^\W*(?:and\s+)?(?:why|how come)\W*$|^\W*(?:the\s+)?(?:first|second|third|last|other)\s+one\W*$|^\W*(?:ok(?:ay)?\W+)?(?:which|what) is better\W*$", re.I)


def resolve(q, last_reply):
    """The question with the message it answers attached, or q unchanged."""
    q = (q or "").strip(); last = re.sub(r"\s+", " ", str(last_reply or "")).strip()
    if not q or not last or len(q.split()) > 9 or not FOLLOWUP.match(q): return q
    return (f"{q}\n\n(This is a follow-up to your last message, which said: \u201c{last[:900]}\u201d. Answer it from that message: use the options you just "
            "compared, pick one, and say why in one or two sentences. Do not start a new topic. Nothing has been written, built or sent unless that message says so: "
            "never say 'I gave you' or 'the ones I made'. If the next step is to make something, say 'build the DM openers', not 'finish' them.)")


VAGUE = re.compile(r"^\W*(?:ok(?:ay)?\W+|so\W+|hey\W+|yo\W+|pls\W+|please\W+)*(?:i\s+(?:need|want)\s+(?:to\s+)?|help\s+me\s+|can\s+you\s+help\s+me\s+|how\s+(?:do|can)\s+i\s+|"
                   r"(?:i'?m|im)\s+(?:trying|looking)\s+to\s+)?(?:get|find|win|land|attract|book|sign|bring in|add)\s+(?:me\s+|us\s+)?(?:some\s+|more\s+|new\s+|a few\s+|my first\s+)?"
                   r"(?:clients?|customers?|leads?|sales|members?|students?|patients?|buyers?|business)(?:\s+(?:fast|quickly|asap|now|this (?:week|month)|please|pls|lol))?\W*$"
                   r"|^\W*(?:ok(?:ay)?\W+|so\W+|hey\W+|yo\W+)*(?:i\s+)?(?:need|want)\s+(?:more|some|new|a few)\s+(?:clients?|customers?|leads?|sales|members?|students?|patients?|buyers?)(?:\s+(?:fast|quickly|asap|now|please|pls))?\W*$"
                   r"|^\W*(?:help\s+me\s+)?grow\s+my\s+(?:business|client list|sales)\W*$", re.I)


def channel_block(prof):
    """The member's own channels, for the balanced-plan instruction. Says plainly when none are on file."""
    prof = prof or {}
    ch = str(prof.get("channels") or "").strip()
    spend = prof.get("ad_spend"); fun = str(prof.get("funnel") or "").strip(); team = str(prof.get("team") or "").strip()
    have = []
    if ch: have.append(f"channels they use: {ch[:200]}")
    if spend: have.append(f"ad spend on file: {spend}")
    if fun: have.append(f"funnel: {fun[:100]}")
    if team: have.append(f"team: {team[:100]}")
    return "; ".join(have) or "no channels on file"


def balanced(q, prof):
    """q for a vague 'get clients' ask, with the instruction for a three-channel plan, or q unchanged."""
    if not VAGUE.match((q or "").strip()): return q
    spend = (prof or {}).get("ad_spend")
    ads = ("They already spend on ads, so ads get a real slot." if spend and str(spend).strip() not in ("0", "") else
           "No ad spend is on file, so ads come last and only once an offer is converting by hand; outreach and content come first.")
    return (f"{q}\n\n(They gave no channel. Give a balanced plan across all three ways to get clients: 1) direct outreach, 2) content, 3) paid ads. "
            f"What's on their profile: {channel_block(prof)}. {ads} Give one concrete first move for each channel with a rough weekly time or budget split, "
            "built on their own offer and buyer. Never give a single-channel answer, and don't mention a platform they don't use. Use only numbers they gave; "
            "if you need one you don't have, ask for it in one short question at the end.)")


_ASSUME = re.compile(r"\b(?P<lead>[Aa]ssuming|[Aa]ssume|[Ii]f we assume|[Ss]ay)\s+(?:(?:a|an|about|roughly|around|that you have|you have|you(?:'ve| have) got)\s+)*"
                     r"(?P<n>\d{1,3}(?:\.\d+)?)\s*%\s*(?P<k>(?:close|show|show-up|no-show|conversion|booking|opt-?in|reply|response|win|sales?)(?:\s+rate)?)", re.I)


_AT_RATE = re.compile(r"\b(?P<lead>[Aa]t)\s+(?:(?:a|an|about|roughly|around)\s+)?(?P<n>\d{1,3}(?:\.\d+)?)\s*%\s*(?P<k>close|show|show-up|conversion|booking|opt-?in|reply|response)(?P<r>\s+rate)?\b")


def profile_rates(profile):
    """The numeric fields store percentage points. Keep the metric attached."""
    rates = []
    for key, value in (profile or {}).items():
        if key not in ("close_rate", "show_rate", "booking_rate", "conversion_rate", "response_rate", "reply_rate"): continue
        number = str(value).strip().rstrip("%")
        if re.fullmatch(r"\d{1,3}(?:\.\d+)?", number):
            rates.append(f"{key.replace('_', ' ')}: {float(number):g}%")
    return " ".join(rates)


def label_assumptions(ans, own_text=""):
    """'Assuming a 25% close rate' with no such rate in the member's own words becomes 'if your close rate were 25% (an example only: replace it with
    your real one)'. A rate they did give is left alone."""
    if not ans or "%" not in ans: return ans
    def provided(m):
        # A count, price or a percentage on a different metric isn't evidence.
        number = rf"(?<![\d.]){re.escape(m['n'])}\s*%"
        metric = re.sub(r"\s+rate$", "", m["k"], flags=re.I)
        metric = r"\b" + re.escape(metric) + r"(?:\s+rate)?\b"
        return re.search(rf"{number}\s*{metric}|{metric}\s*(?:is|was|of|at|=|:)?\s*{number}", own_text or "", re.I)
    def fix(m):
        if provided(m): return m.group(0)
        k = m.group("k"); k = k if re.search(r"rate$", k, re.I) else k + " rate"
        out = f"if your {k.lower()} were {m.group('n')}% (an example only: replace it with your real one)"
        return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out
    def fix_at(m):   # "at 25% close you need 28 booked calls"
        if provided(m): return m.group(0)
        return f"at an example {m.group('n')}% {m.group('k').lower()} rate (replace it with your real one)"
    return _AT_RATE.sub(fix_at, _ASSUME.sub(fix, ans))


def balanced_reply(prof, sym="$"):
    """The free, no-model chat reply to a vague "help me get clients" (CORRECTIONS C-03: free, one closing question, no job, no deliverable):
    a balanced plan across outreach, content and ads, fitted to the channels on the member's profile."""
    prof = prof or {}
    offer = str(prof.get("offer") or "your offer").strip(); avatar = str(prof.get("avatar") or "the people you serve").strip()
    ch = str(prof.get("channels") or "").strip(); spend = prof.get("ad_spend")
    try: spend_n = float(str(spend).replace(",", "").replace("$", "").replace("\u00a3", "").replace("\u20ac", "")) if spend not in (None, "") else 0.0
    except ValueError: spend_n = 0.0
    where = f"on {ch[:80]}" if ch else "wherever your buyers already spend time"
    lines = [f"Here's a balanced way to get clients for your {offer}, aimed at {avatar}. It uses all three routes, in the order that pays back fastest:", ""]
    lines.append(f"1. **Outreach (start today).** Message people who are, or who know, {avatar}: past clients, warm contacts and anyone who engages with you {where}. "
                 "Short, personal, one question. Aim for a handful of real conversations a day and book calls from the replies.")
    lines.append(f"2. **Content (runs in the background).** Post a few times a week {where}: one story or takeaway per post, each ending with a clear next step to message or book. "
                 "It warms people up so outreach gets easier.")
    if spend_n > 0:
        lines.append(f"3. **Ads (you already spend {sym}{spend_n:,.0f} a month).** Keep one angle running at a time and judge it on cost per booked call, not clicks.")
    else:
        lines.append("3. **Ads (last, not first).** You don't have an ad budget on file, so wait until outreach has booked a few calls and you know what makes people say yes. "
                     "Then test one small budget on one angle.")
    lines.append("")
    lines.append("I haven't assumed any rates or numbers. Tell me which to build first: DM openers, a content plan, or an ad? Or give me how many calls you book a week now "
                 "and I'll tune the split.")
    return "\n".join(lines)


_PHANTOM = re.compile(r"\b(?P<v>finish|use|send|check|review|edit|post|work from|go back to)\s+(?:the|those|these|your)\s+(?P<x>[\w' -]{3,40}?)\s+(?:that\s+)?(?:I|we)(?:'ve| have)?\s+(?:just\s+)?"
                      r"(?:gave|given|sent|wrote|written|made|drafted|built|shared|put together|showed|created)(?:\s+(?:you|for you))?", re.I)


def no_phantom(ans, context=""):
    """t983u: 'finish the DM openers I gave you' when none were given. Only a deliverable the earlier text actually handed over may be called 'the ... I gave you';
    otherwise it becomes 'build the ...'."""
    if not ans or not _PHANTOM.search(ans): return ans
    ctx = re.sub(r"\s+", " ", str(context or "")).lower()
    def fix(m):
        x = m.group("x").strip(); key = re.sub(r"\b(?:the|those|these|your)\b", "", x.lower()).strip()
        if key and re.search(r"(?:here(?:'s| are| is)|i(?:'ve| have)?\s+(?:written|made|drafted|built|created))[^.]{0,60}" + re.escape(key), ctx): return m.group(0)
        return f"build the {x}"
    return _PHANTOM.sub(fix, ans)


_HM = re.compile(r"^\W*(?:(?:ok(?:ay)?|so|and|hey)\W+)*(?:if\b[^?]{0,90}?(?:[,;]\s*|\s+(?=how many))\s*)?how many\s+(?:(?:booked|sales|discovery|strategy|qualified|new)\s+)*(?P<what>(?:cold\s+|outreach\s+|direct\s+)?(?:dms?|messages?)|calls?|conversations?|appointments?|clients?|customers?|members?|students?)\b(?P<rest>.*)$", re.I | re.S)
_ADS = re.compile(r"\b(?:ads?|adverts?|advertising|meta|facebook|paid)\b", re.I)
_CLOSE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:of\s+(?:my\s+|the\s+)?(?:calls?|prospects?|leads?|people)\s+)?(?:close|buy|convert|say yes|sign)|clos(?:e|ing)\s+rate\D{0,14}(\d{1,3}(?:\.\d+)?)\s*%", re.I)
_UNITS = r"(clients|customers|members|students|patients|sales|deals)"
_PER = re.compile(r"\b(?:a|per|each|every)\s+(month|week)\b|\bin\s+(\d{1,2})\s+(months?|weeks?)\b", re.I)


def _say_n(x): return f"{x:,.0f}"


def howmany_reply(text, f):
    """The free, no-model answer to 'how many calls do I need ...' (arithmetic from the member's own figures, every rate they didn't give labelled as an
    example) and to 'how many clients would I get if I run ads ...' (advice, never a launch). None when the message is neither."""
    m = _HM.match(str(text or "").strip())
    if not m: return None
    what = m.group("what").lower(); rest = m.group("rest") or ""; f = f or {}
    cm = _CLOSE.search(text or ""); close = (float(cm.group(1) or cm.group(2)) / 100) if cm else None
    if close is not None and not (0 < close <= 1): close = None
    own_close = close is not None
    if close is None and f.get("close"): close, own_close = float(f["close"]), True
    ads = bool(_ADS.search(rest))
    if re.match(r"(?:clients?|customers?|members?|students?)$", what) and ads and re.search(r"\b(?:can|could|would|will|do|might)\s+i\b|\bget\b", rest, re.I):
        lead = ("I can't give you an honest number for that yet, and I won't guess one. It depends on what a booked call costs you from ads"
                + (f" (your {_say_n(close * 100)}% close rate is the other half). " if own_close else " and on your close rate. "))
        ex = ("Here's the arithmetic so you can check any answer: every 100 calls the ads book gives " + (f"about {_say_n(close * 100)} new clients at your {_say_n(close * 100)}% close rate. "
              if own_close else "you 20 clients if 20% close, 25 if 25% close, 33 if a third close (examples only: replace them with your real close rate). "))
        return (lead + ex + "Tell me your monthly ad budget and what a booked call costs you now, or say you have no data yet and I'll show you how to get it from the first week of a small test. "
                "Nothing was launched or changed; say 'build the ad' when you want it made, and you'll approve it before anything runs.")
    is_dm = bool(re.search(r"(?:dms?|messages?)$", what))
    if is_dm:
        if not re.search(r"\b(?:need|send|have to|should i|must|require)\b", rest, re.I): return None
    elif not re.match(r"(?:calls?|conversations?|appointments?)$", what) or not re.search(r"\b(?:need|book|take|have to|should i|must|require)\b", rest, re.I): return None
    um = re.search(r"(\d[\d,]*)\s+(?:new\s+|more\s+|extra\s+|paying\s+)?(?:[a-z\-]+\s+){0,2}?" + _UNITS, rest, re.I)
    units = unit = hz = None; src = "message"
    if um:
        units = float(um.group(1).replace(",", "")); unit = um.group(2).lower()
        pm = _PER.search(rest[um.end():])
        hz = (30 if pm.group(1).lower() == "month" else 7) if pm and pm.group(1) else None
        if pm and pm.group(2): hz = int(pm.group(2)) * (30 if pm.group(3).lower().startswith("month") else 7)
        hz = hz or 30
    elif re.search(r"\b(?:my|the)\s+goal\b|\bhit it\b|\bthat goal\b", rest, re.I) and f.get("units") and str(f.get("unit") or "") in ("clients", "customers", "members", "students", "patients", "sales", "deals"):
        units = float(f["units"]); unit = f["unit"]; hz = int(f.get("horizon") or 30); src = "profile"
    if not units or units <= 0 or hz <= 0: return None
    per = "a month" if hz == 30 else ("a week" if hz == 7 else f"in {hz} days")
    spw = units / (hz / 7.0)
    if is_dm: return _dm_reply(text, units, unit, hz, per, src, close, own_close)
    head = (f"Your goal on file is {_say_n(units)} {unit} {per}, which takes {_say_n(units)} sales" if src == "profile" else f"To get {_say_n(units)} {unit} {per} you need {_say_n(units)} sales")
    if not close:
        rows = "; ".join(f"if {int(c * 100)}% of calls close, about {math.ceil(spw / c):,} calls a week ({math.ceil(units / c):,} {per})" for c in (0.2, 0.25, 0.33))
        return (f"{head} (about {math.ceil(spw):,} a week). How many calls that takes depends on your close rate, which I don't have. Examples only, replace them with your real number: {rows}. "
                "Calls here means calls that actually happen: if some people don't show, book more. Tell me your close rate and show rate and I'll give you the exact number.")
    own = "your" if own_close else "an example"
    return (f"{head}. With {own} {_say_n(close * 100)}% close rate that's about {math.ceil(units / close):,} calls {per}, roughly {math.ceil(spw / close):,} a week. "
            "That counts calls that actually happen: if some people don't show, book more. Tell me your show rate and I'll add it in.")


_REPLY = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:of\s+(?:my\s+|the\s+)?(?:dms?|messages?|people)\s+)?(?:reply|replies|respond|responds|response)|(?:reply|response)\s+rate\D{0,14}(\d{1,3}(?:\.\d+)?)\s*%", re.I)
_BOOK = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:of\s+(?:my\s+|the\s+)?(?:replies|repliers|people who reply|conversations)\s+)?(?:book|booking|agree to a call)|(?:booking|book)\s+rate\D{0,14}(\d{1,3}(?:\.\d+)?)\s*%", re.I)


def _rate(rx, text):
    m = rx.search(text or "")
    if not m: return None
    v = float(m.group(1) or m.group(2)) / 100
    return v if 0 < v <= 1 else None


def _dm_reply(text, units, unit, hz, per, src, close, own_close):
    """DMs a day to reach a target, worked back through reply, booking and close rates. A rate the member gave is theirs; every other one is a labelled example."""
    rr, br = _rate(_REPLY, text), _rate(_BOOK, text)
    ex = []
    if rr is None: rr = 0.20; ex.append("20% of DMs get a reply")
    if br is None: br = 0.30; ex.append("30% of replies agree to a call")
    if not close: close = 0.25; ex.append("25% of calls close")
    own = [x for x, v in (("a " + _say_n(rr * 100) + "% reply rate", bool(_rate(_REPLY, text))), ("a " + _say_n(br * 100) + "% booking rate", bool(_rate(_BOOK, text))),
                          ("a " + _say_n(close * 100) + "% close rate", own_close)) if v]
    sales = units; calls = sales / close; talks = calls / br; dms = talks / rr
    days = hz if hz >= 7 else 30
    per_day = math.ceil(dms / days); per_work = math.ceil(dms / max(1, days * 5 // 7))
    head = (f"Your goal on file is {_say_n(units)} {unit} {per}, which takes {_say_n(units)} sales" if src == "profile" else f"To get {_say_n(units)} {unit} {per} you need {_say_n(units)} sales")
    used = (" Using " + " and ".join(own) + " (yours).") if own else ""
    lab = ((" I don't have " + ("these" if len(ex) > 1 else "this") + " yet, so these are examples only, replace them with your real numbers: " + "; ".join(ex) + ".") if ex else "")
    return (f"{head}. Working back: {math.ceil(calls):,} calls, from {math.ceil(talks):,} conversations, from about {math.ceil(dms):,} DMs {per}, which is roughly {per_day:,} a day "
            f"({per_work:,} on a working day).{used}{lab} Raising your reply rate cuts that fastest. Tell me your real reply, booking and close rates and I'll give you the exact number.")


_GOALSTATE = re.compile(r"\b(?:[Yy]our|[Tt]he) (?:main |big |monthly )?(?:goal|target) (?:is|of|was) (?:about |roughly |around )?(?P<fig>[\u00a3$\u20ac]?\s?\d[\d,.]*(?:\s?[kKmM]\b)?)(?P<per>\s+(?:a|per|each)\s+(?:month|week))?")


def goal_guard(ans, f, own_text=""):
    """t984u: a model answer that states a goal figure the member never gave ("Your goal is 20k a month") while their profile goal is on file becomes
    the profile goal. A figure the member said in their own words is left alone."""
    f = f or {}
    if not ans or not f.get("units") or not f.get("unit"): return ans
    per = {30: "a month", 7: "a week"}.get(int(f.get("horizon") or 0), f"in {int(f.get('horizon') or 90)} days")
    own = set(re.findall(r"\d[\d,.]*", str(own_text or "")))
    def fix(m):
        fig = re.sub(r"[^\d,.]", "", m.group("fig"))
        if fig in own or fig.rstrip(",.") in own: return m.group(0)
        return f"Your goal on file is {int(f['units']):,} {f['unit']} {per}"
    return _GOALSTATE.sub(fix, ans)


_GOALQ = re.compile(r"^\W*(?:ok(?:ay)?\W+|so\W+|hey\W+)*(?:what(?:'s| is| was)\s+(?:my|our)\s+(?:main\s+|current\s+)?(?:goal|target)|remind me (?:of )?(?:what )?my (?:goal|target)|what goal (?:do|did) i (?:set|have|give you))(?:\s+again|\s+right now|\s+on file)?\W*$", re.I)


def goal_reply(text, f):
    """'what is my goal' is answered from the Business profile goal (the figure the maths uses), never from the model or a stray chat note."""
    f = f or {}
    if not _GOALQ.match(str(text or "").strip()) or not f.get("units") or not f.get("unit"): return None
    per = {30: "a month", 7: "a week"}.get(int(f.get("horizon") or 0), f"in {int(f.get('horizon') or 90)} days")
    return f"Your goal on file is {int(f['units']):,} {f['unit']} {per}. That's the one every plan and sum I do for you uses. If it's changed, update it in your Business profile or tell me the new number."
