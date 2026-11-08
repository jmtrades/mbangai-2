"""Journey truth (Packages 12, 13, 27, 28, 29, 48, 52, 58; addendum sections 12 and 13).

Three small, persisted state machines that every funnel / appointment / checkout / webinar caller shares, so a page, a reminder, a
CRM stage, a pixel and a report can never disagree about what actually happened:

  1. JOURNEY   one row per person-in-a-funnel (subject = "<kind>:<id>", e.g. "vsl:<token>", "chain:<lead id>", "webr:<token>").
               application_received, qualified, not_qualified, appointment_requested, availability_offered, recorded_local,
               owner_reported, booking_confirmed, attended, no_show, purchased, paid, settled, canceled, refunded are DISTINCT states
               with explicit allowed transitions. The evidence a state needs is checked on the way in (EVIDENCE): booking_confirmed needs
               an authenticated provider signal (booking_state.AUTH_SIGNALS); attended/no_show need an authorised attendance source;
               paid needs a verified payment readback with an exact amount in minor units; settled needs a verified payout readback;
               refunded needs a verified refund readback. A thank-you page, a redirect, a ?booked=1 link, browser dwell time or a
               payment that was only initiated never moves anyone forward.

  2. TRACKING  a typed conversion-event matrix (TRACKING_MATRIX) with consent, site/account binding, an explicit objective and a
               durable dedupe ledger (one row per event id, so refresh / replay / a delayed callback / browser + server double-fire
               all count once). Raw, unqualified or unknown-qualification leads never feed the qualified-call objective; webinar
               registration and confirmed-call objectives stay separate; Schedule fires only for booking_confirmed, Purchase only for
               paid. Revoked consent stops every later event.

  3. PAGE      page lifecycle: draft, preview, reviewed_package, approved_publication, submitted_deployment, publicly_reachable,
               domain_bound, rolled_back. publicly_reachable / domain_bound need an external readback whose URL is NOT a local or
               private address: a generated 127.0.0.1 / localhost link is never claimed public. Preview stays noindex.

Everything persists in the bound tenant's database (db.py), so two workspaces never share a journey, a tracking ledger or a page
history. Nothing here sends, publishes, charges or calls a provider."""
from __future__ import annotations
import ipaddress, json, time
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse
from . import db

# ------------------------------------------------------------------------------------------------------------------------------ 1. journey
JOURNEY_STATES = ("application_received", "qualified", "not_qualified", "appointment_requested", "availability_offered", "recorded_local",
                  "owner_reported", "booking_confirmed", "attended", "no_show", "purchased", "paid", "settled", "canceled", "refunded")
_BOOK = ("appointment_requested", "availability_offered", "recorded_local", "owner_reported", "booking_confirmed")
TRANSITIONS = {
    None: ("application_received", "qualified", "purchased"),            # a webinar registrant / checkout buyer can enter without an application
    "application_received": ("qualified", "not_qualified", "canceled"),
    "qualified": _BOOK + ("purchased", "canceled", "not_qualified"),
    "not_qualified": ("qualified", "canceled"),
    "availability_offered": ("appointment_requested", "recorded_local", "owner_reported", "booking_confirmed", "canceled", "availability_offered"),
    "appointment_requested": ("availability_offered", "recorded_local", "owner_reported", "booking_confirmed", "canceled", "appointment_requested"),
    "recorded_local": ("booking_confirmed", "owner_reported", "appointment_requested", "canceled"),
    "owner_reported": ("booking_confirmed", "attended", "no_show", "canceled", "owner_reported"),
    "booking_confirmed": ("booking_confirmed", "attended", "no_show", "canceled"),   # booking_confirmed -> booking_confirmed = a provider-read-back reschedule
    "attended": ("purchased", "canceled"),
    "no_show": ("availability_offered", "appointment_requested", "booking_confirmed", "canceled"),
    "purchased": ("paid", "canceled"),                                     # an order placed / payment initiated is NOT paid
    "paid": ("settled", "refunded"),
    "settled": ("refunded",),
    "canceled": (),
    "refunded": (),
}
BOOKED = ("booking_confirmed",)                                            # the only state any surface may call "booked"
AUTH_SIGNALS = ("webhook_signature", "api_readback")                       # mirrors booking_state.AUTH_SIGNALS
ATTENDANCE_SOURCES = ("provider_attendance_report", "authenticated_room_presence", "host_marked_after_call")
NOT_EVIDENCE = ("thank_you_page", "redirect", "query_string", "self_reported", "browser_dwell", "payment_initiated", "page_view")

class JourneyError(ValueError):
    kind = "invalid"
class IllegalTransition(JourneyError): pass
class MissingEvidence(JourneyError): pass
class Conflict(JourneyError):
    kind = "conflict"

def _minor(v):
    try: d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError): return None
    return int(d) if d == d.to_integral_value() and d >= 0 else None

def evidence_problem(state, ev: dict) -> str | None:
    """None when `ev` is enough evidence to enter `state`; otherwise why not (the state is NOT entered)."""
    ev = ev or {}
    if ev.get("kind") in NOT_EVIDENCE: return f"'{ev['kind']}' is not evidence for {state}"
    if state == "booking_confirmed":
        if ev.get("signal") not in AUTH_SIGNALS or ev.get("verified") is not True or not ev.get("event_id"):
            return "booking_confirmed needs an authenticated provider signal (signed webhook or authenticated read-back) naming the event"
    elif state in ("attended", "no_show"):
        if ev.get("source") not in ATTENDANCE_SOURCES: return f"{state} needs an authorised attendance source ({', '.join(ATTENDANCE_SOURCES)})"
    elif state == "paid":
        if ev.get("verified") is not True or not ev.get("payment_id") or _minor(ev.get("amount_minor")) is None or len(str(ev.get("currency") or "")) != 3:
            return "paid needs a verified payment readback: payment id, exact amount in minor units and a 3-letter currency"
    elif state == "settled":
        if ev.get("verified") is not True or not ev.get("payout_id"): return "settled needs a verified payout/settlement readback"
    elif state == "refunded":
        if ev.get("verified") is not True or not ev.get("refund_id"): return "refunded needs a verified refund readback"
    elif state == "purchased":
        if not ev.get("order_id"): return "purchased needs the order / checkout id (it means an order was placed, not that money arrived)"
    elif state == "recorded_local":
        if not ev.get("local_record"): return "recorded_local needs the local calendar record id"
    elif state == "owner_reported":
        if not ev.get("by"): return "owner_reported needs the person who reported it"
    return None

SCHEMA = ("CREATE TABLE IF NOT EXISTS journey(subject TEXT PRIMARY KEY, state TEXT, business TEXT, updated REAL, version INTEGER DEFAULT 0)",
          "CREATE TABLE IF NOT EXISTS journey_events(id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT, from_state TEXT, to_state TEXT, evidence TEXT, actor TEXT, at REAL)")
def _init():
    for s in SCHEMA: db.x(s)

def current(subject):
    _init(); r = db.q("SELECT * FROM journey WHERE subject=?", (subject,), one=True)
    return dict(r) if r else None

def state_of(subject):
    r = current(subject); return r["state"] if r else None

def history(subject):
    _init()
    out = []
    for r in db.q("SELECT * FROM journey_events WHERE subject=? ORDER BY id", (subject,)) or []:
        r = dict(r); r["evidence"] = json.loads(r["evidence"] or "{}"); out.append(r)
    return out

def allowed(frm, to) -> bool:
    return to in TRANSITIONS.get(frm, ())

def transition(subject, to, evidence=None, *, actor="system", business=None, expect=None):
    """Move `subject` to `to`. Raises IllegalTransition (not an allowed edge), MissingEvidence (not enough evidence) or Conflict (someone
    else moved it first: optimistic check on the version). Idempotent: repeating the transition that produced the current state with the
    same evidence id is a no-op."""
    if to not in JOURNEY_STATES: raise JourneyError(f"unknown journey state {to!r}")
    _init(); ev = dict(evidence or {}); cur = current(subject); frm = cur["state"] if cur else None
    if expect is not None and frm != expect: raise Conflict(f"{subject} is {frm}, not {expect}")
    if cur and frm == to and to not in ("booking_confirmed", "appointment_requested", "availability_offered", "owner_reported"):
        return cur                                                        # replay of the same transition: nothing changes
    if not allowed(frm, to): raise IllegalTransition(f"{subject}: {frm or 'new'} -> {to} is not an allowed transition")
    why = evidence_problem(to, ev)
    if why: raise MissingEvidence(why)
    now = time.time()
    if cur:
        n = db.xn("UPDATE journey SET state=?, updated=?, version=version+1 WHERE subject=? AND version=?", (to, now, subject, cur["version"]))
        if n != 1: raise Conflict(f"{subject} changed while moving it to {to}")
    else:
        n = db.xn("INSERT OR IGNORE INTO journey(subject,state,business,updated,version) VALUES(?,?,?,?,0)", (subject, to, business or "", now))
        if n != 1: raise Conflict(f"{subject} was created by another worker first")
    db.x("INSERT INTO journey_events(subject,from_state,to_state,evidence,actor,at) VALUES(?,?,?,?,?,?)",
         (subject, frm, to, json.dumps(ev, default=str)[:4000], str(actor)[:80], now))
    return current(subject)

def try_transition(subject, to, evidence=None, **kw):
    """transition() that reports instead of raising (callers that must never break a page render)."""
    try: return {"ok": True, "row": transition(subject, to, evidence, **kw)}
    except JourneyError as e: return {"ok": False, "why": str(e), "kind": type(e).__name__}

def is_booked(subject_or_state) -> bool:
    st = subject_or_state if subject_or_state in JOURNEY_STATES or subject_or_state is None else state_of(subject_or_state)
    return st in BOOKED

def suppress_future_steps(subject) -> str | None:
    """Why future marketing steps (reminders, replay pushes, abandoned-cart, pitch follow-ups) must stop for this subject, or None."""
    st = state_of(subject)
    if st in ("canceled", "refunded"): return st
    if st in ("purchased", "paid", "settled"): return "purchaser"
    return None

# ------------------------------------------------------------------------------------------------------------------------------ 2. tracking
OBJECTIVES = ("registration", "qualified_call", "purchase")
# journey/registration fact -> (pixel event, objective). Anything not here fires nothing to an ad platform.
TRACKING_MATRIX = {
    "webinar_registered": ("CompleteRegistration", "registration"),
    "qualified": ("Lead", "qualified_call"),
    "booking_confirmed": ("Schedule", "qualified_call"),
    "paid": ("Purchase", "purchase"),
}
NEVER_TRACKED = {"application_received": "a raw application is not a qualified lead", "not_qualified": "not a fit: never a conversion",
                 "appointment_requested": "a request window is not a booking", "availability_offered": "offering times is not a booking",
                 "recorded_local": "a local-calendar record is not a confirmed booking", "owner_reported": "owner-reported time is not provider-confirmed",
                 "purchased": "an order placed / payment initiated is not paid", "thank_you_page": "a thank-you page is not a payment",
                 "browser_dwell": "time on a page is not watched content", "attended": "attendance is reported, not sent as an ad conversion"}
TRACK_SCHEMA = "CREATE TABLE IF NOT EXISTS tracking_events(event_id TEXT PRIMARY KEY, subject TEXT, fact TEXT, event TEXT, objective TEXT, site TEXT, account TEXT, channel TEXT, at REAL)"

def tracking_decision(fact, *, subject, objective, consent, site_id, bound_site_id, account_id, bound_account_id,
                      qualification=None, event_id=None, channel="server", record=True):
    """One conversion decision. Returns {fire, event, objective, reason, duplicate}. Only fires when ALL hold: the fact is in the matrix,
    its objective is the campaign's objective, consent is explicitly granted (True; revoked/None/unknown = no), the page/site and the ad
    account are the ones this campaign is bound to, a qualified-call event has qualification == 'qualified' (unknown is HELD), and the
    event id was not recorded before (refresh / replay / delayed callback / browser+server double-fire count once)."""
    out = {"fire": False, "event": None, "objective": objective, "reason": "", "duplicate": False}
    if objective not in OBJECTIVES: out["reason"] = f"unknown objective {objective!r}"; return out
    if fact not in TRACKING_MATRIX: out["reason"] = NEVER_TRACKED.get(fact, f"{fact!r} is not a tracked conversion"); return out
    ev, obj = TRACKING_MATRIX[fact]
    if obj != objective: out["reason"] = f"{ev} belongs to the {obj} objective, not {objective}: objectives are never mixed"; return out
    if consent is not True: out["reason"] = "no tracking consent (missing, unknown or revoked)"; return out
    if not site_id or site_id != bound_site_id: out["reason"] = "event did not come from the site this campaign is bound to"; return out
    if not account_id or account_id != bound_account_id: out["reason"] = "ad account is not the one this site is bound to"; return out
    if obj == "qualified_call":
        if qualification is None or qualification == "unknown": out["reason"] = "qualification unknown: held, not sent (never trains the qualified objective on a guess)"; return out
        if qualification != "qualified": out["reason"] = "not a qualified lead: never sent to the qualified objective"; return out
    eid = event_id or f"{subject}:{ev}"
    out.update(event=ev, event_id=eid)
    if record:
        db.x(TRACK_SCHEMA)
        n = db.xn("INSERT OR IGNORE INTO tracking_events(event_id,subject,fact,event,objective,site,account,channel,at) VALUES(?,?,?,?,?,?,?,?,?)",
                  (eid, subject, fact, ev, obj, site_id, account_id, channel, time.time()))
        if n != 1: out.update(duplicate=True, reason="already recorded (refresh / replay / delayed callback / second channel)"); return out
    out.update(fire=True, reason="ok")
    return out

def tracked(subject=None):
    db.x(TRACK_SCHEMA)
    rows = db.q("SELECT * FROM tracking_events" + (" WHERE subject=?" if subject else "") + " ORDER BY at", ((subject,) if subject else ()))
    return [dict(r) for r in rows or []]

WATCH_EVIDENCE = ("player_progress", "provider_view_report")
def watched(evidence: dict) -> bool:
    """Watched content needs player progress (or the host's view report) for the actual media; browser dwell time is never 'watched'."""
    ev = evidence or {}
    return ev.get("source") in WATCH_EVIDENCE and float(ev.get("percent") or 0) > 0

# ------------------------------------------------------------------------------------------------------------------------------ 3. pages
PAGE_STATES = ("draft", "preview", "reviewed_package", "approved_publication", "submitted_deployment", "publicly_reachable", "domain_bound", "rolled_back")
PAGE_TRANSITIONS = {
    None: ("draft",), "draft": ("preview",), "preview": ("draft", "reviewed_package", "preview"),
    "reviewed_package": ("approved_publication", "draft", "preview"), "approved_publication": ("submitted_deployment", "rolled_back"),
    "submitted_deployment": ("publicly_reachable", "rolled_back"), "publicly_reachable": ("domain_bound", "rolled_back", "submitted_deployment"),
    "domain_bound": ("rolled_back", "submitted_deployment"), "rolled_back": ("draft", "preview", "submitted_deployment"),
}
INDEXABLE = ("publicly_reachable", "domain_bound")

def is_local_url(url) -> bool:
    """True for a URL a visitor on the internet cannot reach: localhost, *.localhost/.test/.local, loopback/private/link-local IPs, no host."""
    try: h = (urlparse(str(url or "")).hostname or "").lower()
    except ValueError: return True
    if not h or h == "localhost" or h.endswith((".localhost", ".test", ".local", ".internal", ".invalid")): return True
    try: ip = ipaddress.ip_address(h)
    except ValueError: return False
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified

def page_evidence_problem(to, ev: dict) -> str | None:
    ev = ev or {}
    if to == "reviewed_package" and not ev.get("qa_score") and not ev.get("reviewed_by"): return "a reviewed package needs the QA result or the reviewer"
    if to == "approved_publication" and not ev.get("approval_id"): return "publication needs the approval id"
    if to == "submitted_deployment" and not ev.get("deployment_id"): return "a deployment needs the deployment id the host returned"
    if to == "publicly_reachable":
        if is_local_url(ev.get("url")): return "a local / private link is not proof the public page exists"
        if not str(ev.get("url") or "").startswith("https://") or ev.get("status") != 200 or ev.get("checked_by") != "external_readback":
            return "public reachability needs an external https readback (status 200) of the live URL"
    if to == "domain_bound":
        if is_local_url(ev.get("url")) or not ev.get("dns_ok") or not ev.get("tls_ok"): return "a domain binding needs DNS and TLS readback for the public domain"
    if to == "rolled_back" and not ev.get("to_version") and ev.get("to_version") != 0: return "a rollback needs the version it rolled back to"
    return None

def page_transition(meta: dict, to, evidence=None, *, by="system", now=None) -> dict:
    """Move a page's lifecycle inside its own meta dict (the caller persists it). Raises IllegalTransition / MissingEvidence."""
    if to not in PAGE_STATES: raise JourneyError(f"unknown page state {to!r}")
    lc = meta.setdefault("lifecycle", {"state": None, "history": []}); frm = lc.get("state")
    if to not in PAGE_TRANSITIONS.get(frm, ()): raise IllegalTransition(f"page: {frm or 'new'} -> {to} is not an allowed transition")
    why = page_evidence_problem(to, evidence)
    if why: raise MissingEvidence(why)
    lc["state"] = to; lc["history"] = (lc.get("history") or []) + [{"from": frm, "to": to, "evidence": dict(evidence or {}), "by": by, "at": now or time.time()}]
    lc["indexable"] = to in INDEXABLE
    return lc

def record_approved_publication(meta: dict, *, qa_score, approval_id, by="system") -> dict:
    """Walk a page's lifecycle to approved_publication with real evidence (QA result, approval id), idempotently, for pages
    published on this app's own hosted link. It never goes further: submitted_deployment needs a host deployment id and
    publicly_reachable needs an external https readback, which a local hosted link is not."""
    lc = meta.get("lifecycle") or {}
    path = {None: ("draft", "preview", "reviewed_package", "approved_publication"), "draft": ("preview", "reviewed_package", "approved_publication"),
            "preview": ("reviewed_package", "approved_publication"), "reviewed_package": ("approved_publication",),
            "rolled_back": ("preview", "reviewed_package", "approved_publication")}.get(lc.get("state"), ())
    ev = {"draft": {}, "preview": {}, "reviewed_package": {"qa_score": qa_score, "reviewed_by": by}, "approved_publication": {"approval_id": approval_id}}
    for to in path: page_transition(meta, to, ev[to], by=by)
    return meta.get("lifecycle") or {}

def robots_for(meta: dict) -> str:
    """noindex unless the page is evidenced public (preview noindex is a safeguard and stays)."""
    return "all" if ((meta or {}).get("lifecycle") or {}).get("state") in INDEXABLE else "noindex"
