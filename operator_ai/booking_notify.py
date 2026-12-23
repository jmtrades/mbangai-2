"""S3 (sandbox wiring run, 1 Dec 2026): one answer to "does this booking notify the person?", used by every booking path.

HighLevel's create-appointment defaults toNotify to true ("If set to false, the automations will not run"), so a booking sent
without the flag fired the contact's confirmation and the location's automations while the card called it an internal CRM change.
Every booking now carries an explicit choice, sends it (GoHighLevel toNotify, Google sendUpdates) and says it on the card in the
same words everywhere. A notifying booking reaches a person: it is prospect-facing and waits for the owner's tap like any send."""
import datetime as dt

# Persist exact provider evidence in the private approval audit. Member responses
# use the CRM label through member_surface.
GHL_WILL = "The contact WILL get a confirmation from GoHighLevel and its automations will run."
GOOGLE_WILL = "The guest WILL get the calendar invite by email from Google."
NOBODY = "Nobody is notified."
SETTING = "booking_notify"   # the owner's standing choice for bookings that don't say (True / False); unset = the default below


def default():
    """Nobody is notified by default in the owner / test (sandbox) workspace. Elsewhere it is the owner's saved choice, and a
    confirmation when they have not chosen (a real booking normally confirms)."""
    from . import settings, test_accounts as TA
    if TA.in_scope(): return False
    v = settings.get(SETTING, None)
    return True if v is None else bool(v)


def resolve(v):
    """The explicit choice on a payload (bool, or 'yes'/'no'/'true'/'false'), else the default for this workspace."""
    if isinstance(v, bool): return v
    s = str(v if v is not None else "").strip().lower()
    if s in ("true", "yes", "1", "on", "notify"): return True
    if s in ("false", "no", "0", "off", "none"): return False
    return default()


def line(notify, provider="ghl"):
    if not notify: return NOBODY
    return GOOGLE_WILL if provider == "google" else GHL_WILL


def tz_name():
    from . import settings
    return settings.get("calendar_timezone", "Europe/London") or "Europe/London"


def when_line(start, end=None, minutes=30):
    """'Thu 03 Dec 2026, 10:00 to 10:30 Europe/London (GMT)': start and end in the workspace timezone, with the zone named."""
    from zoneinfo import ZoneInfo
    tz = tz_name()
    def _p(x):
        d = x if isinstance(x, dt.datetime) else dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)).astimezone(ZoneInfo(tz))
    s = _p(start); e = _p(end) if end else s + dt.timedelta(minutes=int(minutes or 30))
    return f"{s.strftime('%a %d %b %Y, %H:%M')} to {e.strftime('%H:%M')} {tz} ({s.tzname()})"


def iso(x):
    """One consistent ISO-8601 form for both ends of a booking (S14): seconds precision with a numeric offset, never a mix of 'Z' and '+00:00'."""
    d = x if isinstance(x, dt.datetime) else dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
    return d.isoformat(timespec="seconds")
