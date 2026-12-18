"""P9 #7 / #10 / #22 / #32: the MEMBER's own journey, from their own data only (never the owner's tracker, send log or Skool numbers).

  check-ins   member_checkins   one row per member per ISO week (outreach, calls made, conversations, booked, shown, closed, cash,
                                blockers, mood). Works for owner-role members with no `students` row.
  events      member_events     things the member logged (call booked / held, closed + cash, client onboarded, report sent), each with
                                its source ("you logged it", "booking signal") and time. The AI never writes one on its own say-so.
  targets     from THEIR 90-day goal, price, capacity, close/show rates (agents.fulfilment.money_model). Inputs they didn't give are listed
              as assumptions ("assumption, not your data"); with no goal or price there are no targets, just the one question to answer.
  stage       derived from evidence (profile, check-ins, events, client list); a member correction is stored with provenance.
  next action the earliest weak stage, one at a time (method rule), with why, the build or drill that helps, and this week's target.
"""
import datetime as dt, json, math, re, time
from . import db

STAGES = [
    ("setup", "Set up"), ("offer", "Niche and offer clear"), ("leadgen", "Lead generation running"), ("conversations", "Conversations"),
    ("booked", "Calls booked"), ("held", "Calls held"), ("first_client", "First client closed"), ("onboarded", "Client onboarded"),
    ("delivering", "Delivering"), ("reporting", "Reporting and retaining"), ("scaling", "Scaling")]
KEYS = [k for k, _ in STAGES]
LABEL = dict(STAGES)
CK_NUM = ("outreach", "calls_made", "conversations", "booked", "shown", "closed")
EVENT_KINDS = {"call_booked", "call_held", "closed", "client_onboarded", "delivering", "report_sent", "no_show"}
# The rates a member didn't give: labelled every time they are used (never shown as the member's data or a programme benchmark).
ASSUME = {"close_rate": 0.2, "show_rate": 0.65, "book_rate": 0.25, "reply_rate": 0.1}
ASSUME_NOTE = "assumption, not your data"
_ready = set()


def _init():
    p = str(db.path())
    if p in _ready: return
    db.x("""CREATE TABLE IF NOT EXISTS member_checkins(id INTEGER PRIMARY KEY, username TEXT, week TEXT, outreach INT, calls_made INT,
            conversations INT, booked INT, shown INT, closed INT, cash REAL, currency TEXT, blockers TEXT, mood INT, ts REAL, UNIQUE(username, week))""")
    db.x("""CREATE TABLE IF NOT EXISTS member_events(id INTEGER PRIMARY KEY, username TEXT, kind TEXT, detail TEXT, amount REAL, currency TEXT,
            client TEXT, source TEXT, ts REAL)""")
    db.x("CREATE TABLE IF NOT EXISTS member_stage_fix(username TEXT PRIMARY KEY, stage TEXT, why TEXT, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS member_targets_fix(username TEXT PRIMARY KEY, data TEXT, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS member_checkin_fields(username TEXT, week TEXT, fields TEXT, ts REAL, PRIMARY KEY(username, week))")
    _ready.add(p)


def week_of(d=None):
    d = d or dt.date.today()
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def profile(username):
    try:
        from . import member_context as _mc
        return _mc.profile(username)   # P9 #13
    except Exception:
        return {}


def _num(v):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(v or ""))
    if not m: return None
    try: return float(m.group(0).replace(",", ""))
    except ValueError: return None


def _rate(v):
    n = _num(v)
    if n is None or n <= 0: return None
    return n / 100.0 if n > 1 else n


# ------------------------------------------------------------------------------------------------------------------- check-ins
def measured_fields(username, row):
    """Before explicit field tracking a zero might mean the field was omitted."""
    if not row:
        return set()
    meta = db.q("SELECT fields FROM member_checkin_fields WHERE username=? AND week=? AND ts=?",
                (username, row["week"], row["ts"]), one=True)
    if meta:
        return set(meta["fields"].split())
    return {k for k in CK_NUM if row.get(k)}


def checkin(username, data):
    """Save (or replace) this week's check-in. Numbers are whole and >= 0; shown can't exceed booked; cash is the member's own figure."""
    _init()
    v = {k: max(0, min(1_000_000, int(_num(data.get(k)) or 0))) for k in CK_NUM}
    if v["shown"] > v["booked"] and v["booked"] >= 0 and data.get("booked") not in (None, ""): raise ValueError("Calls shown can't exceed calls booked")
    cash = _num(data.get("cash"))
    mood = max(1, min(5, int(_num(data.get("mood")) or 3)))
    wk = str(data.get("week") or week_of())[:10]
    cur = (profile(username).get("currency") or "")[:8]
    from contextlib import closing
    stamp = time.time()
    fields = [k for k in CK_NUM if re.fullmatch(r"(?:\d{1,7}|\d{1,3}(?:,\d{3}){1,2})(?:\.0+)?", str(data.get(k)).strip())
              and float(str(data[k]).replace(",", "")) <= 1_000_000]
    with closing(db.conn()) as con, con:
        con.execute("""INSERT INTO member_checkins(username,week,outreach,calls_made,conversations,booked,shown,closed,cash,currency,blockers,mood,ts)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(username,week) DO UPDATE SET outreach=excluded.outreach, calls_made=excluded.calls_made,
                conversations=excluded.conversations, booked=excluded.booked, shown=excluded.shown, closed=excluded.closed, cash=excluded.cash,
                currency=excluded.currency, blockers=excluded.blockers, mood=excluded.mood, ts=excluded.ts""",
             (username, wk, *[v[k] for k in CK_NUM], cash, cur, str(data.get("blockers") or "")[:500], mood, stamp))
        con.execute("INSERT OR REPLACE INTO member_checkin_fields(username,week,fields,ts) VALUES(?,?,?,?)",
                    (username, wk, " ".join(fields), stamp))
    try: db.audit(username, "member_checkin", f"week:{wk}")
    except Exception: pass
    return history(username, 1)[0]


def history(username, n=8):
    _init()
    return db.q("SELECT week,outreach,calls_made,conversations,booked,shown,closed,cash,currency,blockers,mood,ts FROM member_checkins WHERE username=? "
                "ORDER BY week DESC LIMIT ?", (username, n))


def weeks_view(username, n=6):
    """The last n weeks, newest first; a week with no check-in reads 'no record' (never 0)."""
    have = {r["week"]: r for r in history(username, 52)}
    out, d = [], dt.date.fromisoformat(week_of())
    for i in range(n):
        w = (d - dt.timedelta(weeks=i)).isoformat()
        out.append(have.get(w) or {"week": w, "record": "no record"})
    return out


# ------------------------------------------------------------------------------------------------------------------- events
def log_event(username, kind, detail="", amount=None, currency="", client="", source="you logged it"):
    if kind not in EVENT_KINDS: raise ValueError(f"unknown event {kind}")
    _init()
    db.x("INSERT INTO member_events(username,kind,detail,amount,currency,client,source,ts) VALUES(?,?,?,?,?,?,?,?)",
         (username, kind, str(detail or "")[:300], _num(amount) if amount not in (None, "") else None, str(currency or "")[:8], str(client or "")[:120], source[:60], time.time()))
    return {"ok": True, "kind": kind, "source": source}


def events(username):
    _init()
    return db.q("SELECT kind,detail,amount,currency,client,source,ts FROM member_events WHERE username=? ORDER BY ts", (username,))


# ------------------------------------------------------------------------------------------------------------------- targets
def _goal_clients(p):
    """Clients wanted over the 90 days, from THEIR goal: 'N clients' (a month -> x3), or an amount / price. None when unknown."""
    g = str(p.get("goal_90d") or "")
    per_month = bool(re.search(r"\b(?:a|per|each|/)\s*(?:month|mo)\b|monthly", g, re.I))
    m = re.search(r"(\d[\d,]*)\s*(?:new\s+|more\s+|paying\s+|high[- ]ticket\s+)?(?:clients?|customers?|students?|patients?|members?|sales)\b", g, re.I)
    if m: return int(m.group(1).replace(",", "")) * (3 if per_month else 1)
    amt = re.search(r"(?:[£$€]|\b(?:gbp|usd|eur)\s*)\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?|(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:[£$€]|gbp|usd|eur|a month|per month|revenue)", g, re.I)
    price = _num(p.get("price"))
    if amt and price:
        n = float((amt.group(1) or amt.group(3)).replace(",", "")) * (1000 if (amt.group(2) or amt.group(4)) else 1)
        return max(1, math.ceil(n * (3 if per_month else 1) / price))
    return None


def targets(username, p=None):
    """This member's weekly targets, from their own goal/price/capacity/rates. {} + 'ask' when the goal or price is missing."""
    p = profile(username) if p is None else p
    _init()
    fix = db.q("SELECT data FROM member_targets_fix WHERE username=?", (username,), one=True)
    clients = _goal_clients(p)
    if clients is None:
        need = "goal_90d" if not str(p.get("goal_90d") or "").strip() or _num(p.get("price")) else "price"
        return {"targets": {}, "missing": [need], "ask": ("What's your 90-day goal, in clients or revenue?" if need == "goal_90d" else "What's your price for one client?"),
                "label": "Your targets (from your own goal)"}
    cap = _num(p.get("capacity"))
    capped = False
    if cap and clients > cap * 3: clients = int(cap * 3); capped = True
    used, assumed = ["goal_90d"], []
    rates = {}
    for k, pk in (("close_rate", "close_rate"), ("show_rate", "show_rate")):
        r = _rate(p.get(pk))
        if r: rates[k] = min(r, 0.95); used.append(pk)
        else: rates[k] = ASSUME[k]; assumed.append(k)
    rates["book_rate"] = ASSUME["book_rate"]; assumed.append("book_rate")
    rates["reply_rate"] = ASSUME["reply_rate"]; assumed.append("reply_rate")
    price = _num(p.get("price")) or 1.0
    from .agents.fulfilment import money_model
    mm = money_model(clients * price, price, rates["close_rate"], rates["show_rate"], rates["book_rate"], 0)["expected"]
    wk = lambda x: max(1, math.ceil(x / 13))
    t = {"closed": wk(mm["sales"]), "shown": wk(mm["shows"]), "booked": wk(mm["booked_calls"]), "conversations": wk(mm["leads"]),
         "outreach": wk(mm["leads"] / rates["reply_rate"])}
    if fix:
        try: t.update({k: int(v) for k, v in json.loads(fix["data"]).items() if k in t and str(v).isdigit()})
        except Exception: pass
    return {"targets": t, "clients_90d": clients, "capped_by_capacity": capped, "used": used, "focus": one_action(p, t),
            "assumptions": {k: f"{k.replace('_', ' ').title()} {round(rates[k] * 100)}% ({ASSUME_NOTE})." for k in assumed},
            "label": f"90-day plan for {clients} sales. Focus on {p.get('mechanism') or p.get('offer') or 'your offer'}. Not programme benchmarks.", "edited": bool(fix)}


ACTION = {"cold_calling": "{n} calls to {who}", "dms": "{n} DMs to {who}", "content": "one post written for {who}", "webinars": "one webinar invite to {who}",
          "ads": "check this week's ad numbers for {who}", "referrals": "ask {n} past contacts who they know among {who}"}


def one_action(p, t=None):
    """P9 #21: the one concrete action for today, in the member's own channel and for their own audience (never a generic 'do outreach')."""
    p = p or {}; who = str(p.get("avatar") or p.get("niche") or "").strip()
    ch = (str(p.get("lead_gen") or "").split(",")[0].strip() or "")
    n = max(5, min(20, int(((t or {}).get("outreach") or 50) / 5)))
    if not who: return "Pick one person you could help and send them one message"
    line = ACTION.get(ch, "{n} messages to {who}").format(n=n, who=who)
    offer = str(p.get("offer") or "").strip()
    return line[:1].upper() + line[1:] + (f", about {offer}" if offer and ch in ("cold_calling", "dms", "") else "")


def set_targets(username, data):
    _init()
    clean = {k: int(_num(v)) for k, v in (data or {}).items() if k in ("outreach", "conversations", "booked", "shown", "closed") and _num(v) is not None}
    db.x("INSERT OR REPLACE INTO member_targets_fix(username,data,ts) VALUES(?,?,?)", (username, json.dumps(clean), time.time()))
    return targets(username)


# ------------------------------------------------------------------------------------------------------------------- stage
def _filled(p, *ks): return all(str(p.get(k) or "").strip() for k in ks)


def evidence(username, p=None):
    p = profile(username) if p is None else p
    hist = history(username, 52); ev = events(username)
    tot = {k: sum(int(r.get(k) or 0) for r in hist) for k in CK_NUM}
    kinds = {e["kind"] for e in ev}
    clients = 0
    try:
        from . import client_memory
        clients = len([c for c in (client_memory.list_clients(username) or []) if not c.get("archived")])
    except Exception: pass
    cap = _num(p.get("capacity")); active = _num(p.get("clients")) or 0
    return {
        "setup": _filled(p, "business_name", "offer", "avatar"),
        "offer": _filled(p, "offer", "avatar", "price") and bool(str(p.get("niche") or p.get("result") or "").strip()),
        "leadgen": tot["outreach"] + tot["calls_made"] > 0,
        "conversations": tot["conversations"] > 0,
        "booked": tot["booked"] > 0 or "call_booked" in kinds,
        "held": tot["shown"] > 0 or "call_held" in kinds,
        "first_client": tot["closed"] > 0 or "closed" in kinds,
        "onboarded": "client_onboarded" in kinds or clients > 0,
        "delivering": "delivering" in kinds,
        "reporting": "report_sent" in kinds,
        "scaling": bool(cap) and max(active, tot["closed"]) >= max(2, 0.8 * cap),
    }, tot


def stage(username, p=None):
    """Highest stage reached in order with evidence for every step before it. A member correction wins (with its provenance)."""
    _init()
    ev, tot = evidence(username, p)
    i = 0
    while i < len(KEYS) and ev[KEYS[i]]: i += 1
    cur = KEYS[min(i, len(KEYS) - 1)]
    fix = db.q("SELECT stage, why, ts FROM member_stage_fix WHERE username=?", (username,), one=True)
    out = {"stage": cur, "index": KEYS.index(cur) + 1, "label": LABEL[cur], "of": len(KEYS), "evidence": ev, "source": "your own logged data"}
    if fix and fix["stage"] in LABEL:
        out.update({"stage": fix["stage"], "index": KEYS.index(fix["stage"]) + 1, "label": LABEL[fix["stage"]], "corrected": {"by": "you", "why": fix["why"], "at": fix["ts"]},
                    "derived": cur})
    return out


def correct_stage(username, st, why=""):
    if st not in LABEL: raise ValueError("unknown stage")
    _init()
    db.x("INSERT OR REPLACE INTO member_stage_fix(username,stage,why,ts) VALUES(?,?,?,?)", (username, st, str(why or "")[:300], time.time()))
    try: db.audit(username, "member_stage_corrected", st, str(why or "")[:120])
    except Exception: pass
    return stage(username)


# ------------------------------------------------------------------------------------------------------------------- next action
HELP = {"setup": ("Finish your profile (about 2 minutes)", "#/onboarding"),
        "offer": ("Run the offer session and save it to your profile", "build my offer"),
        "outreach": ("Build today's call list or DM openers", "build my outreach"),
        "conversations": ("Practise openers with an objection drill", "practise my openers"),
        "booked": ("Tighten the booking ask in your follow-ups", "write my booking follow-ups"),
        "shown": ("Build your show-up reminders", "build my show-up reminders"),
        "closed": ("Prep the next call with a one-page brief and a role-play", "prep my next sales call")}


def next_action(username, p=None):
    """The ONE next action for this member, from their own data (never the owner's tracker)."""
    p = profile(username) if p is None else p
    st = stage(username, p)
    t = targets(username, p)
    this = next(iter(history(username, 1)), None)
    this = this if this and this.get("week") == week_of() else None
    base = {"stage": st["label"], "stage_key": st["stage"], "source": "your own logged data", "target": t.get("targets") or {}, "targets_label": t.get("label")}
    if st["stage"] in ("setup", "offer"):
        h = HELP[st["stage"]]
        return {**base, "domain": st["stage"], "action": h[0], "build": h[1],
                "why": "Everything the AI builds for you is only as specific as your profile." if st["stage"] == "setup" else
                       "Outreach only works once who you help, the problem and your offer are clear and saved."}
    if not t.get("targets"):
        return {**base, "domain": "numbers", "action": t["ask"], "build": "#/profile", "why": "Your weekly targets come from your goal; one number is missing, so none are guessed."}
    if not this:
        return {**base, "domain": "checkin", "action": "Log this week's check-in", "build": "#/checkin",
                "why": "No check-in this week yet (no record), so there's nothing to measure against your targets."}
    tg = t["targets"]
    for k, label in (("outreach", "outreach"), ("conversations", "conversations"), ("booked", "calls booked"), ("shown", "calls held"), ("closed", "clients closed")):
        got = int(this.get(k) or 0) + (int(this.get("calls_made") or 0) if k == "outreach" else 0)
        if got < tg.get(k, 0):
            h = HELP.get(k, HELP["outreach"])
            return {**base, "domain": k, "action": h[0], "build": h[1], "actual": got, "goal": tg[k],
                    "why": f"{label.capitalize()} is the earliest stage under your target this week ({got} of {tg[k]}); fix one stage at a time."}
    return {**base, "domain": "keep", "action": "Keep the same plan; every stage is on target this week", "build": None,
            "why": "Nothing is under your target this week."}


def summary(username):
    """The member's scorecard: their targets against this week's actuals (no Skool, no owner numbers)."""
    t = targets(username)
    wk = weeks_view(username, 6)
    cur = wk[0]
    act = actual(cur)
    return {"subject": "you (your own numbers)", "week": cur["week"], "targets": t.get("targets") or {}, "targets_label": t.get("label"),
            "assumptions": t.get("assumptions") or {}, "missing": t.get("missing") or [], "ask": t.get("ask"), "actual": act if act else "no record",
            "weeks": [{**w, "actual": actual(w)} if "record" not in w else w for w in wk], "status": status(username),
            "next": next_action(username), "stage": stage(username), "students": 0, "high_risk": 0, "medium_risk": 0,
            "source": "your check-ins and logged calls"}


# ------------------------------------------------------------------------------------------------------------------- B14 scorecard
LBL_PAIRS = (("outreach", "outreach"), ("conversations", "conversations"), ("booked", "calls booked"), ("shown", "calls held"), ("closed", "clients closed"))


def actual(row):
    """B14: one check-in row -> the numbers the scorecard shows. Outreach counts every message AND every call made (20 calls logged is
    20 outreach, never 0); messages and calls made are also shown on their own. A missed week (no row) is None: 'no record', never 0."""
    if not row or "record" in row: return None
    g = lambda k: int(row.get(k) or 0)
    return {"outreach": g("outreach") + g("calls_made"), "messages": g("outreach"), "calls_made": g("calls_made"), "conversations": g("conversations"),
            "booked": g("booked"), "shown": g("shown"), "closed": g("closed")}


STATUS_LABEL = {"no_record": "No check-in this week", "no_targets": "No targets yet", "behind": "Behind your targets", "on_track": "On target this week"}


def status(username, p=None):
    """B14: what the check-in screen says about THIS week, from the member's own numbers against their own targets. Replaces the
    cohort risk score, which read '0/100 On track, nothing flagged' for a week with no outreach at all."""
    p = profile(username) if p is None else p
    cur = weeks_view(username, 1)[0]
    t = targets(username, p); tg = t.get("targets") or {}
    base = {"week": cur["week"], "targets": tg, "targets_label": t.get("label"), "assumptions": t.get("assumptions") or {}, "source": "your check-ins"}
    if "record" in cur:
        last = next(iter(history(username, 1)), None)
        return {**base, "level": "no_record", "label": STATUS_LABEL["no_record"], "actual": None,
                "flags": ["No check-in this week (no record)." + (f" Your last one was for the week of {_d(last['week'])}." if last else "")]}
    a = actual(cur); flags = []
    if a["outreach"] == 0: flags.append("No outreach or calls logged in this check-in.")
    if not tg: flags.append(t.get("ask") or "Add your 90-day goal and price so your targets can be worked out.")
    for k, l in LBL_PAIRS:
        if k in tg and a[k] < tg[k]: flags.append(f"{l[:1].upper() + l[1:]}: {a[k]} of your {tg[k]} target.")
    level = "no_targets" if not tg else ("behind" if flags else "on_track")
    return {**base, "level": level, "label": STATUS_LABEL[level], "actual": a, "flags": flags}


def reply_question(username):
    """B14: the question the coach answers for an AI accountability reply: this check-in's numbers, last week's, the member's own targets
    (assumptions named) and what's in the way. The coach reads the profile itself (member context). None when nothing is logged yet."""
    h = history(username, 2)
    if not h: return None
    cur, a = h[0], actual(h[0])
    st = status(username); tg = st["targets"]
    q = [f"Here is my weekly check-in for the week of {_d(cur['week'])}. Give me a short accountability reply: what these numbers say against my own "
         "targets, the one stage to fix next week and one concrete action for it. Use only the numbers below and don't invent any others.",
         f"This week: {a['messages']} outreach messages, {a['calls_made']} calls made, {a['conversations']} conversations, {a['booked']} calls booked, "
         f"{a['shown']} calls held, {a['closed']} clients closed."]
    if len(h) > 1:
        b = actual(h[1])
        q.append(f"Previous check-in (week of {_d(h[1]['week'])}): {b['outreach']} outreach including calls, {b['booked']} booked, {b['shown']} held, {b['closed']} closed.")
    if tg:
        q.append("My weekly targets, worked out from my own goal and price: " + ", ".join(f"{l} {tg[k]}" for k, l in LBL_PAIRS if k in tg) + "."
                 + (f" The {', '.join(k.replace('_', ' ') for k in st['assumptions'])} behind them are assumptions, not my data." if st["assumptions"] else ""))
    else:
        q.append("I haven't got weekly targets yet because my 90-day goal or price is missing.")
    if (cur.get("blockers") or "").strip(): q.append(f"What's in the way: {str(cur['blockers']).strip()[:300]}")
    q.append(f"How confident I feel: {int(cur.get('mood') or 3)}/5. My stage: {stage(username)['label']}.")
    return "\n".join(q)


# B14: a check-in typed in the AI chat ("Check-in: made 20 calls, 2 booked") lands in the same weekly numbers as the form
_N = r"(\d{1,5})"
CHAT_NUMS = [
    ("booked", re.compile(_N + r"\s+(?:(?:sales\s+|discovery\s+)?calls?\s+|appointments?\s+|meetings?\s+)?(?:booked|scheduled|set)\b|\bbooked\s+" + _N + r"\b", re.I)),
    ("shown", re.compile(_N + r"\s+(?:(?:sales\s+)?calls?\s+|people\s+)?(?:held|showed(?:\s+up)?|show[- ]?ups?|shows|taken)\b|\bheld\s+" + _N + r"\b", re.I)),
    ("closed", re.compile(_N + r"\s+(?:new\s+|paying\s+)?(?:clients?|customers?|deals?|sales?)\s+(?:closed|signed|won)\b|" + _N + r"\s+(?:closes|closed deals?)\b|"
                          r"\b(?:closed|signed)\s+" + _N + r"\b", re.I)),
    ("conversations", re.compile(_N + r"\s+(?:real\s+)?(?:conversations?|convos?|replies)\b", re.I)),
    ("calls_made", re.compile(_N + r"\s+(?:cold\s+|warm\s+|sales\s+|phone\s+|outbound\s+)?(?:calls?|dials?)\b|\bcalled\s+" + _N + r"\b", re.I)),
    ("outreach", re.compile(_N + r"\s+(?:cold\s+|outreach\s+|new\s+)?(?:dms?|messages?|emails?|texts?|outreach(?:es)?|connection requests?)\b", re.I)),
]


def parse_report(text):
    """{field: number} from a typed check-in. Each phrase counts once (booked/held phrases are taken before plain 'calls')."""
    t, out = " " + str(text or "") + " ", {}
    for k, rx in CHAT_NUMS:
        for m in list(rx.finditer(t)):
            n = next((g for g in m.groups() if g), None)
            if n is None: continue
            out[k] = out.get(k, 0) + int(n)
        t = rx.sub(lambda m: " " * len(m.group(0)), t)
    return out


def from_chat(username, text):
    """Merge the numbers in a chat check-in into this week's check-in (fields not mentioned keep their value). None when no number was
    found or the numbers don't add up (held more than booked)."""
    got = parse_report(text)
    if not got: return None
    this = next(iter(history(username, 1)), None)
    this = this if this and this.get("week") == week_of() else {}
    data = {k: got.get(k, this.get(k)) for k in measured_fields(username, this) | got.keys()}
    data.update({"mood": (this or {}).get("mood") or 3, "blockers": (this or {}).get("blockers") or "", "cash": (this or {}).get("cash")})
    try: row = checkin(username, data)
    except ValueError: return None
    return {"saved": got, "row": row}


def respond(username):
    """P9 #32: what a check-in gets back: what moved, the one next action, the drill/asset for it and a plain, honest note (no hype)."""
    h = history(username, 2)
    cur = h[0] if h else {}
    prev = h[1] if len(h) > 1 else {}
    moved = [f"{k.replace('_', ' ')} {int(prev.get(k) or 0)} -> {int(cur.get(k) or 0)}" for k in CK_NUM if prev and int(cur.get(k) or 0) != int(prev.get(k) or 0)]
    na = next_action(username)
    # A24: the reply is about THIS check-in: the numbers just submitted, against the member's own targets, then the one next step
    tg = (targets(username).get("targets") or {}) if cur else {}
    LBL = (("outreach", "outreach"), ("conversations", "conversations"), ("booked", "calls booked"), ("shown", "calls held"), ("closed", "clients closed"))
    got = {k: int(cur.get(k) or 0) + (int(cur.get("calls_made") or 0) if k == "outreach" else 0) for k, _ in LBL}
    nums = ", ".join(f"{got[k]} {l}" + (f" (target {tg[k]})" if k in tg else "") for k, l in LBL if got[k] or k in tg)
    head = f"Logged for the week of {_d(cur.get('week'))}: {nums or 'no numbers yet'}." if cur else "Logged."
    if na.get("domain") == "keep": tail = " Every stage is on target this week."
    elif na.get("domain") in LBL_KEYS: tail = f" Next, one stage at a time: {na['action'].rstrip('.')}."
    else: tail = f" Separately, so the next plan fits: {na['action'].rstrip('.')}."
    return {"moved": moved or (["first check-in logged"] if not prev else ["no change from last week"]), "next": na, "note": head + tail,
            "submitted": _d(dt.datetime.fromtimestamp(cur["ts"], _tz()).date().isoformat()) if cur.get("ts") else None}


LBL_KEYS = ("outreach", "conversations", "booked", "shown", "closed")


def _tz():
    from zoneinfo import ZoneInfo
    try:
        from . import settings
        return ZoneInfo(str(settings.get("timezone") or "Europe/London"))
    except Exception: return ZoneInfo("Europe/London")


def _d(iso):
    try: d = dt.date.fromisoformat(str(iso)[:10]); return f"{d.day} {d.strftime('%b')}"
    except ValueError: return str(iso or "")


def nudge(username):
    """P9 #32: a missed week gets a gentle in-app nudge and a 'restart small' plan; no guilt, nothing sent."""
    wk = weeks_view(username, 2)
    if "record" not in wk[0]: return None
    p = profile(username) or {}
    channel = str(p.get("lead_gen") or "").split(",")[0].strip()
    steps = {
        "cold_calling": ("Count calls and answered calls", "Try one call first", "Save the exact objection you heard"),
        "dms": ("Log messages and replies", "Write one opener about a real observation", "Track which opener earns a reply"),
        "content": ("Record posts and enquiries", "Draft a demonstration of " + str(p.get("mechanism") or "your method"), "Save one audience question for next week"),
        "webinars": ("Count registrations and attendees", "Invite one person", "Ask what they want to practise"),
        "referrals": ("Count introductions", "Pick a past contact", "Describe who you can help"),
        "ads": ("Record spend and enquiries", "Review one ad", "Choose one change to test"),
    }
    restart = steps.get(channel, ("Log this week's numbers", "Set aside 15 minutes", "Check in next week"))
    return {"in_app": True, "sent": False, "text": f"No check-in yet this week. Log what you did, even if it's zero. Today's focus — {one_action(p)}.",
            "restart": list(restart)}
