"""fix4: grounded, repeatable numbers for money questions ("how much should I spend on Facebook ads?", "which metric every Monday?").
Before fix4 the model invented the figures each time, so the same member got £30/day in one chat and £150/day in the next.
Now the figures are WORKED OUT here, with zero AI, from the member's own numbers (saved business info + what they told us: price, goal,
ad budget, margin, close/show rate), the method's order (work back from the goal, judge on cost per booking, cut losers fast, scale slowly),
and labelled assumptions they can change. The model is told to use these exact figures and show the reasoning; the recommendation is
saved in the member's memory (kind 'recommendation', with a fingerprint of the figures) and reused unless their figures change.
Nothing here is sent anywhere; no real ad account is touched.

Package 06 (financial model contracts shared by scaling_plan and funnel_math): explicit currency/period, points vs relative %,
integer-ceiling counts, labelled validation errors instead of NaN/inf, projections that are never called achieved revenue, and
`check_source_arithmetic` so a worked example from the teaching material is corrected openly when its own sum is wrong
(720 / 50% = 1,440, not 1,040; 7k / 12 = 583.33, not 500; 150,000 of costs at a 25% net margin needs 200,000 of revenue)."""
import ast, hashlib, json, math, operator, re, time
from . import money as _mn

CURRENCIES = ("£", "$", "€")
DEFAULT_CURRENCY = "£"
PROJECTION_LABEL = "projection (planning figure worked from your inputs; not achieved revenue, not a promise)"
UNKNOWN = "unknown"

CODE_SYMBOL = {"GBP": "£", "USD": "$", "EUR": "€"}   # the profile stores a currency code

def currency_of(text, default=None):
    """The first currency symbol in the text, else the given default (profile), else None. Never guesses a different currency."""
    for ch in str(text or ""):
        if ch in CURRENCIES: return ch
    return default

def money(x, cur=None):
    """Money with an explicit currency symbol; never mixes currencies (the caller passes the one it carries)."""
    cur = cur or DEFAULT_CURRENCY
    if x is None or x == UNKNOWN: return UNKNOWN
    try: d = _mn.D(x)
    except _mn.MoneyError: return UNKNOWN
    whole = _mn.qd(d, 0)
    return f"{cur}{whole:,.0f}" if abs(d - whole) < _mn.D("0.005") or abs(d) >= 100 else f"{cur}{_mn.qd(d, 2):,.2f}"

def ceil_count(x):
    """Downstream counts (calls, bookings, clients needed) are whole units you cannot do a fraction of: integer ceiling, not round()."""
    if x is None or isinstance(x, str): return UNKNOWN
    x = float(x)
    if math.isnan(x) or math.isinf(x): return UNKNOWN
    return int(math.ceil(x - 1e-9)) if x > 0 else 0

def pct_change(frm, to):
    """10% -> 15% is +5 percentage POINTS and +50% RELATIVE: both are said, never confused."""
    try: a, b = _mn.D(frm), _mn.D(to)
    except _mn.MoneyError: return {"points": UNKNOWN, "relative_pct": UNKNOWN, "text": UNKNOWN}
    pts = b - a
    rel = (pts / a * 100) if a else None
    txt = f"from {float(a):g}% to {float(b):g}% ({float(pts):+g} percentage points" + (f", {_mn.qd(rel, 0):+.0f}% relative)" if rel is not None else ", relative change undefined from 0%)")
    return {"points": float(_mn.qd(pts, 4)), "relative_pct": None if rel is None else float(_mn.qd(rel, 2)), "text": txt}

def rate_error(key, v, label=None):
    """Labelled validation for a percentage given as 0-100. None when fine; a dict {field, value, problem} when not."""
    label = label or key
    if v is None or v == "": return {"field": key, "value": v, "problem": f"{label} is missing"}
    try: x = float(v)
    except (TypeError, ValueError): return {"field": key, "value": v, "problem": f"{label} is not a number"}
    if math.isnan(x) or math.isinf(x): return {"field": key, "value": str(v), "problem": f"{label} is not a finite number"}   # echoed as text, never as NaN/inf
    if x < 0: return {"field": key, "value": v, "problem": f"{label} cannot be negative"}
    if x == 0: return {"field": key, "value": v, "problem": f"{label} of 0% means nothing converts: the maths cannot divide by it"}
    if x > 100: return {"field": key, "value": v, "problem": f"{label} cannot be more than 100%"}
    return None

def amount_error(key, v, label=None, allow_zero=False):
    label = label or key
    if v is None or v == "": return {"field": key, "value": v, "problem": f"{label} is missing"}
    try: x = float(v)
    except (TypeError, ValueError): return {"field": key, "value": v, "problem": f"{label} is not a number"}
    if math.isnan(x) or math.isinf(x): return {"field": key, "value": str(v), "problem": f"{label} is not a finite number"}
    if x < 0: return {"field": key, "value": v, "problem": f"{label} cannot be negative"}
    if x == 0 and not allow_zero: return {"field": key, "value": v, "problem": f"{label} of 0 makes the maths meaningless (division by zero)"}
    return None

# ---- check_source_arithmetic: a tiny, whitelisted evaluator (digits, + - * / ( ) . % k), never eval() ----
_ARITH_OK = re.compile(r"^[\d\s.+\-*/()%kK,]+$")
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

def _arith(expr):
    s = str(expr).strip().replace(",", "")
    if not s or not _ARITH_OK.match(s): raise ValueError("only numbers, + - * / ( ) % and k are allowed")
    s = re.sub(r"(\d+(?:\.\d+)?)\s*[kK]\b", r"(\1*1000)", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", s)
    s = re.sub(r"\)\s*%", r")/100", s)
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Div) and b == 0: raise ZeroDivisionError("division by zero")
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)): return -ev(n.operand) if isinstance(n.op, ast.USub) else ev(n.operand)
        raise ValueError("unsupported expression")
    return ev(ast.parse(s, mode="eval"))

def check_source_arithmetic(expr_pairs, tolerance=0.005):
    """Check worked examples before they are repeated. Input: iterable of (expression, claimed_value[, label]) or dicts
    {expr, claimed[, label]}. Output: one row per pair with the correct value, whether the claim holds, and the open correction
    to say instead of copying the source's slip. Unsafe or unparseable expressions come back as 'unknown', never raise."""
    out = []
    for item in expr_pairs or []:
        if isinstance(item, dict): expr, claimed, label = item.get("expr"), item.get("claimed"), item.get("label", "")
        else:
            expr, claimed = item[0], item[1]; label = item[2] if len(item) > 2 else ""
        row = {"expr": expr, "claimed": claimed, "label": label, "correct": UNKNOWN, "ok": None, "note": ""}
        try: correct = _arith(expr)
        except Exception as e:
            row["note"] = f"could not check: {e}"; out.append(row); continue
        row["correct"] = round(correct, 2)
        try: c = float(str(claimed).replace(",", "").rstrip("kK")) * (1000 if str(claimed).strip().lower().endswith("k") else 1)
        except (TypeError, ValueError):
            row["note"] = "claimed value is not a number"; out.append(row); continue
        row["ok"] = abs(correct - c) <= tolerance * max(1.0, abs(correct))
        row["note"] = (f"{expr} = {correct:,.2f}".rstrip("0").rstrip(".") + " as stated." if row["ok"] else
                       f"Correction: {expr} = {correct:,.2f}".rstrip("0").rstrip(".") + f", not {c:,.2f}".rstrip("0").rstrip(".") + " as the source example says; the method stands, the sum is fixed.")
        out.append(row)
    return out

def validate_figures(f):
    """Labelled errors for the member's figures at the API boundary (price, margin, close, show, ltv, budget). [] when fine."""
    f = f or {}; errs = []
    for k, lab in (("price", "price"), ("ltv", "lifetime value"), ("budget_month", "monthly ad budget")):
        if f.get(k) is not None:
            e = amount_error(k, f[k], lab, allow_zero=(k == "budget_month"))
            if e: errs.append(e)
    for k in ("margin", "close", "show"):
        if f.get(k) is not None:
            try: e = rate_error(k, float(f[k]) * 100, k + " rate")   # figures() stores rates as fractions (0.25 = 25%)
            except (TypeError, ValueError): e = {"field": k, "value": f[k], "problem": f"{k} rate is not a number"}
            if e: errs.append(e)
    if f.get("units") is not None and (not isinstance(f["units"], (int, float)) or f["units"] <= 0 or math.isinf(f["units"])):
        errs.append({"field": "units", "value": f.get("units"), "problem": "goal must be a positive whole number"})
    if f.get("horizon") is not None and (not isinstance(f["horizon"], (int, float)) or f["horizon"] <= 0):
        errs.append({"field": "horizon", "value": f.get("horizon"), "problem": "timeframe must be a positive number of days"})
    return errs

AD_Q = re.compile(r"\b(?:how much|what|which|should|budget|spend|daily|per day|a day)\b[^?\n]{0,60}\b(?:ads?|advert\w*|facebook|meta|instagram|google|tiktok|youtube|campaign|boost\w*|paid)\b|"
                  r"\b(?:ads?|facebook|meta|instagram|google|tiktok|campaign)\b[^?\n]{0,40}\b(?:budget|spend|cost per|how much)\b|\bad (?:budget|spend)\b", re.I)
SPEND = re.compile(r"\b(?:budget|spend|how much|£|per day|a day|daily|money)\b", re.I)
METRIC_Q = re.compile(r"\b(?:which|what|one|main|key|single)\b[^?\n]{0,40}\b(?:metric|number|kpi|stat|figure|measure)s?\b|\b(?:track|measure|check|watch|review|look at)\b[^?\n]{0,40}\b(?:every|each)\s+(?:monday|week|morning|day|friday)\b|"
                      r"\bhow (?:do|should) i (?:know|tell) (?:if|whether) (?:it'?s|this is|i'?m) working\b", re.I)

# fix4 hunt: "my ad spent £40 and got 1 booking, kill it?" and "what's a good cost per lead?" get a verdict worked from the same ceiling
AD_RESULT = re.compile(r"\b(?:spent|spend|spending|cost me|burned|blown)\b[^?\n]{0,30}£\s?\d[^?\n]{0,60}\b(\d+|no|zero|one|two|three)\s+(?:new\s+)?(bookings?|booked|consults?|calls?|leads?|enquir\w+|sales?|clients?|patients?)\b|"
                       r"£\s?\d[\d,.]*\s+(?:on|in)\s+(?:ads?|facebook|meta)\b[^?\n]{0,60}\b(\d+|no|zero|one|two|three)\s+(bookings?|booked|consults?|calls?|leads?|sales?)\b", re.I)
CPL_Q = re.compile(r"\b(?:good|target|normal|decent|ok|okay|acceptable|max(?:imum)?|right)\s+(?:cost per (?:lead|booking|call|consult\w*|acquisition|sale)|cpl|cpa)\b|"
                   r"\bhow much (?:should|can) (?:i|we) (?:pay|afford) (?:for|per) (?:a |each )?(?:lead|booking|call|consult\w*|patient|client)\b|\b(?:should i|do i) (?:kill|cut|turn off|pause|stop) (?:this|my|the) ad\b", re.I)
_WORDN = {"no": 0, "zero": 0, "one": 1, "two": 2, "three": 3}

def topic(q):
    q = q or ""
    if len(q) > 600: return None
    if AD_RESULT.search(q) or CPL_Q.search(q): return "ad_check"
    if AD_Q.search(q) and SPEND.search(q): return "ad_budget"
    if METRIC_Q.search(q): return "weekly_metric"
    return None

UNITS = r"(clients|patients|consults|consultations|calls|sales|customers|members|students|bookings|appointments|leads|sign[- ]?ups|enrolments|deals)"
def _num(s): return float(str(s).replace(",", ""))

def figures(user=None, question=""):
    """The member's own figures: saved profile first, then what they told us (newest wins), then this message (it wins over both)."""
    from . import settings, member_context, member_memory
    scoped = member_context.FOR_CLIENT.get() or member_memory.scenario(question)
    try: b = {} if scoped else settings.get("business", {}) or {}
    except Exception: b = {}
    told = []
    if user and not scoped:
        try:
            from . import member_memory as MM
            told = [(r.get("at") or 0, r["text"]) for r in reversed(MM.list_(user, list(MM.ABOUT), 200))]   # oldest first, so newer facts override
        except Exception: told = []
    # live fix A1: the Business profile screen is the member's source of truth. It was never read here (only the older Get started
    # answers), so a saved price/goal change didn't reach the coach. Chat facts older than the last profile save don't override it.
    prof, prof_at = {}, 0
    if user and member_context.FOR_CLIENT.get():
        prof = member_context.profile(user)
    elif user and not scoped:
        try:
            from . import workers
            gp = workers.get_profile(user if isinstance(user, str) else (user or {}).get("username"))
            prof, prof_at = gp["data"] or {}, float(gp.get("updated") or 0)
        except Exception: prof, prof_at = {}, 0
    f = {"price": None, "units": None, "unit": None, "horizon": 90, "budget_month": None, "margin": None, "close": None, "show": None, "ltv": None, "sources": {},
         "currency": None, "period": "month"}   # currency/period are explicit fields, carried through every figure; never mixed
    def price_from(t, src):
        m = re.search(r"£\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?", t or "", re.I)
        if m: f["price"] = _num(m.group(1)) * (1000 if m.group(2) else 1); f["sources"]["price"] = src
    def goal_from(t, src):
        t = t or ""
        m = re.search(r"(\d[\d,]*)\s+(?:new\s+|more\s+|extra\s+|paying\s+|booked\s+)?(?:[a-z\-]+\s+){0,2}?" + UNITS, t, re.I)
        if m:
            f["units"] = _num(m.group(1)); f["unit"] = re.sub(r"[- ]", "", m.group(2).lower()) if "sign" in m.group(2).lower() else m.group(2).lower(); f["sources"]["goal"] = src
        h = re.search(r"\b(\d{1,3})\s*days?\b", t) or re.search(r"\b(?:a|per|each|every)\s+(month|week)\b", t, re.I) or re.search(r"\b(\d{1,2})\s*(months?|weeks?)\b", t, re.I)
        if h:
            g = h.groups()
            if len(g) == 1 and g[0].isdigit(): f["horizon"] = int(g[0])
            elif len(g) == 1: f["horizon"] = 30 if g[0].lower() == "month" else 7
            else: f["horizon"] = int(g[0]) * (30 if g[1].lower().startswith("month") else 7)
    def told_from(t, src):
        t = t or ""
        m = re.search(r"\b(?:ad|ads|advertising|marketing|facebook|meta)?\s*(?:ad\s+)?budget\b[^£\d.?!]{0,25}£\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:a|per|/|each)?\s*(day|week|month)?", t, re.I) or \
            re.search(r"\b(?:spend|put|afford)\b[^£\d.?!]{0,20}£\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:a|per|/|each)\s*(day|week|month)\b[^.?!]{0,30}\b(?:ads?|advert|facebook|meta|marketing)", t, re.I)
        if m:
            v = _num(m.group(1)) * (1000 if m.group(2) else 1); per = (m.group(3) or "month").lower()
            f["budget_month"] = v * (30 if per == "day" else 4.33 if per == "week" else 1); f["sources"]["budget"] = src
        for k, rx in (("margin", r"\bmargins?\b[^%\d.?!]{0,25}(\d{1,2}(?:\.\d)?)\s*%"), ("close", r"\bclos(?:e|ing) rate\b[^%\d.?!]{0,25}(\d{1,3})\s*%"),
                      ("show", r"\bshow(?:[- ]up)? rate\b[^%\d.?!]{0,25}(\d{1,3})\s*%")):
            mm = re.search(rx, t, re.I)
            if mm and 0 < _num(mm.group(1)) <= 100: f[k] = _num(mm.group(1)) / 100; f["sources"][k] = src
        mm = re.search(r"\b(?:lifetime value|ltv|each (?:client|patient|customer) is worth|worth about)\b[^£.?!]{0,25}£\s?(\d[\d,]*)\s*(k)?", t, re.I)
        if mm: f["ltv"] = _num(mm.group(1)) * (1000 if mm.group(2) else 1); f["sources"]["ltv"] = src
        if re.search(r"\bmy (?:main |current )?price\b|\bi charge\b|\bwe charge\b", t, re.I): price_from(t, src)
        if re.search(r"\bgoal\b|\bwant to (?:hit|reach|get|book|sign|close)\b", t, re.I): goal_from(t, src)
    price_from(str(b.get("price") or ""), "profile"); goal_from(str(b.get("goal") or ""), "profile")
    def _at(x):
        try: return float(x)
        except (TypeError, ValueError): return 0.0
    for at, t in told:
        if _at(at) <= prof_at: told_from(t, "memory")
    pcur = CODE_SYMBOL.get(str(prof.get("currency") or "").upper().strip())
    pp = _num(re.sub(r"[^\d.]", "", str(prof.get("price") or ""))) if re.search(r"\d", str(prof.get("price") or "")) else None
    if pp: f["price"] = pp; f["sources"]["price"] = "profile"
    if str(prof.get("goal_90d") or "").strip(): goal_from(str(prof["goal_90d"]) + ("" if re.search(r"\bdays?\b|\bweeks?\b|\bmonths?\b", str(prof["goal_90d"]), re.I) else " in 90 days"), "profile")
    for at, t in told:
        if _at(at) > prof_at: told_from(t, "memory")
    told_from(question, "message")
    cur = pcur or currency_of(" ".join(str(b.get(k) or "") for k in ("price", "currency")), None)
    if cur: f["sources"]["currency"] = "profile"
    qcur = currency_of(question, None)
    if qcur: cur = qcur; f["sources"]["currency"] = "message"
    if not cur: cur = DEFAULT_CURRENCY; f["sources"]["currency"] = "default"
    f["currency"] = cur
    return f

def fingerprint(f):
    keep = {k: f.get(k) for k in ("price", "units", "unit", "horizon", "budget_month", "margin", "close", "show", "ltv", "currency")}
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:10]

def _gbp(x, cur=None):
    cur = cur or DEFAULT_CURRENCY; d = _mn.D(x)
    return f"{cur}{_mn.qd(d, 0):,.0f}" if d >= 10 else f"{cur}{_mn.qd(d, 2):,.2f}".rstrip("0").rstrip(".")

def ad_budget(f):
    """One specific starting daily budget, the ceiling cost per booking and the cut/scale rules, all from their figures."""
    price = f.get("price"); units = f.get("units") or None; hz = max(7, int(f.get("horizon") or 90))
    if not price: return None
    errs = validate_figures(f)
    if errs: return {"topic": "ad_budget", "status": "invalid", "errors": errs, "currency": f.get("currency") or DEFAULT_CURRENCY, "daily": None}
    cur = f.get("currency") or DEFAULT_CURRENCY; _m = lambda x: _gbp(x, cur)
    unit = f.get("unit") or "new clients"
    value = _mn.D(f.get("ltv") or price)
    if f.get("margin"):
        ceiling = value * _mn.D(f["margin"]) * _mn.D("0.5"); why_c = f"half of your {int(_mn.D(f['margin']) * 100)}% margin on {_m(value)}"
    else:
        ceiling = value * _mn.D("0.3"); why_c = f"about 30% of {'what a client is worth' if f.get('ltv') else 'your ' + _m(price) + ' price'}, so the first sale pays for its own ads (assumption: change it if your margin is different)"
    calls_unit = unit in ("calls", "consults", "consultations", "bookings", "appointments")
    if f.get("close") and not calls_unit:
        per_booking = ceiling * _mn.D(f["close"]); book_note = f"at your {int(_mn.D(f['close']) * 100)}% close rate that's {_m(per_booking)} per booked call"
    else:
        per_booking = ceiling; book_note = ""
    if not units: units = int(_mn.qd(_mn.div(hz * 3, 7), 0))   # no goal number saved: plan for 3 a week and say so
    ceiling = max(1, int(_mn.qd(ceiling, 0))); per_booking = max(1, int(_mn.qd(per_booking, 0)))   # whole pounds, so the shown maths adds up exactly
    total = _mn.D(units) * ceiling; need = max(5, _mn.ceil_int(_mn.div(total, hz))); daily = need; weekly_units = _mn.ceil_int(_mn.div(_mn.D(units) * 7, hz))
    capped = None
    if f.get("budget_month"):
        cap = max(1, _mn.floor_int(_mn.div(f["budget_month"], 30)))
        if daily > cap: capped = (need, cap); daily = cap
    return {"topic": "ad_budget", "daily": daily, "need": need, "weekly": daily * 7, "ceiling": round(ceiling), "per_booking": round(per_booking), "book_note": book_note,
            "units": int(units), "unit": unit, "horizon": hz, "weekly_units": weekly_units, "total": int(_mn.qd(total, 0)), "why_ceiling": why_c, "capped": capped,
            "goal_assumed": not f.get("units"), "test_days": 14, "kill_after": round(2 * per_booking),
            "currency": cur, "period": "day", "label": PROJECTION_LABEL, "status": "ok"}

def weekly_metric(f):
    units = f.get("units"); hz = max(7, int(f.get("horizon") or 90)); unit = f.get("unit") or "new clients"
    if not units: return None
    wk = math.ceil(units / (hz / 7))
    calls_unit = unit in ("calls", "consults", "consultations", "bookings", "appointments")
    lead_rate = 0.3   # assumption: about 3 in 10 real enquiries book (said as an assumption)
    if f.get("close") and not calls_unit:
        booked = math.ceil(wk / f["close"]); step = f"booked calls (you need about {booked} a week at your {int(f['close'] * 100)}% close rate)"
    else:
        booked = wk; step = None
    enquiries = math.ceil(booked / lead_rate)
    return {"topic": "weekly_metric", "metric": f"{unit} booked this week", "target": wk, "units": int(units), "unit": unit, "horizon": hz, "step": step,
            "enquiries": enquiries, "show": f.get("show"), "price": f.get("price"), "currency": f.get("currency") or DEFAULT_CURRENCY, "period": "week",
            "label": PROJECTION_LABEL, "status": "ok"}

def ad_check(f, q=""):
    """Verdict on a running ad (spend + results) or the target cost per lead/booking, from the same ceiling as the budget advice."""
    b = ad_budget(f)
    if not b: return None
    if b.get("status") == "invalid": return {**b, "topic": "ad_check", "verdict": None, "short": None}
    _m = lambda x: _gbp(x, b.get("currency"))
    lead_rate = 0.3   # assumption, said as one
    cpl = max(1, int(_mn.qd(_mn.D(b["per_booking"]) * _mn.D(str(lead_rate)), 0)))
    out = {**b, "topic": "ad_check", "cpl": cpl, "spent": None, "results": None, "kind": None, "verdict": None, "short": None}
    m = re.search(r"£\s?(\d[\d,]*(?:\.\d+)?)", q or "")
    r = AD_RESULT.search(q or "")
    if m and r:
        spent = _num(m.group(1)); g = [x for x in r.groups() if x]
        n = _WORDN.get(g[0].lower(), None) if not g[0].isdigit() else int(g[0]); kind = "lead" if re.match(r"(?i)lead|enquir", g[1]) else "booking"
        target = cpl if kind == "lead" else b["per_booking"]
        out.update(spent=spent, results=n, kind=kind, target=target)
        if not n:
            if spent >= 2 * target: v, sh = f"Cut it: it has spent {_m(spent)} (over twice your {_m(target)} target per {kind}) with no {kind}s.", "cut it"
            else: v, sh = f"Keep it running until it has spent {_m(2 * target)}; if there's still no {kind} by then, cut it.", f"keep it until {_m(2 * target)}"
        else:
            cpr = _mn.div(spent, n); out["cpr"] = float(_mn.qd(cpr, 2))
            if cpr <= target: v, sh = f"Keep it: {_m(cpr)} per {kind} is inside your {_m(target)} target. Give it about 20% more budget every 3 to 4 days while it holds.", "keep it and scale slowly"
            elif cpr <= 2 * target: v, sh = (f"Don't kill it yet, but don't scale it: {_m(cpr)} per {kind} is above your {_m(target)} target. {n} {kind}{'s' if n != 1 else ''} is too little to judge, "
                                               f"so run one new hook beside it and judge both once each has spent {_m(2 * target)} in total."), "keep it, don't scale it yet"
            else: v, sh = f"Cut it: {_m(cpr)} per {kind} is more than twice your {_m(target)} target.", "cut it"
        out.update(verdict=v, short=sh)
    return out

def plan(q, f):
    t = topic(q)
    if t == "ad_check": return ad_check(f, q)
    if t == "ad_budget": return ad_budget(f)
    if t == "weekly_metric": return weekly_metric(f)
    return None

def describe(p, f):
    """The worked maths as short lines (the prompt block, the saved recommendation and the fallback all use this)."""
    src = lambda k: {"profile": "your saved business info", "memory": "what you told me", "message": "your message"}.get((f.get("sources") or {}).get(k), "")
    if p.get("status") == "invalid":
        return ["I can't work this out yet: " + "; ".join(e["problem"] for e in p.get("errors") or []) + ". Give me the corrected figure and I'll redo it (no number is assumed in its place)."]
    _m = lambda x: _gbp(x, p.get("currency"))
    if p["topic"] == "ad_budget":
        L = [f"Recommendation: start at {_m(p['daily'])} a day ({_m(p['weekly'])} a week) for the first {p['test_days']} days."]
        L.append(f"Why: your goal is {p['units']} {p['unit']} in {p['horizon']} days" + (" (no goal saved, so I planned for 3 a week)" if p["goal_assumed"] else f" ({src('goal')})") +
                 f", about {p['weekly_units']} a week. Keep the ad cost per new {p['unit'].rstrip('s')} under {_m(p['ceiling'])}: {p['why_ceiling']}.")
        if p["book_note"]: L.append(f"Booked calls: {p['book_note']}.")
        L.append(f"Maths: {p['units']} x {_m(p['ceiling'])} = {_m(p['total'])} over {p['horizon']} days, about {_m(p['need'])} a day.")
        if p["capped"]: L.append(f"Your stated budget caps it: the goal needs about {_m(p['capped'][0])} a day, your budget allows {_m(p['capped'][1])}, so start at that and expect fewer bookings until it proves itself.")
        L.append(f"Rules: cut any ad that spends {_m(p['kill_after'])} without a booking; once cost per booking stays under {_m(p['per_booking'])} for a week, raise the budget about 20% every 3 to 4 days.")
        L.append("These are planning figures worked from your inputs (a projection), not achieved results or a promise of results.")
        return L
    if p["topic"] == "ad_check":
        L = []
        if p.get("verdict"): L.append(f"Verdict: {p['verdict']}")
        L.append(f"Your targets: under {_m(p['per_booking'])} ad cost per booked {p['unit'].rstrip('s')}, {p['why_ceiling']}. That's about {_m(p['cpl'])} per lead, "
                 f"assuming about 3 in 10 enquiries book (change it once you know your own rate).")
        L.append(f"Rules: cut an ad that spends {_m(p['kill_after'])} without a booking; scale a winner about 20% every 3 to 4 days. Your starting budget for the goal is {_m(p['daily'])} a day.")
        return L
    L = [f"Monday number: {p['metric']}, target {p['target']} a week ({p['units']} in {p['horizon']} days)."]
    if p["step"]: L.append(f"Step before it: {p['step']}.")
    L.append(f"If you're behind, check the step before: real enquiries (aim for about {p['enquiries']} a week, assuming about 3 in 10 book; change it once you know your own rate)" +
             (f", then show rate (yours is {int(p['show'] * 100)}%)." if p.get("show") else ", then how many booked actually turned up."))
    return L

def _recall(user, t):
    try:
        from . import member_memory as MM, db
        MM.ensure()
        r = db.q("SELECT * FROM member_memory WHERE username=? AND kind='recommendation' AND key=? ORDER BY id DESC LIMIT 1", (user, "rec:" + t), one=True)
        return r
    except Exception:
        return None

def _save(user, t, text, fp, tid=None):
    try:
        from . import member_memory as MM, db
        MM.ensure(); now = time.time(); prev = _recall(user, t)
        if prev:
            db.x("UPDATE member_memory SET text=?, source=?, thread_id=COALESCE(?, thread_id), updated=? WHERE id=? AND username=?", (text, "rec:" + fp, tid, now, prev["id"], user))
        else:
            MM._insert(user, "recommendation", text, "rec:" + fp, tid, key="rec:" + t)
    except Exception:
        import traceback; traceback.print_exc()

def block(user, q, tid=None):
    """(prompt_block, plan) for a money/metric question; ('', None) otherwise. Saves (or reuses) the recommendation in member memory."""
    t = topic(q)
    if not t or not user: return "", None
    f = figures(user, q); p = plan(q, f)
    if not p: return "", None
    if p.get("status") == "invalid":
        return "ADVICE MATHS: the member's figures are not usable yet: " + "; ".join(e["problem"] for e in p["errors"]) + ". Ask for the corrected figure; do not assume one.", p
    p["figs"] = f
    from . import member_memory, member_context
    personal = not (member_context.FOR_CLIENT.get() or member_memory.scenario(q))
    fp = fingerprint(f); lines = describe(p, f); prev = _recall(user, t) if personal else None; note = ""
    if prev and prev["source"] == "edited":   # the member edited it themselves: their version stands
        note = f"\nTHE MEMBER SET THIS THEMSELVES (keep it exactly): {prev['text']}"
        p["pinned"] = prev["text"]
    elif prev and prev["source"] == "rec:" + fp:
        note = "\nYou gave this same recommendation before and their figures haven't changed: give the same figures again (say it's the same call as before)."
    elif prev:
        note = f"\nTHEIR FIGURES CHANGED since your last recommendation ({prev['text'][:220]}). Give the new figures and say in one line what changed."
    if personal and not p.get("pinned") and t != "ad_check": _save(user, t, f"{'Ad budget' if t == 'ad_budget' else 'Weekly metric'} ({time.strftime('%d %b %Y')}): " + " ".join(lines[:2]), fp, tid)
    head = ("ADVICE MATHS (worked out from THIS member's own figures and the method: work back from the goal, judge on cost per booking, cut losers fast, scale slowly). "
            "Use THESE exact figures as your one recommendation, never different ones; show the reasoning in 2 to 4 short lines with the maths; say which figures are "
            + ("assumptions they can change and that you'll redo it if they give you their real numbers (budget, margin, close rate). " if t == "ad_budget" else
   "the verdict first in plain words, then the targets; say the 3-in-10 enquiry rate is an assumption. " if t == "ad_check" else
   "assumptions (the enquiry-to-booking rate) in one natural sentence, and what to do on Monday if they are behind. ")
            + ("For ads: target by location and age, never by health, medical, money or other sensitive conditions, and never write copy that says you know the reader has one. " if t in ("ad_budget", "ad_check") else "") +
            "\n" + "\n".join("- " + x for x in lines) + note)
    return head, p

def key_figure(p):
    if not p: return None
    if p.get("status") == "invalid": return None
    return _gbp(p["daily"], p.get("currency")) if p["topic"] == "ad_budget" else str(p["target"])

def ensure(ans, p, f=None):
    f = f or (p or {}).get("figs")
    """The answer must carry the worked figure. If the model drifted (a different daily number), the worked maths is put first."""
    if not p or p.get("pinned") or p.get("status") == "invalid": return ans
    a = ans or ""; _m = lambda x: _gbp(x, p.get("currency"))
    if p["topic"] == "ad_budget":
        daily_nums = {int(_num(m)) for m in re.findall(r"£\s?(\d[\d,]*)(?:\.\d+)?\s*(?:a|per|/)\s*day", a, re.I)}
        if daily_nums and daily_nums != {int(p["daily"])}:
            return "\n".join(f"**{x}**" if i == 0 else x for i, x in enumerate(describe(p, f or {}))) + "\n\nYour move today: set the daily budget to " + _m(p["daily"]) + " and write down the cut and scale rules before you launch."
        if not daily_nums:
            return f"**My call: {_m(p['daily'])} a day to start.**\n\n" + a
        return a
    if p["topic"] == "ad_check":
        key = _m(p["target"] if p.get("verdict") else p["per_booking"])
        if p.get("verdict") and (re.search(r"(?i)\byour ad is working\b|\bthat'?s solid\b", a) or key not in a):
            return f"**My call: {p['short']}.** {p['verdict']}\n\n" + "\n".join(describe(p, f or {})[1:]) + "\n\n" + _move(a)
        if not p.get("verdict") and key not in a:
            return f"**Your target: under {key} per booked {p['unit'].rstrip('s')}, about {_m(p['cpl'])} per lead.**\n\n" + a
        return a
    if not re.search(rf"\b{p['target']}\b", a):
        return f"**Your Monday number: {p['metric']}, target {p['target']} a week.**\n\n" + a
    return a

def _move(a):
    m = re.search(r"(?im)^\s*\**your move today:?\**.*$", a or "")
    return m.group(0).strip() if m else "Your move today: write your target cost per booking on a sticky note and check the ad against it every morning."

def numbers_block(user):
    """fix4 hunt: every member coaching answer gets their real figures (goal, timeframe, per-week pace, known rates, saved recommendations),
    so general answers stop inventing '40 in a month' or '25% show rate'."""
    if not user: return ""
    from .client_memory import active_facts
    scoped = active_facts(user)
    if scoped is not None:
        return "\n".join(scoped.values())
    try: f = figures(user, "")
    except Exception: return ""
    L = []
    if f.get("price"): L.append(f"Price: {_gbp(f['price'], f.get('currency'))}.")
    if f.get("units"):
        stated = (f.get("sources") or {}).get("horizon")
        L.append(f"Goal: {int(f['units'])} {f.get('unit') or 'new clients'} in {f['horizon']} days" + ("" if stated else " (no deadline given: assume 90 days and say it's an assumption)")
                 + f", about {math.ceil(f['units'] / (max(7, f['horizon']) / 7))} a week. Never restate the goal over a different timeframe. "
                 "This is their only goal, from their Business profile: never state a different goal, income target or monthly revenue figure as theirs, even if a memory note below says otherwise, unless they said it in this chat.")
    known = [f"{k} {int(f[k] * 100)}%" for k in ("close", "show", "margin") if f.get(k)] + ([f"ad budget {_gbp(f['budget_month'], f.get('currency'))}/month"] if f.get("budget_month") else [])
    L.append("Known rates: " + (", ".join(known) if known else "none given") + ". Don't invent show, close or conversion rates. If you need one you don't have, ask for it in one short question, or write 'for example, if your close rate were 25% (replace it with your real one)'. Never state a rate as theirs.")
    try:
        from . import member_memory as MM
        recs = [r["text"] for r in MM.list_(user, ["recommendation"], 5)]
    except Exception: recs = []
    if recs: L.append("Recommendations you already gave them (stay consistent with these figures): " + " | ".join(x[:240] for x in recs))
    if not f.get("price") and not f.get("units") and not recs: return ""
    return "MEMBER NUMBERS (their real figures; use them exactly, never different ones):\n" + "\n".join("- " + x for x in L)
