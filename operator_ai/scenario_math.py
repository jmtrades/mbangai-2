"""'If I spend $6,000/mo at $40 CPL, 25% book, 70% show, 20% close on a $5,000 offer, how many clients and what ROAS?'
A what-if built from the member's own numbers is arithmetic. It needs no ad account, no profile and no model: spend / cost per lead = leads,
then each rate in turn, then revenue and ROAS. Only the numbers in the message are used; a missing one is named, never assumed."""
import re

from . import turn_amounts

_CUE = re.compile(r"\b(?:if|what\s+if|assum(?:e|ing)|suppos(?:e|ing)|imagine|hypothetical(?:ly)?|scenario|let(?:'|\u2019)?s\s+say|say\s+(?:i|we|my|it|a|an|the|[$\u00a3\u20ac]?\d)|"
                  r"would\s+(?:i|we|it|that|this|my)|could\s+(?:i|we)|how\s+many\s+\w+\s+would)\b", re.I)
_AT_CPL = re.compile(r"\bat\s+(?:an?\s+)?[$\u00a3\u20ac]\s?\d[\d,.]*\s*(?:cpl|cost\s+per\s+lead|(?:per|a|/)\s*lead)\b", re.I)
# A question about what really happened, whatever numbers it names.
_REAL = re.compile(r"\b(?:pull|fetch|live|yesterday|why\s+(?:did|has|have|is|are|was|were)|(?:last|past|this)\s+(?:week|month|quarter|\d+\s+days?)|earlier\s+in\s+this\s+chat|right\s+now)\b", re.I)
_MONEY = r"(?P<cur>[$\u00a3\u20ac])\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s?(?P<k>k\b|m\b)?"
_CPL = (re.compile(_MONEY + r"\s*(?:cpl\b|cost\s+per\s+lead|(?:per|a|/)\s*lead\b|leads\b)", re.I),
        re.compile(r"\b(?:cpl|cost\s+per\s+lead)\s*(?:is|of|at|=|:|around|about|was)?\s*" + _MONEY, re.I))
_SPEND = (re.compile(r"\b(?:spend(?:s|ing)?|budget|ad\s+spend|invest(?:ing)?|put(?:ting)?|run(?:ning)?)\b\s*(?:is|of|at|=|:|about|around|in)?\s*" + _MONEY, re.I),
          re.compile(_MONEY + r"\s*(?:(?:/|a|per)\s?(?:day|week|month|mo)\b\s*)?(?:in|on|of|for)?\s*(?:meta|facebook|instagram|google|ad|ads|paid)\b", re.I))
_PRICE = (re.compile(r"\b(?:clos(?:e|es|ed)|each|sold|sell|priced)\s+(?:at|for|on)\s+" + _MONEY, re.I),
          re.compile(_MONEY + r"\s*each\b", re.I),
          re.compile(_MONEY + r"\s*(?:\w+[- ]){0,2}?(?:offer|program(?:me)?|package|product|service|course|price|deal|retainer|client\s+value|average\s+sale|coaching)\b", re.I),
          re.compile(r"\b(?:offer|price|priced|program(?:me)?|package|product|deal|charge|charging|sell(?:ing)?\s+(?:it\s+)?(?:for|at)|aov|client\s+(?:is\s+)?worth)\s*(?:is|of|at|=|:|for|price)*\s*" + _MONEY, re.I))
_PER = re.compile(r"^\s*(?:/|a|per)\s?(day|week|month|mo)\b", re.I)
_RATE = {"book": re.compile(r"\bbook(?:ed|ing|ings|s)?\b", re.I), "show": re.compile(r"\bshow(?:s|ing|ed)?\b|\battend(?:ance|s)?\b", re.I),
         "close": re.compile(r"\bclos(?:e|es|ing|ed)\b|\bconver(?:t|ts|sion)\b|\b(?:buys?|bought|purchases?|purchased)\b", re.I)}
_ASKS = re.compile(r"\?|\bhow\s+(?:many|much)\b|\bwhat(?:'s|\u2019s)?\b|\bcalculate\b|\bwork\s+out\b|\broas\b|\brevenue\b|\bclients?\b", re.I)


def _money(rxs, t):
    for rx in rxs:
        m = rx.search(t)
        if m: return float(m.group("n").replace(",", "")) * {"k": 1e3, "m": 1e6}.get((m.group("k") or "").lower(), 1), m
    return None, None


_OTHER_RATE = r"(?:vat|tax(?:es)?|discounts?|refunds?|commissions?|fees?|margin)\b"
_COST_BEFORE = re.compile(r"\b" + _OTHER_RATE + r"(?:\s+rate)?\s*(?:of|at|is|:|=)?\s*$", re.I)
_COST_AFTER = re.compile(r"^\s*" + _OTHER_RATE, re.I)


def _rates(t):
    """The percentage that belongs to each word, whichever comes first in the way the member writes ("25% book rate" or "book rate 25%")."""
    pcts = [(m.start(), m.end(), float(m.group(1))) for m in re.finditer(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?(?:%|per\s*cent\b)", t, re.I)]
    words = sorted((m.start(), m.end(), k) for k, rx in _RATE.items() for m in rx.finditer(t))
    out = {}
    if not pcts or not words: return out
    number_first = pcts[0][0] < next((w[0] for w in words if abs(w[0] - pcts[0][0]) < 40), 10 ** 9)
    for i, (s, e, v) in enumerate(pcts):
        # Keep unrelated percentages as boundaries, never as funnel inputs.
        if _COST_BEFORE.search(t[:s]) or _COST_AFTER.match(t[e:]):
            continue
        lo = pcts[i - 1][1] if i else 0; hi = pcts[i + 1][0] if i + 1 < len(pcts) else len(t)
        after = [k for a, _b, k in words if e <= a < min(hi, e + 40)]; before = [k for a, _b, k in words if max(lo, s - 40) <= a < s]
        # When the speaker switches between "booking rate 25%" and
        # "80% show", prefer the label inside the same clause.
        local_after = [k for a, _, k in words if e <= a < min(hi, e + 40) and not re.search(r"[,;.!?]", t[e:a])]
        local_before = [k for _, b, k in words if max(lo, s - 40) <= b <= s and not re.search(r"[,;.!?]", t[b:s])]
        if local_after or local_before:
            after, before = local_after, local_before
        k = (after[:1] or before[-1:]) if number_first else (before[-1:] or after[:1])
        if k and k[0] not in out and 0 <= v <= 100: out[k[0]] = v / 100
    return out


def numbers(text):
    """-> {spend, per, cpl, price, book, show, close, cur} with only what the message says."""
    t = turn_amounts.normalize(text or ""); out = {}
    cpl, m = _money(_CPL, t)
    if m: out["cpl"] = cpl; out["cur"] = m.group("cur"); t = t[:m.start("cur")] + " " * (m.end() - m.start("cur")) + t[m.end():]
    spend, m = _money(_SPEND, t)
    if m:
        per = _PER.match(t[m.end("k") if m.group("k") else m.end("n"):])
        out["spend"] = spend; out.setdefault("cur", m.group("cur"))
        if per: out["per"] = {"mo": "month"}.get(per.group(1).lower(), per.group(1).lower())
        t = t[:m.start("cur")] + " " * (m.end("n") - m.start("cur")) + t[m.end("n"):]
    first, m = _money((re.compile(_MONEY + r"\s*up[ -]?front\b", re.I),), t)
    if m:
        recurring, extra = _money((re.compile(r"^\s*,?\s*(?:plus|and|\+)\s*" + _MONEY +
                                              r"\s*(?:/|per |a )\s*mo(?:nth)?\b", re.I),), t[m.end():])
        if extra and extra["cur"] == m["cur"]:
            out["first_month"] = True
            first += recurring
        elif re.search(r"(?i)\b(?:plus|and|then)\b|\+", t[m.end():]):
            out["complex_price"] = True
        out["price"] = first
        out.setdefault("cur", m["cur"])
    price, m = _money(_PRICE, t) if not m else (None, None)
    if m: out["price"] = price; out.setdefault("cur", m.group("cur"))
    out.update(_rates(re.sub(r"\d+(?:\.\d+)?%\s+refunds?\b", "", t, flags=re.I)))
    return out


def is_hypothetical(text):
    """A what-if that brings its own numbers. A question about results that really happened is not one, whatever figure it quotes."""
    t = text or ""
    if len(t) > 1500 or _REAL.search(t): return False
    n = {k: v for k, v in numbers(t).items() if k not in ("cur", "per")}
    if not n: return False
    return bool(_CUE.search(t)) or len(n) >= 4 or (len(n) >= 2 and bool(_AT_CPL.search(t)) and bool(re.search(r"\bhow\s+many\b|\bwhat\s+(?:roas|revenue)\b", t, re.I)))


def _n(x):
    return f"{x:,.0f}" if abs(x - round(x)) < 0.005 else f"{x:,.2f}".rstrip("0").rstrip(".")


def compute(f):
    """Every step the numbers allow, in order, unrounded."""
    if not f.get("spend") or not f.get("cpl"): return {}
    out = {"leads": f["spend"] / f["cpl"]}; at = out["leads"]
    for k, name in (("book", "booked"), ("show", "held"), ("close", "clients")):
        if f.get(k) is None: return out
        at = out[name] = at * f[k]
    if at: out["cost_per_client"] = f["spend"] / at
    if f.get("price") is not None: out["revenue"] = at * f["price"]; out["roas"] = out["revenue"] / f["spend"]
    return out


def answer(text, default_currency="$"):
    """The worked answer, or '' when the message is not a what-if with enough numbers to work anything out."""
    from .fee_math import compare
    comparison = compare(text or "")
    if comparison:
        return comparison
    if not is_hypothetical(text) or not _ASKS.search(text or ""): return ""
    if re.search(r"\b(?:write|draft|build|create|make|generate|script|email|page|calculator)\b", text or "", re.I): return ""
    if turn_amounts.mixed(text): return turn_amounts.EXCHANGE
    f = numbers(text); per100 = not f.get("spend") and bool(f.get("cpl")) and any(f.get(k) for k in _RATE) and bool(_CUE.search(text or ""))
    if f.get("complex_price") or ("price" not in f and re.search(r"(?i)\b(?:upfront|deposit|instalments?|retainer|payment plan)\b", text)):
        return ""
    start = re.search(r"(?<![\w.,£$€])(\d[\d,]*)\s+(?:(?:people\s+)?(?:opt[ -]?ins?|sign[ -]?ups?|register)|registrants?)\b", text, re.I)
    if start and "book" not in f and all(k in f for k in ("show", "close", "price")):
        count = int(start[1].replace(",", ""))
        attendees = count * f["show"]
        sales = attendees * f["close"]
        cur = f.get("cur", default_currency)
        return (f"{count:,} × {_n(f['show'] * 100)}% = {_n(attendees)} attendees.\n"
                f"{_n(attendees)} × {_n(f['close'] * 100)}% = {_n(sales)} sales.\n"
                f"{_n(sales)} × {cur}{_n(f['price'])} = {cur}{_n(sales * f['price'])} total revenue.")
    if per100: f = {**f, "spend": 100 * f["cpl"]}   # no budget given: worked per 100 leads, and said so
    r = compute(f)
    if "booked" not in r and not (per100 and r): return ""
    from .advice_math import money
    cur = f.get("cur") or default_currency; m = lambda x: money(x, cur)
    per = f" a {f['per']}" if f.get("per") else ""
    pc = lambda k: _n(f[k] * 100) + "%"
    steps = [f"Ad spend for 100 leads: 100 \u00d7 {m(f['cpl'])} = **{m(f['spend'])}**"] if per100 else [f"Leads: {m(f['spend'])} \u00f7 {m(f['cpl'])} = **{_n(r['leads'])}**"]
    if "booked" in r: steps.append(f"Booked calls: {_n(r['leads'])} \u00d7 {pc('book')} = **{_n(r['booked'])}**")
    if "held" in r: steps.append(f"Calls held: {_n(r['booked'])} \u00d7 {pc('show')} = **{_n(r['held'])}**")
    if "clients" in r: steps.append(f"Clients: {_n(r['held'])} \u00d7 {pc('close')} = **{_n(r['clients'])}**")
    if "revenue" in r:
        steps += [f"Revenue: {_n(r['clients'])} \u00d7 {m(f['price'])} = **{m(r['revenue'])}**", f"ROAS: {m(r['revenue'])} \u00f7 {m(f['spend'])} = **about {r['roas']:.1f}x**"]
        note = turn_amounts.adjustment(text, r["revenue"], f["price"], m)
        if note: steps.append(note)
    if r.get("clients") == 0: steps.append("Ad cost per client is undefined with no clients.")
    if "cost_per_client" in r: steps.append(f"Ad cost per client: {m(f['spend'])} \u00f7 {_n(r['clients'])} = **{m(r['cost_per_client'])}**")
    if per100: per = " from every 100 leads"
    if "clients" in r:
        c = r["clients"]; whole = round(c) if c >= 1 else c
        got = f"**about {_n(whole)} client{'' if whole == 1 else 's'}{per}**" + (f" ({_n(c)} before rounding)" if abs(c - whole) > 0.005 else "")
    if "roas" in r: head = f"Based on the numbers you gave, that works out at {got} and a ROAS of **about {r['roas']:.1f}x**."
    elif "clients" in r: head = f"Based on the numbers you gave, that works out at {got}."
    else: head = "Based on the numbers you gave, here is how far they go."
    if f.get("first_month"): head += " Month one includes the upfront payment and the first monthly payment."
    missing = [w for k, w in (("book", "booking rate"), ("show", "show rate"), ("close", "close rate"), ("price", "offer price")) if f.get(k) is None]
    if missing: tail = "To take it further I need your " + (missing[0] if len(missing) == 1 else ", ".join(missing[:-1]) + " and " + missing[-1]) + "."
    else: tail = "You can't sign part of a client, so expect some months to land just under that and some just over. This is a projection from your figures, not a result. ROAS uses gross revenue and ad spend only."
    return head + "\n\n" + "\n".join("- " + s for s in steps) + "\n\n" + tail


def with_history(raw, prior):
    """Carry an explicit price in the same thread, never a goal, spend or CPL."""
    if not is_hypothetical(raw) or "price" in numbers(raw): return raw
    switch = re.compile(
        r"\b(?:another|other|different|new|second|next)\s+(?:client|offer|business)\b|"
        r"\b(?:switch(?:ing)?|chang(?:e|ing))\s+(?:to\b|clients?\b|businesses\b|offers?\b)|"
        r"\b(?:ignore|forget|disregard|discard)\b[^.!?]{0,50}\b(?:price|offer|figure|amount|number)s?\b", re.I)
    if switch.search(raw) or re.search(r"\b(?:client|for) [A-Z][\w-]+", raw): return raw
    for msg in prior[:2]:
        if switch.search(msg): break
        if re.search(r"\b(?:goal|target|budget)\b", msg, re.I): continue
        _, match = _money(_PRICE, turn_amounts.normalize(msg))
        if match:
            return f"{raw} Offer price: {match['cur']}{match['n'].rstrip(',')}{match['k'] or ''}."
    return raw


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or not raw: return False
    if getattr(turn, "tid", None) and is_hypothetical(raw):
        from .agent import _said_before
        raw = with_history(raw, _said_before(turn.tid, getattr(turn, "mid", None)))
    out = answer(raw)
    if not out: return False
    from . import claim_check; claim_check.worked_out(out)
    turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
    turn.say(out, pace=False)
    return True
