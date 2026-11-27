"""One calendar port for every booking flow.

    free_slots(tenant, n, duration_min, tz, window_days) -> [Slot]
    book(tenant, slot, attendee, title, idempotency_key)  -> Booking
    cancel(tenant, booking_id)
    source_label()                                        -> str

Three adapters sit behind it, picked by for_tenant() in this order:
  GoogleCalendarAdapter  live/gcal.GoogleCalendar. Only when the calendar live gate is open (owner switch + connected account).
  GHLCalendarAdapter     adapters/ghl (live adapter only when its own gate is open).
  DemoCalendarAdapter    the tenant's local calendar plus seeded DEMO busy blocks. Every slot and booking it returns is demo=True and
                         labelled "Demo calendar". Nothing leaves the app and nobody is invited.

A booking only ever happens on approval: propose() puts ONE 'calendar-book' item in the approval queue; apply() refuses unless that
item is approved, re-checks the slot at apply time (SlotTaken -> one new proposal, never a double booking), books with an idempotency
key, writes one audit row, stores the booking id and offers Cancel as the rollback. The invite email belongs to the same approved
action (Google sendUpdates) and exists only on a live calendar; on the Demo calendar nothing is sent.

Every approved booking also queues the show-up kit as pending drafts: two reminders (24 h and 1 h before), a pre-call dossier and a
proposal draft (no payment link: the owner adds it)."""
from __future__ import annotations
import datetime as dt, json, threading, time
from dataclasses import dataclass, asdict
from zoneinfo import ZoneInfo

from . import db
from .live import gcal

UTC = dt.timezone.utc
WINDOW = (9, 17)            # working hours in the calendar's zone: a slot starts at or after 09:00 and ends by 17:00
STEP_MIN = 30
LEAD_HOURS = 12             # never offer a time less than 12 hours out
DEMO_LABEL = "Demo calendar"
DEMO_NOTE = "Demo calendar: bookings are practice only"
# Seeded DEMO busy blocks, every weekday, in the calendar's own zone (start hour, start minute, minutes, what it stands for).
DEMO_BUSY = ((9, 0, 60, "DEMO: team stand-up"), (12, 0, 60, "DEMO: lunch"), (15, 0, 30, "DEMO: client check-in"))
KIT_KINDS = ("show-up reminder (24h)", "show-up reminder (1h)", "pre-call dossier", "proposal draft")
PAYMENT_LINE = "Payment link: added by the owner"

SCHEMA = """CREATE TABLE IF NOT EXISTS calendar_port_bookings(key TEXT PRIMARY KEY, queue_id INTEGER, booking_id TEXT, adapter TEXT, source TEXT,
  start TEXT, end TEXT, tz TEXT, attendee TEXT, title TEXT, status TEXT, demo INTEGER DEFAULT 0, invite_sent INTEGER DEFAULT 0,
  reproposed_queue_id INTEGER, kit INTEGER DEFAULT 0, created REAL, updated REAL)"""
_lock = threading.RLock()


class NotApproved(PermissionError):
    """The booking's approval item is not approved, so nothing was booked."""


@dataclass
class Slot:
    start: str                 # ISO, UTC ("...Z")
    end: str
    tz: str
    label: str
    demo: bool = False
    source: str = ""
    calendar_id: str | None = None
    def as_dict(self): return asdict(self)


@dataclass
class Booking:
    id: str
    start: str
    end: str
    tz: str
    attendee: str
    title: str
    status: str
    demo: bool = False
    source: str = ""
    duplicate: bool = False
    invite_sent: bool = False
    link: str | None = None
    def as_dict(self): return asdict(self)


def init(): db.x(SCHEMA); db.x(gcal.LOCAL_SCHEMA)
def require_approved(approval):
    """A booking on a calendar that can reach a real person needs the id of an APPROVED booking item. Anything else is refused."""
    row = db.q("SELECT status, kind FROM queue WHERE id=?", (int(approval),), one=True) if str(approval or "").isdigit() else None
    if not row or row.get("status") != "approved" or row.get("kind") not in ("calendar-book", "ghl-change"):
        raise NotApproved("This booking has not been approved, so nothing was booked.")
    return int(approval)
def _now(): return dt.datetime.now(UTC)
def _iso(t): return gcal._iso(t)
def _parse(s): return gcal._parse(s)
def _tenant_id(tenant=None):
    if isinstance(tenant, dict): return tenant.get("id") or "owner"
    if tenant: return str(tenant)
    from . import tenancy
    return (tenancy.current() or {"id": "owner"})["id"]
def _default_tz():
    from . import settings
    return settings.get("calendar_timezone", "Europe/London") or "Europe/London"
def _label(s, tz):
    return s.strftime("%a %d %b %H:%M ") + ("UK" if tz == "Europe/London" else (s.strftime("%Z") or tz))
def as_slot(x):
    """A Slot from a Slot or from the dict a queue item / older caller carries."""
    if isinstance(x, Slot): return x
    d = dict(x or {})
    return Slot(start=d["start"], end=d["end"], tz=d.get("tz") or _default_tz(), label=d.get("label") or "", demo=bool(d.get("demo")),
                source=d.get("source") or "", calendar_id=d.get("calendar_id") or d.get("calendarId"))


def slots_from_busy(busy, n, duration_min, tz, window_days, now, demo, source, calendar_id=None):
    """Free slots in zone tz: weekdays, inside WINDOW, at least LEAD_HOURS out, never across a busy block. Wall-clock hours are kept
    across a DST change; a local time that does not exist that day is skipped."""
    z = ZoneInfo(tz); now = now.astimezone(UTC); earliest = now + dt.timedelta(hours=LEAD_HOURS)
    out, day = [], now.astimezone(z).date()
    last = (now + dt.timedelta(days=int(window_days))).astimezone(z).date()
    while len(out) < n and day <= last:
        if day.weekday() < 5:
            m = WINDOW[0] * 60
            while m + int(duration_min) <= WINDOW[1] * 60 and len(out) < n:
                s = dt.datetime(day.year, day.month, day.day, m // 60, m % 60, tzinfo=z)
                real = s.astimezone(UTC).astimezone(z).replace(tzinfo=None) == s.replace(tzinfo=None)   # False inside a DST gap
                e = (s.astimezone(UTC) + dt.timedelta(minutes=int(duration_min))).astimezone(z)
                if real and s.astimezone(UTC) >= earliest and not any(bs < e and be > s for bs, be in busy):
                    out.append(Slot(_iso(s), _iso(e), tz, _label(s, tz), bool(demo), source, calendar_id))
                m += STEP_MIN
        day += dt.timedelta(days=1)
    return out


# ------------------------------------------------------------------ adapters
class DemoCalendarAdapter:
    kind, demo = "demo", True
    def __init__(self, tenant="owner"):
        self.tenant = tenant; self.cal = gcal.LocalCalendar(tenant=tenant)
    def source_label(self): return DEMO_LABEL
    def note(self): return DEMO_NOTE
    def seeded_busy(self, start, end, tz=None):
        z = ZoneInfo(tz or _default_tz()); out, d = [], start.astimezone(z).date()
        while d <= end.astimezone(z).date():
            if d.weekday() < 5:
                for h, mi, mins, _what in DEMO_BUSY:
                    bs = dt.datetime(d.year, d.month, d.day, h, mi, tzinfo=z); be = bs + dt.timedelta(minutes=mins)
                    if bs < end and be > start: out.append((bs, be))
            d += dt.timedelta(days=1)
        return out
    def busy(self, start, end, tz=None): return self.seeded_busy(start, end, tz) + self.cal.busy(start, end)
    def free_slots(self, n=2, duration_min=30, tz=None, window_days=10, now=None):
        tz = tz or _default_tz(); now = now or _now()
        return slots_from_busy(self.busy(now, now + dt.timedelta(days=int(window_days) + 1), tz), n, duration_min, tz, window_days, now, True, DEMO_LABEL)
    def is_free(self, slot):
        s, e = _parse(slot.start), _parse(slot.end)
        return not any(bs < e and be > s for bs, be in self.busy(s - dt.timedelta(minutes=1), e + dt.timedelta(minutes=1), slot.tz))
    def find(self, key):
        ev = self.cal.get_event(_event_id(self.tenant, key))
        return ev if ev and ev.get("status") != "cancelled" else None
    def book(self, slot, attendee, title, idempotency_key, approval=None):
        eid = _event_id(self.tenant, idempotency_key)
        r = self.cal.create_event(eid, title, "Practice booking on the Demo calendar. Nobody was invited.", _parse(slot.start), _parse(slot.end), slot.tz, attendee, send_updates="none")
        return Booking(eid, slot.start, slot.end, slot.tz, attendee, title, "booked", True, DEMO_LABEL, bool(r.get("duplicate")), False, None)
    def cancel(self, booking_id):
        return self.cal.delete_event(booking_id, send_updates="none")


class GoogleCalendarAdapter:
    kind, demo = "google", False
    def __init__(self, cal, tenant="owner"): self.cal, self.tenant = cal, tenant
    def source_label(self): return "Google Calendar"
    def note(self): return "Google Calendar: approved bookings create the event and email the invite"
    def busy(self, start, end, tz=None): return self.cal.busy(start, end)
    def free_slots(self, n=2, duration_min=30, tz=None, window_days=10, now=None):
        tz = tz or _default_tz(); now = now or _now()
        return slots_from_busy(self.busy(now, now + dt.timedelta(days=int(window_days) + 1)), n, duration_min, tz, window_days, now, False, self.source_label(),
                               getattr(self.cal, "calendar_id", None))
    def is_free(self, slot): return gcal.is_free(self.cal, _parse(slot.start), _parse(slot.end))
    def find(self, key): return None        # Google answers 409 for a repeated event id; create_event reads the first event back
    def book(self, slot, attendee, title, idempotency_key, approval=None):
        require_approved(approval)              # emails an invite: only ever from an approved booking item
        attendee = gcal.check_attendee(attendee)
        eid = gcal.event_id(self.tenant, idempotency_key)
        r = self.cal.create_event(eid, title, "Booked with help from an AI assistant.", _parse(slot.start), _parse(slot.end), slot.tz, attendee, send_updates="all")
        return Booking(r.get("id") or eid, slot.start, slot.end, slot.tz, attendee, title, "booked", False, self.source_label(), bool(r.get("duplicate")),
                       bool(r.get("invite_sent")), r.get("html_link"))
    def cancel(self, booking_id): return self.cal.delete_event(booking_id, send_updates="all")


class GHLCalendarAdapter:
    kind = "ghl"
    def __init__(self, ad, tenant="owner"):
        self.ad, self.tenant = ad, tenant
        self.demo = getattr(ad, "mode", "mock") != "live"
    def source_label(self): return "GoHighLevel calendar" if not self.demo else "GoHighLevel calendar (practice)"
    def note(self): return "GoHighLevel calendar: approved bookings create the appointment there"
    def _cal_id(self):
        cals = self.ad.calendars() or []
        return cals[0]["id"] if cals else None
    def free_slots(self, n=2, duration_min=30, tz=None, window_days=10, now=None):
        cid = self._cal_id()
        return [Slot(s["start"], s["end"], s.get("tz") or tz or _default_tz(), s.get("label") or "", self.demo, self.source_label(), s.get("calendarId") or cid)
                for s in (self.ad.free_slots(n=n, calendar_id=cid) or [])]
    def is_free(self, slot):
        cid = slot.calendar_id or self._cal_id()
        return any(s.get("start") == slot.start for s in (self.ad.free_slots(n=40, calendar_id=cid) or []))
    def find(self, key): return None
    def book(self, slot, attendee, title, idempotency_key, approval=None):
        if not self.demo: require_approved(approval)
        r = self.ad.book(slot.calendar_id or self._cal_id(), attendee, slot.start, slot.end, title)
        return Booking(r.get("id"), slot.start, slot.end, slot.tz, attendee, title, "booked", self.demo, self.source_label(), False, bool(r.get("invite_sent")), None)
    def cancel(self, booking_id):
        if hasattr(self.ad, "cancel"): return self.ad.cancel(booking_id)
        return gcal.LocalCalendar().delete_event(booking_id)


# ------------------------------------------------------------------ resolver
def _google_ready():
    try: return bool(gcal.gates()["ok"])
    except Exception: return False
def _ghl_ready():
    try:
        from .adapters import ghl
        return bool(ghl.gates()["ok"])
    except Exception: return False
def _google_adapter(tenant):
    from . import connections
    return GoogleCalendarAdapter(gcal.GoogleCalendar(connections.get("google_calendar"), tenant=tenant), tenant)
def _ghl_adapter(tenant):
    from .adapters import ghl
    return GHLCalendarAdapter(ghl.adapter(), tenant)

def for_tenant(tenant=None):
    """Google, then GoHighLevel, then the Demo calendar, by what is really connected and switched live."""
    t = _tenant_id(tenant)
    if _google_ready():
        try: return _google_adapter(t)
        except Exception: pass
    if _ghl_ready():
        try: return _ghl_adapter(t)
        except Exception: pass
    return DemoCalendarAdapter(t)

def source_label(tenant=None): return for_tenant(tenant).source_label()
def status(tenant=None):
    """What the UI shows about the calendar in use."""
    a = for_tenant(tenant)
    return {"kind": a.kind, "label": a.source_label(), "demo": bool(a.demo), "note": a.note()}

def free_slots(tenant=None, n=2, duration_min=30, tz=None, window_days=10, now=None):
    return for_tenant(tenant).free_slots(n=n, duration_min=duration_min, tz=tz, window_days=window_days, now=now)
def book(tenant, slot, attendee, title, idempotency_key, approval=None):
    """Book through the port. On a live calendar this needs `approval`, the id of the approved booking item; the Demo calendar is practice only."""
    return for_tenant(tenant).book(as_slot(slot), attendee, title, idempotency_key, approval=approval)
def cancel(tenant, booking_id):
    return for_tenant(tenant).cancel(booking_id)

def _event_id(tenant, key): return gcal.event_id(tenant, key)


# ------------------------------------------------------------------ approval path
def _key(qid): return f"q-{int(qid)}"
def _queue(qid): return db.q("SELECT * FROM queue WHERE id=?", (int(qid),), one=True)
def _meta(row):
    try: return json.loads(row.get("meta") or "{}")
    except Exception: return {}
def booking_for(qid):
    init(); return db.q("SELECT * FROM calendar_port_bookings WHERE queue_id=?", (int(qid),), one=True)

def propose(slot, attendee, title, agent="calendar_port", lead=None, tenant=None, meta=None, run_id=None, demo=None):
    """Queue ONE booking for approval. Nothing is booked here. Returns the queue id."""
    init()
    a = for_tenant(tenant); slot = as_slot(slot)
    if not slot.source: slot.source = a.source_label()
    is_demo = bool(a.demo if demo is None else demo)
    kind = "ghl-change" if a.kind == "ghl" else "calendar-book"
    what = ("Approving books this time on the " + a.source_label()
            + (". It is a practice booking: nobody is invited and nothing is sent." if a.demo else " and emails the invite. Nothing is booked before you approve."))
    body = f"{title}\nWhen: {slot.label}\nWith: {attendee}\n\n{what}\nRollback: Cancel removes the booking."
    m = {**(meta or {}), "prospect_facing": False, "calendar_port": {"slot": slot.as_dict(), "attendee": attendee, "title": title[:120], "adapter": a.kind,
                                                                    "tenant": _tenant_id(tenant), "origin_agent": agent, "lead": lead or None}}
    return db.enqueue(run_id, agent, kind, a.source_label(), attendee, f"Book: {title[:80]}: {slot.label}"[:160], body, m, is_demo)

def _upsert(key, qid, **f):
    now = time.time()
    if not db.q("SELECT key FROM calendar_port_bookings WHERE key=?", (key,), one=True):
        db.x("INSERT INTO calendar_port_bookings(key,queue_id,status,created,updated) VALUES(?,?,?,?,?)", (key, int(qid), "new", now, now))
    cols = ", ".join(f"{k}=?" for k in f)
    db.x(f"UPDATE calendar_port_bookings SET {cols}, updated=? WHERE key=?", (*f.values(), now, key))

def _set_meta(qid, **kv):
    row = _queue(qid); m = _meta(row); m.update(kv)
    db.x("UPDATE queue SET meta=? WHERE id=?", (json.dumps(m), int(qid)))

def apply(qid, by="owner"):
    """Book an APPROVED 'calendar-book' item. Refused for any other status. Safe to call again: the same booking comes back."""
    init()
    with _lock:
        row = _queue(qid)
        if not row or row.get("status") != "approved":
            db.audit(by, "calendar_apply_refused", f"queue:{qid}", f"status {row.get('status') if row else 'missing'}: not approved")
            raise NotApproved("This booking has not been approved, so nothing was booked.")
        cp = _meta(row).get("calendar_port") or {}
        if not cp.get("slot"): raise ValueError("That queue item carries no booking.")
        slot, key, tenant = as_slot(cp["slot"]), _key(qid), cp.get("tenant")
        rec = booking_for(qid)
        if rec and rec["status"] == "booked":
            return {"id": rec["booking_id"], "status": "booked", "duplicate": True, "demo": bool(rec["demo"]), "source": rec["source"], "start": rec["start"],
                    "end": rec["end"], "tz": rec["tz"], "attendee": rec["attendee"], "title": rec["title"], "invite_sent": bool(rec["invite_sent"])}
        if rec and rec["status"] == "cancelled": raise ValueError("That booking was cancelled. Make a new request instead.")
        if rec and rec["status"] == "slot_taken": raise gcal.SlotTaken(f"{slot.label} was taken before approval; a new time is waiting for approval.")
        a = for_tenant(tenant)
        if not (a.find(key) or a.is_free(slot)):
            new = _repropose(a, row, cp, slot, tenant)
            _upsert(key, qid, status="slot_taken", adapter=a.kind, source=a.source_label(), start=slot.start, end=slot.end, tz=slot.tz, attendee=cp.get("attendee"),
                    title=cp.get("title"), demo=int(bool(a.demo)), reproposed_queue_id=new)
            _set_meta(qid, booking_status="slot_taken", reproposed_queue_id=new)
            db.audit(by, "calendar_slot_taken", f"queue:{qid}", f"{slot.label} no longer free; new proposal queue:{new}")
            raise gcal.SlotTaken(f"{slot.label} is no longer free, so nothing was booked. A new time is waiting for approval.")
        bk = a.book(slot, cp.get("attendee"), cp.get("title") or "Call", key, approval=int(qid))
        _upsert(key, qid, status="booked", booking_id=bk.id, adapter=a.kind, source=bk.source, start=bk.start, end=bk.end, tz=bk.tz, attendee=bk.attendee,
                title=bk.title, demo=int(bool(bk.demo)), invite_sent=int(bool(bk.invite_sent)))
        _set_meta(qid, booking_id=bk.id, booking_status="booked", rollback="cancel", calendar=bk.source, invite_sent=bool(bk.invite_sent))
        db.audit(by, "calendar_booked", f"queue:{qid}", json.dumps({"booking_id": bk.id, "calendar": bk.source, "start": bk.start, "demo": bool(bk.demo), "invite_sent": bool(bk.invite_sent)}))
        _queue_kit(qid, row, cp, slot, bk)
        return bk.as_dict()

def _repropose(a, row, cp, slot, tenant):
    nxt = [s for s in a.free_slots(n=3, duration_min=int((_parse(slot.end) - _parse(slot.start)).total_seconds() // 60), tz=slot.tz, now=_now()) if s.start != slot.start]
    if not nxt: return None
    m = {k: v for k, v in _meta(row).items() if k not in ("calendar_port", "guardrail", "booking_id", "booking_status", "rollback")}
    return propose(nxt[0], cp.get("attendee"), cp.get("title") or "Call", agent=row.get("agent") or "calendar_port", lead=cp.get("lead"), tenant=tenant,
                   meta={**m, "replaces_queue_id": row["id"]}, run_id=row.get("run_id"), demo=bool(row.get("demo")))

def cancel_booking(qid, by="owner"):
    """The rollback for an applied booking: remove it from the calendar it was booked on."""
    init()
    with _lock:
        rec = booking_for(qid)
        if not rec or rec["status"] not in ("booked", "cancelled"): raise ValueError("There is no booking to cancel for that item.")
        if rec["status"] == "cancelled": return {"id": rec["booking_id"], "status": "cancelled", "already": True}
        cp = _meta(_queue(qid) or {}).get("calendar_port") or {}
        a = for_tenant(cp.get("tenant"))
        if a.kind != rec["adapter"]: a = DemoCalendarAdapter(_tenant_id(cp.get("tenant"))) if rec["adapter"] == "demo" else a
        a.cancel(rec["booking_id"])
        _upsert(rec["key"], qid, status="cancelled")
        _set_meta(qid, booking_status="cancelled")
        db.audit(by, "calendar_cancelled", f"queue:{qid}", json.dumps({"booking_id": rec["booking_id"], "calendar": rec["source"]}))
        return {"id": rec["booking_id"], "status": "cancelled", "already": False}

def delivery_text(qid):
    """(plain words, ok) for the approval reply: what the approval tap did on the calendar."""
    rec = booking_for(qid)
    if not rec: return "Approved, but the booking could not be made. Nothing was booked; ask for free times and try again.", False
    when = ""
    try: when = _label(_parse(rec["start"]).astimezone(ZoneInfo(rec["tz"])), rec["tz"]).strip()
    except Exception: pass
    if rec["status"] == "booked":
        if rec["demo"]: return f"Booked on the {rec['source']} for {when}. This is a practice booking: nobody was invited and nothing was sent. Cancel removes it.", True
        return (f"Booked on {rec['source']} for {when}. " + ("The invite was emailed." if rec["invite_sent"] else "No invite was emailed.") + " Cancel removes it."), True
    if rec["status"] == "slot_taken":
        nxt = f" (approval item {rec['reproposed_queue_id']})" if rec.get("reproposed_queue_id") else ""
        return f"{when} is no longer free, so nothing was booked. A new time is waiting for your approval{nxt}.", False
    return f"The booking is {rec['status']}. Nothing new was booked.", False

def on_queue_decision(item, decision, by="owner"):
    """db.decide hook for 'calendar-book': the approval tap itself books. A taken slot is re-proposed, never an error for the owner's tap."""
    if decision != "approved": return None
    try: return apply(item["id"], by=by)
    except gcal.SlotTaken as e: return {"status": "slot_taken", "message": str(e)}
    except Exception as e:
        db.audit(by, "calendar_apply_failed", f"queue:{item['id']}", f"{type(e).__name__}: {str(e)[:200]}")
        return {"status": "failed", "message": str(e)[:200]}


# ------------------------------------------------------------------ show-up kit (pending drafts only)
def _first(name): return (str(name or "").strip().split(" ") or [""])[0] or "there"

def _queue_kit(qid, row, cp, slot, bk):
    """Two reminders, a pre-call dossier and a proposal draft, all pending. Queued once per booking."""
    rec = booking_for(qid)
    if rec and rec.get("kit"): return []
    lead = cp.get("lead") or {}
    name, to, title = lead.get("name") or cp.get("attendee"), cp.get("attendee"), cp.get("title") or "Call"
    start = _parse(slot.start); demo = bool(bk.demo)
    base = {"booking_queue_id": int(qid), "booking_id": bk.id, "calendar": bk.source, "prior_contact": "they booked this call"}
    out = []
    for kind, hours in ((KIT_KINDS[0], 24), (KIT_KINDS[1], 1)):
        when = "tomorrow" if hours == 24 else "in an hour"
        body = (f"Hi {_first(name)}, a quick reminder that our call ({title}) is {when}: {slot.label}. "
                "If the time no longer works, reply and we'll find another.")
        out.append(db.enqueue(row.get("run_id"), "calendar_port", kind, "email", to, f"Reminder: {title}, {slot.label}"[:160], body,
                              {**base, "send_at": _iso(start - dt.timedelta(hours=hours)), "prospect_facing": True}, demo))
    answers = lead.get("answers") or {}
    lines = [f"Pre-call dossier: {name}", f"Call: {title}, {slot.label} ({bk.source})", ""]
    lines += ["What they told us:"] + ([f"- {k}: {str(v)[:300]}" for k, v in answers.items()] or ["- Not provided"])
    lines += ["", f"Grade: {lead.get('grade') or 'Not graded'}"]
    lines += [f'- In their words: "{q}"' for q in (lead.get("grade_quotes") or [])]
    lines += ["", "CRM notes:"] + ([f"- {n}" for n in (lead.get("crm_notes") or [])] or ["- Not provided"])
    out.append(db.enqueue(row.get("run_id"), "calendar_port", KIT_KINDS[2], "in-app", "owner", f"Pre-call dossier: {name}"[:160], "\n".join(lines),
                          {**base, "prospect_facing": False, "internal": True}, demo))
    prop = (f"Proposal draft for {name}\n\nThanks for the call ({title}, {slot.label}). Here is what we talked through and the next step.\n\n"
            "What you want: " + (str(answers.get("goal") or "Not provided")) + "\n"
            "What is in the way: " + (str(answers.get("blocker") or "Not provided")) + "\n"
            "What we would do first: Not provided. Add the first step agreed on the call.\n\n" + PAYMENT_LINE + "\n\n"
            "Draft only. Edit it after the call; nothing is sent until you approve it.")
    out.append(db.enqueue(row.get("run_id"), "calendar_port", KIT_KINDS[3], "email", to, f"Proposal draft: {name}"[:160], prop,
                          {**base, "prospect_facing": False, "after_call": True}, demo))
    _upsert(_key(qid), qid, kit=1)
    return out
