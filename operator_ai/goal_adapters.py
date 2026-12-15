"""Where the closed-loop goal engine (goal_engine.py) looks at the member's actual system and accounts.

An adapter answers a small, read-mostly contract. The engine never talks to a provider any other way, so every observation it
plans from is labelled with the adapter that produced it, and a controlled fixture can never be mistaken for a real account.

  inspect()                -> {business, offer, calendar, crm, assets, audience, staffing, hosting, recording, as_of}
                              every section is what the adapter actually observed; an unknown value is None / "unknown", never a guess
  stamps()                 -> {"calendar": {account, generation}, "crm": {account, generation}}  (no secrets: ids and digests only)
  availability(now)        -> {"as_of", "account", "generation", "tz", "slots": [iso utc]}  account-bound free time, or None when
                              no calendar is connected (the engine then offers NO slots)
  crm_session()            -> {"logged_in": bool, "account": str|None}  (login_required is handled by the member, never by us)
  crm_field_exists(name)   -> bool  read-back used to settle an unknown write
  create_crm_field(name, kind, payload_hash) -> {"id"}  an EXTERNAL write: only after its own owner approval; may raise TimeoutError
                              (the effect is then 'unknown' and is never repeated by the engine)
  media_accessible(url)    -> bool  (the recording a replay page would play)

SystemAdapter reads THIS workspace's real state and is the default. Its reads and its one write go through the adapters that already
run live in this repo (live/gcal.py for Google Calendar freeBusy, adapters/ghl.py LiveGHL for the CRM, browser_service's SSRF guard for
media), each behind the existing connection re-check (exec_hub.conn_block), the owner live switches and, for the write, the owner-approved
payload-bound card. It never invents availability or fields: a missing credential or switch is reported as the plain reason and
slots=None (an honest unavailable dependency, reported as a blocked branch). See the class docstring.

ControlledAdapter is a CONTROLLED TEST ADAPTER (DEMO data only). It exists so the acceptance scenarios can exercise real engine
code against deterministic fixtures: tests register instances by name (register()); a route can only select an adapter that a test
or an operator registered in this process. Its label, `controlled=True` and the DEMO markers are copied onto every fact it yields."""
from __future__ import annotations
from . import plurals as _pl
import copy, hashlib, json, threading, time
import datetime as dt

CONTROLLED_LABEL = "CONTROLLED TEST ADAPTER (DEMO fixture, not a real account)"
_REG: dict = {}
_RL = threading.Lock()


def _fp(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:16]


class SystemAdapter:
    """THIS workspace's real state, read through the adapters that already run live in this repo (never a fixture, never a guess).

      calendar   operator_ai/live/gcal.py  GoogleCalendar.busy (freeBusy) + gcal.offer_slots (the member's own working hours minus the
                 account's real busy times: the same read chain.propose_booking uses). Only when the google_calendar connection exists,
                 is not revoked/expired (exec_hub.conn_block) and the owner switch live_calendar_enabled is ON (gcal.gates). Otherwise
                 availability() is None (the engine then offers NO slots) and calendar_status() carries the plain reason. The tenant's
                 LocalCalendar is never consulted here: its slots would be invented for a real workspace.
      crm        operator_ai/adapters/ghl.py LiveGHL (the LeadConnector API through live/ghl_http.py). Only when the ghl connection
                 exists, is not blocked and live_ghl_enabled is ON (ghl.gates). crm_session() reports the real connection stamp and
                 logged_in=False when nothing is connected. Field reads (crm_field_exists, inspect().crm.fields/stages) come from the
                 location's custom fields and pipelines; when they cannot be read they are False / None, never a DEMO list (MockGHL is
                 never used for a real workspace's facts).
      writes     create_crm_field() is the one external write. It runs ONLY against an owner-approved, payload-bound
                 'goal-external-change' card (the card goal_engine._item_approval raised for this exact payload hash), re-checks the
                 connection stamp the card was approved on through exec_hub.conn_block (an account swap or reconnect in between is
                 refused, never re-bound) and then creates the custom field through the live GHL adapter. When there is no live write
                 path (switch OFF / no credentials) it does not write: it records a 'ghl-change' proposal in the approval queue and returns
                 its reference ({"id": None, "proposal": <queue id>, "state": "proposed"}); that card is a record for the owner, approving
                 it runs nothing (ghl.apply has no create_custom_field action).
      media      media_accessible(url): browser_service.guard_url (the SSRF guard: public http(s) only) and, only when the owner switch
                 live_web_read_enabled is ON, the guarded fetch browser_service._get. Off, or unreachable, it answers False (no replay
                 is promised on an unverified link); media_status() says which.

    What remains external: the credentials and owner switches themselves (a Google OAuth grant, a GHL Private Integration token,
    live_calendar_enabled / live_ghl_enabled / live_web_read_enabled). Their absence is reported, never worked around."""
    name = "system"
    controlled = False
    label = "this workspace's own settings and connections"
    CAL_CONN, CRM_CONN = "google_calendar", "ghl"
    SLOT_LIMIT, SLOT_DAYS = 24, 10
    APPROVAL_KIND = "goal-external-change"          # the card kind goal_engine._item_approval raises for a CRM change
    _KIND = {"text": "TEXT", "number": "NUMERICAL", "date": "DATE", "phone": "PHONE", "email": "TEXT", "bool": "CHECKBOX"}

    # ---- connection facts (no secrets: has/blocked/generation/account digest only)
    def _has(self, cid) -> bool:
        from . import connections
        try: return bool(connections.has(cid))
        except Exception: return False

    def _blocked(self, cid):
        """The existing execution-time connection re-check (revoked / refresh failed / expired grant), else None."""
        try:
            from . import exec_hub
            return exec_hub.conn_block(cid, None, "live")
        except Exception as e:
            return f"the {cid} connection could not be read ({type(e).__name__})"

    def calendar_status(self) -> dict:
        """{"state": "available"|"unavailable", "why": str, "connected": bool}: whether a real availability read can run now."""
        if not self._has(self.CAL_CONN): return {"state": "unavailable", "why": "no calendar connected", "connected": False}
        why = self._blocked(self.CAL_CONN)
        if why: return {"state": "unavailable", "why": why, "connected": True}
        try:
            from .live import gcal
            g = gcal.gates()
        except Exception as e:
            return {"state": "unavailable", "why": f"the calendar adapter is unavailable ({type(e).__name__})", "connected": True}
        if not g["ok"]: return {"state": "unavailable", "why": "; ".join(g["reasons"]), "connected": True}
        return {"state": "available", "why": "Google Calendar freeBusy on the connected account", "connected": True}

    def crm_status(self) -> dict:
        """{"state": "available"|"connected_no_live"|"unavailable", "why", "connected"}: 'available' means the live GHL adapter may read/write."""
        if not self._has(self.CRM_CONN): return {"state": "unavailable", "why": "no CRM connected", "connected": False}
        why = self._blocked(self.CRM_CONN)
        if why: return {"state": "unavailable", "why": why, "connected": True}
        try:
            from .adapters import ghl
            g = ghl.gates()
        except Exception as e:
            return {"state": "unavailable", "why": f"the CRM adapter is unavailable ({type(e).__name__})", "connected": True}
        if not g["ok"]: return {"state": "connected_no_live", "why": "; ".join(g["reasons"]), "connected": True}
        return {"state": "available", "why": "GoHighLevel live adapter on the connected location", "connected": True}

    def _live_crm(self):
        """The live GHL adapter, or None. MockGHL is never returned: its DEMO data is not a fact about this workspace."""
        if self.crm_status()["state"] != "available": return None
        from .adapters import ghl
        a = ghl.adapter()
        return a if getattr(a, "mode", None) == "live" else None

    def _crm_fields(self, a):
        """Custom field names on the connected GHL location (name and fieldKey), read through the live adapter; None when unreadable."""
        try:
            j = a._req("GET", f"/locations/{a.loc}/customFields") or {}
        except Exception:
            return None
        out = []
        for f in j.get("customFields") or []:
            for k in ("name", "fieldKey"):
                v = f.get(k)
                if v: out.append(str(v).split(".")[-1] if k == "fieldKey" else str(v))
        from .adapters import ghl as _g   # S6: the standard contact fields exist on every location; a form field maps onto them
        return sorted(set(out) | set(_g.standard_aliases()))

    def _crm_stages(self, a):
        try: return sorted({s["name"] for p in a.pipelines() for s in p.get("stages", []) if s.get("name")})
        except Exception: return None

    # ---- the read contract
    def inspect(self) -> dict:
        from . import settings
        biz = settings.get("business", {}) or {}
        st = self.stamps(); cs = self.calendar_status(); rs = self.crm_status(); sess = self.crm_session()
        fields = stages = None
        a = self._live_crm()
        if a is not None: fields, stages = self._crm_fields(a), self._crm_stages(a)
        return {"as_of": time.time(), "source": self.name, "controlled": False,
                "business": {"name": biz.get("name"), "kind": biz.get("kind"), "stage": biz.get("stage"),
                             "niche": biz.get("niche") or biz.get("icp")},
                "offer": {"name": biz.get("offer"), "price": biz.get("price"), "currency": biz.get("currency")},
                "calendar": {"connected": cs["connected"], **st["calendar"], "tz": settings.get("calendar_timezone") or biz.get("timezone") or "Europe/London",
                             "availability": cs["state"], "availability_note": cs["why"]},
                "crm": {"connected": rs["connected"], **st["crm"], "fields": fields, "stages": stages,
                        "login_required": not sess["logged_in"] if rs["connected"] else False, "live": rs["state"], "live_note": rs["why"]},
                "assets": {}, "audience": {"warm_list": None, "cold_reach": None, "ad_budget": None},
                "staffing": {}, "hosting": {"live_supported": False, "in_app_room": True}, "recording": {"url": None}}

    def stamps(self) -> dict:
        try:
            from . import exec_hub
            c, g = exec_hub.conn_stamp(self.CAL_CONN), exec_hub.conn_stamp(self.CRM_CONN)
            return {"calendar": {"account": c.get("account"), "generation": c.get("gen")}, "crm": {"account": g.get("account"), "generation": g.get("gen")}}
        except Exception:
            return {"calendar": {"account": None, "generation": None}, "crm": {"account": None, "generation": None}}

    def availability(self, now=None):
        """Account-bound free times from the connected Google Calendar (freeBusy through live/net), or None with the reason in
        calendar_status(). Slots are the member's own working hours (settings calendar_hours / calendar_timezone) minus the
        account's real busy times: the same read the booking chain uses. Nothing is returned from a local or mock calendar."""
        if self.calendar_status()["state"] != "available": return None
        from . import settings
        from .live import gcal
        before = self.stamps()["calendar"]
        try:
            cal = gcal.for_tenant()
            if getattr(cal, "mode", None) != "google": return None            # the gates re-checked by the adapter itself: no live calendar, no slots
            t = dt.datetime.fromtimestamp(float(now or time.time()), dt.timezone.utc)
            raw = gcal.offer_slots(cal, n=self.SLOT_LIMIT, days=self.SLOT_DAYS, now=t)
        except Exception:
            return None                                                        # the provider did not answer: no slots, never a guess
        if self.stamps()["calendar"] != before: return None                   # reconnected during the read: never bind slots to the old account
        return {"as_of": float(now or time.time()), "account": before["account"], "generation": before["generation"],
                "tz": settings.get("calendar_timezone", "Europe/London") or "Europe/London", "slots": [s["start"] for s in raw],
                "source": f"{self.CAL_CONN}:freeBusy"}

    def crm_session(self):
        """The real connection: logged_in only when the ghl grant exists and is not revoked/expired; account is the connection's digest."""
        rs = self.crm_status()
        return {"logged_in": rs["connected"] and rs["state"] != "unavailable", "account": self.stamps()["crm"]["account"], "live": rs["state"]}

    def crm_field_exists(self, name):
        a = self._live_crm()
        if a is None: return False
        from .adapters import ghl as _g
        if _g.standard_field(name): return True   # S6: a standard field is there already; it is never created as a custom field
        return str(name) in (self._crm_fields(a) or [])

    # ---- the one external write
    def _approved_card(self, payload_hash):
        """The owner-approved approval card for exactly this payload hash in THIS tenant's queue, else None."""
        from . import db
        rows = db.q("SELECT * FROM queue WHERE kind=? AND status='approved' ORDER BY id DESC LIMIT 50", (self.APPROVAL_KIND,))
        for r in rows:
            try: meta = json.loads(r.get("meta") or "{}")
            except Exception: meta = {}
            if meta.get("payload_hash") != payload_hash: continue
            who = r.get("decided_by")
            role = db.q("SELECT role FROM users WHERE username=?", (who,), one=True) if who else None
            if not role or role.get("role") != "owner": continue
            return {"row": r, "meta": meta}
        return None

    def create_crm_field(self, name, kind, payload_hash):
        """EXTERNAL write. Runs only against the owner-approved card for `payload_hash`, on the CRM account that card was approved on.
        Live path: GoHighLevel custom field on the connected location through the live adapter. No live path (switch OFF / no token):
        nothing is written; a 'ghl-change' proposal is queued and {"id": None, "proposal": qid, "state": "proposed"} is returned."""
        from . import db, exec_hub
        card = self._approved_card(payload_hash)
        if card is None:
            raise PermissionError("no owner-approved card for this exact CRM change: nothing is written")
        approved = (card["meta"].get("stamp") or {}).get("crm") or {}
        why = exec_hub.conn_block(self.CRM_CONN, {"gen": approved.get("generation"), "account": approved.get("account")}, "live")
        if why is None and self.stamps()["crm"] != {"account": approved.get("account"), "generation": approved.get("generation")}:
            why = "the CRM account changed after it was approved (the connection now points at a different grant)"
        if why: raise PermissionError(f"Not run: {why}, so nothing was changed.")
        qid = card["row"]["id"]
        a = self._live_crm()
        if a is not None:
            from .adapters import ghl as _g
            from .live import net as _net
            if _g.standard_field(name):   # S6: never POST a custom field with a standard field's name
                db.audit(card["row"].get("decided_by") or "owner", "crm_field_standard", f"queue:{qid}", f"{name} is the standard field {_g.standard_field(name)}; nothing created")
                return {"id": None, "mode": "live", "approval": qid, "state": "standard", "standard": _g.standard_field(name)}
            dtype = _g.field_type(name, kind)
            body = {"name": str(name), "dataType": dtype, **({"options": ["Yes"]} if dtype == "CHECKBOX" else {})}
            from . import provider_errors as _PE
            try: j = a._req("POST", f"/locations/{a.loc}/customFields", json=body) or {}
            except _PE.ProviderError as e:   # a definite no (4xx): it did not happen; say it in GoHighLevel's words
                raise _g.CrmRefused(e.provider_message or e.plain, e.status) from None
            except _net.LiveError as e:
                if e.status and 400 <= int(e.status) < 500 and int(e.status) != 429:
                    raise _g.CrmRefused(_g.provider_message(e), e.status) from None
                raise
            fid = (j.get("customField") or {}).get("id") or j.get("id")
            db.audit(card["row"].get("decided_by") or "owner", "crm_field_created", f"queue:{qid}", f"{name} (live ghl)")
            return {"id": fid, "mode": "live", "approval": qid}
        rs = self.crm_status()
        body = (f"CRM custom field '{name}' ({kind}) was approved (card {qid}) but there is no live CRM write path here: {rs['why']}.\n"
                f"Nothing was written. Create the field in GoHighLevel, or turn the live switch on and ask again. Approving this card runs nothing.")
        pid = db.enqueue(None, "goal_engine", "ghl-change", "GoHighLevel (no live path)", str(self.stamps()["crm"]["account"] or "-"),
                         f"GHL create custom field {name} (not run)", body,
                         {"ghl_action": {"action": "create_custom_field", "args": {"name": str(name), "kind": str(kind)}}, "mode": "proposal",
                          "approval_card": qid, "payload_hash": payload_hash, "prospect_facing": False, "opener": False}, demo=False)
        db.audit("goal_engine", "crm_field_proposed", f"queue:{pid}", f"{name}: {rs['why'][:120]}")
        return {"id": None, "proposal": pid, "state": "proposed", "why": rs["why"], "approval": qid}

    def update_contact(self, email, fields, payload_hash):
        """EXTERNAL write: qualified answers on one contact, only under the owner-approved card for exactly this payload, on the account it was approved on."""
        from . import db, exec_hub
        rows = db.q("SELECT * FROM queue WHERE kind='goal-crm-contact' AND status='approved' ORDER BY id DESC LIMIT 50")
        card = next((r for r in rows if json.loads(r.get("meta") or "{}").get("payload_hash") == payload_hash), None)
        if card is None: raise PermissionError("no owner-approved card for this exact contact change: nothing is written")
        approved = (json.loads(card.get("meta") or "{}").get("stamp") or {}).get("crm") or {}
        why = exec_hub.conn_block(self.CRM_CONN, {"gen": approved.get("generation"), "account": approved.get("account")}, "live")
        if why: raise PermissionError(f"Not run: {why}, so nothing was changed.")
        a = self._live_crm()
        if a is None:
            return {"id": None, "state": "proposed", "proposal": None, "why": self.crm_status()["why"]}
        j = a._req("POST", "/contacts/upsert", json={"locationId": a.loc, "email": str(email), "customFields": [{"key": k, "field_value": v} for k, v in fields.items()]}) or {}
        db.audit(card.get("decided_by") or "owner", "crm_contact_updated", f"queue:{card['id']}", f"{_pl.n(len(fields), 'field')} (live ghl)")
        return {"id": (j.get("contact") or {}).get("id"), "mode": "live", "approval": card["id"]}

    def crm_contact_fields(self, email):
        """Read back a contact's custom fields, or None when they can't be read."""
        a = self._live_crm()
        if a is None: return None
        try: j = a._req("GET", "/contacts/", params={"locationId": a.loc, "query": str(email), "limit": 1}) or {}
        except Exception: return None
        c = (j.get("contacts") or [None])[0]
        if not c: return None
        return {f.get("key") or f.get("id"): f.get("value") for f in c.get("customFields") or []}

    # ---- media
    def media_status(self, url) -> dict:
        """{"state": "accessible"|"refused"|"unknown"|"unreachable", "why"} for the recording a replay page would play."""
        if not url: return {"state": "refused", "why": "no recording link"}
        try:
            from . import browser_service as BS, settings
            BS.guard_url(url, resolve=False)                                   # SSRF guard: public http(s) only, no DNS here
        except Exception as e:
            return {"state": "refused", "why": str(e)[:160]}
        if settings.get("live_web_read_enabled", False) is not True:
            return {"state": "unknown", "why": "live web reads are OFF for this workspace (owner switch live_web_read_enabled); the link was not checked"}
        try:
            r = BS._get(url, check_robots=False, max_bytes=2048, timeout=8)
        except Exception as e:
            return {"state": "unreachable", "why": str(e)[:160]}
        ok = 200 <= int(r.get("status") or 0) < 300
        return {"state": "accessible" if ok else "unreachable", "why": f"HTTP {r.get('status')} from {r.get('final_url')}"}

    def media_accessible(self, url):
        """True only for a link the guarded fetch actually opened (2xx). An unchecked link is not promised as a replay."""
        return self.media_status(url)["state"] == "accessible"


class ControlledAdapter:
    """CONTROLLED TEST ADAPTER over a DEMO fixture dict. Mutate .fx (or call the helpers) to simulate a reconnect, a disconnected
    calendar, a CRM sign-in, a timed-out write or stale availability. Every write is recorded in .writes (for duplicate checks)."""
    controlled = True
    label = CONTROLLED_LABEL

    def __init__(self, name, fixture: dict):
        self.name = name
        self.fx = copy.deepcopy(fixture)
        self.writes: list = []
        self.fail_next_write = None   # "timeout" -> TimeoutError AFTER the field is created (effect happened, answer lost)
                                      # "timeout_before" -> TimeoutError before anything changed

    # ---- reads
    def inspect(self) -> dict:
        f = copy.deepcopy(self.fx)
        cal = f.get("calendar") or {}; crm = f.get("crm") or {}
        sess = self.crm_session()
        out = {"as_of": f.get("as_of") or time.time(), "source": self.name, "controlled": True, "label": CONTROLLED_LABEL,
               "business": f.get("business") or {}, "offer": f.get("offer") or {}, "assets": f.get("assets") or {},
               "audience": f.get("audience") or {}, "staffing": f.get("staffing") or {},
               "hosting": f.get("hosting") or {"live_supported": False, "in_app_room": True}, "recording": f.get("recording") or {"url": None},
               "calendar": {"connected": bool(cal.get("connected")), "account": cal.get("account") if cal.get("connected") else None,
                            "generation": cal.get("generation") if cal.get("connected") else None, "tz": cal.get("tz") or "Europe/London"},
               "crm": {"connected": bool(crm.get("connected")), "account": crm.get("account"), "generation": crm.get("generation"),
                       "login_required": not sess["logged_in"],
                       "fields": list(crm.get("fields") or []) if sess["logged_in"] else None,
                       "stages": list(crm.get("stages") or []) if sess["logged_in"] else None}}
        return out

    def stamps(self) -> dict:
        cal = self.fx.get("calendar") or {}; crm = self.fx.get("crm") or {}
        return {"calendar": {"account": cal.get("account") if cal.get("connected") else None, "generation": cal.get("generation") if cal.get("connected") else None},
                "crm": {"account": crm.get("account"), "generation": crm.get("generation")}}

    def availability(self, now=None):
        cal = self.fx.get("calendar") or {}
        if not cal.get("connected"): return None
        now = now or time.time()
        busy = set(cal.get("busy") or [])
        slots = [s for s in (cal.get("availability") or []) if s not in busy and dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() > now]
        return {"as_of": cal.get("availability_as_of") or now, "account": cal.get("account"), "generation": cal.get("generation"),
                "tz": cal.get("tz") or "Europe/London", "slots": slots}

    def crm_session(self):
        crm = self.fx.get("crm") or {}
        return {"logged_in": not crm.get("login_required"), "account": crm.get("session_account") or crm.get("account")}

    def crm_field_exists(self, name):
        return name in ((self.fx.get("crm") or {}).get("fields") or [])

    def media_accessible(self, url):
        return bool(url) and url in ((self.fx.get("recording") or {}).get("accessible_urls") or [])

    # ---- the one external write this adapter supports (only ever called after an owner-approved, payload-bound card)
    def create_crm_field(self, name, kind, payload_hash):
        mode, self.fail_next_write = self.fail_next_write, None
        if mode == "timeout_before": raise TimeoutError("CRM did not answer (controlled timeout before the write)")
        crm = self.fx.setdefault("crm", {})
        crm.setdefault("fields", [])
        if name not in crm["fields"]: crm["fields"].append(name)
        self.writes.append({"op": "create_crm_field", "name": name, "kind": kind, "payload_hash": payload_hash, "at": time.time()})
        if mode == "timeout": raise TimeoutError("CRM did not answer after the request was sent (controlled timeout after the write)")
        return {"id": f"fld_{name}_DEMO"}

    def update_contact(self, email, fields, payload_hash):
        mode, self.fail_next_write = self.fail_next_write, None
        if mode == "timeout_before": raise TimeoutError("CRM did not answer (controlled timeout before the write)")
        self.fx.setdefault("crm", {}).setdefault("contacts", {}).setdefault(email, {}).update(fields)
        self.writes.append({"op": "update_contact", "email": email, "fields": dict(fields), "payload_hash": payload_hash, "at": time.time()})
        if mode == "timeout": raise TimeoutError("CRM did not answer after the request was sent (controlled timeout after the write)")
        return {"id": f"ct_{email}_DEMO"}

    def crm_contact_fields(self, email):
        return dict(((self.fx.get("crm") or {}).get("contacts") or {}).get(email) or {}) or None

    # ---- helpers for scenarios
    def reconnect_calendar(self, new_generation, new_account=None):
        cal = self.fx.setdefault("calendar", {})
        cal["generation"] = new_generation
        if new_account: cal["account"] = new_account


def register(name: str, adapter) -> None:
    if not getattr(adapter, "controlled", False) and name != "system": raise ValueError("only controlled adapters can be registered by name")
    with _RL: _REG[name] = adapter

def unregister(name: str) -> None:
    with _RL: _REG.pop(name, None)

def get(name: str | None):
    name = name or "system"
    if name == "system": return SystemAdapter()
    with _RL: a = _REG.get(name)
    if a is None: raise KeyError(f"no adapter named {name!r} is registered")
    return a

def describe(a) -> dict:
    return {"name": a.name, "controlled": bool(a.controlled), "label": a.label}
