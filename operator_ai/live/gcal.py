"""Calendar for bookings: Google Calendar (live) and the tenant's local calendar (default), one interface.

GoogleCalendar is the code that runs live: OAuth refresh-token exchange (token never logged), freeBusy for availability,
events.insert with the attendee, sendUpdates and reminder overrides. Inserts use a deterministic event id derived from
(tenant, booking id), so a retried or double-clicked approval can never create two events or two invitations: Google
answers 409 for the duplicate and we read the existing event back.

LocalCalendar keeps events in the tenant database. It is a working calendar (availability, conflicts, idempotent create)
that never contacts anyone. It is the default until the owner turns live_calendar_enabled ON with a connected account.

Attendee rules (hard, in code): Junior's personal addresses can never be invited, plus anything in the tenant setting
calendar_blocked_attendees; the address must be a syntactically valid email. Inviting a real person only ever happens
from chain.execute_booking, which runs only after an owner approval tap."""
from __future__ import annotations
import base64, datetime as dt, hashlib, json, os, re, time
from zoneinfo import ZoneInfo
from . import net

TOKEN_URL = "https://oauth2.googleapis.com/token"
BASE = "https://www.googleapis.com/calendar/v3"
# The owner's own addresses are never invited. Stored as SHA-256 of the canonical address (see _canon) so they are not in
# plain text in the repo. Add more with OPERATOR_NEVER_INVITE (comma-separated) or the tenant setting calendar_blocked_attendees.
NEVER_INVITE_SHA256 = frozenset({"a21b8274f13b1e856bacc8cc7d68dc65be63e46ce8c88b445359b77980c8ec22",
                                 "c006e097254739c937039bc0a580e49a34ffbb9db8c7bc0868d4849e10c44e34"})
def never_invite_env():
    return [x.strip() for x in os.environ.get("OPERATOR_NEVER_INVITE", "").split(",") if "@" in x]
NEVER_INVITE = frozenset()   # plain-text entries come from env only (never_invite_env)
EMAIL_RX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

class CalendarDisabled(Exception):
    def __init__(self, reasons): self.reasons = list(reasons); super().__init__("Calendar live is off: " + "; ".join(self.reasons))
class BlockedAttendee(ValueError): pass
class SlotTaken(ValueError): pass

def event_id(tenant, key):
    """Google event ids: 5-1024 chars of base32hex (a-v, 0-9). Deterministic per (tenant, booking)."""
    return base64.b32hexencode(hashlib.sha256(f"opai|{tenant}|{key}".encode()).digest()).decode().lower().rstrip("=")[:40]

def _norm_email(e): return (e or "").strip().lower()
def _canon(e):
    """gmail/googlemail ignore dots and +tags: a.b+x@googlemail.com is the same inbox as ab@gmail.com."""
    local, _, dom = _norm_email(e).partition("@")
    if dom in ("gmail.com", "googlemail.com"): return local.split("+")[0].replace(".", "") + "@gmail.com"
    return f"{local}@{dom}"
def is_hard_blocked(email): return hashlib.sha256(_canon(email).encode()).hexdigest() in NEVER_INVITE_SHA256
def check_attendee(email):
    from .. import settings
    e = _norm_email(email)
    if not EMAIL_RX.match(e): raise BlockedAttendee("attendee must be a valid email address")
    blocked = {_canon(x) for x in [*(settings.get("calendar_blocked_attendees", []) or []), *never_invite_env()] if "@" in str(x)}
    if _canon(e) in blocked or is_hard_blocked(e): raise BlockedAttendee("that address is on the never-invite list")
    return e

def _iso(t: dt.datetime): return t.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
def _parse(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def gates():
    from .. import settings, connections
    r = []
    if settings.get("live_calendar_enabled", False) is not True: r.append("owner switch live_calendar_enabled is OFF")
    try:
        c = connections.get("google_calendar")
        if not c.get("refresh_token") or not c.get("client_secret") or not c.get("client_id"): r.append("no Google Calendar OAuth client + refresh token in this tenant's vault")
    except connections.VaultError: r.append("tenant vault failed its integrity check")
    return {"ok": not r, "reasons": r}

def for_tenant():
    """The bound tenant's calendar: Google when its gates are open, otherwise the local calendar."""
    from .. import connections, tenancy
    t = tenancy.current() or {"id": "owner"}
    return GoogleCalendar(connections.get("google_calendar"), tenant=t["id"]) if gates()["ok"] else LocalCalendar(tenant=t["id"])

def reminders():
    return {"useDefault": False, "overrides": [{"method": "email", "minutes": 24 * 60}, {"method": "popup", "minutes": 120}, {"method": "popup", "minutes": 10}]}

class GoogleCalendar:
    mode = "google"
    def __init__(self, creds, tenant="-"):
        creds = dict(creds or {})
        if not creds.get("refresh_token") or not creds.get("client_secret"): raise CalendarDisabled(["missing OAuth credentials"])
        self._c, self.tenant = creds, tenant
        self.calendar_id = creds.get("calendar_id") or "primary"
        self._tok, self._exp = None, 0.0
    def _token(self):
        if self._tok and time.time() < self._exp - 60: return self._tok
        r = net.request("POST", TOKEN_URL, tenant=self.tenant, idempotent=True, data={"grant_type": "refresh_token", "refresh_token": self._c["refresh_token"],
                        "client_id": self._c.get("client_id", ""), "client_secret": self._c["client_secret"]})
        j = r.json(); self._tok = j["access_token"]; self._exp = time.time() + int(j.get("expires_in", 3600)); return self._tok
    def _h(self): return {"Authorization": f"Bearer {self._token()}", "Accept": "application/json"}
    def _cal(self): return f"{BASE}/calendars/{_q(self.calendar_id)}"
    def calendar_meta(self): return net.request("GET", self._cal(), tenant=self.tenant, headers=self._h()).json()
    def busy(self, start: dt.datetime, end: dt.datetime):
        r = net.request("POST", f"{BASE}/freeBusy", tenant=self.tenant, idempotent=True, headers=self._h(),
                        json={"timeMin": _iso(start), "timeMax": _iso(end), "items": [{"id": self.calendar_id}]})
        cal = (r.json().get("calendars") or {}).get(self.calendar_id) or {}
        if cal.get("errors"): raise net.LiveError(f"freeBusy error for calendar: {cal['errors'][0].get('reason')}")
        return [(_parse(b["start"]), _parse(b["end"])) for b in cal.get("busy", [])]
    def get_event(self, eid): return net.request("GET", f"{self._cal()}/events/{eid}", tenant=self.tenant, headers=self._h()).json()
    def create_event(self, eid, summary, description, start, end, tz, attendee, send_updates="all"):
        body = {"id": eid, "summary": summary, "description": description, "start": {"dateTime": _iso(start), "timeZone": tz},
                "end": {"dateTime": _iso(end), "timeZone": tz}, "attendees": [{"email": attendee}], "reminders": reminders(),
                "guestsCanInviteOthers": False, "guestsCanSeeOtherGuests": False}
        try:
            r = net.request("POST", f"{self._cal()}/events", tenant=self.tenant, idempotent=True, headers=self._h(),
                            params={"sendUpdates": send_updates}, json=body)
            ev = r.json(); dup = False
        except net.LiveError as e:
            if e.status != 409: raise
            ev = self.get_event(eid); dup = True                    # already created by an earlier attempt: no second invite
        return {"id": ev.get("id"), "html_link": ev.get("htmlLink"), "status": ev.get("status"), "duplicate": dup, "mode": self.mode,
                "invite_sent": send_updates == "all" and not dup}

def _q(s):
    from urllib.parse import quote
    return quote(s, safe="")

LOCAL_SCHEMA = """CREATE TABLE IF NOT EXISTS calendar_events(id TEXT PRIMARY KEY, summary TEXT, description TEXT, start TEXT, end TEXT, tz TEXT,
  attendee TEXT, status TEXT, created REAL)"""
class LocalCalendar:
    """Tenant-local calendar (default). Nothing leaves the app; the event is visible in reporting with mode='local'."""
    mode = "local"
    def __init__(self, tenant="-"):
        from .. import db
        self.tenant = tenant; self.db = db; db.x(LOCAL_SCHEMA)
    def busy(self, start, end):
        rows = self.db.q("SELECT start,end FROM calendar_events WHERE status!='cancelled' AND end>? AND start<?", (_iso(start), _iso(end)))
        return [(_parse(r["start"]), _parse(r["end"])) for r in rows]
    def get_event(self, eid): return self.db.q("SELECT * FROM calendar_events WHERE id=?", (eid,), one=True)
    def create_event(self, eid, summary, description, start, end, tz, attendee, send_updates="none"):
        ex = self.get_event(eid)
        if ex: return {"id": eid, "html_link": None, "status": ex["status"], "duplicate": True, "mode": self.mode, "invite_sent": False}
        self.db.x("INSERT INTO calendar_events VALUES(?,?,?,?,?,?,?,?,?)", (eid, summary, description, _iso(start), _iso(end), tz, attendee, "confirmed", time.time()))
        return {"id": eid, "html_link": None, "status": "confirmed", "duplicate": False, "mode": self.mode, "invite_sent": False}

def offer_slots(cal, n=2, days=10, now=None):
    """Next n free slots inside the tenant's working hours (setting calendar_hours, calendar_timezone), weekdays only,
    at least 12 hours out, checked against the calendar's busy times."""
    from .. import settings
    tz = ZoneInfo(settings.get("calendar_timezone", "Europe/London") or "Europe/London")
    hours = settings.get("calendar_hours", [10, 11, 14, 15, 16]) or [10, 14]
    mins = int(settings.get("calendar_slot_minutes", 30) or 30)
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(tz)
    start, end = now, now + dt.timedelta(days=days)
    busy = cal.busy(start, end)
    out, d = [], now.date()
    while len(out) < n and d <= end.date():
        if d.weekday() < 5:
            for h in hours:
                s = dt.datetime(d.year, d.month, d.day, int(h), 0, tzinfo=tz); e = s + dt.timedelta(minutes=mins)
                if s < now + dt.timedelta(hours=12): continue
                if any(bs < e and be > s for bs, be in busy): continue
                out.append({"start": _iso(s), "end": _iso(e), "tz": str(tz), "label": s.strftime("%a %d %b %H:%M ") + ("UK" if str(tz) == "Europe/London" else s.strftime("%Z"))})
                if len(out) >= n: break
        d += dt.timedelta(days=1)
    return out

def is_free(cal, start: dt.datetime, end: dt.datetime):
    return not any(bs < end and be > start for bs, be in cal.busy(start - dt.timedelta(minutes=1), end + dt.timedelta(minutes=1)))
