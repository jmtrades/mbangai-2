"""Validation shared by the Google connection checks and the execution transports.

Return only parsed data. Transport bodies may contain credentials and diagnostics
and must never be interpolated in a member-facing error.
"""
import datetime as dt
import re

_AUTH = "https://www.googleapis.com/auth/"
CALENDAR_BUSY = frozenset(_AUTH + s for s in (
    "calendar", "calendar.readonly", "calendar.freebusy", "calendar.events.freebusy",
))
CALENDAR_WRITE = frozenset(_AUTH + s for s in ("calendar", "calendar.events", "calendar.events.owned"))
CALENDAR_READ = CALENDAR_WRITE.union({_AUTH + "calendar.readonly", _AUTH + "calendar.events.readonly",
                                      _AUTH + "calendar.events.owned.readonly"})
# MBang requests only gmail.send, never mailbox read or full mail access.
MAIL_SEND = frozenset({_AUTH + "gmail.send"})


def success(body):
    return isinstance(body, dict) and "error" not in body and not body.get("errors")


def bearer(body, *requirements):
    """A refresh may omit unchanged scopes. If present, require a grant for each operation."""
    if not success(body):
        return None
    token = body.get("access_token")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        return None
    if str(body.get("token_type", "Bearer")).lower() != "bearer":
        return None
    if "expires_in" in body:
        ttl = body["expires_in"]
        if type(ttl) not in (str, int) or not re.fullmatch(r"[0-9]{1,9}", str(ttl)) or int(ttl) <= 0:
            return None
    if "scope" in body:
        scopes = body["scope"]
        if not isinstance(scopes, str) or any(grants.isdisjoint(scopes.split()) for grants in requirements):
            return None
    return token


def instant(value):
    if not isinstance(value, str):
        raise ValueError
    parsed = dt.datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if parsed.tzinfo is None:
        raise ValueError
    return parsed


def availability(body, calendar_id):
    """Only an explicit empty list for the requested calendar means 'free'."""
    calendars = body.get("calendars") if success(body) else None
    calendar = calendars.get(calendar_id) if isinstance(calendars, dict) else None
    items = calendar.get("busy") if success(calendar) else None
    if not isinstance(items, list):
        raise ValueError
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError
        start, end = instant(item.get("start")), instant(item.get("end"))
        if start >= end:
            raise ValueError
        result.append((start, end))
    return result


def event_matches(event, start, end, *, guest=None, event_id=None, lookup=False):
    """A direct write may return a partial resource. For a search we need positive
    evidence for both the time and the guest. Never accept conflicting fields."""
    if not success(event) or event.get("status", "confirmed") != "confirmed":
        return False
    key = event.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,1024}", key):
        return False
    if event_id is not None and event_id != key:
        return False
    if lookup and ("start" not in event or "attendees" not in event):
        return False
    for field, expected in (("start", start), ("end", end)):
        if field not in event:
            continue
        part = event[field]
        try:
            if not isinstance(part, dict) or instant(part.get("dateTime")) != expected.astimezone(dt.timezone.utc):
                return False
        except (ValueError, OverflowError):
            return False
    if guest and "attendees" in event:
        guests = event["attendees"]
        if not isinstance(guests, list) or not any(
            isinstance(g, dict) and isinstance(g.get("email"), str)
            and g["email"].casefold() == guest.casefold() for g in guests
        ):
            return False
    return True
