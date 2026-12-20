"""The AI setter prepares opted-in calls. A live CRM enrolment requires one owner tap per call.

Calls go out through the member's OWN connected CRM telephony (call_bridge.py: HighLevel first). Until the readiness checklist is
complete (CRM connected, a phone number on it, consent capture on, Auto-dial on; A2P only if the setter also texts) and MBang AI's box-only
platform calling switch is on, every eligible lead is logged as "not_connected" and nothing is dialled.
Pieces: capture() records opt-ins from forms, bookings and inbound messages; tick() is the scheduler; call_bridge.place() the only dialler.

Guardrails, all enforced here in code, fail closed (plan_call):
  1. only leads with a RECORDED opt-in to calls, with its source kept (form, booking or inbound message)
  1b. UK numbers: screened against the TPS / CTPS within the last 28 days and not registered
  1c. US / Canada numbers (+1): only the ticked written consent statement counts (it names the AI caller); a bare "call me" does not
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
OUTCOMES = ("connected", "no_answer", "busy", "voicemail", "qualified", "booked", "not_interested", "opted_out", "failed", "not_connected", "blocked",
            "dialling", "skipped")
NOT_ATTEMPTS = ("blocked", "not_connected", "skipped")   # decisions, not calls: they never use up a cap or a retry
TPS_DAYS = 28
CALL_CONSENT_TEXT = ("Yes, you can call me about this. The call may be from an AI assistant, which will say so. "
                     "(Optional. Say stop any time.)")
RETRYABLE = ("no_answer", "busy", "voicemail", "failed")

STATEMENT = ("I turn on Auto-dial for the AI appointment setter. It prepares calls to qualify leads and book appointments. "
             "I approve each call in Approvals. It only calls leads who opted in to be called (a form, a booking or a message they sent), only "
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
    db.x("CREATE TABLE IF NOT EXISTS autodial_tps(phone TEXT PRIMARY KEY, registered INTEGER, source TEXT, checked REAL)")
    for t, c in (("autodial_leads", "next_check REAL"), ("autodial_leads", "last_decision TEXT"), ("autodial_log", "crm_contact TEXT"),
                 ("autodial_log", "ref TEXT"), ("autodial_log", "summary TEXT")):
        try: db.x(f"ALTER TABLE {t} ADD COLUMN {c}")
        except Exception: pass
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
def connection(refresh=False):
    """The readiness checklist from the call bridge (reads only, never flips anything)."""
    from . import call_bridge
    try: r = call_bridge.readiness(refresh)
    except Exception as ex:
        r = {"ready": False, "items": [], "blockers": [f"the CRM can't be checked ({type(ex).__name__})"], "provider": None}
    missing = [i["label"].lower() + " (" + i["detail"] + ")" for i in r["items"] if not i["ok"]] + r["blockers"]
    text = "Calling is connected through your CRM." if r["ready"] else "Calling isn't connected yet: " + "; ".join(missing or ["not ready"]) + "."
    return {"connected": bool(r["ready"]), "missing": missing, "status_text": text, "checklist": r["items"], "blockers": r["blockers"], "provider": r["provider"]}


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


def written_consent(L):
    """True when the lead ticked the written call-consent statement (which says the caller may be an AI) on a form or booking page.
    US AI-voice sales calls need prior express written consent, so for +1 numbers nothing else counts."""
    return bool(L) and L.get("consent_source") in ("form", "booking") and str(L.get("consent_detail") or "").startswith("ticked: " + CALL_CONSENT_TEXT)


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


def record_tps(phone, registered, source="screening file"):
    """A UK number's TPS / CTPS screening result (from the member's screening service or licensed TPS file). Valid for 28 days."""
    _init(); p = norm_phone(phone)
    if not E164.match(p): raise HTTPException(400, "Use the full phone number with its country code, e.g. +44...")
    db.x("INSERT OR REPLACE INTO autodial_tps(phone,registered,source,checked) VALUES(?,?,?,?)", (p, int(bool(registered)), str(source)[:80], time.time()))
    return {"phone": p, "registered": bool(registered)}


def tps_reason(phone, now=None):
    """None when the number may be called as far as the TPS goes. Non-UK numbers aren't on the TPS."""
    p = norm_phone(phone)
    if not p.startswith("+44"): return None
    _init(); now = now or time.time()
    r = db.q("SELECT * FROM autodial_tps WHERE phone=?", (p,), one=True)
    if not r or now - float(r["checked"] or 0) > TPS_DAYS * 86400:
        return "UK number not screened against the TPS in the last 28 days"
    if r["registered"]: return "UK number is on the TPS / CTPS register"
    return None


# ---- automatic opt-in capture (forms, bookings, inbound messages) ----
_TZ_BY_CODE = (("+44", "Europe/London"), ("+353", "Europe/Dublin"), ("+33", "Europe/Paris"), ("+49", "Europe/Berlin"), ("+34", "Europe/Madrid"),
               ("+31", "Europe/Amsterdam"), ("+32", "Europe/Brussels"), ("+39", "Europe/Rome"), ("+27", "Africa/Johannesburg"),
               ("+234", "Africa/Lagos"), ("+971", "Asia/Dubai"), ("+65", "Asia/Singapore"), ("+64", "Pacific/Auckland"))
_YES = ("1", "on", "true", "yes")
CALL_ME = re.compile(r"\b(?:(?:please|pls|plz|can you|could you|you can|ok(?:ay)? to|happy (?:for you )?to|feel free to)\s+)?(?:call|ring|phone)\s+me\b"
                     r"|\bhappy to (?:take|have|get) a call\b|\b(?:yes|ok(?:ay)?)[,!. ]+(?:to )?(?:a )?call\b", re.I)
NO_CALL = re.compile(r"\b(?:don'?t|do not|never|no|stop|not)\b[^.?!]{0,20}\b(?:call|ring|phone)", re.I)


def guess_tz(phone):
    """Only countries with ONE time zone. +1 (US / Canada) and other multi-zone countries need the zone from the form."""
    p = norm_phone(phone)
    for code, tz in _TZ_BY_CODE:
        if p.startswith(code): return tz
    return None


def _uk_local(phone):
    p = norm_phone(phone)
    if re.fullmatch(r"0[1-37]\d{8,9}", p): return "+44" + p[1:]
    return p


def capture(fields, source="form", where=""):
    """Record an opt-in to calls from a form / booking submission. Only an explicit call-consent tick or statement counts.
    Never raises (a lead form must never fail because of this). Returns the lead or None."""
    try:
        if db.is_demo_db(): return None
        f = {str(k).lower(): v for k, v in (fields or {}).items()}
        phone = _uk_local(norm_phone(f.get("phone") or f.get("mobile") or f.get("phone_number") or ""))
        if not E164.match(phone): return None
        ticked = str(f.get("call_consent") or f.get("consent_calls") or f.get("phone_consent") or "").strip().lower() in _YES
        said = " ".join(str(f.get(k) or "") for k in ("message", "notes", "comments", "anything_else"))
        if not ticked and not (CALL_ME.search(said) and not NO_CALL.search(said)): return None
        if on_dnc(phone): return None
        tz = str(f.get("tz") or f.get("timezone") or "").strip() or guess_tz(phone)
        if tz and not _tz_ok(tz): tz = guess_tz(phone)
        src = source if source in CONSENT_SOURCES else "form"
        detail = ("ticked: " + CALL_CONSENT_TEXT if ticked else "wrote: " + said.strip()[:160]) + (f" ({where})" if where else "")
        return record_optin(phone, src, str(f.get("name") or f.get("first_name") or "")[:120], tz, detail)
    except Exception:
        return None


def on_inbound_message(phone, text, channel="sms"):
    """An inbound text / message: 'stop' / "don't call" -> do-not-call at once; "call me" -> an opt-in with the message as its source."""
    try:
        if db.is_demo_db(): return None
        p = _uk_local(norm_phone(phone))
        if not E164.match(p): return None
        if lead_said(p, text, channel)["dnc"] or NO_CALL.search(str(text or "")):
            if NO_CALL.search(str(text or "")): add_dnc(p, "the lead said: " + str(text or "").strip()[:120], f"lead_{channel}")
            return {"dnc": True}
        if CALL_ME.search(str(text or "")):
            return record_optin(p, "inbound_message", "", guess_tz(p), f"{channel}: " + str(text or "").strip()[:160])
    except Exception:
        return None
    return None


def capture_on():
    from . import call_bridge
    try: return settings.get(call_bridge.CAPTURE_KEY, False) is True and not db.is_demo_db()
    except Exception: return False


def consent_field_html():
    """The optional call-consent tick box for lead forms, shown only while the workspace has consent capture on."""
    if not capture_on(): return ""
    import html
    return ('<label class="chk"><input type="checkbox" name="call_consent" value="1"> <span>' + html.escape(CALL_CONSENT_TEXT) + '</span></label>')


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
    from . import autonomy
    if kill_switch() or autonomy.paused(): reasons.append("the owner kill switch is on: all dialling is stopped")
    st = standing()
    if not st["on"]: reasons.append("Auto-dial is off")
    L = lead(p)
    if not L or L.get("consent_source") not in CONSENT_SOURCES or not L.get("consent_at"):
        reasons.append("no recorded opt-in to calls for this lead")
    elif p.startswith("+1") and not written_consent(L):
        reasons.append("US and Canada numbers need the ticked written consent statement (a \"call me\" message isn't enough for an AI call)")
    if L and "(webinar:" in (L.get("consent_detail") or "") and kind != "webinar_rejoin":
        reasons.append("webinar-only consent requires an active rejoin request")
    if on_dnc(p): reasons.append("the lead is on the do-not-call list")
    if not E164.match(p): reasons.append("no valid phone number")
    if not L or not _tz_ok(L.get("tz")):
        reasons.append("the lead's time zone isn't recorded, so calling hours can't be checked")
    else:
        ok_h, local, nx = webinar_ops.calling_hours_ok(L["tz"], now)
        if not ok_h: reasons.append(f"outside calling hours (their local time {local}; calls 08:00-21:00)"); nxt = nx
    tr = tps_reason(p, now)
    if tr: reasons.append(tr)
    lim = limits(); day0 = _day_start(now)
    NA = "outcome NOT IN ('blocked','not_connected','skipped')"
    today = db.q(f"SELECT COUNT(*) n FROM autodial_log WHERE created>=? AND {NA}", (day0,), one=True)["n"]
    if today >= lim["daily_cap"]: reasons.append(f"today's call cap is reached ({lim['daily_cap']})")
    mine = db.q(f"SELECT outcome FROM autodial_log WHERE phone=? AND {NA} ORDER BY created", (p,))
    today_mine = db.q(f"SELECT COUNT(*) n FROM autodial_log WHERE phone=? AND created>=? AND {NA}", (p, day0), one=True)["n"]
    if today_mine >= lim["per_lead_daily_cap"]: reasons.append("this lead has had today's calls")
    # retries = calls after the first one that did not connect (no answer, busy, voicemail, failed)
    unanswered = sum(1 for r in mine if r["outcome"] in RETRYABLE)
    if any(r["outcome"] == "dialling" for r in mine): reasons.append("a call to this lead is still in progress")
    if unanswered >= 1 + lim["retry_limit"]: reasons.append(f"retry limit reached for this lead ({lim['retry_limit']} retries)")
    if any(r["outcome"] in ("booked", "not_interested", "opted_out") for r in mine): reasons.append("this lead's calls are finished (booked, not interested or opted out)")
    conn = connection() if not reasons else {"connected": False, "status_text": ""}
    return {"allowed": not reasons, "reasons": reasons, "next_allowed": nxt, "connected": conn["connected"], "connection": conn["status_text"]}


def attempt(phone, now=None, kind="call", p=None, *, before_call=None, approval=None):
    """Prepare a single call request or execute its approved, rechecked handoff.
    Logged with its outcome either way."""
    from . import call_bridge
    now = now or time.time()
    with _LOCK:
        g = plan_call(phone, now, kind)
        L = lead(phone) or {}
        res = {"placed": False, "outcome": "blocked", "missing": [], "ref": None, "contact_id": None}
        if g["allowed"]:
            p = p if p is not None else call_bridge.provider()
            if (p and not call_bridge.simulated(p) and approval is None
                    and call_bridge.readiness(p=p)["ready"]):
                from . import call_approval
                qid = call_approval.propose(L, kind, now)
                return {**g, "outcome": "awaiting" if qid else "held", "dialled": False,
                        "queue_id": qid, "log_id": None}
            res = call_bridge.place({"phone": norm_phone(phone), "name": L.get("name")}, f"{L.get('consent_source')}: {L.get('consent_detail') or ''}"[:200], p=p, before_call=before_call, approval=approval)
            if res.get("crm_dnd"): add_dnc(phone, "do-not-disturb set in the CRM", "crm")
        reasons = g["reasons"] + list(res.get("missing") or [])
        lid = db.x("INSERT INTO autodial_log(lead_id,phone,name,kind,outcome,reasons,dialled,disclosure,created,crm_contact,ref) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (L.get("id"), norm_phone(phone), L.get("name"), kind, res["outcome"], json.dumps(reasons), int(bool(res["placed"])), opening_line(), now,
                    res.get("contact_id"), res.get("ref")))
    return {**g, "reasons": reasons, "outcome": res["outcome"], "dialled": bool(res["placed"]), "log_id": lid}


def _decide(L, outcome, reasons, now):
    """Log a scheduler decision for this lead, once per lead per day per distinct decision (no log spam every tick)."""
    key = json.dumps([outcome, reasons, dt.datetime.fromtimestamp(now, ZoneInfo("Europe/London")).strftime("%Y-%m-%d")])
    if L.get("last_decision") == key: return False
    db.x("UPDATE autodial_leads SET last_decision=? WHERE id=?", (key, L["id"]))
    db.x("INSERT INTO autodial_log(lead_id,phone,name,kind,outcome,reasons,dialled,disclosure,created) VALUES(?,?,?,?,?,?,0,?,?)",
         (L["id"], L["phone"], L.get("name"), "scheduler", outcome, json.dumps(reasons), opening_line(), now))
    return True


def tick(now=None, p=None, max_calls=5):
    """The scheduler, one pass over this workspace. Off (no logs at all) while Auto-dial is off or the kill switch is on.
    Picks opted-in leads that are due, checks every guardrail, queues the call through the bridge and logs each decision."""
    from . import call_bridge
    _init(); now = now or time.time()
    if db.is_demo_db(): return {"ran": False, "why": "sample workspace"}
    # calls already placed still get their result read and written to the CRM after Auto-dial is turned off or the kill switch goes on
    try: results = collect_results(now, p) if db.q("SELECT 1 FROM autodial_log WHERE outcome='dialling' LIMIT 1", one=True) else 0
    except Exception: results = 0
    from . import autonomy
    if kill_switch() or autonomy.paused(): return {"ran": False, "why": "kill switch on"}
    if not standing()["on"]: return {"ran": False, "why": "Auto-dial is off"}
    out = {"ran": True, "checked": 0, "queued": 0, "skipped": 0, "not_connected": 0, "results": results}
    leads = db.q("SELECT * FROM autodial_leads WHERE (next_check IS NULL OR next_check<=?) AND coalesce(consent_detail,'') NOT LIKE '%(webinar:%' ORDER BY COALESCE(next_check,0), id LIMIT 200", (now,))
    if not leads: return out
    ready = call_bridge.readiness(p=p)
    for L in leads:
        out["checked"] += 1
        g = plan_call(L["phone"], now)
        if not g["allowed"]:
            out["skipped"] += 1
            nxt = g.get("next_allowed") if g.get("next_allowed") and g["next_allowed"] > now else now + 1800
            if any("do-not-call" in r or "finished" in r for r in g["reasons"]): nxt = now + 7 * 86400
            db.x("UPDATE autodial_leads SET next_check=? WHERE id=?", (nxt, L["id"]))
            _decide(L, "skipped", g["reasons"], now)
            continue
        if not ready["ready"]:
            out["not_connected"] += 1
            missing = [i["label"] for i in ready["items"] if not i["ok"]] + ready["blockers"]
            db.x("UPDATE autodial_leads SET next_check=? WHERE id=?", (now + 3600, L["id"]))
            _decide(L, "not_connected", ["queued, not connected: " + "; ".join(missing)], now)
            continue
        if out["queued"] >= max_calls: break
        a = attempt(L["phone"], now, "call", p=p)
        db.x("UPDATE autodial_leads SET next_check=? WHERE id=?", (now + 3 * 3600, L["id"]))
        out["queued"] += int(a["dialled"] or bool(a.get("queue_id")))
    return out


def collect_results(now=None, p=None):
    """Calls placed through the CRM: read each result back, log it and write it onto the CRM contact."""
    from . import call_bridge
    now = now or time.time(); n = 0
    for r in db.q("SELECT * FROM autodial_log WHERE outcome='dialling' AND created<=? ORDER BY created LIMIT 50", (now - 180,)):
        res = call_bridge.collect(r, p=p)
        if res is None:
            if now - float(r["created"]) > 86400: db.x("UPDATE autodial_log SET outcome='failed', summary=? WHERE id=? AND outcome='dialling'", ("no result from the CRM within a day", r["id"]))
            continue
        outcome = res.get("outcome")
        if outcome not in OUTCOMES or outcome in NOT_ATTEMPTS or outcome == "dialling":
            continue
        if not db.xn("UPDATE autodial_log SET outcome=?, summary=? WHERE id=? AND outcome='dialling'",
                     (outcome, res.get("summary") or "", r["id"])):
            continue
        if outcome == "opted_out": add_dnc(r["phone"], "opted out on a call", "call_outcome")
        if res.get("transcript"): lead_said(r["phone"], res["transcript"], "call")
        call_bridge.write_back(r, outcome, res.get("summary") or "", p=p); n += 1
    return n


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
    from . import call_bridge
    crm = call_bridge.write_back(r, outcome) if outcome not in NOT_ATTEMPTS else False
    return {"ok": True, "dnc": dnc, "crm_updated": crm}


def owner_view(limit=100, refresh=False):
    _init()
    rows = db.q("SELECT * FROM autodial_log ORDER BY created DESC LIMIT ?", (max(1, min(500, int(limit))),))
    for r in rows:
        try: r["reasons"] = json.loads(r["reasons"] or "[]")
        except Exception: r["reasons"] = []
    leads = db.q("SELECT phone,name,tz,consent_source,consent_at FROM autodial_leads ORDER BY updated DESC LIMIT 200")
    dnc = db.q("SELECT phone,reason,source,created FROM autodial_dnc ORDER BY created DESC LIMIT 200")
    from . import call_bridge
    return {"standing": standing(), "kill_switch": kill_switch(), "limits": limits(), "connection": connection(refresh), "crm": call_bridge.settings_view(),
            "calls": rows, "leads": leads, "dnc": dnc,
            "today": {"attempts": db.q("SELECT COUNT(*) n FROM autodial_log WHERE created>=? AND outcome NOT IN ('blocked','not_connected','skipped')", (_day_start(time.time()),), one=True)["n"]}}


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


@router.post("/api/autodial/crm")
def api_crm(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    """The member's CRM calling setup: the HighLevel workflow (Voice AI Outbound Call action) and its agent, consent capture, texting."""
    from . import call_bridge as B
    _guard(u); who = str(u.get("username") or "")
    for k, key in (("workflow_id", B.WORKFLOW_KEY), ("agent_id", B.AGENT_KEY)):
        if k in p:
            v = str(p.get(k) or "").strip()
            if v and not re.fullmatch(r"[A-Za-z0-9_-]{4,80}", v): raise HTTPException(400, f"{k} doesn't look like a HighLevel id")
            settings.put(key, v, who)
    for k, key in (("consent_capture", B.CAPTURE_KEY), ("uses_sms", B.SMS_KEY)):
        if k in p:
            if not isinstance(p[k], bool): raise HTTPException(400, f"{k} must be true or false")
            settings.put(key, p[k], who)
    db.audit(who, "autodial_crm_setup", "autodial", json.dumps({k: p.get(k) for k in ("consent_capture", "uses_sms") if k in p}))
    return owner_view(refresh=True)


@router.post("/api/autodial/tps")
def api_tps(p: dict = Body(default={}), u=Depends(auth.require("auto_dial"))):
    """TPS / CTPS screening results for UK numbers (from the member's screening service or licensed file): [{phone, registered}]."""
    _guard(u)
    rows = p.get("results")
    if not isinstance(rows, list) or not rows or len(rows) > 5000: raise HTTPException(400, "results: a list of {phone, registered}")
    out = [record_tps(r.get("phone"), bool(r.get("registered")), str(p.get("source") or "screening file")) for r in rows if isinstance(r, dict)]
    return {"recorded": len(out), "registered": sum(1 for r in out if r["registered"])}


# ---- scheduler thread: every workspace, every minute (leader process only) ----
_sched = {"started": False}


def start_scheduler(interval=60):
    if _sched["started"]: return
    _sched["started"] = True
    import traceback
    from . import shutdown, tenancy

    def loop():
        try:
            while not shutdown.wait(interval):
                try:
                    with db.use(db.DB): tick()
                except Exception: traceback.print_exc()
                try: ts = [t for t in tenancy.all_tenants() if t.get("status", "active") == "active" and not t.get("legacy")]
                except Exception: ts = []
                for t in ts:
                    if shutdown.requested(): break
                    try:
                        with tenancy.use(t["id"]): tick()
                    except Exception: traceback.print_exc()
        finally: _sched["started"] = False
    threading.Thread(target=loop, daemon=True, name="autodial-scheduler").start()
