"""Calendar booking on Google Calendar (reuses the 'google_calendar' connection: OAuth client + refresh token + calendar id).
Ungated: read free slots (freeBusy). Gated ("send"): create the event with a Meet link and email the invite (sendUpdates=all).
The slot is re-checked against freeBusy at run time, so an approval can never double-book."""
import datetime as dt, re, uuid
from zoneinfo import ZoneInfo
from .. import connections, exec_hub as hub

B = "https://www.googleapis.com/calendar/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
NOTE = "Booked with help from an AI assistant."
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

def _tok(h, c):
    if h.mode != "live": return {}
    t = h.req("POST", TOKEN_URL, data={"grant_type": "refresh_token", "client_id": c.get("client_id"), "client_secret": c.get("client_secret"), "refresh_token": c.get("refresh_token")})
    return {"Authorization": f"Bearer {t.get('access_token')}", "Accept": "application/json"}

def _cal(ctx): return (ctx["conn"].get("calendar_id") or "primary") if ctx["mode"] == "live" else "practice"
def _z(p): return ZoneInfo(p.get("tz") or "Europe/London")

def busy(h, ctx, hd, start, end):
    j = h.req("POST", f"{B}/freeBusy", headers=hd, json_body={"timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": _cal(ctx)}]}) or {}
    out = []
    for cal in (j.get("calendars") or {}).values():
        if cal.get("errors"): raise hub.ExError("Google couldn't read that calendar's busy times.", "Check the calendar id and that the OAuth account can see it.", "permission")
        out += [(dt.datetime.fromisoformat(b["start"].replace("Z", "+00:00")), dt.datetime.fromisoformat(b["end"].replace("Z", "+00:00"))) for b in cal.get("busy") or []]
    return [(bs, be) for bs, be in out if bs < end and be > start]

def free_slots(busy_list, start, days, minutes, z, hours=(9, 17), n=8):
    out, d = [], start.astimezone(z)
    for i in range(days + 1):
        day = (d + dt.timedelta(days=i)).date()
        if day.weekday() >= 5: continue
        s = dt.datetime.combine(day, dt.time(hours[0]), z)
        while s + dt.timedelta(minutes=minutes) <= dt.datetime.combine(day, dt.time(hours[1]), z):
            e = s + dt.timedelta(minutes=minutes)
            if s > start + dt.timedelta(hours=2) and not any(s < be and e > bs for bs, be in busy_list): out.append(s)
            if len(out) >= n: return out
            s += dt.timedelta(minutes=30)
    return out

def run_slots(h, p, ctx):
    z = _z(p); now = dt.datetime.fromisoformat(p["now"]) if p.get("now") else dt.datetime.now(dt.timezone.utc)
    days, mins = int(p.get("days") or 5), int(p.get("minutes") or 30)
    b = busy(h, ctx, _tok(h, ctx["conn"]), now, now + dt.timedelta(days=days + 1))
    sl = free_slots(b, now, days, mins, z)
    return {"rows": [{"when": s.strftime("%a %d %b %H:%M"), "start": s.isoformat(), "minutes": mins} for s in sl], "tz": str(z)}

def run_book(h, p, ctx):
    if not EMAIL.fullmatch(p.get("email") or ""): raise hub.ExError("The booking needs the guest's email address.", "Add it and ask again.", "invalid")
    s = dt.datetime.fromisoformat(p["start"])
    if s.tzinfo is None: s = s.replace(tzinfo=_z(p))
    e = s + dt.timedelta(minutes=int(p.get("minutes") or 30))
    if s < dt.datetime.now(dt.timezone.utc) and not p.get("_allow_past"): raise hub.ExError("That time has already passed.", "Pick a future time.", "invalid")
    hd = _tok(h, ctx["conn"])
    if busy(h, ctx, hd, s, e): raise hub.ExError(f"You're no longer free at {s.strftime('%a %d %b %H:%M')}.", "Ask for free slots and pick another.", "invalid")
    body = {"summary": p.get("title") or "Call", "description": ((p.get("notes") or "") + "\n\n" + NOTE).strip(),
            "start": {"dateTime": s.isoformat(), "timeZone": str(_z(p))}, "end": {"dateTime": e.isoformat(), "timeZone": str(_z(p))},
            "attendees": [{"email": p["email"]}], "conferenceData": {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
            "reminders": {"useDefault": True}}
    j = h.req("POST", f"{B}/calendars/{_cal(ctx)}/events", headers=hd, json_body=body, params={"sendUpdates": "all", "conferenceDataVersion": 1}) or {}
    return {"event_id": j.get("id"), "link": j.get("htmlLink"), "meet": j.get("hangoutLink"), "start": s.isoformat(), "invited": p["email"]}

def practice(method, url, body):
    if url.endswith("/freeBusy"):
        t = dt.datetime.fromisoformat(body["timeMin"]); d = (t + dt.timedelta(days=1)).date()
        bs = dt.datetime.combine(d, dt.time(9), dt.timezone.utc)
        return {"calendars": {"practice": {"busy": [{"start": bs.isoformat(), "end": (bs + dt.timedelta(hours=2)).isoformat()}]}}}
    if "/events" in url: eid = f"practice_ev_{uuid.uuid4().hex[:6]}"; return {"id": eid, "htmlLink": "", "hangoutLink": ""}
    return {}

def _t(c):
    h = hub.Http("booking", "live"); hd = _tok(h, c)
    j = h.req("GET", f"{B}/calendars/{c.get('calendar_id') or 'primary'}", headers=hd); return True, f"calendar readable ({j.get('timeZone', '?')})"

hub.area("booking", "Calendar booking", "google_calendar", {
    "slots": {"gate": None, "run": run_slots, "describe": lambda p: f"Read free {p.get('minutes') or 30}-min slots for the next {p.get('days') or 5} working days"},
    "book": {"gate": "send", "run": run_book, "describe": lambda p: f"Book '{p.get('title') or 'Call'}' with {p.get('email')} at {p.get('start')} and email them the invite (Meet link)"},
}, practice, live_note="Invites go to real people: try it with your own second email first.", test=_t)

# ------------------------------------------------------------------ time parsing (shared with social_schedule)
TIME = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)\b|\bat\s+(\d{1,2})\b", re.I)
def parse_when(text, z=None, now=None):
    """'tomorrow at 3pm', 'thursday 10:30', '2026-11-03 14:00' -> aware datetime, or None."""
    z = z or ZoneInfo("Europe/London"); now = (now or dt.datetime.now(z)).astimezone(z)
    m = re.search(r"\b(20\d\d-\d\d-\d\d)[ t](\d{1,2}):(\d{2})\b", text)
    if m: return dt.datetime.fromisoformat(f"{m.group(1)}T{int(m.group(2)):02d}:{m.group(3)}").replace(tzinfo=z)
    tl = text.lower(); day = None
    if "tomorrow" in tl: day = now.date() + dt.timedelta(days=1)
    elif re.search(r"\btoday\b", tl): day = now.date()
    else:
        for i, d in enumerate(DAYS):
            mm_ = re.search(rf"\b(next\s+)?{d[:3]}(?:{d[3:]})?\b", tl)
            if mm_:
                from ..dates import days_ahead, week_later
                day = now.date() + dt.timedelta(days=days_ahead(i, now.weekday(), week_later(tl))); break
    t = TIME.search(text)
    if not (day and t): return None
    if t.group(1): hh, mm, ap = int(t.group(1)), int(t.group(2) or 0), t.group(3).lower(); hh = hh % 12 + (12 if ap == "pm" else 0)
    elif t.group(4): hh, mm = int(t.group(4)), int(t.group(5))
    else: hh, mm = int(t.group(6)), 0; hh = hh + 12 if hh < 8 else hh
    if hh > 23 or mm > 59: return None
    return dt.datetime.combine(day, dt.time(hh, mm), z)

# ------------------------------------------------------------------ chat
_NAME = re.compile(r"\bwith\s+((?:DEMO\s+)?[A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+)?)")
def _who_named(t):
    m = _NAME.search(t or "")
    if not m: return None
    n = m.group(1).strip()
    return None if n.split()[0].lower() in ("me", "my", "the", "a", "an", "someone", "google", "zoom", "calendly") else n

def _lookup_email(name):
    """Email for a named person from this workspace's own pipeline / leads (never guessed)."""
    from .. import db
    for sql in ("SELECT email FROM office_deals WHERE lower(name)=lower(?) AND email LIKE '%@%' ORDER BY updated DESC LIMIT 1",
                "SELECT email FROM leads WHERE lower(name)=lower(?) AND email LIKE '%@%' ORDER BY created DESC LIMIT 1"):
        try:
            r = db.q(sql, (name,), one=True)
            if r and EMAIL.fullmatch(r["email"] or ""): return r["email"]
        except Exception: pass
    return None

def _book_by_name(X, turn, sid, user, name, when):
    """No email on file: log the call in the pipeline (internal), draft the confirmation, and ask for the email. Nothing is sent."""
    from .. import office
    first = name.replace("DEMO ", "").split()[0]
    wl = when.strftime("%A %d %b at %H:%M").replace(" 0", " ") if when else "the time you agree"
    note = ""
    try:
        office._deals_init()
        from .. import db
        r = db.q("SELECT id FROM office_deals WHERE lower(name)=lower(?) ORDER BY updated DESC LIMIT 1", (name,), one=True)
        p = {"name": name, "stage": "call_booked", "next_step": f"Sales call {wl}", "source": "chat"}
        if when: p["due"] = when.date().isoformat()
        d = office.update_deal(user, r["id"], p) if r else office.add_deal(user, p)
        note = f"Logged in your pipeline: **{name}** is now at *Call booked* ({wl}). [Open pipeline](#/pipeline)"
    except Exception: note = "I couldn't update the pipeline just now, so add it there when you get a sec."
    turn.step(sid, label=f"Call with {name} logged ({wl})", status="done")
    draft = (f"Hey {first}, great chatting. You're booked in for {wl} (UK time). It's a relaxed 30-minute call: we'll look at where you are now, "
             f"what's got in the way before, and whether the programme's a fit. No pressure either way. "
             f"Reply here if the time stops working and I'll move it. Speak then!")
    turn.say(f"{note}\n\n**Confirmation message (draft, not sent):**\n\n> {draft}\n\n"
             f"I don't have {first}'s email, so no calendar invite yet. Add it (e.g. 'book {name} {first.lower()}@example.com {when.strftime('%a %H:%M') if when else 'Tue 7pm'}') "
             f"and I'll prepare the invite for your approval. Nothing goes out until you tap Approve.")
    return {"tool": "booking_book", "status": "drafted", "final": True}

def chat(X):
    CAL = r"(?:calendar|call|meeting|demo|appointment|consult(?:ation)?|chat|zoom|meet)"
    R_BOOK = re.compile(r"\b(?:book|schedule|set up|arrange)\b[^?!\n]{0,60}\b" + CAL + r"\b|\b(?:book|schedule)\s+(?:in\s+)?[\w.+'-]+@", re.I)
    R_SLOTS = re.compile(r"\b(?:when am i free|free (?:slots|times)|open (?:slots|times)|my availability|what times? (?:am i|are) (?:free|open)|free on my calendar)\b", re.I)

    def t_slots(turn, sid, c, user):
        a = hub.propose("booking", "slots", {}, user, turn.tid)
        if a["status"] != "done": X.action_card(turn, a, user); turn.say((a.get("error") or {}).get("message") or "Couldn't read the calendar."); return {"tool": "booking_slots", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "booking", "Free 30-min slots (working hours)", [["when", "When"], ["minutes", "Mins"]], rows, X.mode_line("booking"))
        turn.step(sid, label=f"Found {len(rows)} free slots", status="done")
        turn.say((f"Next free: {rows[0]['when']} ({a['result']['tz']}). Say 'book sam@example.com {rows[0]['when'].split(' ', 1)[0]} at {rows[0]['when'][-5:]}' to send an invite." if rows else "No free slots in the next 5 working days.") + " " + X.mode_line("booking"))
        return {"tool": "booking_slots", "final": True}

    def t_book(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Booking calls"): return {"tool": "booking_book", "final": True}
        em = EMAIL.findall(turn.user_text); when = parse_when(turn.user_text)
        if not em:
            nm = _who_named(turn.user_text)
            hit = _lookup_email(nm) if nm else None
            if hit: em = [hit]
            elif nm: return _book_by_name(X, turn, sid, user, nm, when)
            else: turn.say("Who's the call with? e.g. 'book a call with sam@example.com tomorrow at 3pm'."); return {"tool": "booking_book", "final": True}
        if not when: return t_slots(turn, sid, c, user)
        title = "Call"
        m = re.search(r"\b(discovery|strategy|sales|onboarding|intro|demo|consultation)\b", turn.user_text, re.I)
        if m: title = m.group(1).title() + (" call" if m.group(1).lower() not in ("demo", "consultation") else "")
        mins = int((re.search(r"\b(15|20|30|45|60)[ -]?min", turn.user_text) or [None, 30])[1])
        a = X.propose_and_report(turn, sid, user, "booking", "book", {"email": em[0], "start": when.isoformat(), "minutes": mins, "title": title}, "Calendar invite",
                                 lambda a: f"Booked and invited under your standing permission. {X.mode_line('booking')}")
        return {"tool": "booking_book", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if R_BOOK.search(t) and not EMAIL.search(t) and _who_named(t) and not re.search(r"\b(?:ghl|gohighlevel|highlevel|calendly)\b", t, re.I):
            return ({"action": "tools", "say": "", "calls": [{"tool": "booking_book"}]}, "fast")
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if re.search(r"\b(?:ghl|gohighlevel|highlevel)\b", t, re.I): return None
        if R_SLOTS.search(t): return go("booking_slots")
        if R_BOOK.search(t) and EMAIL.search(t): return go("booking_book")
    X.add_area_chat({"booking_slots": t_slots, "booking_book": t_book}, "Calendar", fast,
                    "- booking_slots: free 30-min slots on the owner's Google Calendar. booking_book: book a call with someone by email at a time and send the invite (one-tap). args: none")
