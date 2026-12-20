"""Auto-dial call bridge (Junior, 7 Dec): the AI setter dials through the member's OWN connected CRM telephony, behind a provider interface.

Provider adapters (PROVIDERS, in order):
  highlevel - HighLevel / LeadConnector phone: the member's number on their own sub-account. HighLevel's public API has no "place a call"
              endpoint; outbound AI calls run from a workflow with the "Voice AI Outbound Call" action (the member's Voice AI agent on the
              member's number). So place() enrols the contact in the workflow the member picked (POST /contacts/{id}/workflow/{workflowId}).
              The live two-way audio runs inside HighLevel between that agent and the phone line. Before every enrolment the bridge
              checks the agent's first line says it is an AI (no disclosure, no call), and the contact's own CRM do-not-disturb.
  hubspot   - HubSpot's API can log calls but cannot place one (calling runs in its browser widget), so it is listed as "can't dial".
Outcomes and bookings go back to the member's CRM (a note and tags on the contact) after each call.

INERT until everything is ready (readiness()). place() returns "not_connected" WITHOUT any network call while anything is missing:
the platform calling switch (box-only, owner database: Junior), Auto-dial off, kill switch on, no CRM connected / live, no voice number on
the CRM, no calling workflow or AI-disclosing agent picked, consent capture off, or (only if the setter also texts) A2P not approved.
Voice-only calls don't need A2P. The sample workspace never dials. Nothing here buys numbers or touches env vars."""
from __future__ import annotations

import json
import re
import time
from typing import Optional, Protocol

from . import db, settings

PROVIDERS = ("highlevel", "hubspot")
PLATFORM_KEY = "autodial_calls_enabled"     # box-only, owner database (scripts/tenant_admin.py autodial-calls on|off --juniors-yes)
WORKFLOW_KEY = "autodial_ghl_workflow_id"
AGENT_KEY = "autodial_ghl_agent_id"
CAPTURE_KEY = "autodial_consent_capture"
SMS_KEY = "autodial_uses_sms"
NUMBER_CACHE = "autodial_crm_number_check"
AGENT_CACHE = "autodial_crm_agent_check"
AI_WORDS = ("an ai", "a.i.", "ai assistant", "virtual assistant", "automated assistant", "artificial intelligence", "ai agent")
NUMBER_TTL = 6 * 3600
VOICE_AI_VERSION = "2021-04-15"   # the Version header HighLevel documents for /voice-ai/* (contacts and phone-system use 2021-07-28)

OUTCOME_MAP = {"booked": "booked", "appointment_booked": "booked", "completed": "connected", "answered": "connected", "no_answer": "no_answer",
               "no-answer": "no_answer", "busy": "busy", "voicemail": "voicemail", "failed": "failed", "canceled": "failed"}


class Provider(Protocol):
    name: str
    label: str
    can_dial: bool
    def voice_numbers(self) -> list: ...
    def find_or_create_contact(self, phone: str, name: str, consent: str) -> dict: ...
    def contact_dnd(self, contact: dict) -> bool: ...
    def agent_discloses(self, agent_id: str) -> bool: ...
    def place_call(self, contact_id: str, workflow_id: str) -> str: ...
    def call_result(self, contact_id: str, since: float) -> Optional[dict]: ...
    def write_back(self, contact_id: str, outcome: str, note: str) -> None: ...


class HighLevelProvider:
    name, label, can_dial = "highlevel", "HighLevel", True

    def __init__(self, adapter):
        self.a = adapter

    def voice_numbers(self):
        j = self.a._req("GET", f"/phone-system/numbers/location/{self.a.loc}", params={"pageSize": 100})
        nums = (j.get("data") or {}).get("numbers") if isinstance(j.get("data"), dict) else j.get("numbers")
        return [n.get("phoneNumber") or n.get("number") for n in (nums or []) if (n.get("capabilities") or {}).get("voice", True)]

    def find_or_create_contact(self, phone, name, consent):
        for c in self.a.contacts(query=phone, limit=5) or []:
            from .auto_dial import norm_phone
            if norm_phone(c.get("phone")) == phone: return c
        first, _, last = (name or "").partition(" ")
        c = self.a.create_contact(first or "Lead", last, "", phone, ["ai-setter opted-in"], "AI setter (opted in: " + consent + ")")
        return c.get("contact") if isinstance(c, dict) and "contact" in c else c

    def contact_dnd(self, contact):
        if str(contact.get("dnd", False)).lower() not in ("false", "0"): return True
        for channel, rule in (contact.get("dndSettings") or {}).items():
            if channel.lower() in ("call", "phone", "all") and str(rule.get("status") or "").lower() not in ("inactive", "disabled", "off"):
                return True
        return False

    def agent_discloses(self, agent_id):
        # documented: locationId is required; the agent comes back at the top level; welcomeMessage is the line spoken first
        j = self.a._req("GET", f"/voice-ai/agents/{agent_id}", params={"locationId": self.a.loc}, version=VOICE_AI_VERSION)
        ag = j.get("agent") if isinstance(j.get("agent"), dict) else j
        first = str(ag.get("welcomeMessage") or "").lower()
        if re.search(r"\b(?:not|never|isn['’]t|aren['’]t)\s+(?:an?\s+)?(?:a\.?i\.?|automated|virtual|artificial)\b", first):
            return False
        return any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", first) for w in AI_WORDS)

    def place_call(self, contact_id, workflow_id):
        j = self.a._req("POST", f"/contacts/{contact_id}/workflow/{workflow_id}", json={})
        if not (j.get("succeeded") is True or j.get("succeded") is True): raise RuntimeError("HighLevel didn't accept the workflow enrolment")
        return f"{contact_id}:{workflow_id}"

    def call_result(self, contact_id, since):
        j = self.a._req("GET", "/voice-ai/dashboard/call-logs", version=VOICE_AI_VERSION,
                        params={"locationId": self.a.loc, "contactId": contact_id, "pageSize": 10, "sortBy": "createdAt", "sort": "descend"})
        logs = j.get("callLogs") or j.get("data") or []
        for lg in logs if isinstance(logs, list) else []:
            from .adapters.ghl import _ts
            try: at = _ts(lg.get("createdAt") or lg.get("startedAt") or 0)
            except Exception: at = 0
            if (not lg.get("id") or str(lg.get("contactId") or "") != str(contact_id)
                    or str(lg.get("locationId", self.a.loc)) != str(self.a.loc)
                    or str(lg.get("direction") or "outbound").lower() != "outbound"
                    or at < since): continue
            acts = " ".join(str(x) for x in (lg.get("actionsTriggered") or lg.get("executedCallActions") or [])).lower()
            # a Voice AI call log has no status field: a log means the call was answered; a booking shows as an APPOINTMENT_BOOKING action.
            # A call nobody answered leaves no log, and auto_dial marks it failed (retryable) after a day.
            status = str(lg.get("status") or lg.get("callStatus") or "").lower()
            if status and status not in OUTCOME_MAP:
                continue
            st = OUTCOME_MAP.get(status, "connected")
            if st == "connected" and re.search(r"\bappointment_booking\b", acts) and not re.search(r"failed|cancel|error|unsuccessful|['\"]?success['\"]?\s*:\s*false", acts):
                st = "booked"
            return {"outcome": st, "summary": str(lg.get("summary") or "")[:1500], "transcript": str(lg.get("transcript") or "")[:4000], "id": lg.get("id")}
        return None

    def write_back(self, contact_id, outcome, note):
        self.a.add_note(contact_id, note)
        self.a._req("POST", f"/contacts/{contact_id}/tags", json={"tags": [f"ai-setter {outcome.replace('_', ' ')}"]})


class HubSpotNoDial:
    """HubSpot: calls can be logged through its API but not placed, so Auto-dial can't use it to dial."""
    name, label, can_dial = "hubspot", "HubSpot", False


# ---------------------------------------------------------------- which CRM, and is it ready (honest; reads only)
def _ghl_adapter():
    from .adapters import ghl
    from . import connections, tenancy, test_accounts as TA
    if not ghl.gates()["ok"]: return None
    from . import exec_hub
    exec_hub.load_areas()
    if exec_hub.mode("ghl_full") != "live" or not exec_hub._test_passed("ghl_full"):
        return None
    c = connections.get("ghl")
    if TA.ghl_location_reason(c.get("location_id")): return None
    if c.get("location_id") in TA.GHL_NEVER: return None   # never a protected production location (c50h278b...)
    try: return ghl.LiveGHL(c, tenant=(tenancy.current() or {"id": "owner"})["id"])
    except Exception: return None


def provider() -> Optional[Provider]:
    a = _ghl_adapter()
    return HighLevelProvider(a) if a else None


def _hubspot_connected():
    try:
        from . import connections
        return connections.has("hubspot")
    except Exception: return False


def _platform_on():
    with db.use(db.DB): return settings.get(PLATFORM_KEY, False) is True


def _number_ok(p, refresh=False):
    """Is there a voice-capable number on the member's CRM? Cached for 6 h (one read of their phone-number list)."""
    c = settings.get(NUMBER_CACHE, None)
    if not refresh and isinstance(c, dict) and time.time() - float(c.get("at") or 0) < NUMBER_TTL: return bool(c.get("ok")), c.get("number")
    try: nums = [n for n in p.voice_numbers() if n]
    except Exception: nums = []
    settings.put(NUMBER_CACHE, {"ok": bool(nums), "number": (nums[0][-4:] if nums else None), "at": time.time()}, "autodial")
    return bool(nums), (nums[0][-4:] if nums else None)


def readiness(refresh=False, p=None):
    """The Auto-dial checklist: CRM connected, a phone number on it, consent capture on, Auto-dial on (+ A2P only if the setter texts)."""
    from . import auto_dial as AD
    p = p if p is not None else provider()
    items = []
    crm_detail = "Your CRM is connected" if p else ("This CRM can log calls but cannot place them. Connect a CRM with voice calling"
                                                   if _hubspot_connected() else "Connect your CRM sub-account in Connections")
    wf, ag = settings.get(WORKFLOW_KEY, "") or "", settings.get(AGENT_KEY, "") or ""
    crm_ok = bool(p and wf and ag)
    if p and not (wf and ag): crm_detail = "Choose the workflow with the Voice AI Outbound Call action and its agent below"
    items.append({"key": "crm", "label": "CRM connected", "ok": crm_ok, "detail": crm_detail})
    num_ok, last4 = (_number_ok(p, refresh) if p else (False, None))
    items.append({"key": "number", "label": "A phone number on it", "ok": num_ok,
                  "detail": (f"Calls go out from your number ending {last4}" if num_ok else "Add a voice number to your CRM sub-account (we never buy one)")})
    items.append({"key": "consent", "label": "Consent capture on", "ok": settings.get(CAPTURE_KEY, False) is True,
                  "detail": "Collect an optional call opt-in on your forms and booking pages. US and Canadian numbers require written consent"})
    st = AD.standing()
    items.append({"key": "autodial", "label": "Auto-dial on", "ok": st["on"], "detail": "Each call waits in Approvals" if st["on"] else "Enable call requests below after reviewing the consent rules"})
    if settings.get(SMS_KEY, False) is True:
        a2p = settings.get("sms_a2p_registration") or {}
        items.append({"key": "a2p", "label": "A2P registration (the setter also texts)", "ok": isinstance(a2p, dict) and str(a2p.get("status") or "").lower() == "approved",
                      "detail": "Usually already done in your CRM. Only needed because texting is on; voice-only calls don't need it"})
    blockers = []
    if db.is_demo_db(): blockers.append("the sample workspace never dials")
    if not _platform_on(): blockers.append("live calling isn't switched on for this platform yet")
    if AD.kill_switch(): blockers.append("the owner kill switch is on")
    if p and ag and crm_ok:
        c = settings.get(AGENT_CACHE, None)
        if refresh or not (isinstance(c, dict) and c.get("agent") == ag and time.time() - float(c.get("at") or 0) < NUMBER_TTL):
            try: ok = bool(p.agent_discloses(ag))
            except Exception: ok = None
            c = {"agent": ag, "ok": ok, "at": time.time()}; settings.put(AGENT_CACHE, c, "autodial")
        if c.get("ok") is None: blockers.append("your CRM voice agent can't be checked")
        elif not c["ok"]: blockers.append("your CRM voice agent's first line must say it's an AI")
    ready = all(i["ok"] for i in items) and not blockers
    return {"ready": ready, "items": items, "blockers": blockers, "provider": p.name if p else None}


# ---------------------------------------------------------------- the only entry point that could start a call
def simulated(p):
    """Live providers and unknown implementations always need the owner tap."""
    return not isinstance(p, HighLevelProvider) and getattr(p, "simulated", False) is True


def place(lead: dict, consent: str, p: Optional[Provider] = None, *, before_call=None, approval=None):
    """{"placed", "outcome": not_connected | dialling | blocked | failed, "missing", "ref", "contact_id"}. No-op while anything is missing."""
    r = readiness(p=p)
    if not r["ready"]:
        missing = [i["label"] for i in r["items"] if not i["ok"]] + r["blockers"]
        return {"placed": False, "outcome": "not_connected", "missing": missing, "ref": None, "contact_id": None}
    p = p or provider()
    if not simulated(p):
        from . import spend_guard
        if not approval or not before_call or not db.q(
            "SELECT 1 FROM queue WHERE id=? AND kind='ex-setter-call' AND status='approved' AND recipient=?",
            (approval, lead["phone"]), one=True
        ):
            return {"placed": False, "outcome": "blocked", "missing": ["Approve this call in Approvals first."], "ref": None, "contact_id": None}
        spend_guard.check_queue_tap(approval)
    try:
        # every call starts with an AI disclosure: the agent's first line is read again right before THIS call (never the 6 h cache)
        if not p.agent_discloses(settings.get(AGENT_KEY, "")):
            settings.put(AGENT_CACHE, {"agent": settings.get(AGENT_KEY, ""), "ok": False, "at": time.time()}, "autodial")
            return {"placed": False, "outcome": "not_connected", "missing": ["your CRM voice agent's first line must say it's an AI"], "ref": None, "contact_id": None}
        if before_call and not before_call():
            return {"placed": False, "outcome": "blocked", "missing": ["Call no longer eligible."], "ref": None, "contact_id": None}
        c = p.find_or_create_contact(lead["phone"], lead.get("name") or "", consent)
        if c.get("phone"):
            from .auto_dial import norm_phone
            if norm_phone(c["phone"]) != lead["phone"]:
                return {"placed": False, "outcome": "blocked", "missing": ["The CRM returned a different number."], "ref": None, "contact_id": None}
        if p.contact_dnd(c): return {"placed": False, "outcome": "blocked", "missing": ["do-not-disturb is set on this contact in the CRM"], "ref": None,
                                     "contact_id": c.get("id"), "crm_dnd": True}
        workflow = settings.get(WORKFLOW_KEY)
        if before_call and not before_call():
            return {"placed": False, "outcome": "blocked", "missing": ["Call no longer eligible."], "ref": None, "contact_id": c["id"]}
        if not simulated(p):
            spend_guard.check_queue_tap(approval)
        ref = p.place_call(c["id"], workflow)
    except Exception as ex:
        db.audit("auto_dial", "call_unconfirmed", "crm", type(ex).__name__)
        return {"placed": False, "outcome": "failed", "missing": ["The CRM did not confirm this call. Check your call log."], "ref": None, "contact_id": None}
    return {"placed": True, "outcome": "dialling", "missing": [], "ref": ref, "contact_id": c["id"]}


def collect(log_row: dict, p: Optional[Provider] = None):
    """After a call: read its result from the CRM. None while it hasn't happened yet."""
    p = p or provider()
    if not p or not log_row.get("crm_contact"): return None
    try: return p.call_result(log_row["crm_contact"], float(log_row.get("created") or 0))
    except Exception: return None


def write_back(log_row: dict, outcome: str, summary: str = "", p: Optional[Provider] = None):
    """The outcome (and a booking) onto the contact in the member's CRM: a note and an "ai-setter <outcome>" tag."""
    p = p or provider()
    if not p or not log_row.get("crm_contact"): return False
    note = (f"AI setter call ({time.strftime('%d %b %Y %H:%M', time.gmtime(float(log_row.get('created') or time.time())))} UTC): {outcome.replace('_', ' ')}."
            + (f"\n\n{summary}" if summary else "") + "\n\nThe AI said it was an AI at the start of the call.")
    try: p.write_back(log_row["crm_contact"], outcome, note); return True
    except Exception: return False


def settings_view():
    return {"workflow_id": settings.get(WORKFLOW_KEY, "") or "", "agent_id": settings.get(AGENT_KEY, "") or "",
            "consent_capture": settings.get(CAPTURE_KEY, False) is True, "uses_sms": settings.get(SMS_KEY, False) is True}


def dumps(x): return json.dumps(x, default=str)
