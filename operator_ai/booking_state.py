"""One account-bound booking state model (Package 12). Every call booking in a workspace is a row here, and the row says the truth:

  requested  -> the owner (or a lead) asked for a time; NOTHING is on a calendar yet, nobody has been invited
  confirmed  -> the calendar provider returned an event id and we read the event back; the invite went out
  rescheduled-> a confirmed event was moved (provider readback again); still a live booking
  cancelled  -> the event was removed; reminders stop (reminders_allowed() is False)
  unknown    -> the create call timed out after it may have reached the provider: held with the request id, never retried blindly
  recorded_local -> written ONLY to the in-app local calendar because no calendar provider is connected: nobody was invited and no
                provider confirmed anything. It holds the slot (so the app never double-books it) but is NOT a booking: no "you're
                booked" copy, no reminders, no CRM booked stage, no Schedule pixel, a TENTATIVE ICS that says so.
  owner_reported -> the owner says they arranged this time with the person directly (lead inbox / phone). Shown as "arranged by
                you, not confirmed by a calendar provider": a neutral time reminder may run (the person agreed the time with the
                owner) but it never reads as provider-confirmed and the Schedule pixel never fires for it.

Times are timezone-aware (zoneinfo). A local wall time that does not exist (spring-forward gap) or exists twice (autumn fallback)
is never guessed: resolve_local() raises NonexistentLocalTime / AmbiguousLocalTime with the choices to put to the person.
Rows live in the bound tenant's database, so bookings are isolated per workspace like everything else in db.py.

Other packages (13 pre-call stack, 27 confirmation page) should call: get, list_bookings, reminders_allowed, wording, ics,
confirmed_ics, local_start. They must not call confirm() themselves: only the calendar adapter (areas/booking.py) does, with
the provider's event id and readback in hand."""
from __future__ import annotations
import datetime as dt, hashlib, hmac, json, secrets, time
from zoneinfo import ZoneInfo
from . import db

STATES = ("requested", "confirmed", "rescheduled", "cancelled", "unknown", "recorded_local", "owner_reported")
HOLDING = ("requested", "confirmed", "rescheduled", "unknown", "recorded_local", "owner_reported")   # states that keep a slot: a second booking there is a collision
LIVE = ("confirmed", "rescheduled")                               # provider-confirmed states (the only "booked" ones)
UNCONFIRMED_HOLDS = ("recorded_local", "owner_reported")         # hold a slot, never provider-confirmed
REMINDER_STATES = LIVE + ("owner_reported",)                      # a neutral time reminder may run (never "you are booked" for owner_reported)
UTC = dt.timezone.utc

SCHEMA = """CREATE TABLE IF NOT EXISTS bookings(id TEXT PRIMARY KEY, state TEXT, attendee TEXT, title TEXT, start_utc TEXT, end_utc TEXT, tz TEXT,
  minutes INTEGER, provider TEXT, provider_event_id TEXT, calendar_account TEXT, conn_generation TEXT, mode TEXT, action_id TEXT,
  request_id TEXT, readback TEXT, link TEXT, meet TEXT, note TEXT, reminders_active INTEGER DEFAULT 0, history TEXT, created REAL, updated REAL)"""
def _init(): db.x(SCHEMA); db.x("CREATE INDEX IF NOT EXISTS bookings_start ON bookings(start_utc)")

class BookingError(ValueError):
    kind = "invalid"
    def __init__(self, msg, fix="", choices=None):
        super().__init__(msg); self.fix, self.choices = fix, list(choices or [])
class NonexistentLocalTime(BookingError):
    kind = "clarify"
class AmbiguousLocalTime(BookingError):
    kind = "clarify"
class AccountSwap(BookingError):
    kind = "gate"
class NotConfirmed(BookingError):
    kind = "invalid"
class Collision(BookingError):
    kind = "invalid"

# ------------------------------------------------------------------ time handling
def zone(name): return ZoneInfo(name or "Europe/London")

def classify_local(naive: dt.datetime, z) -> str:
    """'ok' | 'nonexistent' (spring-forward gap) | 'ambiguous' (autumn fallback, happens twice) for a naive wall time in zone z."""
    a, b = naive.replace(tzinfo=z, fold=0), naive.replace(tzinfo=z, fold=1)
    if a.utcoffset() == b.utcoffset(): return "ok"
    back = a.astimezone(UTC).astimezone(z)
    return "nonexistent" if back.replace(tzinfo=None) != naive else "ambiguous"

def resolve_local(naive: dt.datetime, z, fold=None) -> dt.datetime:
    """Aware datetime for a wall time, or a clarification error. fold=0/1 picks the first/second occurrence of an ambiguous time."""
    if naive.tzinfo is not None: return naive
    z = zone(z) if isinstance(z, str) else z
    c = classify_local(naive, z)
    if c == "nonexistent":
        a = naive.replace(tzinfo=z, fold=0).astimezone(UTC).astimezone(z); before = (naive - dt.timedelta(hours=1)).replace(tzinfo=z)
        raise NonexistentLocalTime(f"{naive.strftime('%H:%M')} on {naive.strftime('%a %d %b %Y')} doesn't exist in {z.key}: the clocks go forward then.",
                                   f"Pick {before.strftime('%H:%M')} or {a.strftime('%H:%M')} instead.", [before.isoformat(), a.isoformat()])
    if c == "ambiguous" and fold is None:
        a, b = naive.replace(tzinfo=z, fold=0), naive.replace(tzinfo=z, fold=1)
        raise AmbiguousLocalTime(f"{naive.strftime('%H:%M')} on {naive.strftime('%a %d %b %Y')} happens twice in {z.key}: the clocks go back then.",
                                 f"Say which one: the first ({a.strftime('%H:%M %Z')}, UTC{a.strftime('%z')}) or the second ({b.strftime('%H:%M %Z')}, UTC{b.strftime('%z')}).",
                                 [a.isoformat(), b.isoformat()])
    return naive.replace(tzinfo=z, fold=int(fold or 0))

def parse_start(value, tz=None, fold=None) -> dt.datetime:
    """ISO string or datetime -> aware UTC-comparable datetime. A naive value is resolved in tz (never silently guessed)."""
    s = dt.datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if s.tzinfo is None: s = resolve_local(s, zone(tz), fold)
    return s

def add_minutes(t: dt.datetime, minutes) -> dt.datetime:
    """Absolute arithmetic (via UTC), so an interval across a DST change is the real length, not wall-clock arithmetic."""
    return (t.astimezone(UTC) + dt.timedelta(minutes=int(minutes))).astimezone(t.tzinfo)

def iso_utc(t: dt.datetime) -> str: return t.astimezone(UTC).isoformat().replace("+00:00", "Z")
def _p(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def local_start(rec) -> dt.datetime: return _p(rec["start_utc"]).astimezone(zone(rec.get("tz")))
def local_end(rec) -> dt.datetime: return _p(rec["end_utc"]).astimezone(zone(rec.get("tz")))
def when_label(rec) -> str:
    s = local_start(rec); z = rec.get("tz") or "Europe/London"
    return s.strftime("%a %d %b %Y %H:%M") + (" UK" if z == "Europe/London" else f" {s.strftime('%Z')} ({z})")

# ------------------------------------------------------------------ account binding
def account_fingerprint(conn: dict | None, mode="live") -> tuple[str, str]:
    """(calendar account id, connection generation). The id is the non-secret calendar id; the generation is a digest of the whole
    credential set, so a swapped refresh token / client or a different calendar id changes it. No secret value is stored."""
    if mode != "live" or not conn: return ("practice", "practice")
    acct = str(conn.get("calendar_id") or "primary")
    gen = hashlib.sha256(json.dumps(sorted((k, hashlib.sha256(str(v).encode()).hexdigest()) for k, v in conn.items() if v), default=str).encode()).hexdigest()[:16]
    return (acct, gen)

def check_account(rec, account_id, generation):
    """The calendar the request was made on must be the calendar it is confirmed on."""
    if rec.get("calendar_account") and (rec["calendar_account"] != account_id or rec.get("conn_generation") != generation):
        raise AccountSwap("The calendar account changed after this booking was requested, so nothing was booked.",
                          "Check the Calendar booking connection, then ask for the booking again on the right account.")

# ------------------------------------------------------------------ records
def _row(r):
    if not r: return None
    r = dict(r)
    for k in ("readback", "history"):
        try: r[k] = json.loads(r[k]) if r.get(k) else ({} if k == "readback" else [])
        except ValueError: r[k] = {} if k == "readback" else []
    r["reminders_active"] = bool(r.get("reminders_active"))
    return r

def get(bid):
    _init(); return _row(db.q("SELECT * FROM bookings WHERE id=?", (bid,), one=True))

def list_bookings(state=None, attendee=None, limit=200):
    _init(); sql, args = "SELECT * FROM bookings WHERE 1=1", []
    if state: sql += " AND state=?"; args.append(state)
    if attendee: sql += " AND lower(attendee)=lower(?)"; args.append(attendee)
    return [_row(r) for r in db.q(sql + " ORDER BY start_utc LIMIT ?", (*args, int(limit)))]

def _hist(rec, ev, **kw):
    h = list(rec.get("history") or []); h.append({"at": time.time(), "event": ev, **kw}); return h

def _set(bid, **fields):
    rec = get(bid)
    if not rec: raise BookingError("No such booking.", "Check the booking id.")
    fields["updated"] = time.time()
    for k in ("readback", "history"):
        if k in fields and not isinstance(fields[k], str): fields[k] = json.dumps(fields[k], default=str)
    if "reminders_active" in fields: fields["reminders_active"] = 1 if fields["reminders_active"] else 0
    db.x("UPDATE bookings SET " + ", ".join(f"{k}=?" for k in fields) + " WHERE id=?", (*fields.values(), bid))
    return get(bid)

def holds(start: dt.datetime, end: dt.datetime, exclude=None, account=None):
    """Bookings in a holding state that overlap [start, end) (optionally on one calendar account). Used as busy time."""
    _init()
    rows = db.q("SELECT * FROM bookings WHERE state IN (%s) AND end_utc>? AND start_utc<?" % ",".join("?" * len(HOLDING)), (*HOLDING, iso_utc(start), iso_utc(end)))
    out = [_row(r) for r in rows if r["id"] != exclude and (not account or r["calendar_account"] in (account, None, ""))]
    return out

def collision(start, end, exclude=None, account=None):
    """Raise Collision when a held booking overlaps the slot (an unknown-outcome booking is described as such)."""
    for h in holds(start, end, exclude, account):
        if h["state"] == "unknown":
            raise Collision(f"An earlier booking attempt at {when_label(h)} (request {h['request_id'] or h['id']}) had an unknown outcome, so I won't create a second event.",
                            "Check the calendar for that event first; cancel the held booking or confirm it, then ask again.")
        raise Collision(f"That slot already holds a {h['state']} booking with {h['attendee']} ({when_label(h)}).", "Ask for free slots and pick another time.")

def request_window(attendee, start, minutes=30, tz="Europe/London", title="Call", *, account_id="practice", generation="practice", mode="practice",
                   action_id=None, note=None, fold=None, provider="google_calendar", check_collision=True):
    """Create a REQUEST. It never says booked: no event exists, nobody has been invited. Returns the record (state 'requested')."""
    _init(); z = zone(tz)
    s = parse_start(start, tz, fold); e = add_minutes(s, minutes or 30)
    if check_collision: collision(s, e, account=account_id)
    bid = "bk_" + secrets.token_hex(5); now = time.time()
    db.x("INSERT INTO bookings(id,state,attendee,title,start_utc,end_utc,tz,minutes,provider,provider_event_id,calendar_account,conn_generation,mode,action_id,"
         "request_id,readback,link,meet,note,reminders_active,history,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (bid, "requested", (attendee or "").strip().lower(), title or "Call", iso_utc(s), iso_utc(e), z.key, int(minutes or 30), provider, None, account_id, generation,
          mode, action_id, None, "{}", None, None, note, 0, json.dumps([{"at": now, "event": "requested", "by": action_id}]), now, now))
    return get(bid)

def _record_unconfirmed(state, attendee, start, minutes, tz, title, *, provider, account_id, note, action_id, fold, by, reminders):
    _init(); z = zone(tz)
    s = parse_start(start, tz, fold); e = add_minutes(s, minutes or 30)
    collision(s, e, account=account_id)
    bid = "bk_" + secrets.token_hex(5); now = time.time()
    db.x("INSERT INTO bookings(id,state,attendee,title,start_utc,end_utc,tz,minutes,provider,provider_event_id,calendar_account,conn_generation,mode,action_id,"
         "request_id,readback,link,meet,note,reminders_active,history,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (bid, state, (attendee or "").strip().lower(), title or "Call", iso_utc(s), iso_utc(e), z.key, int(minutes or 30), provider, None, account_id, account_id,
          "local", action_id, None, "{}", None, None, note, 1 if reminders else 0, json.dumps([{"at": now, "event": state, "by": by or action_id}]), now, now))
    return get(bid)

def record_local(attendee, start, minutes=30, tz="Europe/London", title="Call", *, local_event_id=None, action_id=None, note=None, fold=None, by=None):
    """The in-app local calendar holds this time (no calendar provider connected). NOT a booking: nobody was invited, nothing confirmed."""
    rec = _record_unconfirmed("recorded_local", attendee, start, minutes, tz, title, provider="local_calendar", account_id="local",
                              note=note or "recorded on the in-app calendar only; no calendar provider connected", action_id=action_id, fold=fold, by=by, reminders=False)
    if local_event_id: rec = _set(rec["id"], request_id=str(local_event_id))
    return rec

def record_owner_reported(attendee, start, minutes=30, tz="Europe/London", title="Call", *, by=None, note=None, fold=None, action_id=None):
    """The owner says they arranged this time with the person. Distinct from provider-confirmed (no event id, no readback)."""
    return _record_unconfirmed("owner_reported", attendee, start, minutes, tz, title, provider="owner", account_id="owner",
                               note=note or "time set by the owner; not confirmed by a calendar provider", action_id=action_id, fold=fold, by=by, reminders=True)

def is_unconfirmed_hold(bid_or_rec) -> bool:
    rec = bid_or_rec if isinstance(bid_or_rec, dict) else get(bid_or_rec)
    return bool(rec and rec["state"] in UNCONFIRMED_HOLDS)

def bind_action(bid, action_id): return _set(bid, action_id=action_id)
def set_request_id(bid, request_id): return _set(bid, request_id=request_id)

def confirm(bid, provider_event_id, readback: dict, *, account_id, generation, link=None, meet=None, action_id=None):
    """requested/unknown -> confirmed. Only with the provider's event id AND its readback of that event (id must match)."""
    rec = get(bid)
    if not rec: raise BookingError("No such booking.", "Check the booking id.")
    if rec["state"] in ("cancelled",): raise NotConfirmed("This booking was cancelled; it can't be confirmed.", "Make a new request.")
    if not provider_event_id or not isinstance(readback, dict) or not readback: raise NotConfirmed("No provider event id / readback, so this stays a request.", "Check the calendar; nothing is confirmed.")
    if str(readback.get("id") or "") != str(provider_event_id): raise NotConfirmed("The calendar's readback doesn't match the event id, so this stays a request.", "Check the calendar before trying again.")
    if rec["state"] not in UNCONFIRMED_HOLDS: check_account(rec, account_id, generation)   # a local/owner hold had no provider account to swap
    return _set(bid, state="confirmed", provider_event_id=str(provider_event_id), readback=readback, link=link, meet=meet, reminders_active=1,
                calendar_account=account_id, conn_generation=generation, action_id=action_id or rec.get("action_id"),
                history=_hist(rec, "confirmed", event_id=str(provider_event_id), by=action_id))

def mark_unknown(bid, request_id, detail=""):
    """The create call may have reached the provider. Hold the booking: no reminders, no second create until a person checks."""
    rec = get(bid)
    if not rec: raise BookingError("No such booking.", "Check the booking id.")
    return _set(bid, state="unknown", request_id=request_id, reminders_active=0, history=_hist(rec, "unknown", request_id=request_id, detail=detail[:200]))

def cancel(bid, reason="", by=None, provider_readback=None):
    """-> cancelled. Reminders stop (reminders_allowed() turns False). The provider delete is the adapter's job (areas/booking.py cancel op)."""
    rec = get(bid)
    if not rec: raise BookingError("No such booking.", "Check the booking id.")
    if rec["state"] == "cancelled": return rec
    return _set(bid, state="cancelled", reminders_active=0, history=_hist(rec, "cancelled", reason=reason[:200], by=by, readback=bool(provider_readback)))

def reschedule(bid, new_start, minutes=None, tz=None, *, readback=None, account_id=None, generation=None, fold=None, by=None):
    """Move a booking. A requested booking just changes its times (still a request). A confirmed one needs the provider's readback
    of the moved event (same id) and the same account, and becomes 'rescheduled' (still live, reminders follow the new time)."""
    rec = get(bid)
    if not rec: raise BookingError("No such booking.", "Check the booking id.")
    if rec["state"] == "cancelled": raise BookingError("This booking was cancelled.", "Make a new request instead.")
    z = tz or rec["tz"]; mins = int(minutes or rec["minutes"] or 30)
    s = parse_start(new_start, z, fold); e = add_minutes(s, mins)
    collision(s, e, exclude=bid, account=rec.get("calendar_account"))
    fields = dict(start_utc=iso_utc(s), end_utc=iso_utc(e), tz=zone(z).key, minutes=mins)
    if rec["state"] in LIVE:
        if not isinstance(readback, dict) or str(readback.get("id") or "") != str(rec["provider_event_id"] or ""):
            raise NotConfirmed("The calendar didn't confirm the move, so the booking keeps its old time.", "Check the calendar before trying again.")
        check_account(rec, account_id, generation)
        fields.update(state="rescheduled", readback=readback, reminders_active=1)
    return _set(bid, **fields, history=_hist(rec, "rescheduled", start=iso_utc(s), by=by))

# ------------------------------------------------------------------ provider confirmation signals (Package 12/13)
# What may move a booking to CONFIRMED. Only an authenticated provider answer counts:
#   webhook_signature -> a provider webhook whose signature verified against the member's own signing key
#   api_readback      -> an authenticated API read (the member's live connection) that returned the event
# Everything a browser can produce on its own stays PENDING: the lead's "I've booked" click (self_reported), the calendar's redirect
# back to our page (redirect), a ?booked=1 query string (query_string) and a visit to the thank-you page (thank_you_page).
AUTH_SIGNALS = ("webhook_signature", "api_readback")
PENDING_SIGNALS = ("self_reported", "redirect", "query_string", "thank_you_page")

def signal_confirms(kind, verified=False) -> bool:
    """True only for an authenticated provider signal that actually verified."""
    return kind in AUTH_SIGNALS and verified is True

def verify_calendly_signature(raw: bytes, header: str, key: str, now=None, tolerance=180) -> bool:
    """Calendly-Webhook-Signature: 't=<unix>,v1=<hex hmac-sha256(key, f"{t}.{body}")>'. False on a missing key/header, a bad MAC
    or a timestamp outside the tolerance (replay)."""
    if not key or not header or raw is None: return False
    parts = dict(x.split("=", 1) for x in str(header).split(",") if "=" in x)
    t, sig = parts.get("t", "").strip(), parts.get("v1", "").strip()
    if not t.isdigit() or not sig: return False
    if abs((now or time.time()) - int(t)) > tolerance: return False
    body = raw if isinstance(raw, bytes) else str(raw).encode()
    want = hmac.new(str(key).encode(), t.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, sig)

def confirm_from_provider(*, kind, verified, provider, event_id, readback, attendee, start, minutes=30, tz="Europe/London", title="Call",
                          account_id, generation, booking_id=None, action_id=None):
    """requested -> confirmed from an authenticated provider signal (see AUTH_SIGNALS). Any other signal raises NotConfirmed and the
    booking stays pending. Reuses `booking_id` when given (same account), else records the provider's event as a new booking."""
    if not signal_confirms(kind, verified):
        raise NotConfirmed(f"A '{kind}' signal is not an authenticated provider confirmation, so this stays pending.",
                           "Wait for the calendar's signed webhook or an authenticated read-back of the event.")
    if not event_id: raise NotConfirmed("The provider signal carried no event id, so this stays pending.", "Check the calendar.")
    _init()
    rec = get(booking_id) if booking_id else None
    if rec is None:
        rec = next((r for r in list_bookings(attendee=attendee) if r.get("provider_event_id") == str(event_id)), None)
    if rec is None:
        rec = request_window(attendee, start, minutes, tz, title, account_id=account_id, generation=generation, mode="live",
                             action_id=action_id, provider=provider, check_collision=False, note=f"recorded from {provider} {kind}")
    if rec["state"] in LIVE and rec.get("provider_event_id") == str(event_id): return rec   # replayed webhook / second read-back: no change
    rb = dict(readback or {}); rb["id"] = str(event_id); rb["_signal"] = kind
    return confirm(rec["id"], str(event_id), rb, account_id=account_id, generation=generation, action_id=action_id)

# ------------------------------------------------------------------ hooks for other packages
def reminders_allowed(bid_or_rec) -> bool:
    """Package 13 checks this before every reminder: True for a confirmed/rescheduled booking that is still live, and for a time the owner
    reported arranging directly (neutral reminder wording only). Never for a request, an unknown outcome, a local-calendar-only record or a
    cancellation."""
    rec = bid_or_rec if isinstance(bid_or_rec, dict) else get(bid_or_rec)
    return bool(rec and rec["state"] in REMINDER_STATES and rec.get("reminders_active"))

def is_confirmed(bid_or_rec) -> bool:
    rec = bid_or_rec if isinstance(bid_or_rec, dict) else get(bid_or_rec)
    return bool(rec and rec["state"] in LIVE and rec.get("provider_event_id"))

WORDS = {"requested": "requested", "confirmed": "confirmed", "rescheduled": "confirmed (moved)", "cancelled": "cancelled", "unknown": "unknown",
         "recorded_local": "recorded locally, not confirmed", "owner_reported": "owner reported, not provider-confirmed"}
def wording(rec) -> dict:
    """Copy helpers: the words other packages must use. 'requested' never reads as booked; 'confirmed' only with an event id."""
    st = rec["state"]; w = when_label(rec); who = rec.get("attendee") or "the guest"; t = rec.get("title") or "Call"
    prac = " PRACTICE (simulated, nothing sent)" if rec.get("mode") == "practice" else ""
    if st == "requested":
        d = dict(status_word="requested", headline="Call requested, not yet confirmed",
                 line=f"{t} with {who} REQUESTED for {w}. Not on the calendar yet and no invite has gone out; it becomes confirmed only when the calendar returns the event.",
                 guest_line=f"Request received for {w}. We'll confirm your time by email.", booked=False)
    elif st in LIVE:
        d = dict(status_word="confirmed", headline="Call confirmed" + (" (moved)" if st == "rescheduled" else ""),
                 line=f"{t} with {who} CONFIRMED for {w} (calendar event {rec.get('provider_event_id')}); the invite was emailed." + (" This is the moved time." if st == "rescheduled" else ""),
                 guest_line=f"Your call is confirmed for {w}." + (" (This is the new time.)" if st == "rescheduled" else ""), booked=True)
    elif st == "recorded_local":
        d = dict(status_word="recorded locally", headline="Time held on your in-app calendar, not confirmed",
                 line=f"{t} with {who} for {w} is RECORDED LOCALLY on the in-app calendar only: no calendar provider is connected, nobody was invited and nothing confirmed it. Connect a calendar (or tell the person yourself) before treating it as booked.",
                 guest_line=f"Request received for {w}. We'll confirm your time by email.", booked=False)
    elif st == "owner_reported":
        d = dict(status_word="owner reported", headline="Time arranged by you, not confirmed by a calendar provider",
                 line=f"{t} with {who} for {w}: you REPORTED arranging this time directly. No calendar provider confirmed it (no event id), so it is shown as owner-reported, never as calendar-confirmed.",
                 guest_line=f"Your call time is {w}, as arranged with the team.", booked=False)
    elif st == "cancelled":
        d = dict(status_word="cancelled", headline="Call cancelled", line=f"{t} with {who} on {w} was CANCELLED; reminders have stopped.",
                 guest_line=f"Your call on {w} has been cancelled.", booked=False)
    else:
        d = dict(status_word="unknown", headline="Booking outcome unknown",
                 line=f"{t} with {who} for {w}: the calendar didn't answer in time (request {rec.get('request_id') or rec['id']}), so it's UNKNOWN whether the event exists. Check the calendar before anything else.",
                 guest_line=f"We're confirming your time for {w}.", booked=False)
    d["line"] += prac; d["state"] = st; d["id"] = rec["id"]; d["when"] = w
    return d

def _esc(s): return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
def ics(rec, organizer=None, uid_domain="operator-ai") -> str:
    """iCalendar text that reflects the TRUE state: a request is TENTATIVE (and says so), confirmed is CONFIRMED, cancelled is a
    METHOD:CANCEL with STATUS:CANCELLED. Times are UTC, so the file means the same instant in every timezone."""
    st = rec["state"]; status = {"requested": "TENTATIVE", "unknown": "TENTATIVE", "confirmed": "CONFIRMED", "rescheduled": "CONFIRMED", "cancelled": "CANCELLED",
                                 "recorded_local": "TENTATIVE", "owner_reported": "TENTATIVE"}[st]
    method = "CANCEL" if st == "cancelled" else "REQUEST"
    f = lambda s: _p(s).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    title = rec.get("title") or "Call"
    if st == "owner_reported": title = f"Arranged with the team (not calendar-confirmed): {title}"
    elif status == "TENTATIVE": title = f"TENTATIVE (not yet confirmed): {title}"
    seq = sum(1 for h in rec.get("history") or [] if h.get("event") in ("rescheduled", "cancelled"))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//operator-ai//booking//EN", f"METHOD:{method}", "BEGIN:VEVENT",
             f"UID:{rec['id']}@{uid_domain}", f"DTSTAMP:{dt.datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}", f"DTSTART:{f(rec['start_utc'])}", f"DTEND:{f(rec['end_utc'])}",
             f"SEQUENCE:{seq}", f"STATUS:{status}", f"SUMMARY:{_esc(title)}", f"X-OPERATOR-BOOKING-STATE:{st}"]
    if rec.get("attendee"): lines.append(f"ATTENDEE;ROLE=REQ-PARTICIPANT:mailto:{rec['attendee']}")
    if organizer: lines.append(f"ORGANIZER:mailto:{organizer}")
    if st == "owner_reported": lines.append("DESCRIPTION:" + _esc("This time was arranged with the team directly. It has not been confirmed by a calendar provider."))
    elif st == "recorded_local": lines.append("DESCRIPTION:" + _esc("This time is held on the business's own in-app calendar only. It is not confirmed and no invite was sent."))
    elif status == "TENTATIVE": lines.append("DESCRIPTION:" + _esc("This time has been requested, not confirmed. You will get a confirmed invite once the calendar returns the event."))
    if rec.get("mode") == "practice": lines.append("X-OPERATOR-MODE:PRACTICE")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"

def confirmed_ics(rec, organizer=None):
    """The ICS a guest may be sent as 'add to calendar': only exists for a confirmed booking (None otherwise)."""
    return ics(rec, organizer) if rec["state"] in LIVE and rec.get("provider_event_id") else None
