"""S4 (sandbox wiring run, 1 Dec 2026): one CRM provider interface for everything that asks "who are my contacts, what is in my
pipeline, when am I free, book it".

When a CRM is connected and live, chat, follow-ups and the weekly report read and write THROUGH it; the in-app pipeline and Leads
table are used only when no CRM is connected, and every answer says which source it came from. Today the one provider is
GoHighLevel (adapters/ghl.py LiveGHL, through the guarded chokepoint live/ghl_http.py). Reads run directly; every write goes
through the approval machinery of the caller (exec_hub / adapters.ghl.propose): nothing here sends or books on its own."""
import datetime as dt

BOOKED_WORDS = ("book", "appointment", "scheduled", "showed", "attended")
CLOSED_WORDS = ("won", "lost", "closed", "abandon", "dead", "disqualif")
EXAMPLE_MARK = "(example)"


class GHLProvider:
    name, kind = "ghl", "GoHighLevel"

    def __init__(self, adapter):
        self.a = adapter; self._label = None; self._pipes = None; self._cals = None

    # ---- identity
    @property
    def location_name(self):
        if self._label is None:
            try: self._label = str(self.a.verify().get("location") or self.a.loc)
            except Exception: self._label = ""
        return self._label
    @property
    def label(self): return f"your CRM ({self.location_name})" if self.location_name else "your CRM"   # master 3 Dec item 2: no provider name in member copy

    # ---- contacts
    def contacts(self, query="", limit=200): return self.a.contacts(query=query, limit=limit)
    def find(self, email=None, name=None): return self.a.find_contact(email=email, name=name)
    def get(self, contact_id): return self.a.get_contact(contact_id)
    @staticmethod
    def display(c):
        nm = " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x).strip() or c.get("contactName") or ""
        return nm or c.get("email") or c.get("id") or "contact"
    @staticmethod
    def is_example(c):
        """GoHighLevel's own seed contacts ('(Example)' names, or its example flag): never drafted to unless the owner opts in."""
        return bool(c.get("isExample")) or EXAMPLE_MARK in GHLProvider.display(c).lower()
    @staticmethod
    def dnd(c):
        if c.get("dnd") is True: return True
        return any(str((v or {}).get("status") or "").lower() == "active" for v in (c.get("dndSettings") or {}).values() if isinstance(v, dict))

    # ---- pipelines
    def pipelines(self):
        if self._pipes is None: self._pipes = self.a.pipelines()
        return self._pipes
    def opportunities(self, status="open"): return self.a.opportunities(status=status)
    def stage_names(self): return {s["id"]: s["name"] for p in self.pipelines() for s in p.get("stages", [])}
    def by_stage(self, status="open"):
        """[{pipeline, pipeline_id, stage, stage_id, deals, value}] for every stage of every pipeline (zero rows included)."""
        ops = self.opportunities(status=status); rows = []
        for p in self.pipelines():
            for s in p.get("stages", []):
                mine = [o for o in ops if o.get("pipelineStageId") == s["id"]]
                rows.append({"pipeline": p["name"], "pipeline_id": p["id"], "stage": s["name"], "stage_id": s["id"], "deals": len(mine),
                             "value": round(sum(o["monetaryValue"] for o in mine), 2)})
        return rows
    @staticmethod
    def stage_is(stage_name, words): return any(w in str(stage_name or "").lower() for w in words)

    # ---- calendars
    def calendars(self):
        if self._cals is None: self._cals = self.a.calendars()
        return self._cals
    def calendar(self, calendar_id=None):
        cals = self.calendars()
        want = calendar_id or getattr(self.a, "cal_id", "")
        hit = next((c for c in cals if c["id"] == want), None)
        return hit or (cals[0] if len(cals) == 1 else (cals[0] if cals and not want else None))
    def free_slots(self, n=6, calendar_id=None, days=7):
        cal = self.calendar(calendar_id)
        return self.a.free_slots(n=n, calendar_id=cal["id"], days=days, lead_hours=0) if cal else []
    def appointments(self, start, end):
        out = []
        for c in self.calendars():
            for e in self.a.events(c["id"], start, end): out.append({**e, "calendar": c.get("name")})
        return out
    def has_appointment(self, contact_id, events): return any(e.get("contactId") == contact_id and str(e.get("appointmentStatus") or "").lower() != "cancelled" for e in events)
    def last_outbound(self, contact_id): return self.a.last_outbound(contact_id)

    # ---- numbers for reports
    def week(self, start, end):
        """This week's figures for the report, each straight from the API: appointments booked / showed per calendar, new contacts,
        open deals by stage and the value won."""
        # "booked this week" = made during the window (the event's dateAdded), whenever the call itself is; an event with no dateAdded
        # counts by its start time. So the read looks ahead as well as back.
        def _in(x):
            try: return start.timestamp() <= _ts(x) <= end.timestamp()
            except Exception: return False
        ev = [e for e in self.appointments(start, end + dt.timedelta(days=60)) if (_in(e["dateAdded"]) if e.get("dateAdded") else _in(e.get("startTime")))]
        new = [c for c in self.contacts(limit=500) if c.get("dateAdded") and start.timestamp() <= _ts(c["dateAdded"]) <= end.timestamp()]
        won = [o for o in self.opportunities(status="won")]
        return {"source": self.label, "appointments": len([e for e in ev if str(e.get("appointmentStatus") or "").lower() != "cancelled"]),
                "showed": len([e for e in ev if str(e.get("appointmentStatus") or "").lower() == "showed"]),
                "by_calendar": {c["name"]: len([e for e in ev if e.get("calendar") == c["name"]]) for c in self.calendars()},
                "new_contacts": len(new), "by_stage": self.by_stage(), "won": len(won), "won_value": round(sum(o["monetaryValue"] for o in won), 2)}


def _ts(x):
    from .adapters.ghl import _ts as f
    return f(x)


def provider():
    """The connected, live CRM for this workspace, or None (then the in-app pipeline / Leads table is the source). Never raises."""
    try:
        from .adapters import ghl
        if not ghl.gates()["ok"]: return None
        a = ghl.adapter()
        return GHLProvider(a) if getattr(a, "mode", "") == "live" else None
    except Exception:
        return None


def week_bounds(now=None):
    """Monday 00:00 to Sunday 23:59:59 of the current week in the workspace timezone (aware datetimes)."""
    from zoneinfo import ZoneInfo
    from . import settings
    z = ZoneInfo(settings.get("calendar_timezone", "Europe/London") or "Europe/London")
    now = (now or dt.datetime.now(z)).astimezone(z)
    start = (now - dt.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + dt.timedelta(days=7) - dt.timedelta(seconds=1)
