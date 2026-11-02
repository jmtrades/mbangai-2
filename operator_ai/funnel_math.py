"""fix5: funnel unit economics done with arithmetic, not the LLM.
'cost per lead £18, 40% book, 60% show, I close 25%' -> exact cost per booked call / show / client, a scale verdict against the
member's own price, saved to memory so 'remind me what my cost per client was' gives the same number. Rates are the member's own."""
import re

CPL = re.compile(r"(?:cost per lead|cpl|per lead cost)\D{0,15}£\s?(\d+(?:\.\d+)?)|£\s?(\d+(?:\.\d+)?)\s*(?:per|a|/)\s*lead", re.I)
BOOK = re.compile(r"(\d{1,3})\s*%\s*(?:of\s+(?:leads|them|people)\s+)?(?:book|booking)|book(?:ing)?\s*(?:rate)?\D{0,12}(\d{1,3})\s*%", re.I)
SHOW = re.compile(r"(\d{1,3})\s*%\s*(?:of\s+\w+\s+)?show|show(?:[- ]up)?\s*(?:rate)?\D{0,12}(\d{1,3})\s*%", re.I)
CLOSE = re.compile(r"clos\w*\s*(?:rate)?\D{0,12}(\d{1,3})\s*%|(\d{1,3})\s*%\s*(?:of\s+\w+\s+)?(?:close|closed|buy|sign)", re.I)
ASK = re.compile(r"\b(?:cost per (?:client|customer|sale|acquisition)|cac|cpa|acquisition cost|should i scale|scale (?:my )?spend)\b", re.I)
RECALL = re.compile(r"\b(?:remind me|what (?:did|was|is)|what's)\b[^?\n]{0,40}\b(?:cost per (?:client|customer|sale|acquisition)|cac)\b", re.I)

def _g(rx, t):
    m = rx.search(t)
    if not m: return None
    v = next(x for x in m.groups() if x is not None); return float(v)

def parse(t):
    t = t or ""
    if not ASK.search(t): return None
    cpl, b, s, c = _g(CPL, t), _g(BOOK, t), _g(SHOW, t), _g(CLOSE, t)
    if None in (cpl, b, s, c) or not all(0 < x <= 100 for x in (b, s, c)): return None
    return {"cpl": cpl, "book": b / 100, "show": s / 100, "close": c / 100}

def _gbp(x): return f"£{x:,.0f}" if abs(x - round(x)) < 0.005 or x >= 100 else f"£{x:,.2f}"

def _price(user):
    from . import advice_math as AM, settings
    try: b = settings.get("business", {}) or {}
    except Exception: b = {}
    try: p = AM.figures(user["username"], "")["price"]
    except Exception: p = None
    txt = " ".join(str(b.get(k) or "") for k in ("price", "offer"))
    split = split_price(txt)
    if split: return split
    return p, bool(re.search(r"/\s*mo\b|\bmonth|\bmonthly\b|\bretainer\b|\bper month\b|\ba month\b", txt, re.I))

MO_RX = re.compile(r"^\s*(?:/\s*mo|a month|per month|monthly|/\s*month|pm\b)", re.I)
def split_price(txt):
    """'£2,500 one-off plus £99 a month' -> (2500, False, 99): the one-off pays back, the monthly is extra."""
    amts = [(float(a.replace(",", "")), txt[m_end:m_end + 20]) for a, m_end in
            ((m.group(1), m.end()) for m in re.finditer(r"£\s?(\d[\d,]*(?:\.\d+)?)", txt or ""))]
    mo = [a for a, after in amts if MO_RX.search(after)]
    one = [a for a, after in amts if not MO_RX.search(after)]
    if mo and one: return one[0], False, mo[0]
    return None

def compute(f, price=None, monthly=False, recurring=None):
    booked = f["cpl"] / f["book"]; show = booked / f["show"]; cac = show / f["close"]
    r = {**f, "per_booked": booked, "per_show": show, "cac": cac, "price": price, "monthly": monthly, "recurring": recurring}
    if price:
        r["payback_months"] = cac / price if monthly else None
        r["ok"] = (cac <= price) if not monthly else (cac / price <= 3)
        # fix6: '£297 for the course plus £49 a month': a shortfall on the one-off is paid back by the monthly part
        if not monthly and recurring and cac > price:
            r["rec_months"] = (cac - price) / recurring
            r["ok"] = r["rec_months"] <= 3
    return r

def text(r):
    L = [f"**Your cost per client is {_gbp(r['cac'])}.**", "",
         f"- Cost per lead: {_gbp(r['cpl'])}",
         f"- {r['book']*100:g}% book → cost per booked call: {_gbp(r['cpl'])} ÷ {r['book']:g} = {_gbp(r['per_booked'])}",
         f"- {r['show']*100:g}% show → cost per call held: {_gbp(r['per_booked'])} ÷ {r['show']:g} = {_gbp(r['per_show'])}",
         f"- {r['close']*100:g}% close → cost per client: {_gbp(r['per_show'])} ÷ {r['close']:g} = **{_gbp(r['cac'])}**", ""]
    p = r.get("price")
    if p and r["monthly"]:
        if r["payback_months"] <= 1:
            L.append(f"At {_gbp(p)} a month, the first month's payment covers the acquisition cost, so each client is profitable from month one.")
            L.append("You can scale: raise spend about 20% a week while cost per client holds, and watch who cancels early.")
        else:
          L.append(f"At {_gbp(p)} a month, a new client pays back their acquisition cost in about {r['payback_months']:.1f} months.")
          L.append(f"That works if clients stay well past {r['payback_months']:.0f} month{'s' if round(r['payback_months']) != 1 else ''}: scale spend in steps of about 20% a week while cost per client holds, and watch who cancels early." if r["ok"] else
                 "That's too slow to pour money in: fix show-up and close first (they're the cheapest levers), then scale in 20% steps.")
    elif p:
        _rec = f", plus {_gbp(r['recurring'])} a month after that" if r.get("recurring") else ""
        if r.get("rec_months") is not None:
            m = r["rec_months"]; short = r["cac"] - p
            L.append(f"At {_gbp(p)} up front you're {_gbp(short)} short of that per client, and the {_gbp(r['recurring'])} a month covers the gap "
                     + ("in the first month." if m <= 1 else f"in about {m:.1f} months."))
            L.append("You can scale: raise spend about 20% a week while cost per client holds, and track how many buyers take and keep the monthly part (that's what makes it profitable)."
                     if r["ok"] else "That's too slow to pour money in: fix show-up and close first (they're the cheapest levers), then scale in 20% steps.")
        else:
          L.append(f"At {_gbp(p)} up front you make about {_gbp(p - r['cac'])} per client after ad cost{_rec}." if r["ok"] and _rec else
                 f"At {_gbp(p)} a sale you make about {_gbp(p - r['cac'])} per client after ad cost." if r["ok"] else f"At {_gbp(p)} a sale you lose about {_gbp(r['cac'] - p)} per client on ad cost alone.")
          L.append("You can scale: raise spend about 20% a week while cost per client holds." if r["ok"] else "Don't scale yet: lift show-up or close first, then re-run this.")
    else:
        L.append("Tell me your price and I'll tell you whether that cost per client lets you scale.")
    lever = min(("show", r["show"]), ("close", r["close"]), ("book", r["book"]), key=lambda x: x[1] / {"show": .7, "close": .3, "book": .4}[x[0]])[0]
    L.append({"show": "Biggest lever: show-up. Reminder texts and a short pre-call video usually move it most.",
              "close": "Biggest lever: close rate. Tighten the call script and qualify harder before the call.",
              "book": "Biggest lever: booking rate. Make the booking step the only call to action."}[lever])
    L.append("\nThese are your numbers, worked exactly; nothing was changed or spent.")
    return "\n".join(L)

def summary(r):
    return (f"Cost per client {_gbp(r['cac'])} (CPL {_gbp(r['cpl'])}, {r['book']*100:g}% book, {r['show']*100:g}% show, {r['close']*100:g}% close; "
            f"{_gbp(r['per_booked'])} per booked call, {_gbp(r['per_show'])} per call held).")

def t_funnel_math(turn, sid, c, user):
    from . import advice_math as AM
    f = parse(turn.user_text)
    if not f:
        rec = AM._recall(user["username"], "funnel_math")
        if rec:
            turn.step(sid, label="From what we worked out", status="done")
            turn.say(f"From what we worked out together: {rec['text']} Give me new numbers any time and I'll redo it."); return {"tool": "funnel_math", "final": True}
        turn.say("Give me your cost per lead and the % that book, show up and close, and I'll work out your exact cost per client."); return {"tool": "funnel_math", "final": True}
    _pp = _price(user); r = compute(f, *_pp)
    turn.step(sid, label=f"Cost per client: {_gbp(r['cac'])}", status="done")
    AM._save(user["username"], "funnel_math", summary(r), "fm", getattr(turn, "tid", None))
    turn.say(text(r))
    return {"tool": "funnel_math", "final": True, "cac": round(r["cac"], 2)}

def route(t, user):
    if len(t or "") > 600: return None
    if parse(t): return {"action": "tools", "say": "", "calls": [{"tool": "funnel_math"}]}, "fast"
    if RECALL.search(t or ""):
        from . import advice_math as AM
        if AM._recall(user["username"], "funnel_math"): return {"action": "tools", "say": "", "calls": [{"tool": "funnel_math"}]}, "fast"
    return None
