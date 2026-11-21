"""G21: booking in member flows (the sales agent, a member's own lead in chat, the onboarding kickoff) uses the real calendar engine.

Three honest states, checked in this order:
  calendar  Google Calendar connected and switched live (exec_hub area 'booking'): free slots are READ from the calendar (freeBusy plus
            the workspace's own held bookings, areas/booking.run_slots). One booking DRAFT goes to the approval queue carrying
            meta.booking {start, minutes, tz, title, options}; approving it books through areas/booking.run_book (delivery_bridge), which
            re-checks the slot, creates the event with the invite, reads it back and never creates a second event on a double tap.
            The lead becomes 'booked' only after the calendar confirmed the event.
  link      no calendar, but the member saved their own booking link (Business profile: booking link / calendar link): messages carry
            that link and no booking row is queued, because nothing can be booked from here.
  none      neither: plain words ("Booking isn't connected") and where to connect it. Never a made-up slot, never a placeholder row.
"""
import re

from . import db

NOT_CONNECTED = ("Booking isn't connected yet, so no call times were offered and nothing was booked. Connect your Google Calendar "
                 "(Connections > Calendar booking) or add your booking link to your Business profile, and I'll offer real times.")
LINK_NOTE = "Your calendar isn't connected, so the message uses your own booking link; they pick a time there. Nothing was booked from here."
_URL = re.compile(r"^https?://[^\s<>\"']{4,300}$", re.I)
_LINK_KEYS = ("booking_link", "booking_url", "calendar_link", "calendar_url", "calendly")
_BOOKING_URL = re.compile(r"calendly\.com|cal\.com/|savvycal|tidycal|youcanbook\.me|acuityscheduling|zcal\.co|/book|booking|schedul|appointment|calendar", re.I)


def _owner():
    try:
        r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        return r["username"] if r else "owner"
    except Exception:
        return "owner"


def booking_link(user=None):
    """The member's own booking link from their profile (never invented), or ''."""
    try:
        from . import member_context as _mc
        prof = _mc.profile(user or _owner()) or {}
    except Exception:
        prof = {}
    for k in _LINK_KEYS + ("calendar",):   # 'calendar' = Business profile > Tools > Booking tool (a URL there is their booking page)
        v = str(prof.get(k) or "").strip()
        if _URL.match(v): return v
    for u in re.findall(r"https?://[^\s<>\"',;]{4,300}", str(prof.get("links") or "")):   # Brand > Links: only a booking-page URL counts
        u = u.rstrip(".)")
        if _BOOKING_URL.search(u): return u
    return ""


def calendar_live():
    """True only when the workspace's Google Calendar is connected AND switched live. Practice / setup never count as a calendar."""
    try:
        from . import exec_hub as hub
        hub.load_areas()
        return hub.mode("booking") == "live"
    except Exception:
        return False


def zone_label(tz):
    return "UK" if str(tz or "Europe/London") in ("Europe/London", "GB") else str(tz)


def read_slots(n=2, minutes=30, user=None):
    """Real free slots from the connected calendar: [{'when', 'start', 'minutes'}], tz. Raises RuntimeError when the calendar can't be read."""
    from . import exec_hub as hub
    who = user or {"role": "owner", "username": _owner()}
    a = hub.propose("booking", "slots", {"minutes": int(minutes), "days": 5}, who)
    if a.get("status") != "done":
        raise RuntimeError(((a.get("error") or {}).get("message")) or "the calendar couldn't be read")
    res = a.get("result") or {}
    return list(res.get("rows") or [])[:n], res.get("tz") or "Europe/London"


def offer(n=2, minutes=30, user=None):
    """What a member flow may offer a lead right now. Always one of the three states in the module docstring."""
    note = None
    if calendar_live():
        try:
            rows, tz = read_slots(n, minutes, user)
            if rows:
                return {"mode": "calendar", "slots": [r["when"] for r in rows], "starts": [r["start"] for r in rows], "minutes": int(minutes),
                        "tz": tz, "zone": zone_label(tz), "link": "", "note": "Free times read from your connected calendar. Nothing is booked until you approve the booking."}
            note = "Your calendar has no free time in working hours over the next 5 working days, so no times were offered."
        except Exception as e:
            note = f"Your calendar couldn't be read just now ({str(e)[:120]}), so no times were offered."
    link = booking_link(user.get("username") if isinstance(user, dict) else user)
    if link:
        return {"mode": "link", "slots": [], "starts": [], "minutes": int(minutes), "tz": None, "zone": "UK", "link": link,
                "note": (note + " " if note else "") + LINK_NOTE}
    return {"mode": "none", "slots": [], "starts": [], "minutes": int(minutes), "tz": None, "zone": "UK", "link": "",
            "note": (note + " " if note else "") + NOT_CONNECTED}


def none(reason=""):
    """No booking for this lead (e.g. a cold lead)."""
    return {"mode": "skip", "slots": [], "starts": [], "minutes": 30, "tz": None, "zone": "UK", "link": "", "note": reason}


def lead_ask(o):
    """The sentence a lead sees for booking, in each state. Never a time that wasn't read from a calendar."""
    if o.get("link"): return f"Pick a time that suits you here: {o['link']}"
    if o.get("mode") == "calendar" and o.get("slots"):
        s = o["slots"]
        return (f"{s[0]} or {s[1]} {o.get('zone') or 'UK'} both work for a short call." if len(s) > 1 else f"{s[0]} {o.get('zone') or 'UK'} works for a short call.")
    return "Reply with a time that suits you and we'll set up a short call."


_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)


def queue_draft(run_id, agent, to, title, o, meta=None, demo=False, subject=None, body=None):
    """One booking draft carrying meta.booking (calendar state only, and only with an email address to invite). Returns the queue id
    or None. Approval books it through the calendar; until then nothing is booked."""
    if o.get("mode") != "calendar" or not o.get("starts"): return None
    to = str(to or "").strip()
    if not _EMAIL.match(to): return None
    opts = list(o["starts"])
    z = o.get("zone") or "UK"
    others = ", ".join(f"{w} {z}" for w in o["slots"][1:])
    card = ("Approving creates the event on your calendar and emails the invite; it counts as booked only once the calendar confirms it."
            + (f" Other free time offered: {others}." if others else ""))
    text = body or f"{title}: a {int(o['minutes'])}-minute call."   # the invite description the guest sees (the calendar adds the AI note)
    m = {**(meta or {}), "booking": {"start": opts[0], "minutes": int(o["minutes"]), "tz": o.get("tz") or "Europe/London", "title": title[:120],
                                     "options": opts}, "booking_status": "requested", "calendar": "connected", "card_note": card}
    return db.enqueue(run_id, agent, "booking", "calendar", to, subject or f"Book {title}: {o['slots'][0]} {z}"[:160], text, m, bool(demo))


def mark_booked(meta):
    """After the calendar confirmed a booking from a queue draft: the lead it was for becomes 'booked'."""
    try: lid = int((meta or {}).get("lead_id") or 0)
    except (TypeError, ValueError): lid = 0
    if not lid: return False
    try:
        db.x("UPDATE leads SET status='booked' WHERE id=? AND COALESCE(status,'') NOT IN ('do_not_contact','opted_out','unsubscribed')", (lid,))
        try:
            from . import lead_followups as LF; LF.set_state(lid, "booked", note="calendar confirmed the booking", by="booking")
        except Exception: pass
        db.audit("booking", "lead_booked", f"lead:{lid}", "calendar confirmed the event")
        return True
    except Exception:
        return False
