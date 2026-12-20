"""GoHighLevel (LeadConnector) CRM adapter: contacts, pipelines/opportunities, calendars + free slots, notes, appointments.

Two implementations, one interface:
  MockGHL  - the default and the pitch demo: a tenant-local copy with fictional DEMO contacts (example.com), the same shapes the
             live API returns. Nothing leaves the app.
  LiveGHL  - the LeadConnector API through live/ghl_http.py, the one guarded GHL chokepoint (API v2, Version 2021-07-28, Private Integration token from this tenant's encrypted
             vault) through live/net.py (retries, rate limit, redaction). Used ONLY when the tenant's live_ghl_enabled switch is ON
             (flipped on the box with scripts/tenant_admin.py) AND the token + location id are in the vault.
READS run directly. WRITES (create contact, move stage, add note, book appointment) are never called from a chat or an agent:
propose() puts them in the approval queue as kind 'ghl-change' (owner-only approval), and apply() runs on approval."""
import datetime as dt, json, secrets, time
from .. import config, db, settings

from ..live import ghl_http
BASE, VERSION = ghl_http.BASE, ghl_http.VERSION
SCHEMA = ["CREATE TABLE IF NOT EXISTS ghl_contacts(id TEXT PRIMARY KEY, first TEXT, last TEXT, email TEXT, phone TEXT, tags TEXT, source TEXT, created REAL, demo INTEGER DEFAULT 1)",
          "CREATE TABLE IF NOT EXISTS ghl_opps(id TEXT PRIMARY KEY, contact_id TEXT, pipeline_id TEXT, stage_id TEXT, name TEXT, value REAL, status TEXT, updated REAL)",
          "CREATE TABLE IF NOT EXISTS ghl_notes(id INTEGER PRIMARY KEY, contact_id TEXT, body TEXT, created REAL)",
          "CREATE TABLE IF NOT EXISTS ghl_appts(id TEXT PRIMARY KEY, calendar_id TEXT, contact_id TEXT, start TEXT, end TEXT, title TEXT, status TEXT, created REAL)"]
PIPE = {"id": "pipe_demo_sales", "name": "DEMO Sales pipeline", "stages": [{"id": f"stg_{k}", "name": n} for k, n in
        (("new", "New lead"), ("qualified", "Qualified"), ("booked", "Call booked"), ("showed", "Showed"), ("won", "Won"), ("lost", "Lost"), ("nurture", "Nurture"))]}
CAL = {"id": "cal_demo_strategy", "name": "DEMO Strategy call (30 min)", "slotDuration": 30}
DEMO = [("Ava", "Brooks", "qualified"), ("Leo", "Marsh", "new"), ("Maya", "Okafor", "booked"), ("Sam", "Rivera", "new"), ("Isla", "Grant", "nurture"),
        ("Noah", "Patel", "showed"), ("Zara", "Hughes", "qualified"), ("Owen", "Clarke", "lost")]

class GHLDisabled(Exception): pass

import re as _re
_DATE_KEY = _re.compile(r"^\d{4}-\d{2}-\d{2}$")
def _ts(x):
    """Epoch seconds from GoHighLevel's two time shapes: epoch milliseconds, or an ISO string."""
    if isinstance(x, (int, float)): return float(x) / (1000.0 if x > 1e11 else 1.0)
    return dt.datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
def tags_equal(a, b):
    """S14: GoHighLevel lowercases tags ("MBANG-TEST" reads back "mbang-test"): compare them case-insensitively."""
    return sorted(str(x).strip().lower() for x in (a or [])) == sorted(str(x).strip().lower() for x in (b or []))
def has_tag(tags, tag): return str(tag).strip().lower() in {str(x).strip().lower() for x in (tags or [])}

# ---- S6: GoHighLevel's standard contact fields exist on every location. A form field is mapped onto them; a custom field with
# one of these names is never created (GoHighLevel answers 400 "... will conflict with ..." and used to block the whole step).
STANDARD_FIELDS = ("firstName", "lastName", "name", "email", "phone", "address1", "city", "state", "postalCode", "country", "companyName",
                   "website", "source", "tags", "dateOfBirth", "timezone")
def _norm_field(x): return _re.sub(r"[^a-z0-9]", "", str(x or "").lower())
_STANDARD = {_norm_field(x): x for x in STANDARD_FIELDS}
_STANDARD.update({"emailaddress": "email", "phonenumber": "phone", "mobile": "phone", "givenname": "firstName", "surname": "lastName", "familyname": "lastName",
                  "postcode": "postalCode", "zip": "postalCode", "zipcode": "postalCode", "company": "companyName", "dob": "dateOfBirth", "address": "address1"})
def standard_field(name):
    """The GoHighLevel standard contact field this name is (or is a plain alias of), else None."""
    return _STANDARD.get(_norm_field(name))
def standard_aliases():
    """Every spelling a form field may use for a standard field (camelCase, snake_case and the aliases above)."""
    out = set(STANDARD_FIELDS) | set(_STANDARD)
    out |= {_re.sub(r"(?<!^)(?=[A-Z])", "_", x).lower() for x in STANDARD_FIELDS}
    return sorted(out)

_T_CHECK = _re.compile(r"(?:^|_)(?:consent|opt_?in|opted|agree[ds]?|accept(?:s|ed)?|is|has|yes_?no|ready|subscribed?|confirm(?:ed)?)(?:_|$)|marketing_consent|consent", _re.I)
_T_DATE = _re.compile(r"(?:^|_)(?:date|dob|birthday|day|when|deadline|start(?:s|ed)?_on|due)(?:_|$)|_at$|_date$", _re.I)
_T_NUM = _re.compile(r"(?:^|_)(?:number_of|count|qty|quantity|age|amount|score|years?|months?|weeks?|sessions?)(?:_|$)|_count$|_number$", _re.I)
_T_LONG = _re.compile(r"(?:^|_)(?:notes?|description|details?|message|comments?|goals?|history|story|summary|background|anything_else)(?:_|$)", _re.I)
def field_type(name, kind="text"):
    """S6: the GoHighLevel dataType for a new custom field. An explicit kind wins; a plain 'text' is inferred from the field's name:
    consent / opt-in / yes-no -> CHECKBOX, dates -> DATE, numbers -> NUMERICAL, long answers -> LARGE_TEXT, else TEXT."""
    k = str(kind or "text").lower()
    explicit = {"number": "NUMERICAL", "numerical": "NUMERICAL", "date": "DATE", "phone": "PHONE", "bool": "CHECKBOX", "boolean": "CHECKBOX", "checkbox": "CHECKBOX",
                "long": "LARGE_TEXT", "large_text": "LARGE_TEXT", "longtext": "LARGE_TEXT"}
    if k in explicit: return explicit[k]
    n = _re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    if _T_CHECK.search(n): return "CHECKBOX"
    if _T_DATE.search(n): return "DATE"
    if _T_NUM.search(n): return "NUMERICAL"
    if _T_LONG.search(n): return "LARGE_TEXT"
    return "TEXT"

class CrmRefused(Exception):
    """The CRM answered a definite 'no' (HTTP 4xx) to one change: it did not happen, and the message is the provider's own."""
    def __init__(self, msg, status=None):
        super().__init__(msg); self.status = status
def provider_message(e):
    """The provider's own words out of a live/net.py LiveError ('POST host/path -> HTTP 400: {json}')."""
    t = str(e); body = t.split(": ", 1)[1] if "-> HTTP" in t and ": " in t else t
    try:
        j = json.loads(body[body.index("{"):])
        m = j.get("message") or j.get("error") or j.get("msg")
        if isinstance(m, list): m = "; ".join(str(x) for x in m)
        if m: return str(m)[:300]
    except Exception: pass
    m = _re.search(r'"message"\s*:\s*"([^"]{1,300})', body)
    return m.group(1) if m else body[:200]

def _stored(k):
    """A setting's stored value, or None when it was never set (settings.get would answer with the default instead)."""
    try:
        settings._init(); r = db.q("SELECT v FROM settings WHERE k=?", (k,), one=True)
        return json.loads(r["v"]) if r else None
    except Exception: return None

def live_switch():
    """S9: the ONE live switch for GoHighLevel, read by BOTH paths (this adapter: goal engine, voice setter; and the executor hub
    area `ghl_full`: chat). It is the owner's switch on the card (ex_live_ghl_full): whatever they set decides, for both paths.
    When the owner has never touched it: a workspace the box already switched on (the old box-only live_ghl_enabled) stays on, and
    otherwise a real workspace is live once connected and the demo workspace is not (exec_hub.live_on's rule for every area).
    The box keeps an extra lock: ghl_live_locked (box-only) switches both paths off whatever else is set."""
    if settings.get("ghl_live_locked", False) is True: return False
    own = _stored("ex_live_ghl_full")
    if own is not None: return bool(own)
    if settings.get("live_ghl_enabled", False) is True: return True
    try:
        from .. import exec_hub as _hub
        return bool(_hub._real())
    except Exception: return False

def gates():
    from .. import connections
    r = []
    if not live_switch(): r.append("owner switch live_ghl_enabled is OFF")
    try:
        c = connections.get("ghl")
        if not c.get("private_token") or not c.get("location_id"): r.append("no GHL Private Integration token + location id in this tenant's vault")
    except Exception: r.append("tenant vault unavailable")
    return {"ok": not r, "reasons": r}

def adapter():
    from .. import connections, tenancy
    if gates()["ok"]:
        t = tenancy.current() or {"id": "owner"}
        from .. import oauth_connect
        grant = oauth_connect.fresh("ghl", connections.get("ghl"))
        if not grant or not connections.has("ghl"):
            raise GHLDisabled("CRM access has changed. Reconnect the account before continuing.")
        return LiveGHL(grant, tenant=t["id"])
    return MockGHL()

class MockGHL:
    mode = "mock"
    def __init__(self):
        for s in SCHEMA: db.x(s)
        from .. import live_ops
        self.real = live_ops.no_fakes()
        if not self.real and not db.q("SELECT 1 FROM ghl_contacts LIMIT 1", one=True): self._seed()   # fictional contacts: demo only
    def _seed(self):
        now = time.time()
        for i, (f, l, stage) in enumerate(DEMO):
            cid = f"demo_ct_{i+1:03d}"
            db.x("INSERT OR IGNORE INTO ghl_contacts VALUES(?,?,?,?,?,?,?,?,1)", (cid, f, l, f"{f.lower()}.{l.lower()}@example.com", f"+44770090{i:04d}"[:13], json.dumps(["DEMO"]), "DEMO seed", now - i * 3600))
            db.x("INSERT OR IGNORE INTO ghl_opps VALUES(?,?,?,?,?,?,?,?)", (f"demo_op_{i+1:03d}", cid, PIPE["id"], f"stg_{stage}", f"{f} {l} (DEMO)", 0, "open", now - i * 3600))
    def verify(self):
        if self.real:
            return {"ok": False, "mode": "local", "location": None, "label": "No CRM connected: this is your own local pipeline inside this app (no sample contacts)",
                    "gates": gates()["reasons"], "fix": "Connect your CRM in Connections, then switch on live CRM writes."}
        return {"ok": True, "mode": "mock", "location": "DEMO location (fictional)", "label": "DEMO data", "gates": gates()["reasons"]}
    def _real_only(self): return " AND coalesce(c.demo,0)=0" if self.real else ""
    def contacts(self, query="", limit=50):
        q = f"%{(query or '').lower()}%"
        rows = db.q("SELECT * FROM ghl_contacts c WHERE lower(first||' '||last||' '||email) LIKE ?" + self._real_only() + " ORDER BY created DESC LIMIT ?", (q, limit))
        return [self._ct(r) for r in rows]
    def _ct(self, r): return {"id": r["id"], "firstName": r["first"], "lastName": r["last"], "email": r["email"], "phone": r["phone"], "tags": json.loads(r["tags"] or "[]"), "source": r["source"]}
    def get_contact(self, cid):
        r = db.q("SELECT * FROM ghl_contacts c WHERE id=?" + self._real_only(), (cid,), one=True)
        if not r: raise KeyError(cid)
        return {**self._ct(r), "notes": db.q("SELECT body, created FROM ghl_notes WHERE contact_id=? ORDER BY id DESC", (cid,))}
    LOCAL_PIPE_ID = "pipe_local_sales"   # the real owner's own local pipeline: never presented with a demo id
    def pipelines(self): return [{**PIPE, "id": self.LOCAL_PIPE_ID, "name": "Sales pipeline (in this app, no CRM connected)"} if self.real else PIPE]
    def opportunities(self, pipeline_id=None):
        rows = db.q("SELECT o.*, c.first, c.last FROM ghl_opps o LEFT JOIN ghl_contacts c ON c.id=o.contact_id WHERE o.pipeline_id=?"
                    + (" AND c.id IS NOT NULL AND coalesce(c.demo,0)=0" if self.real else "") + " ORDER BY o.updated DESC",
                    (PIPE["id"] if pipeline_id in (None, "", self.LOCAL_PIPE_ID) else pipeline_id,))
        names = {s["id"]: s["name"] for s in PIPE["stages"]}
        return [{"id": r["id"], "name": r["name"], "contactId": r["contact_id"], "pipelineStageId": r["stage_id"], "stage": names.get(r["stage_id"], r["stage_id"]), "status": r["status"]} for r in rows]
    def calendars(self): return [] if self.real else [CAL]   # no connected calendar -> no calendar offered (never an invented one)
    def free_slots(self, n=2, calendar_id=None):
        if self.real: return []   # availability must come from a connected, account-bound calendar; none is connected here
        from ..live import gcal
        cal = gcal.LocalCalendar()
        return [{**s, "calendarId": calendar_id or CAL["id"]} for s in gcal.offer_slots(cal, n=n)]
    # ---- writes (called only by apply() after approval)
    def create_contact(self, first, last="", email="", phone="", tags=None, source=None):
        if self.real:   # a real lead the owner typed in: stored as real data in the local pipeline, never tagged DEMO
            cid = "local_ct_" + secrets.token_hex(4); tags = [t for t in (tags or []) if t != "DEMO"]
            db.x("INSERT INTO ghl_contacts VALUES(?,?,?,?,?,?,?,?,0)", (cid, first, last, email, phone, json.dumps(tags), config.BRAND, time.time()))
            db.x("INSERT INTO ghl_opps VALUES(?,?,?,?,?,?,?,?)", ("local_op_" + secrets.token_hex(4), cid, PIPE["id"], "stg_new", f"{first} {last}".strip(), 0, "open", time.time()))
            return {"id": cid}
        cid = "demo_ct_" + secrets.token_hex(4)
        db.x("INSERT INTO ghl_contacts VALUES(?,?,?,?,?,?,?,?,1)", (cid, first, last, email, phone, json.dumps(tags or ["DEMO"]), config.BRAND, time.time()))
        db.x("INSERT INTO ghl_opps VALUES(?,?,?,?,?,?,?,?)", ("demo_op_" + secrets.token_hex(4), cid, PIPE["id"], "stg_new", f"{first} {last}".strip() + " (DEMO)", 0, "open", time.time()))
        return {"id": cid}
    def move_stage(self, opp_id, stage_id):
        if stage_id not in {s["id"] for s in PIPE["stages"]}: raise ValueError("unknown stage")
        db.x("UPDATE ghl_opps SET stage_id=?, updated=? WHERE id=?", (stage_id, time.time(), opp_id)); return {"id": opp_id, "pipelineStageId": stage_id}
    def add_note(self, contact_id, body): return {"id": db.x("INSERT INTO ghl_notes(contact_id,body,created) VALUES(?,?,?)", (contact_id, body[:5000], time.time()))}
    # Package 12: without GoHighLevel connected there is no calendar provider. In a REAL workspace the appointment is only RECORDED on the
    # in-app calendar ('recorded_local': nobody invited, nothing confirmed, the opportunity stays out of the "Call booked" stage). In the
    # fictional DEMO workspace it is a labelled simulation ('demo_simulated'), never 'confirmed'.
    BOOK_STATUS = {True: "recorded_local", False: "demo_simulated"}
    def book(self, calendar_id, contact_id, start, end, title, notify=False):
        from ..live import gcal
        aid = ("local_ap_" if self.real else "demo_ap_") + secrets.token_hex(4)
        status = self.BOOK_STATUS[bool(self.real)]
        gcal.LocalCalendar().create_event(aid, title, "Recorded on the in-app calendar (no CRM connected): not a confirmed booking",
                                          gcal._parse(start), gcal._parse(end), "Europe/London", contact_id or "")
        db.x("INSERT INTO ghl_appts VALUES(?,?,?,?,?,?,?,?)", (aid, calendar_id, contact_id, start, end, title, status, time.time()))
        return {"id": aid, "status": status, "mode": "mock" if not self.real else "local", "invite_sent": False, "confirmed": False,
                "note": ("Recorded on your in-app calendar only. No CRM is connected, so nobody was invited and the call is not confirmed."
                         if self.real else "DEMO simulation: fictional data, nothing booked.")}
    def appointments(self): return db.q("SELECT * FROM ghl_appts ORDER BY start")

class LiveGHL:
    mode = "live"
    def __init__(self, creds, tenant="-"):
        c = dict(creds or {})
        if not c.get("private_token") or not c.get("location_id"): raise GHLDisabled("missing GHL token / location id")
        from .. import test_accounts as TA   # WIRING 2026-11-23: owner / test workspace: the sandbox location only
        why = TA.ghl_location_reason(c["location_id"])
        if why: raise GHLDisabled(why)
        self._t, self.loc, self.tenant, self.cal_id = c["private_token"], c["location_id"], tenant, c.get("calendar_id") or ""
    def _req(self, method, path, **kw):
        from ..live import net as _net
        from .. import provider_errors as _PE
        try: r = ghl_http.request(method, path, token=self._t, location_id=self.loc, tenant=self.tenant, where="adapter", **kw)   # S1: guarded before any I/O
        except ghl_http.Refused as e: raise GHLDisabled(str(e)) from None
        except _net.LiveError as e:   # S13: a 4xx is GoHighLevel's definite answer: say what it said, what to do, and that a retry won't help
            pe = _PE.from_live_error(e, path, method) if (e.status and 400 <= int(e.status) < 500 and int(e.status) != 429) else None
            if pe is None: raise
            raise pe from None
        return r.json() if r.content else {}
    def verify(self):
        j = self._req("GET", f"/locations/{self.loc}")
        if not ghl_http.matches_location(j, self.loc):
            raise GHLDisabled("GoHighLevel did not confirm this location.")
        return {"ok": True, "mode": "live", "location": (j.get("location") or {}).get("name", self.loc)}
    CONTACT_KEYS = ("id", "firstName", "lastName", "contactName", "email", "phone", "tags", "source", "dnd", "dndSettings", "dateAdded", "isExample")
    def contacts(self, query="", limit=50, filters=None):
        """S14: POST /contacts/search (API v2; GET /contacts/ is deprecated), paged until `limit` or the end."""
        out, page, size = [], 1, min(max(int(limit), 1), 100)
        while len(out) < int(limit) and page <= 50:
            body = {"locationId": self.loc, "pageLimit": size, "page": page, **({"query": query} if query else {}), **({"filters": filters} if filters else {})}
            j = self._req("POST", "/contacts/search", json=body, idempotent=True)
            rows = j.get("contacts") or []
            out += [{k: c.get(k) for k in self.CONTACT_KEYS} for c in rows]
            if len(rows) < size or len(out) >= int(j.get("total") or 0): break
            page += 1
        return out[: int(limit)]
    def find_contact(self, email=None, name=None):
        """One contact by exact email (preferred) or by name; None when there is no single clear match. Read back by id, never guessed."""
        if email:
            rows = [c for c in self.contacts(query=email, limit=20) if (c.get("email") or "").lower() == email.lower()]
            return rows[0] if rows else None
        if name:
            want = " ".join(name.lower().split())
            rows = [c for c in self.contacts(query=name, limit=20)
                    if want in " ".join(str(c.get(k) or "") for k in ("firstName", "lastName")).lower() or want in str(c.get("contactName") or "").lower()]
            return rows[0] if len(rows) == 1 else None
        return None
    def get_contact(self, cid): return self._req("GET", f"/contacts/{cid}").get("contact", {})
    def pipelines(self):
        return [{"id": p["id"], "name": p["name"], "stages": [{"id": s["id"], "name": s["name"]} for s in p.get("stages", [])]}
                for p in self._req("GET", "/opportunities/pipelines", params={"locationId": self.loc}).get("pipelines", [])]
    def opportunities(self, pipeline_id=None, status=None):
        j = self._req("GET", "/opportunities/search", params={"location_id": self.loc, **({"pipeline_id": pipeline_id} if pipeline_id else {}),
                                                              **({"status": status} if status else {}), "limit": 100})
        return [{"id": o["id"], "name": o.get("name"), "contactId": o.get("contactId") or (o.get("contact") or {}).get("id"),
                 "pipelineId": o.get("pipelineId"), "pipelineStageId": o.get("pipelineStageId"), "status": o.get("status"),
                 "monetaryValue": float(o.get("monetaryValue") or 0), "contact": o.get("contact") or {},
                 "lastChange": o.get("lastStageChangeAt") or o.get("lastStatusChangeAt") or o.get("updatedAt")} for o in j.get("opportunities", [])]
    def events(self, calendar_id, start, end):
        """Appointments on one calendar between two datetimes (GET /calendars/events; times in epoch milliseconds)."""
        j = self._req("GET", "/calendars/events", params={"locationId": self.loc, "calendarId": calendar_id,
                                                          "startTime": int(start.timestamp() * 1000), "endTime": int(end.timestamp() * 1000)})
        return j.get("events") or []
    def latest_activity(self, contact_id):
        """Latest conversation direction. Never presume silence after an unreadable reply."""
        j = self._req("GET", "/conversations/search", params={"locationId": self.loc, "contactId": contact_id})
        latest = None
        for cv in j.get("conversations") or []:
            direction = str(cv.get("lastMessageDirection") or "").lower()
            if direction not in ("inbound","outbound") or not cv.get("lastMessageDate"): return None
            stamp = _ts(cv["lastMessageDate"])
            if not latest or stamp > latest[1] or (stamp == latest[1] and direction == "inbound"):
                latest = (direction,stamp)
        return latest

    def last_outbound(self, contact_id):
        """Epoch seconds of the last message WE sent this contact (None when there is none): the conversation's own record, not dateAdded."""
        j = self._req("GET", "/conversations/search", params={"locationId": self.loc, "contactId": contact_id})
        best = None
        for cv in j.get("conversations") or []:
            cand = cv.get("lastOutboundMessageDate") or (cv.get("lastMessageDate") if str(cv.get("lastMessageDirection") or "").lower() == "outbound" else None)
            if cand is None and cv.get("id"):
                msgs = (self._req("GET", f"/conversations/{cv['id']}/messages").get("messages") or {})
                msgs = msgs.get("messages") if isinstance(msgs, dict) else msgs
                outs = [m.get("dateAdded") for m in (msgs or []) if str(m.get("direction") or "").lower() == "outbound" and m.get("dateAdded")]
                cand = max(outs, key=_ts) if outs else None
            if cand is not None and (best is None or _ts(cand) > best): best = _ts(cand)
        return best
    def calendars(self): return [{"id": c["id"], "name": c.get("name")} for c in self._req("GET", "/calendars/", params={"locationId": self.loc}).get("calendars", [])]
    def free_slots(self, n=2, calendar_id=None, days=10, lead_hours=12):
        cal = calendar_id or self.cal_id or (self.calendars() or [{}])[0].get("id")
        if not cal: return []
        now = dt.datetime.now(dt.timezone.utc); tz = settings.get("calendar_timezone", "Europe/London") or "Europe/London"
        j = self._req("GET", f"/calendars/{cal}/free-slots", params={"startDate": int((now + dt.timedelta(hours=lead_hours)).timestamp() * 1000),
                                                                      "endDate": int((now + dt.timedelta(days=days)).timestamp() * 1000), "timezone": tz})
        out = []
        for day, v in sorted((k, v) for k, v in j.items() if _DATE_KEY.match(str(k)) and isinstance(v, dict)):   # S14: date keys only ("traceId" is not a day)
            for s in v.get("slots", []):
                st = dt.datetime.fromisoformat(s)
                out.append({"start": s, "end": (st + dt.timedelta(minutes=30)).isoformat(), "tz": tz, "label": st.strftime("%a %d %b %H:%M"), "calendarId": cal})
                if len(out) >= n: return out
        return out
    def create_contact(self, first, last="", email="", phone="", tags=None, source=None):
        """S13: an UPSERT (POST /contacts/upsert) with tags and source. An email that already exists links that contact instead of
        answering 'This location does not allow duplicated contacts.'; the result says which happened ('new')."""
        body = {"locationId": self.loc, "firstName": first, "lastName": last, "tags": list(tags or []),
                **({"email": email} if email else {}), **({"phone": phone} if phone else {}), **({"source": source} if source else {})}
        j = self._req("POST", "/contacts/upsert", json=body, idempotent=True)
        c = j.get("contact") or {}
        return {**c, "new": bool(j.get("new", True))}
    def move_stage(self, opp_id, stage_id): return self._req("PUT", f"/opportunities/{opp_id}", json={"pipelineStageId": stage_id})
    def add_note(self, contact_id, body): return self._req("POST", f"/contacts/{contact_id}/notes", json={"body": body[:5000]})
    def book(self, calendar_id, contact_id, start, end, title, notify=False):
        from .. import booking_notify as BN   # S3: toNotify is always sent (HighLevel defaults it to true); S14: one ISO form for both ends
        return self._req("POST", "/calendars/events/appointments", json={"calendarId": calendar_id, "locationId": self.loc, "contactId": contact_id,
                                                                      "startTime": BN.iso(start), "endTime": BN.iso(end), "title": title, "appointmentStatus": "confirmed",
                                                                      "toNotify": BN.resolve(notify)})

# ---------------------------------------------------------------- writes go through the approval queue
ACTIONS = {"create_contact": ("first", "last", "email", "phone", "tags", "source"), "move_stage": ("opp_id", "stage_id"), "add_note": ("contact_id", "body"),
           "book": ("calendar_id", "contact_id", "start", "end", "title", "notify")}

REQUIRED_IDS = {"add_note": ("contact_id",), "move_stage": ("opp_id", "stage_id"), "book": ("calendar_id", "contact_id")}

def self_check():
    """S8: every ACTIONS entry's argument names are parameters of that method on BOTH adapters (apply() calls it with **args).
    Run at import: a mismatch (add_note took `cid` while the card passed `contact_id`) fails at startup, not on the owner's tap."""
    import inspect
    bad = []
    for cls in (MockGHL, LiveGHL):
        for action, names in ACTIONS.items():
            fn = getattr(cls, action, None)
            params = set(inspect.signature(fn).parameters) if fn else set()
            miss = [n for n in names if n not in params]
            if miss or fn is None: bad.append(f"{cls.__name__}.{action} is missing {miss or 'the method'}")
    if bad: raise RuntimeError("GHL ACTIONS do not match the adapter methods: " + "; ".join(bad))
    return True

def _book_lines(a, args):
    """S3: what a booking card shows besides the raw ids: the calendar's name, the time in the workspace timezone with the zone
    named, who it is with, and whether that person is notified."""
    from .. import booking_notify as BN
    out = []
    try:
        cal = next((c for c in a.calendars() if c.get("id") == args["calendar_id"]), None)
        out.append(f"Calendar: {cal['name']}" if cal else "Calendar: not found in this location")
    except Exception: out.append("Calendar: could not be read")
    try: out.append("When: " + BN.when_line(args["start"], args["end"] or None))
    except Exception: out.append(f"When: {args['start']}")
    try:
        c = a.get_contact(args["contact_id"]) if args.get("contact_id") else {}
        nm = " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x).strip() or c.get("contactName") or ""
        out.append(f"Contact: {nm} <{c.get('email') or 'no email on file'}>" if (nm or c.get("email")) else "Contact: not found")
    except Exception: out.append("Contact: not found")
    out.append(BN.line(args["notify"]))
    return out

def _move_names(a, opp_id, stage_id):
    """The deal's name, its current stage's name and the target stage's name (each falls back to the raw id), read before the move."""
    stages, deal, cur = {}, opp_id, ""
    try:
        for p in a.pipelines(): stages.update({s["id"]: s["name"] for s in p.get("stages") or []})
    except Exception: pass
    try:
        o = next((o for o in a.opportunities() if o.get("id") == opp_id), None)
        if o: deal, cur = o.get("name") or opp_id, o.get("pipelineStageId") or ""
    except Exception: pass
    return deal, (stages.get(cur, cur) or "an unknown stage"), stages.get(stage_id, stage_id)

def _policy_class(action, notify=False):
    """S9: the same classification the executor hub uses (exec_hub.ghl_class): read / internal / person."""
    try:
        from .. import exec_hub as _hub
        return _hub.ghl_class(action, {"notify": notify})
    except Exception: return "person"

def propose(action, args, by, why=""):
    if action not in ACTIONS: raise ValueError(f"unknown GHL action {action}")
    raw = args or {}
    args = {k: str(raw.get(k) or "")[:2000] for k in ACTIONS[action]}
    a = adapter()
    notify = False
    if action == "create_contact":   # S13 / R7: a contact can be labelled at creation (tags) and carries where it came from
        t = raw.get("tags") or []
        args["tags"] = [str(x)[:60] for x in (t if isinstance(t, (list, tuple)) else [t]) if str(x).strip()]
        args["source"] = str(raw.get("source") or "")[:120]
    _bad = [k for k in REQUIRED_IDS.get(action, ()) if str(args.get(k) or "").strip().lower() in ("", "none", "null", "undefined")]
    if _bad and a.mode == "live":   # S12: a live CRM change always names what it changes
        raise ValueError(f"GoHighLevel {action.replace('_', ' ')} needs a real {' and '.join(b.replace('_', ' ') for b in _bad)}, so nothing was queued.")
    if action == "book":   # S3: an explicit choice on every booking; the card says it and the request carries it
        from .. import booking_notify as BN
        notify = args["notify"] = BN.resolve(raw.get("notify"))
    body = f"GoHighLevel change ({a.mode}): {action}\n\n" + "\n".join(f"- {k}: {v}" for k, v in args.items()) + (f"\n\nWhy: {why}" if why else "")
    if action == "book": body += "\n\n" + "\n".join(_book_lines(a, args))
    if action == "move_stage": body += "\n\nChange: Move {} from {} to {}".format(*_move_names(a, args["opp_id"], args["stage_id"]))
    who = " ".join(x for x in (args.get("first"), args.get("last")) if x).strip()   # A19: the full recipient, not just "Test"
    to = f"{who} <{args['email']}>" if who and args.get("email") else who or args.get("email") or args.get("contact_id") or "-"
    qid = db.enqueue(None, "ghl", "ghl-change", f"GoHighLevel ({'LIVE' if a.mode == 'live' else 'mock'})", to,
                     f"GHL {action.replace('_', ' ')}", body, {"ghl_action": {"action": action, "args": args}, "mode": a.mode, "prospect_facing": bool(notify),
                      "transactional": not notify, "notify": bool(notify), "verbatim": True,
                      "policy": _policy_class(action, notify)}, a.mode != "live")   # S3: a notifying booking reaches a person   # A19: an internal CRM change, not prospect mail: "New lead from MBang AI" isn't held
    db.audit(by, "ghl_change_proposed", f"queue:{qid}", action); return {"queue_id": qid, "mode": a.mode}

def apply(queue_row):
    """Runs on owner approval only."""
    meta = queue_row.get("meta") or {}
    act = meta.get("ghl_action") or {}
    practice = not act and bool(meta.get("slot"))
    if practice:   # legacy and new voice setter drafts have NO verified contact
        s = meta["slot"]; act = {"action": "book", "args": {"calendar_id": s.get("calendarId") or CAL["id"], "contact_id": "", "start": s["start"], "end": s["end"], "title": "Strategy call (DEMO caller)", "notify": False}}
    if act.get("action") not in ACTIONS: return "nothing to apply"
    a = MockGHL() if practice else adapter()
    moved = _move_names(a, act["args"].get("opp_id"), act["args"].get("stage_id")) if act["action"] == "move_stage" else None
    res = getattr(a, act["action"])(**act["args"])
    if moved:   # the delivery line names the deal and both stages, never the raw GoHighLevel JSON
        db.audit(queue_row.get("decided_by") or "owner", "ghl_change_applied", f"queue:{queue_row['id']}", f"move_stage ({a.mode})")
        return f"Applied on the {'LIVE' if a.mode == 'live' else 'MOCK'} GoHighLevel adapter: Moved {moved[0]} from {moved[1]} to {moved[2]}."
    db.audit(queue_row.get("decided_by") or "owner", "ghl_change_applied", f"queue:{queue_row['id']}", f"{act['action']} ({a.mode})")
    if act["action"] == "create_contact" and a.mode == "live" and isinstance(res, dict) and res.get("new") is False:   # S13: say it was linked, not created
        nm = " ".join(x for x in (res.get("firstName"), res.get("lastName")) if x).strip() or res.get("contactName") or res.get("email") or "an existing contact"
        return f"Applied on the LIVE GoHighLevel adapter: Already exists as {nm}; I linked that contact instead (no duplicate was created). Contact id {res.get('id')}."
    return f"Applied on the {'LIVE' if a.mode == 'live' else 'MOCK'} GoHighLevel adapter: {act['action']} -> {json.dumps(res, default=str)[:200]}"

self_check()   # S8: fail at startup, not on the owner's tap
