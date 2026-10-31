"""90-day scaling plan (31 Oct): a short in-chat questionnaire, the revenue maths, the ONE constraint, ranked levers, a 12-week KPI sequence,
the mistake to avoid, grounded in the method's lessons, editable, and tracked week by week. Deterministic maths (no AI needed, no spend);
every target is a planning target the owner can edit, never a promise of results."""
import json, re, threading, time
from . import agent_memory

_L = threading.Lock()
FIELDS = [  # key, label, unit, required
    ("revenue", "Revenue last month", "£", True), ("price", "Main offer price", "£", True), ("goal", "Monthly revenue goal (in 90 days)", "£", True),
    ("calls", "Sales calls booked per month", "", False), ("show", "Show-up rate", "%", False), ("close", "Close rate on calls", "%", False),
    ("hours", "Hours a week you can give it", "", False)]
TARGET = {"show": 70.0, "close": 25.0}          # planning targets (editable), labelled as such in the UI
PAT = {"revenue": r"(?:revenue|made|making|doing|turnover|currently(?: at)?)\D{0,24}?£?\$?([\d.,]+\s*k?)",
       "price": r"(?:price|charge|offer (?:is|at|costs?)|sells? (?:for|at)|costs?)\D{0,16}?£?\$?([\d.,]+\s*k?)",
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
    if "price" not in out and prof and prof.get("price"):
        v = _num(re.sub(r"[^\d.,k]", "", str(prof["price"]).lower()))
        if v: out["price"] = v
    m = re.search(r"\b(\d{1,4})\s*(?:new\s+|paying\s+)?(?:clients?|sales|customers?|students?|deals)\s*(?:a|per|each|every)\s*month", t, re.I)
    if m and int(m.group(1)) > 0:
        out["sales"] = float(m.group(1))
        pm = re.match(r"\s*(?:at|for|paying|@)\s*£?\$?([\d.,]+\s*k?)", t[m.end():], re.I)
        if pm and _num(pm.group(1)): out["price"] = _num(pm.group(1))   # "12 clients a month": revenue = clients x price, once the price is known
        if out.get("price") and "revenue" not in out: out["revenue"] = out["sales"] * out["price"]
        if out.get("revenue") and "goal" not in out: out["goal"] = out["revenue"] * 2; out["goal_assumed"] = True   # labelled as an assumption on the card
    return out

def missing(nums): return [k for k, _l, _u, req in FIELDS if req and not nums.get(k)]

def compute(n):
    rev, price, goal = float(n["revenue"]), float(n["price"]), float(n["goal"])
    sales = max(rev / price, 0.0)
    calls = float(n.get("calls") or 0) or None
    show = float(n.get("show") or 0) or None; close = float(n.get("close") or 0) or None
    if calls and show and not close: close = min(100.0, 100 * sales / max(calls * show / 100, 1e-9))
    if calls and close and not show: show = min(100.0, 100 * sales / max(calls * close / 100, 1e-9))
    calls = calls or (sales / ((show or 60) / 100 * (close or 20) / 100) if sales else 0)
    show, close = show or 60.0, close or 20.0
    base = calls * show / 100 * close / 100 * price
    def r(calls_=calls, show_=show, close_=close, price_=price):   # scaled to the real revenue, so the uplift is in their own numbers
        return rev * (calls_ * show_ * close_ * price_) / max(calls * show * close * price, 1e-9) if rev else calls_ * show_ / 100 * close_ / 100 * price_
    base = r()
    need_sales = goal / price
    levers = [
        {"key": "close", "label": "Close rate on calls", "from": round(close, 1), "to": max(round(close, 1), TARGET["close"]), "unit": "%",
         "uplift": r(close_=max(close, TARGET["close"])) - base, "query": "sales call close rate objection handling closing"},
        {"key": "show", "label": "Show-up rate", "from": round(show, 1), "to": max(round(show, 1), TARGET["show"]), "unit": "%",
         "uplift": r(show_=max(show, TARGET["show"])) - base, "query": "show up rate booked calls reminders confirmation"},
        {"key": "calls", "label": "Booked calls a month", "from": round(calls), "to": round(calls * 1.25), "unit": "",
         "uplift": r(calls_=calls * 1.25) - base, "query": "lead generation booked calls outreach content"},
        {"key": "price", "label": "Offer price", "from": round(price), "to": round(price * 1.2), "unit": "£",
         "uplift": r(price_=price * 1.2) - base if close >= TARGET["close"] else 0.0, "query": "pricing offer value premium raise price"},
    ]
    for l in levers: l["uplift"] = round(max(l["uplift"], 0.0))
    levers.sort(key=lambda l: -l["uplift"])
    con = levers[0]
    calls_needed = need_sales / (max(show, TARGET["show"] if con["key"] == "show" else show) / 100 * max(close, TARGET["close"] if con["key"] == "close" else close) / 100)
    return {"inputs": {k: n.get(k) for k, *_ in FIELDS}, "sales_now": round(sales, 1), "sales_needed": round(need_sales, 1), "gap": round(goal - rev),
            "funnel": {"calls": round(calls), "show": round(show, 1), "close": round(close, 1), "price": round(price)},
            "calls_needed": round(calls_needed), "levers": levers, "constraint": con, "weeks": weeks(con, levers, calls, show, close, price),
            "mistake": MISTAKE[con["key"]], "assumed": [k for k in ("calls", "show", "close") if not n.get(k)] + (["goal (2x today, change it)"] if n.get("goal_assumed") else [])}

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
        lo, hi = float(lev["from"]), float(lev["to"])
        frac = 0.0 if w <= 2 else min(1.0, (w - 2) / 6) if w <= 8 else min(1.0, (w - 8) / 4)
        tgt = lo + (hi - lo) * frac
        ph = PHASE[lev["key"]][min(3, (w - 1) // 2 if w <= 8 else (w - 9))]
        out.append({"week": w, "focus": "Baseline: measure honestly" if w <= 2 else ph, "kpi": lev["label"], "unit": lev["unit"],
                    "target": round(tgt, 1) if lev["unit"] == "%" else round(tgt), "actual": None, "note": ""})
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
