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

SystemAdapter reads THIS workspace's real state (settings, connections, booking holds) and is the default. It does not invent
availability: no provider availability read is wired into the goal engine, so a connected calendar still yields slots=None with a
plain reason (an honest unavailable dependency, reported as a blocked branch). It has no write capability at all.

ControlledAdapter is a CONTROLLED TEST ADAPTER (DEMO data only). It exists so the acceptance scenarios can exercise real engine
code against deterministic fixtures: tests register instances by name (register()); a route can only select an adapter that a test
or an operator registered in this process. Its label, `controlled=True` and the DEMO markers are copied onto every fact it yields."""
from __future__ import annotations
import copy, hashlib, json, threading, time
import datetime as dt

CONTROLLED_LABEL = "CONTROLLED TEST ADAPTER (DEMO fixture, not a real account)"
_REG: dict = {}
_RL = threading.Lock()


def _fp(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:16]


class SystemAdapter:
    name = "system"
    controlled = False
    label = "this workspace's own settings and connections"

    def inspect(self) -> dict:
        from . import settings, connections
        biz = settings.get("business", {}) or {}
        cal_on = False; crm_on = False
        try: cal_on = bool(connections.has("google_calendar"))
        except Exception: pass
        try: crm_on = bool(connections.has("ghl"))
        except Exception: pass
        st = self.stamps()
        return {"as_of": time.time(), "source": self.name, "controlled": False,
                "business": {"name": biz.get("name"), "kind": biz.get("kind"), "stage": biz.get("stage")},
                "offer": {"name": biz.get("offer"), "price": biz.get("price"), "currency": biz.get("currency")},
                "calendar": {"connected": cal_on, **st["calendar"], "tz": biz.get("timezone") or "Europe/London",
                             "availability_note": "no provider availability read is wired into the goal engine" if cal_on else "no calendar connected"},
                "crm": {"connected": crm_on, **st["crm"], "fields": None, "stages": None, "login_required": False},
                "assets": {}, "audience": {"warm_list": None, "cold_reach": None, "ad_budget": None},
                "staffing": {}, "hosting": {"live_supported": False, "in_app_room": True}, "recording": {"url": None}}

    def stamps(self) -> dict:
        try:
            from . import exec_hub
            c, g = exec_hub.conn_stamp("google_calendar"), exec_hub.conn_stamp("ghl")
            return {"calendar": {"account": c.get("account"), "generation": c.get("gen")}, "crm": {"account": g.get("account"), "generation": g.get("gen")}}
        except Exception:
            return {"calendar": {"account": None, "generation": None}, "crm": {"account": None, "generation": None}}

    def availability(self, now=None):
        return None   # never invented: see module docstring

    def crm_session(self): return {"logged_in": True, "account": self.stamps()["crm"]["account"]}
    def crm_field_exists(self, name): return False
    def create_crm_field(self, name, kind, payload_hash):
        raise PermissionError("No CRM write capability is wired into the goal engine for this workspace.")
    def media_accessible(self, url): return False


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
