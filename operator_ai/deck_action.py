"""Resolve one presentation action from its own confirmed workspace.

Links are inputs, never fetched or guessed from an unrelated published site.
"""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from . import cta_dest


def destination(value):
    """Only public HTTPS destinations suitable for a portable, shareable file."""
    raw = str(value or "").strip()
    if not raw.startswith("https://") or not raw.isascii() or not cta_dest.clean(raw):
        return ""
    try:
        parsed = urlsplit(raw)
        host = parsed.hostname or ""
        if parsed.username is not None or parsed.port not in (None, 443):
            return ""
        if not re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}", host):
            return ""
        if host.endswith((".local", ".internal", ".localhost", ".invalid")):
            return ""
    except ValueError:
        return ""
    decoded = unquote(raw)
    if re.search(r"[\\\x00-\x1f\x7f]", decoded):
        return ""
    if re.search(r"(?i)(?:^|[?&#])[^?&=#]*(?:token|password|secret|credential|api[_-]?key|signature|auth|code|sig)=", decoded):
        return ""
    return raw


def invitation(facts, default):
    """A creator may give plain directions, a public page, or both in a single field."""
    text = str(facts.get("funnel") or "").strip()
    # The client editor normalises runs of whitespace on save.
    if re.search(r"(?i)\b(?:\w+://|mailto:|javascript:|data:)", text):
        label, _, raw = " ".join(text.split()).rpartition(" ")
        url = destination(raw)
        label = label.rstrip(" |:-")
        if url and not re.search(r"[:/]", label):
            return label or "View the details", url
        return default, ""
    return text or default, ""


def resolve(username, closing):
    if not username:
        return None
    from . import member_context, member_booking, workshop_slides

    head = closing["head"].strip()
    if member_context.FOR_CLIENT.get():
        # Do not use the member's calendar for a client, including when
        # research has suggested a link that the client has yet to confirm.
        label, url = invitation(workshop_slides.confirmed(username), "")
        if url and head.casefold() == label.casefold():
            return url, "Open details"
        return None
    actions = [head, *closing.get("body", [])]
    if any(re.match(r"(?i)^(?:book|schedule|reserve)\b.{0,34}\b(?:call|appointment|session|consultation|meeting|time|slot)\b", s) for s in actions):
        url = destination(member_booking.booking_link(username))
        if url:
            return url, "Choose a time"
    return None
