"""fix5: funnel unit economics done with arithmetic, not the LLM.
'cost per lead £18, 40% book, 60% show, I close 25%' -> exact cost per booked call / show / client, a scale verdict against the
member's own price, saved to memory so 'remind me what my cost per client was' gives the same number. Rates are the member's own.

Package 06: the verdict is labelled by what it covers. With only cost per lead, rates and price it is an ACQUISITION-ONLY view
(ad cost against price) and says so; it never calls the business profitable. Give delivery cost (COGS), payment fees, refunds,
fixed costs and ad spend and it adds the FULL-COST view, which is what gates any "profitable / scale" wording. Currency and period
are explicit fields; invalid inputs come back as labelled errors, never NaN or a negative cost per client."""
import math, re
from .advice_math import DEFAULT_CURRENCY, UNKNOWN, currency_of, rate_error, amount_error

CPL = re.compile(r"(?:cost per lead|cpl|per lead cost)\D{0,15}[£$€]\s?(\d+(?:\.\d+)?)|[£$€]\s?(\d+(?:\.\d+)?)\s*(?:per|a|/)\s*lead", re.I)
BOOK = re.compile(r"(\d{1,3})\s*%\s*(?:of\s+(?:leads|them|people)\s+)?(?:book|booking)|book(?:ing)?\s*(?:rate)?\D{0,12}(\d{1,3})\s*%", re.I)
SHOW = re.compile(r"(\d{1,3})\s*%\s*(?:of\s+\w+\s+)?show|show(?:[- ]up)?\s*(?:rate)?\D{0,12}(\d{1,3})\s*%", re.I)
CLOSE = re.compile(r"clos\w*\s*(?:rate)?\D{0,12}(\d{1,3})\s*%|(\d{1,3})\s*%\s*(?:of\s+\w+\s+)?(?:close|closed|buy|sign)", re.I)
ASK = re.compile(r"\b(?:cost per (?:client|customer|sale|acquisition)|cac|cpa|acquisition cost|should i scale|scale (?:my )?spend)\b", re.I)
RECALL = re.compile(r"\b(?:remind me|what (?:did|was|is)|what's)\b[^?\n]{0,40}\b(?:cost per (?:client|customer|sale|acquisition)|cac)\b", re.I)

# full-cost inputs (optional; only when said): refunds %, payment fees %, delivery cost per client, fixed costs a month, ad spend a month, clients a month
_AMT = r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?"
COSTS = {"refund_pct": re.compile(r"refunds?(?: rate)?\D{0,12}?(\d{1,3}(?:\.\d+)?)\s*%|(\d{1,3}(?:\.\d+)?)\s*%\s*refunds?", re.I),
         "fee_pct": re.compile(r"(?:payment |card |processing |platform )?fees?\D{0,12}?(\d{1,2}(?:\.\d+)?)\s*%|(\d{1,2}(?:\.\d+)?)\s*%\s*(?:in )?fees?", re.I),
         "cogs": re.compile(r"(?:cogs|cost (?:to|of) (?:deliver\w*|fulfil\w*|serv\w+)|delivery cost|fulfil\w+ cost)\D{0,16}?" + _AMT, re.I),
         "fixed_month": re.compile(r"(?:fixed costs?|overheads?|expenses|rent and software)\D{0,16}?" + _AMT, re.I),
         "ad_spend_month": re.compile(r"(?:ad spend|spend on ads|ads? budget)\D{0,16}?" + _AMT, re.I),
         "clients_month": re.compile(r"(\d{1,4})\s*(?:new\s+)?(?:clients?|customers?|students?|sales)\s*(?:a|per|each|every)\s*month", re.I)}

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

def parse_errors(t):
    """Why parse() said no, as labelled errors (the chat path tells the member which number is missing or impossible)."""
    t = t or ""; errs = []
    cpl, b, s, c = _g(CPL, t), _g(BOOK, t), _g(SHOW, t), _g(CLOSE, t)
    e = amount_error("cpl", cpl, "cost per lead")
    if e: errs.append(e)
    for k, v, lab in (("book", b, "booking rate"), ("show", s, "show-up rate"), ("close", c, "close rate")):
        e = rate_error(k, v, lab)
        if e: errs.append(e)
    return errs

def parse_costs(t):
    """Full-cost inputs that were actually said. {} when none: the verdict then stays acquisition-only and says so."""
    t = t or ""; out = {}
    for k, rx in COSTS.items():
        m = rx.search(t)
        if not m: continue
        g = [x for x in m.groups() if x is not None]
        v = float(g[0].replace(",", ""))
        if k.endswith("_pct"): out[k] = v / 100
        elif k == "clients_month": out[k] = v
        else: out[k] = v * (1000 if len(g) > 1 and g[1] and g[1].lower() == "k" else 1)
    return out

def _gbp(x, cur=None):
    cur = cur or DEFAULT_CURRENCY
    return f"{cur}{x:,.0f}" if abs(x - round(x)) < 0.005 or x >= 100 else f"{cur}{x:,.2f}"

def _price(user):
    from . import advice_math as AM, member_context
    b = member_context.profile(user, settings_fallback=False) if member_context.FOR_CLIENT.get() else member_context.profile(user)
    txt = " ".join(str(b.get(k) or "") for k in ("price", "offer"))
    price = re.search(r"\d[\d,]*(?:\.\d+)?", str(b.get("price") or ""))
    p = float(price[0].replace(",", "")) if price else None
    if not member_context.FOR_CLIENT.get():
        try: p = AM.figures(user["username"], "")["price"] or p
        except Exception: pass
    split = split_price(txt)
    if split: return split
    return p, bool(re.search(r"/\s*mo\b|\bmonth|\bmonthly\b|\bretainer\b|\bper month\b|\ba month\b", txt, re.I))

def _business_currency(user=None):
    try:
        from . import member_context
        if cid := member_context.FOR_CLIENT.get():
            b = member_context._client(user, cid)["facts"]
        else:
            b = member_context.profile(user)
        return currency_of(" ".join(str(b.get(k) or "") for k in ("currency", "price", "offer")), None)
    except Exception: return None

MO_RX = re.compile(r"^\s*(?:/\s*mo|a month|per month|monthly|/\s*month|pm\b)", re.I)
def split_price(txt):
    """'£2,500 one-off plus £99 a month' -> (2500, False, 99): the one-off pays back, the monthly is extra."""
    amts = [(float(a.replace(",", "")), txt[m_end:m_end + 20]) for a, m_end in
            ((m.group(1), m.end()) for m in re.finditer(r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)", txt or ""))]
    mo = [a for a, after in amts if MO_RX.search(after)]
    one = [a for a, after in amts if not MO_RX.search(after)]
    if mo and one: return one[0], False, mo[0]
    return None

def validate(f, price=None, recurring=None, costs=None):
    """Labelled errors for compute()'s inputs. [] when the maths can be done."""
    f = f or {}; errs = []
    e = amount_error("cpl", f.get("cpl"), "cost per lead")
    if e: errs.append(e)
    for k, lab in (("book", "booking rate"), ("show", "show-up rate"), ("close", "close rate")):
        v = f.get(k)
        e = rate_error(k, None if v is None else (float(v) * 100 if _isnum(v) else v), lab)
        if e: errs.append(e)
    if price is not None:
        e = amount_error("price", price, "price", allow_zero=False)
        if e: errs.append(e)
    if recurring is not None:
        e = amount_error("recurring", recurring, "monthly part of the price", allow_zero=True)
        if e: errs.append(e)
    for k, v in (costs or {}).items():
        if k.endswith("_pct"):
            if not _isnum(v) or v < 0 or v >= 1: errs.append({"field": k, "value": v, "problem": f"{k.replace('_pct', '')} must be between 0% and 100% (exclusive)"})
        else:
            e = amount_error(k, v, k.replace("_", " "), allow_zero=True)
            if e: errs.append(e)
    return errs

def _isnum(v):
    try: return not (math.isnan(float(v)) or math.isinf(float(v)))
    except (TypeError, ValueError): return False

def compute(f, price=None, monthly=False, recurring=None, costs=None, currency=None):
    """cost per booked call / call held / client, then the verdict. 'ok' is the ACQUISITION-level test the chat path has always
    used (ad cost against price, labelled profit_view='acquisition_only'); when costs are given, 'full_cost' carries the full view
    and its own 'ok', and text() gates any profitable/scale wording on it. Invalid inputs -> status 'invalid' + labelled errors."""
    cur = currency or DEFAULT_CURRENCY
    errs = validate(f, price, recurring, costs)
    if errs:
        return {**(f or {}), "status": "invalid", "errors": errs, "per_booked": None, "per_show": None, "cac": None, "price": price, "monthly": monthly,
                "recurring": recurring, "currency": cur, "period": "month" if monthly else "one_off", "profit_view": UNKNOWN, "full_cost": UNKNOWN, "ok": None}
    booked = f["cpl"] / f["book"]; show = booked / f["show"]; cac = show / f["close"]
    r = {**f, "status": "ok", "errors": [], "per_booked": booked, "per_show": show, "cac": cac, "price": price, "monthly": monthly, "recurring": recurring,
         "currency": cur, "period": "month" if monthly else "one_off", "profit_view": "acquisition_only", "full_cost": UNKNOWN,
         "view_label": "acquisition-only view: ad cost against price; delivery cost, fees, refunds and fixed costs not included, so not business profit"}
    if price:
        r["payback_months"] = cac / price if monthly else None
        r["ok"] = (cac <= price) if not monthly else (cac / price <= 3)
        # fix6: '£297 for the course plus £49 a month': a shortfall on the one-off is paid back by the monthly part
        if not monthly and recurring and cac > price:
            r["rec_months"] = (cac - price) / recurring
            r["ok"] = r["rec_months"] <= 3
        if costs:
            r["full_cost"] = full_cost(cac, price, monthly, recurring, costs); r["profit_view"] = "full_cost"
            r["view_label"] = "full-cost view: price minus refunds, fees and delivery cost, then acquisition cost" + (", then fixed costs" if costs.get("fixed_month") is not None else "")
    return r

def full_cost(cac, price, monthly, recurring, costs):
    """Per-client contribution after refunds, fees, delivery and acquisition; owner remainder only when fixed costs and volume are given.
    Computed exactly in Decimal (money.py); the JSON output carries the exact values as numbers (presentation only, never re-summed)."""
    from . import money as MN
    D = MN.D; f = lambda x: x if x == UNKNOWN else float(x)
    refund = D(costs.get("refund_pct") or 0); fee = D(costs.get("fee_pct") or 0); cogs = D(costs.get("cogs") or 0)
    cac, price = D(cac), D(price); recurring = D(recurring) if recurring else None
    kept = price * (1 - refund) * (1 - fee)            # cash that stays after refunds and fees
    net_price = kept - cogs                            # what a sale leaves before acquisition
    res = full_cost_exact(cac, net_price, monthly, recurring, fee, costs)
    out = {"refund_pct": float(refund), "fee_pct": float(fee), "cogs": float(cogs), "kept_after_refunds_fees": float(kept), "net_price_after_delivery": float(net_price),
           "exact": {"kept_after_refunds_fees": str(kept), "net_price_after_delivery": str(net_price), "rounding": MN.ROUNDING_NOTE},
           "inputs_given": sorted(k for k in costs if costs.get(k) is not None), "owner_remainder": UNKNOWN, "net_profit": UNKNOWN}
    out.update({k: (f(v) if not isinstance(v, (bool, str)) else v) for k, v in res.items()})
    fixed = costs.get("fixed_month"); n = costs.get("clients_month")
    if fixed is not None and n is not None:
        per = res.get("margin_per_client", res.get("margin_per_client_month"))
        out["owner_remainder"] = float(per * D(n) - D(fixed))
        out["owner_remainder_label"] = "owner remainder a month = per-client margin x clients minus fixed costs, before owner pay and tax: NOT net profit"
    elif fixed is not None: out["owner_remainder_label"] = "owner remainder unknown: give clients a month to apply fixed costs"
    return out

def full_cost_exact(cac, net_price, monthly, recurring, fee, costs):
    """Decimal core of full_cost (payback / margin / months to cover)."""
    from . import money as MN
    out = {}
    if monthly:
        out["net_per_month"] = net_price
        out["payback_months"] = MN.div(cac, net_price) if net_price > 0 else UNKNOWN
        out["ok"] = bool(net_price > 0 and out["payback_months"] <= 3)
        out["margin_per_client_month"] = net_price
    else:
        margin = net_price - cac
        out["margin_per_client"] = margin
        if recurring and margin < 0:
            rec_net = recurring * (1 - fee)
            out["rec_months_to_cover"] = MN.div(-margin, rec_net) if rec_net > 0 else UNKNOWN
            out["ok"] = bool(rec_net > 0 and out["rec_months_to_cover"] <= 3)
        else: out["ok"] = bool(margin > 0)
    return out


def text(r):
    cur = r.get("currency"); m = lambda x: _gbp(x, cur)
    if r.get("status") == "invalid":
        return ("I can't work this out yet: " + "; ".join(e["problem"] for e in r["errors"]) + ". Give me the corrected number and I'll redo it; nothing is assumed in its place.")
    L = [f"**Your cost per client is {m(r['cac'])}.**", "",
         f"- Cost per lead: {m(r['cpl'])}",
         f"- {r['book']*100:g}% book → cost per booked call: {m(r['cpl'])} ÷ {r['book']:g} = {m(r['per_booked'])}",
         f"- {r['show']*100:g}% show → cost per call held: {m(r['per_booked'])} ÷ {r['show']:g} = {m(r['per_show'])}",
         f"- {r['close']*100:g}% close → cost per client: {m(r['per_show'])} ÷ {r['close']:g} = **{m(r['cac'])}**", ""]
    p = r.get("price"); fc = r.get("full_cost") if r.get("profit_view") == "full_cost" else None
    SCALE = ("You can scale", "Don't scale yet", "That works if", "That's too slow")
    if p and r["monthly"]:
        if r["payback_months"] <= 1:
            L.append(f"At {m(p)} a month, the first month's payment covers the acquisition cost, so each client is profitable from month one on acquisition cost alone.")
            L.append("You can scale: raise spend about 20% a week while cost per client holds, and watch who cancels early.")
        else:
          L.append(f"At {m(p)} a month, a new client pays back their acquisition cost in about {r['payback_months']:.1f} months.")
          L.append(f"That works if clients stay well past {r['payback_months']:.0f} month{'s' if round(r['payback_months']) != 1 else ''}: scale spend in steps of about 20% a week while cost per client holds, and watch who cancels early." if r["ok"] else
                 "That's too slow to pour money in: fix show-up and close first (they're the cheapest levers), then scale in 20% steps.")
    elif p:
        _rec = f", plus {m(r['recurring'])} a month after that" if r.get("recurring") else ""
        if r.get("rec_months") is not None:
            mm = r["rec_months"]; short = r["cac"] - p
            L.append(f"At {m(p)} up front you're {m(short)} short of that per client, and the {m(r['recurring'])} a month covers the gap "
                     + ("in the first month." if mm <= 1 else f"in about {mm:.1f} months."))
            L.append("You can scale: raise spend about 20% a week while cost per client holds, and track how many buyers take and keep the monthly part (that's what makes it profitable)."
                     if r["ok"] else "That's too slow to pour money in: fix show-up and close first (they're the cheapest levers), then scale in 20% steps.")
        else:
          L.append(f"At {m(p)} up front you make about {m(p - r['cac'])} per client after ad cost{_rec}." if r["ok"] and _rec else
                 f"At {m(p)} a sale you make about {m(p - r['cac'])} per client after ad cost." if r["ok"] else f"At {m(p)} a sale you lose about {m(r['cac'] - p)} per client on ad cost alone.")
          L.append("You can scale: raise spend about 20% a week while cost per client holds." if r["ok"] else "Don't scale yet: lift show-up or close first, then re-run this.")
    else:
        L.append("Tell me your price and I'll tell you whether that cost per client lets you scale.")
    if p and fc is None:
        L.append("Acquisition-only view: this sets ad cost against price only. Delivery cost (COGS), payment fees, refunds and fixed expenses are not in it, "
                 "so it is not business profit. Give me those and I'll add the full-cost view before you commit more spend.")
    elif p and fc:
        L[:] = [x for x in L if not x.startswith(SCALE)]   # the acquisition-level scale lines give way to the full-cost verdict
        L.append(f"Full-cost view: {m(p)}" + (f" minus {fc['refund_pct']*100:g}% refunds" if fc["refund_pct"] else "") + (f" minus {fc['fee_pct']*100:g}% fees" if fc["fee_pct"] else "")
                 + (f" minus {m(fc['cogs'])} to deliver" if fc["cogs"] else "") + f" leaves {m(fc['net_price_after_delivery'])} per client" + (" a month" if r["monthly"] else "") + ".")
        if r["monthly"]:
            pb = fc["payback_months"]
            L.append(f"Against {m(r['cac'])} to acquire, that pays back in about {pb:.1f} months on the full-cost view." if pb != UNKNOWN else
                     f"After delivery cost nothing is left each month to pay back the {m(r['cac'])} acquisition cost.")
        else:
            mg = fc["margin_per_client"]
            L.append(f"After {m(r['cac'])} to acquire, that is {'a margin of ' + m(mg) if mg >= 0 else 'a loss of ' + m(-mg)} per client on the full-cost view"
                     + (f"; the {m(r['recurring'])} a month covers it in about {fc['rec_months_to_cover']:.1f} months." if fc.get("rec_months_to_cover") not in (None, UNKNOWN) else "."))
        if fc["owner_remainder"] != UNKNOWN:
            L.append(f"Owner remainder: about {m(fc['owner_remainder'])} a month after fixed costs, before your own pay and tax (not net profit).")
        L.append("Full-cost view says: profitable per client, so you can scale: raise spend about 20% a week while cost per client holds." if fc["ok"] else
                 "Full-cost view says: don't scale yet. Fix the leak (show-up, close, refunds or delivery cost) first, then re-run this.")
    lever = min(("show", r["show"]), ("close", r["close"]), ("book", r["book"]), key=lambda x: x[1] / {"show": .7, "close": .3, "book": .4}[x[0]])[0]
    L.append({"show": "Biggest lever: show-up. Reminder texts and a short pre-call video usually move it most.",
              "close": "Biggest lever: close rate. Tighten the call script and qualify harder before the call.",
              "book": "Biggest lever: booking rate. Make the booking step the only call to action."}[lever])
    L.append("\nThese are your numbers, worked exactly; nothing was changed or spent.")
    return "\n".join(L)

def summary(r):
    cur = r.get("currency"); m = lambda x: _gbp(x, cur)
    if r.get("status") == "invalid": return "Cost per client unknown (inputs were not usable: " + "; ".join(e["problem"] for e in r["errors"]) + ")."
    return (f"Cost per client {m(r['cac'])} (CPL {m(r['cpl'])}, {r['book']*100:g}% book, {r['show']*100:g}% show, {r['close']*100:g}% close; "
            f"{m(r['per_booked'])} per booked call, {m(r['per_show'])} per call held; {'full-cost' if r.get('profit_view') == 'full_cost' else 'acquisition-only'} view).")

def t_funnel_math(turn, sid, c, user):
    from . import advice_math as AM
    f = parse(turn.user_text)
    if not f:
        rec = AM._recall(user["username"], "funnel_math")
        if rec:
            turn.step(sid, label="From what we worked out", status="done")
            turn.say(f"From what we worked out together: {rec['text']} Give me new numbers any time and I'll redo it."); return {"tool": "funnel_math", "final": True}
        errs = parse_errors(turn.user_text) if ASK.search(turn.user_text or "") else []
        bad = [e["problem"] for e in errs if "missing" not in e["problem"]]
        turn.say(("Some of those numbers can't be right: " + "; ".join(bad) + ". " if bad else "")
                 + "Give me your cost per lead and the % that book, show up and close, and I'll work out your exact cost per client."); return {"tool": "funnel_math", "final": True}
    _pp = _price(user)
    cur = currency_of(turn.user_text, None) or _business_currency(user) or DEFAULT_CURRENCY
    r = compute(f, *_pp, costs=parse_costs(turn.user_text) or None, currency=cur)
    if r.get("status") == "invalid":
        turn.step(sid, label="Numbers need a check", status="done"); turn.say(text(r)); return {"tool": "funnel_math", "final": True, "cac": None}
    turn.step(sid, label=f"Cost per client: {_gbp(r['cac'], cur)}", status="done")
    AM._save(user["username"], "funnel_math", summary(r), "fm", getattr(turn, "tid", None))
    turn.say(text(r))
    return {"tool": "funnel_math", "final": True, "cac": round(r["cac"], 2), "profit_view": r["profit_view"], "currency": cur}

def route(t, user):
    if len(t or "") > 600: return None
    if parse(t): return {"action": "tools", "say": "", "calls": [{"tool": "funnel_math"}]}, "fast"
    if RECALL.search(t or ""):
        from . import advice_math as AM
        if AM._recall(user["username"], "funnel_math"): return {"action": "tools", "say": "", "calls": [{"tool": "funnel_math"}]}, "fast"
    return None
