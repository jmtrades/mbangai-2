"""S13 (sandbox wiring run, 1 Dec 2026): specific, plain provider errors.

Approving a GoHighLevel card for an email that already existed answered HTTP 400 "This location does not allow duplicated
contacts." and the owner saw only "NOT SENT: something went wrong while doing it ... tap Retry" (a retry that could never work).
A 4xx is the provider saying a definite no: the owner is shown what it said (quoted), what to do about it, and whether trying again
can help. "Something went wrong" is never the answer to a 4xx. No token, header or request body is ever part of the text."""
import json, re

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}

# (path pattern, what the scope lets you do, GoHighLevel's scope name for a write / for a read)
GHL_SCOPES = [(r"/contacts/[^/]+/notes", "notes write", "contacts.write", "contacts.readonly"),
              (r"/contacts/[^/]+/tags", "contact tags write", "contacts.write", "contacts.readonly"),
              (r"/contacts/[^/]+/workflow", "workflow enrolment", "contacts.write", "workflows.readonly"),
              (r"/contacts", "contacts", "contacts.write", "contacts.readonly"),
              (r"/opportunities", "opportunities", "opportunities.write", "opportunities.readonly"),
              (r"/calendars/events", "calendar events", "calendars/events.write", "calendars/events.readonly"),
              (r"/calendars", "calendars", "calendars.write", "calendars.readonly"),
              (r"/conversations", "conversations and messages", "conversations/message.write", "conversations.readonly"),
              (r"/workflows", "workflows", "workflows.readonly", "workflows.readonly"),
              (r"/locations/[^/]+/customFields", "custom fields", "locations/customFields.write", "locations/customFields.readonly"),
              (r"/locations", "location", "locations.readonly", "locations.readonly")]


class ProviderError(Exception):
    """A provider's definite answer, already in plain words. `plain` is safe to show; `provider_message` is the provider's own text."""
    def __init__(self, plain, fix="", retry=False, status=None, kind="provider", provider_message="", meta=None):
        super().__init__(plain); self.plain, self.fix, self.retry, self.status, self.kind = plain, fix, bool(retry), status, kind
        self.provider_message, self.meta = provider_message, meta or {}
    @property
    def text(self): return (self.plain + (" " + self.fix if self.fix else "")).strip()


def message_of(body):
    """The provider's own message out of a JSON body (dict or text), without anything else from the response."""
    j = body
    if isinstance(body, (str, bytes)):
        try: j = json.loads(body[body.index("{"):] if isinstance(body, str) else body)
        except Exception:
            m = re.search(r'"message"\s*:\s*"([^"]{1,300})', body if isinstance(body, str) else "")
            return m.group(1) if m else ""
    if not isinstance(j, dict): return ""
    e = j.get("error")
    if isinstance(e, dict):
        det = ""
        for d in e.get("details") or []:
            for x in (d.get("errors") or []) if isinstance(d, dict) else []:
                if isinstance(x, dict) and x.get("message"): det = str(x["message"]); break
        return (det or str(e.get("message") or e.get("status") or ""))[:300]
    m = j.get("message") or j.get("msg") or j.get("detail") or (e if isinstance(e, str) else "")
    if isinstance(m, list): m = "; ".join(str(x) for x in m)
    return str(m or "")[:300]


def _scope(path, method):
    write = str(method).upper() not in ("GET", "HEAD")
    for rx, what, w, r in GHL_SCOPES:
        if re.search(rx, path or ""): return what if not write or "write" in what or "enrolment" in what else f"{what} write", (w if write else r)
    return "this action", ""


def ghl(status, body, path="", method="GET"):
    """ProviderError for one GoHighLevel answer (status >= 400)."""
    pm = message_of(body); meta = (body.get("meta") if isinstance(body, dict) else None) or {}
    low = pm.lower(); quoted = f' GoHighLevel said: "{pm}"' if pm else ""
    if status == 401:
        return ProviderError("GoHighLevel refused the token: it is invalid, expired or was revoked." + quoted,
                             "Paste a fresh Private Integration token on the GoHighLevel card. Retrying won't help until then.", False, status, "auth", pm)
    if status == 403:
        what, scope = _scope(path, method)
        return ProviderError(f"GoHighLevel refused: the token is missing the {what} scope" + (f" ({scope})" if scope else "") + "." + quoted,
                             "Edit the Private Integration in GoHighLevel, tick that scope, and paste the new token. Retrying won't help until then.", False, status, "permission", pm)
    if "duplicated contacts" in low or "duplicate" in low and "contact" in low:
        name = meta.get("contactName") or "an existing contact"
        return ProviderError(f"Already exists as {name}" + (f" (matched on {meta['matchingField']})" if meta.get("matchingField") else "") + ". No second contact was created." + quoted,
                             "Use the existing contact; retrying would be refused again.", False, status, "duplicate", pm, {"contact_id": meta.get("contactId"), "contact_name": meta.get("contactName")})
    if "standard field" in low:
        return ProviderError("GoHighLevel refused the custom field: that name belongs to one of its standard contact fields." + quoted,
                             "Use the standard field instead; retrying would be refused again.", False, status, "invalid", pm)
    if re.search(r"contact with id .* not found|contact not found", low):
        return ProviderError("GoHighLevel couldn't find that contact in this location." + quoted,
                             "Check the contact still exists (it may have been deleted or merged), then ask again. Retrying as it is won't help.", False, status, "not_found", pm)
    if "slot" in low and ("no longer" in low or "not available" in low or "unavailable" in low):
        return ProviderError("That slot is no longer free." + quoted, "Ask for free slots and pick another; retrying the same time won't help.", False, status, "slot_taken", pm)
    if "calendar not found" in low:
        return ProviderError("GoHighLevel couldn't find that calendar in this location." + quoted, "Pick a calendar that exists in this location.", False, status, "not_found", pm)
    if status in RETRY_STATUS:
        return ProviderError(f"GoHighLevel is busy or unavailable right now (HTTP {status})." + quoted, "Nothing was changed; trying again in a minute can help.", True, status, "busy", pm)
    if status == 404:
        return ProviderError("GoHighLevel couldn't find that item." + quoted, "Check it still exists in this location. Retrying as it is won't help.", False, status, "not_found", pm)
    return ProviderError(f"GoHighLevel refused the request (HTTP {status})." + quoted, "Fix the detail it names, then ask again. Retrying as it is won't help.", False, status, "invalid", pm)


def from_live_error(e, path="", method="GET"):
    """A live/net.py LiveError ('METHOD host/path -> HTTP 400: {json}') as a ProviderError; None when it carries no HTTP status."""
    status = getattr(e, "status", None)
    if not status: return None
    t = str(e); body = t.split(": ", 1)[1] if "-> HTTP" in t and ": " in t else ""
    try: j = json.loads(body[body.index("{"):])
    except Exception: j = body
    return ghl(int(status), j, path, method)


_WHOP_NOT_ADMIN = re.compile(r"not authori[sz]ed|required permission|admin of|\w+:\w+(?::\w+)?\s+on\s+biz_|permission", re.I)

def whop_permission(status, pm):
    """t961u: Whop answers "user not authorized for payment:basic:read on biz_..." or "Required permission: access_pass:create" when the Whop
    login that approved MBang AI isn't an owner/admin of the business (or its role lacks that permission). Say so plainly."""
    if status not in (400, 401, 403, 422) or not _WHOP_NOT_ADMIN.search(pm or ""): return None
    return ProviderError("Whop says the account you signed in with isn't an owner or admin of that business, so it can't do this.",
                         "Press Reconnect on the Whop card and sign in to Whop as an owner or admin of the business that sells your products. Retrying won't help until then.",
                         False, status, "permission", pm)

def generic(label, status, body):
    """Any other provider (Google Ads, Meta, ...): quote its message, say what to do and whether a retry can help."""
    pm = message_of(body); quoted = f' {label} said: "{pm}"' if pm else ""
    if label == "Whop":
        w = whop_permission(status, pm)
        if w: return w
    if status == 401: return ProviderError(f"{label} rejected the login (it may have expired or been revoked)." + quoted, "Reconnect it on the setup card; retrying won't help until then.", False, status, "auth", pm)
    if status == 403: return ProviderError(f"{label} says this login isn't allowed to do that." + quoted, "Grant the missing permission, then reconnect. Retrying won't help until then.", False, status, "permission", pm)
    if status == 404: return ProviderError(f"{label} couldn't find that item." + quoted, "Check the account / id on the setup card. Retrying as it is won't help.", False, status, "not_found", pm)
    if status in RETRY_STATUS: return ProviderError(f"{label} is busy or unavailable right now (HTTP {status})." + quoted, "Trying again in a minute can help.", True, status, "busy", pm)
    return ProviderError(f"{label} refused the request (HTTP {status})." + quoted, "Nothing else was changed. Fix the detail it names, then ask again; retrying as it is won't help.", False, status, "invalid", pm)


def plain(e, label="The provider"):
    """One plain sentence (or two) for any exception from a provider read, for a chat reply."""
    if isinstance(e, ProviderError): return e.text
    pe = from_live_error(e) if getattr(e, "status", None) else None
    if pe is not None: return pe.text
    return f"{label} didn't answer, so I have nothing to show from it."
