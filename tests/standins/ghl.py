"""S15: a recorded stand-in for services.leadconnectorhq.com (GoHighLevel API v2, Version 2021-07-28).

State mirrors the sandbox sub-account the wiring run used ("MBang AI Sandbox": a TEST Sales Pipeline, a "TEST Strategy Call" calendar,
GHL's "(Example)" seed contacts and a few MBANG-TEST contacts), with FAKE ids. Error bodies are the real ones quoted in Junior's
sandbox prompt (S6 standard-field 400, S12 contact not found, S13 duplicates not allowed). Tags read back lowercased and the
free-slots answer carries a non-date "traceId" key, as the live API does (S14).

Every request is recorded in `requests`. A request that names a location outside `allow` is answered 403 and recorded in
`violations`; the conftest fixture fails the test when any are left at teardown."""
import datetime as dt, itertools, re

SANDBOX_LOC = "sbxLoc0TESTnotREAL01"
ALDERSTONE = "c50h278bZfa5sMg0Lo58"          # the production location the owner / test workspace must never name
TOKEN = "pit-TEST-NOT-REAL"
TOKEN_NO_NOTES = "pit-TEST-NOT-REAL-fake-no-notes-scope"   # "fake": the repo secret scan allows it
PIPE, STG_NEW, STG_BOOKED, STG_WON, STG_LOST = "pipeTEST0001", "stgNEW0001", "stgBOOKED01", "stgWON00001", "stgLOST0001"
CAL = "calTESTstrategy01"
WF = "wfTESTnurture001"
STANDARD_FIELDS = ("firstName", "lastName", "name", "email", "phone", "address1", "city", "state", "postalCode", "country", "companyName",
                   "website", "source", "tags", "dateOfBirth", "timezone")
_STD = {re.sub(r"[^a-z0-9]", "", x.lower()): x for x in STANDARD_FIELDS}
_STD.update({"firstname": "firstName", "lastname": "lastName", "postalcode": "postalCode", "companyname": "companyName", "dateofbirth": "dateOfBirth"})


def std_field_400(name):
    return 400, {"statusCode": 400, "message": "You cannot create a Custom Field with the same name as an existing Standard Field. "
                                               f"In this case, {name} will conflict with contact.{_STD[re.sub(r'[^a-z0-9]', '', name.lower())]}"}


class GHLStandin:
    def __init__(self, location=SANDBOX_LOC):
        self.loc, self.allow = location, {location}
        self.location_name = "MBang AI Sandbox"
        self.requests, self.violations = [], []
        self._n = itertools.count(1)
        self.contacts, self.notes, self.opps, self.appts, self.fields, self.messages, self.enrolments = {}, {}, {}, {}, {}, [], []
        self.conversations = {}   # contact id -> [{"direction": "outbound"|"inbound", "dateAdded": iso}]
        self.pipelines = [{"id": PIPE, "name": "TEST Sales Pipeline", "stages": [{"id": STG_NEW, "name": "New Lead"}, {"id": STG_BOOKED, "name": "Booked"},
                                                                             {"id": STG_WON, "name": "Won"}, {"id": STG_LOST, "name": "Lost"}]}]
        self.calendars = [{"id": CAL, "name": "TEST Strategy Call", "locationId": location, "slotDuration": 30}]
        self.workflows = [{"id": WF, "name": "TEST New lead nurture", "status": "published"}, {"id": "wfTESTdraft0001", "name": "TEST Draft flow", "status": "draft"}]
        self.slot_days = 3; self.slots_per_day = ("10:00", "14:30")
        self.fail_next = []   # [(method, path-substring, status, body)] one-shot recorded failures a test queues
        self.seed()

    # ------------------------------------------------------------ seed + helpers for tests
    def _id(self, p): return f"{p}TEST{next(self._n):06d}"
    def add_contact(self, first, last="", email=None, tags=(), dnd=False, added_days_ago=10, example=False, phone=None):
        cid = self._id("ct")
        self.contacts[cid] = {"id": cid, "locationId": self.loc, "firstName": first, "lastName": last, "contactName": f"{first} {last}".strip(),
                              "email": email, "phone": phone, "tags": [str(t).lower() for t in tags], "dnd": bool(dnd), "source": "stand-in",
                              "dndSettings": ({"Email": {"status": "active"}} if dnd else {}),
                              "dateAdded": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=added_days_ago)).isoformat(timespec="seconds"),
                              **({"isExample": True} if example else {})}
        return cid
    def add_opp(self, contact_id, stage=STG_NEW, name=None, value=0, status="open"):
        oid = self._id("op")
        self.opps[oid] = {"id": oid, "locationId": self.loc, "pipelineId": PIPE, "pipelineStageId": stage, "name": name or f"MBANG-TEST deal {oid[-3:]}",
                          "status": status, "monetaryValue": value, "contactId": contact_id}
        return oid
    def add_appt(self, contact_id, start, minutes=30, title="MBANG-TEST strategy call", status="confirmed"):
        aid = self._id("ap"); st = start if isinstance(start, dt.datetime) else dt.datetime.fromisoformat(start)
        self.appts[aid] = {"id": aid, "calendarId": CAL, "locationId": self.loc, "contactId": contact_id, "title": title, "appointmentStatus": status,
                           "startTime": st.isoformat(), "endTime": (st + dt.timedelta(minutes=minutes)).isoformat(),
                           "dateAdded": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        return aid
    def seed(self):
        for i, (f, l, dom) in enumerate((("Ava", "Brooks (Example)", "example.invalid"), ("Leo", "Marsh (Example)", "example.invalid"), ("Maya", "Okafor (Example)", "example.invalid"),
                                         ("Sam", "Rivera (Example)", "example-real-looking.test"), ("Isla", "Grant (Example)", "example-real-looking.test"))):
            self.add_contact(f, l, f"{f.lower()}@{dom}", example=True, added_days_ago=40 + i)
        self.jane = self.add_contact("MBANG-TEST Jane", "Full", "test+2@example.invalid", tags=["MBANG-TEST"])
        self.sam = self.add_contact("MBANG-TEST Sam", "Card", "test+1@example.invalid", tags=["MBANG-TEST"])
        self.kim = self.add_contact("MBANG-TEST Kim", "Chat", "test+4@example.invalid", tags=["MBANG-TEST"])
        self.opp_new = self.add_opp(self.jane, STG_NEW, "MBANG-TEST Jane Full deal", 500)
        self.opp_booked = self.add_opp(self.sam, STG_BOOKED, "MBANG-TEST Sam Card deal", 750)
        now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
        self.add_appt(self.sam, now + dt.timedelta(hours=1)); self.add_appt(self.sam, now + dt.timedelta(hours=3), title="MBANG-TEST strategy call (card)")
    def fail(self, method, contains, status, body): self.fail_next.append((method, contains, status, body))
    def sent(self, method=None, contains=""):
        return [r for r in self.requests if (not method or r["method"] == method) and contains in r["path"]]
    def bodies(self, method, contains=""): return [r["json"] for r in self.sent(method, contains)]

    # ------------------------------------------------------------ the server
    def _named(self, path, q, body):
        ids = re.findall(r"/locations/([^/]+)", path)
        for src in (q or {}, body if isinstance(body, dict) else {}):
            for k in ("locationId", "location_id"):
                if src.get(k) not in (None, ""): ids.append(str(src[k]))
        return ids

    def handle(self, method, path, q, body, data, headers):
        rec = {"method": method, "path": path, "params": dict(q or {}), "json": body, "data": data}
        self.requests.append(rec)
        for x in self._named(path, q, body):
            if x not in self.allow:
                self.violations.append(f"GHL {method} {path} named non-allowlisted location {x}")
                return 403, {"statusCode": 403, "message": "The token does not have access to this location."}
        if path == "/oauth/token":
            return 200, {"access_token": TOKEN, "refresh_token": "rt-TEST-NOT-REAL", "expires_in": 86399, "locationId": self.loc, "userType": "Location",
                         "scope": (data or {}).get("scope") or "contacts.readonly contacts.write"}
        auth = str(headers.get("Authorization") or headers.get("authorization") or "")
        if auth.replace("Bearer ", "") not in (TOKEN, TOKEN_NO_NOTES): return 401, {"statusCode": 401, "message": "Invalid Private Integration token"}
        for i, (m, sub, status, fb) in enumerate(self.fail_next):
            if m == method and sub in path:
                self.fail_next.pop(i); return status, fb
        if "/notes" in path and auth.endswith(TOKEN_NO_NOTES) and method != "GET":
            return 403, {"statusCode": 403, "message": "The token is not authorized for this scope."}
        for rx, fn in self.ROUTES:
            m = re.fullmatch(rx, path)
            if m and fn.__name__.startswith(method.lower() + "_"): return fn(self, q or {}, body if isinstance(body, dict) else {}, *m.groups())
        return 404, {"statusCode": 404, "message": f"Cannot {method} {path}"}

    # ---- locations + custom fields
    def get_location(self, q, b, lid): return 200, {"location": {"id": lid, "name": self.location_name, "timezone": "Europe/London"}}
    def get_fields(self, q, b, lid): return 200, {"customFields": list(self.fields.values())}
    def post_fields(self, q, b, lid):
        name = str(b.get("name") or "")
        if re.sub(r"[^a-z0-9]", "", name.lower()) in _STD: return std_field_400(name)
        if any(f["name"].lower() == name.lower() for f in self.fields.values()):
            return 400, {"statusCode": 400, "message": f"Custom field with name {name} already exists"}
        fid = self._id("cf"); self.fields[fid] = {"id": fid, "name": name, "dataType": b.get("dataType") or "TEXT", "fieldKey": "contact." + re.sub(r"\W+", "_", name.lower())}
        return 201, {"customField": self.fields[fid]}
    # ---- contacts
    def _not_found(self, cid): return 400, {"statusCode": 400, "message": f"Contact with id {cid} not found"}
    def _match(self, c, text):
        t = (text or "").lower()
        return not t or t in " ".join(str(c.get(k) or "") for k in ("firstName", "lastName", "email", "phone")).lower()
    def get_contacts(self, q, b):   # deprecated v2 list, still answered
        rows = [c for c in self.contacts.values() if self._match(c, q.get("query"))][: int(q.get("limit") or 20)]
        return 200, {"contacts": rows, "meta": {"total": len(rows)}}
    def post_search(self, q, b):
        rows = [c for c in self.contacts.values() if self._match(c, b.get("query"))]
        for f in b.get("filters") or []:
            if f.get("field") == "email": rows = [c for c in rows if (c.get("email") or "").lower() == str(f.get("value") or "").lower()]
            if f.get("field") == "tags": rows = [c for c in rows if str(f.get("value") or "").lower() in c["tags"]]
        size = int(b.get("pageLimit") or 20); page = int(b.get("page") or 1)
        return 200, {"contacts": rows[(page - 1) * size: page * size], "total": len(rows)}
    def post_upsert(self, q, b):
        for c in self.contacts.values():
            if b.get("email") and (c.get("email") or "").lower() == str(b["email"]).lower():
                c.update({k: b[k] for k in ("firstName", "lastName", "phone", "source") if b.get(k)})
                c["tags"] = list(dict.fromkeys(c["tags"] + [str(t).lower() for t in b.get("tags") or []]))
                return 200, {"new": False, "contact": c}
        cid = self.add_contact(b.get("firstName") or "", b.get("lastName") or "", b.get("email"), b.get("tags") or (), added_days_ago=0, phone=b.get("phone"))
        if b.get("source"): self.contacts[cid]["source"] = b["source"]
        return 201, {"new": True, "contact": self.contacts[cid]}
    def post_contact(self, q, b):
        for c in self.contacts.values():
            if b.get("email") and (c.get("email") or "").lower() == str(b["email"]).lower():
                return 400, {"statusCode": 400, "message": "This location does not allow duplicated contacts.",
                             "meta": {"contactName": c["contactName"], "contactId": c["id"], "matchingField": "email"}}
        cid = self.add_contact(b.get("firstName") or "", b.get("lastName") or "", b.get("email"), b.get("tags") or (), added_days_ago=0)
        return 201, {"contact": self.contacts[cid]}
    def get_contact(self, q, b, cid):
        return (200, {"contact": self.contacts[cid]}) if cid in self.contacts else self._not_found(cid)
    def post_tags(self, q, b, cid):
        if cid not in self.contacts: return self._not_found(cid)
        c = self.contacts[cid]; c["tags"] = list(dict.fromkeys(c["tags"] + [str(t).lower() for t in b.get("tags") or []]))
        return 201, {"tags": c["tags"]}
    def get_notes(self, q, b, cid):
        return (200, {"notes": self.notes.get(cid, [])}) if cid in self.contacts else self._not_found(cid)
    def get_note(self, q, b, cid, nid):
        for note in self.notes.get(cid, []):
            if note.get("id") == nid:
                return 200, {"note": note}
        return 404, {"statusCode": 404}
    def post_notes(self, q, b, cid):
        if cid not in self.contacts: return self._not_found(cid)
        n = {"id": self._id("nt"), "body": b.get("body"), "contactId": cid}; self.notes.setdefault(cid, []).append(n)
        return 201, {"note": n}
    def post_workflow(self, q, b, cid, wid):
        if cid not in self.contacts: return self._not_found(cid)
        self.enrolments.append((cid, wid)); return 200, {"succeded": True}
    def get_contact_appts(self, q, b, cid):
        return 200, {"events": [a for a in self.appts.values() if a["contactId"] == cid]}
    # ---- opportunities
    def get_pipelines(self, q, b): return 200, {"pipelines": self.pipelines}
    def get_opps(self, q, b):
        rows = [o for o in self.opps.values() if (not q.get("pipeline_id") or o["pipelineId"] == q["pipeline_id"]) and (not q.get("status") or q["status"] == "all" or o["status"] == q["status"])]
        return 200, {"opportunities": [{**o, "contact": {"id": o["contactId"], **{k: (self.contacts.get(o["contactId"]) or {}).get(k) for k in ("email", "tags")},
                                                         "name": (self.contacts.get(o["contactId"]) or {}).get("contactName")}} for o in rows],
                     "meta": {"total": len(rows)}}
    def post_opp(self, q, b):
        oid = self._id("op")
        self.opps[oid] = {"id": oid, "locationId": self.loc, "pipelineId": b.get("pipelineId"), "pipelineStageId": b.get("pipelineStageId"), "name": b.get("name"),
                          "status": b.get("status") or "open", "monetaryValue": b.get("monetaryValue") or 0, "contactId": b.get("contactId")}   # like live: a null contact is accepted
        return 201, {"opportunity": self.opps[oid]}
    def put_opp(self, q, b, oid):
        if oid not in self.opps: return 404, {"statusCode": 404, "message": "Opportunity not found"}
        self.opps[oid].update({k: v for k, v in b.items() if k in ("pipelineStageId", "status", "monetaryValue", "name")})
        return 200, {"opportunity": self.opps[oid]}
    # ---- calendars
    def get_calendars(self, q, b): return 200, {"calendars": self.calendars}
    def free_slot_starts(self):
        base = dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=1); out = {}
        taken = {a["startTime"][:16] for a in self.appts.values()}
        for d in range(self.slot_days):
            day = base + dt.timedelta(days=d)
            out[str(day)] = [f"{day}T{t}:00+00:00" for t in self.slots_per_day if f"{day}T{t}" not in taken]
        return out
    def get_free_slots(self, q, b, cal):
        if cal not in {c["id"] for c in self.calendars}: return 400, {"statusCode": 400, "message": "Calendar not found"}
        return 200, {**{day: {"slots": s} for day, s in self.free_slot_starts().items()}, "traceId": "trace-TEST-0001"}
    def get_events(self, q, b):
        rows = [a for a in self.appts.values() if not q.get("calendarId") or a["calendarId"] == q["calendarId"]]
        try:
            lo, hi = int(q.get("startTime") or 0), int(q.get("endTime") or 0)
            if lo and hi: rows = [a for a in rows if lo <= dt.datetime.fromisoformat(a["startTime"]).timestamp() * 1000 <= hi]
        except ValueError: pass
        return 200, {"events": rows}
    def get_appointment(self, q, b, aid):   # P-3: read back BY the id the booking returned (live: GET /calendars/events/appointments/{eventId})
        return (200, {"appointment": self.appts[aid]}) if aid in self.appts else self._not_found(aid)
    def post_appointment(self, q, b):
        if b.get("calendarId") not in {c["id"] for c in self.calendars}: return 400, {"statusCode": 400, "message": "Calendar not found"}
        if b.get("contactId") not in self.contacts: return self._not_found(b.get("contactId"))
        if any(a["calendarId"] == b["calendarId"] and a["startTime"][:16] == str(b.get("startTime"))[:16] for a in self.appts.values()):
            return 400, {"statusCode": 400, "message": "The slot you have selected is no longer available."}
        aid = self._id("ap")
        self.appts[aid] = {"id": aid, "calendarId": b["calendarId"], "locationId": self.loc, "contactId": b["contactId"], "title": b.get("title"),
                           "appointmentStatus": b.get("appointmentStatus") or "confirmed", "startTime": b.get("startTime"), "endTime": b.get("endTime"),
                           "toNotify": b.get("toNotify", True), "dateAdded": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}   # HighLevel's default is true: confirmations + automations run
        return 201, self.appts[aid]
    # ---- workflows, conversations
    def get_workflows(self, q, b): return 200, {"workflows": self.workflows}
    def post_message(self, q, b):
        if b.get("contactId") not in self.contacts: return self._not_found(b.get("contactId"))
        mid = self._id("msg"); self.messages.append({**b, "messageId": mid})
        self.conversations.setdefault(b["contactId"], []).append({"direction": "outbound", "dateAdded": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
        return 201, {"messageId": mid, "conversationId": "cv" + b["contactId"]}
    def get_conv_search(self, q, b):
        cid = q.get("contactId"); rows = []
        for k, msgs in self.conversations.items():
            if cid and k != cid: continue
            last_out = max((m["dateAdded"] for m in msgs if m["direction"] == "outbound"), default=None)
            rows.append({"id": "cv" + k, "contactId": k, "lastMessageDate": max(m["dateAdded"] for m in msgs), "lastOutboundMessageDate": last_out,
                         "lastMessageDirection": msgs[-1]["direction"]})
        return 200, {"conversations": rows, "total": len(rows)}
    def get_conv_messages(self, q, b, conv):
        return 200, {"messages": {"messages": self.conversations.get(conv[2:], [])}}

    ROUTES = [
        (r"/locations/([^/]+)", get_location), (r"/locations/([^/]+)/customFields", get_fields), (r"/locations/([^/]+)/customFields", post_fields),
        (r"/contacts/?", get_contacts), (r"/contacts/?", post_contact), (r"/contacts/search", post_search), (r"/contacts/upsert", post_upsert),
        (r"/contacts/([^/]+)", get_contact), (r"/contacts/([^/]+)/tags", post_tags), (r"/contacts/([^/]+)/notes", get_notes), (r"/contacts/([^/]+)/notes", post_notes),
        (r"/contacts/([^/]+)/notes/([^/]+)", get_note),
        (r"/contacts/([^/]+)/workflow/([^/]+)", post_workflow), (r"/contacts/([^/]+)/appointments", get_contact_appts),
        (r"/opportunities/pipelines", get_pipelines), (r"/opportunities/search", get_opps), (r"/opportunities/?", post_opp), (r"/opportunities/([^/]+)", put_opp),
        (r"/calendars/?", get_calendars), (r"/calendars/([^/]+)/free-slots", get_free_slots), (r"/calendars/events", get_events),
        (r"/calendars/events/appointments", post_appointment), (r"/calendars/events/appointments/([^/]+)", get_appointment),
        (r"/workflows/?", get_workflows), (r"/conversations/messages", post_message), (r"/conversations/search", get_conv_search),
        (r"/conversations/([^/]+)/messages", get_conv_messages),
    ]
