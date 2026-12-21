"""Calendar booking on Google Calendar (reuses the 'google_calendar' connection: OAuth client + refresh token + calendar id).
Ungated: read free slots (freeBusy). Gated ("send"): create the event with a Meet link and email the invite (sendUpdates=all);
cancel (emails the cancellation) and reschedule (emails the update) are gated the same way.

Every booking is a row in booking_state (one account-bound state model): the approval card is a REQUEST; the row becomes
CONFIRMED only when Google returns the event (id + readback). Before any create the slot is re-checked against freeBusy AND the
workspace's own held bookings, so an approval can never double-book. A local time that doesn't exist / happens twice on a DST day
is a clarification question, never a guess. The calendar account the request was made on must be the one it is confirmed on. A
create that times out is held as UNKNOWN with its request id: never a blind second create."""
import datetime as dt, re, uuid
from zoneinfo import ZoneInfo
from .. import exec_hub as hub, booking_state as BS, google_evidence as evidence

B = "https://www.googleapis.com/calendar/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
NOTE = "Booked with help from an AI assistant."
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

def _tok(h, c, *requirements):
    if h.mode != "live": return {}
    t = h.req("POST", TOKEN_URL, data={"grant_type": "refresh_token", "client_id": c.get("client_id"), "client_secret": c.get("client_secret"), "refresh_token": c.get("refresh_token")})
    token = evidence.bearer(t, *(requirements or (evidence.CALENDAR_BUSY, evidence.CALENDAR_WRITE)))
    if not token:
        raise hub.ExError("Calendar access wasn't confirmed.", "Reconnect the calendar and allow the requested permissions.", "auth")
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

def _cal(ctx): return (ctx["conn"].get("calendar_id") or "primary") if ctx["mode"] == "live" else "practice"
def _z(p): return ZoneInfo(p.get("tz") or "Europe/London")
def _acct(ctx): return BS.account_fingerprint(ctx.get("conn"), ctx.get("mode"))
def _ex(e: BS.BookingError): return hub.ExError(str(e), e.fix, e.kind)

def _start(p, key="start"):
    """Aware start time from the payload. Naive values resolve in the payload's tz; a DST gap/overlap asks instead of guessing."""
    try: return BS.parse_start(p[key], p.get("tz"), p.get("fold"))
    except BS.BookingError as e: raise _ex(e)
    except (KeyError, TypeError, ValueError): raise hub.ExError("The booking needs a start time.", "Say when, e.g. 'tomorrow at 3pm'.", "invalid")

def _label(p):
    try: return BS.when_label({"start_utc": BS.iso_utc(BS.parse_start(p["start"], p.get("tz"), p.get("fold"))), "tz": p.get("tz") or "Europe/London"})
    except Exception: return str(p.get("start"))

def busy(h, ctx, hd, start, end):
    j = h.req("POST", f"{B}/freeBusy", headers=hd, json_body={"timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": _cal(ctx)}]}) or {}
    try:
        out = evidence.availability(j, _cal(ctx))
    except (ValueError, OverflowError):
        raise hub.ExError("The calendar didn't confirm availability. This time may be listed as busy or no longer free.",
                          "Check the calendar in Connections and refresh availability.", "provider") from None
    return [(bs, be) for bs, be in out if bs < end and be > start]

def held(ctx, start, end, exclude=None):
    """The workspace's own held bookings (requested/confirmed/unknown) as busy time, same account only."""
    return [(BS._p(r["start_utc"]), BS._p(r["end_utc"])) for r in BS.holds(start, end, exclude, _acct(ctx)[0])]

def free_slots(busy_list, start, days, minutes, z, hours=(9, 17), n=8):
    """Working-hour slots in zone z. Wall-clock hours are kept across a DST change (09:00 local stays 09:00 local)."""
    out, d = [], start.astimezone(z)
    for i in range(days + 1):
        day = (d + dt.timedelta(days=i)).date()
        if day.weekday() >= 5: continue
        s = dt.datetime.combine(day, dt.time(hours[0]), z); close = dt.datetime.combine(day, dt.time(hours[1]), z)
        while BS.add_minutes(s, minutes) <= close:
            e = BS.add_minutes(s, minutes)
            if s > start + dt.timedelta(hours=2) and BS.classify_local(s.replace(tzinfo=None), z) == "ok" and not any(s < be and e > bs for bs, be in busy_list): out.append(s)
            if len(out) >= n: return out
            s = (s.astimezone(dt.timezone.utc) + dt.timedelta(minutes=30)).astimezone(z)   # absolute 30 minutes, so DST days have no phantom/missing slot
    return out

def run_slots(h, p, ctx):
    z = _z(p); now = dt.datetime.fromisoformat(p["now"]) if p.get("now") else dt.datetime.now(dt.timezone.utc)
    days, mins = int(p.get("days") or 5), int(p.get("minutes") or 30)
    end = now + dt.timedelta(days=days + 1)
    b = busy(h, ctx, _tok(h, ctx["conn"], evidence.CALENDAR_BUSY), now, end) + held(ctx, now, end)
    sl = free_slots(b, now, days, mins, z)
    return {"rows": [{"when": s.strftime("%a %d %b %H:%M"), "start": s.isoformat(), "minutes": mins} for s in sl], "tz": str(z)}

def run_events(h, p, ctx):
    """K-9: read the events on the connected Google Calendar between p['start'] and p['end'] (ungated, read-only). Only times and titles
    are returned: attendee emails and descriptions stay in Google."""
    z = _z(p); start, end = dt.datetime.fromisoformat(p["start"]), dt.datetime.fromisoformat(p["end"])
    j = h.req("GET", f"{B}/calendars/{_cal(ctx)}/events", headers=_tok(h, ctx["conn"], evidence.CALENDAR_READ),
              params={"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "orderBy": "startTime", "maxResults": 50}) or {}
    if ctx["mode"] == "live" and (not evidence.success(j) or not isinstance(j.get("items"), list)):
        raise hub.ExError("I couldn't verify your calendar events.", "Try refreshing your calendar.", "provider")
    rows = []
    for e in j.get("items") or []:
        if e.get("status") == "cancelled": continue
        s, f = e.get("start") or {}, e.get("end") or {}
        if s.get("date"): when, key = "All day", s["date"]
        else:
            a = dt.datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")).astimezone(z)
            b = dt.datetime.fromisoformat((f.get("dateTime") or s["dateTime"]).replace("Z", "+00:00")).astimezone(z)
            multi = (end - start) > dt.timedelta(days=1)
            when, key = (a.strftime("%a %d %b ") if multi else "") + a.strftime("%H:%M") + "-" + b.strftime("%H:%M"), a.isoformat()
        rows.append({"when": when, "title": (e.get("summary") or "(no title)")[:120], "start": key})
    return {"rows": rows, "tz": str(z), "label": p.get("label") or ""}

def _result(rec):
    w = BS.wording(rec)
    return {"booking_id": rec["id"], "state": rec["state"], "event_id": rec.get("provider_event_id"), "link": rec.get("link"), "meet": rec.get("meet"),
            "start": BS.local_start(rec).isoformat(), "invited": rec["attendee"] if rec["state"] in BS.LIVE else None, "when": w["when"], "wording": w["line"], "status_word": w["status_word"]}

def _bound(p, ctx):
    """The account this was proposed on (stamped by propose_book / chat) must be the account it runs on."""
    acct, gen = _acct(ctx)
    if p.get("account") and (p["account"], p.get("conn_gen")) != (acct, gen):
        raise hub.ExError("The calendar account changed after this was requested, so nothing was booked.",
                          "Check the Calendar booking connection, then ask again on the right account.", "gate")
    return acct, gen

def _record(p, ctx, s, e, acct, gen, title):
    """The booking row this run works on: the payload's booking_id, an existing request by the same guest for that slot, or a new request."""
    rec = BS.get(p["booking_id"]) if p.get("booking_id") else None
    if p.get("booking_id") and not rec: raise hub.ExError("That booking doesn't exist in this workspace.", "Check the booking id.", "not_found")
    if not rec:
        rec = next((r for r in BS.holds(s, e, account=acct) if r["state"] == "requested" and r["attendee"] == p["email"].lower() and r["start_utc"] == BS.iso_utc(s)), None)
    if rec and (rec["attendee"].casefold() != p["email"].casefold() or rec["start_utc"] != BS.iso_utc(s) or rec["end_utc"] != BS.iso_utc(e)):
        raise hub.ExError("The guest or time no longer matches the booking request.",
                          "Review the original booking before approving a change.", "invalid")
    if not rec:
        try: BS.collision(s, e, account=acct)
        except BS.BookingError as ex: raise _ex(ex)
        rec = BS.request_window(p["email"], s, int(p.get("minutes") or 30), str(_z(p)), title, account_id=acct, generation=gen, mode=ctx["mode"],
                                action_id=ctx.get("action"), note=p.get("notes"), check_collision=False)
    return rec

def _prep_book(p):
    from .. import booking_notify as _BN
    p["notify"] = _BN.resolve(p.get("notify")); return p

def _check_guest(ctx, email):
    if ctx["mode"] != "live":
        return
    from ..live import gcal
    try:
        gcal.check_attendee(email)
    except gcal.BlockedAttendee:
        raise hub.ExError("This guest can't receive a calendar invitation.",
                          "Check the email address and your calendar's blocked guests.", "permission") from None

def run_book(h, p, ctx):
    if not EMAIL.fullmatch(p.get("email") or ""): raise hub.ExError("The booking needs the guest's email address.", "Add it and ask again.", "invalid")
    _check_guest(ctx, p["email"])
    s = _start(p); e = BS.add_minutes(s, p.get("minutes") or 30)
    if s < dt.datetime.now(dt.timezone.utc) and not p.get("_allow_past"): raise hub.ExError("That time has already passed.", "Pick a future time.", "invalid")
    acct, gen = _bound(p, ctx)
    rec = _record(p, ctx, s, e, acct, gen, p.get("title") or "Call")
    try: BS.check_account(rec, acct, gen)
    except BS.BookingError as ex: raise _ex(ex)
    if rec["state"] == "unknown":
        raise hub.ExError(f"An earlier attempt for this booking had an unknown outcome (request {rec['request_id'] or rec['id']}), so I won't create a second event.",
                          "Check the calendar for that event first; cancel the held booking or confirm it, then ask again.", "held")
    if rec["state"] == "cancelled": raise hub.ExError("That booking was cancelled.", "Make a new request instead.", "invalid")
    if rec["state"] in BS.LIVE: return _result(rec)      # already confirmed earlier (retry / double tap): no second event, no second invite
    hd = _tok(h, ctx["conn"])
    if busy(h, ctx, hd, s, e): raise hub.ExError(f"You're no longer free at {s.strftime('%a %d %b %H:%M')}.", "Ask for free slots and pick another.", "invalid")
    try: BS.collision(s, e, exclude=rec["id"], account=acct)
    except BS.BookingError as ex: raise _ex(ex)
    rid = f"opai-{rec['id']}"; BS.set_request_id(rec["id"], rid)
    body = {"summary": rec["title"], "description": ((p.get("notes") or "") + "\n\n" + NOTE).strip(),
            "start": {"dateTime": s.isoformat(), "timeZone": str(_z(p))}, "end": {"dateTime": e.isoformat(), "timeZone": str(_z(p))},
            "attendees": [{"email": p["email"]}], "conferenceData": {"createRequest": {"requestId": rid, "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
            "reminders": {"useDefault": True}}
    try: j = h.req("POST", f"{B}/calendars/{_cal(ctx)}/events", headers=hd, json_body=body, params={"sendUpdates": _updates(p), "conferenceDataVersion": 1}) or {}
    except hub.ExError as ex:
        if ex.kind == "unknown":
            BS.mark_unknown(rec["id"], rid, str(ex))
            raise hub.ExError(f"{ex} Booking {rec['id']} is held as UNKNOWN (request {rid}); I won't create a second event.", ex.fix, "unknown")
        raise
    if not evidence.event_matches(j, s, e, guest=p["email"]):
        BS.mark_unknown(rec["id"], rid, "event response did not confirm the request")
        raise hub.ExError("The calendar didn't confirm the requested event. I've held the booking to prevent a duplicate.",
                          "Check the calendar before trying again.", "unknown")
    try: rec = BS.confirm(rec["id"], j["id"], j, account_id=acct, generation=gen, link=j.get("htmlLink"), meet=j.get("hangoutLink"), action_id=ctx.get("action"))
    except BS.BookingError as ex: raise _ex(ex)
    return _result(rec)

def readback_book(h, p, ctx, row=None):
    """exec_hub.reconcile() for a held 'unknown' create: GET the calendar's events around the slot (never a second insert). The event is
    ours when the guest is an attendee and it starts at the requested time; then the booking is confirmed from that readback."""
    s = _start(p); e = BS.add_minutes(s, p.get("minutes") or 30); acct, gen = _acct(ctx)
    rec = BS.get(p["booking_id"]) if p.get("booking_id") else next((r for r in BS.list_bookings(state="unknown", attendee=p.get("email")) if r["start_utc"] == BS.iso_utc(s)), None)
    if not rec or rec["state"] != "unknown" or rec.get("provider_event_id"): return None
    if rec["attendee"].casefold() != p["email"].casefold() or rec["start_utc"] != BS.iso_utc(s) or rec["end_utc"] != BS.iso_utc(e):
        return None
    th = hub.Http("booking", h.mode, h.action); hd = _tok(th, ctx["conn"]); h.calls += th.calls   # the token exchange is a POST in form only (nothing is sent); audited with the readback
    j = h.req("GET", f"{B}/calendars/{_cal(ctx)}/events", headers=hd,
              params={"timeMin": BS.iso_utc(s - dt.timedelta(minutes=1)), "timeMax": BS.iso_utc(e), "singleEvents": "true", "q": p["email"]}) or {}
    if not evidence.success(j) or not isinstance(j.get("items"), list):
        return None
    matches = [ev for ev in j["items"] if evidence.event_matches(ev, s, e, guest=p["email"], lookup=True)]
    if len(matches) != 1 or j.get("nextPageToken"):
        return None
    ev = matches[0]
    try: rec = BS.confirm(rec["id"], ev["id"], ev, account_id=acct, generation=gen, link=ev.get("htmlLink"), meet=ev.get("hangoutLink"), action_id=ctx.get("action"))
    except BS.BookingError as ex: raise _ex(ex)
    return _result(rec)

def _live_rec(p, ctx):
    rec = BS.get(p.get("booking_id") or "")
    if not rec: raise hub.ExError("That booking doesn't exist in this workspace.", "Check the booking id.", "not_found")
    acct, gen = _bound(p, ctx)
    try: BS.check_account(rec, acct, gen)
    except BS.BookingError as ex: raise _ex(ex)
    return rec, acct, gen

def _updates(p):
    from .. import booking_notify
    return "all" if booking_notify.resolve(p.get("notify")) else "none"

def _change_event(h, method, rec, ctx, p, headers, **kwargs):
    """A lost write response puts reminders on hold as well as the action itself."""
    try:
        return h.req(method, f"{B}/calendars/{_cal(ctx)}/events/{rec['provider_event_id']}",
                     headers=headers, params={"sendUpdates": _updates(p)}, **kwargs)
    except hub.ExError as exc:
        if exc.kind == "unknown":
            BS.mark_unknown(rec["id"], rec["provider_event_id"], "unconfirmed calendar change")
        raise

def run_cancel(h, p, ctx):
    rec, acct, gen = _live_rec(p, ctx)
    if rec["state"] == "cancelled": return _result(rec)
    note = ""
    if rec["state"] in BS.LIVE:
        if _updates(p) == "all":
            _check_guest(ctx, rec["attendee"])
        reply = _change_event(h, "DELETE", rec, ctx, p, _tok(h, ctx["conn"], evidence.CALENDAR_WRITE))
        if reply and (not evidence.success(reply) or reply.get("status", "cancelled") != "cancelled"
                      or reply.get("id", rec["provider_event_id"]) != rec["provider_event_id"]):
            BS.mark_unknown(rec["id"], rec["provider_event_id"], "unconfirmed cancellation")
            raise hub.ExError("The calendar didn't confirm cancellation. Reminders are paused.",
                              "Check the calendar before trying again.", "unknown")
    elif rec["state"] == "unknown" and rec.get("provider_event_id"):
        raise hub.ExError("The last calendar change hasn't been confirmed.",
                          "Check the original event on the calendar before cancelling it.", "held")
    elif rec["state"] == "unknown": note = " The create had an unknown outcome, so check the calendar for a stray event."
    rec = BS.cancel(rec["id"], p.get("reason") or "", by=ctx.get("action"), provider_readback=rec["state"] in BS.LIVE)
    r = _result(rec); r["wording"] += note; return r

def run_reschedule(h, p, ctx):
    rec, acct, gen = _live_rec(p, ctx)
    if rec["state"] == "cancelled": raise hub.ExError("That booking was cancelled.", "Make a new request instead.", "invalid")
    if rec["state"] == "unknown": raise hub.ExError("The calendar hasn't confirmed the last change, so this booking can't be moved yet.", "Check the calendar first.", "held")
    if rec["state"] in BS.LIVE and _updates(p) == "all":
        _check_guest(ctx, rec["attendee"])
    pp = {**p, "tz": p.get("tz") or rec["tz"]}
    s = _start(pp); mins = int(p.get("minutes") or rec["minutes"] or 30); e = BS.add_minutes(s, mins)
    if s < dt.datetime.now(dt.timezone.utc) and not p.get("_allow_past"): raise hub.ExError("That time has already passed.", "Pick a future time.", "invalid")
    hd = _tok(h, ctx["conn"])
    if busy(h, ctx, hd, s, e): raise hub.ExError(f"You're no longer free at {s.strftime('%a %d %b %H:%M')}.", "Ask for free slots and pick another.", "invalid")
    try:
        BS.collision(s, e, exclude=rec["id"], account=acct)
        j = None
        if rec["state"] in BS.LIVE:
            j = _change_event(h, "PATCH", rec, ctx, p, hd,
                              json_body={"start": {"dateTime": s.isoformat(), "timeZone": pp["tz"]}, "end": {"dateTime": e.isoformat(), "timeZone": pp["tz"]}}) or {}
            if not evidence.event_matches(j, s, e, guest=rec["attendee"], event_id=rec["provider_event_id"]):
                BS.mark_unknown(rec["id"], rec["provider_event_id"], "unconfirmed move")
                raise hub.ExError("The calendar didn't confirm the new time. Reminders are paused.",
                                  "Check the calendar before trying again.", "unknown")
        rec = BS.reschedule(rec["id"], s, mins, pp["tz"], readback=j, account_id=acct, generation=gen, by=ctx.get("action"))
    except BS.BookingError as ex: raise _ex(ex)
    return _result(rec)

def practice(method, url, body):
    if url.endswith("/freeBusy"):
        t = dt.datetime.fromisoformat(body["timeMin"]); d = (t + dt.timedelta(days=1)).date()
        bs = dt.datetime.combine(d, dt.time(9), dt.timezone.utc)
        return {"calendars": {"practice": {"busy": [{"start": bs.isoformat(), "end": (bs + dt.timedelta(hours=2)).isoformat()}]}}}
    if "/events/" in url:
        eid = url.rsplit("/", 1)[1]
        return {} if method == "DELETE" else {"id": eid, "status": "confirmed", "htmlLink": "", "hangoutLink": ""}
    if url.endswith("/events"):
        if method == "GET": return {"items": []}
        eid = f"practice_ev_{uuid.uuid4().hex[:6]}"; return {"id": eid, "status": "confirmed", "htmlLink": "", "hangoutLink": ""}
    return {}

def _t(c):
    # Read free/busy only. Calendar metadata needs an extra scope members have not granted.
    h = hub.Http("booking", "live")
    now = dt.datetime.now(dt.timezone.utc)
    try:
        busy(h, {"mode": "live", "conn": c}, _tok(h, c), now, now + dt.timedelta(hours=1))
    except hub.ExError:
        return False, "I couldn't verify availability. Check the selected calendar and reconnect if needed."
    return True, "calendar availability readable"

def _d_book(p):
    return (f"REQUEST to book '{p.get('title') or 'Call'}' with {p.get('email')} for {_label(p)}. Not booked yet: it becomes CONFIRMED only when Google returns "
            f"the event" + (", and only then is the invite (Meet link) emailed" if p.get("notify", True) else ""))   # S3: the card's notify line says whether anyone is emailed
def _d_cancel(p):
    r = BS.get(p.get("booking_id") or "")
    if not r: return "Cancel a booking"
    notice = " and email the cancellation" if r["state"] in BS.LIVE and _updates(p) == "all" else ". Nobody is notified."
    return f"Cancel the {r['state']} booking with {r['attendee']} on {BS.when_label(r)}{notice}"
def _d_move(p):
    r = BS.get(p.get("booking_id") or "")
    if not r: return "Reschedule a booking"
    notice = " and email the update" if r["state"] in BS.LIVE and _updates(p) == "all" else ". Nobody is notified."
    when = _label({**p, "tz": p.get("tz") or r["tz"]})
    return f"Move the {r['state']} booking with {r['attendee']} from {BS.when_label(r)} to {when}{notice}"

# Phase H, part 2: no "verify" here. Every Google Calendar read needs a fresh access token first, and that token exchange is a POST, which
# a read-back may never issue. The booking row is only CONFIRMED from Google's own answer carrying the event id (run_book / readback_book).
_NO_TOKEN = "Reading the event back needs a fresh Google access token first, and that token request is not a read, so a read-back may not make it."
hub.area("booking", "Calendar booking", "google_calendar", {
    "events": {"gate": None, "run": run_events, "describe": lambda p: f"Read what's on your Google Calendar {p.get('label') or ''}".strip()},
    "slots": {"gate": None, "run": run_slots, "describe": lambda p: f"Read free {p.get('minutes') or 30}-min slots for the next {p.get('days') or 5} working days"},
    "book": {"gate": "send", "run": run_book, "no_verify": _NO_TOKEN, "describe": _d_book, "readback": readback_book, "prepare": _prep_book,
             "card_note": lambda p: __import__("operator_ai.booking_notify", fromlist=["x"]).line(p.get("notify"), "google")},
    "cancel": {"gate": "send", "run": run_cancel, "no_verify": "A cancel deletes the event from Google Calendar, so there is nothing left to read back.", "describe": _d_cancel, "prepare": _prep_book},
    "reschedule": {"gate": "send", "run": run_reschedule, "no_verify": _NO_TOKEN, "describe": _d_move, "prepare": _prep_book},
}, practice, live_note="Invites go to real people: try it with your own second email first.", test=_t)

def stamp_account(payload):
    """Bind a booking payload to the calendar account it is proposed on (run_book refuses if the account changed by run time)."""
    acct, gen = _acct(hub.ctx_for("booking", hub.mode("booking")))
    return {**payload, "account": acct, "conn_gen": gen}

def propose_book(payload, user, thread_id=None):
    """Other packages: propose a booking (gated: owner tap). The card says REQUEST; the result says CONFIRMED only after readback."""
    return hub.propose("booking", "book", stamp_account(payload), user, thread_id)
def propose_cancel(booking_id, user, thread_id=None, reason="", *, notify=None):
    return hub.propose("booking", "cancel", stamp_account({"booking_id": booking_id, "reason": reason, "notify": notify}), user, thread_id)
def propose_reschedule(booking_id, start, user, thread_id=None, minutes=None, tz=None, fold=None, *, notify=None):
    p = {"booking_id": booking_id, "notify": notify, "start": start.isoformat() if isinstance(start, dt.datetime) else start}
    if minutes: p["minutes"] = int(minutes)
    if tz: p["tz"] = tz
    if fold is not None: p["fold"] = fold
    return hub.propose("booking", "reschedule", stamp_account(p), user, thread_id)

# ------------------------------------------------------------------ time parsing (shared with social_schedule)
TIME = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)\b|\bat\s+(\d{1,2})\b", re.I)
def parse_when(text, z=None, now=None):
    """'tomorrow at 3pm', 'thursday 10:30', '2026-11-03 14:00' -> aware datetime, or None. (DST gap/overlap: see clarify_when.)"""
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

def calendar_range(text, z=None, now=None):
    """K-9: the window a calendar question means: today (default), tomorrow, a named weekday, or this/next week. Returns (start, end, label)."""
    z = z or ZoneInfo("Europe/London"); now = (now or dt.datetime.now(z)).astimezone(z); tl = (text or "").lower()
    d0 = dt.datetime.combine(now.date(), dt.time(0), z)
    if re.search(r"\bnext week\b", tl):
        s = d0 + dt.timedelta(days=7 - now.weekday()); return s, s + dt.timedelta(days=7), "next week"
    if re.search(r"\b(?:this week|the week)\b", tl):
        return now, d0 + dt.timedelta(days=7 - now.weekday()), "this week"
    if "tomorrow" in tl: s, lab = d0 + dt.timedelta(days=1), "tomorrow"
    else:
        s, lab = None, "today"
        for i, d in enumerate(DAYS):
            if re.search(rf"\b(?:next\s+)?{d[:3]}(?:{d[3:]})?\b", tl):
                from ..dates import days_ahead, week_later
                s, lab = d0 + dt.timedelta(days=days_ahead(i, now.weekday(), week_later(tl))), "on " + d.title(); break
        if s is None: s = d0
    return s, s + dt.timedelta(days=1), f"{lab} ({s.strftime('%a %d %b').replace(' 0', ' ')})"

def _day_named(text, z=None, now=None):
    """The date of a day the text names ('Friday', 'tomorrow', 'next Monday'), or None. Used when the text has a day but no time."""
    z = z or ZoneInfo("Europe/London"); now = (now or dt.datetime.now(z)).astimezone(z)
    tl = (text or "").lower()
    if "tomorrow" in tl: return now.date() + dt.timedelta(days=1)
    if re.search(r"\btoday\b", tl): return now.date()
    for i, d in enumerate(DAYS):
        if re.search(rf"\b(next\s+)?{d[:3]}(?:{d[3:]})?\b", tl):
            from ..dates import days_ahead, week_later
            return now.date() + dt.timedelta(days=days_ahead(i, now.weekday(), week_later(tl)))
    return None

def clarify_when(when):
    """None when the parsed wall time is fine; otherwise the question to ask (DST gap or overlap) instead of guessing."""
    if when is None: return None
    try: BS.resolve_local(when.replace(tzinfo=None), when.tzinfo); return None
    except BS.BookingError as e: return f"{e} {e.fix}"

# ------------------------------------------------------------------ chat
_NAME = re.compile(r"\bwith\s+(?:(?:my|our|the)\s+)?(?:(?:lead|client|prospect|contact|customer)\s+)?((?:DEMO\s+)?[A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+)?)")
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
    """No email on file: log the call REQUEST in the pipeline (internal), draft the confirmation, and ask for the email. Nothing is sent."""
    from .. import office
    first = name.replace("DEMO ", "").split()[0]
    wl = when.strftime("%A %d %b at %H:%M").replace(" 0", " ") if when else "the time you agree"
    note = ""
    try:
        office._deals_init()
        from .. import db
        r = db.q("SELECT id FROM office_deals WHERE lower(name)=lower(?) ORDER BY updated DESC LIMIT 1", (name,), one=True)
        p = {"name": name, "stage": "call_booked", "next_step": f"Sales call {wl} (requested, not yet on the calendar)", "source": "chat"}
        if when: p["due"] = when.date().isoformat()
        office.update_deal(user, r["id"], p) if r else office.add_deal(user, p)
        note = f"Logged in your pipeline: **{name}** is now at *Call booked* ({wl}, requested: no calendar event yet). [Open pipeline](#/pipeline)"
    except Exception: note = "I couldn't update the pipeline just now, so add it there when you get a sec."
    turn.step(sid, label=f"Call with {name} requested ({wl})", status="done")
    draft = (f"Hey {first}, great chatting. I've pencilled in {wl} (UK time) for our call and I'll send the calendar invite to confirm it. It's a relaxed 30-minute call: "
             f"we'll look at where you are now, what's got in the way before, and whether working together is a fit. No pressure either way. "
             f"Reply here if the time stops working and I'll move it. Speak then!")
    turn.say(f"{note}\n\n**Confirmation message (draft, not sent):**\n\n> {draft}\n\n"
             f"I don't have {first}'s email, so no calendar invite yet: this is a request, not a confirmed booking. Add it (e.g. 'book {name} {first.lower()}@example.com "
             f"{when.strftime('%a %H:%M') if when else 'Tue 7pm'}') and I'll prepare the invite for your approval. Nothing goes out until you tap Approve.")
    return {"tool": "booking_book", "status": "drafted", "final": True}

def chat(X):
    CAL = r"(?:calendar|call|meeting|demo|appointment|consult(?:ation)?|chat|zoom|meet)"
    R_BOOK = re.compile(r"\b(?:book|schedule|set up|arrange)\b[^?!\n]{0,60}\b" + CAL + r"\b|\b(?:book|schedule)\s+(?:in\s+)?[\w.+'-]+@", re.I)
    R_SLOTS = re.compile(r"\b(?:when am i free|free (?:slots|times)|open (?:slots|times)|my availability|what times? (?:am i|are) (?:free|open)|free on my calendar)\b", re.I)

    R_EVENTS = re.compile(r"\bwhat(?:'s| is| have i got| do i have)\s+(?:on\s+)?(?:in\s+)?my\s+(?:google\s+)?(?:calendar|diary|schedule|agenda)\b|"
                          r"\b(?:show|read|check|open)\s+(?:me\s+)?my\s+(?:google\s+)?(?:calendar|diary|agenda)\b|"
                          r"\bmy\s+(?:google\s+)?(?:calendar|diary|agenda|schedule)\s+(?:for\s+)?(?:today|tomorrow|this week)\b|"
                          r"\bwhat\s+(?:meetings|calls|appointments|events)\s+(?:do i have|have i got|am i in|are on)\b|\bany\s+(?:meetings|calls|appointments)\s+(?:today|tomorrow|this week)\b", re.I)

    def t_events(turn, sid, c, user):
        """K-9: 'what's on my calendar tomorrow' reads the connected Google Calendar. Not connected: the Connect card, nothing invented."""
        if not X._owner_or_coach(turn, sid, user, "Reading the calendar"): return {"tool": "booking_events", "final": True}
        if hub.mode("booking") != "live":
            if "microsoft_calendar" in hub.AREAS and hub.mode("microsoft_calendar") == "live" and not re.search(r"\bgoogle\b", turn.user_text or "", re.I):
                from .. import agent_integrations as _ai   # K-9: only Outlook is connected, so "my calendar" is the Outlook one
                return {**_ai._ms_events(turn, sid, user, X, {"tool": "booking_events", "final": True}), "calendar": "microsoft_calendar"}
            X.connect_card(turn, "booking", user, note="Connect Google Calendar and I'll read it for you.")
            turn.step(sid, label="Google Calendar isn't connected", status="blocked")
            turn.say("Your Google Calendar isn't connected yet, so I can't see what's on it (I won't guess). Tap **Connect** on the card, sign in with Google, "
                     "then ask me again. Nothing was read or changed.")
            return {"tool": "booking_events", "status": "setup", "final": True}
        start, end, label = calendar_range(turn.user_text)
        a = hub.propose("booking", "events", {"start": start.isoformat(), "end": end.isoformat(), "label": label}, user, turn.tid)
        if a["status"] != "done":
            X.action_card(turn, a, user); turn.step(sid, label="Couldn't read the calendar", status="failed")
            turn.say((a.get("error") or {}).get("message") or "I couldn't read your calendar just now. Nothing was changed."); return {"tool": "booking_events", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "booking", f"Your calendar {label}", [["when", "When"], ["title", "What"]], rows, X.mode_line("booking"))
        turn.step(sid, label=f"Read {len(rows)} event{'s' if len(rows) != 1 else ''} {label}", status="done")
        if not rows: turn.say(f"Nothing on your Google Calendar {label}. Nothing was changed.")
        else:
            lines = "\n".join(f"- {r['when']}: {r['title']}" for r in rows[:10])
            more = f"\n- …and {len(rows) - 10} more (see the table)" if len(rows) > 10 else ""
            turn.say(f"You have {len(rows)} thing{'s' if len(rows) != 1 else ''} on your Google Calendar {label}:\n{lines}{more}\n\nNothing was changed.")
        return {"tool": "booking_events", "status": "done", "final": True}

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
        q = clarify_when(when)
        if q: turn.step(sid, label="Which time did you mean?", status="done"); turn.say(q + " Nothing has been booked."); return {"tool": "booking_book", "final": True}
        if not when:   # t980u: "book a call for Friday" names a day but no time: keep the day and ask for the time, book nothing
            d = _day_named(turn.user_text)
            if d:
                who = _who_named(turn.user_text)
                turn.step(sid, label="Which time on " + d.strftime("%A") + "?", status="done")
                turn.say(f"What time on {d.strftime('%A')} {d.day} {d.strftime('%b')} suits you" + (f" for the call with {who}" if who else "") + "? Say e.g. '" + d.strftime("%A") + " at 3pm'. Nothing has been booked yet.")
                return {"tool": "booking_book", "final": True}
        if not em:
            from .. import lead_lookup as _ll   # audit 596beae5 item 5: a stored lead named in the request is looked up, never asked for
            _lead = _ll.first(turn.user_text)
            nm = (_lead or {}).get("name") or _who_named(turn.user_text)
            hit = ((_lead or {}).get("email") if EMAIL.fullmatch((_lead or {}).get("email") or "") else None) or (_lookup_email(nm) if nm else None)
            if hit: em = [hit]
            elif nm: return _book_by_name(X, turn, sid, user, nm, when)
            else: turn.say("Who's the call with? e.g. 'book a call with sam@example.com tomorrow at 3pm'."); return {"tool": "booking_book", "final": True}
        if not when: return t_slots(turn, sid, c, user)
        title = "Call"
        m = re.search(r"\b(discovery|strategy|sales|onboarding|intro|demo|consultation)\b", turn.user_text, re.I)
        if m: title = m.group(1).title() + (" call" if m.group(1).lower() not in ("demo", "consultation") else "")
        mins = int((re.search(r"\b(15|20|30|45|60)[ -]?min", turn.user_text) or [None, 30])[1])
        a = X.propose_and_report(turn, sid, user, "booking", "book", stamp_account({"email": em[0], "start": when.isoformat(), "minutes": mins, "title": title}), "Calendar invite",
                                 lambda a: f"{(a.get('result') or {}).get('wording') or 'Confirmed.'} {X.mode_line('booking')}")
        return {"tool": "booking_book", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if R_BOOK.search(t) and not EMAIL.search(t) and _who_named(t) and not re.search(r"\b(?:ghl|gohighlevel|highlevel|calendly)\b", t, re.I):
            return ({"action": "tools", "say": "", "calls": [{"tool": "booking_book"}]}, "fast")
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if re.search(r"\b(?:ghl|gohighlevel|highlevel)\b", t, re.I): return None
        if R_EVENTS.search(t) and not R_SLOTS.search(t): return go("booking_events")
        if R_SLOTS.search(t): return go("booking_slots")
        if R_BOOK.search(t) and EMAIL.search(t): return go("booking_book")
    X.add_area_chat({"booking_slots": t_slots, "booking_book": t_book, "booking_events": t_events}, "Calendar", fast,
                    "- booking_events: read what's on the owner's connected Google Calendar for a day or this week (read-only). booking_slots: free 30-min slots on the owner's Google Calendar. booking_book: request a call with someone by email at a time; the invite is sent only after the owner's tap and the booking is confirmed only when the calendar returns the event. args: none")
