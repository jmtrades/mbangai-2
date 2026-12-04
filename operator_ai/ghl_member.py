"""OAB-57 P2 (t932u): member GoHighLevel client on top of the EXISTING wiring. Off by default (OPERATOR_GHL_MEMBER_CLIENT=1 turns it on).

Existing pieces this reuses (nothing new is invented for auth or transport):
  oauth_connect.py   the HighLevel marketplace app (OPERATOR_GHL_CLIENT_ID / OPERATOR_GHL_CLIENT_SECRET), pretty redirect
                     https://mbangai.com/oauth/crm/callback, token stored on the one "ghl" card, refreshed before use (fresh()).
  exec_hub._live_conn  vault values + refresh.
  areas/ghl_full.api   the one HTTP path: live/ghl_http host guard + the sandbox-location rule (test_accounts.ghl_location_reason).

Reads (contacts search, pipelines, opportunities, calendars, free slots, appointments, workflows) run directly through ghl_full.api.
Writes (upsert contact, tag, opportunity create/move, workflow enrol, appointment booking) are NEVER executed here: `propose_write`
hands them to exec_hub.propose, which applies the existing GHL gate (approval / standing permission). Messages are not offered here."""
from __future__ import annotations

import datetime as dt
import os
import re

FLAG = "OPERATOR_GHL_MEMBER_CLIENT"
READS = ("contacts", "pipelines", "opportunities", "calendars", "free_slots", "appointments", "workflows")
WRITES = {"upsert_contact": "upsert_contact", "tag": "tag", "opportunity": "opportunity", "enroll_workflow": "enroll", "book": "book"}
_DATE_KEY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Disabled(Exception):
    pass


class NotConnected(Exception):
    pass


def enabled():
    return (os.environ.get(FLAG) or "").strip().lower() in ("1", "true", "yes", "on")


class GHLMember:
    """One member workspace's GoHighLevel. `transport(method, path, body, params)` may be injected (tests); default = ghl_full.api."""

    def __init__(self, transport=None, conn=None):
        self._transport = transport
        self._conn = conn
        self._h = None

    # ---- connection
    def _connection(self):
        if self._conn is not None: return self._conn
        from . import connections, exec_hub as hub
        if not connections.has("ghl"): raise NotConnected("GoHighLevel isn't connected in this workspace.")
        self._conn = hub._live_conn("ghl_full") or connections.get("ghl")
        return self._conn

    def _call(self, method, path, body=None, params=None):
        if not enabled(): raise Disabled(f"The member GoHighLevel client is off ({FLAG}).")
        if self._transport is not None: return self._transport(method, path, body, params) or {}
        from . import exec_hub as hub
        from .areas import ghl_full
        c = self._connection()
        if self._h is None: self._h = hub.Http("ghl_full", "live")
        return ghl_full.api(self._h, c, method, path, body, params) or {}

    def _loc(self):
        c = self._conn if self._conn is not None else ({} if self._transport is not None else self._connection())
        return (c or {}).get("location_id") or ""

    # ---- reads
    def contacts(self, query="", limit=50):
        out, page, size = [], 1, min(max(int(limit), 1), 100)
        while len(out) < int(limit) and page <= 20:
            body = {"locationId": self._loc(), "pageLimit": size, "page": page, **({"query": query} if query else {})}
            j = self._call("POST", "/contacts/search", body)
            rows = j.get("contacts") or []
            out += [{k: c.get(k) for k in ("id", "firstName", "lastName", "email", "phone", "tags", "dateAdded")} for c in rows]
            if len(rows) < size or len(out) >= int(j.get("total") or 0): break
            page += 1
        return out[: int(limit)]

    def pipelines(self):
        j = self._call("GET", "/opportunities/pipelines", params={"locationId": self._loc()})
        return [{"id": p.get("id"), "name": p.get("name"), "stages": [{"id": s.get("id"), "name": s.get("name")} for s in p.get("stages") or []]}
                for p in j.get("pipelines") or []]

    def opportunities(self, pipeline_id=None, status="open", limit=100):
        params = {"location_id": self._loc(), "limit": int(limit), **({"pipeline_id": pipeline_id} if pipeline_id else {}), **({"status": status} if status else {})}
        j = self._call("GET", "/opportunities/search", params=params)
        return [{"id": o.get("id"), "name": o.get("name"), "pipeline_id": o.get("pipelineId"), "stage_id": o.get("pipelineStageId"),
                 "status": o.get("status"), "value": o.get("monetaryValue"), "contact_id": (o.get("contact") or {}).get("id") or o.get("contactId")}
                for o in j.get("opportunities") or []]

    def calendars(self):
        j = self._call("GET", "/calendars/", params={"locationId": self._loc()})
        return [{"id": c.get("id"), "name": c.get("name")} for c in j.get("calendars") or []]

    def free_slots(self, calendar_id, days=7, tz="Europe/London", now=None):
        now = now or dt.datetime.now(dt.timezone.utc)
        j = self._call("GET", f"/calendars/{calendar_id}/free-slots",
                       params={"startDate": int(now.timestamp() * 1000), "endDate": int((now + dt.timedelta(days=int(days))).timestamp() * 1000), "timezone": tz})
        return [{"day": day, "slots": list(v.get("slots") or [])} for day, v in sorted(j.items()) if _DATE_KEY.match(str(day)) and isinstance(v, dict)]

    def appointments(self, calendar_id, start, end):
        j = self._call("GET", "/calendars/events", params={"locationId": self._loc(), "calendarId": calendar_id,
                                                           "startTime": int(start.timestamp() * 1000), "endTime": int(end.timestamp() * 1000)})
        return [{"id": e.get("id"), "contact_id": e.get("contactId"), "start": e.get("startTime"), "end": e.get("endTime"),
                 "status": e.get("appointmentStatus"), "title": e.get("title")} for e in j.get("events") or []]

    def workflows(self):
        j = self._call("GET", "/workflows/", params={"locationId": self._loc()})
        return [{"id": w.get("id"), "name": w.get("name"), "status": w.get("status")} for w in j.get("workflows") or []]

    # ---- writes: always through the approval hub
    def propose_write(self, kind, payload, user, thread_id=None):
        if not enabled(): raise Disabled(f"The member GoHighLevel client is off ({FLAG}).")
        if kind not in WRITES: raise ValueError(f"unknown write '{kind}' (allowed: {', '.join(WRITES)})")
        from . import exec_hub as hub
        return hub.propose("ghl_full", WRITES[kind], dict(payload or {}), user, thread_id)


def status():
    from . import connections, oauth_connect
    try: configured = all(bool(x) for x in oauth_connect.creds("leadconnector"))   # presence only; values are never returned
    except Exception: configured = None
    try: connected = connections.has("ghl")
    except Exception: connected = False
    return {"enabled": enabled(), "flag": FLAG, "app_configured": configured, "connected": connected,
            "redirect": "https://mbangai.com/oauth/crm/callback", "reads": list(READS), "writes_via_approval": sorted(WRITES)}
