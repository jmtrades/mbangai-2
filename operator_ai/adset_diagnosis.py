"""Ad results the member typed or pasted into the message ("Ad set A: $700 spend, 35 leads, 12 booked calls, 2 closes ... kill, scale or fix?").
Everything needed is in the message, so it is worked out here: no ad account, no goal, no model. Two shapes:

- several ad sets: total ROAS, then cost per lead, booking rate and cost per client for each one, and what to do with it;
- one stated number and a problem ("how do i fix my meta ads cpl is $85 and nobody booking"): what that number points at and what to change.

Only the figures in the message are used. Anything missing is said, never assumed, and money keeps the message's own currency."""
import re

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_TOKEN = re.compile(r"(?P<cur>[$\u00a3\u20ac])?\s?(?P<n>" + _NUM + r")(?P<k>k\b)?(?P<pct>\s?%)?|(?P<word>[A-Za-z][A-Za-z/' -]*)", re.I)
_METRICS = (("revenue", r"rev(?:enue)?|cash(?:\s+collected)?|sales\s+value|income|turnover"), ("cpl", r"cpl|cost\s+per\s+lead"),
            ("other", r"cpa|cpc|cpm|ctr|clicks?|impressions?|reach|frequency|per\s+day|a\s+day|/day|days?|weeks?"),
            ("spend", r"(?:ad\s+|amount\s+)?spen[dt](?:ing)?|cost|budget"),
            ("booked", r"(?:calls?\s+)?book(?:ed|ings?|s)?(?:\s+calls?)?|appointments?|calls?"),
            ("closes", r"clos(?:es?|ed|ings?)(?:\s+(?:deals?|clients?))?|sales?|clients?|deals?|customers?|won|purchases?"),
            ("leads", r"(?:new\s+)?leads?|opt-?ins?|sign-?ups?"))
_WORDS = re.compile("|".join(f"(?P<{k}>\\b(?:{rx})\\b)" for k, rx in _METRICS), re.I)
_ASK = re.compile(r"\b(?:kill|cut|scale|fix|roas|which|diagnos\w*|audit|analy[sz]e|cpl|cpa|cost\s+per|bottleneck|what\s+(?:should|do|would|to)|turn\s+off|pause|keep|break\s*down|read|review|help)\b|\?", re.I)
_MAKING = re.compile(r"\b(?:write|draft|design|generate|script)\b|\b(?:build|make|create)\s+(?:me\s+|us\s+)?(?:an?|the|some|\d+|new)\b|\bcalculator\b|\bspreadsheet\b", re.I)
_LABEL = re.compile(r"(?:\b(?:ad\s*sets?|adset|campaign|set|creative|ad|test|audience)\s*#?\s*(?:[A-Z]|\d{1,2})\b)", re.I)
_LABEL_END = re.compile(_LABEL.pattern + r"$", re.I)
_LIVE = re.compile(r"\b(?:pull|fetch|connected|live\s+(?:numbers|results|data))\b|\[Attached", re.I)


def _value(m):
    return float(m.group("n").replace(",", "")) * (1000 if m.group("k") else 1)


def _pairs(seg):
    """[(metric, value, currency)] for one stretch of text, whichever way round the member writes it ("35 leads" or "leads: 35")."""
    nums = [(m.start(), m.end(), _value(m), m.group("cur") or "") for m in _TOKEN.finditer(seg) if m.group("n") and not m.group("pct")
            and not re.search(r"[A-Za-z#]$", seg[:m.start()]) and not _LABEL_END.search(seg[max(0, m.start() - 14):m.end()])]
    words = [(m.start(), m.end(), m.lastgroup) for m in _WORDS.finditer(seg)]
    counts = [n for n in nums if not n[3]]
    before = [w for w in words if counts and w[2] in ("leads", "booked", "closes") and 0 <= counts[0][0] - w[1] <= 4]
    label_first = bool(before) and not re.search(r"[,;|]", seg[before[-1][1]:counts[0][0]])
    out, used = [], set()
    for i, (s, e, v, cur) in enumerate(nums):
        hi = nums[i + 1][0] if i + 1 < len(nums) else len(seg); lo = nums[i - 1][1] if i else 0
        after = [w for w in words if e <= w[0] < min(hi, e + 22) and not re.search(r"[,;|\n]", seg[e:w[0]])]
        prior = [w for w in words if max(lo, s - 22) <= w[0] and w[1] <= s and not re.search(r"[,;|\n]", seg[w[1]:s])]
        if cur:
            after = [w for w in after if w[2] in ("spend", "revenue", "cpl", "other")]; prior = [w for w in prior if w[2] in ("spend", "revenue", "cpl", "other")]
        pick = (prior[-1:] or after[:1]) if (label_first or (cur and prior and prior[-1][2] != "other")) else (after[:1] or prior[-1:])
        pick = [w for w in pick if w not in used]
        if pick: used.add(pick[0]); out.append((pick[0][2], v, cur))
        elif cur: out.append(("money", v, cur))
    return out


def _row(seg):
    """One ad set from one stretch of text, or None."""
    got, cur = {}, ""
    for k, v, c in _pairs(seg):
        cur = cur or c
        if k == "money": k = "spend" if "spend" not in got else "revenue"
        if k in ("spend", "leads", "booked", "closes", "revenue") and k not in got: got[k] = v
    if "spend" not in got or not any(k in got for k in ("leads", "booked", "closes")): return None
    return {**got, "cur": cur}


def _name(seg, i):
    m = _LABEL.search(seg)
    if m and m.start() < 25: return re.sub(r"\s+", " ", m.group(0)).strip().capitalize().replace("Adset", "Ad set") if not re.search(r"[A-Z]$", m.group(0)) else re.sub(r"(?i)^(?:ad\s*set|adset)", "Ad set", m.group(0).strip())
    m = re.match(r"\W*(?:\d+[.)]\s*)?([A-Za-z][\w &'/+-]{0,38}?)\s*(?:[:|\u2013\u2014=(]|\s-\s|,?\s+(?=[$\u00a3\u20ac]\d))", seg)
    if m and not _WORDS.fullmatch(m.group(1).strip()): return m.group(1).strip()
    return f"Ad set {i}"


def _table(text):
    """Rows of a pasted table with a header line (pipes, tabs, commas or wide gaps)."""
    lines = [x.strip().strip("|") for x in text.splitlines() if x.strip()]
    for sep in (r"\s*\|\s*", r"\t+", r"\s{2,}", r"\s*,\s*"):
        for i, line in enumerate(lines):
            head = [c.strip() for c in re.split(sep, line.strip())]
            if len(head) < 3 or re.search(r"\d", line): continue
            keys = [(_WORDS.search(h).lastgroup if _WORDS.search(h) else "") for h in head]
            if "spend" not in keys or not {"leads", "booked", "closes"} & set(keys): continue
            rows = []
            for body in lines[i + 1:]:
                cells = [c.strip() for c in re.split(sep, body)]
                if len(cells) != len(head) or re.fullmatch(r"[\s|:-]+", body): continue
                row, name = {"cur": ""}, ""
                for k, c in zip(keys, cells):
                    m = re.search(r"([$\u00a3\u20ac])?\s?(" + _NUM + ")", c)
                    if not k and not name and re.search(r"[A-Za-z]", c): name = c
                    if k in ("spend", "leads", "booked", "closes", "revenue") and m and k not in row:
                        row[k] = float(m.group(2).replace(",", "")); row["cur"] = row["cur"] or (m.group(1) or "")
                if "spend" in row and not re.match(r"(?i)totals?\b", name): rows.append({**row, "name": name or f"Ad set {len(rows) + 1}"})
            if len(rows) >= 2: return rows
    return []


def parse(text):
    """-> {"rows": [...], "revenue": total or None, "cur": symbol} with two or more ad sets, else None."""
    t = str(text or "")
    if not t or len(t) > 6000 or "[Attached " in t: return None
    rows, used = _table(t), []
    if not rows:
        segs = [x for x in re.split(r"\n+", t) if _row(x)]
        if len(segs) < 2:
            marks = [m.start() for m in _LABEL.finditer(t)]
            segs = [t[a:b] for a, b in zip(marks, marks[1:] + [len(t)])] if len(marks) >= 2 else [x for x in re.split(r";|(?<=[A-Za-z)])\.\s+", t)]
            segs = [re.split(r"(?i)[.;\n]\s*(?=[^.;\n]*\b(?:total|overall|altogether|which|what|rev(?:enue)?)\b)", s)[0] if i == len(segs) - 1 else s for i, s in enumerate(segs)]
        for s in segs:
            r = _row(s)
            if r: used.append(s); rows.append({**r, "name": _name(s, len(rows) + 1)})
    if len(rows) < 2 or len(rows) > 40: return None
    rest = t
    for s in used: rest = rest.replace(s, " ", 1)
    total = None
    m = (re.search(r"([$\u00a3\u20ac])\s?(" + _NUM + r")(k\b)?\s*(?:in\s+|of\s+|total\s+)?(?:rev(?:enue)?|sales|cash|income)\b", rest, re.I)
         or re.search(r"\b(?:rev(?:enue)?|cash(?:\s+collected)?|made|brought\s+in|sales)\b[^\d$\u00a3\u20ac\n]{0,25}([$\u00a3\u20ac])\s?(" + _NUM + r")(k\b)?", rest, re.I))
    if m: total = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
    own = [r["revenue"] for r in rows if r.get("revenue") is not None]
    if total is None and own:
        total = sum(own)
        if len(own) == 1 and len(rows) > 1:   # one figure on the last line is the total for all of them, not that set's own
            for r in rows: r.pop("revenue", None)
    cur = next((r["cur"] for r in rows if r.get("cur")), "") or (m.group(1) if m else "")
    return {"rows": rows, "revenue": total, "cur": cur}


# ------------------------------------------------------------------ one stated number and a problem
_STAT = re.compile(r"\b(?P<k>cpl|cpa|cpc|cpm|cost\s+per\s+(?:lead|call|booking|client|sale))\b\s*(?:is|are|at|of|=|:|was|around|about|sitting\s+at|now|rn|like|currently|went\s+(?:up\s+)?to|up\s+to|\s)*\s*(?P<cur>[$\u00a3\u20ac])?\s?(?P<n>" + _NUM + r")"
                   r"|(?P<cur2>[$\u00a3\u20ac])\s?(?P<n2>" + _NUM + r")\s*(?:a\s+|per\s+|/\s*)?(?P<k2>cpl|cpa|cpc|cpm|leads?\b|cost\s+per\s+(?:lead|call|booking|client|sale))", re.I)
_CTR = re.compile(r"\bctr\b\D{0,14}(\d+(?:\.\d+)?)\s?%|(\d+(?:\.\d+)?)\s?%\s*ctr\b", re.I)
_PROBLEM = re.compile(r"\b(?:fix|lower|reduce|improve|bring\s+(?:it\s+|this\s+)?down|get\s+(?:it\s+|this\s+)?down|too\s+high|so\s+high|what(?:'?s|\s+is)\s+wrong|whats\s+wrong|not\s+working|aren'?t\s+working|isn'?t\s+working|sort\s+out|help|struggling|what\s+(?:should|do)\s+i\s+do|wtf|suck\w*|trash)\b", re.I)
_NO_BOOK = re.compile(r"\b(?:no\s?bo?dy|no\s?one|nobdy|nobdoy|none|not\s+(?:many|enough)|hardly\s+any\w*|few|no|zero|0|aren'?t|arent|not|isn'?t|won'?t)\b[^.?!\n]{0,28}\b(?:book\w*|calls?|appointments?)\b|\bbook\w*\b[^.?!\n]{0,18}\b(?:low|down|zero|dead|dried)\b", re.I)
_NO_SHOW = re.compile(r"\bno[- ]?shows?\b|\b(?:nobody|no\s?one|nobdy|not|aren'?t|don'?t)\b[^.?!\n]{0,20}\bshow(?:ing)?\b", re.I)
_NO_CLOSE = re.compile(r"\b(?:nobody|no\s?one|nobdy|not|aren'?t|can'?t|none)\b[^.?!\n]{0,20}\b(?:clos\w+|buy\w*|sign\w*)\b", re.I)
_REAL_READ = re.compile(r"\b(?:yesterday|pull|fetch|connected|why\s+did)\b", re.I)


def stated(text):
    """-> {"metric", "value", "cur", "ctr", "gap"} when the member gives an ad number and says something is wrong, else None."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 700 or "[Attached " in t or _MAKING.search(t) or _REAL_READ.search(t): return None
    m = _STAT.search(t); c = _CTR.search(t)
    if not m and not c: return None
    gap = "book" if _NO_BOOK.search(t) else "show" if _NO_SHOW.search(t) else "close" if _NO_CLOSE.search(t) else ""
    if not (_PROBLEM.search(t) or gap): return None
    if re.search(r"\bif\b[^.?!]{0,40}\b(?:spend|my)\b|\bhow\s+many\b|\bwhat\s+(?:is|does)\s+(?:a\s+)?(?:cpl|cpa|cpc|cpm)\s+mean\b", t, re.I): return None
    out = {"gap": gap, "ctr": float(next(g for g in c.groups() if g)) if c else None, "client": bool(re.search(r"\bclient(?:'?s)?\b", t, re.I)), "metric": "", "value": None, "cur": ""}
    if m:
        k = re.sub(r"\s+", " ", (m.group("k") or m.group("k2")).lower())
        out["metric"] = {"cost per lead": "cpl", "lead": "cpl", "leads": "cpl", "cost per client": "cpa", "cost per sale": "cpa", "cost per call": "cost per call", "cost per booking": "cost per call"}.get(k, k)
        out["value"] = float((m.group("n") or m.group("n2")).replace(",", "")); out["cur"] = m.group("cur") or m.group("cur2") or ""
    return out


def wants(text):
    t = str(text or "").strip()
    if not t or t.startswith("/") or _LIVE.search(t): return False
    if not _ASK.search(t) or _MAKING.search(t): return bool(stated(t))
    return bool(parse(t) or stated(t))


# ------------------------------------------------------------------ the answers
def _n(x): return f"{x:,.0f}" if abs(x - round(x)) < 0.005 else f"{x:,.1f}"
def _pct(x): return f"{x * 100:.0f}%"


def judge(d):
    """Adds the worked numbers and a verdict ('scale' | 'kill' | 'fix' | 'hold') to every row."""
    rows = d["rows"]
    tot = lambda k: sum(r.get(k) or 0 for r in rows)
    spend, leads, closes = tot("spend"), tot("leads"), tot("closes")
    known = [r for r in rows if r.get("leads")]
    avg_cpl = sum(r["spend"] for r in known) / leads if leads else None
    per_close = d["revenue"] / closes if d.get("revenue") and closes else None
    avg_cpa = spend / closes if closes else None
    for r in rows:
        s, l, b, c = r["spend"], r.get("leads"), r.get("booked"), r.get("closes")
        r["cpl"] = s / l if l else None
        r["book_rate"] = b / l if l and b is not None else None
        r["cost_call"] = s / b if b else None
        r["cpa"] = s / c if c else None
        r["roas"] = r["revenue"] / s if r.get("revenue") is not None and s else None
        worth = r["roas"] if r["roas"] is not None else (c * per_close / s if c and per_close and s else None)
        dear = bool(r["cpl"] and avg_cpl and r["cpl"] > 1.25 * avg_cpl)
        if c:
            if worth is not None: r["verdict"] = "scale" if worth >= 1.5 else "fix" if worth >= 0.8 else "kill"
            else: r["verdict"] = "scale" if avg_cpa and r["cpa"] <= 1.25 * avg_cpa else "fix"
        elif s < 0.5 * (avg_cpl or 0): r["verdict"] = "hold"
        elif not l and not b: r["verdict"] = "kill"
        elif r["cpl"] is None: r["verdict"] = "fix" if b and b >= 3 else "kill"
        else: r["verdict"] = "kill" if dear else "fix"
        r["dear"] = dear
    return {**d, "spend": spend, "leads": leads, "booked": tot("booked"), "closes": closes, "avg_cpl": avg_cpl, "per_close": per_close,
            "roas": d["revenue"] / spend if d.get("revenue") and spend else None}


def _why(r, j, m):
    v, c, b, l = r["verdict"], r.get("closes"), r.get("booked"), r.get("leads")
    cl = f"{_n(c)} close{'' if c == 1 else 's'}" if c else ""
    if v == "scale":
        out = f"a cost per client of {m(r['cpa'])}"   # "2 closes at $350, $3,000 per client" reads as an income claim to the reply guards
        if j["per_close"]: out += f" against an average sale of {m(j['per_close'])}"
        if r["book_rate"] is not None: out += f", and {_pct(r['book_rate'])} of its leads book"
        return out + (". It is only one close so far, so raise it in small steps." if c == 1 else ".")
    if v == "kill":
        bits = [f"{m(r['spend'])} spent"]
        if r["cpl"]: bits.append(f"{m(r['cpl'])} per lead" + (f" against {m(j['avg_cpl'])} across the account" if r["dear"] else ""))
        if b is not None: bits.append(f"{_n(b)} booked call{'' if b == 1 else 's'}")
        bits.append(cl or "no closes")
        return ", ".join(bits) + (". Costly leads that don't turn into clients." if r["cpl"] else ". Nothing to build on.")
    if v == "hold": return f"only {m(r['spend'])} spent, too little to judge yet. Leave it alone until it has spent more."
    if c: return f"{cl} at {m(r['cpa'])}{'' if c == 1 else ' each'}. That is close to break-even, so fix the page or the offer before adding budget."
    if b and l and b / l >= 0.2: return f"leads are {m(r['cpl'])} and {_pct(b / l)} book, but nobody has closed. The ad is doing its job; look at the sales call and who gets through to it."
    rate = f"only {_n(b)} of {_n(l)} book" if b and l else f"none of its {_n(l)} leads booked" if l and b == 0 else "they aren't turning into clients"
    return (f"leads are cheap at {m(r['cpl'])}, but {rate}. " if r["cpl"] else f"{rate}. ") + "The ad works; the step after it doesn't. Fix the form questions, the booking page and how fast leads get a call."


_CALL = {"scale": "Scale", "kill": "Kill", "fix": "Fix", "hold": "Hold"}


def adsets_answer(d, cur):
    from .advice_math import money
    j = judge(d); m = lambda x: money(x, cur)
    names = lambda v: [r["name"] for r in j["rows"] if r["verdict"] == v]
    join = lambda xs: xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
    head = "; ".join(f"**{_CALL[v].lower() if i else _CALL[v]} {join(names(v))}**" for i, v in enumerate(x for x in ("scale", "kill", "fix", "hold") if names(x))) + "."
    if j["roas"] is not None: top = f"Total ROAS is **{j['roas']:.1f}x**: {m(j['revenue'])} revenue \u00f7 {m(j['spend'])} spend."
    else: top = f"You spent {m(j['spend'])} in total. Send me the revenue it brought in and I'll work out the ROAS."
    has = lambda k: any(r.get(k) is not None for r in j["rows"])
    cols = [("Ad set", lambda r: r["name"]), ("Spend", lambda r: m(r["spend"]))]
    if has("leads"): cols += [("Leads", lambda r: _n(r["leads"]) if r.get("leads") is not None else "not given"), ("CPL", lambda r: m(r["cpl"]) if r["cpl"] else "none")]
    if has("booked"): cols.append(("Booked", lambda r: _n(r["booked"]) if r.get("booked") is not None else "not given"))
    if has("book_rate"): cols.append(("Booking rate", lambda r: _pct(r["book_rate"]) if r["book_rate"] is not None else "none"))
    if has("closes"): cols += [("Closes", lambda r: _n(r["closes"]) if r.get("closes") is not None else "not given"), ("CPA", lambda r: m(r["cpa"]) if r["cpa"] else "none")]
    if has("roas"): cols.append(("ROAS", lambda r: f"{r['roas']:.1f}x" if r["roas"] is not None else "not given"))
    cols.append(("Do this", lambda r: _CALL[r["verdict"]]))
    table = "| " + " | ".join(c for c, _ in cols) + " |\n|" + " --- |" * len(cols) + "\n" + "\n".join("| " + " | ".join(str(f(r)) for _, f in cols) + " |" for r in j["rows"])
    why = "\n".join(f"- **{_CALL[r['verdict']]} {r['name']}:** {_why(r, j, m)}" for r in j["rows"])
    freed = sum(r["spend"] for r in j["rows"] if r["verdict"] == "kill")
    todo = []
    if names("kill"): todo.append(f"Turn off {join(names('kill'))} today. That frees up {m(freed)} of what you've been spending.")
    if names("scale"): todo.append(f"Raise {join(names('scale'))} by about 20%, then wait two to three days and check the cost per client before the next raise.")
    if names("fix"): todo.append(f"Keep {join(names('fix'))} at its current budget while you change one thing, then judge it on booked calls.")
    note = "" if j["revenue"] is None or has("roas") or not j["per_close"] else f"\n\nYou gave one revenue total, so ROAS per ad set isn't split out. Your {_n(j['closes'])} closes average {m(j['per_close'])} each."
    return f"{top}\n\n{head}\n\n{table}\n\n{why}\n\n**Next steps**\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(todo, 1)) + note


def stated_answer(s, cur):
    from .advice_math import money
    m = lambda x: money(x, cur); v = s["value"]; whose = "your client's" if s["client"] else "your"
    label = {"cpl": "cost per lead", "cpa": "cost per client", "cpc": "cost per click", "cpm": "cost per thousand views"}.get(s["metric"], s["metric"])
    out = []
    if s["gap"] == "book":
        out.append(f"At {m(v)} a lead with nobody booking, the leak is between the lead coming in and the call. Fix that step first." if s["metric"] == "cpl" else
                   "The leak is between the lead coming in and the call. Fix that step first.")
        if s["metric"] == "cpl":
            out.append("**What the number means**\n" + "\n".join(f"- If {p} in 100 leads booked, a booked call would cost about {m(v * 100 / p)}." for p in (10, 25))
                       + "\n- With none booking, every lead is money spent with nothing back, so a cheaper lead alone won't save it.")
        out.append("**Fix it in this order**\n1. Call or message every new lead within five minutes, and ring the ones you already have today.\n"
                   "2. Put the calendar straight after the form, on the same page, with times in the next two days.\n"
                   "3. Make the ad and the form say the same thing: who it's for, the problem, and that the next step is a call.\n"
                   "4. Add one or two questions to the form, such as their main problem and when they want it fixed, so the wrong people drop out before you pay for a call.\n"
                   "5. Then bring the cost down: test three new opening lines on the same audience and turn off any ad that has spent twice your target cost per lead with no booked call.")
    elif s["gap"] in ("show", "close"):
        out.append(("People are booking but not turning up, so " if s["gap"] == "show" else "Calls are happening but not closing, so ") + "the ads aren't the first thing to change"
                   + (f", even at {m(v)} {label}." if v is not None else "."))
        out.append("**Fix it in this order**\n1. Offer times within 48 hours. Long gaps kill turn-up.\n2. Send a personal message the moment they book, and again on the morning of the call.\n3. Tell them in one line what they'll leave the call with."
                   if s["gap"] == "show" else "**Fix it in this order**\n1. Check who is on the calls. Add a question about their problem and timing to the booking form.\n2. Spend the first half of the call on their problem before you mention the offer.\n3. Write down the reason for every no. Three the same is the thing to fix.")
    else:
        lead = f"At {m(v)}, {whose} {label} is the number to work on." if v is not None else f"A {s['ctr']:g}% click-through rate is the number to work on."
        out.append(lead + " Whether it's too high depends on what a client is worth and how many leads become clients.")
        out.append("**Fix it in this order**\n1. Test the first line and the picture before anything else. They decide who stops and clicks.\n2. If people click but don't sign up, the page is the problem: match its headline to the ad and cut the form to what you need.\n"
                   "3. Turn off any ad that has spent twice your target with no result, and move that money to the best one.\n4. Change one thing at a time, so you know what worked.")
    if s["ctr"] is not None and s["gap"]:
        out.append(f"Your {s['ctr']:g}% click-through rate " + ("says people are interested, which backs that up." if s["ctr"] >= 1 else "is low too, so test new opening lines alongside this."))
    out.append("Send me the spend, leads, booked calls and closes for each ad set and I'll tell you which to kill, fix or scale.")
    return "\n\n".join(out)


def answer(text, default_currency=""):
    d = parse(text) if _ASK.search(text or "") and not _MAKING.search(text or "") else None
    if d: return adsets_answer(d, d["cur"] or default_currency or "$")
    s = stated(text)
    return stated_answer(s, s["cur"] or default_currency or "$") if s else ""


def handle(turn, user, raw=None):
    """True when the message gave ad set numbers (or its own cost per lead) and asked what to do: answered here, in one turn."""
    raw = str(raw or getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or not answer(raw): return False
    turn.emit({"t": "plan", "how": "answer", "tools": ["Your ad numbers"]})
    turn.step("s1", label="Working out your ad numbers", status="running", tool="ad_sets")
    t_ad_sets(turn, "s1", {"text": raw}, user)
    return True


def t_ad_sets(turn, sid, c, user):
    raw = str(c.get("text") or getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "")
    try:
        from . import coach_fix, member_context
        sym = member_context.symbol(coach_fix.workspace_currency(user, raw)) or ""
    except Exception: sym = ""
    out = answer(raw, sym)
    if not out:
        turn.step(sid, label="I need your ad set numbers", status="blocked", tool="ad_sets")
        turn.say("Paste each ad set with its spend, leads, booked calls and new clients, plus your revenue, and I'll tell you what to scale, fix or stop.", pace=False)
        return {"tool": "ad_sets", "final": True}
    turn.step(sid, label="Worked out the numbers you gave", status="done", tool="ad_sets")
    from . import claim_check; claim_check.worked_out(out)
    turn.say(out, pace=False)
    return {"tool": "ad_sets", "final": True}
