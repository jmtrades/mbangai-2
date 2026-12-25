"""'Our webinar had 120 registrants and 36 attendees, and we closed 4 deals at £3,000 each. What is our show rate, close rate and revenue?'
The member's own counts are arithmetic: each step divided by the one before it, and sales times price. Worked out here in Python, with no model and
no account. Only the numbers in the message are used, and a message that brings its own numbers is never answered with the stored pipeline."""
import re

_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_N = r"(?<![\d.,$\u00a3\u20ac])(\d{1,3}(?:,\d{3})+|\d+|" + "|".join(_WORDS) + r")(?![\d%]|[.,]\d|\s?(?:%|percent))"
_FILL = r"(?:(?:new|total|live|people|leads?|of\s+(?:them|those|whom)|who|have|had|then|also|actually|only|just|paying|webinar|qualified|sales|strategy|discovery)\s+){0,3}?"
_STAGES = (   # in the order people move through them
    ("registered", r"registrants?|registrations?|registered|sign[- ]?ups?|signed\s+up(?!\s+(?:for|to|as)\s+(?:the|our|my)\s+(?:offer|program))|opt[- ]?ins?|opted\s+in"),
    ("attended", r"attendees?|attended|show(?:ed)?[- ]?ups?|showed(?:\s+up)?|turned\s+up|viewers|joined\s+live|came\s+live"),
    ("booked", r"booked\s+(?:a\s+)?(?:sales\s+|strategy\s+|discovery\s+)?(?:calls?|appointments?|consults?)|(?:calls?|appointments?|consults?)\s+(?:were\s+)?booked|bookings|booked(?!\s+(?:\d|in\s+revenue))"),
    ("held", r"(?:calls?|appointments?|consults?)\s+(?:were\s+)?(?:held|taken|completed|happened)|(?:held|completed)\s+calls?"),
    ("closed", r"(?:deals?|clients?|sales|closes|customers?|buyers?|members?|students?)(?:\s+(?:were\s+)?(?:closed|signed|won))?|closed|bought|purchased|became\s+clients?|enrolled"),
)
_AFTER = {k: re.compile(_N + r"\s+" + _FILL + r"(?:" + rx + r")\b", re.I) for k, rx in _STAGES}
_LABEL = {k: re.compile(r"\b(?:" + rx + r")\s*(?:=|:|were|was)\s*" + _N, re.I) for k, rx in _STAGES}
_OF = re.compile(_N + r"\s+(?:out\s+)?of\s+(?:the\s+|our\s+|my\s+)?" + _N, re.I)
_VERB = {"booked": re.compile(r"\bbook(?:ed)?\s+" + _N + r"(?=\s+(?:[a-z]+\s+){0,2}?(?:calls?|appointments?|consults?)\b|\s*(?:$|[,.;!?]|and\b))", re.I),
         "closed": re.compile(r"\b(?:closed|sold|signed|won|enrolled)\s+" + _N + r"\b", re.I),
         "registered": re.compile(r"\bregistered\s+" + _N + r"\b", re.I)}
_MONEY = r"([$\u00a3\u20ac])\s?(\d[\d,]*(?:\.\d+)?)\s?(k\b|m\b)?"
_EACH = (re.compile(r"\b(?:at|for|worth|paying|priced\s+at)\s+(?:about\s+|around\s+)?" + _MONEY + r"(?!\s*(?:in\s+total|total|altogether|combined|(?:in\s+)?revenue|(?:in\s+|on\s+)?ad))", re.I),
         re.compile(_MONEY + r"\s*(?:each|apiece|per\s+(?:deal|sale|client|customer|head)|a\s+(?:deal|sale|client|head)|offer|price|deals?|package)\b", re.I),
         re.compile(r"\b(?:price|offer|deal\s+size|average\s+(?:sale|deal))\s*(?:is|was|of|=|:)?\s*" + _MONEY, re.I))
_RATE = r"(?:show(?:[- ]?up)?|clos(?:e|ing)|conversion|convert|attendance|book(?:ing)?|win|turn[- ]?up|sales)"
_ASK = re.compile(r"\b" + _RATE + r"[- ]?(?:rates?|ratios?|percentages?|%)|\bconversions?\b|\bratios?\b|\bpercent(?:age)?\b|\b(?:total|overall)\s+(?:revenue|sales|income)\b|"
                  r"\b(?:what|how\s+much)\b[^.?!\n]{0,40}\b(?:revenue|make|made|bring|brought|income)\b|\bhow\s+many\b[^.?!\n]{0,60}\b(?:show|attend|turn|clos|convert|bought|percent)|"
                  r"\b(?:what|where)\b[^.?!\n]{0,40}\b(?:fix|improve|wrong|leak\w*|bottleneck|broken|work\s+on|losing)\b|\b(?:diagnose|bottleneck)\b|\b(?:work\s+out|calculate)\b", re.I)
_TOTAL = re.compile(r"\b(?:revenue|income)\b", re.I)
_NAMED = re.compile(r"\b" + _RATE + r"[- ]?(?:rates?|ratios?|percentages?)\b|\b(?:revenue|income)\b", re.I)   # they name the figure they want
_FIX = re.compile(r"\b(?:fix|improve|wrong|leak\w*|bottleneck|broken|work\s+on|losing|diagnose|priorit\w+|focus)\b", re.I)
_MAKING = re.compile(r"\b(?:write|draft|build|create|generate|design|script|rewrite)\b|\bmake\s+(?:me|us|a|an)\b", re.I)
_PLANNED = re.compile(r"\b(?:goal|target)\b|\b(?:i|we)(?:'d|\u2019d)?\s+(?:would\s+)?(?:want|need|aim|plan|hope|like)\s+to\s+(?:close|sign|get|hit|make|reach|book|sell|have)\b|\b(?:what\s+if|if)\b[^.?!\n]{0,60}\d", re.I)
_SPAN = re.compile(r"\b(?:last|past|next|first|previous)\s+(?:\d+|" + "|".join(_WORDS) + r")\s+(?:days?|weeks?|months?|quarters?|years?)\b|\b\d+[- ](?:days?|weeks?|months?|years?|minutes?|mins?|hours?)\b|\b(?:19|20)\d\d\b(?!\s+(?:registr|attend|people|leads))|\bq[1-4]\b", re.I)
_FIGURE = re.compile(r"[$\u00a3\u20ac]\s?\d|\b\d[\d,]*\b")


def _int(s):
    s = s.lower()
    return _WORDS[s] if s in _WORDS else int(s.replace(",", ""))


def _flat(text):
    return _SPAN.sub(" ", " ".join((text or "").split()))


def brings_numbers(text):
    """True when the message gives its own figures and asks for a rate, a total or what to fix. That is a sum to work out, never a look at stored deals."""
    t = _flat(text)
    return bool(len(_FIGURE.findall(t)) + len([1 for rx in _VERB.values() if rx.search(t)]) >= 2 and _ASK.search(t))


def numbers(text):
    """-> {registered, attended, booked, held, closed, price, cur} with only what the message says; None when one step has two different counts."""
    t = _flat(text); out = {}; found = {}
    m = _OF.search(t)   # "36 of the 120 registrants attended"
    if m:
        tail = t[m.end():m.end() + 60]
        base = next((k for k, rx in _STAGES if re.match(r"\s+(?:" + rx + r")\b", tail, re.I)), None)
        rest = [k for k, rx in _STAGES if re.search(r"\b(?:" + rx + r")\b", re.split(r"[,.;]|\band\b", tail)[0], re.I) and k != base]
        if base and rest:
            found[base] = {_int(m.group(2))}; found[rest[0]] = {_int(m.group(1))}
            t = t[:m.start()] + " , " + t[m.end() + len(re.split(r"[,.;]|\band\b", tail)[0]):]
    for k, _rx in _STAGES:
        for rx in (_AFTER[k], _LABEL[k], _VERB.get(k)):
            for m in rx.finditer(t) if rx else ():
                found.setdefault(k, set()).add(_int(m.group(1)))
    if "booked" in found and "registered" not in found and "attended" in found and "held" not in found: found["held"] = found.pop("attended")   # people who showed for a call
    for k, v in found.items():
        if len(v) > 1: return None
        out[k] = v.pop()
    for rx in _EACH:
        m = rx.search(t)
        if m:
            out["price"] = float(m.group(2).rstrip(",").replace(",", "")) * {"k": 1e3, "m": 1e6}.get((m.group(3) or "").lower(), 1); out["cur"] = m.group(1); break
    return out


def pct(a, b):
    return f"{100 * a / b:.1f}".rstrip("0").rstrip(".") + "%"


_WHO = {"registered": "registrants", "attended": "attendees", "booked": "booked calls", "held": "calls held", "closed": "sales"}
_STEP = {("registered", "attended"): "Show rate", ("booked", "held"): "Call show rate", ("registered", "booked"): "Booking rate", ("attended", "booked"): "Booking rate from attendees"}
_FIXES = {
    "show": ("Getting more people to turn up", ["Send a reminder the day before, one hour before and as you go live, with the join link in each.",
             "In every reminder, name the one thing they'll be able to do by the end.", "Hold it within a few days of sign-up. Long gaps lose people.",
             "Send the replay the same day to everyone who missed it, with the same offer and a closing date."]),
    "call_show": ("Getting more booked calls to happen", ["Offer times within 48 hours.", "Send a personal message as soon as they book, and again that morning.", "Tell them in one line what they'll leave the call with."]),
    "book": ("Getting more people to book", ["Ask for the booking once, clearly, while people are still live.", "Put the calendar on the next page with times in the next two days.", "Call or message everyone who stayed to the end but didn't book, the same day."]),
    "close": ("Turning more of them into clients", ["Follow up personally with everyone who came and didn't buy, within 24 hours.", "Write down the reason for every no. Three the same is the thing to fix.", "Show the offer next to the problem it solves, then the price, then the next step."]),
}


def _advice(f, keys, m):
    """The step to work on first, with what a better number there is worth at the member's own other rates. No outside benchmark is quoted as fact."""
    pairs = list(zip(keys, keys[1:]))
    kind = lambda a, b: "close" if b == "closed" else "call_show" if (a, b) == ("booked", "held") else "book" if b == "booked" else "show"
    low = {"show": 0.4, "call_show": 0.7, "book": 0.2, "close": 0}
    pick = next((p for p in pairs if kind(*p) != "close" and f[p[1]] / f[p[0]] < low[kind(*p)]), None) or next((p for p in pairs if kind(*p) == "close"), pairs[-1])
    a, b = pick; title, steps = _FIXES[kind(a, b)]; lost = f[a] - f[b]
    why = {"show": f"{lost:,} of your {f[a]:,} {_WHO[a]} never saw the offer, and you've already done the work of getting them.",
           "call_show": f"{lost:,} of your {f[a]:,} booked calls didn't happen.",
           "book": f"{lost:,} of your {f[a]:,} {_WHO[a]} didn't book.",
           "close": f"{lost:,} of your {f[a]:,} {_WHO[a]} didn't buy."}[kind(a, b)]
    worth = ""
    if f.get("closed") and b != "closed" and f[b] and f[a] > f[b]:
        better = min(f[a], round(f[a] * (f[b] / f[a] + 0.1))); sales = f["closed"] * better / f[b]
        n = f"{sales:.1f}".rstrip("0").rstrip(".")
        worth = f" At the same close rate, {pct(better, f[a])} instead of {pct(f[b], f[a])} would mean about {n} sales instead of {f['closed']:,}" + (f", or roughly {m(sales * f['price'])}." if f.get("price") else ".")
    elif f.get("price") and b == "closed" and lost: worth = f" Each extra sale is worth {m(f['price'])}."
    return f"**Fix first: {title.lower()}**\n{why}{worth}\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


def answer(text):
    """The worked answer, or '' when the message isn't a results question with enough of its own numbers."""
    raw = text or ""
    if len(raw) > 1500 or not brings_numbers(raw) or _MAKING.search(raw) or _PLANNED.search(raw): return ""
    if re.search(r"\b(?:ad\s+sets?|campaigns?|ad\s+spend|spent|cpl|cpa|roas)\b", raw, re.I): return ""   # ad numbers have their own answer
    f = numbers(raw)
    if not f: return ""
    keys = [k for k, _ in _STAGES if k in f]
    if len(keys) < 2 and not ("closed" in f and f.get("price")): return ""
    if not (f.get("price") or {"registered", "attended"} & set(keys) or _TOTAL.search(raw)): return ""   # call counts alone: the usual answer already gets these right
    from . import measured_funnel
    if measured_funnel.requests_calculation(raw) and not _NAMED.search(raw): return ""   # "find my bottleneck" with their numbers has its own answer
    from .advice_math import money
    m = lambda x: money(x, f.get("cur") or "$")
    for a, b in zip(keys, keys[1:]):
        if f[b] > f[a] and not (b == "closed" and a != keys[0]):
            return f"Those numbers don't line up: you gave {f[b]:,} {_WHO[b]} from {f[a]:,} {_WHO[a]}. Check them and send them again, and I'll work out the rates."
    rows = [f"{_STEP[(a, b)]}: {f[b]:,} {_WHO[b]} \u00f7 {f[a]:,} {_WHO[a]} = **{pct(f[b], f[a])}**" for a, b in zip(keys, keys[1:]) if (a, b) in _STEP and f[a]]
    if "closed" in f:
        rows += [f"Close rate from {_WHO[k]}: {f['closed']:,} \u00f7 {f[k]:,} = **{pct(f['closed'], f[k])}**" for k in reversed(keys[:-1]) if f[k]]
        if f.get("price"): rows.append(f"Total revenue: {f['closed']:,} \u00d7 {m(f['price'])} = **{m(f['closed'] * f['price'])}**")
    if not rows: return ""
    out = "Here's what your numbers say:\n\n" + "\n".join("- " + r for r in rows)
    if len(keys) >= 2 and f[keys[0]] and all(f[k] for k in keys[:-1]) and _FIX.search(raw): out += "\n\n" + _advice(f, keys, m)
    if re.search(r"\brevenue\b", raw, re.I) and "closed" in f and not f.get("price"): out += "\n\nTell me the price of each sale and I'll add the revenue."
    return out


def handle(turn, user, raw=None):
    raw = str(raw or getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None): return False
    out = answer(raw)
    if not out: return False
    from . import claim_check; claim_check.worked_out(out)
    turn.emit({"t": "plan", "how": "answer", "tools": ["Your numbers"]})
    turn.say(out, pace=False)
    return True
