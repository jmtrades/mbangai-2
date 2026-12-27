"""'My webinar had 120 registrants and 36 attendees, we closed 4 deals at £3,000 each. What is our show rate, close rate and revenue, and what
should we fix first?' The member brought the counts, so this is arithmetic: every rate is one count over the one before it. No model, no
account, no stored pipeline. Only the numbers in the message are used and a missing one is named, never assumed."""
import re

from . import turn_amounts

_N = r"(?P<n>\d[\d,]*)(?!\s?[%\d])(?!\.\d)"
_ADJ = r"(?:\s+(?!and\b|at\b|for\b|of\b|to\b|with\b|per\b|a\b)[a-z][\w-]*){0,2}?"
_COUNTS = (   # in the order people move through them
    ("clicks", r"(?:link\s+)?clicks?|(?:page\s+)?visitors?"),
    ("leads", r"leads?|enquir(?:y|ies)|inquir(?:y|ies)|opt-?ins?"),
    ("registrants", r"registrants?|registrations?|register(?:ed)?|sign[- ]?ups?|signed\s+up"),
    ("booked", r"booked(?:\s+(?:in|a\s+call))?|bookings?|(?:booked|scheduled)\s+(?:sales\s+|strategy\s+|discovery\s+)?calls?|calls?\s+booked|appointments?"),
    ("attendees", r"attendees?|attended|show(?:ed)?[- ]?ups?|showed(?:\s+up)?|turn(?:ed)?\s+up|live|came(?:\s+(?:live|on))?|joined(?:\s+live)?|calls?\s+(?:held|taken)|(?:held|taken)\s+calls?|live\s+viewers?"),
    ("closes", r"deals?|sales?(?!\s+calls?)|closes?|closed|clients?|customers?|buyers?|bought|signed(?!\s+up)|enrol(?:led|ments?)|won"),
)
_CLOSED_FRONT = re.compile(r"\b(?:closed|signed|won|sold(?:\s+to)?|enrolled|converted|landed)\s+(?:just\s+|only\s+|about\s+)?" + _N, re.I)
_BOOKED_FRONT = re.compile(r"\b(?:booked|scheduled)\s+(?:just\s+|only\s+|about\s+)?" + _N + r"\s+(?:\w+\s+)?(?:calls?|appointments?)\b", re.I)
_PRICE = re.compile(r"(?P<cur>[$\u00a3\u20ac])\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s?(?P<k>k\b)?(?=\s*(?:offer|each|apiece|a\s+(?:deal|client|sale|head|pop|seat)|per\s+(?:deal|client|sale|customer|seat|person))\b)"
                    r"|\b(?:at|for|paying|worth|priced\s+at|offer\s+(?:is|at|of)|price\s+(?:is|of|was))\s+(?P<cur2>[$\u00a3\u20ac])\s?(?P<n2>\d[\d,]*(?:\.\d+)?)\s?(?P<k2>k\b)?(?!\s*(?:/|a|per)\s?(?:day|week|month|mo|lead|click)\b)", re.I)
# What the message must ask for: a rate, a total or a diagnosis worked out of those counts.
_ASKS = re.compile(r"\b(?:show(?:[- ]?up)?|close|closing|conversion|booking|attendance|win|sales|sign[- ]?up)\s+(?:rates?|ratio|percentages?|%)|\bconver(?:sion|t(?:ed|s)?)\b|"
                   r"\b(?:what|which)\s+(?:percent(?:age)?|%|share|proportion)\b|\bhow\s+many\s+percent\b|\b(?:total|overall)\s+(?:revenue|sales)\b|"
                   r"\bhow\s+much\s+(?:revenue|money|did\s+(?:we|i|they)\s+make|have\s+(?:we|i|they)\s+made)\b|\b(?:what(?:'s|\u2019s|\s+is|\s+was)|calculate|work\s+out)\b[^.?!\n]{0,60}\b(?:rates?|revenue|total|ratio)\b|"
                   r"\bhow\s+many\b[^.?!\n]{0,40}\b(?:show(?:ed)?(?:\s+up)?|clos(?:e|ed)|convert(?:ed)?)\b|"
                   r"\bwhat\s+(?:should|would|do)\s+(?:we|i|they|you)\s+fix\b|\bwhere\s+(?:are|am)\s+(?:we|i)\s+(?:leaking|losing)\b", re.I)
_FIX = re.compile(r"\bfix\b|\bimprove\b|\bleak(?:ing)?\b|\blosing\b|\bbottleneck\b|\bwork\s+on\s+first\b|\bfocus\s+on\b|\bwhat(?:'s|\s+is)\s+wrong\b|\bpriorit", re.I)
_MAKE = re.compile(r"\b(?:write|draft|build|create|make\s+me|generate|script|spreadsheet|calculator|template|email\s+(?:my|the|them))\b", re.I)
_WORD = {key: re.compile(r"(?:\s+(?:of\s+(?:them|those|whom)|people|leads(?=\s+\w)|calls(?=\s+\w)|folks))?" + _ADJ + r"\s+(?:" + words + r")\b", re.I) for key, words in _COUNTS}
_NAME = {"clicks": "clicks", "leads": "leads", "registrants": "registrants", "booked": "booked calls", "attendees": "attendees", "closes": "deals closed"}


def _int(s): return int(s.replace(",", ""))


def figures(text):
    """-> {"clicks", "leads", "registrants", "booked", "attendees", "closes": int, "price": float, "cur": str}, only what the message says."""
    t = re.sub(r"\b(?:nobody|no one)\s+bought\b", "0 bought", turn_amounts.normalize(text or ""), flags=re.I)
    t = re.sub(r"\d+(?:\.\d+)?\s*(?:%|per\s*cent\b)", " ", t, flags=re.I)
    out = {}
    m = _PRICE.search(t)
    if m:
        out["price"] = float((m.group("n") or m.group("n2")).replace(",", "")) * (1000 if (m.group("k") or m.group("k2")) else 1)
        out["cur"] = m.group("cur") or m.group("cur2")
    plain = re.sub(r"[$\u00a3\u20ac]\s?\d[\d,.]*\s?k?\b", " ", t)   # money is never a head count
    for key, rx in (("closes", _CLOSED_FRONT), ("booked", _BOOKED_FRONT)):
        m = rx.search(plain)
        if m: out[key] = _int(m.group("n")); plain = plain[:m.start("n")] + " " * (m.end("n") - m.start("n")) + plain[m.end("n"):]
    for m in re.finditer(r"(?<![\d.,%$\u00a3\u20ac])" + _N, plain):   # each number belongs to the count word that follows it soonest
        near = [(w.end(), key, w) for key, words in _COUNTS for w in [_WORD[key].match(plain[m.end():])] if w]
        if not near: continue
        key, v = min(near, key=lambda x: x[0])[1], _int(m.group("n"))
        if out.get(key, v) != v: out["twice"] = True   # "120 registrants last month, 200 this month": two sets, so no single sum
        out.setdefault(key, v)
    return out


def asks(text):
    """The message brings its own counts (two or more, or one with a price) and asks for a rate, a total or what to fix. Such a message is
    never a request to open the stored pipeline, nor to review a piece of work ("show rate" is not "rate this")."""
    t = str(text or "")
    if not t or len(t) > 1500 or "[Attached " in t or not (_ASKS.search(t) or re.search(r"\bwhy\s*\?", t, re.I)): return False
    f = figures(t); n = sum(1 for k, _ in _COUNTS if k in f)
    return n >= 2 or (n == 1 and "price" in f)


def _pct(a, b):
    v = 100 * a / b
    return (f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}") + "%"


def compute(f):
    """-> [(label, top key, bottom key, value)] for every rate two given counts allow; the count order decides which is over which."""
    have = [k for k, _ in _COUNTS if f.get(k)]
    out = []
    def rate(label, a, b):
        if f.get(b) and a in f and f[a] <= f[b]: out.append((label, a, b, f[a] / f[b]))
    if "attendees" in f and "booked" in f and "registrants" in f:
        rate("Show rate from booked calls", "attendees", "booked")
        rate("Show rate from registrations", "attendees", "registrants")
    elif "attendees" in f: rate("Show rate", "attendees", next((k for k in ("registrants", "booked", "leads") if k in have), ""))
    if "booked" in f: rate("Booking rate", "booked", next((k for k in ("leads", "registrants", "clicks") if k in have), ""))
    if "leads" in f: rate("Lead rate", "leads", "clicks")
    if "registrants" in f: rate("Sign-up rate", "registrants", "clicks")
    if "closes" in f:
        for b in ("attendees", "booked"): rate(f"Close rate from {_NAME[b]}", "closes", b)
        top = next((k for k in ("registrants", "leads") if k in have), "")
        rate(f"Close rate from all {_NAME.get(top, '')}", "closes", top)
    return out


def _first_fix(f, rates, money):
    """The stage to work on first, from these numbers only: the one whose lost people cost the most deals, with the sum shown."""
    r = {a: (b, v) for label, a, b, v in rates if a != "closes"}
    close = next(((b, v) for label, a, b, v in rates if a == "closes" and b in ("attendees", "booked")), None)
    show = r.get("attendees")
    if show and show[1] < 0.5:
        b, v = show; lost = f[b] - f["attendees"]
        out = [f"**Fix the show rate first.** {lost:,} of {f[b]:,} {_NAME[b]} never turned up, so they never heard the offer."]
        if close:
            half = f[b] * 0.5; got = half * close[1]
            out[0] += f" If half had come and you closed at the same rate, that is about {got:.1f} deals instead of {f['closes']:,}" + (f", or {money(got * f['price'])}" if f.get("price") else "") + "."
        out += ["- Send a reminder the day before, one hour before and as you start, by email and text.",
                "- Give one reason to be there live that people who miss it don't get.",
                f"- Shorten the gap between {'booking' if b == 'booked' else 'signing up'} and the event, and have them add it to their calendar straight away."]
        return "\n".join(out)
    if close:
        b, v = close; lost = f[b] - f["closes"]
        more = f" Closing one more in every ten would add {f[b] * 0.1:.1f} deals" + (f", about {money(f[b] * 0.1 * f['price'])}" if f.get("price") else "") + "." if f[b] >= 10 else ""
        return "\n".join([f"**Fix the close first.** {lost:,} of {f[b]:,} {_NAME[b]} heard the offer and didn't buy.{more}",
                          "- Write down the reason each one gave for not buying and answer the most common one before you give the price.",
                          "- Ask for the decision on the day, with one clear next step.",
                          "- Follow up with everyone who came and didn't buy within a day."])
    if r.get("booked"):
        b, v = r["booked"]
        return f"**Fix the booking step first.** {f[b] - f['booked']:,} of {f[b]:,} {_NAME[b]} never booked. Give me how many turned up and how many you closed and I can check the later steps too."
    return ""


def answer(text, default_currency="\u00a3"):
    """The worked answer, or '' when the message is not a sum on its own counts."""
    if not asks(text) or _MAKE.search(text or ""): return ""
    f = figures(text)
    if f.pop("twice", None): return ""
    if turn_amounts.mixed(text): return turn_amounts.EXCHANGE
    rates = compute(f)
    revenue = f["closes"] * f["price"] if "closes" in f and "price" in f else None
    if not rates and revenue is None: return ""
    from .advice_math import money as _m
    money = lambda x: _m(x, f.get("cur") or default_currency)
    lines = [f"- {label}: {f[a]:,} \u00f7 {f[b]:,} = **{_pct(f[a], f[b])}**" for label, a, b, _v in rates]
    if revenue is not None: lines.append(f"- Total revenue: {f['closes']:,} \u00d7 {money(f['price'])} = **{money(revenue)}**")
    if revenue is not None:
        note = turn_amounts.adjustment(text, revenue, f["price"], money)
        if note: lines.append("- " + note)
    out = "From the numbers you gave:\n\n" + "\n".join(lines)
    if re.search(r"\brevenue\b|\bhow\s+much\b", text, re.I) and revenue is None: out += "\n\nFor the revenue I also need " + ("the price of each deal." if "closes" in f else "how many you closed and the price of each deal.")
    if _FIX.search(text):
        fix = _first_fix(f, rates, money)
        if fix: out += "\n\n" + fix
    return out


def checked(text, asked):
    """A written answer to a sum on their own counts, held to that sum: every rate asked for is there with the right value (whole or one
    decimal), or the worked answer is given instead."""
    out = answer(asked) if text else ""
    if not out: return text
    said = {round(float(x), 1) for x in re.findall(r"(\d{1,3}(?:\.\d+)?)\s?%", text)}
    ok = lambda v: any(abs(s - 100 * v) < 0.06 or s == int(s) and abs(s - 100 * v) <= 0.5 for s in said)
    rates = compute(figures(asked))
    want = [[v for label, a, _b, v in rates if a == key] for key, rx in (("attendees", r"\bshow(?:[- ]?up)?\s+rate|\battendance\s+rate"), ("closes", r"\bclos(?:e|ing)\s+(?:rate|ratio)|\bconversion\s+rate"), ("booked", r"\bbooking\s+rate"))
            if re.search(rx, asked, re.I)]
    return text if all(not vs or any(ok(v) for v in vs) for vs in want) else out


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or not raw: return False
    out = answer(raw)
    if not out: return False
    from . import llm
    f = figures(raw)
    if "price" not in f and not _FIX.search(raw) and llm.available(): return False   # only rates asked for: the answer is written as usual and `checked` holds it to the sum
    from . import claim_check; claim_check.worked_out(out)
    turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
    turn.say(out, pace=False)
    return True
