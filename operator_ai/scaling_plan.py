"""90-day scaling plan (31 Oct): a short in-chat questionnaire, the revenue maths, the ONE constraint, ranked levers, a 12-week KPI sequence,
the mistake to avoid, grounded in the method's lessons, editable, and tracked week by week. Deterministic maths (no AI needed, no spend);
every target is a planning target the owner can edit, never a promise of results.

Package 06 contracts: labelled validation errors (never NaN/inf/negative targets), integer-ceiling counts, explicit currency and
period carried through, conservative/base/ambitious scenarios labelled as projections, and a cash view that keeps collected cash
apart from contracted value, existing installments from new sales, retained MRR/churn from new revenue, and the owner's remainder
from net profit. Anything not given stays "unknown": no benchmark is ever dropped in to fill a hole."""
import json, math, re, threading, time
from . import agent_memory
from decimal import localcontext
from . import advice_math as _AM
from . import money as _mn
from .advice_math import check_source_arithmetic, pct_change, UNKNOWN, PROJECTION_LABEL   # noqa: F401  re-exported: the financial model's shared contracts (tests read scaling_plan.check_source_arithmetic)

_L = threading.Lock()
FIELDS = [  # key, label, unit, required
    ("revenue", "Revenue last month", "£", True), ("price", "Main offer price", "£", True), ("goal", "Monthly revenue goal (in 90 days)", "£", True),
    ("calls", "Sales calls booked per month", "", False), ("show", "Show-up rate", "%", False), ("close", "Close rate on calls", "%", False),
    ("hours", "Hours a week you can give it", "", False)]
TARGET = {"show": 70.0, "close": 25.0}          # planning targets (editable), labelled as such in the UI
EXTRA = [  # optional money-truth fields (key, label, unit): parsed when said, carried through, left "unknown" otherwise
    ("collected", "Cash collected last month", "£"), ("contracted", "Contract value signed last month", "£"),
    ("installments", "Cash due this month from existing payment plans", "£"), ("mrr", "Retained monthly recurring revenue", "£"),
    ("churn", "Monthly churn", "%"), ("costs", "Fixed monthly costs", "£"), ("owner_pay", "Owner pay a month", "£"), ("tax", "Tax set aside", "%")]
_CUR = r"[£$€]?\s?"
EXTRA_PAT = {"collected": r"(?:cash )?collected\D{0,16}?" + _CUR + r"([\d.,]+\s*k?)",
             "contracted": r"(?:contracted|contract value|signed(?: up)?(?: for)?)\D{0,16}?" + _CUR + r"([\d.,]+\s*k?)",
             "installments": r"(?:instal?lments?|payment plans?)\D{0,24}?" + _CUR + r"([\d.,]+\s*k?)",
             "mrr": r"(?:\bmrr\b|recurring(?: revenue)?|retainers?)\D{0,16}?" + _CUR + r"([\d.,]+\s*k?)",
             "churn": r"churn\D{0,12}?([\d.]+)\s*%", "costs": r"(?:fixed costs?|overheads?|expenses)\D{0,16}?" + _CUR + r"([\d.,]+\s*k?)",
             "owner_pay": r"(?:owner(?:'s)? (?:pay|draw|salary)|pay myself)\D{0,16}?" + _CUR + r"([\d.,]+\s*k?)", "tax": r"tax\D{0,12}?([\d.]+)\s*%"}
PAT = {"revenue": r"(?:revenue|made|making|doing|turnover|currently(?: at)?)\D{0,24}?£?\$?([\d.,]+\s*k?)",
       "price": r"(?:price|charge|offer (?:is|at|costs?)|sells? (?:for|at)|(?<!fixed )(?<!running )costs?)\D{0,16}?£?\$?([\d.,]+\s*k?)",
       "goal": r"(?:goal|target|want to (?:hit|reach|get to|make)|get to|hit|scale to)\D{0,20}?£?\$?([\d.,]+\s*k?)",
       "calls": r"([\d.,]+)\s*(?:sales )?calls?(?: booked)?(?: a| per)? ?(?:month|mo)?", "show": r"show(?:[- ]?up)?(?: rate)?\D{0,10}?([\d.]+)\s*%",
       "close": r"clos(?:e|ing)(?: rate)?\D{0,10}?([\d.]+)\s*%", "hours": r"([\d.]+)\s*(?:hours|hrs)(?: a| per)? ?week"}
PAT2 = {"show": r"([\d.]+)\s*%\s*(?:of (?:them |calls )?)?show", "close": r"([\d.]+)\s*%\s*(?:close|closing|closed)"}

def _num(s):
    s = str(s).lower().replace(",", "").strip(); k = s.endswith("k")
    try: v = float(s.rstrip("k").strip())
    except ValueError: return None
    return v * 1000 if k else v

def parse(text, prof=None):
    t = text or ""; out = {}
    for k, rx in PAT.items():
        m = (re.search(PAT2[k], t, re.I) if k in PAT2 else None) or re.search(rx, t, re.I)
        if m:
            v = _num(m.group(1))
            if v is not None and v > 0: out[k] = v
    if "price" not in out:
        unit = re.search(r"[£$€]\s*([\d.,]+\s*k?)(?:\s*/\s*mo(?:nth)?)?\s+(?:b2[bc]\s+)?(?:coaching|retainer|offer|package|plan|service|tier)\b", t, re.I)
        unit = unit or re.search(r"(?<!currently )\bat\s+[£$€]\s*([\d.,]+\s*k?)", t, re.I)
        if unit and _num(unit[1]): out["price"] = _num(unit[1])
    if "price" not in out and prof and prof.get("price"):
        v = _num(re.sub(r"[^\d.,k]", "", str(prof["price"]).lower()))
        if v: out["price"] = v
    # round on 53d72055, C-3: "we do 40 assessments a month at \u00a375" is the same statement for a clinic as "12 clients a month at \u00a32k"
    # is for an agency. The unit a business sells in (assessments, sessions, patients, jobs ...) counts as its sales.
    m = re.search(r"\b(\d{1,4})\s*(?:new\s+|paying\s+|initial\s+)?(?:clients?|sales|customers?|students?|deals|patients?|assessments?|appointments?|sessions?|consultations?|"
                  r"treatments?|bookings?|jobs?|orders?|projects?|installs?|lessons?|classes|memberships?|members?|sign-?ups?)\s*(?:a|per|each|every)\s*month", t, re.I)
    if m and int(m.group(1)) > 0:
        out["sales"] = float(m.group(1))
        pm = re.match(r"\s*(?:at|for|paying|@)\s*£?\$?([\d.,]+\s*k?)", t[m.end():], re.I)
        if pm and _num(pm.group(1)): out["price"] = _num(pm.group(1))   # "12 clients a month": revenue = clients x price, once the price is known
        if out.get("price") and "revenue" not in out: out["revenue"] = out["sales"] * out["price"]
        if out.get("revenue") and "goal" not in out: out["goal"] = out["revenue"] * 2; out["goal_assumed"] = True   # labelled as an assumption on the card
    for k, rx in EXTRA_PAT.items():   # money-truth fields: only when said; never defaulted
        m = re.search(rx, t, re.I)
        if m:
            v = _num(m.group(1))
            if v is not None and v >= 0: out[k] = v
    cur = _AM.currency_of(t, None) or (_AM.currency_of(str((prof or {}).get("currency") or (prof or {}).get("price") or ""), None) if prof else None)
    if cur: out["currency"] = cur   # explicit only when the member or their profile says it; compute() falls back to the default and says so
    return out

def validate(n):
    """Labelled errors at the API boundary. [] when the numbers can be planned with. Never raises, never returns NaN/inf."""
    n = n or {}; errs = []
    for k, lab, allow0 in (("revenue", "revenue last month", True), ("price", "offer price", False), ("goal", "revenue goal", False)):
        if n.get(k) is None or n.get(k) == "": errs.append({"field": k, "value": n.get(k), "problem": f"{lab} is missing"}); continue
        e = _AM.amount_error(k, n[k], lab, allow_zero=allow0)
        if e: errs.append(e)
    for k, lab in (("show", "show-up rate"), ("close", "close rate")):
        if n.get(k) not in (None, ""):
            e = _AM.rate_error(k, n[k], lab)
            if e: errs.append(e)
    if n.get("calls") not in (None, ""):
        e = _AM.amount_error("calls", n["calls"], "booked calls a month", allow_zero=True)
        if e: errs.append(e)
    if n.get("hours") not in (None, ""):
        e = _AM.amount_error("hours", n["hours"], "hours a week", allow_zero=True)
        if e: errs.append(e)
    # the optional cash-view fields (EXTRA) never block the plan: a bad one becomes 'unknown' with a warning (see cash_problems)
    if not errs:
        rev, price = _f(n["revenue"]), _f(n["price"]); sales = rev / price
        calls, show = _f(n.get("calls")), _f(n.get("show"))
        if calls is not None and show is not None and calls * show / 100 + 1e-9 < sales:
            errs.append({"field": "calls", "value": calls, "problem": f"impossible funnel: {rev:,.0f} / {price:,.0f} = {sales:.1f} sales, but {calls:g} calls x {show:g}% show-up is only {calls * show / 100:.1f} calls held"})
        elif calls is not None and calls == 0 and sales > 0:
            errs.append({"field": "calls", "value": calls, "problem": "impossible funnel: sales were made but 0 calls booked; give the real number of calls (or leave it blank)"})
    return errs

def cash_problems(n):
    """Optional cash-view fields that cannot be used as given: {field: problem}. The plan still runs; those fields read 'unknown'."""
    n = n or {}; out = {}
    for k, lab, unit in EXTRA:
        if n.get(k) in (None, ""): continue
        e = _AM.rate_error(k, n[k], lab) if unit == "%" else _AM.amount_error(k, n[k], lab, allow_zero=True)
        if e and not (unit == "%" and _f(n[k]) == 0): out[k] = e["problem"]   # 0% churn / 0% tax are real numbers
    if "collected" not in out and "contracted" not in out and n.get("collected") not in (None, "") and n.get("contracted") not in (None, "") \
            and _f(n["collected"]) > _f(n["contracted"]) * 1.000001:
        out["collected"] = out["contracted"] = "cash collected cannot exceed the contract value it was collected against: both left unknown until checked"
    return out

def warnings(n):
    """Unusual-but-possible inputs, said plainly; they never block the plan."""
    n = n or {}; w = [{"field": k, "problem": v} for k, v in cash_problems(n).items()]
    show, close = _f(n.get("show")), _f(n.get("close"))
    if show is not None and close is not None and close > show:
        w.append({"field": "close", "problem": f"close rate ({close:g}%) is higher than show-up ({show:g}%): check that close is measured on calls held, not on calls booked"})
    if _f(n.get("goal")) is not None and _f(n.get("revenue")) is not None and _f(n["goal"]) < _f(n["revenue"]):
        w.append({"field": "goal", "problem": "the goal is below last month's revenue: the plan protects what you have rather than growing it"})
    return w

def _f(v):
    try:
        x = float(v)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError): return None

def missing(nums):
    """Required fields that are absent, plus any field whose value cannot be planned with (0 price, 150% show-up, negative goal ...),
    so the questionnaire re-opens on those instead of compute() producing a plan from a bad number."""
    nums = nums or {}
    miss = [k for k, _l, _u, req in FIELDS if req and not nums.get(k)]
    for e in validate(nums):
        if e["field"] not in miss and e["field"] in {k for k, *_ in FIELDS}: miss.append(e["field"])
    return miss

def _invalid(n, errs, cur, period):
    return {"status": "invalid", "errors": errs, "warnings": warnings(n), "inputs": _inputs(n), "currency": cur, "period": period, "label": PROJECTION_LABEL,
            "sales_now": UNKNOWN, "sales_needed": UNKNOWN, "sales_needed_int": UNKNOWN, "gap": UNKNOWN, "calls_needed": UNKNOWN, "funnel": {},
            "levers": [], "constraint": None, "weeks": [], "scenarios": [], "cash_view": cash_view(n), "mistake": "", "assumed": [],
            "message": "I can't plan from these numbers yet: " + "; ".join(e["problem"] for e in errs) + ". Correct them and I'll redo the maths (nothing is assumed in their place)."}

def _inputs(n):
    """The member's numbers echoed back for the card and the next run; a non-finite value is echoed as text, never as NaN/inf."""
    n = n or {}
    clean = lambda v: str(v) if isinstance(v, float) and (math.isnan(v) or math.isinf(v)) else v
    return {k: clean(n.get(k)) for k in [k for k, *_ in FIELDS] + ["currency"] + [k for k, *_ in EXTRA]}

_D = _mn.D; _ZERO = _D(0); _EPS = _D("1e-9"); _HUNDRED = _D(100)
def _r0(x): return int(_mn.qd(x, 0))                      # whole figures for display, half-even, once at the edge
def _r(x, places=1): return float(_mn.qd(x, places))      # JSON presentation only: never summed again

def compute(n, currency=None, period="month"):
    """The plan's exact-Decimal maths, with room for the largest figure validate() lets through."""
    with localcontext() as ctx:
        ctx.prec = 60
        return _compute(n, currency, period)

def _compute(n, currency=None, period="month"):
    """The plan. Valid inputs -> the same maths as before plus the labelled contracts; invalid inputs -> status 'invalid' with
    labelled errors and every figure 'unknown' (never NaN, inf or a negative target). Currency: argument, then the member's
    number set, then the default (said in 'currency_source'). Period is explicit and is the month throughout."""
    n = n or {}
    cur = currency or n.get("currency") or _AM.DEFAULT_CURRENCY
    errs = validate(n)
    if errs: return _invalid(n, errs, cur, period)
    rev, price, goal = _D(n["revenue"]), _D(n["price"]), _D(n["goal"])
    sales = max(rev / price, _ZERO)
    calls = _D(n.get("calls") or 0) or None
    show = _D(n.get("show") or 0) or None; close = _D(n.get("close") or 0) or None
    if calls and show and not close: close = min(_HUNDRED, 100 * sales / max(calls * show / 100, _EPS))
    if calls and close and not show: show = min(_HUNDRED, 100 * sales / max(calls * close / 100, _EPS))
    calls = calls or (sales / ((show or _D(60)) / 100 * (close or _D(20)) / 100) if sales else _ZERO)
    show, close = show or _D(60), close or _D(20)
    t_close, t_show = _D(TARGET["close"]), _D(TARGET["show"])
    def r(calls_=calls, show_=show, close_=close, price_=price):   # scaled to the real revenue, so the uplift is in their own numbers
        return rev * (calls_ * show_ * close_ * price_) / max(calls * show * close * price, _EPS) if rev else calls_ * show_ / 100 * close_ / 100 * price_
    base = r()
    need_sales = goal / price
    levers = [
        {"key": "close", "label": "Close rate on calls", "from": _r(close), "to": max(_r(close), TARGET["close"]), "unit": "%",
         "uplift": r(close_=max(close, t_close)) - base, "query": "sales call close rate objection handling closing"},
        {"key": "show", "label": "Show-up rate", "from": _r(show), "to": max(_r(show), TARGET["show"]), "unit": "%",
         "uplift": r(show_=max(show, t_show)) - base, "query": "show up rate booked calls reminders confirmation"},
        {"key": "calls", "label": "Booked calls a month", "from": _r0(calls), "to": _AM.ceil_count(calls * _D("1.25")), "unit": "",
         "uplift": r(calls_=calls * _D("1.25")) - base, "query": "lead generation booked calls outreach content"},
        {"key": "price", "label": "Offer price", "from": _r0(price), "to": _r0(price * _D("1.2")), "unit": cur,
         "uplift": r(price_=price * _D("1.2")) - base if close >= t_close else _ZERO, "query": "pricing offer value premium raise price"},
    ]
    for l in levers:
        l["uplift"] = _r0(max(l["uplift"], _ZERO)); l["uplift_label"] = f"projected monthly uplift ({cur}/month) if the lever reaches its planning target; not achieved revenue"
        if l["unit"] == "%":
            ch = pct_change(l["from"], l["to"]); l["change"] = ch["text"]; l["change_points"] = ch["points"]; l["change_relative_pct"] = ch["relative_pct"]
        else:
            ch = pct_change(100.0, 100.0 * l["to"] / l["from"]) if l["from"] else {"relative_pct": UNKNOWN}
            l["change"] = f"from {l['from']:g} to {l['to']:g}" + (f" ({ch['relative_pct']:+.0f}% relative)" if ch["relative_pct"] not in (None, UNKNOWN) else "")
            l["change_points"] = None; l["change_relative_pct"] = ch["relative_pct"]
    levers.sort(key=lambda l: -l["uplift"])
    con = levers[0]
    tied = [l["key"] for l in levers if l["uplift"] == con["uplift"] > 0]
    if close < t_close:
        next(l for l in levers if l["key"] == "price")["reason"] = f"Hold until close rate reaches {float(t_close):g}%"
    projections = scenarios(r, rev, levers, price, cur)
    week12 = projections[-1]["revenue_projected"]
    calls_needed_raw = need_sales / (max(show, t_show if con["key"] == "show" else show) / 100 * max(close, t_close if con["key"] == "close" else close) / 100)
    return {"status": "ok", "errors": [], "warnings": warnings(n), "inputs": _inputs(n), "currency": cur, "period": period,
            "currency_source": "argument" if currency else "member" if (n or {}).get("currency") else "default", "label": PROJECTION_LABEL,
            "sales_now": _r(sales), "sales_needed": _r(need_sales), "sales_needed_int": _AM.ceil_count(need_sales), "gap": _r0(goal - rev),
            "gap_label": f"monthly revenue gap ({cur}/month) between the goal and last month's revenue; revenue, not cash collected",
            "funnel": {"calls": _r0(calls), "show": _r(show), "close": _r(close), "price": _r0(price)},
            "calls_needed_today": _AM.ceil_count(need_sales * 10000 / (show * close)),
            "calls_needed_target": _AM.ceil_count(calls_needed_raw),
            "week12_revenue": week12, "shortfall": max(0, _r0(goal) - week12),
            "calls_needed": _AM.ceil_count(calls_needed_raw), "calls_needed_exact": _r(calls_needed_raw, 2), "levers": levers, "constraint": con, "tied_constraints": tied if len(tied) > 1 else [],
            "weeks": weeks(con, levers, calls, show, close, price), "scenarios": projections, "cash_view": cash_view(n, cur),
            "mistake": MISTAKE[con["key"]], "assumed": [k for k in ("calls", "show", "close") if not n.get(k)] + (["goal (2x today, change it)"] if n.get("goal_assumed") else [])}

def scenarios(r, rev, levers, price, cur):
    """Three labelled PROJECTIONS of monthly revenue from stated assumptions. Conservative = today's rates held; base = the one
    constraint reaches its planning target; ambitious = the top two levers reach theirs. None of them is achieved revenue."""
    def args(ls):
        kw = {}
        for l in ls:
            if l["key"] == "price": kw["price_"] = _D(l["to"])
            elif l["key"] == "calls": kw["calls_"] = _D(l["to"])
            else: kw[l["key"] + "_"] = _D(l["to"])
        return kw
    rows = [("conservative", "Conservative projection", "today's rates and volume held", {}),
            ("base", "Base projection", f"{levers[0]['label'].lower()} reaches its planning target ({levers[0]['change']})", args(levers[:1])),
            ("ambitious", "Ambitious projection", f"{levers[0]['label'].lower()} and {levers[1]['label'].lower()} both reach their planning targets", args(levers[:2]))]
    out = []
    for key, label, assumption, kw in rows:
        v = r(**kw)
        out.append({"key": key, "label": label, "is_projection": True, "kind": "projection", "assumption": assumption, "currency": cur, "period": "month",
                    "revenue_projected": _r0(max(v, _ZERO)), "sales_projected": _r(max(v, _ZERO) / price) if price else UNKNOWN,
                    "note": f"{label}: a projection from the stated assumptions, not achieved revenue and not a promise."})
    return out

def cash_view(n, cur=None):
    """Keeps the money words apart. Every field is the member's own number or 'unknown'; nothing is filled from a benchmark."""
    n = n or {}; cur = cur or n.get("currency") or _AM.DEFAULT_CURRENCY
    bad = cash_problems(n)
    def g(k):   # an unusable figure reads 'unknown', never a guess
        v = _f(n.get(k)) if n.get(k) not in (None, "") and k not in bad else None
        return None if v is None else _D(v)
    rev, goal = g("revenue"), g("goal")
    collected, contracted, inst, mrr, churn, costs, owner, tax = (g(k) for k in ("collected", "contracted", "installments", "mrr", "churn", "costs", "owner_pay", "tax"))
    u = lambda v: UNKNOWN if v is None else _r(v, 2)
    out = {"currency": cur, "period": "month",
           "revenue_last_month": u(rev), "collected_cash": u(collected), "contracted_value": u(contracted),
           "contracted_not_yet_collected": u(contracted - collected) if collected is not None and contracted is not None else UNKNOWN,
           "existing_installments_cash": u(inst), "retained_mrr": u(mrr), "churn_pct": u(churn),
           "mrr_retained_after_churn": u(mrr * (1 - churn / 100)) if mrr is not None and churn is not None else UNKNOWN,
           "new_revenue_needed": UNKNOWN, "owner_remainder": UNKNOWN, "net_profit": UNKNOWN, "notes": [f"{k}: {v}" for k, v in bad.items()]}
    if goal is not None:
        if inst is not None or mrr is not None:
            retained = (inst or _ZERO) + ((mrr * (1 - churn / 100)) if mrr is not None and churn is not None else (mrr or _ZERO))
            out["new_revenue_needed"] = u(max(goal - retained, _ZERO))
            out["notes"].append(f"New sales must cover the goal minus what existing installments and retained recurring revenue already bring in ({_AM.money(retained, cur)}/month).")
        else:
            out["notes"].append("new_revenue_needed is unknown until you give existing installments and/or retained recurring revenue; the goal is not assumed to be all new sales.")
    if collected is None: out["notes"].append("collected_cash unknown: revenue here is what was sold, not what reached the bank.")
    if rev is not None and costs is not None:
        out["owner_remainder"] = u(rev - costs); out["notes"].append("owner_remainder = revenue minus fixed costs, before owner pay and tax: it is NOT net profit.")
        if owner is not None and tax is not None:
            out["net_profit"] = u((rev - costs - owner) * (1 - tax / 100)); out["notes"].append("net_profit = revenue minus fixed costs minus owner pay, after the tax set aside.")
        else: out["notes"].append("net_profit unknown: give owner pay and the tax set aside to work it out.")
    elif rev is not None: out["notes"].append("owner_remainder and net_profit unknown: give fixed monthly costs (and owner pay, tax) to work them out.")
    return out

MISTAKE = {"close": "Buying more traffic before the calls convert. More leads into a leaky call just burns them; fix the call first.",
           "show": "Booking more calls while half of them don't turn up. Fix confirmation and pre-call content before you add volume.",
           "calls": "Rebuilding the offer or the funnel when the real gap is simply not enough conversations. Volume first, then tweak.",
           "price": "Discounting to close more. Hold the price, sharpen the value, and test a higher price on new calls only."}
PHASE = {"close": ["Record and review every call", "Tighten the discovery questions", "Script the top 3 objections", "Roleplay the close"],
         "show": ["Confirmation message + reminder sequence", "Pre-call video or case-study page", "Same-day booking only", "Call the no-shows back"],
         "calls": ["Daily outreach block", "One lead magnet live", "Content to booked-call path", "Referral ask on every win"],
         "price": ["Package the offer properly", "Add the premium tier", "Test the new price on new calls", "Hold the line on discounts"]}

def weeks(con, levers, calls, show, close, price):
    """Weeks 1-2 baseline, 3-8 the constraint ramps to target, 9-12 the next lever; every number is editable."""
    second = levers[1] if len(levers) > 1 else con
    out = []
    for w in range(1, 13):
        lev = con if w <= 8 else second
        lo, hi = _D(lev["from"]), _D(lev["to"])
        frac = _ZERO if w <= 2 else min(_D(1), _D(w - 2) / 6) if w <= 8 else min(_D(1), _D(w - 8) / 4)
        tgt = lo + (hi - lo) * frac
        ph = PHASE[lev["key"]][min(3, (w - 1) // 2 if w <= 8 else (w - 9))]
        out.append({"week": w, "focus": "Baseline: measure honestly" if w <= 2 else ph, "kpi": lev["label"], "unit": lev["unit"],
                    "target": _r(tgt) if lev["unit"] == "%" else _AM.ceil_count(tgt), "actual": None, "note": "",
                    "label": "planning target (editable), not a promise"})
    return out

# ---------------- storage (per user, per workspace: tenant-safe) ----------------
def _p(user): return agent_memory.scope_dir("scaling_plans") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60] + ".json")
def get(user):
    try: return json.loads(_p(user).read_text())
    except Exception: return None
def save(user, plan):
    with _L:
        plan["updated"] = time.time(); _p(user).write_text(json.dumps(plan, default=str)); return plan
def create(user, nums, sources=None):
    return save(user, {**compute(nums), "sources": sources or [], "created": time.time(), "started": time.strftime("%Y-%m-%d")})
def edit_week(user, week, target=None, actual=None, note=None):
    p = get(user)
    if not p: raise LookupError("No plan yet")
    w = next((x for x in p["weeks"] if x["week"] == int(week)), None)
    if not w: raise ValueError("Week must be 1-12")
    if target is not None: w["target"] = float(target)
    if actual is not None: w["actual"] = None if actual == "" else float(actual)
    if note is not None: w["note"] = str(note)[:300]
    return save(user, p)
def current_week(p):
    try: d0 = time.mktime(time.strptime(p["started"], "%Y-%m-%d"))
    except Exception: return 1
    return max(1, min(12, int((time.time() - d0) // (7 * 86400)) + 1))
