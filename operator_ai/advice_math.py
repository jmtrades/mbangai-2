"""fix4: grounded, repeatable numbers for money questions ("how much should I spend on Facebook ads?", "which metric every Monday?").
Before fix4 the model invented the figures each time, so the same member got £30/day in one chat and £150/day in the next.
Now the figures are WORKED OUT here, with zero AI, from the member's own numbers (saved business info + what they told us: price, goal,
ad budget, margin, close/show rate), the method's order (work back from the goal, judge on cost per booking, cut losers fast, scale slowly),
and labelled assumptions they can change. The model is told to use these exact figures and show the reasoning; the recommendation is
saved in the member's memory (kind 'recommendation', with a fingerprint of the figures) and reused unless their figures change.
Nothing here is sent anywhere; no real ad account is touched."""
import hashlib, json, math, re, time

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
    from . import settings
    try: b = settings.get("business", {}) or {}
    except Exception: b = {}
    told = []
    if user:
        try:
            from . import member_memory as MM
            told = [r["text"] for r in reversed(MM.list_(user, list(MM.ABOUT), 200))]   # oldest first, so newer facts override
        except Exception: told = []
    f = {"price": None, "units": None, "unit": None, "horizon": 90, "budget_month": None, "margin": None, "close": None, "show": None, "ltv": None, "sources": {}}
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
    for t in told: told_from(t, "memory")
    told_from(question, "message")
    return f

def fingerprint(f):
    keep = {k: f.get(k) for k in ("price", "units", "unit", "horizon", "budget_month", "margin", "close", "show", "ltv")}
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:10]

def _gbp(x): return f"£{x:,.0f}" if x >= 10 else f"£{x:,.2f}".rstrip("0").rstrip(".")

def ad_budget(f):
    """One specific starting daily budget, the ceiling cost per booking and the cut/scale rules, all from their figures."""
    price = f.get("price"); units = f.get("units") or None; hz = max(7, int(f.get("horizon") or 90))
    if not price: return None
    unit = f.get("unit") or "new clients"
    value = f.get("ltv") or price
    if f.get("margin"):
        ceiling = value * f["margin"] * 0.5; why_c = f"half of your {int(f['margin'] * 100)}% margin on {_gbp(value)}"
    else:
        ceiling = value * 0.3; why_c = f"about 30% of {'what a client is worth' if f.get('ltv') else 'your ' + _gbp(price) + ' price'}, so the first sale pays for its own ads (assumption: change it if your margin is different)"
    calls_unit = unit in ("calls", "consults", "consultations", "bookings", "appointments")
    if f.get("close") and not calls_unit:
        per_booking = ceiling * f["close"]; book_note = f"at your {int(f['close'] * 100)}% close rate that's {_gbp(per_booking)} per booked call"
    else:
        per_booking = ceiling; book_note = ""
    if not units: units = round(hz / 7 * 3)   # no goal number saved: plan for 3 a week and say so
    ceiling = max(1, round(ceiling)); per_booking = max(1, round(per_booking))   # whole pounds, so the shown maths adds up exactly
    total = units * ceiling; need = max(5, math.ceil(total / hz)); daily = need; weekly_units = math.ceil(units / (hz / 7))
    capped = None
    if f.get("budget_month"):
        cap = max(1, math.floor(f["budget_month"] / 30))
        if daily > cap: capped = (need, cap); daily = cap
    return {"topic": "ad_budget", "daily": daily, "need": need, "weekly": daily * 7, "ceiling": round(ceiling), "per_booking": round(per_booking), "book_note": book_note,
            "units": int(units), "unit": unit, "horizon": hz, "weekly_units": weekly_units, "total": round(total), "why_ceiling": why_c, "capped": capped,
            "goal_assumed": not f.get("units"), "test_days": 14, "kill_after": round(2 * per_booking)}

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
            "enquiries": enquiries, "show": f.get("show"), "price": f.get("price")}

def ad_check(f, q=""):
    """Verdict on a running ad (spend + results) or the target cost per lead/booking, from the same ceiling as the budget advice."""
    b = ad_budget(f)
    if not b: return None
    lead_rate = 0.3   # assumption, said as one
    cpl = max(1, round(b["per_booking"] * lead_rate))
    out = {**b, "topic": "ad_check", "cpl": cpl, "spent": None, "results": None, "kind": None, "verdict": None, "short": None}
    m = re.search(r"£\s?(\d[\d,]*(?:\.\d+)?)", q or "")
    r = AD_RESULT.search(q or "")
    if m and r:
        spent = _num(m.group(1)); g = [x for x in r.groups() if x]
        n = _WORDN.get(g[0].lower(), None) if not g[0].isdigit() else int(g[0]); kind = "lead" if re.match(r"(?i)lead|enquir", g[1]) else "booking"
        target = cpl if kind == "lead" else b["per_booking"]
        out.update(spent=spent, results=n, kind=kind, target=target)
        if not n:
            if spent >= 2 * target: v, sh = f"Cut it: it has spent {_gbp(spent)} (over twice your {_gbp(target)} target per {kind}) with no {kind}s.", "cut it"
            else: v, sh = f"Keep it running until it has spent {_gbp(2 * target)}; if there's still no {kind} by then, cut it.", f"keep it until {_gbp(2 * target)}"
        else:
            cpr = spent / n; out["cpr"] = cpr
            if cpr <= target: v, sh = f"Keep it: {_gbp(cpr)} per {kind} is inside your {_gbp(target)} target. Give it about 20% more budget every 3 to 4 days while it holds.", "keep it and scale slowly"
            elif cpr <= 2 * target: v, sh = (f"Don't kill it yet, but don't scale it: {_gbp(cpr)} per {kind} is above your {_gbp(target)} target. {n} {kind}{'s' if n != 1 else ''} is too little to judge, "
                                               f"so run one new hook beside it and judge both once each has spent {_gbp(2 * target)} in total."), "keep it, don't scale it yet"
            else: v, sh = f"Cut it: {_gbp(cpr)} per {kind} is more than twice your {_gbp(target)} target.", "cut it"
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
    if p["topic"] == "ad_budget":
        L = [f"Recommendation: start at {_gbp(p['daily'])} a day ({_gbp(p['weekly'])} a week) for the first {p['test_days']} days."]
        L.append(f"Why: your goal is {p['units']} {p['unit']} in {p['horizon']} days" + (" (no goal saved, so I planned for 3 a week)" if p["goal_assumed"] else f" ({src('goal')})") +
                 f", about {p['weekly_units']} a week. Keep the ad cost per new {p['unit'].rstrip('s')} under {_gbp(p['ceiling'])}: {p['why_ceiling']}.")
        if p["book_note"]: L.append(f"Booked calls: {p['book_note']}.")
        L.append(f"Maths: {p['units']} x {_gbp(p['ceiling'])} = {_gbp(p['total'])} over {p['horizon']} days, about {_gbp(p['need'])} a day.")
        if p["capped"]: L.append(f"Your stated budget caps it: the goal needs about {_gbp(p['capped'][0])} a day, your budget allows {_gbp(p['capped'][1])}, so start at that and expect fewer bookings until it proves itself.")
        L.append(f"Rules: cut any ad that spends {_gbp(p['kill_after'])} without a booking; once cost per booking stays under {_gbp(p['per_booking'])} for a week, raise the budget about 20% every 3 to 4 days.")
        return L
    if p["topic"] == "ad_check":
        L = []
        if p.get("verdict"): L.append(f"Verdict: {p['verdict']}")
        L.append(f"Your targets: under {_gbp(p['per_booking'])} ad cost per booked {p['unit'].rstrip('s')}, {p['why_ceiling']}. That's about {_gbp(p['cpl'])} per lead, "
                 f"assuming about 3 in 10 enquiries book (change it once you know your own rate).")
        L.append(f"Rules: cut an ad that spends {_gbp(p['kill_after'])} without a booking; scale a winner about 20% every 3 to 4 days. Your starting budget for the goal is {_gbp(p['daily'])} a day.")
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
    p["figs"] = f
    fp = fingerprint(f); lines = describe(p, f); prev = _recall(user, t); note = ""
    if prev and prev["source"] == "edited":   # the member edited it themselves: their version stands
        note = f"\nTHE MEMBER SET THIS THEMSELVES (keep it exactly): {prev['text']}"
        p["pinned"] = prev["text"]
    elif prev and prev["source"] == "rec:" + fp:
        note = "\nYou gave this same recommendation before and their figures haven't changed: give the same figures again (say it's the same call as before)."
    elif prev:
        note = f"\nTHEIR FIGURES CHANGED since your last recommendation ({prev['text'][:220]}). Give the new figures and say in one line what changed."
    if not p.get("pinned") and t != "ad_check": _save(user, t, f"{'Ad budget' if t == 'ad_budget' else 'Weekly metric'} ({time.strftime('%d %b %Y')}): " + " ".join(lines[:2]), fp, tid)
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
    return _gbp(p["daily"]) if p["topic"] == "ad_budget" else str(p["target"])

def ensure(ans, p, f=None):
    f = f or (p or {}).get("figs")
    """The answer must carry the worked figure. If the model drifted (a different daily number), the worked maths is put first."""
    if not p or p.get("pinned"): return ans
    a = ans or ""
    if p["topic"] == "ad_budget":
        daily_nums = {int(_num(m)) for m in re.findall(r"£\s?(\d[\d,]*)(?:\.\d+)?\s*(?:a|per|/)\s*day", a, re.I)}
        if daily_nums and daily_nums != {int(p["daily"])}:
            return "\n".join(f"**{x}**" if i == 0 else x for i, x in enumerate(describe(p, f or {}))) + "\n\nYour move today: set the daily budget to " + _gbp(p["daily"]) + " and write down the cut and scale rules before you launch."
        if not daily_nums:
            return f"**My call: {_gbp(p['daily'])} a day to start.**\n\n" + a
        return a
    if p["topic"] == "ad_check":
        key = _gbp(p["target"] if p.get("verdict") else p["per_booking"])
        if p.get("verdict") and (re.search(r"(?i)\byour ad is working\b|\bthat'?s solid\b", a) or key not in a):
            return f"**My call: {p['short']}.** {p['verdict']}\n\n" + "\n".join(describe(p, f or {})[1:]) + "\n\n" + _move(a)
        if not p.get("verdict") and key not in a:
            return f"**Your target: under {key} per booked {p['unit'].rstrip('s')}, about {_gbp(p['cpl'])} per lead.**\n\n" + a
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
    try: f = figures(user, "")
    except Exception: return ""
    L = []
    if f.get("price"): L.append(f"Price: {_gbp(f['price'])}.")
    if f.get("units"):
        stated = (f.get("sources") or {}).get("horizon")
        L.append(f"Goal: {int(f['units'])} {f.get('unit') or 'new clients'} in {f['horizon']} days" + ("" if stated else " (no deadline given: assume 90 days and say it's an assumption)")
                 + f", about {math.ceil(f['units'] / (max(7, f['horizon']) / 7))} a week. Never restate the goal over a different timeframe.")
    known = [f"{k} {int(f[k] * 100)}%" for k in ("close", "show", "margin") if f.get(k)] + ([f"ad budget {_gbp(f['budget_month'])}/month"] if f.get("budget_month") else [])
    L.append("Known rates: " + (", ".join(known) if known else "none given") + ". Don't invent show, close or conversion rates; if you need one, say 'assuming ...'.")
    try:
        from . import member_memory as MM
        recs = [r["text"] for r in MM.list_(user, ["recommendation"], 5)]
    except Exception: recs = []
    if recs: L.append("Recommendations you already gave them (stay consistent with these figures): " + " | ".join(x[:240] for x in recs))
    if not f.get("price") and not f.get("units") and not recs: return ""
    return "MEMBER NUMBERS (their real figures; use them exactly, never different ones):\n" + "\n".join("- " + x for x in L)
