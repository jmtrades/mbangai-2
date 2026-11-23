"""GoHighLevel (LeadConnector) CRM adapter: contacts, pipelines/opportunities, calendars + free slots, notes, appointments.

Two implementations, one interface:
  MockGHL  - the default and the pitch demo: a tenant-local copy with fictional DEMO contacts (example.com), the same shapes the
             live API returns. Nothing leaves the app.
  LiveGHL  - services.leadconnectorhq.com (API v2, Version 2021-07-28, Private Integration token from this tenant's encrypted
             vault) through live/net.py (retries, rate limit, redaction). Used ONLY when the tenant's live_ghl_enabled switch is ON
             (flipped on the box with scripts/tenant_admin.py) AND the token + location id are in the vault.
READS run directly. WRITES (create contact, move stage, add note, book appointment) are never called from a chat or an agent:
propose() puts them in the approval queue as kind 'ghl-change' (owner-only approval), and apply() runs on approval."""
import datetime as dt, json, secrets, time
from .. import config, db, settings

BASE = "https://services.leadconnectorhq.com"
VERSION = "2021-07-28"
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

def gates():
    from .. import connections
    r = []
    if settings.get("live_ghl_enabled", False) is not True: r.append("owner switch live_ghl_enabled is OFF")
    try:
        c = connections.get("ghl")
        if not c.get("private_token") or not c.get("location_id"): r.append("no GHL Private Integration token + location id in this tenant's vault")
    except Exception: r.append("tenant vault unavailable")
    return {"ok": not r, "reasons": r}

def adapter():
    from .. import connections, tenancy
    if gates()["ok"]:
        t = tenancy.current() or {"id": "owner"}
        return LiveGHL(connections.get("ghl"), tenant=t["id"])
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
            return {"ok": False, "mode": "local", "location": None, "label": "GoHighLevel isn't connected: this is your own local pipeline inside this app (no sample contacts)",
                    "gates": gates()["reasons"], "fix": "Add the GHL Private Integration token + location id in Connections, then turn on live GHL."}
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
    def pipelines(self): return [{**PIPE, "id": self.LOCAL_PIPE_ID, "name": "Sales pipeline (local, GHL not connected)"} if self.real else PIPE]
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
    def create_contact(self, first, last="", email="", phone="", tags=None):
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
    def add_note(self, cid, body): return {"id": db.x("INSERT INTO ghl_notes(contact_id,body,created) VALUES(?,?,?)", (cid, body[:5000], time.time()))}
    # Package 12: without GoHighLevel connected there is no calendar provider. In a REAL workspace the appointment is only RECORDED on the
    # in-app calendar ('recorded_local': nobody invited, nothing confirmed, the opportunity stays out of the "Call booked" stage). In the
    # fictional DEMO workspace it is a labelled simulation ('demo_simulated'), never 'confirmed'.
    BOOK_STATUS = {True: "recorded_local", False: "demo_simulated"}
    def book(self, calendar_id, contact_id, start, end, title):
        from ..live import gcal
        aid = ("local_ap_" if self.real else "demo_ap_") + secrets.token_hex(4)
        status = self.BOOK_STATUS[bool(self.real)]
        gcal.LocalCalendar().create_event(aid, title, "Recorded on the in-app calendar via the GHL adapter (GoHighLevel not connected): not a confirmed booking",
                                          gcal._parse(start), gcal._parse(end), "Europe/London", contact_id or "")
        db.x("INSERT INTO ghl_appts VALUES(?,?,?,?,?,?,?,?)", (aid, calendar_id, contact_id, start, end, title, status, time.time()))
        return {"id": aid, "status": status, "mode": "mock" if not self.real else "local", "invite_sent": False, "confirmed": False,
                "note": ("Recorded on your in-app calendar only. GoHighLevel isn't connected, so nobody was invited and the call is not confirmed."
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
        from ..live import net
        r = net.request(method, BASE + path, tenant=self.tenant, headers={"Authorization": f"Bearer {self._t}", "Version": VERSION, "Accept": "application/json"}, **kw)
        return r.json() if r.content else {}
    def verify(self):
        j = self._req("GET", f"/locations/{self.loc}")
        return {"ok": True, "mode": "live", "location": (j.get("location") or {}).get("name", self.loc)}
    def contacts(self, query="", limit=50):
        j = self._req("GET", "/contacts/", params={"locationId": self.loc, "query": query or None, "limit": min(int(limit), 100)})
        return [{k: c.get(k) for k in ("id", "firstName", "lastName", "email", "phone", "tags", "source")} for c in j.get("contacts", [])]
    def get_contact(self, cid): return self._req("GET", f"/contacts/{cid}").get("contact", {})
    def pipelines(self):
        return [{"id": p["id"], "name": p["name"], "stages": [{"id": s["id"], "name": s["name"]} for s in p.get("stages", [])]}
                for p in self._req("GET", "/opportunities/pipelines", params={"locationId": self.loc}).get("pipelines", [])]
    def opportunities(self, pipeline_id=None):
        j = self._req("GET", "/opportunities/search", params={"location_id": self.loc, **({"pipeline_id": pipeline_id} if pipeline_id else {}), "limit": 100})
        return [{"id": o["id"], "name": o.get("name"), "contactId": o.get("contactId") or (o.get("contact") or {}).get("id"),
                 "pipelineStageId": o.get("pipelineStageId"), "status": o.get("status")} for o in j.get("opportunities", [])]
    def calendars(self): return [{"id": c["id"], "name": c.get("name")} for c in self._req("GET", "/calendars/", params={"locationId": self.loc}).get("calendars", [])]
    def free_slots(self, n=2, calendar_id=None):
        cal = calendar_id or self.cal_id or (self.calendars() or [{}])[0].get("id")
        if not cal: return []
        now = dt.datetime.now(dt.timezone.utc); tz = settings.get("calendar_timezone", "Europe/London") or "Europe/London"
        j = self._req("GET", f"/calendars/{cal}/free-slots", params={"startDate": int((now + dt.timedelta(hours=12)).timestamp() * 1000),
                                                                      "endDate": int((now + dt.timedelta(days=10)).timestamp() * 1000), "timezone": tz})
        out = []
        for day, v in sorted((k, v) for k, v in j.items() if isinstance(v, dict)):
            for s in v.get("slots", []):
                st = dt.datetime.fromisoformat(s)
                out.append({"start": s, "end": (st + dt.timedelta(minutes=30)).isoformat(), "tz": tz, "label": st.strftime("%a %d %b %H:%M"), "calendarId": cal})
                if len(out) >= n: return out
        return out
    def create_contact(self, first, last="", email="", phone="", tags=None):
        return self._req("POST", "/contacts/", json={"locationId": self.loc, "firstName": first, "lastName": last, "email": email or None, "phone": phone or None, "tags": tags or []}).get("contact", {})
    def move_stage(self, opp_id, stage_id): return self._req("PUT", f"/opportunities/{opp_id}", json={"pipelineStageId": stage_id})
    def add_note(self, cid, body): return self._req("POST", f"/contacts/{cid}/notes", json={"body": body[:5000]})
    def book(self, calendar_id, contact_id, start, end, title):
        return self._req("POST", "/calendars/events/appointments", json={"calendarId": calendar_id, "locationId": self.loc, "contactId": contact_id,
                                                                      "startTime": start, "endTime": end, "title": title, "appointmentStatus": "confirmed"})

# ---------------------------------------------------------------- writes go through the approval queue
ACTIONS = {"create_contact": ("first", "last", "email", "phone"), "move_stage": ("opp_id", "stage_id"), "add_note": ("contact_id", "body"),
           "book": ("calendar_id", "contact_id", "start", "end", "title")}
def propose(action, args, by, why=""):
    if action not in ACTIONS: raise ValueError(f"unknown GHL action {action}")
    args = {k: str(args.get(k) or "")[:2000] for k in ACTIONS[action]}
    a = adapter()
    body = f"GoHighLevel change ({a.mode}): {action}\n\n" + "\n".join(f"- {k}: {v}" for k, v in args.items()) + (f"\n\nWhy: {why}" if why else "")
    who = " ".join(x for x in (args.get("first"), args.get("last")) if x).strip()   # A19: the full recipient, not just "Test"
    to = f"{who} <{args['email']}>" if who and args.get("email") else who or args.get("email") or args.get("contact_id") or "-"
    qid = db.enqueue(None, "ghl", "ghl-change", f"GoHighLevel ({'LIVE' if a.mode == 'live' else 'mock'})", to,
                     f"GHL {action.replace('_', ' ')}", body, {"ghl_action": {"action": action, "args": args}, "mode": a.mode, "prospect_facing": False,
                      "transactional": True}, a.mode != "live")   # A19: an internal CRM change, not prospect mail: "New lead from MBang AI" isn't held
    db.audit(by, "ghl_change_proposed", f"queue:{qid}", action); return {"queue_id": qid, "mode": a.mode}

def apply(queue_row):
    """Runs on owner approval only."""
    meta = queue_row.get("meta") or {}
    act = meta.get("ghl_action") or {}
    if not act and meta.get("slot"):   # voice setter booking
        s = meta["slot"]; act = {"action": "book", "args": {"calendar_id": s.get("calendarId") or CAL["id"], "contact_id": "", "start": s["start"], "end": s["end"], "title": "Strategy call (DEMO caller)"}}
    if act.get("action") not in ACTIONS: return "nothing to apply"
    a = adapter()
    res = getattr(a, act["action"])(**act["args"])
    db.audit(queue_row.get("decided_by") or "owner", "ghl_change_applied", f"queue:{queue_row['id']}", f"{act['action']} ({a.mode})")
    return f"Applied on the {'LIVE' if a.mode == 'live' else 'MOCK'} GoHighLevel adapter: {act['action']} -> {json.dumps(res, default=str)[:200]}"
