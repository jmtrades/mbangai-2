"""Schedules made from chat ("every Monday send me my numbers summary"). IN-APP ONLY: each run posts into the schedule's own chat
thread and drops a notification on the bell. Nothing is emailed, texted or posted anywhere. Stored per workspace (agent_memory.scope_dir),
so a buyer's schedules live beside that buyer's own database. The ticker walks the owner databases and each active client workspace."""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import json, os, re, threading, time, uuid, traceback, contextvars
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import agent_memory, db

TZ = ZoneInfo("Europe/London")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SCHEDULE = re.compile(r"\b(?:every|each)\s+(?:day|weekday|morning|evening|week|month|" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)\b|\b(?:daily|weekly|monthly)\s+(?:[\w-]+\s+){0,2}(?:summary|report|digest|reminder|check[- ]?ins?|numbers)\b|"
                      r"\b(?:" + "|".join(DAYS) + r")\s+(?:accountability\s+)?check[- ]?ins?\b|"
                      r"\b(?:remind me|send me|give me|show me|email me|text me)\b[^.?!\n]{0,60}\b(?:every|each|daily|weekly|monthly|weekdays)\b|"
                      r"^\s*(?:on\s+)?(?:weekdays|daily|weekly|monthly|mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays)\b[^.?!\n]{0,40}\b(?:remind me|send me|give me|show me)\b", re.I)
VERB = re.compile(r"\b(?:send|give|show|remind|email|text|make|write|run|post|create|build|schedule|draft|check|review|summari[sz]e|report|set(?: up)?|start|turn on)\b", re.I)
# next-da246 F-26: "set / schedule / send me a weekly report" is the built-in Monday report (no AI, 0 credits), never a chat prompt
WEEKLY_REPORT = re.compile(r"\b(?:weekly|monday|every week(?:'s)?)\s+(?:[\w-]+\s+){0,2}(?:report|update|review|recap)\b|\breport\s+(?:every|each)\s+(?:week|monday)\b", re.I)
QUOTED = re.compile(r"['\"\u201c\u2018][^'\"\u201d\u2019]{30,}['\"\u201d\u2019]", re.S)
LIST = re.compile(r"^\s*(?:show|list|what are|see)\s+(?:me\s+)?(?:my\s+|all\s+(?:my\s+)?)?(?:schedules|scheduled (?:reports|messages|things)|recurring (?:reports|messages)|reminders)\b", re.I)
OUTSIDE = re.compile(r"\b(?:email|e-mail|text|sms|whatsapp|telegram|slack|dm)\s+(?:me|it|them)\b|\bto my (?:inbox|phone|email)\b", re.I)

def _file(user): return agent_memory.scope_dir("schedules") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60] + ".json")
def items(user):
    try: return json.loads(_file(user).read_text())
    except Exception: return []
def _save(user, xs):   # agentichard: atomic replace, so a crash or a concurrent reader never sees a half-written schedule file
    f = _file(user); tmp = f.with_name(f".{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(xs, indent=1, default=str)); os.replace(tmp, f)

# grokparity2-v1: one-off reminders/tasks ("remind me tomorrow at 3pm to call Sam", "in 2 hours remind me to stretch",
# "on Friday at 10am give me 3 hook ideas"). Same in-app delivery as the recurring ones; the schedule switches itself off after it runs.
# bot-fix N-2: calendar dates and monthly ordinals. "on 15 December at 5pm" / "December 15th" / "the last day of February" are one-off dates;
# "the 15th of each month", "every month on the 3rd", "the last Friday of the month", "the first Monday of every month" are monthly cadences.
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATE_NC = (r"(?:on\s+)?(?:the\s+)?last\s+day\s+of\s+" + _MON + r"\b|(?:on\s+)?(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON + r"\b|"
            r"(?:on\s+)?" + _MON + r"\s+\d{1,2}(?:st|nd|rd|th)?\b(?!\s*(?:am|pm|[:.]\d))")
DATE = re.compile(r"\blast\s+day\s+of\s+(" + _MON + r")\b|\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + _MON + r")\b|\b(" + _MON + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\s*(?:am|pm|[:.]\d))", re.I)
_OF_MONTH = r"\s+(?:day\s+)?of\s+(?:each|every|the)\s+month\b"
NTH_DOM = re.compile(r"\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)" + _OF_MONTH + r"|\b(?:every|each)\s+month\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b|\bmonthly\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
_WK = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": -1}
NTH_DOW = re.compile(r"\b(?:on\s+)?(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|last)\s+(" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)" + _OF_MONTH, re.I)

def _month_no(w): return [m[:3] for m in MONTHS].index(w.lower()[:3]) + 1

def date_in(low, now_dt):
    """The calendar day a one-off names ("15 December", "December 15th", "the last day of February"), the next one from today, or None.
    A day that doesn't exist ("30 February") is None."""
    import calendar
    dm = DATE.search(low)
    if not dm: return None
    if dm.group(1): mo = _month_no(dm.group(1)); dd = None
    elif dm.group(3): mo, dd = _month_no(dm.group(3)), int(dm.group(2))
    else: mo, dd = _month_no(dm.group(4)), int(dm.group(5))
    for y in (now_dt.year, now_dt.year + 1):
        last = calendar.monthrange(y, mo)[1]
        d = last if dd is None else dd
        if not 1 <= d <= last: continue
        c = now_dt.replace(year=y, month=mo, day=d)
        if c.date() >= now_dt.date(): return c
    return None

_WHEN = (r"(?:" + _DATE_NC + r"|in\s+(?:an?|\d{1,3})\s*(?:min(?:ute)?s?|hours?|hrs?|days?)\b|tomorrow(?:\s+(?:morning|afternoon|evening|night))?|tonight|later today|this (?:afternoon|evening)|"
         r"(?:on\s+|next\s+)?(?:" + "|".join(DAYS) + r")\b|(?:today\s+)?at\s+\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?\b|\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)\b)")
ONCE = re.compile(r"\bremind me\b|^\s*(?:" + _WHEN + r")[^.?!\n]{0,40}\b(?:send me|give me|show me|tell me|remind me|run|check)\b", re.I)
ONCE_WHEN = re.compile(_WHEN, re.I)

def once_at(t, now=None):
    """The moment a one-off request names, or None."""
    low = t.lower(); now_dt = datetime.fromtimestamp(now or time.time(), TZ)
    m = re.search(r"\bin\s+(an?|\d{1,3})\s*(min(?:ute)?s?|hours?|hrs?|days?)\b", low)
    if m:
        n = 1 if m.group(1) in ("a", "an") else int(m.group(1)); u = m.group(2)[0]
        d = timedelta(minutes=n) if u == "m" else timedelta(hours=n) if u == "h" else timedelta(days=n)
        return (now_dt + d).replace(second=0, microsecond=0).timestamp() if timedelta(minutes=1) <= d <= timedelta(days=60) else None
    day = date_in(low, now_dt)
    if day is not None: pass
    elif DATE.search(low): return None   # a date that does not exist (30 February) is never moved to another day
    elif "tomorrow" in low: day = now_dt + timedelta(days=1)
    elif re.search(r"\btonight\b|later today|this (?:afternoon|evening)|\btoday\b", low): day = now_dt
    else:
        dm = re.search(r"\b(" + "|".join(DAYS) + r")\b", low)
        if dm:
            ahead = (DAYS.index(dm.group(1)) - now_dt.weekday()) % 7 or 7
            day = now_dt + timedelta(days=ahead)
    tm = re.search(r"\bat\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b", low) or re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b", low)
    if not tm and not day: return None
    if tm:
        hh = int(tm.group(1)) % 24; mm = int(tm.group(2) or 0) % 60
        if tm.group(3) == "pm" and hh < 12: hh += 12
        if tm.group(3) == "am" and hh == 12: hh = 0
        if not tm.group(3) and 1 <= hh <= 7: hh += 12   # "at 3" = 15:00
    else:
        hh, mm = (20, 0) if re.search(r"tonight|evening|night", low) else (15, 0) if "afternoon" in low else (9, 0)
    c = (day or now_dt).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if c <= now_dt:
        if day is None or day.date() == now_dt.date() and "tomorrow" not in low and not re.search(r"\btoday\b|tonight|later today|this ", low): c += timedelta(days=1)
        else: return None
    return c.timestamp()

def parse_once(t, now=None):
    if not ONCE.search(t) or not ONCE_WHEN.search(t) or SCHEDULE.search(t) or LAST_DOM.search(t) or NTH_DOM.search(t) or NTH_DOW.search(t): return None   # "the last day of the month" recurs: never a one-off
    if t.endswith("?") and not re.match(r"(?i)\s*(?:can|could|will|would) you\b", t): return None
    at = once_at(t, now)
    if not at: return None
    what = re.split(r"\b(?:send me|give me|show me|remind me(?: to)?|tell me|text me|email me)\b", t, maxsplit=1, flags=re.I)
    body = what[1] if len(what) > 1 else t
    body = ONCE_WHEN.sub(" ", body); body = re.sub(r"^\s*(?:to|that|about)\b|\bplease\b", " ", body, flags=re.I)
    body = re.sub(r"\s+", " ", body).strip(" ,.:;-")
    if not body or len(body) < 3: return None
    reminder = bool(re.search(r"\bremind me\b", t, re.I))
    dt = datetime.fromtimestamp(at, TZ)
    return {"freq": "once", "at": at, "dow": dt.weekday(), "dom": dt.day, "hour": dt.hour, "minute": dt.minute, "kind": "reminder" if reminder else "prompt",
            "title": (("Reminder: " + body) if reminder else body[:1].upper() + body[1:])[:70], "prompt": body, "outside_asked": bool(OUTSIDE.search(t))}

# RESUME_f630ce8f LB-04 (wrong tool): "Review my Facebook ad: ... every evening ..." is a review of pasted copy; a cadence inside the
# pasted part ("every evening", "each week") is content. Only the instruction before the colon / first line break is read for a schedule.
PASTE_HEAD = re.compile(r"^\s*(?:please\s+)?(?:can you\s+)?(?:review|critique|score|rate|grade|rewrite|improve|fix|check|analy[sz]e|audit|tighten|edit|proofread|roast|feedback on)\b[^:\n]{0,140}[:\n]", re.I)

_DAY = r"(?:" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)s?"
DAY_LIST = re.compile(r"\b(?:(?:on|every|each)\s+)?" + _DAY + r"(?:\s*(?:,\s*(?:and\s+)?|/|&|\+|\band\b)\s*(?:(?:on|every|each)\s+)?" + _DAY + r")+\b", re.I)
LAST_DOM = re.compile(r"\b(?:on\s+)?(?:the\s+)?last\s+day\s+of\s+(?:each|every|the)\s+month\b", re.I)

# 14 Dec (live hunt): "They post every day and nobody enquires" made a daily job. A sentence that opens with who does something
# (they / we / I / my clients ...) and asks for nothing describes a situation: it is not a request for me to run anything.
STATEMENT = re.compile(r"^\s*(?:(?:and|but|so|well|honestly|currently|right now|at the moment)[,\s]+)*(?:they|he|she|we|i|people|nobody|no one|everyone|everybody|someone|"
                       r"(?:my|our|their|his|her|the|these|those|most|some|all)\s+(?:[\w-]+\s+){0,3}?(?:clients?|customers?|leads?|prospects?|students?|members?|team|staff|"
                       r"followers?|audience|competitors?|coach(?:es)?|people|guys|business|company))\b(?!\s*[,:])", re.I)
ASKS_ME = re.compile(r"\b(?:send|give|show|tell|remind|email|e-mail|text|message|dm|ping|notify|brief|update|get)\s+me\b|\bfor me\b|\bplease\b|\b(?:can|could|will|would)\s+you\b|"
                     r"\b(?:i|we)(?:'d| would)\s+(?:like|love)\b|\b(?:i|we)\s+(?:want|need)\b|\bschedule\b|\bset\s+(?:it\s+|this\s+|that\s+)?up\b|\bautomat\w*|\bremind\b|"
                     r"\bmy\s+(?:numbers|kpis?|metrics|report|summary|digest|pulse|scorecard)\b", re.I)

def parse(text):
    """Cadence + what to run. Returns None when it isn't a schedule request, and {"error": plain reason} (no 'freq', nothing to
    store: create() refuses it) when it is one but names a time that doesn't exist, e.g. "daily at 25:00"."""
    t = (text or "").strip()
    ph = PASTE_HEAD.match(t)
    if ph: t = ph.group(0).rstrip(":\n ").strip()
    scan = QUOTED.sub(" ", t)
    if len(t) < 300:
        o = parse_once(scan)
        if o: return o   # pasted copy/transcripts in quotes ("...we check in every Friday...") is content, not a cadence
    from . import lead_followups as LF
    if LF.days(scan) is not None and not re.search(r"\b(?:numbers?|kpis?|metrics|stats|scorecard|summary|check[- ]?ins?|accountab\w*|remind me|report)\b", scan, re.I):
        return LF.parsed(scan)   # 'follow up with my leads who haven't replied in 3 days': a daily job drafting into the approval queue
    last_dom = bool(LAST_DOM.search(scan))   # round on 53d72055, C-6: "on the last day of the month" is itself a monthly cadence
    if not (SCHEDULE.search(scan) or last_dom) or not VERB.search(scan): return None
    if STATEMENT.match(scan) and not ASKS_ME.search(scan): return None
    if re.search(r"\b(?:template|checklist|format|sheet|form|worksheet)\b", scan, re.I) and re.search(r"\b(?:i|we)\s+(?:can|could|will|would|should)?\s*(?:fill|use|complete|update|tick|go through)\b", scan, re.I):
        return None   # fix4 hunt: "a weekly report template I can fill in each Friday" is a writing request, not a job for me to run
    if t.endswith("?") and not re.match(r"(?i)\s*(?:can|could|will|would) you\b", t): return None
    low = t.lower()
    freq, dow, dom, dows, assumed, week = "weekly", 0, 1, None, None, None
    m = re.search(r"\b(" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)s?\b", low)
    nw, nd = NTH_DOW.search(low), NTH_DOM.search(low)
    if nw: freq, dow, week = "monthly", [d[:3] for d in DAYS].index(nw.group(2)[:3]), _WK[nw.group(1)]   # N-2: "the last Friday of the month"
    elif nd:   # N-2: "the 15th of each month"
        dom = int(next(g for g in nd.groups() if g))
        if not 1 <= dom <= 31:
            return {"error": f"A month has no day {dom}, so I haven't scheduled anything. Pick a day from the 1st to the 31st (for example \"the 15th of each month\").", "outside_asked": bool(OUTSIDE.search(t))}
        freq = "monthly"
    elif re.search(r"\bweekdays?\b|every weekday", low): freq = "weekdays"
    elif m:
        freq, dow = "weekly", [d[:3] for d in DAYS].index(m.group(1)[:3])
        dl = DAY_LIST.search(low)   # audit 596 item 20: "every Monday and Thursday" is both days, not the first one named
        if dl and dl.start() <= m.start() < dl.end():
            ds = sorted({[d[:3] for d in DAYS].index(x[:3]) for x in re.findall(r"\b(" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)s?\b", dl.group(0))})
            if len(ds) > 1: dows, dow = ds, ds[0]
    elif last_dom: freq, dom = "monthly", -1   # before "every day": "the last day of every month" is not daily
    elif re.search(r"\b(?:every|each)\s+(?:day|morning|evening)\b|\bdaily\b", low): freq = "daily"
    elif re.search(r"\b(?:every|each)\s+month\b|\bmonthly\b", low):
        freq = "monthly"
        if LAST_DOM.search(low): dom = -1   # item 20: the last day of the month (28-31), not the 1st
    hh, mm = (8, 0) if "morning" in low else (18, 0) if "evening" in low else (9, 0)
    tm = re.search(r"\bat\s+(\d{1,2})(?::|\.)?(\d{2})?\s*(am|pm)?\b", low) or re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", low)
    if tm:
        h0, m0, ap = int(tm.group(1)), int(tm.group(2) or 0), tm.group(3)
        if (tm.group(2) is not None or ap) and (h0 > 23 or m0 > 59 or (ap and not 1 <= h0 <= 12)):
            # item 20: "daily at 25:00" used to wrap round to 01:00. A clock time that doesn't exist is refused, with the reason.
            shown = tm.group(0).replace("at ", "", 1).strip()
            return {"error": f"\"{shown}\" isn't a time of day, so I haven't scheduled anything. Hours run from 00 to 23 (or 1 to 12 with am/pm) "
                             "and minutes from 00 to 59. Tell me the time again, for example \"at 9am\" or \"at 16:30\".", "outside_asked": bool(OUTSIDE.search(t))}
        if h0 > 23: tm = None   # "look at 30 leads every Monday": a bare number that can't be an hour is not a time; the default hour stands
    if tm:
        hh, mm = h0, m0
        if ap == "pm" and hh < 12: hh += 12
        if ap == "am" and hh == 12: hh = 0
        if not ap and 1 <= h0 <= 6 and not tm.group(1).startswith("0"):
            # item 20: a bare "at 4" used to mean 04:00. Nobody means that: inside the working day (08:00-18:00) it is 4pm. "at 4am",
            # "at 04:00" and "in the morning at 4" stay 04:00. The assumption is carried in the result and shown in the label.
            if re.search(r"\b(?:afternoon|evening|tonight|night)\b", low): hh += 12
            elif not re.search(r"\b(?:morning|early)\b", low):
                hh += 12; said = f"{h0}{(':%02d' % m0) if m0 else ''}"
                assumed = f"I read \"at {said}\" as {said}pm ({hh:02d}:{mm:02d}), inside the working day. Say \"at {said}am\" if you meant the morning."
    else:
        nm = re.search(r"\b(noon|midday|midnight)\b", low)   # item 20: "at noon" used to fall back to 09:00
        if nm: hh, mm = (0, 0) if nm.group(1) == "midnight" else (12, 0)
    what = re.split(r"\b(?:send me|give me|show me|remind me(?: to)?|email me|text me|post me|write me|make me|draft me|tell me)\b", t, maxsplit=1, flags=re.I)
    body = what[1] if len(what) > 1 else t
    body = NTH_DOW.sub(" ", NTH_DOM.sub(" ", body))
    body = LAST_DOM.sub(" ", body); body = DAY_LIST.sub(" ", body) if dows else body
    body = SCHEDULE.sub(" ", body)
    body = re.sub(r"\b(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\bat\s+\d{1,2}(?::\d{2})?\b|\b(?:on|every|each)\s+(?:" + "|".join(DAYS) + r")s?\b|\b(?:in the )?(?:morning|evening)\b|\bplease\b|\b(?:at\s+)?(?:noon|midday|midnight)\b", " ", body, flags=re.I)
    body = re.sub(r"\s+", " ", body).strip(" ,.:;-")
    # item 20: "Send me a report every Tuesday at 16:30" left the two-word body "a report" and was dropped as a fragment. A bare report on
    # a named weekday is the built-in weekly report, on that day.
    rep_only = freq == "weekly" and m and re.fullmatch(r"(?i)(?:me\s+)?(?:a|an|my|the)?\s*(?:(?:weekly|progress|business)\s+)?report", body or "")
    if (WEEKLY_REPORT.search(low) or rep_only) and not re.search(r"\b(?:google )?sheets?\b|\bspreadsheet\b|\bnumbers?\b|\bkpis?\b|\bscaling plan\b|\bcheck[- ]?ins?\b", low):
        if freq not in ("weekly",) or not m: freq, dow = "weekly", 0
        if not tm: hh, mm = 8, 0
        kind, prompt = "weekly_report", "Weekly report"
        title = f"Weekly report, {DAYS[dow].title()}s {(hh % 12) or 12}{(':%02d' % mm) if mm else ''}{'am' if hh < 12 else 'pm'}"
    elif re.search(r"\b(?:google )?sheets?\b|\bspreadsheet\b", low): kind, title, prompt = "prompt", "Report sheet update", "Update my report sheet"
    elif re.search(r"\bnumbers?\b|\bkpis?\b|\bmetrics\b|\bstats\b|\bscorecard\b|\bsummary\b", low): kind, title, prompt = "numbers", "Numbers summary", "My numbers summary"
    elif re.search(r"\bscaling plan\b", low): kind, title, prompt = "scaling", "Scaling plan check-in", "Show my 90-day scaling plan"
    elif re.search(r"\bcheck[- ]?ins?\b|\baccountability\b", low):
        who = next((w for k, w in (("student", "Student"), ("client", "Client"), ("team", "Team"), ("setter", "Setter"), ("closer", "Closer"), ("member", "Member")) if k in low), "")
        kind, title = "prompt", f"{who + ' a' if who else 'A'}ccountability check-in"
        prompt = (f"Write this week's {who.lower() + ' ' if who else ''}accountability check-in for me to post to {('my ' + who.lower() + 's') if who else 'myself'}: "
                  "three short questions (what got done, the number that moved, what's stuck), a line celebrating wins without inventing any, and the one action for next week. "
                  + ("Also draft a short, friendly nudge for anyone who missed last week's check-in (no guilt, one easy next step). " if re.search(r"\bmiss(?:ed|es|ing)?\b|didn'?t (?:check|reply|show)", low) else "")
                  + "It's a draft for me to post; don't send it to anyone.")
    elif re.match(r"(?i).*\bremind me\b", t):
        body = re.sub(r"(?i)^\s*(?:to|that|about)\s+", "", body or "").strip()   # "remind me every Monday to review my ads" is "review my ads" (v6 P2-3)
        kind, title, prompt = "reminder", ("Reminder: " + body)[:70] if body else "Reminder", body or "your reminder"
    elif freq == "monthly" and re.fullmatch(r"(?i)(?:me\s+)?(?:a|an|my|the)?\s*(?:(?:monthly|progress|business)\s+)?report", body or ""):
        # C-6: "Send me a report on the last day of each month" left the two-word body "a report" and was dropped as a fragment
        kind, title, prompt = "prompt", "Monthly report", "Write my monthly report: what was done this month, the numbers that moved, and what is next"
    else: kind, title, prompt = "prompt", (body[:1].upper() + body[1:])[:70] if body else "Scheduled request", body or t
    if kind == "prompt" and (len(prompt.split()) < 3 or re.fullmatch(r"(?i)(?:set|make|create|start|get|schedule)\s+(?:a|an|the|my|me)\b.*", prompt.strip()) and len(prompt.split()) < 4):
        return None   # F-26: a fragment ("Set a") is never a schedule's name or its prompt
    # Storage (audit 596 item 20), backwards compatible: 'dow' stays the single weekday every older reader knows (the first of the days);
    # 'dows' is added ONLY when more than one weekday was named; 'dom' -1 means the last day of the month; 'assumed' is the sentence
    # about a bare hour read as pm. Records written before this have none of the new keys and mean what they always meant.
    return {"freq": freq, "dow": dow, "dom": dom, "hour": hh, "minute": mm, "kind": kind, "title": title, "prompt": prompt, "outside_asked": bool(OUTSIDE.search(t)),
            **({"dows": dows} if dows else {}), **({"assumed": assumed} if assumed else {}), **({"week": week} if week else {})}

def _days_of(s):
    """The weekdays a weekly schedule runs on: 'dows' when it has several, else its one 'dow'."""
    ds = [d for d in (s.get("dows") or []) if isinstance(d, int) and 0 <= d <= 6]
    return sorted(set(ds)) or [s["dow"]]

def _ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

def _month_label(s):
    wk = s.get("week")
    if wk: return f"{'Last' if wk == -1 else {1: 'First', 2: 'Second', 3: 'Third', 4: 'Fourth'}.get(wk, 'First')} {DAYS[s.get('dow', 0)].title()} of each month"
    d = s.get("dom", 1)
    if d == -1: return "Last day of each month"
    return f"{_ordinal(d)} of each month" + (" (the last day in shorter months)" if d > 28 else "")

def _monthly_ok(s, c):
    import calendar
    wk = s.get("week")
    if wk:
        if c.weekday() != s.get("dow", 0): return False
        return (c + timedelta(days=7)).month != c.month if wk == -1 else (c.day - 1) // 7 + 1 == wk
    d, last = s.get("dom", 1), calendar.monthrange(c.year, c.month)[1]
    return c.day == last if d == -1 else c.day == min(d, last)

def label(s):
    if s.get("error"): return "Not scheduled"
    at = f"{s['hour']:02d}:{s['minute']:02d}"
    if s.get("freq") == "once": return "Once, " + datetime.fromtimestamp(s.get("at") or 0, TZ).strftime("%a %d %b at %H:%M") + " (UK time)"
    names = [DAYS[d].title() for d in _days_of(s)] if s["freq"] not in ("daily", "weekdays", "monthly") else []
    weekly = "Every " + (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else (names[0] if names else ""))
    out = {"daily": f"Every day at {at}", "weekdays": f"Weekdays at {at}",
           "monthly": _month_label(s) + f" at {at}"}.get(s["freq"], f"{weekly} at {at}") + " (UK time)"
    if s.get("assumed") and s["hour"] >= 13:   # the assumption stays visible wherever the schedule is shown
        said = f"{s['hour'] - 12}{(':%02d' % s['minute']) if s['minute'] else ''}"
        out += f" (\"at {said}\" read as {said}pm)"
    return out

def next_run(s, after=None):
    if s.get("freq") == "once":
        return s["at"] if s.get("at") and s["at"] > (after or time.time()) - 1 and not s.get("runs") else None
    now = datetime.fromtimestamp(after or time.time(), TZ)
    c = now.replace(hour=s["hour"], minute=s["minute"], second=0, microsecond=0)
    days = _days_of(s) if s["freq"] == "weekly" else ()
    for _ in range(400):
        ok = c > now and (s["freq"] == "daily" or (s["freq"] == "weekdays" and c.weekday() < 5) or (s["freq"] == "weekly" and c.weekday() in days)
                          or (s["freq"] == "monthly" and _monthly_ok(s, c)))
        if ok and s.get("skip"):   # audit 596 item 2: a run inside a pause window ("pause it for Christmas week") is stepped over
            from . import thread_followups as _tf
            if _tf.in_skip(s, c.timestamp()): ok = False
        if ok: return c.timestamp()
        c += timedelta(days=1)
    return None

def _ctx():
    from . import tenancy
    t = tenancy.current() if tenancy.is_client() else None
    return {"tenant": t["id"] if t else None, "db": None if t else str(db.path())}

def create(user, parsed, thread_id):
    if isinstance(parsed, dict) and parsed.get("error"): raise ValueError(parsed["error"])   # a refused parse ("at 25:00") is never stored
    s = {"id": uuid.uuid4().hex[:10], **{k: v for k, v in parsed.items() if k != "outside_asked"}, "user": user["username"], "role": user.get("role"),
         "thread_id": thread_id, "active": True, "created": time.time(), "runs": [], "ctx": _ctx(), "delivery": "in-app"}
    s["next_run"] = next_run(s)
    with _user_lock(user["username"]): xs = items(user["username"]); xs.append(s); _save(user["username"], xs[-30:])
    return s

def get(user, sid): return next((x for x in items(user) if x["id"] == sid), None)
def update(user, sid, **kw):
    with _user_lock(user): return _update(user, sid, **kw)
def _update(user, sid, **kw):
    xs = items(user); s = next((x for x in xs if x["id"] == sid), None)
    if not s: raise KeyError(sid)
    if "active" in kw:
        s["active"] = bool(kw["active"])
        if s["active"]: s["next_run"] = next_run(s)
    _save(user, xs); return s
def delete(user, sid):
    with _user_lock(user): return _delete(user, sid)
def _delete(user, sid):
    xs = items(user); n = len(xs); _save(user, [x for x in xs if x["id"] != sid]); return n != len(items(user))

def public(s):
    runs = []
    for r in (s.get("runs") or [])[-5:][::-1]:
        st = r.get("status") or "done"
        try:
            row = db.q("SELECT meta FROM messages WHERE id=?", (r.get("message_id"),), one=True)
            if row: st = json.loads(row["meta"] or "{}").get("status") or st
        except Exception: _sw.note("agent_schedules.public")
        runs.append({"at": r["at"], "status": st, "thread_id": r.get("thread_id"), "message_id": r.get("message_id"), "manual": r.get("manual", False)})
    return {"id": s["id"], "title": s["title"], "kind": s["kind"], "prompt": s["prompt"], "label": label(s), "active": s["active"],
            "next_run": s.get("next_run") if s["active"] else None, "thread_id": s.get("thread_id"), "runs": runs, "delivery": "in-app",
            # audit 596 items 2 + 4: pause windows still ahead, and the version a follow-up change produced (thread_followups)
            "paused": [{"from": w.get("from"), "to": w.get("to"), "label": w.get("label")} for w in (s.get("skip") or []) if float(w.get("to") or 0) > time.time()],
            "version": int(s.get("version") or 1)}

import contextlib as _cl, fcntl as _fcntl
_ULOCKS = {}; _ULOCK = threading.Lock()
@_cl.contextmanager
def _user_lock(user):
    """agentichard: one writer per member's schedule file at a time (threads + worker processes), so overlapping ticks never lose
    an update (e.g. a one-off reminder that fired but didn't switch off and fired again)."""
    with _ULOCK: lk = _ULOCKS.setdefault(user, threading.RLock())
    with lk:
        f = _file(user); fh = open(f.with_name(f".{f.name}.lock"), "a+")
        try: _fcntl.flock(fh, _fcntl.LOCK_EX); yield
        finally:
            try: _fcntl.flock(fh, _fcntl.LOCK_UN)
            finally: fh.close()

def run(user_row, sid, manual=False, now=None):
    with _user_lock(user_row["username"]): return _run_locked(user_row, sid, manual, now)

def _run_locked(user_row, sid, manual=False, now=None):
    """Post the scheduled prompt into its own thread (normal agent turn) and notify on the bell. Returns the message id."""
    from . import agent, notifications
    xs = items(user_row["username"]); s = next((x for x in xs if x["id"] == sid), None)
    if not s: raise KeyError(sid)
    tid = s.get("thread_id")
    try: agent.get_thread(tid, user_row)
    except Exception:
        tid = agent.new_thread(user_row); s["thread_id"] = tid
    try: db.x("UPDATE threads SET title=?, archived=0 WHERE id=?", (f"Scheduled: {s['title']}"[:80], tid))
    except Exception: _sw.note("agent_schedules._run_locked")
    if s["kind"] == "weekly_report":   # G30: no agent turn, no AI: build from measured numbers -> Deliverable + bell + optional email draft
        from . import weekly_report
        res = weekly_report.deliver(user_row, now, manual=manual)
        s["runs"] = (s.get("runs") or [])[-19:] + [{"at": time.time(), "thread_id": tid, "status": "done" if res.get("deliverable_id") else "skipped", "manual": manual,
                                                     "deliverable_id": res.get("deliverable_id"), "queue_id": res.get("queue_id")}]
        if not manual: s["next_run"] = next_run(s, max(now or 0, time.time())) if s["active"] else None
        _save(user_row["username"], xs)
        if not res.get("deliverable_id"):   # addendum c87a9f85 E-08: a skipped run says why on the bell (a built one is announced by deliver)
            try: notifications.add(user_row["username"], f"Weekly report skipped: {res.get('skipped') or 'nothing new to report'}", "#/deliverables", kind="schedule")
            except Exception: _sw.note("agent_schedules._run_locked")
        # E-08: a non-chat run is finished when it returns: a result, never None (None means "a chat turn is still running" -> 409)
        return {"kind": "weekly_report", "status": "done" if res.get("deliverable_id") else "skipped", "deliverable_id": res.get("deliverable_id"),
                "queue_id": res.get("queue_id"), "skipped": res.get("skipped")}
    if s["kind"] == "lead_followups":   # no agent turn: draft follow-ups straight into the approval queue (nothing is sent)
        from . import lead_followups
        res = lead_followups.sweep(int(s.get("days") or 3), now)
        s["runs"] = (s.get("runs") or [])[-19:] + [{"at": time.time(), "thread_id": tid, "status": "done", "manual": manual, "drafted": res["drafted"], "checked": res["checked"]}]
        if not manual: s["next_run"] = next_run(s, max(now or 0, time.time())) if s["active"] else None
        _save(user_row["username"], xs)
        if res["drafted"]: notifications.add(user_row["username"], f"{res['drafted']} lead follow-up{'s' if res['drafted'] != 1 else ''} drafted for your approval", "#/queue", kind="schedule")
        else:
            try: notifications.add(user_row["username"], "Lead follow-ups checked: none due", "#/leads", kind="schedule")
            except Exception: _sw.note("agent_schedules._run_locked")
        return {"kind": "lead_followups", "status": "done", "drafted": res["drafted"], "checked": res["checked"]}
    text = f"Reminder: {s['prompt']}" if s["kind"] == "reminder" else s["prompt"]
    try: mid = agent.post(tid, user_row, text)
    except ValueError: mid = None   # the thread is still busy with the last run: skip, try next time
    s["runs"] = (s.get("runs") or [])[-19:] + [{"at": time.time(), "thread_id": tid, "message_id": mid, "status": "running" if mid else "skipped", "manual": manual}]
    if s.get("freq") == "once" and not manual:
        if mid: s["active"] = False; s["next_run"] = None
        else: s["runs"].pop(); s["next_run"] = time.time() + 120   # busy thread: retry in 2 min instead of dropping a one-off
    elif not manual: s["next_run"] = next_run(s, max(now or 0, time.time())) if s["active"] else None   # a manual "Run now" keeps the next slot
    _save(user_row["username"], xs)

    return mid

def completed(user, tid, mid, status):
    # The scheduler holds this same lock until post() has returned and saved the run.
    if status == "running" or not _file(user).exists(): return
    with _user_lock(user):
        xs = items(user)
        for schedule in xs:
            for run in schedule.get("runs", []):
                if (run.get("thread_id"), run.get("message_id"), run.get("status")) == (tid, mid, "running"):
                    run["status"] = status
                    _save(user, xs)
                    if status == "done":
                        from . import notifications
                        notifications.add(user, f"{schedule['title']} is ready", f"#/agent?t={tid}", kind="schedule")
                    return


# ---------------- ticker ----------------
_started = False
def _contexts():
    from . import tenancy
    for p in db.each(): yield ("db", p)
    try:
        for t in tenancy.all_tenants():
            if t.get("kind") != "owner" and t.get("status") == "active" and not t.get("legacy"): yield ("tenant", t)
    except Exception: _sw.note("agent_schedules._contexts")

def tick(now=None, hub=True):
    """Run every due schedule in every workspace. Returns how many ran.
    hardening2: the background loop calls this with hub=False and runs exec_hub on its own thread (hub_tick), so a slow sweep of
    every workspace's sequences/posts/webinars can never hold back members' reminders (it delayed them by minutes at 300+ members)."""
    from . import tenancy
    now = now or time.time(); ran = 0
    for kind, c in _contexts():
        try:
            cm = db.use(c) if kind == "db" else tenancy.use(c)
            with cm:
                d = agent_memory.scope_dir("schedules")
                for f in d.glob("*.json"):
                    try: xs = json.loads(f.read_text())
                    except Exception: _sw.note("agent_schedules.tick"); continue
                    for s in xs:
                        if s.get("active") and s.get("next_run") and s["next_run"] <= now:
                            u = db.q("SELECT * FROM users WHERE username=?", (s["user"],), one=True)
                            if not u: continue
                            from . import action_safety as _AS   # agentichard: each due slot runs exactly once (leader failover, overlapping ticks, restarts)
                            if not _AS.once(f"sched:{s['user']}:{s['id']}:{int(s['next_run'])}", "agent_schedules"):
                                if now - s["next_run"] > 600: _unstick(s["user"], s["id"], s["next_run"], now)   # claimed but never finished (crash): move on
                                continue
                            ctx = contextvars.copy_context()
                            try: ctx.run(run, dict(u), s["id"], False, now); ran += 1
                            except Exception:   # hardening2: one broken schedule can't starve the rest or retry every 30s forever
                                traceback.print_exc(); _defer(s["user"], s["id"], now)
                if hub:
                    try:
                        from . import exec_hub; exec_hub.tick(now)        # due sequence emails / scheduled posts (already approved)
                    except Exception: traceback.print_exc()
        except Exception:
            traceback.print_exc()
    return ran

def hub_tick(now=None):
    """exec_hub's per-workspace tick (due sequence emails, approved scheduled posts, webinar no-shows) for every workspace."""
    from . import tenancy, exec_hub
    now = now or time.time(); n = 0
    for kind, c in _contexts():
        try:
            with (db.use(c) if kind == "db" else tenancy.use(c)): n += exec_hub.tick(now) or 0
        except Exception: traceback.print_exc()
    return n

def _unstick(username, sid, slot, now):
    try:
      with _user_lock(username):
        xs = items(username); x = next((y for y in xs if y["id"] == sid), None)
        if x and x.get("next_run") == slot:
            x["next_run"] = (next_run(x, now) if x.get("freq") != "once" else None)
            if x.get("freq") == "once": x["active"] = False
            x["runs"] = (x.get("runs") or [])[-19:] + [{"at": time.time(), "status": "error", "manual": False, "note": "interrupted run not repeated"}]
            _save(username, xs)
    except Exception: traceback.print_exc()

def _defer(username, sid, now, secs=300):
    try:
      with _user_lock(username):
        xs = items(username); x = next((y for y in xs if y["id"] == sid), None)
        if x and x.get("active"):
            x["next_run"] = max(now, time.time()) + secs
            x["runs"] = (x.get("runs") or [])[-19:] + [{"at": time.time(), "status": "error", "manual": False, "retry_in_s": secs}]
            _save(username, xs)
    except Exception: traceback.print_exc()

def start(every=30):
    global _started
    if _started and any(t.name in ("agent-schedules", "exec-hub-tick") and t.is_alive() for t in threading.enumerate()): return
    _started = True
    from . import shutdown
    def loop(fn, name):
        global _started
        try:
            while not shutdown.wait(every):   # ends when the app shuts down; a later startup starts both loops again
                a = time.time()
                try: fn()
                except Exception: traceback.print_exc()
                if time.time() - a > 120: print(f"[{name}] slow sweep {time.time() - a:.0f}s", flush=True)
        finally: _started = False
    threading.Thread(target=loop, args=(lambda: tick(hub=False), "agent-schedules"), daemon=True, name="agent-schedules").start()
    threading.Thread(target=loop, args=(hub_tick, "exec-hub"), daemon=True, name="exec-hub-tick").start()
