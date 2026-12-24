"""Audit of 596beae5, items 6 and 7: questions about the member's own app state were answered from the course library, and the
chat's own history was invented.

"How many leads do I have?" -> "You don't have a number… [S4]" (3 leads existed). "What have you scheduled for me?" -> "(10 for $60k
at $6k each) [S3]". "How much AI budget is left?" -> "isn't tracked in the sources". "Has she paid?", "Is it live?", "What's blocking
it right now?" -> invented facts. "What time does it start for someone in New York?" -> "sources don't cover". "What sources did you
use?" -> the KB's S1-S5 instead of the research sources. "What did I ask you to remove?" -> "the fork in the road slide [S1]".

turn() runs before any planning. A question about my leads, schedules, queue, budget, payments, pages, this chat's work or what was
said in this chat is answered here from the database and this thread's own messages: no model, no library, no [S#] markers, no charge.
Every answer is read from stored state, so it is marked trusted for the action-claim guard."""
import json, re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import db

UK = ZoneInfo("Europe/London")
Q = lambda p: re.compile(p, re.I)
LEADS_Q = Q(r"\bhow many\s+(?:new\s+|open\s+|total\s+)?leads\s+(?:do i have|have i got|do we have|are there|are in|have come in|came in|did i get|have i had)\b"
            r"|\b(?:number|count) of my leads\b|\bdo i have any leads\b|\bhow many leads\s*\?\s*$")
QUEUE_Q = Q(r"\b(?:how many|what(?:'s| is)|anything)\b[^?\n]{0,40}\b(?:waiting for (?:my )?approval|in (?:my|the) (?:approval )?queue|pending (?:approvals?|drafts?))\b")
SCHED_Q = Q(r"\bwhat\b[^?\n]{0,30}\b(?:have you|did you|is|are|do i have)\b[^?\n]{0,30}\bscheduled\b|\bwhat(?:'s| is) scheduled\b|\bwhat (?:are )?my schedules\b")
BUDGET_Q = Q(r"\b(?:how much|how many|what(?:'s| is))\b[^?\n]{0,40}\b(?:ai\s+)?(?:budget|credits?|allowance)\b[^?\n]{0,30}\b(?:left|remaining|do i have|have i got)\b|\b(?:budget|credits?) (?:left|remaining)\b")
SPEND_Q = Q(r"\b(?:total|max(?:imum)?|most)\b[^?\n]{0,30}\bspend\b[^?\n]{0,40}\b(\d{1,3})\s*days?\b|\bspend\b[^?\n]{0,30}\bover\s+(\d{1,3})\s*days?\b")
PAID_Q = Q(r"\b(?:has|have|did)\s+(she|he|they|[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+)?)\s+(?:paid|pay|payed)\b")
LIVE_Q = Q(r"^\s*(?:is|are)\s+(?:it|that|this|they|my\s+[\w -]{2,40}?|the\s+[\w -]{2,40}?)\s+(?:live|online|published|up|public)\b(?:\s+yet)?\s*\??\s*$")
BLOCK_Q = Q(r"\bwhat(?:'s| is)\s+(?:blocking|holding (?:it |this |that )?up|stopping|in the way of)\b|\bwhy (?:isn't|hasn't|is it not|has it not)\s+(?:it|that|this)\b")
TZ_Q = Q(r"\bwhat time\b[^?\n]{0,60}\b(?:in|for (?:someone|people|a (?:person|client|patient)) in)\s+([A-Za-z][A-Za-z .'-]{2,30}?)\s*\??\s*$")
SRC_Q = Q(r"\bwhat sources did you use\b|\bwhich sources did you use\b|\bwhere did (?:you get (?:that|this|those)|that come from)\b|\bwhat (?:were|are) your sources\b")
RECALL_Q = Q(r"\bwhat did i (?:ask|tell|want) you to\s+([a-z]+(?:\s+out)?)\b|\bwhat (?:did|have) i (?:ask(?:ed)?|sa(?:y|id)|told?)\b[^?\n]{0,30}\b(?:so far|earlier|before|in this chat)\b")
CITIES = {"new york": "America/New_York", "nyc": "America/New_York", "boston": "America/New_York", "miami": "America/New_York", "toronto": "America/Toronto", "chicago": "America/Chicago",
          "texas": "America/Chicago", "denver": "America/Denver", "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles", "california": "America/Los_Angeles",
          "san francisco": "America/Los_Angeles", "seattle": "America/Los_Angeles", "vancouver": "America/Vancouver", "dublin": "Europe/Dublin", "paris": "Europe/Paris",
          "berlin": "Europe/Berlin", "madrid": "Europe/Madrid", "rome": "Europe/Rome", "amsterdam": "Europe/Amsterdam", "dubai": "Asia/Dubai", "mumbai": "Asia/Kolkata",
          "india": "Asia/Kolkata", "delhi": "Asia/Kolkata", "singapore": "Asia/Singapore", "hong kong": "Asia/Hong_Kong", "tokyo": "Asia/Tokyo", "sydney": "Australia/Sydney",
          "melbourne": "Australia/Melbourne", "auckland": "Pacific/Auckland", "johannesburg": "Africa/Johannesburg", "cape town": "Africa/Johannesburg", "lagos": "Africa/Lagos"}
_VERBS = {"remove": r"remov\w*|take\s+out|took\s+out|delet\w*|drop(?:ped)?|cut|get rid of|strip\w*", "add": r"add\w*|includ\w*|put\s+in|mention\w*", "change": r"chang\w*|swap\w*|replac\w*|updat\w*",
          "shorten": r"shorten\w*|shorter|trim\w*|cut\s+down", "write": r"writ\w*|draft\w*", "make": r"mak\w*|build\w*|creat\w*"}


def _msgs(tid, role=None, before=None, limit=60):
    if not tid: return []
    try:
        rows = db.q("SELECT id, role, text, meta FROM messages WHERE thread_id=? ORDER BY id DESC LIMIT ?", (tid, limit))
    except Exception: return []
    out = []
    for r in rows:
        if role and r["role"] != role: continue
        if before and r["id"] >= before: continue
        try: r["meta"] = json.loads(r["meta"] or "{}")
        except Exception: r["meta"] = {}
        from . import member_context
        if not member_context.same_client(r["meta"], member_context.FOR_CLIENT.get()) or not member_context.usable_message(r["meta"]): continue
        out.append(r)
    return out

def _cards(tid, before=None):
    for m in _msgs(tid, "assistant", before):
        for e in reversed(m["meta"].get("events") or []):
            if isinstance(e, dict) and e.get("t") == "card": yield e

def _money(v, cur="£"):
    v = float(v); return f"{cur}{v:,.0f}" if v == int(v) else f"{cur}{v:,.2f}"

def _fmt(ts, tz=UK): return datetime.fromtimestamp(ts, tz).strftime("%A %d %B at %H:%M")


# ------------------------------------------------------------------------------------------------ the answers
def leads_answer(user, text=""):
    from . import member_context
    if member_context.FOR_CLIENT.get():
        return "I can't verify a lead count for this client from the shared workspace list. Select their CRM or share a filtered export."
    if user.get("role") not in ("owner", "coach", "closer", "setter"):
        return "Ask your workspace owner for access to lead reports."
    w = "COALESCE(status,'') NOT IN ('archived_demo', 'suggested')"
    if user.get("role") == "setter": w += " AND (status NOT LIKE 'routed:%' OR status LIKE 'routed:setter%')"
    if user.get("role") == "closer": w += " AND status LIKE 'routed:closer%'"
    period = re.search(r"\b(today|yesterday|last week|this week|last (?:7|30) days)\b", text, re.I)
    if period:
        day = datetime.now(UK).replace(hour=0, minute=0, second=0, microsecond=0)
        label = period[0].lower()
        start = end = day
        if "week" in label:
            start = day - timedelta(days=day.weekday() + (7 if label == "last week" else 0))
            end = start + timedelta(days=7)
        elif label == "yesterday": start = day - timedelta(days=1)
        else:
            end = day + timedelta(days=1)
            start = end - timedelta(days=int(label.split()[1]) if label.startswith("last") else 1)
        n = db.q(f"SELECT COUNT(*) n FROM leads WHERE {w} AND created>=? AND created<?",
                 (start.timestamp(), end.timestamp()), one=True)["n"]
        return f"You have {n} new lead{'s' if n != 1 else ''} recorded in this workspace for {label} (UK time)."
    if re.search(r"\b(?:since|between|last|this month|in \d+|in the past|from|for|during|yesterday|ago)\b", text, re.I):
        return "Which date range and lead source should I check? The all-time workspace total wouldn't answer that."
    n = db.q(f"SELECT COUNT(*) n FROM leads WHERE {w}", one=True)["n"]
    if not n: return "You have 0 leads in this workspace right now."
    rows = db.q(f"SELECT name, created FROM leads WHERE {w} ORDER BY id DESC LIMIT 5")
    return (f"You have {n} lead{'s' if n != 1 else ''} in this workspace. " + ("The newest: " if n > 1 else "That is ")
            + ", ".join(str(r["name"] or "unnamed") for r in rows) + ("." if n <= 5 else f", and {n - 5} more.") + " Open Leads to see them all.")

def queue_answer(user):
    rows = db.q("SELECT kind, recipient, subject FROM queue WHERE status='pending' ORDER BY id DESC LIMIT 6")
    n = db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True)["n"]
    held = db.q("SELECT COUNT(*) n FROM queue WHERE status='blocked_guardrail'", one=True)["n"]
    if not n and not held: return "Nothing is waiting for your approval right now."
    out = f"{n} item{'s are' if n != 1 else ' is'} waiting for your approval" + (f", and {held} more {'are' if held != 1 else 'is'} held by the copy rules" if held else "") + "."
    if rows: out += " Newest: " + "; ".join(f"{r['kind']}" + (f" to {r['recipient']}" if str(r["recipient"] or "").strip() else "") for r in rows[:5]) + "."
    return out + " Nothing goes out until you tap Approve on it."

def schedules_answer(user):
    from . import agent_schedules as AS
    xs = AS.items(user["username"])
    if not xs: return "Nothing is scheduled for you right now. Say something like 'every Monday at 9am send me my numbers' and I'll set it up."
    lines = []
    for s in xs[-10:]:
        st = "paused" if not s.get("active") else ("next run " + _fmt(s["next_run"])) if s.get("next_run") else "no run planned"
        lines.append(f"- **{s['title']}**: {AS.label(s).replace(' (UK time)', '')}, {st}")
    return f"You have {len(xs)} schedule{'s' if len(xs) != 1 else ''} (UK time), all delivered here in the app:\n" + "\n".join(lines)

def budget_answer(user):
    from . import credits
    try: b = credits.balance()
    except Exception: b = {}
    if b.get("charged"):
        left = b.get("available", b.get("balance"))
        return (f"You have {float(left or 0):,.0f} credits available" + (f" of a {float(b['allowance']):,.0f} monthly allowance" if b.get("allowance") else "")
                + ". The Credits page shows what each action costs and your history.")
    try:
        from . import ai_ledger
        st = ai_ledger.budget_status() or {}
        cap, spent = st.get("cap_usd"), st.get("spent_usd")
        if st.get("health") in ("ledger_missing",) or cap is None: raise KeyError
        return f"AI budget: ${float(cap) - float(spent or 0):,.2f} left of a ${float(cap):,.2f} cap (${float(spent or 0):,.2f} used). This workspace isn't charged credits."
    except Exception:
        return "This workspace isn't charged credits, and no AI spending cap is set on it, so there is no balance to run down. The owner console shows AI usage."

def _daily_budget(tid, before):
    """(amount, symbol, where it came from) for the ad budget this chat is about: the newest launch card, else the member's own words."""
    for e in _cards(tid, before):
        for d in (e, e.get("action") or {}, (e.get("action") or {}).get("payload") or {}, e.get("spec") or {}, e.get("preview") or {}):
            for k in ("daily", "daily_budget", "budget_daily", "daily_gbp"):
                try:
                    if d.get(k) not in (None, "", 0): return float(d[k]), str(d.get("currency_symbol") or "£"), "the launch card in this chat"
                except (TypeError, ValueError, AttributeError): pass
    for m in _msgs(tid, "user", before):
        mm = re.search(r"([£$€])\s?(\d+(?:\.\d{1,2})?)\s*(?:/|per|a|each)\s*day\b", m["text"] or "", re.I)
        if mm: return float(mm.group(2)), mm.group(1), "the budget you typed in this chat"
    return None

def spend_answer(tid, before, days):
    got = _daily_budget(tid, before)
    if not got: return "There's no daily ad budget set in this chat yet, so I can't work out a maximum. Tell me the daily budget (for example £5 a day) and I'll do the sum."
    amt, sym, src = got
    return (f"At {_money(amt, sym)} a day the most it can spend over {days} days is {_money(amt * days, sym)} ({_money(amt, sym)} x {days}), using {src}. "
            "Nothing is spent until you approve a launch, and it stops at that daily cap.")

def _named_lead(tid, before, who=None):
    names = [r["name"] for r in db.q("SELECT name FROM leads WHERE COALESCE(name,'')<>'' ORDER BY id DESC LIMIT 400")]
    if who and who.lower() not in ("she", "he", "they"):
        return next((n for n in names if n.lower() == who.lower() or n.lower().split()[0] == who.lower()), None) or who
    for m in _msgs(tid, None, before):
        low = (m["text"] or "").lower()
        hit = [n for n in names if n and n.lower() in low]
        if hit: return max(hit, key=lambda n: low.rfind(n.lower()))
    return None

def paid_answer(tid, before, who):
    name = _named_lead(tid, before, who)
    if not name: return "I can't tell who you mean. Say their name (for example 'has Jane Smith paid?') and I'll check what is recorded."
    paid = []
    for sql in ("SELECT amount, created FROM payments WHERE lower(customer)=lower(?) OR lower(name)=lower(?) ORDER BY created DESC LIMIT 3",
                "SELECT amount, created FROM deals WHERE lower(name)=lower(?) AND lower(COALESCE(stage,''))='won' ORDER BY created DESC LIMIT 3"):
        try: paid += db.q(sql, (name,) * sql.count("?"))
        except Exception: continue
    if paid: return f"Yes: a payment from {name} is recorded here ({len(paid)} on record). Open Payments for the detail."
    try:
        from . import exec_hub as hub
        hub.load_areas(); stripe = hub.connected("stripe_pay")
    except Exception: stripe = False
    return (f"No payment from {name} is recorded in this workspace. " + ("Stripe is connected, so a payment would show here once it lands." if stripe
            else "Stripe isn't connected, so I can only see payments you record here; I can't see your bank or card processor."))

def _thread_site(tid, user):
    from . import sites
    try:
        for s in sites.mine(user)[:60]:
            if sites._meta(s["slug"]).get("thread_id") == tid: return s
        return sites.latest(user, None)
    except Exception: return None

def live_answer(tid, before, user):
    from . import sites, exec_hub as hub
    s = _thread_site(tid, user)
    if not s: return "There's no page in this chat to check, and you have no pages of your own yet, so nothing is live."
    m = sites._meta(s["slug"]); url = (m.get("published") or {}).get("url") if sites.is_live(m) else None
    if url: return f"Yes: '{s['title']}' is live at {url}"
    try: wait = [a for a in hub.recent("hosted_site", 30) if a["status"] == "awaiting" and (a.get("payload") or {}).get("slug") == s["slug"]]
    except Exception: wait = []
    if wait: return f"No: '{s['title']}' is a private draft. Publishing is waiting for the workspace owner's tap on its approval card, so nobody outside the workspace can open it yet."
    return f"No: '{s['title']}' is a private draft that only your workspace can open. Say 'publish it' and I'll put it on an approval card."

def blocking_answer(tid, before, user):
    from . import exec_hub as hub
    waits, fails = [], []
    for e in _cards(tid, before):
        if e.get("kind") != "ex_action": continue
        a = hub.public((e.get("action") or {}).get("id") or "") or {}
        if a.get("status") == "awaiting": waits.append(a)
        elif a.get("status") == "failed": fails.append(a)
    if waits:
        return ("It is waiting for approval: " + "; ".join((a.get("summary") or {}).get("text", a["op"])[:140] for a in waits[:3])
                + ". Nothing moves until the workspace owner taps Approve on " + ("that card." if len(waits) == 1 else "those cards."))
    if fails:
        e = fails[0].get("error") if isinstance(fails[0].get("error"), dict) else {}
        return f"The last step stopped: {e.get('message') or 'it did not finish'} {e.get('fix') or ''}".strip()
    s = _thread_site(tid, user) if tid else None
    if s:
        from . import sites
        if not sites.is_live(sites._meta(s["slug"])):
            try: sites.pre_publish_check(s["slug"], user)
            except ValueError as ex: return f"'{s['title']}' can't go live yet: {ex}"
            return f"Nothing is blocking '{s['title']}': it is a finished private draft. It goes live when you say 'publish it' and the owner taps Approve."
    n = db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True)["n"]
    return ("Nothing in this chat is blocked. " + (f"{n} item{'s are' if n != 1 else ' is'} waiting in your approval queue." if n else "Your approval queue is empty.")
            + " Tell me which piece you mean and I'll check it.")

def _event_time(tid, before, user):
    """(datetime in UK time, what it is) for the thing this chat is about: a webinar page's date, a booking card, a time said in the chat."""
    for e in _cards(tid, before):
        if e.get("kind") == "ex_action" and (e.get("action") or {}).get("area") == "booking":
            try: return datetime.fromisoformat(str(((e["action"].get("payload") or {}).get("start")))).astimezone(UK), "the call"
            except Exception: pass
        if e.get("kind") == "site" and ((e.get("site") or {}).get("when") or {}).get("iso"):
            try: return datetime.fromisoformat(e["site"]["when"]["iso"]).astimezone(UK), "the live session"
            except Exception: pass
    for m in _msgs(tid, None, before):
        mm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b(?:\s*(?:uk|gmt|bst|london)(?:\s+time)?)?", m["text"] or "", re.I)
        if mm:
            hh = int(mm.group(1)) % 12 + (12 if mm.group(3).lower() == "pm" else 0)
            return datetime.now(UK).replace(hour=hh, minute=int(mm.group(2) or 0), second=0, microsecond=0), "it"
    return None

NOW_IN = re.compile(r"^\W*(?:what(?:'s|\s+is|s)?\s+(?:the\s+)?(?:current\s+)?time(?:\s+is\s+it)?|what\s+time\s+is\s+it)(?:\s+(?:right\s+)?now)?\s+in\s+([a-z][a-z .'-]{1,40}?)(?:\s+(?:right\s+)?now)?\W*$", re.I)


def now_answer(text):
    """Live 300 (b03ed11a): "what time is it in new york" was answered by the model with a made-up time. The clock is read, never guessed."""
    m = NOW_IN.match(text or "")
    if not m: return None
    place = m.group(1).strip()
    key = re.sub(r"[^a-z ]", "", place.lower()).strip()
    zone = CITIES.get(key) or CITIES.get(key.replace("city", "").strip())
    if not zone and len(key.split()) > 3: return None   # "what time is it in the UK for my webinar" is not a bare clock question
    if not zone: return f"I don't have a time zone for {place.title()}, so I won't guess the time. Give me a major city nearby (for example New York, Dubai or Sydney)."
    there = datetime.now(ZoneInfo(zone))
    return f"It's {there.strftime('%I:%M %p').lstrip('0')} in {place.title()} right now ({there.strftime('%A %d %B')}, {there.tzname()}). This cost nothing."


def tz_answer(tid, before, user, place):
    key = re.sub(r"[^a-z ]", "", place.lower()).strip()
    zone = CITIES.get(key) or CITIES.get(key.replace("city", "").strip())
    if not zone: return f"I don't have a time zone for {place.strip()}. Give me a major city nearby (for example New York, Dubai or Sydney) and I'll convert it."
    got = _event_time(tid, before, user)
    if not got: return "There's no start time in this chat yet, so there is nothing to convert. Tell me the UK time (for example 7pm) and I'll give you the local time."
    when, what = got; there = when.astimezone(ZoneInfo(zone))
    f = lambda d: d.strftime("%I:%M%p").lstrip("0").lower().replace(":00", "")
    day = "" if there.date() == when.date() else (" the next day" if there.date() > when.date() else " the day before")
    return f"{f(when)} UK time is {f(there)}{day} in {place.strip().title()}. ({what[:1].upper() + what[1:]} is set in UK time; the difference is worked out for that date, so daylight saving is already counted.)"

def sources_answer(tid, before):
    for m in _msgs(tid, "assistant", before):
        evs = [e for e in (m["meta"].get("events") or []) if isinstance(e, dict)]
        research = [e for e in evs if e.get("t") == "card" and e.get("kind") in ("research", "browse", "web", "web_sources", "research_sources")]
        srcs = [e for e in evs if e.get("t") == "card" and e.get("kind") == "sources"]
        items = []
        for e in research + srcs:
            for it in (e.get("items") or e.get("sources") or e.get("results") or []):
                if isinstance(it, dict): items.append(it)
        if not items: continue
        web = [it for it in items if str(it.get("url") or "").startswith("http")]
        use = web or items
        lines = [f"- {str(it.get('title') or it.get('name') or it.get('label') or 'source')[:90]}" + (f" ({it['url']})" if str(it.get("url") or "").startswith("http") else "") for it in use[:8]]
        kind = "web pages I read" if web else "items from your library"
        return f"For my last answer I used {len(use)} {kind}:\n" + "\n".join(lines) + "\nI only used what those say."
    return "My last answer in this chat didn't use any outside sources: it came from what you told me and your saved profile."

def recall_answer(tid, before, verb):
    users = _msgs(tid, "user", before)
    if not users: return "This is the start of our chat, so you haven't asked me for anything here yet."
    fam = next((k for k, rx in _VERBS.items() if verb and re.fullmatch(rx, verb.strip(), re.I)), None) or (verb or "").strip().lower() or None
    if fam:
        rx = re.compile(r"\b(?:" + _VERBS.get(fam, re.escape(fam) + r"\w*") + r")\b\s*(?:the\s+|that\s+|my\s+|any\s+|all\s+)?(.{2,80}?)(?:\s+(?:line|bit|part|section|sentence|paragraph|details?|info(?:rmation)?|mention))?\s*(?:[.!?,;]|$| and | but | then )", re.I)
        hits = []
        for m in users:   # newest first
            mm = rx.search(m["text"] or "")
            if mm: hits.append((re.sub(r"\s+", " ", mm.group(1)).strip(" .,'\""), (m["text"] or "").strip()))
        if not hits: return f"You haven't asked me to {fam} anything in this chat."
        obj, said = hits[0]
        out = f"You asked me to {fam} {('the ' + obj) if not re.match(r'(?:the|that|my|all|any)\b', obj, re.I) else obj}. Your words: \"{said[:200]}\""
        if len(hits) > 1: out += f" Earlier you also asked me to {fam}: " + "; ".join(f"\"{h[1][:80]}\"" for h in hits[1:4]) + "."
        return out
    lines = [f"{i}. \"{(m['text'] or '').strip()[:120]}\"" for i, m in enumerate(reversed(users[:12]), 1)]
    return "In this chat you asked me, in order:\n" + "\n".join(lines)


# ------------------------------------------------------------------------------------------------ the route
def _asset_status(tid, before, user, kind):
    """Inspect only jobs attached to this conversation for this exact workspace, user and client."""
    from . import creative_jobs as jobs, member_context, config
    from pathlib import Path
    rows = jobs._view()
    for card in _cards(tid, before):
        if card.get("kind") != "creative": continue
        jid = (card.get("job") or {}).get("id")
        job = rows.get(jid) or {}
        if not job or job.get("tenant") != jobs._tenant_id() or job.get("user") != user.get("username"): continue
        if (job.get("for_client") or None) != (member_context.FOR_CLIENT.get() or None): continue
        if kind == "video" and job.get("kind") not in ("video", "presenter"): continue
        if kind == "image" and job.get("kind") != "image": continue
        if job.get("status") in ("running", "queued", "pending", "rendering"):
            return "The latest matching ad in this chat is still processing. Check its progress on the card."
        name = job.get("file")
        if job.get("status") == "done" and not job.get("undeliverable") and name and Path(name).name == name:
            path = config.DATA_DIR / "creatives" / "files" / name
            if not path.is_symlink() and path.is_file() and path.stat().st_size > 0:
                return "The finished file is available. Open the latest matching ad card in this chat to download it."
        return "I couldn't confirm a finished file for the latest ad. Check the render card before trying again."
    return "I couldn't find a matching ad in this chat. Open the conversation with the render card and ask there."


def _email_status(tid, before, user):
    # Use the database result, never delivery wording from an earlier reply or a practice approval.
    for card in _cards(tid, before):
        action = card.get("action") or {}
        if card.get("kind") != "ex_action" or action.get("area") != "email_send": continue
        row = db.q("SELECT status,mode FROM ex_actions WHERE id=? AND thread_id=? AND by=? "
                   "AND area='email_send' AND op='send'", (action.get("id"), tid, user.get("username")), one=True)
        if not row: continue
        if row["mode"] != "live": return "This was a practice email. No message went out."
        if row["status"] == "awaiting": return "The email is waiting for your approval. It hasn't gone out."
        if row["status"] == "done": return "The send was accepted. I can't confirm inbox delivery from that alone."
        break
    return "I couldn't verify a send in this chat. Check Approvals and the Sent folder before trying again."


def answer(text, tid, user, before=None):
    """-> (kind, answer text) for a question about app state or this chat's own history, else None."""
    t = (text or "").strip()
    if not t or len(t) > 240 or "[Attached " in t or "\n" in t.strip(): return None
    if re.fullmatch(r"(?:please )?(?:show|list|check)(?: me)? (?:my|our) leads[?.!]*", t, re.I):
        return "leads", leads_answer(user, t)
    asset = re.fullmatch(r"(?:is|are) (?:my|our|the|this) (?:latest |last )?(video|image|ad|creative)(?: ad)?s? (?:ready|finished|done)(?: yet)?[?.!]*", t, re.I)
    if asset:
        return "asset", _asset_status(tid, before, user, asset[1].lower())
    if re.fullmatch(r"(?:(?:did|has) (?:the|my|our) email (?:go out|gone out|send|been sent)|was (?:my|the) email sent|did you send (?:the|my) email)[?.!]*", t, re.I):
        return "email", _email_status(tid, before, user)
    if not (t.endswith("?") or re.match(r"(?i)\s*(?:how many|how much|what|which|is|are|has|have|did|why|where)\b", t)): return None
    m = RECALL_Q.search(t)
    if m and tid: return "recall", recall_answer(tid, before, m.group(1) if m.lastindex else None)
    if SRC_Q.search(t) and tid: return "sources", sources_answer(tid, before)
    if LEADS_Q.search(t) and not re.search(r"\bcrm\b", t, re.I): return "leads", leads_answer(user, t)
    if SCHED_Q.search(t): return "schedules", schedules_answer(user)
    if BUDGET_Q.search(t) and not re.search(r"\bad(?:s|vert\w*)?\s+budget\b|\bbudget for (?:my |the )?ads?\b", t, re.I): return "budget", budget_answer(user)
    m = SPEND_Q.search(t)
    if m and tid: return "spend", spend_answer(tid, before, int(m.group(1) or m.group(2)))
    if QUEUE_Q.search(t): return "queue", queue_answer(user)
    m = PAID_Q.search(t)
    if m: return "paid", paid_answer(tid, before, m.group(1))
    m = TZ_Q.search(t)
    if m and tid and re.sub(r"[^a-z ]", "", m.group(1).lower()).strip() in CITIES: return "timezone", tz_answer(tid, before, user, m.group(1))
    if LIVE_Q.match(t): return "live", live_answer(tid, before, user)
    from . import ask_shape   # v6 P1-3: "review my sales script: ... what's stopping you from scaling?" is their copy, not a question about this chat
    if BLOCK_Q.search(t) and tid and not ask_shape.review_paste(t) and not ask_shape.split_paste(t)[1] and not ask_shape.written(t): return "blocking", blocking_answer(tid, before, user)
    return None

def turn(turn_, text, user, tid):
    """Answer from state and finish the turn's talking (the caller calls turn.finish()). -> True when it answered."""
    got = answer(text, tid, user, before=getattr(turn_, "mid", None))
    if not got: return False
    kind, text_out = got
    from . import action_claims
    from . import turn_evidence
    turn_evidence.record("state_answer", "ok", text_out)
    action_claims.vouch(turn_, text_out)
    turn_.emit({"t": "plan", "how": "state", "tools": []})
    turn_.step("s1", label="Checked your workspace" if kind not in ("recall", "sources", "timezone", "spend") else "Checked this chat", tool="state_answer", status="done", detail=kind)
    turn_.say(re.sub(r"\s*\[S\d+\]", "", text_out))
    return True
