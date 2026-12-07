"""t991u (Junior): the outbound AI appointment setters are FULLY AUTONOMOUS. No per-call tap.

A member or the owner turns on "Auto-dial" ONCE in Settings. It is a standing approval: it records a clear consent statement and the time it
was turned on. Default OFF. While it is on, the setter would call opted-in leads, qualify them, follow up and book on its own.

Nothing here can place a call. The phone bridge (voice_outbound.dial) is not built, and no provider number or A2P registration is connected,
so every attempt that passes the guardrails is logged as "not_connected" and never dialled. The UI says "Calling isn't connected yet".

Guardrails, all enforced here in code, fail closed (plan_call):
  1. only leads with a RECORDED opt-in to calls, with its source kept (form, booking or inbound message)
  2. local calling hours in the lead's own time zone (08:00-21:00); no recorded time zone = no call
  3. do-not-call list and opt-outs: a lead who says "stop" or "don't call" is added to the DNC list at once
  4. the AI discloses it is an AI at the start of every call (opening_line)
  5. per-day caps (workspace and per lead) and a retry limit per lead
  6. an owner kill switch (owner database) stops all dialling in every workspace
  7. every attempt is logged with its outcome (the owner view reads the log)
Settings are ordinary settings rows (never env flips)."""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException

from . import auth, db, settings

router = APIRouter()
E164 = re.compile(r"^\+[1-9]\d{6,14}$")
CONSENT_SOURCES = ("form", "booking", "inbound_message")
STANDING_KEY = "autodial_standing"
KILL_KEY = "autodial_kill_switch"
LIMIT_KEYS = {"autodial_daily_cap": (0, 500, 20), "autodial_per_lead_daily_cap": (1, 5, 1), "autodial_retry_limit": (0, 5, 2)}
OUTCOMES = ("connected", "no_answer", "busy", "voicemail", "qualified", "booked", "not_interested", "opted_out", "failed", "not_connected", "blocked")
RETRYABLE = ("no_answer", "busy", "voicemail", "failed")

STATEMENT = ("I turn on Auto-dial for the AI appointment setter. From now on it may call, qualify, follow up with and book my leads on its own, "
             "without asking me before each call. It only calls leads who opted in to be called (a form, a booking or a message they sent), only "
             "during calling hours in the lead's own time zone (08:00-21:00), and it never calls anyone on the do-not-call list or who opted out. "
             "It says it is an AI at the start of every call. I can turn Auto-dial off here at any time.")

_LOCK = threading.Lock()
_seen = set()
auth.ACCESS["auto_dial"] = {"owner"}   # the workspace owner (a member's own workspace owner included); never demo


def _init():
    if db.prepared(_seen, "autodial_leads"): return
    db.x("""CREATE TABLE IF NOT EXISTS autodial_leads(id INTEGER PRIMARY KEY, phone TEXT UNIQUE, name TEXT, tz TEXT, consent_source TEXT,
            consent_detail TEXT, consent_at REAL, created REAL, updated REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS autodial_dnc(phone TEXT PRIMARY KEY, reason TEXT, source TEXT, created REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS autodial_log(id INTEGER PRIMARY KEY, lead_id INTEGER, phone TEXT, name TEXT, kind TEXT, outcome TEXT,
            reasons TEXT, dialled INTEGER DEFAULT 0, disclosure TEXT, created REAL)""")
    _seen.add(str(db.path()))


def norm_phone(p):
    s = re.sub(r"[\s\-().]", "", str(p or ""))
    if s.startswith("00"): s = "+" + s[2:]
    return s


def _owner_db(fn, *a):
    with db.use(db.DB): return fn(*a)


def _tz_ok(tz):
    try: ZoneInfo(str(tz)); return bool(tz)
    except Exception: return False


# ---- switches ----
def standing():
    """The workspace's standing approval. Default OFF."""
    _init()
    v = settings.get(STANDING_KEY, None)
    if not isinstance(v, dict): v = {}
    return {"on": v.get("on") is True, "by": v.get("by"), "at": v.get("at"), "statement": v.get("statement") if v.get("on") is True else None,
            "off_at": v.get("off_at"), "consent_text": STATEMENT}


def set_standing(u, on, accept_statement=None):
    if not isinstance(on, bool): raise HTTPException(400, "on must be true or false")
    if _is_demo(u): raise HTTPException(403, "Auto-dial can't be changed in the sample workspace.")
    _init()
    cur = standing(); now = time.time(); who = str(u.get("username") or "")[:120]
    if on:
        if accept_statement != STATEMENT: raise HTTPException(400, "Tick the Auto-dial consent statement to turn it on.")
        v = {"on": True, "by": who, "at": now, "statement": STATEMENT}
    else:
        v = {"on": False, "by": cur.get("by"), "at": cur.get("at"), "statement": cur.get("statement"), "off_at": now, "off_by": who}
    settings.put(STANDING_KEY, v, who)
    db.audit(who, "autodial_on" if on else "autodial_off", STANDING_KEY, json.dumps({"statement": STATEMENT if on else None}))
    return standing()


def kill_switch():
    """Owner kill switch, in the OWNER database: ON = all dialling stopped everywhere. Default OFF (Auto-dial itself defaults OFF)."""
    return _owner_db(settings.get, KILL_KEY, False) is True


def set_kill_switch(u, on):
    if not isinstance(on, bool): raise HTTPException(400, "on must be true or false")
    if not _platform_owner(u): raise HTTPException(403, "Only the owner can use the kill switch.")
    def _go():
        settings.put(KILL_KEY, on, str(u.get("username") or ""))
        db.audit(str(u.get("username") or ""), "autodial_kill_on" if on else "autodial_kill_off", KILL_KEY, "")
    _owner_db(_go)
    return {"kill_switch": on}


def limits():
    _init(); out = {}
    for k, (lo, hi, d) in LIMIT_KEYS.items():
        try: v = int(settings.get(k, d))
        except (TypeError, ValueError): v = d
        out[k.replace("autodial_", "")] = max(lo, min(hi, v))
    return out


def _is_demo(u):
    from . import tenancy
    t = tenancy.current()
    return bool(u.get("demo")) or db.is_demo_db() or bool(t and t.get("id") == "sample-studio")


def _platform_owner(u):
    from . import tenancy
    return u.get("role") == "owner" and not tenancy.is_client() and not _is_demo(u)


# ---- connection status (honest) ----
def connection():
    """What is missing before any lead can be called. Never flips anything."""
    missing = []
    try:
        from .live import twilio
        g = twilio.gates("phone")
        if not g.get("ok"):
            for r in g.get("reasons") or []:
                if "owner switch" in r: missing.append("the owner phone switch is off")
                elif "SID" in r: missing.append("no phone provider account is connected")
                elif "number" in r: missing.append("no phone number is connected")
                else: missing.append("the phone provider can't be checked")
    except Exception:
        missing.append("the phone provider can't be checked")
    try:
        from . import connections
        if "no phone number is connected" not in missing and not (connections.has("twilio") and connections.get("twilio", "phone_number")):
            missing.append("no phone number is connected")
    except Exception:
        if "no phone number is connected" not in missing: missing.append("no phone number is connected")
    a2p = settings.get("sms_a2p_registration") or {}
    if not (isinstance(a2p, dict) and str(a2p.get("status") or "").lower() == "approved"):
        missing.append("A2P / caller registration isn't recorded as approved")
    missing.append("the call bridge (live two-way audio between the AI setter and the phone line) isn't built yet")
    return {"connected": False, "missing": missing,
            "status_text": "Calling isn't connected yet: " + "; ".join(missing) + "."}


# ---- leads, opt-in, DNC ----
def record_optin(phone, consent_source, name="", tz=None, detail=""):
    """Record that this lead opted in to be called, and where the consent came from. Only form / booking / inbound_message count."""
    _init()
    p = norm_phone(phone)
    if not E164.match(p): raise HTTPException(400, "Use the full phone number with its country code, e.g. +44...")
    src = str(consent_source or "").strip().lower()
    if src not in CONSENT_SOURCES: raise HTTPException(400, "consent_source must be form, booking or inbound_message")
    tz = str(tz or "").strip() or None
    if tz and not _tz_ok(tz): raise HTTPException(400, "Unknown time zone")
    now = time.time()
    db.x("""INSERT INTO autodial_leads(phone,name,tz,consent_source,consent_detail,consent_at,created,updated) VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(phone) DO UPDATE SET name=COALESCE(NULLIF(excluded.name,''),autodial_leads.name), tz=COALESCE(excluded.tz,autodial_leads.tz),
            consent_source=excluded.consent_source, consent_detail=excluded.consent_detail, consent_at=excluded.consent_at, updated=excluded.updated""",
         (p, str(name or "")[:120], tz, src, str(detail or "")[:300], now, now, now))
    db.audit("autodial", "autodial_optin", p[-4:], json.dumps({"source": src}))
    return lead(p)


def lead(phone):
    _init()
    return db.q("SELECT * FROM autodial_leads WHERE phone=?", (norm_phone(phone),), one=True)


def add_dnc(phone, reason="asked not to be called", source="manual"):
    _init()
    p = norm_phone(phone)
    if not E164.match(p): raise HTTPException(400, "Use the full phone number with its country code, e.g. +44...")
    db.x("INSERT OR IGNORE INTO autodial_dnc(phone,reason,source,created) VALUES(?,?,?,?)", (p, str(reason)[:200], str(source)[:60], time.time()))
    db.audit("autodial", "autodial_dnc", p[-4:], json.dumps({"reason": str(reason)[:200], "source": source}))
    return {"phone": p, "dnc": True}


def on_dnc(phone):
    _init()
    return bool(db.q("SELECT 1 FROM autodial_dnc WHERE phone=?", (norm_phone(phone),), one=True))


def lead_said(phone, text, channel="call"):
    """A lead's own words (on a call, a text or a message). 'stop' / 'don't call' puts them on the DNC list immediately."""
    from . import optout
    if optout.is_optout_message(text):
        add_dnc(phone, reason="the lead said: " + str(text or "").strip()[:120], source=f"lead_{channel}")
        return {"dnc": True}
    return {"dnc": on_dnc(phone)}


def opening_line(business="the business"):
    """Guardrail 4: said at the START of every call."""
    return f"Hi, this is an AI assistant calling on behalf of {business or 'the business'}. This call may be recorded so the team can follow up."


# ---- the gate ----
def _day_start(now):
    d = dt.datetime.fromtimestamp(now, ZoneInfo("Europe/London")).replace(hour=0, minute=0, second=0, microsecond=0)
    return d.timestamp()


def plan_call(phone, now=None, kind="call"):
    """Every guardrail, fail closed. Returns {allowed, reasons, next_allowed, connected}. Never dials."""
    from . import webinar_ops
    _init(); now = now or time.time(); p = norm_phone(phone); reasons = []; nxt = None
    if db.is_demo_db(): reasons.append("Auto-dial doesn't run in the sample workspace")
    if kill_switch(): reasons.append("the owner kill switch is on: all dialling is stopped")
    st = standing()
    if not st["on"]: reasons.append("Auto-dial is off")
    L = lead(p)
    if not L or L.get("consent_source") not in CONSENT_SOURCES or not L.get("consent_at"):
        reasons.append("no recorded opt-in to calls for this lead")
    if on_dnc(p): reasons.append("the lead is on the do-not-call list")
    if not E164.match(p): reasons.append("no valid phone number")
    if not L or not _tz_ok(L.get("tz")):
        reasons.append("the lead's time zone isn't recorded, so calling hours can't be checked")
    else:
        ok_h, local, nx = webinar_ops.calling_hours_ok(L["tz"], now)
        if not ok_h: reasons.append(f"outside calling hours (their local time {local}; calls 08:00-21:00)"); nxt = nx
    lim = limits(); day0 = _day_start(now)
    today = db.q("SELECT COUNT(*) n FROM autodial_log WHERE created>=? AND outcome<>'blocked'", (day0,), one=True)["n"]
    if today >= lim["daily_cap"]: reasons.append(f"today's call cap is reached ({lim['daily_cap']})")
    mine = db.q("SELECT outcome FROM autodial_log WHERE phone=? AND outcome<>'blocked' ORDER BY created", (p,))
    today_mine = db.q("SELECT COUNT(*) n FROM autodial_log WHERE phone=? AND created>=? AND outcome<>'blocked'", (p, day0), one=True)["n"]
    if today_mine >= lim["per_lead_daily_cap"]: reasons.append("this lead has had today's calls")
    # retries = attempts after the first one that did not connect (no answer, busy, voicemail, failed) or could not be placed
    unanswered = sum(1 for r in mine if r["outcome"] in RETRYABLE or r["outcome"] == "not_connected")
    if unanswered >= 1 + lim["retry_limit"]: reasons.append(f"retry limit reached for this lead ({lim['retry_limit']} retries)")
    if any(r["outcome"] in ("booked", "not_interested", "opted_out") for r in mine): reasons.append("this lead's calls are finished (booked, not interested or opted out)")
    conn = connection()
    return {"allowed": not reasons, "reasons": reasons, "next_allowed": nxt, "connected": conn["connected"], "connection": conn["status_text"]}


def attempt(phone, now=None, kind="call"):
    """One autonomous attempt. Logs it with its outcome. Never dials: there is no bridge, and dial() is never called from here."""
    now = now or time.time()
    with _LOCK:
        g = plan_call(phone, now, kind)
        L = lead(phone) or {}
        if not g["allowed"]: outcome = "blocked"
        else: outcome = "not_connected"   # guardrails pass, but no provider number / A2P / bridge: nothing is dialled
        db.x("INSERT INTO autodial_log(lead_id,phone,name,kind,outcome,reasons,dialled,disclosure,created) VALUES(?,?,?,?,?,?,0,?,?)",
             (L.get("id"), norm_phone(phone), L.get("name"), kind, outcome, json.dumps(g["reasons"]), opening_line(), now))
    return {**g, "outcome": outcome, "dialled": False}


def record_outcome(log_id, outcome, said=None):
    """Guardrail 7: the outcome of a call. If the lead said stop / don't call, they go on the DNC list at once."""
    if outcome not in OUTCOMES: raise HTTPException(400, "unknown outcome")
    _init()
    r = db.q("SELECT * FROM autodial_log WHERE id=?", (int(log_id),), one=True)
    if not r: raise HTTPException(404, "no such call")
    db.x("UPDATE autodial_log SET outcome=? WHERE id=?", (outcome, r["id"]))
    dnc = False
    if said: dnc = lead_said(r["phone"], said)["dnc"]
    if outcome == "opted_out": add_dnc(r["phone"], "opted out on a call", "call_outcome"); dnc = True
    return {"ok": True, "dnc": dnc}


def owner_view(limit=100):
    _init()
    rows = db.q("SELECT * FROM autodial_log ORDER BY created DESC LIMIT ?", (max(1, min(500, int(limit))),))
    for r in rows:
        try: r["reasons"] = json.loads(r["reasons"] or "[]")
        except Exception: r["reasons"] = []
    leads = db.q("SELECT phone,name,tz,consent_source,consent_at FROM autodial_leads ORDER BY updated DESC LIMIT 200")
    dnc = db.q("SELECT phone,reason,source,created FROM autodial_dnc ORDER BY created DESC LIMIT 200")
    return {"standing": standing(), "kill_switch": kill_switch(), "limits": limits(), "connection": connection(),
            "calls": rows, "leads": leads, "dnc": dnc,
            "today": {"attempts": db.q("SELECT COUNT(*) n FROM autodial_log WHERE created>=? AND outcome<>'blocked'", (_day_start(time.time()),), one=True)["n"]}}


# ---- routes ----
def _guard(u):
    if _is_demo(u): raise HTTPException(403, "Not available in the sample workspace.")


@router.get("/api/autodial")
def api_view(u=Depends(auth.require("auto_dial"))):
    _guard(u); return owner_view()


@router.post("/api/autodial/standing")
def api_standing(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    return set_standing(u, p.get("on"), p.get("statement"))


@router.post("/api/autodial/kill")
def api_kill(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    return set_kill_switch(u, p.get("on"))


@router.post("/api/autodial/optin")
def api_optin(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    _guard(u); return record_optin(p.get("phone"), p.get("consent_source"), p.get("name") or "", p.get("tz"), p.get("detail") or "")


@router.post("/api/autodial/dnc")
def api_dnc(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    _guard(u)
    if p.get("said") is not None: return lead_said(p.get("phone"), p.get("said"), "message")
    return add_dnc(p.get("phone"), p.get("reason") or "added by the owner", "owner")


@router.post("/api/autodial/outcome")
def api_outcome(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    """Record a call's outcome in the log (and a lead's words, which can put them on the do-not-call list)."""
    _guard(u)
    try: lid = int(p.get("log_id"))
    except (TypeError, ValueError): raise HTTPException(400, "log_id required")
    return record_outcome(lid, str(p.get("outcome") or ""), p.get("said"))


@router.post("/api/autodial/check")
def api_check(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    """Dry run of the guardrails for one lead. Logs nothing and dials nothing."""
    _guard(u); return {**plan_call(p.get("phone")), "dialled": False}
