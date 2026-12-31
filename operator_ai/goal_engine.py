"""Closed-loop goal engine (addendum section 19): outcome-oriented goals with their own judgement, persisted versioned plans and
durable follow-through. Built on the existing orchestrator (goals.py): every plan version runs as one goal run there, so claims,
unknown-outcome holds, pause/cancel, budgets, the background ticker and typed chat progress (task_events) are the same machinery.

GOAL  intake(user, body): desired outcome, success criteria, scope, business context, deadline, resources, constraints. The engine
      then reads the member's authorised, corrected memory (member_memory: live rows only, superseded/deleted never return) and the
      current system/account state through an adapter (goal_adapters), and classifies everything it knows as a FACT with a class:
      measured (observed now), member_reported (the member told us), member_instruction (a rule/limit the member set), source_method
      (a taught method the plan uses), forecast (a calculated expectation, never a promise) or hypothesis (an untested assumption).
      A conflict or a missing decisive item becomes ONE small question (the smallest that unblocks planning); nothing already answered
      by context is asked. A vague aspiration gets bounded default criteria and authority "none": it never licenses external activity.
      OUTCOMES: inbound qualification and the webinar funnel (here) plus one outcome per job in goal_jobs.py (ads launch, follow-ups,
      onboarding roadmap, accountability, fulfilment, reporting). A goal is classified to ONE of them; a job with no plan here (a VSL,
      organic content) is refused at intake as NotBuilt before any row exists. It is never run on another job's plan. While a
      question is open the view carries the question with how to answer it and a labelled DRAFT of the plan (no version, no run).

PLAN  versioned, persisted (ge_plans) and executable: steps with dependencies, responsible agent, artifacts, prerequisite checks,
      acceptance contract, verification method, boundary (autonomous / plan_approval / item_approval), effect class and risk; plus
      strategy (chosen + rejected with one-line tradeoffs, never chain-of-thought), cost envelope (exact Decimal strings, spend-gate
      state from ai_ledger, no spending authority), risks, approval boundaries, stop conditions, limits and the BINDING (accounts and
      generations, recipient set, price, channels, external actions). Every step carries `cites`: chunk ids from the knowledge pack
      (plan.knowledge names the pack; with no pack it says so and cites stay empty). scope_hash = hash(binding). A new version whose scope_hash
      differs from the approved one needs a new approval; an unchanged scope may carry an unexpired approval. Approving a plan
      covers internal work and prepared drafts only: it never sends, publishes or spends (those keep their own approval cards).

RUN   safe reversible work (inspect, calculate, draft, validate, prepare artifacts, reconcile) runs autonomously. Each step is verified
      against its acceptance contract; a tool that "worked" with the wrong business result raises goals.Blocked (the branch stops,
      independent work continues, the goal is never called complete). Every external write goes through the effect ledger (ge_effects):
      intent recorded first, then the write, then a read-back. An ambiguous write is 'unknown' and is never repeated; it is settled by
      read-back or by the owner. Account drift (a reconnect, a different login) blocks the step and queues a new plan version.

FOLLOW-THROUGH authenticated events (HMAC-signed, replay window, deduplicated by event id) and scheduled checks (ge_checks) move
      the goal on for days without an open chat or viewer; goals.tick() calls tick() here for expiry, approval expiry, due checks and
      deferred replans. Restart reconciles observations; it never replays an effect. Monitoring may prepare an adaptation but never
      grants new publication or spending authority.

Everything is scoped to the bound workspace (tenant column + the workspace database) and, for non-owners, to the member who made the
goal. Nothing here sends, publishes, books, charges or calls a paid provider. Money is Decimal with explicit currency and rounding."""
from __future__ import annotations
from . import plurals as _pl
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import contextvars, hashlib, hmac, html as _html, json, re, secrets, threading, time
import datetime as dt
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
from . import db, goals, goal_adapters as GA, goal_jobs as GJ
from .cliptext import preview as _preview

# ------------------------------------------------------------------------------------------------------------------- constants
STATUSES = ("needs_input", "executing", "awaiting_approval", "waiting", "paused", "completed", "incomplete", "partial", "cancelled", "expired", "failed")
FINAL = ("completed", "cancelled", "expired", "failed")
_WORK = {"executing", "awaiting_approval", "waiting", "needs_input"}
TRANSITIONS = {
    None: {"needs_input", "executing", "incomplete"},   # incomplete: no strategy fits the resources at intake (say so, don't raise)
    "needs_input": {"needs_input", "executing", "incomplete", "paused", "cancelled", "expired"},   # Launch FINAL A-7: an answer can still leave no feasible strategy
    "executing": _WORK | {"paused", "completed", "incomplete", "partial", "cancelled", "expired", "failed"},
    "awaiting_approval": _WORK | {"paused", "completed", "incomplete", "partial", "cancelled", "expired", "failed"},
    "waiting": _WORK | {"paused", "completed", "incomplete", "partial", "cancelled", "expired", "failed"},
    "paused": {"executing", "awaiting_approval", "waiting", "needs_input", "incomplete", "partial", "cancelled", "expired"},
    "incomplete": {"executing", "needs_input", "paused", "cancelled", "expired"},       # a replan from evidence may continue the goal; B-06d: pausable
    "partial": {"executing", "needs_input", "paused", "cancelled", "expired", "completed", "incomplete"},
    "completed": set(), "cancelled": set(), "expired": set(), "failed": set(),
}
PLAN_STATES = ("proposed", "approved", "superseded", "finished")
_PLAIN_STATUS = {"needs_input": "Needs your input", "awaiting_approval": "Needs your approval", "executing": "Working on it", "waiting": "Following up", "incomplete": "Not reached"}
ENDED_WORDS = {"completed": "finished (all its checks were met)", "cancelled": "been cancelled", "expired": "reached its time limit", "failed": "stopped after an error"}
FACT_CLASSES = ("measured", "member_reported", "member_instruction", "source_method", "forecast", "hypothesis")
OUTCOMES = {"inbound_qualification": "Consented inbound enquiry qualification and appointment preparation",
            "webinar_funnel": "Audience-appropriate webinar funnel and fulfilment plan", **GJ.OUTCOMES}   # one outcome + plan per job (goal_jobs.py)
BOUNDARIES = ("autonomous", "plan_approval", "item_approval")
EFFECT_STATES = ("submitted", "accepted", "completed", "unknown", "absent")
DEFAULT_LIMITS = {"max_days": 14, "max_steps": 80, "max_retries": 3, "approval_ttl_h": 72, "max_versions": 8, "reply_window_h": 48,
                  "check_every_s": 900, "max_events": 500, "stale_availability_s": 900}
MAX_ACTIVE_GOALS = 10
REPLAY_WINDOW = 300
QUIET = (21, 8)
USD_Q = Decimal("0.000001")
CENT = Decimal("0.01")

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS ge_goals(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, member TEXT NOT NULL, role TEXT, title TEXT, outcome TEXT,
       status TEXT, intake TEXT, facts TEXT, questions TEXT, decisions TEXT, version INTEGER DEFAULT 0, approval TEXT, adapter TEXT, secret TEXT,
       deadline REAL, expires REAL, limits TEXT, evaluation TEXT, pending_replan TEXT, why TEXT, created REAL, updated REAL, finished REAL)""",
    """CREATE TABLE IF NOT EXISTS ge_plans(goal_id TEXT NOT NULL, version INTEGER NOT NULL, tenant TEXT NOT NULL, state TEXT, plan TEXT, plan_hash TEXT,
       scope_hash TEXT, reason TEXT, run_id TEXT, created REAL, PRIMARY KEY(goal_id, version))""",
    """CREATE TABLE IF NOT EXISTS ge_effects(key TEXT PRIMARY KEY, goal_id TEXT NOT NULL, tenant TEXT NOT NULL, kind TEXT, target TEXT, state TEXT,
       payload_hash TEXT, version INTEGER, step TEXT, ref TEXT, evidence TEXT, at REAL, updated REAL)""",
    """CREATE TABLE IF NOT EXISTS ge_events(tenant TEXT NOT NULL, goal_id TEXT NOT NULL, event_id TEXT NOT NULL, kind TEXT, source TEXT, data TEXT,
       received REAL, processed REAL, outcome TEXT, PRIMARY KEY(tenant, goal_id, event_id))""",
    """CREATE TABLE IF NOT EXISTS ge_items(goal_id TEXT NOT NULL, key TEXT NOT NULL, kind TEXT, data TEXT, updated REAL, PRIMARY KEY(goal_id, key))""",
    """CREATE TABLE IF NOT EXISTS ge_checks(id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, tenant TEXT NOT NULL, kind TEXT, due REAL,
       what TEXT, state TEXT, created REAL)""",
    "CREATE INDEX IF NOT EXISTS ge_goals_tm ON ge_goals(tenant, member, status)",
    "CREATE INDEX IF NOT EXISTS ge_checks_due ON ge_checks(state, due)",
    """CREATE TABLE IF NOT EXISTS ge_chat_intake(tenant TEXT NOT NULL, thread TEXT NOT NULL, member TEXT NOT NULL, body TEXT, created REAL,
       PRIMARY KEY(tenant, thread, member))""",   # A4: a chat outcome missing its deadline or its measurable target waits here for the member's answer
]
_READY: set = set(); _RL = threading.Lock()
_CLOCK = contextvars.ContextVar("goal_engine_now", default=None)


class GoalError(ValueError): """Bad input (400)."""
class NotFound(LookupError): """No such goal for this caller in this workspace (404; never says whether it exists elsewhere)."""
class TransitionError(Exception): """The goal / plan is not in a state that allows this (409)."""
class NotBuilt(GoalError): """The job named in the goal has no plan in the engine: refused at intake, nothing started (422). Never run on another job's plan."""


def now() -> float:
    v = _CLOCK.get()
    return float(v) if v is not None else time.time()

def init():
    p = str(db.path())
    if db.prepared(_READY, "ge_chat_intake"): return   # the newest table, so a restored older database gets it too
    with _RL:
        if db.prepared(_READY, "ge_chat_intake"): return
        for s in SCHEMA: db.x(s)
        goals._ensure()
        _READY.add(p)

def tenant_key():
    try:
        from . import tenancy
        return (tenancy.current() or {}).get("id") or "owner"
    except Exception: _sw.note("goal_engine.tenant_key"); return "owner"

def _j(v, d=None):
    try: return json.loads(v) if v else (d if d is not None else {})
    except Exception: return d if d is not None else {}
def _dump(v): return json.dumps(v, default=str, sort_keys=True)
def _h(v) -> str: return hashlib.sha256(_dump(v).encode()).hexdigest()[:24]
def _who(user): return str((user or {}).get("username") or "")
def _is_owner(user): return (user or {}).get("role") == "owner"

def money(v) -> Decimal | None:
    """Exact Decimal to the cent (ROUND_HALF_EVEN), or None. Floats go through str() first; never accumulated as floats."""
    if v is None or isinstance(v, bool): return None
    try: d = Decimal(str(v).strip().replace(",", "").lstrip("£$€"))
    except (InvalidOperation, ValueError): _sw.note("goal_engine.money"); return None
    return d.quantize(CENT, rounding=ROUND_HALF_EVEN) if d.is_finite() else None


# ------------------------------------------------------------------------------------------------------------------- progress (task_events)
def _emit(g, kind, summary, key, **kw):
    """Typed progress on the goal's one task stream (task id goal:<goal id>, shared with the orchestrator's own step events)."""
    try:
        from . import task_events as te
        return te.safe_emit(kind, task_id=f"goal:{g['id']}", member=g["member"], summary=summary, source="goal_engine",
                            title=_preview(g.get("title") or "", 120) or None, dedupe=f"ge:{g['id']}:{key}", **kw)
    except Exception: _sw.note("goal_engine._emit"); return None


# ------------------------------------------------------------------------------------------------------------------- rows + scoping
def _goal(gid):
    init()
    r = db.q("SELECT * FROM ge_goals WHERE id=? AND tenant=?", (str(gid), tenant_key()), one=True)
    if not r: raise NotFound("Not found")
    return dict(r)

def _goal_for(user, gid):
    g = _goal(gid)
    if not _is_owner(user) and g["member"] != _who(user): raise NotFound("Not found")
    return g

def _set(gid, **f):
    f["updated"] = now()
    for k in ("intake", "facts", "questions", "decisions", "approval", "limits", "evaluation", "pending_replan"):
        if k in f and not isinstance(f[k], (str, type(None))): f[k] = _dump(f[k])
    db.x("UPDATE ge_goals SET " + ", ".join(f"{k}=?" for k in f) + " WHERE id=? AND tenant=?", (*f.values(), gid, tenant_key()))

def _status(gid, to, why=None):
    g = _goal(gid); frm = g["status"]
    if to == frm and to not in ("executing", "waiting", "awaiting_approval", "needs_input", "paused"): return g
    if to != frm and to not in TRANSITIONS.get(frm, set()): raise TransitionError(f"goal {gid}: {frm} -> {to} is not an allowed transition")
    f = {"status": to}
    if why is not None: f["why"] = str(why)[:400]
    if to in FINAL: f["finished"] = now()
    _set(gid, **f)
    return _goal(gid)

def _plan(gid, version):
    r = db.q("SELECT * FROM ge_plans WHERE goal_id=? AND version=? AND tenant=?", (gid, int(version), tenant_key()), one=True)
    if not r: raise NotFound("Not found")
    r = dict(r); r["plan"] = _j(r["plan"]); return r

def _item(gid, key):
    r = db.q("SELECT data FROM ge_items WHERE goal_id=? AND key=?", (gid, key), one=True)
    return _j(r["data"], None) if r else None

def _put(gid, key, kind, data):
    db.x("INSERT INTO ge_items(goal_id,key,kind,data,updated) VALUES(?,?,?,?,?) ON CONFLICT(goal_id,key) DO UPDATE SET kind=excluded.kind, data=excluded.data, updated=excluded.updated",
         (gid, key, kind, _dump(data), now()))

def _items(gid, kind):
    return {r["key"]: _j(r["data"], None) for r in db.q("SELECT key, data FROM ge_items WHERE goal_id=? AND kind=? ORDER BY key", (gid, kind))}

def _user_of(g): return {"username": g["member"], "role": g.get("role") or "owner"}


# ------------------------------------------------------------------------------------------------------------------- facts
def _fact(key, value, cls, source, note="", controlled=False, prov=None):
    assert cls in FACT_CLASSES, cls
    return {"key": key, "value": value, "class": cls, "source": source, "note": note, "controlled": bool(controlled), "provenance": prov or {}, "at": now()}

R_PRICE = re.compile(r"(?:price|cost|charge|fee|costs|is)\b[^.\n]{0,40}?([£$€]|\b(?:GBP|USD|EUR)\s)\s?(\d{1,6}(?:\.\d{1,2})?)|([£$€])\s?(\d{1,6}(?:\.\d{1,2})?)", re.I)
SYM = {"GBP": "£", "USD": "$", "EUR": "€"}
R_NO_SMS = re.compile(r"\b(?:never|don'?t|do not|no)\b[^.\n]{0,20}\b(?:text|sms|texting)\b", re.I)
R_NO_ADS = re.compile(r"\b(?:no|never|don'?t|do not|not)\b[^.\n]{0,20}\b(?:paid ads?|ads|advertising|ad spend)\b", re.I)
R_QUIET = re.compile(r"\b(?:after|past)\s+(\d{1,2})\s*(pm|am)?\b", re.I)
R_QUAL = re.compile(r"\b(?:qualif\w*|enquir\w*|inquir\w*|appointments?|assessments?|consultations?|bookings?|book(?:ed)? (?:in|(?:\w+ ){0,2}(?:calls?|sessions?))|(?:discovery|sales|intro) calls?|crm|inbound leads?)\b", re.I)
R_WEB = re.compile(r"\b(?:webinars?|workshops?|masterclass(?:es)?|online class(?:es)?|live class(?:es)?|info(?:rmation)? sessions?)\b", re.I)
R_QUAL_STRONG = re.compile(r"\b(?:qualif\w*|enquir\w*|inquir\w*|inbound leads?)\b", re.I)   # names the qualification job itself; "bookings", "calls", "crm" alone are also how other jobs describe their result
R_QUAL_JOB = re.compile(r"\b(?:pre-?)?qualif(?:y|ies|ying|ications?)\b", re.I)   # the job as a verb / noun. "enquiries", "people who enquired", "qualified leads" also say WHO another job is for
R_VAGUE = re.compile(r"^\s*(?:grow|more|better|increase|improve|get more|boost|scale)\b", re.I)

def _memory(member):
    try:
        from . import member_memory as mm
        rows = mm.list_(member, list(mm.ABOUT), 200); rules = {r["id"] for r in mm.constraints(member, 20)}
    except Exception:
        return [], []
    facts, raw = [], []
    for r in rows:
        cls = "member_instruction" if (r["id"] in rules or r["kind"] in ("preference",)) else "member_reported"
        prov = {"memory_id": r["id"], "version": (r.get("provenance") or {}).get("version"), "source": r.get("source")}
        facts.append(_fact(f"memory.{r['kind']}.{r['id']}", r["text"], cls, "member_memory", controlled=False, prov=prov)); raw.append(r)
    return facts, raw

def _classify(text, hint=None):
    """-> (outcome, None) | (None, [candidate outcomes]) when the goal names several jobs | (None, "none") when it names none.
    Raises NotBuilt when the only job it names has no plan here. Each job gets its OWN plan: an ads, follow-up, onboarding, accountability,
    fulfilment or reporting goal is never planned as qualification because it mentions bookings or calls (review of cdf49f73, item 1)."""
    if hint in OUTCOMES: return hint, None
    if hint in GJ.NOT_BUILT: raise NotBuilt(GJ.not_built_message([hint]))
    t = text or ""
    jobs = GJ.match(t); found = list(jobs)
    if R_WEB.search(t): found.append("webinar_funnel")
    # A named job keeps its own outcome (Linux review of b789e869, item 1): "follow up people who enquired" is follow-ups and "weekly report
    # of enquiries" is reporting. Beside a named job only the qualification job's own word ("qualify", "qualification") adds it.
    if R_QUAL_JOB.search(t) or ((R_QUAL_STRONG.search(t) or R_QUAL.search(t)) and not jobs): found.append("inbound_qualification")
    if {"webinar_funnel", "inbound_qualification"} & set(found):   # those two plans carry their own follow-through and evaluation
        found = [f for f in found if f not in ("followup_lifecycle", "reporting")]
    built = [f for f in found if f in OUTCOMES]
    if len(built) == 1: return built[0], None
    if len(built) > 1: return None, built
    if found: raise NotBuilt(GJ.not_built_message([f for f in found if f in GJ.NOT_BUILT]))
    return None, "none"

def not_built_in(text):
    """Jobs named in the goal text that have no plan here (reported on the plan when another, built job is taken on)."""
    return [GJ.NOT_BUILT[k][0] for k in GJ.match(text or "") if k in GJ.NOT_BUILT]

def _criteria(outcome, intake):
    """Member criteria (kept exactly) + the outcome's honest defaults. A vague aspiration gets defaults only, never more authority."""
    out = []
    for c in intake.get("success_criteria") or []:
        if isinstance(c, dict) and c.get("metric"):
            t = c.get("target")
            out.append({"id": f"m_{c['metric']}", "metric": str(c["metric"]), "op": c.get("op") or ">=", "target": t, "text": str(c.get("text") or f"{c['metric']} {c.get('op') or '>='} {t}"), "source": "member"})
        elif isinstance(c, str) and c.strip():
            m = re.search(r"(\d{1,4})\s+(?:confirmed\s+|booked\s+|provider[- ]confirmed\s+)?(?:assessments?|bookings?|appointments?|calls?)", c, re.I)
            if m and outcome == "inbound_qualification":
                out.append({"id": "m_confirmed_bookings", "metric": "confirmed_bookings", "op": ">=", "target": int(m.group(1)), "text": c.strip()[:200], "source": "member"})
            else:
                out.append({"id": f"m_text_{len(out)}", "metric": "unmeasured", "op": "note", "target": None, "text": c.strip()[:200], "source": "member",
                            "note": "kept as written; not machine-checkable, so it is reported, never assumed met"})
    if outcome == "inbound_qualification":
        out += [{"id": "d_settled", "metric": "enquiries_settled", "op": "all", "target": None, "source": "default",
                 "text": "every consented enquiry is qualified (with times prepared, or an owner callback), ruled out, or handed to a person"},
                {"id": "d_no_false_bookings", "metric": "false_confirmations", "op": "==", "target": 0, "source": "default",
                 "text": "nothing counts as booked without the calendar provider's signed confirmation"}]
    elif outcome == "webinar_funnel":
        out += [{"id": "d_artifacts", "metric": "artifacts_validated", "op": "all", "target": None, "source": "default", "text": "registration, confirmation, deck, calendar file and replay page exist and pass validation"},
                {"id": "d_timing", "metric": "event_timing_valid", "op": "all", "target": None, "source": "default", "text": "event time is real in its time zone, in the future and before the deadline"},
                {"id": "d_entitlements", "metric": "entitlements_consistent", "op": "all", "target": None, "source": "default", "text": "prices, deposits, seats and replay access add up"},
                {"id": "d_lifecycle", "metric": "lifecycle_prepared_suppressed", "op": "all", "target": None, "source": "default", "text": "lifecycle messages are prepared, suppressed and waiting for approval"},
                {"id": "d_no_broadcast_claim", "metric": "broadcast_claimed", "op": "==", "target": False, "source": "default", "text": "no claim that a webinar was broadcast or attended"}]
    elif outcome in GJ.OUTCOMES:
        out += GJ.criteria(outcome)
    return out

# ------------------------------------------------------------------ Launch FINAL A-7: read a date/time the member already gave
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_WDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_TZ_WORDS = {"uk": "Europe/London", "london": "Europe/London", "gmt": "Europe/London", "bst": "Europe/London", "british": "Europe/London"}

def extract_event_start(text, tz=None, now_ts=None):
    """An ISO event start from free text, or None when no explicit day AND time is there (never invented). Accepts
    '2026-11-19 19:00 Europe/London', '2026-11-19T19:00', 'Thursday 19 November 2026, 7pm', '19 Nov 7:30pm', 'next Thursday 7pm UK'.
    With a known zone the result carries its UTC offset for that date (DST-correct); otherwise it is naive and resolved later."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    t = str(text or ""); low = t.lower()
    zname = None
    m = re.search(r"\b([A-Z][A-Za-z_]+/[A-Z][A-Za-z_]+(?:/[A-Za-z_]+)?)\b", t)
    if m:
        try: ZoneInfo(m.group(1)); zname = m.group(1)
        except Exception: _sw.note("goal_engine.extract_event_start")
    if not zname:
        w = re.search(r"\b(" + "|".join(_TZ_WORDS) + r")\b", low)
        if w: zname = _TZ_WORDS[w.group(1)]
    zone_for_rel = zname or tz or "Europe/London"
    day = None; hh = mm = None
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})(?:[ t](\d{1,2}):(\d{2}))?", low)
    if m:
        day = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if m.group(4): hh, mm = int(m.group(4)), int(m.group(5))
    if day is None:
        m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(\d{4}))?", low)             or re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", low)
        if m:
            a, b, y = m.group(1), m.group(2), m.group(3)
            d, mon = (int(a), _MONTHS[b]) if a.isdigit() else (int(b), _MONTHS[a])
            today = _dt.datetime.fromtimestamp(now_ts or now(), ZoneInfo(zone_for_rel)).date()
            yr = int(y) if y else today.year
            try:
                day = _dt.date(yr, mon, d)
                if not y and day < today: day = _dt.date(yr + 1, mon, d)
            except ValueError: day = None
    if day is None:
        m = re.search(r"\b(tomorrow|(next\s+|this\s+)?(" + "|".join(_WDAYS) + r"))\b", low)
        if m:
            today = _dt.datetime.fromtimestamp(now_ts or now(), ZoneInfo(zone_for_rel)).date()
            if m.group(1) == "tomorrow": day = today + _dt.timedelta(days=1)
            else:
                ahead = (_WDAYS.index(m.group(3)) - today.weekday()) % 7 or 7
                day = today + _dt.timedelta(days=ahead)
    if hh is None:
        m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b", low)
        if m: hh, mm = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0), int(m.group(2) or 0)
        else:
            m = re.search(r"\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)\b", low)
            if m: hh, mm = int(m.group(1)), int(m.group(2))
    if day is None or hh is None or not (0 <= hh <= 23 and 0 <= (mm or 0) <= 59): return None
    naive = _dt.datetime(day.year, day.month, day.day, hh, mm or 0)
    if zname:
        try:
            from . import booking_state as B
            return B.resolve_local(naive, B.zone(zname), None).isoformat()
        except Exception: return naive.replace(tzinfo=ZoneInfo(zname)).isoformat()
    return naive.isoformat(timespec="minutes")

def _assess(g):
    """Facts + the smallest necessary question (or none). Reads memory and the adapter fresh every time (never a cached prompt)."""
    intake = _j(g["intake"]); dec = _j(g["decisions"]); a = GA.get(g["adapter"])
    st = a.inspect(); src = f"adapter:{a.name}"; ctl = bool(a.controlled)
    facts = []
    off = st.get("offer") or {}
    price = money(dec.get("price")) if dec.get("price") else money(off.get("price"))
    cur = off.get("currency") or intake.get("currency") or "GBP"
    for k, v in (("offer.name", off.get("name")), ("offer.price", str(money(off.get("price"))) if money(off.get("price")) is not None else None),
                 ("offer.currency", off.get("currency")), ("business.stage", (st.get("business") or {}).get("stage")), ("business.kind", (st.get("business") or {}).get("kind")),
                 ("calendar.connected", (st.get("calendar") or {}).get("connected")), ("crm.connected", (st.get("crm") or {}).get("connected")),
                 ("crm.login_required", (st.get("crm") or {}).get("login_required")), ("audience.warm_list", (st.get("audience") or {}).get("warm_list")),
                 ("audience.ad_budget", str(money((st.get("audience") or {}).get("ad_budget"))) if money((st.get("audience") or {}).get("ad_budget")) is not None else None),
                 ("staffing.hosts", (st.get("staffing") or {}).get("hosts")), ("staffing.moderators", (st.get("staffing") or {}).get("moderators")),
                 ("hosting.live_supported", (st.get("hosting") or {}).get("live_supported"))):
        if v is not None: facts.append(_fact(k, v, "measured", src, controlled=ctl))
    mem, raw = _memory(g["member"])
    facts += mem
    for c in intake.get("constraints") or []:
        facts.append(_fact("instruction.goal", str(c)[:200], "member_instruction", "goal intake"))
    questions = []
    outcome, why = _classify(intake.get("outcome", ""), intake.get("outcome_type") or dec.get("outcome"))
    if outcome is None:
        if isinstance(why, list):
            questions.append({"id": "q_outcome", "text": f"This asks for {({2: 'two', 3: 'three', 4: 'four'}).get(len(why), len(why))} different results. Which should I work on first? Pick one.",
                              "options": [{"id": k, "label": OUTCOMES[k]} for k in why], "why": "each result has its own plan; one goal runs one plan"})
        else:
            questions.append({"id": "q_outcome", "text": "Which result do you want me to work towards? Pick one.", "options": [{"id": k, "label": v} for k, v in OUTCOMES.items()],
                              "why": "the goal does not say what outcome to produce"})
    # conflict: a remembered price that disagrees with the measured offer record (and no decision yet)
    if "price" not in dec and money(off.get("price")) is not None:
        for r in raw:
            m = R_PRICE.search(r["text"] or "")
            if not m or not re.search(r"price|cost|charge|fee|£|\$|€", r["text"] or "", re.I): continue
            mv = money(m.group(2) or m.group(4))
            if mv is not None and mv != money(off.get("price")) and re.search(r"assess|session|course|offer|price|class|fee", r["text"], re.I):
                questions.append({"id": "q_price", "text": f"Your saved note says {cur} {mv}, but the offer record says {cur} {money(off.get('price'))}. Which price is current?",
                                  "options": [{"id": "offer_record", "label": f"{cur} {money(off.get('price'))} (offer record)"}, {"id": "my_note", "label": f"{cur} {mv} (my note)"}],
                                  "why": "two sources disagree on a number customers will see", "memory_id": r["id"], "values": {"offer_record": str(money(off.get('price'))), "my_note": str(mv)}})
                break
    if outcome == "inbound_qualification" and not off.get("name") and not dec.get("offer"):
        questions.append({"id": "q_offer", "text": "What do enquirers book with you (the service name)?", "options": [], "why": "no offer found in your records"})
    if outcome == "webinar_funnel" and not (dec.get("event_start") or (intake.get("resources") or {}).get("event_start")):
        found = extract_event_start(" ".join([str(intake.get("outcome") or "")] + [str(c) for c in intake.get("constraints") or []]), intake.get("timezone"))
        if found:   # A-7: the member already said when; don't ask again
            dec["event_start"] = found; dec["event_start_from"] = "goal text"
            try: _set(g["id"], decisions=dec)
            except Exception: _sw.note("goal_engine._assess")
    if outcome == "webinar_funnel" and not (dec.get("event_start") or (intake.get("resources") or {}).get("event_start")):
        ex = dt.datetime.fromtimestamp(now() + 14 * 86400, ZoneInfo("Europe/London")).strftime("%Y-%m-%d") + " 19:00 Europe/London"   # the example is always a future date (it is shown as a sample answer, never applied for the member)
        questions.append({"id": "q_event_start", "text": f"When should the session start? Type the date, time and time zone (for example '{ex}' or 'next Thursday 7pm UK').",
                          "options": [], "why": "the date is a business decision I won't invent", "example": ex})
    if outcome in GJ.OUTCOMES: questions += GJ.questions(outcome, intake, dec, g.get("member"))
    hyp, fc = [], []
    if outcome == "inbound_qualification":
        hyp.append(_fact("hypothesis.qualify_first", "Qualifying before offering times reduces unsuitable bookings", "hypothesis", "goal engine",
                         note="not measured here; checked later against no-show and not-a-fit counts"))
    if outcome == "webinar_funnel":
        wl = (st.get("audience") or {}).get("warm_list")
        if isinstance(wl, int) and wl > 0:
            lo = (Decimal(wl) * Decimal("0.10")).to_integral_value(); hi = (Decimal(wl) * Decimal("0.25")).to_integral_value()
            fc.append(_fact("forecast.registrations", f"{lo}-{hi}", "forecast", "goal engine", note=f"10-25% of a {wl}-person warm list; an expectation, not a promise"))
    facts += hyp + fc
    # standing rules the member set (memory constraints + goal constraints) shape the plan
    rules_text = " | ".join([f["value"] for f in facts if f["class"] == "member_instruction"])
    derived = {"no_sms": bool(R_NO_SMS.search(rules_text)), "no_ads": bool(R_NO_ADS.search(rules_text)), "price": str(price) if price is not None else None, "currency": cur}
    qh = R_QUIET.search(rules_text)
    if qh and re.search(r"message|text|email|contact|send", rules_text, re.I):
        h = int(qh.group(1)) % 12 + (12 if (qh.group(2) or "pm").lower() == "pm" else 0); derived["quiet"] = [h, QUIET[1]]
    return {"facts": facts, "questions": questions[:1], "all_questions": questions, "outcome": outcome, "snapshot": st, "derived": derived,
            "not_built": not_built_in(intake.get("outcome", "")) if outcome else []}


# ------------------------------------------------------------------------------------------------------------------- strategy + plan
def _strategy(outcome, st, derived, intake):
    cal = (st.get("calendar") or {}); aud = st.get("audience") or {}; staff = st.get("staffing") or {}; host = st.get("hosting") or {}
    if outcome == "inbound_qualification":
        cands = [{"id": "qualify_then_offer_times", "label": "Qualify consented enquiries, then prepare account-bound assessment times",
                  "feasible": bool(cal.get("connected")), "why": "needs a connected calendar" if not cal.get("connected") else "calendar connected: times come from the clinic's own availability"},
                 {"id": "qualify_then_owner_callback", "label": "Qualify consented enquiries, then hand qualified people to the owner for a call-back",
                  "feasible": True, "why": "works without a calendar; slower for the enquirer"},
                 {"id": "offer_times_without_qualifying", "label": "Offer times to every enquiry", "feasible": False,
                  "why": "rejected: you asked for qualification, and it would offer times to people who said they are not ready"}]
    elif outcome in GJ.OUTCOMES:
        cands = GJ.strategy_candidates(outcome, st, derived, intake)
    else:
        live_ok = bool(host.get("live_supported")) and int(staff.get("moderators") or 0) > 0
        budget = money(aud.get("ad_budget")) or Decimal("0.00")
        warm = int(aud.get("warm_list") or 0)
        cands = [{"id": "live_with_live_qa", "label": "Live webinar with live Q&A", "feasible": live_ok,
                  "why": ("no supported live hosting in this build" if not host.get("live_supported") else "") + ("; " if not host.get("live_supported") and not int(staff.get("moderators") or 0) else "")
                         + ("no confirmed moderator for live questions" if not int(staff.get("moderators") or 0) else "") if not live_ok else "host, moderator and live hosting available"},
                 {"id": "cold_paid_traffic", "label": "Cold audience from paid ads", "feasible": budget > 0 and not derived.get("no_ads"),
                  "why": "ad budget is " + str(budget) + (" and you ruled out paid ads" if derived.get("no_ads") else "") if not (budget > 0 and not derived.get("no_ads")) else "budget available"},
                 {"id": "warm_recorded_showing", "label": "Warm-audience session, recorded presentation shown at a set time, questions answered by email",
                  "feasible": warm > 0 and int(staff.get("hosts") or 0) > 0, "why": f"{warm} people on your own list; one host can prepare it; no live claims"},
                 {"id": "cold_recorded_organic", "label": "Cold-audience recorded session promoted organically", "feasible": int(staff.get("hosts") or 0) > 0,
                  "why": "slower to fill; used only when there is no warm list"}]
        if warm >= 50: cands.sort(key=lambda c: c["id"] != "warm_recorded_showing")
    pref = [c for c in cands if c["feasible"]]
    chosen = pref[0] if pref else None
    rejected = [{"id": c["id"], "label": c["label"], "why": c["why"]} for c in cands if c is not chosen]
    trade = [f"Chose '{chosen['label']}': {chosen['why']}."] if chosen else ["No feasible strategy with the current resources."]
    trade += [f"Not '{r['label']}': {r['why']}." for r in rejected[:3]]
    return {"chosen": chosen, "rejected": rejected, "tradeoffs": trade}

def S(sid, kind, agent, label, deps=(), *, boundary="autonomous", effect="none", artifacts=(), prereqs=(), acceptance="", verify="", risk="", optional=False):
    assert boundary in BOUNDARIES
    return {"id": sid, "kind": kind, "agent": agent, "label": label, "deps": list(deps), "boundary": boundary, "effect": effect, "artifacts": list(artifacts),
            "prereqs": list(prereqs), "acceptance": acceptance, "verify": verify or f"verify_{kind}", "risk": risk, "optional": optional}

def _steps(outcome, strat, st, intake):
    if outcome in GJ.OUTCOMES: return GJ.steps(outcome, S)
    if outcome == "inbound_qualification":
        pack = qualify_pack(st, (intake or {}).get("outcome"))
        slot_label = ("Prepare available assessment times from the clinic's own calendar" if pack["clinical"]
                      else f"Prepare available times from {pack['calendar']}")
        fallback = [] if (st.get("crm") or {}).get("connected") else [
            S("crm_browser", "browser_fallback", "builder", "No CRM integration: use your own computer's browser for it (you sign in; each write has its own approval)", ["mapping"], boundary="item_approval",
              effect="internal_record", artifacts=["computer session"], acceptance="your computer opens the approved site at sign-in; nothing is written; a missing address or runtime is reported, not faked",
              verify="session state read-back", risk="a browser can't bypass a missing permission or a blocked send")]
        return [
            S("inspect", "inspect", "researcher", "Inspect the offer, calendar and CRM as they are now", artifacts=["state snapshot"],
              acceptance="offer, CRM fields and calendar state read from the account (CRM sign-in handled by you if asked)", verify="snapshot read and bound to the planned accounts"),
            S("qualify", "qualify_design", "strategist", "Design qualification questions and routing (negatives, unanswered, opt-outs)", ["inspect"], artifacts=["qualification spec"],
              acceptance="every reply outcome has a route; 'not ready', 'not now', 'not me', 'do not contact' never route to qualified", verify="probe replies through the classifier"),
            S("mapping", "crm_mapping", "builder", "Map enquiry form fields to CRM fields", ["inspect", "qualify"], artifacts=["field mapping"],
              acceptance="email and consent map to real CRM fields (or a CRM change is proposed); no field mapped twice", verify="compare against the CRM fields read back"),
            *fallback,
            S("crm_fields", "crm_field", "builder", "Create missing CRM fields (only with your approval of this exact change)", ["mapping"], boundary="item_approval", effect="external_write",
              artifacts=["CRM field read-back"], acceptance="each approved field exists in the CRM read-back; an unclear write is held, never repeated", verify="CRM read-back",
              risk="external CRM change"),
            S("flow", "build_flow", "builder", "Build the qualification flow as a disabled draft", ["mapping"], effect="internal_record", artifacts=["automation flow (disabled draft)"],
              acceptance="flow validates with no unsupported nodes; it stays disabled and unreviewed", verify="flows.validate"),
            S("dry_run", "validate_flow", "reviewer", "Dry-run the flow for positive, negative, unanswered, unsure and opt-out replies", ["flow"], artifacts=["dry-run traces"],
              acceptance="each probe takes the expected path; opt-out stops; no-consent drafts nothing", verify="flows.simulate"),
            S("slots", "prepare_slots", "setter", slot_label, ["inspect"], effect="internal_record",
              prereqs=["calendar_connected"], artifacts=["account-bound free times"], acceptance="times are free on the bound calendar account and generation, in the future, not stale",
              verify="booking holds + fresh availability read", risk="offering times that are no longer free"),
            S("go_live", "await_go_live", "setter", "Ask you to review and switch on the flow (it stays off until you do)", ["dry_run"], boundary="plan_approval",
              acceptance="flow active only after your own publish and switch-on approvals; never switched on by the agent", verify="flows state read-back"),
            S("follow", "follow_updates", "followup", "Follow consented enquiries, replies and calendar updates", ["dry_run"], boundary="plan_approval", effect="internal_record",
              artifacts=["journey states", "slot-offer drafts (on approval)"], acceptance="each enquiry settled; bookings counted only from the provider's signed update",
              verify="journey + booking state read-back", risk="treating a self-report as a booking"),
            S("evaluate", "evaluate", "reporter", "Evaluate the goal against its success criteria", ["inspect", "qualify", "mapping", "crm_fields", "flow", "dry_run", "slots", "go_live", "follow"],
              acceptance="each criterion met / not met with evidence; remaining obligations listed", verify="criteria check"),
        ]
    steps = [
        S("inspect", "inspect", "researcher", "Inspect the business, audience, staff and assets as they are now", artifacts=["state snapshot"], acceptance="snapshot read", verify="snapshot read"),
        S("inventory", "inventory", "strategist", "Inventory the assets the funnel needs and what is missing", ["inspect"], artifacts=["asset inventory"],
          acceptance="every required asset is present or listed as missing; no proof is invented", verify="inventory complete"),
        S("schedule", "schedule", "strategist", "Fix the event time in its own time zone", ["inspect"], artifacts=["event time"],
          acceptance="local time exists and is unambiguous (DST), in the future, before the deadline", verify="zoneinfo resolution"),
        S("event", "build_event", "builder", "Create the event and its run of show for the chosen strategy", ["inventory", "schedule"], effect="internal_record", artifacts=["webinar event (scheduled, not run)"],
          acceptance="one event; variant and template match the strategy; nothing promised that resources can't deliver", verify="event read-back"),
        S("pages", "build_pages", "builder", "Create registration, confirmation, deck and calendar file", ["event"], artifacts=["register.html", "confirm.html", "deck.html", "event.ics"],
          acceptance="files exist and open", verify="files read back"),
        S("validate", "validate_artifacts", "reviewer", "Validate pages, links, timing and claims", ["pages"], artifacts=["validation report"],
          acceptance="forms, consent, links, ICS time, no live/broadcast/scarcity claims", verify="HTML + ICS checks"),
        S("replay", "replay", "builder", "Prepare the replay page (registrants only)", ["event"], artifacts=["replay.html"],
          acceptance="replay media opens, or the replay is honestly the slide presentation", verify="media check"),
        S("entitlements", "entitlements", "strategist", "Fulfilment and entitlement plan (seats, deposit, balance, replay access, refunds)", ["event"], artifacts=["entitlements"],
          acceptance="money adds up exactly; seats within capacity; deposit is never treated as full payment", verify="Decimal arithmetic"),
        S("lifecycle", "lifecycle", "followup", "Prepare lifecycle messages: suppressed, approval-gated, quiet hours", ["validate", "entitlements"], effect="internal_record",
          artifacts=["lifecycle rules", "automation flow (disabled draft)"], acceptance="nothing queued or sent; late registrants get no past-due burst; quiet hours respected; buyers and opt-outs suppressed",
          verify="schedule preview"),
    ]
    if (intake.get("resources") or {}).get("ai_copy"):
        steps.append(S("polish", "polish_copy", "copywriter", "Optional: AI copy polish (paid AI)", ["pages"], prereqs=["spend_gate"], optional=True,
                       acceptance="only with the spend ledger open and its own spend approval", verify="ai_ledger gate"))
    steps.append(S("publish", "publish_request", "builder", "Ask you to approve publishing these exact pages (nothing goes out until you do)", ["validate"], effect="internal_record", artifacts=["publish approval card"],
                   acceptance="the card is bound to a hash of the files; publishing happens only on your tap; an edit after approval is refused", verify="hash re-read at publish time"))
    steps.append(S("evaluate", "evaluate", "reporter", "Evaluate readiness against the success criteria", [s["id"] for s in steps], acceptance="criteria with evidence", verify="criteria check"))
    return steps

def cost_envelope(outcome, derived, member=None):
    """Exact amounts as Decimal strings. AI: rules planner, 0 tokens planned; the spend-gate state is read (never written) from ai_ledger.
    External spend: none, and the plan carries no spending authority."""
    from . import ai_ledger, config
    gate = None
    try: gate = ai_ledger.block_reason(purpose="goal_engine", tenant=tenant_key(), member=member)
    except Exception as e: gate = f"spend gate unreadable ({type(e).__name__})"
    est = ai_ledger.estimate(config.LLM_MODEL, 0, 0)
    est_d = (Decimal(str(est)) if est is not None else Decimal("0")).quantize(USD_Q, rounding=ROUND_HALF_EVEN)
    return {"ai": {"planned_tokens": 0, "estimate_usd": str(est_d), "currency": "USD", "rounding": "ROUND_HALF_EVEN to 0.000001",
                   "gate": "clear" if gate is None else "held", "gate_reason": gate,
                   "note": "this plan makes no paid AI call; an optional AI step would reserve through the spend ledger first and still need its own spend approval"},
            "external_spend": {"amount_minor": 0, "currency": derived.get("currency") or "GBP", "authority": "none",
                               "note": "no spending authority: approving this plan never authorises spend"},
            "reserved_usd": "0.000000"}

def _binding(outcome, a, st, derived, strat, intake, dec):
    s = a.stamps()
    b = {"outcome": outcome, "adapter": a.name, "calendar": s["calendar"], "crm": s["crm"], "price": derived.get("price"), "currency": derived.get("currency"),
         "strategy": (strat["chosen"] or {}).get("id")}
    if outcome == "inbound_qualification":
        b.update(recipients="consented enquiries from the assessment form", channels=["email"] if derived.get("no_sms") else ["email", "sms"],
                 external=["CRM field creation (own approval)", "slot-offer drafts (own approval)", "flow publish/switch-on (your approval in Flows)"])
    elif outcome in GJ.OUTCOMES:
        b.update(GJ.binding(outcome, intake, dec, derived))
    else:
        b.update(recipients="people who register for this event", channels=["email"] if derived.get("no_sms") else ["email", "sms"],
                 event_start=dec.get("event_start") or (intake.get("resources") or {}).get("event_start"),
                 external=["lifecycle flow publish/switch-on (your approval in Flows)"])
    return b

def build_plan(g, assess, reason):
    intake = _j(g["intake"]); dec = _j(g["decisions"]); a = GA.get(g["adapter"])
    st = assess["snapshot"]; outcome = assess["outcome"]; derived = assess["derived"]
    strat = _strategy(outcome, st, derived, intake)
    steps = _steps(outcome, strat, st, intake)
    knowledge = GJ.attach_citations(steps)   # every step cites chunk ids from the knowledge pack (or the plan says there is no pack)
    binding = _binding(outcome, a, st, derived, strat, intake, dec)
    lim = {**DEFAULT_LIMITS, **{k: v for k, v in (intake.get("limits") or {}).items() if k in DEFAULT_LIMITS}}
    plan = {"outcome": outcome, "outcome_label": OUTCOMES[outcome], "strategy": strat, "steps": steps,
            "success_criteria": _criteria(outcome, intake), "cost_envelope": cost_envelope(outcome, derived, g["member"]),
            "risks": [s["risk"] for s in steps if s["risk"]] + (["vague goal: bounded defaults, no external authority"] if R_VAGUE.search(intake.get("outcome") or "") and not intake.get("success_criteria") else []),
            "approval_boundaries": [{"step": s["id"], "boundary": s["boundary"], "covers": ("internal work and prepared drafts only" if s["boundary"] == "plan_approval" else "this exact change only")}
                                    for s in steps if s["boundary"] != "autonomous"]
                                   + [{"step": "*", "boundary": "never", "covers": "sending, publishing, booking or spending: each keeps its own approval card"}],
            "stop_conditions": ["you cancel or pause", "the goal expires", "an account changes (new plan version, new approval)", "an approval expires (re-approval)",
                                "a write outcome is unknown (held; never repeated)", f"step limit {lim['max_steps']}", f"deadline {intake.get('deadline') or 'none'}"],
            "limits": lim, "binding": binding, "facts_used": [f["key"] for f in assess["facts"]], "reason": reason,
            "authority": "internal work + drafts only" if (intake.get("success_criteria") or not R_VAGUE.search(intake.get("outcome") or "")) else "none beyond internal preparation (vague goal)",
            "adapter": GA.describe(a), "knowledge": knowledge}
    if assess.get("not_built"):
        plan["not_built"] = [f"{x}: not built in the goal engine, so it is NOT part of this plan and nothing was started for it" for x in assess["not_built"]]
        plan["risks"] = plan["risks"] + [f"the goal also names {x}, which this plan does not cover" for x in assess["not_built"]]
    return plan

def _draft_plan(g, assess):
    """While a question is open there is no plan VERSION (nothing runs), but the member still sees what will run once it is answered: the
    same build_plan output, labelled draft, every step 'planned', with the question it waits on. None when the outcome is not chosen yet."""
    if not assess.get("outcome"): return None
    try: p = build_plan(g, assess, "draft: waiting for your answer")
    except Exception: _sw.note("goal_engine._draft_plan"); return None
    q = assess["questions"][0]
    if not p["strategy"]["chosen"]: p["note"] = "no strategy fits the current resources: " + "; ".join(p["strategy"]["tradeoffs"])[:300]
    return {**p, "state": "draft_needs_input", "blocked_on": {"question": q["id"], "text": q["text"]},
            "draft_note": "Draft only: nothing runs until the open question is answered. The plan version is created then."}

def _scope_hash(plan):
    b = dict(plan["binding"]); return _h(b)

def _new_version(gid, reason, assess=None):
    """Persist plan version N+1, supersede the previous version's run (its effects stay in the ledger), carry an unexpired approval only
    when the scope is unchanged, and start the run (safe steps start working at once)."""
    g = _goal(gid)
    if g["status"] in FINAL: raise TransitionError("This goal has ended.")
    assess = assess or _assess(g)
    if assess["questions"]:
        _set(gid, facts=assess["facts"], questions=assess["questions"], outcome=assess["outcome"])
        dp = _draft_plan(g, assess)
        if dp: _put(gid, "plan_draft", "plan_draft", dp)
        else: db.x("DELETE FROM ge_items WHERE goal_id=? AND key='plan_draft'", (gid,))
        _status(gid, "needs_input", assess["questions"][0]["text"])
        _emit(g, "intervention_needed", "One question before I plan: " + assess["questions"][0]["text"], f"q:{assess['questions'][0]['id']}:{g['version']}", phase="waiting")
        return None
    lim = _j(g["limits"])
    if int(g["version"] or 0) >= int(lim.get("max_versions", DEFAULT_LIMITS["max_versions"])):
        _status(gid, "failed", "too many plan versions: stopped instead of looping"); return None
    plan = build_plan(g, assess, reason)
    if not plan["strategy"]["chosen"]:
        _set(gid, facts=assess["facts"]); _status(gid, "incomplete", "no feasible strategy with the current resources")
        _emit(g, "blocker", "No strategy fits the current resources: " + "; ".join(plan["strategy"]["tradeoffs"])[:200], f"nostrat:{g['version']}")
        return None
    v = int(g["version"] or 0) + 1; sh = _scope_hash(plan)
    old = db.q("SELECT * FROM ge_plans WHERE goal_id=? AND tenant=? ORDER BY version DESC LIMIT 1", (gid, tenant_key()), one=True)
    if old and old["run_id"]:
        goals.supersede(old["run_id"], by="goal_engine", why=f"plan v{v}: {reason}")
        db.x("UPDATE ge_plans SET state='superseded' WHERE goal_id=? AND version=? AND state IN ('proposed','approved')", (gid, old["version"]))
    ap = _j(g["approval"]) or {}
    carried = bool(ap.get("scope_hash") == sh and float(ap.get("expires") or 0) > now() and ap.get("binding") == plan["binding"])
    if carried: ap = {**ap, "version": v, "carried_from": ap.get("version")}
    tool_steps = [(s["agent"], f"ge_{s['kind']}", s["label"], [i for i, x in enumerate(plan["steps"]) if x["id"] in s["deps"]]) for s in plan["steps"]]
    ph = _h({"steps": plan["steps"], "binding": plan["binding"], "v": v})
    db.x("INSERT INTO ge_plans(goal_id,version,tenant,state,plan,plan_hash,scope_hash,reason,run_id,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (gid, v, tenant_key(), "approved" if carried else "proposed", _dump(plan), ph, sh, reason[:300], None, now()))
    thread = (_j(g["intake"]).get("business_context") or {}).get("thread")
    run = goals.start_planned(_user_of(g), f"{g['title']} (plan v{v})", tool_steps, goal_id=gid, plan_hash_=ph,
                              budget={"max_steps": plan["limits"]["max_steps"], "max_secs": int(plan["limits"]["max_days"]) * 86400, "active_secs": 3600},
                              thread_id=thread,
                              args=[{"gid": gid, "sid": s["id"], "v": v, "kind": s["kind"]} for s in plan["steps"]])
    db.x("UPDATE ge_plans SET run_id=? WHERE goal_id=? AND version=?", (run["id"], gid, v))
    _set(gid, version=v, facts=assess["facts"], questions=[], outcome=plan["outcome"], approval=ap if carried else (_j(g["approval"]) or None), pending_replan=None)
    _status(gid, "executing", reason)
    g = _goal(gid)
    _emit(g, "milestone", f"Plan v{v} ready ({plan['strategy']['chosen']['label']}). Safe preparation starts now; " +
          ("your earlier approval still covers it (same accounts, recipients, price and scope)." if carried else "steps that act for you wait for your plan approval."),
          f"plan:{v}", evidence={"version": v, "steps": len(plan["steps"])})
    if not carried and any(s["boundary"] == "plan_approval" for s in plan["steps"]):
        _emit(g, "approval_requested", f"Plan v{v} needs your approval before it acts for you (approval covers internal work and drafts; nothing is sent, published or spent).",
              f"approve:{v}", phase="waiting")
    return v


# ------------------------------------------------------------------------------------------------------------------- public API
def intake(user, body):
    """Start a goal. body: outcome (required), success_criteria, scope, business_context, deadline (ISO date/time or epoch), resources,
    constraints, limits, outcome_type (hint), adapter (a registered adapter name; default: this workspace's own state)."""
    init()
    if (user or {}).get("role") not in ("owner", "coach"): raise PermissionError("Goals act for the business, so they are for the owner or a coach.")
    if not isinstance(body, dict): raise GoalError("body must be an object")
    outcome = re.sub(r"\s+", " ", str(body.get("outcome") or body.get("goal") or "")).strip()[:500]
    if not outcome: raise GoalError("Describe the outcome you want.")
    hint = body.get("outcome_type")
    if hint not in (None, "") and hint not in OUTCOMES and hint not in GJ.NOT_BUILT:
        raise GoalError(f"Unknown outcome_type. Use one of: {', '.join(OUTCOMES)} (or leave it out and describe the outcome).")
    _classify(outcome, hint)   # a job with no plan here is refused NOW (NotBuilt), before any goal row exists
    n = db.q("SELECT COUNT(*) n FROM ge_goals WHERE tenant=? AND status NOT IN ('completed','cancelled','expired','failed')", (tenant_key(),), one=True)["n"]
    if n >= MAX_ACTIVE_GOALS: raise OverflowError(f"{n} goals are already open in this workspace (cap {MAX_ACTIVE_GOALS}). Cancel one first.")
    try: a = GA.get(body.get("adapter"))
    except KeyError as e: raise GoalError(str(e)) from None
    lim = {**DEFAULT_LIMITS, **{k: v for k, v in (body.get("limits") or {}).items() if k in DEFAULT_LIMITS and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}}
    deadline = _when(body.get("deadline"))
    t0 = now(); expires = min(t0 + float(lim["max_days"]) * 86400, (deadline + 86400) if deadline else float("inf"))
    keep = {k: body.get(k) for k in ("outcome", "success_criteria", "scope", "business_context", "deadline", "resources", "constraints", "outcome_type", "limits", "currency")}
    keep["outcome"] = outcome
    gid = "ge_" + secrets.token_hex(6)
    db.x("INSERT INTO ge_goals(id,tenant,member,role,title,outcome,status,intake,facts,questions,decisions,version,approval,adapter,secret,deadline,expires,limits,created,updated) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (gid, tenant_key(), _who(user), user.get("role"), _preview(outcome, 160), None, None, _dump(keep), "[]", "[]", "{}", 0, None, a.name, secrets.token_hex(24),
          deadline, expires, _dump(lim), t0, t0))
    db.audit(_who(user), "goal_intake", gid, outcome[:200])
    g = _goal(gid)
    _emit(g, "action_started", f"Goal received: \"{_preview(outcome, 140)}\". Reading your saved context and current accounts first.", "intake", phase="preparing", actor=_who(user))
    _new_version(gid, "initial plan")
    return view(user, gid, secret=True)

def _when(v):
    if v in (None, ""): return None
    if isinstance(v, (int, float)) and not isinstance(v, bool): return float(v)
    try:
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=ZoneInfo("Europe/London"))
        return d.timestamp()
    except ValueError: raise GoalError("deadline must be an ISO date/time") from None

def answer(user, gid, qid, choice=None, text=None):
    """The member answers the one open question. A price answer corrects memory (new version supersedes the stale row)."""
    g = _goal_for(user, gid)
    if g["status"] != "needs_input": raise TransitionError("There is no open question on this goal.")
    q = next((x for x in _j(g["questions"], []) if x["id"] == qid), None)
    if not q: raise GoalError("That question is not open.")
    dec = _j(g["decisions"])
    if qid == "q_outcome":
        if choice not in OUTCOMES: raise GoalError("Pick one of the offered outcomes.")
        dec["outcome"] = choice
    elif qid == "q_price":
        if choice not in ("offer_record", "my_note"): raise GoalError("Pick the offer record or your note.")
        val = q["values"][choice]; dec["price"] = val
        try:
            from . import member_memory as mm
            cur = (_j(g["facts"], []) and next((f["value"] for f in _j(g["facts"], []) if f["key"] == "offer.currency"), None)) or "GBP"
            mm.edit(g["member"], q["memory_id"], f"Our assessment price is {SYM.get(cur, cur + ' ')}{val} (corrected {time.strftime('%d %b %Y')})")
        except Exception: _sw.note("goal_engine.answer")
        if choice == "my_note": dec["stale_source"] = "offer record price differs from the member's correction: update the offer record"
    elif qid == "q_event_start":   # Launch FINAL A-7: store a real ISO start, never free text the scheduler can't read
        if not str(text or "").strip(): raise GoalError("Type your answer.")
        iso = extract_event_start(text, _j(g["intake"]).get("timezone"))
        if not iso: raise GoalError("I couldn't read a date and time there. Try '2026-11-19 19:00 Europe/London' or 'Thursday 19 November 2026, 7pm'.")
        dec["event_start"] = iso
    elif qid == "q_offer":
        if not str(text or "").strip(): raise GoalError("Type your answer.")
        dec["offer"] = str(text).strip()[:200]
    elif qid in ("q_client", "q_ads_budget"):
        err = GJ.answer(qid, text, dec, g.get("member"))
        if err: raise GoalError(err)
    dec.setdefault("log", []).append({"q": qid, "choice": choice, "text": (text or "")[:200], "by": _who(user), "at": now()})
    _set(gid, decisions=dec)
    _emit(g, "milestone", f"Thanks: recorded your answer ({q['text'][:80]}). Replanning with it.", f"ans:{qid}:{len(dec['log'])}", actor=_who(user))
    _new_version(gid, f"answer to {qid}")
    return view(user, gid)

def approve_plan(user, gid, version):
    """Owner approves exactly this plan version's scope (accounts + generations, recipients, price, channels). Rechecked now."""
    g = _goal_for(user, gid)
    if not _is_owner(user): raise PermissionError("Only the workspace owner can approve a plan.")
    if g["status"] in FINAL: raise TransitionError("This goal has ended.")
    p = _plan(gid, version)
    if int(version) != int(g["version"]) or p["state"] not in ("proposed", "approved"): raise TransitionError("Only the current plan version can be approved.")
    a = GA.get(g["adapter"]); b = p["plan"]["binding"]
    why = binding_drift(a, b, _j(g["decisions"]))
    if why:
        _set(gid, pending_replan={"reason": why, "at": now()})
        raise TransitionError(f"This plan can't be approved: {why}. A new plan version is being prepared for your review.")
    ttl = float(p["plan"]["limits"].get("approval_ttl_h", 72)) * 3600
    ap = {"version": int(version), "by": _who(user), "at": now(), "expires": now() + ttl, "scope_hash": p["scope_hash"], "binding": b,
          "covers": "internal work and prepared drafts for this plan version only; never sending, publishing, booking or spending"}
    _set(gid, approval=ap)
    db.x("UPDATE ge_plans SET state='approved' WHERE goal_id=? AND version=?", (gid, int(version)))
    db.audit(_who(user), "goal_plan_approved", gid, f"v{version} scope {p['scope_hash']}")
    if _goal(gid)["status"] == "awaiting_approval": _status(gid, "executing", f"plan v{version} approved")
    if p["run_id"]: goals.wake_run(p["run_id"])
    _emit(_goal(gid), "milestone", f"Plan v{version} approved by {_who(user)} until {time.strftime('%d %b %H:%M', time.localtime(ap['expires']))}. Steps that act for you can now proceed; sending, publishing and spending still need their own approvals.",
          f"approved:{version}:{int(ap['at'])}", actor=_who(user))
    return view(user, gid)

def _approved(g, p):
    ap = _j(g["approval"]) or {}
    if not ap or int(ap.get("version") or 0) != int(p["version"]) or ap.get("scope_hash") != p["scope_hash"]: return False, "not approved"
    if float(ap.get("expires") or 0) <= now(): return False, "approval expired"
    return True, None

def control(user, gid, action):
    g = _goal_for(user, gid)
    if action == "archive":   # v6 P1-16
        if g["status"] not in FINAL: raise TransitionError("Cancel this goal first, then archive it.")
        goals.archive(gid, user); return view(user, gid)
    if action not in ("pause", "resume", "cancel"): raise GoalError("action must be pause, resume or cancel")
    if g["status"] in FINAL: raise TransitionError(f"This goal has {ENDED_WORDS.get(g['status'], 'ended')}, so it can't be paused, resumed or cancelled. Nothing more runs.")
    p = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, g["version"]), one=True)
    rid = p["run_id"] if p else None; actor = {"username": _who(user), "role": "owner" if _is_owner(user) else "coach"}
    if action == "pause":
        if g["status"] == "paused": raise TransitionError("Already paused.")
        if rid:
            try: goals.control(rid, "pause", actor)
            except ValueError: _sw.note("goal_engine.control")
        _set(gid, why=g["status"]); _status(gid, "paused", g["status"])
        _emit(g, "blocker", f"Paused by {_who(user)}. Nothing more runs until it is resumed.", f"pause:{int(now())}", actor=_who(user))
    elif action == "resume":
        if g["status"] != "paused": raise TransitionError("Only a paused goal can be resumed.")
        if rid:
            try: goals.control(rid, "resume", actor)
            except ValueError: _sw.note("goal_engine.control")
        back = g.get("why") if g.get("why") in ("executing", "awaiting_approval", "waiting", "needs_input", "incomplete", "partial") else "executing"
        _status(gid, back, "resumed")
        _emit(g, "milestone", f"Resumed by {_who(user)}. Picking up from what is already recorded; nothing that acted is repeated.", f"resume:{int(now())}", actor=_who(user))
    else:
        if rid:
            try: goals.control(rid, "cancel", actor)
            except ValueError: _sw.note("goal_engine.control")
        undone = _cancel_internal(g, user)
        _status(gid, "cancelled", f"cancelled by {_who(user)}")
        eff = effects(gid)
        sub = [e for e in eff if e["state"] in ("submitted", "unknown")]; ok = [e for e in eff if e["state"] in ("completed", "accepted")]
        _emit(g, "canceled", f"Goal cancelled by {_who(user)}. Nothing more runs; {_pl.n(len(ok), 'change')} already made stay recorded, {len(sub)} with an unknown outcome to check"
              + (f"; {_pl.n(undone, 'prepared draft')} withdrawn." if undone else "."), "cancel", actor=_who(user), final=True)
    return view(user, gid)

def _cancel_internal(g, user):
    """Withdraw what the goal prepared that could still act: engine flows (disabled drafts) cancelled, webinar event marked cancelled."""
    n = 0
    fl = _items(g["id"], "flow")
    for k, f in fl.items():
        try:
            from . import flows as F
            F.cancel_flow(_user_of(g), f["flow_id"]); n += 1
        except Exception: _sw.note("goal_engine._cancel_internal")
    ev = _item(g["id"], "event")
    if ev and ev.get("eid"):
        try:
            from . import webinar_system as W
            e = W.load(ev["eid"]); e["status"] = "cancelled"; W.save(e); n += 1
        except Exception: _sw.note("goal_engine._cancel_internal")
    return n

def effects(gid):
    return [dict(r) | {"evidence": _j(r["evidence"])} for r in db.q("SELECT * FROM ge_effects WHERE goal_id=? AND tenant=? ORDER BY at", (gid, tenant_key()))]

def resolve_effect(user, gid, key, resolution):
    """Owner's explicit decision about an UNKNOWN external write: 'happened' (settles it) or 'did_not_happen' (allows ONE new attempt
    under a new key on the next plan version). Never automatic."""
    g = _goal_for(user, gid)
    if not _is_owner(user): raise PermissionError("Only the owner can settle an unknown change.")
    e = db.q("SELECT * FROM ge_effects WHERE key=? AND goal_id=? AND tenant=?", (key, gid, tenant_key()), one=True)
    if not e or e["state"] != "unknown": raise GoalError("That change is not waiting for a decision.")
    if resolution not in ("happened", "did_not_happen"): raise GoalError("resolution must be happened or did_not_happen")
    st = "completed" if resolution == "happened" else "absent"
    db.x("UPDATE ge_effects SET state=?, evidence=?, updated=? WHERE key=?", (st, _dump({**_j(e["evidence"]), "resolved_by": _who(user), "resolution": resolution}), now(), key))
    _set(gid, pending_replan={"reason": f"owner settled an unknown change ({resolution})", "at": now()})
    _emit(g, "retry_disposition", f"{_who(user)} settled an unknown change as '{resolution.replace('_', ' ')}'. A new plan version takes it from there.", f"resolve:{key}", actor=_who(user))
    return view(user, gid)

def replan(user, gid, reason="owner asked for a fresh plan"):
    g = _goal_for(user, gid)
    if g["status"] in FINAL:   # B-06e (system-builder, decided): an ended goal is never reopened; the member starts a new one
        raise TransitionError(f"This goal has {ENDED_WORDS.get(g['status'], 'ended')}, so it can't get a new plan. Start a new goal with the same outcome instead.")
    _new_version(gid, str(reason)[:200]); return view(user, gid)


# ------------------------------------------------------------------------------------------------------------------- effect ledger
def _ekey(gid, kind, target, payload, attempt=0):
    return hashlib.sha256(f"{gid}|{kind}|{target}|{_h(payload)}|{attempt}".encode()).hexdigest()[:32]

def _effect(key):
    r = db.q("SELECT * FROM ge_effects WHERE key=?", (key,), one=True)
    return dict(r) if r else None

def _effect_begin(g, key, kind, target, payload, version, step):
    """Record the intent BEFORE the write (atomic). Returns True when this caller owns the write."""
    t = now()
    return db.xn("INSERT OR IGNORE INTO ge_effects(key,goal_id,tenant,kind,target,state,payload_hash,version,step,ref,evidence,at,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (key, g["id"], tenant_key(), kind, str(target)[:200], "submitted", _h(payload), int(version), step, None, "{}", t, t)) == 1

def _effect_settle(key, state, ref=None, evidence=None):
    assert state in EFFECT_STATES
    db.x("UPDATE ge_effects SET state=?, ref=COALESCE(?, ref), evidence=?, updated=? WHERE key=?", (state, ref, _dump(evidence or {}), now(), key))


# ------------------------------------------------------------------------------------------------------------------- step execution
class Ctx:
    def __init__(self, g, p, spec, run, step):
        self.g, self.p, self.plan, self.spec, self.run, self.step = g, p, p["plan"], spec, run, step
        self.gid, self.v = g["id"], int(p["version"])
        self.a = GA.get(g["adapter"])
        self.intake, self.dec = _j(g["intake"]), _j(g["decisions"])
    def emit(self, kind, summary, key, **kw): return _emit(self.g, kind, summary, f"v{self.v}:{self.spec['id']}:{key}", action_id=f"{self.gid}:{self.spec['id']}", **kw)
    def prior(self, kind):
        """Latest output of a step of this kind in THIS plan version (read from the orchestrator's own rows)."""
        r = db.q("SELECT output, status FROM goal_steps WHERE run_id=? AND tool=?", (self.run["id"], f"ge_{kind}"), one=True)
        return (_j(r["output"], None) or {}) if r else {}
    def prior_status(self, kind):
        r = db.q("SELECT status FROM goal_steps WHERE run_id=? AND tool=?", (self.run["id"], f"ge_{kind}"), one=True)
        return r["status"] if r else None

def _prereq(ctx, name):
    if name == "calendar_connected":
        st = (ctx.prior("inspect").get("snapshot") or {}).get("calendar") or {}
        if not st.get("connected"):
            return "no calendar is connected, so no appointment times can be offered (qualified people get an owner call-back instead)"
    if name == "spend_gate":
        env = cost_envelope(ctx.plan["outcome"], {"currency": "GBP"}, ctx.g["member"])
        if env["ai"]["gate"] != "clear": return "the paid-AI spend ledger is held: " + str(env["ai"]["gate_reason"])[:160]
        try:
            from . import llm
            if not llm.available(): return "AI is unavailable in this environment"
        except Exception: _sw.note("goal_engine._prereq"); return "AI is unavailable in this environment"
        return "paid AI copy needs its own spend approval; the goal engine makes no paid calls in this build"
    return None

def binding_drift(a, b, dec):
    """Why the plan's binding (accounts + generations, price) no longer matches what the adapter observes now, else None."""
    cur = a.stamps()
    if cur["calendar"] != b["calendar"]: return "the calendar account changed (it was reconnected or switched) after this plan was made"
    if cur["crm"] != b["crm"]: return "the CRM account changed after this plan was made"
    if "price" not in (dec or {}) and b.get("price"):
        mp = money((a.inspect().get("offer") or {}).get("price"))
        if mp is not None and str(mp) != b["price"]: return f"the offer price changed from {b['price']} to {mp} after this plan was made"
    return None

def _drift(ctx): return binding_drift(ctx.a, ctx.plan["binding"], ctx.dec)

def _tool(kind):
    def fn(run, step):
        a = _j(step.get("args")); gid, v, sid = a["gid"], int(a["v"]), a["sid"]
        g = _goal(gid); p = _plan(gid, v)
        if g["status"] in ("paused",) or g["status"] in FINAL or p["state"] == "superseded":
            raise goals.Cancelled("paused" if g["status"] == "paused" else "cancelled")
        spec = next(s for s in p["plan"]["steps"] if s["id"] == sid)
        ctx = Ctx(g, p, spec, run, step)
        for pr in spec["prereqs"]:
            why = _prereq(ctx, pr)
            if why:
                ctx.emit("blocker", f"{spec['label']}: blocked, {why}. Independent work carries on.", "prereq")
                raise goals.Blocked({"blocked": why, "prereq": pr, "independent_work_continues": True}, why)
        if spec["boundary"] != "autonomous" or spec["effect"] != "none":
            why = _drift(ctx)
            if why:
                _set(gid, pending_replan={"reason": why, "at": now()})
                ctx.emit("blocker", f"{spec['label']}: stopped, {why}. A new plan version will need your approval; the old approval does not carry over.", "drift")
                raise goals.Blocked({"blocked": why, "account_changed": True}, why)
        if spec["boundary"] == "plan_approval":
            ok, why = _approved(g, p)
            if not ok:
                if g["status"] in ("executing", "waiting"): _status(gid, "awaiting_approval", f"plan v{v} {why}")
                if why == "approval expired":
                    _emit(g, "approval_requested", f"The approval for plan v{v} has expired. Re-approve it to let steps that act for you continue.", f"expired:{v}:{int((_j(g['approval']) or {}).get('expires') or 0)}", phase="waiting")
                raise goals.Wait({"waiting": True, "needs": f"plan approval ({why})"}, now() + 60)
        out = HANDLERS[kind](ctx) or {}
        ver = VERIFY.get(kind, lambda c, o: {"ok": True, "findings": []})(ctx, out)
        out["verification"] = ver
        if not ver["ok"]:
            ctx.emit("blocker", f"{spec['label']}: the result did not pass its check ({'; '.join(ver['findings'])[:180]}). That branch stops here; other work continues.", "verify")
            raise goals.Blocked(out, "verification failed: " + "; ".join(ver["findings"])[:240])
        if out.get("note"): ctx.emit("observation", out["note"], "obs")
        g2 = _goal(gid)
        if g2["status"] == "awaiting_approval" and _approved(g2, p)[0]: _status(gid, "executing")
        return out
    fn.__name__ = f"ge_{kind}"
    return fn


# ---- shared: A + B
def h_inspect(ctx):
    st = ctx.a.inspect()
    crm = st.get("crm") or {}
    if crm.get("login_required"):
        ctx.emit("intervention_needed", "Please sign in to your CRM in your member computer (it asked for a login). This step is paused; I continue after you hand control back. Your password never reaches me.",
                 "login", phase="waiting")
        raise goals.Wait({"waiting": True, "needs": "crm_login"}, now() + 30)
    sess = ctx.a.crm_session(); want = (ctx.plan["binding"].get("crm") or {}).get("account")
    if want and sess.get("account") and sess["account"] != want:
        ctx.emit("blocker", "The CRM is signed in to a different account than the one this plan was made for. Nothing is read or changed until the right account is signed in.", "wrongacct")
        raise goals.Blocked({"blocked": "wrong CRM account", "expected": want, "seen": sess["account"]}, "signed in to the wrong CRM account")
    _put(ctx.gid, f"snapshot:v{ctx.v}", "snapshot", st)
    obs = []
    off = st.get("offer") or {}
    if off.get("name"): obs.append(f"offer '{off['name']}'" + (f" at {off.get('currency') or ''} {money(off.get('price'))}" if money(off.get("price")) is not None else ""))
    cal = st.get("calendar") or {}
    obs.append("calendar connected" if cal.get("connected") else "no calendar connected")
    if crm.get("fields") is not None: obs.append(f"{len(crm['fields'])} CRM fields")
    if st.get("controlled"): obs.append("source: controlled test adapter (DEMO)")
    return {"snapshot": st, "note": "Looked at the current state: " + ", ".join(obs) + "."}

def v_inspect(ctx, out):
    f = []
    if not out.get("snapshot"): f.append("no snapshot")
    if ctx.plan["outcome"] == "inbound_qualification" and not ((out.get("snapshot") or {}).get("offer") or {}).get("name") and not ctx.dec.get("offer"): f.append("no offer found")
    return {"ok": not f, "findings": f}


# ---- Scenario A: inbound qualification
FORM_FIELDS = ("first_name", "email", "phone", "consent_marketing", "injury_area", "pain_duration", "ready")
SYN = {"first_name": ("first_name", "firstname", "given_name"), "email": ("email", "email_address"), "phone": ("phone", "mobile", "phone_number"),
       "consent_marketing": ("consent_marketing", "marketing_consent", "consent"), "injury_area": ("injury_area", "body_area", "complaint"),
       "pain_duration": ("pain_duration", "duration_of_pain", "how_long"), "ready": ("ready", "ready_to_book"),
       "goal": ("goal", "aim", "outcome", "result"), "timeline": ("timeline", "how_long", "timeframe")}
REQUIRED = ("email", "consent_marketing")
_CLINICAL = re.compile(r"\b(?:physio\w*|physiotherap\w*|clinic\w*|injur\w*|pain|patient\w*|dental|dentist\w*|chiro\w*|osteopath\w*|medical|therap\w*)\b", re.I)

def _biz_blob(st):
    b = (st or {}).get("business") or {}; o = (st or {}).get("offer") or {}
    return " ".join(str(x or "") for x in (b.get("name"), b.get("kind"), b.get("niche"), b.get("stage"), o.get("name")))

def qualify_pack(st, extra=""):
    """Questions and CRM fields for THIS business. Clinical profiles keep the physio questions. A coaching (or any other) niche is asked
    in its own words: the physio template is not the default for a real member. extra is the member's own outcome, so 'my physio clinic'
    stays clinical even when the saved profile has not caught up."""
    b = (st or {}).get("business") or {}; off = str(((st or {}).get("offer") or {}).get("name") or "").strip()
    niche = str(b.get("niche") or b.get("kind") or "").strip(); label = off or niche or "working with you"
    if _CLINICAL.search(_biz_blob(st) + " " + str(extra or "")):
        return {"clinical": True, "fields": FORM_FIELDS, "extra": ("injury_area", "pain_duration"), "syn": SYN,
                "questions": [{"id": "injury_area", "text": "Which area is bothering you?"}, {"id": "pain_duration", "text": "How long has it been going on?"},
                              {"id": "ready", "text": f"Would you like us to offer you {off or 'appointment'} times? Reply yes, or tell us if now isn't right."}],
                "calendar": "the clinic's own calendar", "slot_noun": "assessment times", "form": "assessment-enquiry", "tag": "assessment-qualified"}
    who = (str(b.get("name")).strip() + "'s calendar") if str(b.get("name") or "").strip() else "your calendar"
    return {"clinical": False, "fields": ("first_name", "email", "phone", "consent_marketing", "goal", "timeline", "ready"),
            "extra": ("goal", "timeline"), "syn": {k: SYN[k] for k in ("first_name", "email", "phone", "consent_marketing", "ready", "goal", "timeline")},
            "questions": [{"id": "goal", "text": f"What do you want from {label}?"}, {"id": "timeline", "text": "How long have you been working on this?"},
                          {"id": "ready", "text": f"Would you like us to offer you {label} times? Reply yes, or tell us if now isn't right."}],
            "calendar": who, "slot_noun": "times", "form": "enquiry", "tag": "qualified"}
RED_FLAGS = re.compile(r"\b(?:chest pain|numbness in (?:both|my) legs|loss of bladder|saddle numbness|can'?t feel|fainted|unexplained weight loss)\b", re.I)
NEG_PROBES = ("not ready", "not now", "not me", "do not contact me", "no thanks, not ready yet")

def h_qualify_design(ctx):
    from .agents import sales as Q
    snap = (ctx.prior("inspect").get("snapshot") or {})
    off = snap.get("offer") or {}
    pack = qualify_pack(snap)
    spec = {"offer": off.get("name") or ctx.dec.get("offer"), "niche": (snap.get("business") or {}).get("niche"), "questions": pack["questions"],
            "routes": {"positive": "qualified", "negative": "not_qualified", "opt_out": "stop_and_suppress", "uncertain": "person", "question": "person",
                       "reaction": "person", "unanswered": f"wait {ctx.plan['limits']['reply_window_h']}h, then a person (never a yes or a no)"},
            "red_flags": "urgent symptoms go straight to a person (advise urgent care); never qualified automatically",
            "consent": "only enquiries with marketing consent = yes are processed; others are left alone"}
    probes = {t: Q.classify_reply(t)["intent"] for t in NEG_PROBES + ("Yes please, I'd like an assessment", "maybe later, not sure", "")}
    spec["probes"] = probes
    _put(ctx.gid, "qualification", "artifact", spec)
    return {"spec": spec, "note": "Qualification designed: explicit negatives and opt-outs never count as a yes; no answer is never treated as yes or no."}

def v_qualify_design(ctx, out):
    p = out["spec"]["probes"]; f = [f"'{t}' read as {p[t]}" for t in NEG_PROBES if p.get(t) == "positive"]
    if p.get("") != "unanswered": f.append("empty reply not read as unanswered")
    missing = [k for k in ("positive", "negative", "opt_out", "uncertain", "question", "unanswered") if k not in out["spec"]["routes"]]
    if missing: f.append("no route for " + ", ".join(missing))
    return {"ok": not f, "findings": f}

def h_crm_mapping(ctx):
    snap = (ctx.prior("inspect").get("snapshot") or {})
    pack = qualify_pack(snap)
    crm = snap.get("crm") or {}
    have = list(crm.get("fields") or [])
    mapping, missing = {}, []
    for f in pack["fields"]:
        hit = next((c for c in pack["syn"].get(f, (f,)) if c in have), None)
        if hit: mapping[f] = hit
        elif f in REQUIRED or f in pack["extra"]: missing.append(f)
    out = {"mapping": mapping, "missing": missing, "crm_fields_seen": len(have)}
    _put(ctx.gid, "mapping", "artifact", out)
    out["note"] = f"Mapped {len(mapping)} form fields to CRM fields" + (f"; missing in the CRM: {', '.join(missing)} (a CRM change will be proposed for your approval)." if missing else ".")
    return out

def v_crm_mapping(ctx, out):
    f = []
    vals = list(out["mapping"].values())
    if len(vals) != len(set(vals)): f.append("a CRM field is mapped twice")
    for r in REQUIRED:
        if r not in out["mapping"] and r not in out["missing"]: f.append(f"{r} neither mapped nor proposed")
    return {"ok": not f, "findings": f}

def _item_approval(ctx, key, subject, body, payload):
    """One approval card for this exact payload + account. Returns when approved by the OWNER and still fresh; else Wait/Blocked."""
    ph = _h(payload); stamp = ctx.a.stamps(); ttl = float(ctx.plan["limits"].get("approval_ttl_h", 72)) * 3600
    rec = _item(ctx.gid, f"approval:{key}:{ph}")
    if rec:
        row = db.q("SELECT * FROM queue WHERE id=?", (rec["qid"],), one=True)
        stale = rec.get("stamp") != stamp
        if row and row["status"] in ("pending", "blocked_guardrail") and not stale and now() - float(row["created"] or 0) < ttl:
            raise goals.Wait({"waiting": True, "needs": f"approval of {subject}", "queue": [rec["qid"]]}, now() + 60)
        if row and row["status"] == "rejected" and not stale and row.get("note") not in ("expired", "plan superseded", "run cancelled"):
            raise goals.Blocked({"declined": subject, "queue": rec["qid"]}, f"you declined: {subject}")
        if row and row["status"] == "approved" and not stale and now() - float(row["decided"] or 0) < ttl:
            if _role_of(row.get("decided_by")) != "owner": raise goals.Blocked({"refused": "decided by a non-owner"}, "only the workspace owner's approval counts for this change")
            return rec["qid"]
        # expired, superseded or bound to an old account: never reused
        if row and row["status"] in ("pending", "blocked_guardrail"):
            db.xn("UPDATE queue SET status='rejected', decided=?, decided_by='goal_engine', note='expired' WHERE id=? AND status IN ('pending','blocked_guardrail')", (now(), row["id"]))
        ctx.emit("approval_requested", f"The earlier approval for '{subject}' no longer applies ({'account changed' if stale else 'expired'}); a fresh card is waiting.", f"reapprove:{rec['qid']}", phase="waiting")
    qid = db.enqueue(None, f"goal:{ctx.run['id']}", "goal-external-change", "crm", str(stamp.get("crm", {}).get("account") or "account"), subject, body,
                     meta={"goal": ctx.gid, "plan_version": ctx.v, "step": ctx.spec["id"], "payload_hash": ph, "stamp": stamp, "prospect_facing": False, "opener": False,
                           "run_id": ctx.run["id"], "step_id": ctx.step["id"]})
    _put(ctx.gid, f"approval:{key}:{ph}", "approval", {"qid": qid, "stamp": stamp, "payload_hash": ph, "at": now()})
    ctx.emit("approval_requested", f"Waiting for your approval of one CRM change: {subject}. Nothing changes in the CRM until you approve this exact card.", f"card:{qid}", phase="waiting")
    raise goals.Wait({"waiting": True, "needs": f"approval of {subject}", "queue": [qid]}, now() + 60)

def _role_of(username):
    if not username: return None
    r = db.q("SELECT role FROM users WHERE username=?", (username,), one=True)
    return r["role"] if r else None

def h_crm_field(ctx):
    mp = ctx.prior("mapping") or _item(ctx.gid, "mapping") or {}
    missing = list(mp.get("missing") or [])
    if not missing: return {"no_change": True, "note": "The CRM already has every field the flow needs; no CRM change proposed."}
    acct = (ctx.a.stamps().get("crm") or {}).get("account")
    payload = {"create_fields": sorted(missing), "account": acct}
    res = {}
    # settle what earlier attempts left (read-back first; an unknown write is never repeated)
    pend = []
    for f in sorted(missing):
        key = _ekey(ctx.gid, "crm_field", f"{acct}:{f}", {"field": f}, _attempt(ctx.gid, "crm_field", f"{acct}:{f}"))
        e = _effect(key)
        if e and e["state"] in ("completed", "accepted"): res[f] = "exists"; continue
        if e and e["state"] in ("submitted", "unknown"):
            if ctx.a.crm_field_exists(f):
                _effect_settle(key, "completed", evidence={"readback": "field present"}); res[f] = "exists (read back)"; continue
            _effect_settle(key, "unknown", evidence={"readback": "field not seen"})
            ctx.emit("outcome_unknown", f"The CRM change for '{f}' has an unknown outcome and the read-back does not show it. It is held and not repeated; check the CRM and settle it.",
                     f"unk:{f}", effect="unknown")
            raise goals.Blocked({"unknown": f, "effect": key}, f"unknown outcome for CRM field {f}: held, not repeated")
        pend.append((f, key))
    st = ctx.a.crm_status() if pend and hasattr(ctx.a, "crm_status") else None
    if st and st.get("state") != "available":   # a missing connection or switch is not a change to approve: say so instead of raising a card that can't run
        why = f"this CRM change can't run yet: {st.get('why') or 'no CRM connected'}. Nothing was written and nothing was asked of you to approve."
        ctx.emit("blocker", why[0].upper() + why[1:], "crm_unavailable", phase="blocked")
        raise goals.Blocked({"blocked": "crm_unavailable", "missing": sorted(missing), "why": st.get("why")}, why)
    if pend:
        _item_approval(ctx, "crm_fields", f"create CRM {_pl.word(len(missing), 'field')} {', '.join(sorted(missing))}",
                       f"The qualification flow needs these fields in your CRM ({acct}): {', '.join(sorted(missing))}. Approving creates exactly these fields on this account; nothing else changes.",
                       payload)
    for f, key in pend:
        if _drift(ctx): raise goals.Blocked({"blocked": "account changed"}, "account changed before the CRM change")
        if not _effect_begin(ctx.g, key, "crm_field", f"{acct}:{f}", {"field": f}, ctx.v, ctx.spec["id"]):
            raise goals.Blocked({"busy": f}, f"another worker holds the CRM change for {f}")
        try:
            r = ctx.a.create_crm_field(f, "text", _h(payload))
        except TimeoutError as e:
            seen = ctx.a.crm_field_exists(f)
            if seen:
                _effect_settle(key, "completed", evidence={"readback": "field present after timeout"}); res[f] = "exists (read back after a timeout)"; continue
            _effect_settle(key, "unknown", evidence={"error": str(e)[:160]})
            ctx.emit("outcome_unknown", f"The CRM did not answer while creating '{f}'. Whether it happened is unknown, so it is held and not repeated.", f"unk:{f}", effect="unknown")
            raise goals.Blocked({"unknown": f, "effect": key}, f"unknown outcome for CRM field {f}: held, not repeated")
        except Exception as e:
            if type(e).__name__ == "CrmRefused":   # S6: the CRM said a definite no to THIS field. It did not happen; the other fields still go ahead
                _effect_settle(key, "absent", evidence={"refused": str(e)[:200]})
                res[f] = f"failed: {e}"
                ctx.emit("blocker", f"CRM field '{f}' was not created. CRM said: {e} The other fields were still created.", f"field_failed:{f}")
                continue
            _effect_settle(key, "unknown", evidence={"error": f"{type(e).__name__}"})
            raise goals.Blocked({"unknown": f, "effect": key}, f"CRM change for {f} failed or is unclear ({type(e).__name__}); held")
        if r.get("state") == "standard":   # S6: a standard contact field: it exists already, nothing was created
            _effect_settle(key, "completed", evidence={"readback": f"standard field {r.get('standard')}"}); res[f] = f"exists (standard field {r.get('standard')})"; continue
        if r.get("state") == "proposed":   # the adapter wrote nothing: never recorded as accepted
            _effect_settle(key, "absent", evidence={"proposal": r.get("proposal"), "why": str(r.get("why"))[:160]})
            raise goals.Blocked({"proposal": r.get("proposal"), "field": f}, f"CRM field {f} was not created: {r.get('why') or 'no live CRM'}")
        if ctx.a.crm_field_exists(f): _effect_settle(key, "completed", ref=r.get("id"), evidence={"readback": "field present"}); res[f] = "created (read back)"
        else: _effect_settle(key, "accepted", ref=r.get("id"), evidence={"readback": "not yet visible"}); res[f] = "accepted, not yet visible"
    ctx.emit("milestone", "CRM fields checked by read-back: " + ", ".join(f"{k}: {v}" for k, v in res.items()) + ".", "fields")
    failed = {k: v for k, v in res.items() if v.startswith("failed")}
    return {"fields": res, **({"failed": failed, "blockers": [f"CRM field '{k}' was not created ({v[8:]})" for k, v in failed.items()]} if failed else {})}

def _attempt(gid, kind, target):
    """Attempt index for a write: each owner-settled 'absent' (did not happen) allows exactly one new attempt under a new key."""
    return int(db.q("SELECT COUNT(*) n FROM ge_effects WHERE goal_id=? AND kind=? AND target=? AND state='absent'", (gid, kind, target), one=True)["n"])

def v_crm_field(ctx, out):
    if out.get("no_change"): return {"ok": True, "findings": []}
    f = [k for k, v in (out.get("fields") or {}).items() if not (v.startswith("created") or v.startswith("exists") or v.startswith("failed"))]   # S6: a refused field is reported as a blocker, it does not stop the rest
    return {"ok": not f, "findings": [f"{k} not visible in the CRM read-back yet" for k in f]}

def _flow_tag(gid, what): return f"[goal {gid} {what}]"

def _find_flow(g, what):
    try:
        from . import flows as F
        for f in F.list_flows(_user_of(g)):
            if _flow_tag(g["id"], what) in (f.get("name") or "") and f.get("state") != "cancelled": return f
    except Exception: _sw.note("goal_engine._find_flow"); return None
    return None

def _ensure_flow(ctx, what, name, defn):
    """Create the disabled flow draft once (effect ledger + read-back by tag); a re-entry or a restart adopts the existing one."""
    from . import flows as F
    key = _ekey(ctx.gid, "flow", what, {"what": what})
    e = _effect(key)
    if e and e["state"] in ("completed",) and e["ref"]:
        return e["ref"], False
    found = _find_flow(ctx.g, what)
    if found:
        if not e: _effect_begin(ctx.g, key, "flow", what, {"what": what}, ctx.v, ctx.spec["id"])
        _effect_settle(key, "completed", ref=found["id"], evidence={"readback": "flow found by tag"})
        return found["id"], False
    # record the intent first; an earlier intent that left no flow (checked by tag above) is safe to complete: it is an internal disabled draft
    _effect_begin(ctx.g, key, "flow", what, {"what": what}, ctx.v, ctx.spec["id"])
    f = F.create_flow(_user_of(ctx.g), {"name": f"{name} {_flow_tag(ctx.gid, what)}", "definition": defn})
    _effect_settle(key, "completed", ref=f["id"], evidence={"readback": "created disabled"})
    return f["id"], True

def _flow_defn_a(ctx):
    from . import flows as F
    snap = (ctx.prior("inspect").get("snapshot") or {}) or (_item(ctx.gid, f"snapshot:v{ctx.v}") or {})
    mp = (_item(ctx.gid, "mapping") or {}).get("mapping") or {}
    off = (snap or {}).get("offer") or {}
    pack = qualify_pack(snap if isinstance(snap, dict) and (snap.get("business") or snap.get("offer")) else (ctx.prior("inspect").get("snapshot") or {}))
    wait = int(min(float(ctx.plan["limits"]["reply_window_h"]) * 3600, F.DELAY_MAX))
    cf = {k: "{answers." + k + "}" for k in pack["extra"] if k in mp}
    return {"nodes": [
        {"id": "t", "type": "trigger", "trigger": {"type": "form_submission", "form": pack["form"]}},
        {"id": "consent", "type": "condition", "field": "contact.consent_marketing", "op": "eq", "value": "yes"},
        {"id": "ask", "type": "action", "action": "send_message", "channel": "email", "purpose": "transactional",
         "text": "Thanks {first_name}. Would you like us to offer you " + (off.get("name") or "appointment") + " times? Reply yes, or tell us if now isn't right. Nothing is booked yet."},
        {"id": "reply", "type": "branch", "on": "reply", "wait_seconds": wait},
        {"id": "qualified", "type": "action", "action": "crm_update", "changes": {"pipeline_stage": "Qualified", "tags_add": [pack["tag"]], **({"custom_fields": cf} if cf else {})}},
        {"id": "times", "type": "human_escalation", "reason": "qualified: offer account-bound times (prepared by the goal engine, each offer on approval)"},
        {"id": "notfit", "type": "action", "action": "crm_update", "changes": {"pipeline_stage": "Not a fit", "tags_add": ["not-ready-now"]}},
        {"id": "person", "type": "human_escalation", "reason": "unsure, a question or a reaction: a person replies"},
        {"id": "noanswer", "type": "human_escalation", "reason": "no answer: a person decides; never treated as a yes or a no"},
        {"id": "consent_unknown", "type": "human_escalation", "reason": "consent not recorded: a person checks before any message"},
        {"id": "end", "type": "end"}],
        "edges": [{"from": "t", "to": "consent"}, {"from": "consent", "to": "ask", "when": "true"}, {"from": "consent", "to": "end", "when": "false"},
                  {"from": "consent", "to": "consent_unknown", "when": "unknown"}, {"from": "ask", "to": "reply"},
                  {"from": "reply", "to": "qualified", "when": "positive"}, {"from": "reply", "to": "notfit", "when": "negative"},
                  {"from": "reply", "to": "noanswer", "when": "unanswered"}, {"from": "reply", "to": "person", "when": "default"},
                  {"from": "qualified", "to": "times"}, {"from": "notfit", "to": "end"}],
        "settings": {"currency": ((ctx.plan["binding"].get("currency")) or "GBP"), "quiet_hours": list(QUIET)}}

def h_build_flow(ctx):
    from . import flows as F
    defn = _flow_defn_a(ctx)
    val = F.validate(defn)
    if not val["ok"]:
        return {"validation": val, "flow_id": None}
    fid, new = _ensure_flow(ctx, "qualification", "Assessment enquiry qualification", defn)
    _put(ctx.gid, "flow:qualification", "flow", {"flow_id": fid, "version": 1})
    return {"flow_id": fid, "created": new, "validation": {"ok": val["ok"], "warnings": len(val["warnings"])},
            "note": "Qualification flow " + ("drafted" if new else "found again (not duplicated)") + ": disabled and unreviewed until you review it."}

def v_build_flow(ctx, out):
    f = []
    if not out.get("flow_id"): f += [e["error"] for e in (out.get("validation") or {}).get("errors", [])] + [u["reason"] for u in (out.get("validation") or {}).get("unsupported", [])] or ["flow not created"]
    else:
        from . import flows as F
        fl = F.get_flow(_user_of(ctx.g), out["flow_id"])
        if fl.get("state") not in ("disabled", "activation_pending", "active", "paused"): f.append(f"flow state {fl.get('state')}")
    return {"ok": not f, "findings": f}

def _daytime(tz="Europe/London"):
    d = dt.datetime.fromtimestamp(now(), ZoneInfo(tz))
    d = d.replace(hour=11, minute=0, second=0, microsecond=0)
    return d.timestamp() if d.timestamp() > now() else (d + dt.timedelta(days=1)).timestamp()

def h_validate_flow(ctx):
    from . import flows as F
    fid = (ctx.prior("build_flow") or {}).get("flow_id") or ((_item(ctx.gid, "flow:qualification") or {}).get("flow_id"))
    fl = F.get_flow(_user_of(ctx.g), fid)
    defn = ((fl.get("versions") or [{}])[-1] or {}).get("definition")
    if not defn: raise goals.Blocked({"blocked": "flow definition not readable"}, "the flow draft could not be read back")
    c = {"first_name": "Sam", "email": "sam.demo@example.test", "consent_marketing": "yes", "timezone": "Europe/London", "consent": {"marketing": True}}
    t = _daytime()
    probes = {"positive": {"contact": c, "replies": ["Yes please, I'd like an assessment"]}, "negative": {"contact": c, "replies": ["not ready yet"]},
              "not_now": {"contact": c, "replies": ["not now"]}, "unanswered": {"contact": c, "replies": []}, "unsure": {"contact": c, "replies": ["maybe, not sure"]},
              "opt_out": {"contact": c, "replies": ["do not contact me"]}, "no_consent": {"contact": {**c, "consent_marketing": "no"}, "replies": ["yes"]}}
    traces = {k: F.simulate(defn, s, now=t) for k, s in probes.items()}
    paths = {k: [s["node"] for s in tr["steps"]] for k, tr in traces.items()}
    _put(ctx.gid, "dry_run", "artifact", {"paths": paths, "at": now()})
    return {"paths": paths, "note": "Dry-ran the flow: yes -> qualified, 'not ready'/'not now' -> not a fit, no answer -> a person, opt-out stops, no consent -> no message."}

def v_validate_flow(ctx, out):
    p = out["paths"]; f = []
    exp = {"positive": "qualified", "negative": "notfit", "not_now": "notfit", "unanswered": "noanswer", "unsure": "person"}
    for k, node in exp.items():
        if node not in p.get(k, []): f.append(f"{k} probe did not reach {node} (path {'>'.join(p.get(k, []))})")
    if "qualified" in p.get("opt_out", []) or "notfit" in p.get("opt_out", []): f.append("opt-out continued past the reply")
    if "ask" in p.get("no_consent", []): f.append("no-consent contact got a message draft")
    for k in ("negative", "not_now", "opt_out", "unanswered", "unsure"):
        if "qualified" in p.get(k, []): f.append(f"{k} reached qualified")
    return {"ok": not f, "findings": f}

def _fresh_slots(ctx, n=6):
    from . import booking_state as B
    av = ctx.a.availability(now())
    if av is None: return None, "no calendar availability can be read"
    b = ctx.plan["binding"]["calendar"]
    if av.get("account") != b.get("account") or av.get("generation") != b.get("generation"):
        return None, "the calendar account changed after this plan was made"
    if now() - float(av.get("as_of") or 0) > float(ctx.plan["limits"]["stale_availability_s"]):
        av = ctx.a.availability(now())
        if now() - float(av.get("as_of") or 0) > float(ctx.plan["limits"]["stale_availability_s"]):
            return None, "the calendar's availability is stale (read more than 15 minutes ago and not refreshed)"
    mins = int(((ctx.prior("inspect").get("snapshot") or {}).get("offer") or {}).get("duration_min") or 45)
    out = []
    for s in av["slots"]:
        st = dt.datetime.fromisoformat(s.replace("Z", "+00:00")); en = st + dt.timedelta(minutes=mins)
        if st.timestamp() <= now(): continue
        if B.holds(st, en, account=av["account"]): continue
        out.append({"start_utc": B.iso_utc(st), "label": B.when_label({"start_utc": B.iso_utc(st), "tz": av.get("tz")}), "minutes": mins})
        if len(out) >= n: break
    return {"account": av["account"], "generation": av["generation"], "tz": av.get("tz"), "as_of": av.get("as_of"), "slots": out}, None

def h_prepare_slots(ctx):
    sl, why = _fresh_slots(ctx)
    if sl is None:
        raise goals.Blocked({"blocked": why, "independent_work_continues": True}, why)
    _put(ctx.gid, "slots", "slots", {**sl, "prepared_at": now(), "version": ctx.v})
    pack = qualify_pack((ctx.prior("inspect").get("snapshot") or {}))
    noun = "assessment times" if pack["clinical"] else "times"
    cal = "the clinic's own calendar" if pack["clinical"] else pack["calendar"]
    return {**sl, "note": f"Prepared {len(sl['slots'])} free {noun} from {cal} (account-bound; nothing is held or booked)."}

def v_prepare_slots(ctx, out):
    from . import booking_state as B
    f = []
    if not out.get("slots"): f.append("no free times found on the bound calendar")
    for s in out.get("slots") or []:
        st = dt.datetime.fromisoformat(s["start_utc"].replace("Z", "+00:00"))
        if st.timestamp() <= now(): f.append(f"{s['start_utc']} is in the past")
        if B.holds(st, st + dt.timedelta(minutes=s["minutes"]), account=out["account"]): f.append(f"{s['start_utc']} is no longer free")
    return {"ok": not f, "findings": f}

def h_await_go_live(ctx):
    from . import flows as F
    fid = (_item(ctx.gid, "flow:qualification") or {}).get("flow_id")
    st = F.get_flow(_user_of(ctx.g), fid).get("state") if fid else None
    dl = ctx.g.get("deadline") or ctx.g.get("expires")
    if st == "active":
        return {"flow_state": "active", "note": "You switched the qualification flow on (your own publish and switch-on approvals)."}
    if dl and now() >= float(dl):
        return {"flow_state": st, "not_switched_on": True, "note": "The deadline passed with the qualification flow still off; it was never switched on by me."}
    ctx.emit("approval_requested", "The qualification flow is ready for your review in Flows. It stays off until you review, publish and switch it on yourself.", "golive", phase="waiting")
    raise goals.Wait({"waiting": True, "needs": "your review and switch-on in Flows", "flow_state": st}, now() + float(ctx.plan["limits"]["check_every_s"]))

def v_await_go_live(ctx, out): return {"ok": True, "findings": []}

def _subject(gid, email): return f"ge:{gid}:{hashlib.sha256(str(email).strip().lower().encode()).hexdigest()[:12]}"

def _in_quiet(ts, tz, qh=QUIET):
    d = dt.datetime.fromtimestamp(ts, ZoneInfo(tz)); s, e = qh; h = d.hour
    if not ((h >= s or h < e) if s > e else (s <= h < e)): return None
    day = d.date() + (dt.timedelta(days=1) if (s > e and h >= s) else dt.timedelta(0))
    return dt.datetime(day.year, day.month, day.day, e, 0, tzinfo=ZoneInfo(tz)).timestamp()

def process_events(g, run=None, plan=None, a=None, limit=200):
    """Apply unprocessed authenticated events in arrival order. Each is applied once (processed marker + idempotent transitions)."""
    plan = plan or _plan(g["id"], g["version"])["plan"]; a = a or GA.get(g["adapter"])
    rows = db.q("SELECT * FROM ge_events WHERE tenant=? AND goal_id=? AND processed IS NULL ORDER BY received, rowid LIMIT ?", (tenant_key(), g["id"], limit))
    done = 0
    for e in rows:
        d = _j(e["data"]); kind = e["kind"]; outcome = "ignored"
        try:
            if plan["outcome"] == "inbound_qualification": outcome = _apply_a(g, plan, a, kind, d, e, run)
            else: outcome = _apply_b(g, plan, a, kind, d, e)
        except Exception as ex:
            outcome = f"error: {type(ex).__name__}: {str(ex)[:120]}"
        db.x("UPDATE ge_events SET processed=?, outcome=? WHERE tenant=? AND goal_id=? AND event_id=? AND processed IS NULL", (now(), outcome[:300], e["tenant"], g["id"], e["event_id"]))
        done += 1
    return done

def _lead(g, email): return _item(g["id"], "lead:" + _subject(g["id"], email)) or {}
def _save_lead(g, email, **kw):
    cur = _lead(g, email); cur.update(kw); cur["email_hash"] = _subject(g["id"], email).split(":")[-1]
    _put(g["id"], "lead:" + _subject(g["id"], email), "lead", cur); return cur

def _withdraw_offer(g, email, why):
    """An opt-out or a "not ready" closes any drafted offer still waiting for approval, so a later tap can't approve it."""
    ld = _lead(g, email); q = ld.get("offer_queue")
    if q and (db.q("SELECT status FROM queue WHERE id=?", (q,), one=True) or {}).get("status") in ("pending", "blocked_guardrail"): db.decide(q, "rejected", by="goal_engine", note=why)
    if ld.get("booking_action"):
        from . import exec_hub as hub
        try: hub.decide(ld["booking_action"], "rejected", {"username": "goal_engine", "role": "owner"})
        except Exception: _sw.note("goal_engine._withdraw_offer")

def _qualify(g, plan, a, email, text, run, first_name=None):
    from . import journey as J
    from .agents import sales as Q
    subj = _subject(g["id"], email)
    if text is None or str(text).strip() == "":
        _save_lead(g, email, state="awaiting_answer", asked_at=_lead(g, email).get("asked_at") or now()); return "awaiting answer"
    if RED_FLAGS.search(str(text)):
        _save_lead(g, email, state="person_urgent"); return "urgent symptoms: handed to a person"
    intent = Q.classify_reply(text)["intent"]
    if intent == "positive":
        J.transition(subj, "qualified", {"by": "goal_engine", "reply": "positive"}, actor="goal_engine", business=g["id"])
        _save_lead(g, email, state="qualified")
        return _offer(g, plan, a, email, run, first_name)
    if intent in ("negative", "opt_out"):
        if J.state_of(subj) in ("application_received", "qualified"): J.transition(subj, "not_qualified", {"reply": intent}, actor="goal_engine", business=g["id"])
        _withdraw_offer(g, email, f"lead replied: {intent}")
        _save_lead(g, email, state="opted_out" if intent == "opt_out" else "not_qualified", suppressed=intent == "opt_out")
        return "opted out: stopped and suppressed" if intent == "opt_out" else "not ready: ruled out for now"
    _save_lead(g, email, state="person", intent=intent); return f"{intent}: handed to a person"

def _offer(g, plan, a, email, run, first_name=None):
    """A qualified person gets an approval-gated draft offering fresh account-bound times, or an owner call-back when no calendar."""
    from . import booking_state as B
    sl = _item(g["id"], "slots")
    if not sl or not sl.get("slots"):
        _save_lead(g, email, offer="owner_callback"); return "qualified: owner call-back (no calendar times available)"
    b = plan["binding"]["calendar"]; st = a.stamps()["calendar"]
    if st != b or sl.get("account") != b.get("account") or sl.get("generation") != b.get("generation"):
        _save_lead(g, email, offer="held_account_changed"); return "qualified: offer held (calendar account changed)"
    free = []
    for s in sl["slots"]:
        t0 = dt.datetime.fromisoformat(s["start_utc"].replace("Z", "+00:00"))
        if t0.timestamp() > now() and not B.holds(t0, t0 + dt.timedelta(minutes=s["minutes"]), account=sl["account"]): free.append(s)
    if not free:
        _save_lead(g, email, offer="no_free_times"); return "qualified: no free times left; a person follows up"
    key = _ekey(g["id"], "slot_offer", email, {"email": email})
    if _effect(key): return "qualified: offer already drafted"
    hold = _in_quiet(now(), sl.get("tz") or "Europe/London")
    body = (f"Hi {first_name or 'there'}, here are times we can see you: " + "; ".join(s["label"] for s in free[:3]) +
            ". Reply with the one that suits and we'll confirm it from our calendar. Nothing is booked until you get that confirmation.")
    _effect_begin(g, key, "slot_offer", email, {"email": email}, g["version"], "follow")
    qid = db.enqueue(None, f"goal:{run['id'] if run else g['id']}", "goal-slot-offer", "email", email, "Assessment times", body,
                     meta={"goal": g["id"], "slots": free[:3], "account": sl["account"], "generation": sl["generation"], "hold_until": hold,
                           "prior_contact": "reply to an inbound enquiry", "prospect_facing": False, "opener": False})
    _effect_settle(key, "accepted", ref=str(qid), evidence={"draft": "on approval", "hold_until": hold})
    _save_lead(g, email, offer="drafted", offer_queue=qid, hold_until=hold)
    return "qualified: times offered as a draft on approval" + (" (held until quiet hours end)" if hold else "")

def _apply_a(g, plan, a, kind, d, e, run):
    from . import journey as J, booking_state as B
    c = d.get("contact") or {}; email = str(c.get("email") or d.get("email") or "").strip().lower()
    if not email: return "ignored: no email"
    subj = _subject(g["id"], email)
    if kind == "opt_out":
        if J.state_of(subj) in ("application_received", "qualified"): J.transition(subj, "not_qualified", {"reply": "opt_out"}, actor="goal_engine", business=g["id"])
        _withdraw_offer(g, email, "opt-out event"); _save_lead(g, email, state="opted_out", suppressed=True)
        return "opted out: stopped and suppressed"
    if kind == "enquiry":
        if _lead(g, email).get("state") in ("opted_out", "booked"): return "ignored: already opted out or booked"   # a late or repeated form never reopens them
        if str(c.get("consent_marketing") or "").lower() not in ("yes", "true", "1"):
            _save_lead(g, email, state="no_consent"); return "no consent: not processed"
        if J.state_of(subj) is None: J.transition(subj, "application_received", {"by": "form"}, actor="goal_engine", business=g["id"])
        ans = d.get("answers") or {}
        _save_lead(g, email, state="received", first_name=c.get("first_name"), received=now(), contact_email=email, answers={k: str(v)[:500] for k, v in ans.items()})
        if RED_FLAGS.search(" ".join(str(v) for v in ans.values())): _save_lead(g, email, state="person_urgent"); return "urgent symptoms: handed to a person"
        return _qualify(g, plan, a, email, ans.get("ready"), run, c.get("first_name"))
    if kind == "reply":
        ld = _lead(g, email)
        if not ld or ld.get("state") in ("no_consent", "opted_out", "booked"): return "ignored: not an open enquiry"
        if ld.get("state") == "qualified" and ld.get("offer") in ("drafted", "sent"):
            from .agents import sales as Q
            if Q.classify_reply(d.get("text") or "")["intent"] not in ("negative", "opt_out"):
                pick = _chosen_slot(ld, d.get("text"))
                if pick and pick[0] == "two": _save_lead(g, email, state="person", intent="named more than one time"); return "named more than one time: a person follows up"
                if pick and pick[0]: return _book_chosen(g, plan, a, email, pick[0], pick[1])
        return _qualify(g, plan, a, email, d.get("text"), run, ld.get("first_name"))
    if kind == "booking":
        sig = d.get("signal")
        if e["source"] != "calendar" or sig not in B.AUTH_SIGNALS:
            _save_lead(g, email, booking_claim=sig or "unverified"); return f"booking claim '{sig}': not a provider confirmation, stays pending"
        b = plan["binding"]["calendar"]
        if d.get("account") != b.get("account") or d.get("generation") != b.get("generation"):
            return "booking update for a different calendar account: refused, not counted"
        if str(d.get("status") or "").lower() in ("cancelled", "canceled"):   # a signed cancellation is never read as a confirmation
            old = next((r for r in B.list_bookings(attendee=email) if r.get("provider_event_id") == str(d.get("event_id"))), None)
            if not old: return "cancellation for a booking not held here: nothing recorded"
            B.cancel(old["id"], "calendar provider's signed update", by="goal_engine")
            if J.state_of(subj) == "booking_confirmed": J.transition(subj, "canceled", {"signal": "webhook_signature", "event_id": str(d.get("event_id"))}, actor="goal_engine", business=g["id"])
            _save_lead(g, email, state="cancelled"); return "provider-reported cancellation recorded"
        rec = B.confirm_from_provider(kind="webhook_signature", verified=True, provider="calendar", event_id=str(d.get("event_id")),
                                      readback={"id": str(d.get("event_id")), "status": "confirmed", "start": d.get("start")}, attendee=email,
                                      start=d.get("start"), minutes=int(d.get("minutes") or 45), tz=d.get("tz") or "Europe/London", title="Assessment",
                                      account_id=b["account"], generation=b["generation"])
        if d.get("start") and B.iso_utc(B.parse_start(d["start"], rec.get("tz"))) != rec["start_utc"]:   # the same provider event at a new time is a move, not a replay
            rec = B.reschedule(rec["id"], d["start"], minutes=d.get("minutes"), readback={"id": str(d.get("event_id")), "status": "confirmed", "start": d["start"], "_signal": "webhook_signature"},
                               account_id=rec.get("calendar_account"), generation=rec.get("conn_generation"), by="goal_engine")
        if J.state_of(subj) in (None, "application_received", "not_qualified"):   # out of order: the provider's booking arrived before (or over) the qualification
            J.transition(subj, "qualified", {"by": "provider_booking", "reply": "booked before qualifying"}, actor="goal_engine", business=g["id"])
        if J.state_of(subj) != "booking_confirmed":
            J.transition(subj, "booking_confirmed", {"signal": "webhook_signature", "verified": True, "event_id": str(d.get("event_id"))}, actor="goal_engine", business=g["id"])
        _save_lead(g, email, state="booked", booking_id=rec["id"])
        _emit(g, "outcome_verified", "Calendar provider's signed update: an assessment is confirmed on the clinic's own calendar.", f"booked:{subj}",
              evidence={"booking": rec["id"], "event": str(d.get("event_id")), "signal": "webhook_signature"}, effect="verified", action_id=f"{g['id']}:booking:{subj}")
        return "provider-confirmed booking recorded"
    return "ignored: unknown event kind"

def _unanswered(g):
    lim = _j(g["limits"]); w = float(lim.get("reply_window_h", 48)) * 3600; n = 0
    for k, ld in _items(g["id"], "lead").items():
        if ld.get("state") == "awaiting_answer" and now() - float(ld.get("asked_at") or now()) >= w:
            ld["state"] = "person_no_answer"; _put(g["id"], k, "lead", ld); n += 1
    return n

def _a_counts(g):
    from . import journey as J, booking_state as B
    leads = _items(g["id"], "lead"); c = {"enquiries": 0, "no_consent": 0, "qualified": 0, "not_qualified": 0, "opted_out": 0, "person": 0, "awaiting": 0,
                                         "booked_confirmed": 0, "pending_claims": 0, "offers_drafted": 0, "owner_callbacks": 0, "false_confirmations": 0}
    for k, ld in leads.items():
        stt = ld.get("state"); c["enquiries"] += 1
        if stt == "no_consent": c["no_consent"] += 1; c["enquiries"] -= 1; continue
        if stt in ("qualified", "booked"): c["qualified"] += 1
        if stt == "not_qualified": c["not_qualified"] += 1
        if stt == "opted_out": c["opted_out"] += 1
        if stt and stt.startswith("person"): c["person"] += 1
        if stt in ("awaiting_answer", "received"): c["awaiting"] += 1
        if ld.get("offer") == "drafted": c["offers_drafted"] += 1
        if ld.get("offer") == "owner_callback": c["owner_callbacks"] += 1
        if ld.get("booking_claim") and stt != "booked": c["pending_claims"] += 1
        subj = "ge:" + g["id"] + ":" + (ld.get("email_hash") or "")
        if J.state_of(subj) == "booking_confirmed":
            if ld.get("booking_id") and B.is_confirmed(ld["booking_id"]): c["booked_confirmed"] += 1
            else: c["false_confirmations"] += 1
    return c

def _criteria_met_a(g, plan, c):
    for cr in plan["success_criteria"]:
        if cr["metric"] == "confirmed_bookings" and not _cmp(c["booked_confirmed"], cr["op"], cr["target"]): return False
    return any(cr["metric"] == "confirmed_bookings" for cr in plan["success_criteria"]) and c["awaiting"] == 0

def _cmp(v, op, t):
    try:
        if op == ">=": return v >= t
        if op == ">": return v > t
        if op == "==": return v == t
        if op == "<=": return v <= t
    except TypeError: _sw.note("goal_engine._cmp"); return False
    return False

def h_follow_updates(ctx):
    n = process_events(ctx.g, ctx.run, ctx.plan, ctx.a); u = _unanswered(ctx.g)
    send_approved_offers(ctx.g, ctx.plan, ctx.a); write_qualified_answers(ctx.g, ctx.a, ctx.run); settle_booking_actions(ctx.g)
    c = _a_counts(ctx.g)
    _put(ctx.gid, "counts", "counts", c)
    if n or u: ctx.emit("observation", f"Processed {_pl.n(n, 'update')}: {c['qualified']} qualified, {c['not_qualified']} not ready, {c['person']} with a person, {c['awaiting']} awaiting an answer, "
                        f"{_pl.n(c['booked_confirmed'], 'booking')} with the calendar provider's signed confirmation, {_pl.n(c['pending_claims'], 'booking claim')} still unverified.", f"ev{int(now())}")
    dl = ctx.g.get("deadline") or ctx.g.get("expires")
    if _criteria_met_a(ctx.g, ctx.plan, c): return {"counts": c, "ended": "criteria met"}
    if dl and now() >= float(dl): return {"counts": c, "ended": "deadline reached"}
    nxt = now() + float(ctx.plan["limits"]["check_every_s"])
    db.x("INSERT INTO ge_checks(goal_id,tenant,kind,due,what,state,created) VALUES(?,?,?,?,?,?,?)", (ctx.gid, tenant_key(), "time", nxt, "follow updates", "open", now()))
    if ctx.g["status"] == "executing": _status(ctx.gid, "waiting", "following updates")
    raise goals.Wait({"waiting": True, "counts": c, "next_check": nxt}, nxt)

# ---- acting on what the owner approved. Every effect goes through the effect ledger; an unclear one is held, never repeated.
def _owner_of(by): return {"username": by, "role": _role_of(by)}

def _offer_row(ld):
    q = ld.get("offer_queue")
    return db.q("SELECT * FROM queue WHERE id=?", (q,), one=True) if q else None

def _slot_free(s, account):
    from . import booking_state as B
    t0 = dt.datetime.fromisoformat(s["start_utc"].replace("Z", "+00:00"))
    return t0.timestamp() > now() and not B.holds(t0, t0 + dt.timedelta(minutes=s["minutes"]), account=account)

def _hub_run(aid, op, payload, user, approve=True):
    """Propose through the one executor hub (consent, suppression, connection binding, receipts). approve=True only when the owner's own tap on this exact content already happened."""
    from . import exec_hub as hub
    hub.load_areas()
    act = hub.propose(aid, op, payload, user)
    if approve and act.get("status") == "awaiting": act = hub.decide(act["id"], "approved", user, wait=True)
    return act

def send_approved_offers(g, plan, a):
    """An owner-approved slot offer goes out through the email executor, once, exactly as approved; never to someone who has since opted out."""
    from . import exec_hub as hub
    sent = 0
    for _, ld in _items(g["id"], "lead").items():
        if ld.get("offer") != "drafted" or ld.get("suppressed") or ld.get("state") in ("opted_out", "not_qualified", "booked"): continue
        row = _offer_row(ld)
        if not row or row["status"] != "approved": continue
        email = row["recipient"]; meta = _j(row.get("meta"), {})
        if meta.get("hold_until") and now() < float(meta["hold_until"]): continue
        if _role_of(row.get("decided_by")) != "owner":
            _save_lead(g, email, offer="held_not_owner"); continue
        b = plan["binding"]["calendar"]
        if a.stamps()["calendar"] != b or meta.get("account") != b.get("account") or meta.get("generation") != b.get("generation"):
            _save_lead(g, email, offer="held_account_changed"); continue
        if not all(_slot_free(s, meta.get("account")) for s in meta.get("slots") or []):   # the approved text names a time that has gone: it is no longer what was approved to be true
            _save_lead(g, email, offer="held_times_changed", state="person")
            _emit(g, "blocker", "An approved offer lists a time that is no longer free, so it was not sent. A person needs to follow up.", f"stale_offer:{row['id']}"); continue
        key = _ekey(g["id"], "offer_send", email, {"queue": row["id"]})
        if not _effect_begin(g, key, "offer_send", email, {"queue": row["id"]}, g["version"], "follow"): continue
        try:
            act = _hub_run("email_send", "send", {"to": [email], "subject": row["subject"], "body": row["body"]}, _owner_of(row["decided_by"]))
        except hub.ExError as e:
            _effect_settle(key, "absent", evidence={"error": str(e)[:160]}); _save_lead(g, email, offer="send_failed", offer_why=str(e)[:160]); continue
        except Exception as e:
            _effect_settle(key, "unknown", evidence={"error": type(e).__name__}); _save_lead(g, email, offer="send_unknown")
            _emit(g, "outcome_unknown", "An approved offer may or may not have gone out. It is held and not repeated.", f"offer_unknown:{row['id']}", effect="unknown"); continue
        st = act.get("status")
        if st == "done":
            _effect_settle(key, "accepted", ref=act["id"], evidence={"mode": act.get("mode"), "receipt": (act.get("result") or {}).get("receipt")})
            _save_lead(g, email, offer="sent", offer_action=act["id"], offer_sent_at=now()); sent += 1
            _emit(g, "milestone", "An approved offer was accepted by the email provider. That is not proof it reached the inbox.", f"offer_sent:{row['id']}")
        elif st == "unknown":
            _effect_settle(key, "unknown", ref=act["id"]); _save_lead(g, email, offer="send_unknown", offer_action=act["id"])
            _emit(g, "outcome_unknown", "The email provider didn't answer for an approved offer. It is held and not repeated.", f"offer_unknown:{row['id']}", effect="unknown")
        else:
            why = (act.get("error") or {}).get("message") if isinstance(act.get("error"), dict) else str(act.get("error") or st)
            _effect_settle(key, "absent", ref=act["id"], evidence={"status": st}); _save_lead(g, email, offer="send_failed", offer_action=act["id"], offer_why=str(why)[:160])
            _emit(g, "blocker", f"An approved offer was not sent: {str(why)[:160]}", f"offer_failed:{row['id']}")
    return sent

def _chosen_slot(ld, text):
    """The offered time this reply names. None: names none. 'two': names more than one, which a person must sort out."""
    row = _offer_row(ld)
    if not row or row["status"] == "rejected": return None
    t = re.sub(r"\s+", " ", str(text or "")).casefold()
    hits = [s for s in _j(row.get("meta"), {}).get("slots") or [] if re.sub(r"\s+", " ", s["label"]).casefold() in t]
    return "two" if len(hits) > 1 else (hits[0] if hits else None), row

def _book_chosen(g, plan, a, email, slot, row):
    """The lead picked an offered time: an approval-gated booking request for exactly that time on the bound account. Nothing is booked until the owner taps and the calendar reads back."""
    from .areas import booking as BA
    from . import exec_hub as hub
    meta = _j(row.get("meta"), {}); b = plan["binding"]["calendar"]
    if a.stamps()["calendar"] != b or meta.get("account") != b.get("account") or meta.get("generation") != b.get("generation"):
        _save_lead(g, email, offer="held_account_changed"); return "chosen time held: calendar account changed"
    if not _slot_free(slot, meta.get("account")):
        _save_lead(g, email, state="person", intent="chosen time no longer free"); return "chosen time no longer free: a person follows up"
    key = _ekey(g["id"], "book_request", email, {"start": slot["start_utc"]})
    if not _effect_begin(g, key, "book_request", email, {"start": slot["start_utc"]}, g["version"], "follow"): return "chosen time already requested"
    hub.load_areas()
    who = _user_of(g); start = slot["start_utc"].replace("Z", "+00:00")
    try:
        act = BA.propose_book({"email": email, "start": start, "minutes": int(slot["minutes"]), "tz": slot.get("tz") or "Europe/London", "title": "Assessment"}, who)
    except hub.ExError as e:
        _effect_settle(key, "absent", evidence={"error": str(e)[:160]}); _save_lead(g, email, state="person", intent="booking could not be requested"); return f"chosen time: {str(e)[:120]}"
    st = act.get("status")
    _effect_settle(key, "accepted" if st in ("awaiting", "running", "done") else "absent", ref=act["id"], evidence={"status": st})
    _save_lead(g, email, offer="time_chosen", chosen_start=slot["start_utc"], booking_action=act["id"])
    _emit(g, "approval_requested", "A lead chose a time. The booking is waiting for your approval; nothing is booked until the calendar confirms it.", f"chosen:{key}")
    return f"chosen time requested as an approval-gated booking ({st})"

def settle_booking_actions(g):
    """A booking counts only when the executor's calendar read-back says confirmed."""
    from . import exec_hub as hub, journey as J, booking_state as B
    n = 0
    for k, ld in _items(g["id"], "lead").items():
        xid = ld.get("booking_action")
        if not xid or ld.get("state") == "booked": continue
        try: act = hub.public(xid)
        except Exception: _sw.note("goal_engine.settle_booking_actions"); continue
        bid = (act.get("result") or {}).get("booking_id")
        if act.get("status") != "done" or not bid or not B.is_confirmed(bid): continue
        subj = "ge:" + g["id"] + ":" + ld["email_hash"]
        if J.state_of(subj) in (None, "application_received", "not_qualified"): J.transition(subj, "qualified", {"by": "booking_readback"}, actor="goal_engine", business=g["id"])
        if J.state_of(subj) != "booking_confirmed": J.transition(subj, "booking_confirmed", {"signal": "provider_readback", "verified": True, "action": xid}, actor="goal_engine", business=g["id"])
        ld.update(state="booked", booking_id=bid); _put(g["id"], k, "lead", ld); n += 1
        _emit(g, "outcome_verified", "The calendar read back an assessment as confirmed.", f"booked_rb:{xid}", evidence={"booking": bid, "action": xid}, effect="verified", action_id=f"{g['id']}:booking:{subj}")
    return n

def _crm_payload(g, ld, email):
    """Only answers actually given, under CRM fields the approved mapping knows. A question asked but not answered writes nothing."""
    mp = _item(g["id"], "mapping") or {}; mapping = mp.get("mapping") or {}; missing = set(mp.get("missing") or [])
    alias = {c: f for f, cs in SYN.items() for c in cs}
    out = {}
    for k, v in (ld.get("answers") or {}).items():
        f = alias.get(k)
        if f is None or not str(v or "").strip(): continue
        name = mapping.get(f) or (f if f in missing else None)
        if name: out[name] = str(v).strip()[:500]
    return out

def write_qualified_answers(g, a, run):
    """Qualified answers reach the CRM contact only under an owner-approved card for this exact contact, these exact values and this account."""
    if not hasattr(a, "update_contact"): return 0
    done = 0; stamp = a.stamps(); acct = (stamp.get("crm") or {}).get("account")
    for _, ld in _items(g["id"], "lead").items():
        if ld.get("state") not in ("qualified", "booked") or ld.get("crm_write") in ("done", "unknown", "declined", "no_fields", "failed"): continue
        email = ld.get("contact_email")
        if not email: continue
        fields = _crm_payload(g, ld, email)
        if not fields: _save_lead(g, email, crm_write="no_fields"); continue
        st = a.crm_status() if hasattr(a, "crm_status") else {"state": "available"}
        if st.get("state") != "available": _save_lead(g, email, crm_write="no_crm", crm_why=str(st.get("why"))[:160]); continue
        payload = {"email": email, "fields": fields, "account": acct}; ph = _h(payload)
        row = db.q("SELECT * FROM queue WHERE id=?", (ld["crm_card"],), one=True) if ld.get("crm_card") and ld.get("crm_hash") == ph else None
        if not row:
            names = ", ".join(sorted(fields))
            qid = db.enqueue(None, f"goal:{run['id'] if run else g['id']}", "goal-crm-contact", "crm", email, f"Record qualified answers on the CRM contact ({names})",
                             f"Writes these fields on {email} in the CRM account {acct}: " + "; ".join(f"{k} = {v}" for k, v in sorted(fields.items())) + ". Nothing else changes.",
                             meta={"goal": g["id"], "payload_hash": ph, "stamp": stamp, "prospect_facing": False, "opener": False})
            _save_lead(g, email, crm_card=qid, crm_hash=ph); continue
        if row["status"] == "rejected": _save_lead(g, email, crm_write="declined"); continue
        if row["status"] != "approved" or _role_of(row.get("decided_by")) != "owner": continue
        if _j(row.get("meta"), {}).get("stamp", {}).get("crm") != stamp.get("crm"): _save_lead(g, email, crm_write="held_account_changed"); continue
        key = _ekey(g["id"], "crm_contact", email, {"hash": ph})
        if not _effect_begin(g, key, "crm_contact", email, {"hash": ph}, g["version"], "follow"): continue
        try:
            r = a.update_contact(email, fields, ph)
        except PermissionError as e:
            _effect_settle(key, "absent", evidence={"error": str(e)[:160]}); _save_lead(g, email, crm_write="failed", crm_why=str(e)[:160]); continue
        except Exception as e:
            seen = a.crm_contact_fields(email) if hasattr(a, "crm_contact_fields") else None
            if seen and all(seen.get(k) == v for k, v in fields.items()):
                _effect_settle(key, "completed", evidence={"readback": "fields present after an error"}); _save_lead(g, email, crm_write="done"); done += 1; continue
            _effect_settle(key, "unknown", evidence={"error": type(e).__name__}); _save_lead(g, email, crm_write="unknown")
            _emit(g, "outcome_unknown", "The CRM didn't answer while recording a contact's answers. It is held and not repeated.", f"crm_unknown:{key}", effect="unknown"); continue
        if r.get("state") == "proposed":
            _effect_settle(key, "absent", evidence={"proposal": r.get("proposal")}); _save_lead(g, email, crm_write="no_crm", crm_why=str(r.get("why"))[:160]); continue
        seen = a.crm_contact_fields(email) if hasattr(a, "crm_contact_fields") else None
        ok = bool(seen) and all(seen.get(k) == v for k, v in fields.items())
        _effect_settle(key, "completed" if ok else "accepted", ref=r.get("id"), evidence={"readback": "fields present" if ok else "not yet visible"})
        _save_lead(g, email, crm_write="done" if ok else "accepted"); done += 1
    return done

def h_browser_fallback(ctx):
    """No official CRM integration: the member's own isolated computer is the honest route. The owner approves the exact site; the member signs in by takeover. It never bypasses a block."""
    from .agentpc import browser_session as bsn
    from . import browser_service as BS
    url = str((ctx.intake.get("resources") or {}).get("crm_url") or "").strip()
    if not url:
        raise goals.Blocked({"blocked": "crm_url_missing"}, "no CRM integration is connected, and I need your CRM's web address to use your own computer's browser instead")
    try: BS.guard_url(url, resolve=False)
    except BS.BrowseError as e: raise goals.Blocked({"blocked": "crm_url_refused", "why": str(e)[:160]}, f"that CRM address can't be opened: {str(e)[:160]}")
    cap = bsn.capabilities()
    if cap.get("state") in ("unsupported", "blocked"):
        raise goals.Blocked({"blocked": "computer_runtime_unavailable", "why": str(cap.get("why"))[:200]}, f"the member computer isn't available here: {str(cap.get('why'))[:160]}")
    host = url.split("//", 1)[-1].split("/", 1)[0].lower()
    _item_approval(ctx, "crm_browser", f"open {host} in your own computer's browser",
                   f"No CRM integration is connected. Approving opens {host} in your isolated computer beside this chat. You sign in yourself; the agent can't see that. Each write there still needs its own approval.",
                   {"browser_target": host})
    prior = _item(ctx.gid, "crm_browser") or {}
    if prior.get("session"):
        return {"session": prior["session"], "note": "Your computer session for the CRM is already open."}
    from .agentpc import sandbox as sb
    s = bsn.MANAGER.start(_user_of(ctx.g), sb.who(), start_url=url, plan=[{"do": "goto", "url": url}], goal=f"Open {host} for sign-in", task_id=f"goal:{ctx.gid}")
    sid = s.public().get("id") or s.public().get("session_id")
    _put(ctx.gid, "crm_browser", "artifact", {"session": sid, "host": host, "at": now()})
    ctx.emit("milestone", f"{host} is open in your computer. Take over to sign in, then hand back. Nothing has been written to the CRM.", "crm_browser")
    return {"session": sid, "host": host, "writes": 0}

def v_browser_fallback(ctx, out): return {"ok": bool(out.get("session")), "findings": [] if out.get("session") else ["no computer session"]}

PUBLISHED_ARTIFACTS = ("register.html", "confirm.html", "deck.html", "replay.html", "event.ics")
def publish_manifest(gid):
    d = artifact_dir(gid); files = {}
    for n in PUBLISHED_ARTIFACTS:
        p = d / n
        if p.exists(): files[n] = hashlib.sha256(p.read_bytes()).hexdigest()
    return files, hashlib.sha256(_dump(files).encode()).hexdigest()

def h_publish_request(ctx):
    """Asks for approval of the exact prepared files. The step never waits on it: the goal can report readiness while the card is open, and publishing happens on the tap."""
    files, ch = publish_manifest(ctx.gid)
    if not files: return {"published": False, "note": "There are no prepared pages to publish yet."}
    prior = _item(ctx.gid, "publish") or {}
    if prior.get("content_hash") == ch and prior.get("queue"): return {"published": bool(prior.get("published")), "content_hash": ch, "queue": prior["queue"]}
    qid = db.enqueue(None, f"goal:{ctx.run['id']}", "goal-publish", "web", ctx.g["member"], "Publish the prepared webinar pages",
                     f"Publishes exactly these {len(files)} files through your connected publishing account: {', '.join(sorted(files))}. Content hash {ch[:16]}. A later edit needs a new approval.",
                     meta={"goal": ctx.gid, "content_hash": ch, "prospect_facing": False, "opener": False})
    _put(ctx.gid, "publish", "artifact", {"content_hash": ch, "queue": qid, "published": False, "at": now()})
    return {"published": False, "content_hash": ch, "queue": qid, "note": "The pages are ready and waiting for your approval. Nothing is published until you approve this exact content."}

def on_queue_decision(item, decision, by="owner"):
    """The owner's tap on a goal-publish card publishes only if the files on disk still hash to what was shown."""
    meta = _j(item.get("meta"), {}); gid = meta.get("goal")
    if gid and item.get("kind") in ("goal-slot-offer", "goal-crm-contact"):   # the follow step acts on the tap straight away, not at its next timed check
        if _goal(gid): _wake(gid)
        return
    if item.get("kind") != "goal-publish" or not gid or decision != "approved": return
    g = _goal(gid)
    if not g or g.get("tenant") not in (None, tenant_key()): return
    rec = _item(gid, "publish") or {}
    _, ch = publish_manifest(gid)
    if ch != meta.get("content_hash"):
        _put(gid, "publish", "artifact", {**rec, "published": False, "refused": "the files changed after approval"})
        _emit(g, "blocker", "The pages changed after you approved them, so they were not published. A new approval is needed.", f"publish_drift:{item['id']}"); return
    if _role_of(by) != "owner":
        _put(gid, "publish", "artifact", {**rec, "published": False, "refused": "not approved by the owner"}); return
    key = _ekey(gid, "publish", "site", {"hash": ch})
    if not _effect_begin(g, key, "publish", "site", {"hash": ch}, g["version"], "publish"): return
    try:
        act = _hub_run("publish_site", "publish_files", {"goal": gid, "content_hash": ch, "title": g.get("goal") or "Webinar"}, _owner_of(by))
    except Exception as e:
        _effect_settle(key, "unknown", evidence={"error": type(e).__name__}); _put(gid, "publish", "artifact", {**rec, "published": False, "unknown": True}); return
    st = act.get("status"); res = act.get("result") or {}
    if st == "done":
        _effect_settle(key, "accepted", ref=res.get("deploy_id"), evidence={"url": res.get("url"), "mode": act.get("mode")})
        _put(gid, "publish", "artifact", {**rec, "published": True, "mode": act.get("mode"), "url": res.get("url"), "deploy_id": res.get("deploy_id"), "public_readback": None})
        _emit(g, "milestone", "The approved pages were submitted to the publishing account. That is not proof they are reachable; check the public address.", f"published:{ch[:12]}")
    else:
        why = (act.get("error") or {}).get("message") if isinstance(act.get("error"), dict) else st
        _effect_settle(key, "unknown" if st == "unknown" else "absent", ref=act.get("id"), evidence={"status": st})
        _put(gid, "publish", "artifact", {**rec, "published": False, "why": str(why)[:160]})
        _emit(g, "blocker", f"The approved pages were not published: {str(why)[:160]}", f"publish_failed:{ch[:12]}")

def v_follow_updates(ctx, out):
    f = [] if out["counts"]["false_confirmations"] == 0 else ["a booking counted without provider confirmation"]
    return {"ok": not f, "findings": f}


# ---- Scenario B: webinar funnel
NEEDED_ASSETS = ("registration_page", "confirmation_page", "deck", "calendar_file", "replay_page", "lifecycle_messages")
OPTIONAL_ASSETS = ("recording", "testimonials", "logo", "photos")

def h_inventory(ctx):
    st = ctx.prior("inspect").get("snapshot") or {}; have = st.get("assets") or {}
    missing = [a for a in NEEDED_ASSETS if not have.get(a)]
    opt = {a: bool(have.get(a)) for a in OPTIONAL_ASSETS}
    proof = "placeholders only: no testimonials on file, so none are written" if not have.get("testimonials") else "use only the testimonials on file"
    inv = {"missing": missing, "optional": opt, "proof": proof}
    _put(ctx.gid, "inventory", "artifact", inv)
    return {**inv, "note": f"Asset inventory: {len(missing)} to create ({', '.join(missing)}); proof: {proof}."}

def v_inventory(ctx, out): return {"ok": set(out["missing"]) <= set(NEEDED_ASSETS), "findings": []}

def h_schedule(ctx):
    from . import booking_state as B
    tz = (ctx.prior("inspect").get("snapshot") or {}).get("calendar", {}).get("tz") or ctx.intake.get("timezone") or "Europe/London"
    raw = ctx.dec.get("event_start") or (ctx.intake.get("resources") or {}).get("event_start")
    try: st = B.parse_start(raw, tz)
    except (B.NonexistentLocalTime, B.AmbiguousLocalTime) as e:
        raise goals.Blocked({"blocked": str(e), "choices": getattr(e, "choices", [])}, f"event time needs a decision: {e}")
    dur = int((ctx.intake.get("resources") or {}).get("duration_min") or 45)
    return {"starts_utc": st.timestamp(), "tz": tz, "local": st.isoformat(), "label": B.when_label({"start_utc": B.iso_utc(st), "tz": tz}), "duration_min": dur,
            "note": f"Event time fixed: {B.when_label({'start_utc': B.iso_utc(st), 'tz': tz})} ({tz})."}

def v_schedule(ctx, out):
    f = []
    if out["starts_utc"] <= now(): f.append("event time is in the past")
    dl = ctx.g.get("deadline")
    if dl and out["starts_utc"] + out["duration_min"] * 60 > float(dl): f.append("event ends after the deadline")
    if _in_quiet(out["starts_utc"], out["tz"]): f.append("event starts inside quiet hours")
    return {"ok": not f, "findings": f}

def _strategy_terms(ctx):
    sid = (ctx.plan["strategy"]["chosen"] or {}).get("id")
    return {"live_with_live_qa": ("classic", "live", True), "warm_recorded_showing": ("warm", "recorded", False),
            "cold_recorded_organic": ("cold", "recorded", False), "cold_paid_traffic": ("cold", "recorded", False)}.get(sid, ("classic", "recorded", False))

def h_build_event(ctx):
    from . import webinar_system as W
    sch = ctx.prior("schedule"); snap = ctx.prior("inspect").get("snapshot") or {}
    off = snap.get("offer") or {}; biz = snap.get("business") or {}
    tmpl, variant, staffed = _strategy_terms(ctx)
    key = _ekey(ctx.gid, "webinar_event", "event", {"goal": ctx.gid})
    e = _effect(key)
    if e and e["state"] == "completed" and e["ref"]:
        try: ev = W.load(e["ref"])
        except Exception: ev = None
        if ev: return {"eid": ev["id"], "reused": True, "template": ev["plan"].get("template"), "variant": ev["plan"].get("variant")}
    found = _find_event(ctx.gid)
    if found:
        if not e: _effect_begin(ctx.g, key, "webinar_event", "event", {"goal": ctx.gid}, ctx.v, ctx.spec["id"])
        _effect_settle(key, "completed", ref=found["id"], evidence={"readback": "event found by goal id"})
        _put(ctx.gid, "event", "event", {"eid": found["id"]})
        return {"eid": found["id"], "reused": True, "template": found["plan"].get("template"), "variant": found["plan"].get("variant")}
    _effect_begin(ctx.g, key, "webinar_event", "event", {"goal": ctx.gid}, ctx.v, ctx.spec["id"])
    topic = (ctx.intake.get("resources") or {}).get("topic") or off.get("topic") or "getting started"
    text = f"workshop on {topic} for my offer {off.get('name') or 'course'}"
    prof = {"offer": off.get("name"), "audience": (snap.get("audience") or {}).get("description") or "beginners on our list", "business_name": biz.get("name")}
    u = _user_of(ctx.g)
    ev = W.create(text, u, tz=sch["tz"], starts=sch["starts_utc"], prof=prof)
    ev["plan"] = W.plan(text, u, prof=prof, template=tmpl, variant=variant, qa_staffed=staffed, duration_min=sch["duration_min"])
    ev["goal"] = ctx.gid; ev["label"] = ("DEMO business (controlled test adapter)" if ctx.a.controlled else "")
    ev["replay_days"] = int((ctx.intake.get("resources") or {}).get("replay_days") or 7)
    W.save(ev)
    _effect_settle(key, "completed", ref=ev["id"], evidence={"readback": "event saved", "status": ev["status"]})
    _put(ctx.gid, "event", "event", {"eid": ev["id"]})
    return {"eid": ev["id"], "template": tmpl, "variant": variant, "status": ev["status"],
            "note": f"Event created as a scheduled {W.VARIANTS[variant].lower()} using the {tmpl} run of show. It has not run."}

def _find_event(gid):
    from . import webinar_system as W
    try:
        for d in W.root().iterdir():
            f = d / "event.json"
            if f.is_file():
                try: ev = json.loads(f.read_text())
                except Exception: _sw.note("goal_engine._find_event"); continue
                if ev.get("goal") == gid and ev.get("tenant") == W._tid(): return ev
    except Exception: _sw.note("goal_engine._find_event"); return None
    return None

def v_build_event(ctx, out):
    from . import webinar_system as W
    f = []
    ev = W.load(out["eid"]); tmpl, variant, staffed = _strategy_terms(ctx)
    if ev["plan"].get("variant") != variant: f.append(f"variant {ev['plan'].get('variant')} != {variant}")
    if ev["plan"].get("template") != tmpl: f.append(f"template {ev['plan'].get('template')} != {tmpl}")
    if variant != "live" and ev["plan"].get("live_qa"): f.append("live Q&A promised without live hosting and a moderator")
    if ev.get("status") not in ("scheduled",): f.append(f"event status {ev.get('status')}")
    return {"ok": not f, "findings": f}

def artifact_dir(gid) -> Path:
    from . import config
    d = Path(config.DATA_DIR) / "goal_artifacts" / re.sub(r"[^A-Za-z0-9_-]", "_", tenant_key()) / gid
    d.mkdir(parents=True, exist_ok=True); return d

def _write(gid, name, text):
    p = artifact_dir(gid) / name; p.write_text(text, encoding="utf-8")
    return {"name": name, "path": str(p), "sha256": hashlib.sha256(text.encode()).hexdigest()[:16], "bytes": len(text.encode())}

def _page(title, body, noindex=True):
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            + ("<meta name=\"robots\" content=\"noindex\">" if noindex else "") + f"<title>{_html.escape(title)}</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:640px;margin:0 auto;padding:24px 16px;line-height:1.5}label{display:block;margin:.6em 0}"
            "input[type=text],input[type=email]{width:100%;padding:10px;box-sizing:border-box}button{padding:10px 16px}</style></head><body>" + body + "</body></html>")

def h_build_pages(ctx):
    from . import webinar_system as W, journey as J
    eid = (ctx.prior("build_event") or _item(ctx.gid, "event") or {}).get("eid")
    ev = W.load(eid); p = ev["plan"]; pt = W.promise_terms(p.get("variant") or "recorded", bool(p.get("live_qa")), p.get("total_min"))
    when = ev["when"]["label"]; title = p["title"]; esc = _html.escape
    reg = _page(title, f"<h1>{esc(title)}</h1><p>{esc(p['promise'])}</p><p><strong>When:</strong> {esc(when)} ({esc(ev['when']['tz'])})</p>"
                f"<p><strong>Format:</strong> {esc(W.VARIANTS[p['variant']])}. Questions: {esc(pt['qa_line'])}.</p>"
                "<form action=\"#preview-only\" method=\"post\" data-wired=\"on publication\"><label>First name <input type=\"text\" name=\"first_name\" required></label>"
                "<label>Email <input type=\"email\" name=\"email\" required></label>"
                "<label><input type=\"checkbox\" name=\"consent_marketing\" value=\"yes\"> Email me about future sessions (optional)</label>"
                "<button type=\"submit\">Save my place</button></form><p><small>We use your email to send the joining details and the replay. "
                "Unsubscribe at any time.</small></p><p><a href=\"confirm.html\">What happens after you register</a></p>")
    conf = _page("You're registered", f"<h1>You're registered for {esc(title)}</h1><p>{esc(when)} ({esc(ev['when']['tz'])}).</p>"
                 f"<p><a href=\"event.ics\">Add it to your calendar</a></p><p>Your personal watch link arrives by email. Format: {esc(W.VARIANTS[p['variant']])}.</p>"
                 f"<p>The replay is open to registrants for {int(ev.get('replay_days') or 7)} days after the session.</p>")
    arts = [_write(ctx.gid, "register.html", reg), _write(ctx.gid, "confirm.html", conf), _write(ctx.gid, "deck.html", W.deck_html(ev)), _write(ctx.gid, "event.ics", W.ics(ev, base=""))]
    meta = {}
    J.page_transition(meta, "draft", by="goal_engine"); J.page_transition(meta, "preview", by="goal_engine")
    _put(ctx.gid, "pages", "artifact", {"artifacts": arts, "page_state": meta["lifecycle"]["state"], "robots": J.robots_for(meta)})
    return {"artifacts": arts, "page_state": meta["lifecycle"]["state"], "note": "Created the registration page, confirmation page, slide deck and calendar file (preview, noindex; not published)."}

class _Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links, self.forms, self.inputs, self.meta, self.title = [], [], [], [], False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"): self.links.append(a["href"])
        if tag == "form": self.forms.append(a)
        if tag == "input": self.inputs.append(a)
        if tag == "meta": self.meta.append(a)
        if tag == "title": self.title = True

LIVE_WORDS = re.compile(r"\b(?:we go live|live (?:session|webinar|broadcast|stream)|join us live|happening live|live now)\b", re.I)
SCARCITY = re.compile(r"\b(?:only \d+ (?:spots|seats|places) left|spots? (?:are )?limited|ends tonight|last chance|selling out)\b", re.I)
BROADCAST = re.compile(r"\b(?:was broadcast|attendees joined|people attended|watched live|\d+ (?:people|viewers) (?:watched|attended))\b", re.I)

def validate_artifacts(gid, eid, deadline=None):
    """Pure check of the prepared files against the event they belong to. Returns findings (empty = pass)."""
    from . import webinar_system as W
    d = artifact_dir(gid); ev = W.load(eid); p = ev["plan"]; f = []
    names = {x.name for x in d.iterdir() if x.is_file()}
    for n in ("register.html", "confirm.html", "deck.html", "event.ics"):
        if n not in names or (d / n).stat().st_size == 0: f.append(f"{n} missing or empty")
    for n in ("register.html", "confirm.html", "deck.html"):
        if n not in names: continue
        t = (d / n).read_text(encoding="utf-8"); P = _Links(); P.feed(t)
        if not P.title: f.append(f"{n} has no title")
        if not any(m.get("name") == "viewport" for m in P.meta): f.append(f"{n} is not mobile-ready (no viewport)")
        if n != "deck.html" and not any(m.get("name") == "robots" and "noindex" in (m.get("content") or "") for m in P.meta): f.append(f"{n} preview is indexable")
        for h in P.links:
            if h.startswith(("http://", "https://", "mailto:", "#")): continue
            if h.split("?")[0] not in names and not re.match(rf"^/w/{re.escape(eid)}/(?:room|event\.ics)", h): f.append(f"{n} links to {h}, which does not exist")
        if p.get("variant") != "live" and LIVE_WORDS.search(t): f.append(f"{n} calls a {p.get('variant')} session live")
        if SCARCITY.search(t): f.append(f"{n} uses scarcity wording")
        if BROADCAST.search(t): f.append(f"{n} claims a broadcast or attendance")
        if n == "register.html":
            em = [i for i in P.inputs if i.get("type") == "email" and i.get("name") == "email"]
            if not em or "required" not in em[0]: f.append("registration form has no required email field")
            cb = [i for i in P.inputs if i.get("type") == "checkbox" and "consent" in (i.get("name") or "")]
            if not cb: f.append("registration form has no marketing consent choice")
            elif any("checked" in i for i in cb): f.append("marketing consent is pre-ticked")
    if "deck.html" in names:
        t = (d / "deck.html").read_text(encoding="utf-8")
        if t.count('class="s') < max(1, len(p.get("slides") or [])): f.append("deck has fewer slides than the plan")
    if "event.ics" in names:
        ics = (d / "event.ics").read_text(encoding="utf-8")
        st = dt.datetime.fromtimestamp(ev["when"]["starts"], dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        en = (dt.datetime.fromtimestamp(ev["when"]["starts"], dt.timezone.utc) + dt.timedelta(minutes=p["total_min"])).strftime("%Y%m%dT%H%M%SZ")
        if f"DTSTART:{st}" not in ics: f.append("calendar file start does not match the event")
        if f"DTEND:{en}" not in ics: f.append("calendar file end does not match the run of show")
    if ev["when"]["starts"] <= now(): f.append("event time has passed")
    if deadline and ev["when"]["starts"] > float(deadline): f.append("event is after the deadline")
    return f

def h_validate_artifacts(ctx):
    eid = (_item(ctx.gid, "event") or {}).get("eid")
    f = validate_artifacts(ctx.gid, eid, ctx.g.get("deadline"))
    return {"findings": f, "checked": ["forms", "consent", "links", "noindex", "live/scarcity/broadcast wording", "slides", "ICS times", "timing"],
            "note": "Validated the prepared pages: " + ("all checks pass." if not f else f"{_pl.n(len(f), 'problem')}.")}

def v_validate_artifacts(ctx, out): return {"ok": not out["findings"], "findings": out["findings"]}

def h_replay(ctx):
    from . import webinar_system as W
    eid = (_item(ctx.gid, "event") or {}).get("eid"); ev = W.load(eid)
    rec = ((ctx.prior("inspect").get("snapshot") or {}).get("recording") or {}).get("url")
    if rec and not ctx.a.media_accessible(rec):
        raise goals.Blocked({"blocked": "recording not accessible", "independent_work_continues": True},
                            "the recording link cannot be opened, so no replay video is promised (the rest of the funnel continues)")
    if rec: ev["recording_url"] = rec; W.save(ev)
    html_ = W.room_html(ev, token="", replay=True)
    art = _write(ctx.gid, "replay.html", html_)
    _put(ctx.gid, "replay", "artifact", {"artifact": art, "media": "recording" if rec else "slide presentation (no recording yet)", "days": ev.get("replay_days") or 7})
    return {"artifact": art, "media": "recording" if rec else "slides", "note": "Replay page prepared for registrants only: " + ("plays the recording." if rec else "shows the slide presentation; it is not a recording.")}

def v_replay(ctx, out):
    t = Path(out["artifact"]["path"]).read_text(encoding="utf-8")
    f = [] if "<title>" in t else ["replay page has no title"]
    if out["media"] == "slides" and "<video" in t: f.append("replay claims a video that does not exist")
    return {"ok": not f, "findings": f}

def h_entitlements(ctx):
    snap = ctx.prior("inspect").get("snapshot") or {}; off = snap.get("offer") or {}
    price, dep, bal = money(ctx.dec.get("price") or off.get("price")), money(off.get("deposit")), money(off.get("balance"))
    seats, cap = off.get("seats"), (snap.get("staffing") or {}).get("studio_capacity") or off.get("capacity")
    cur = off.get("currency") or "GBP"; findings = []
    if price is None: findings.append("no course price on record")
    if dep is not None and bal is not None and price is not None and dep + bal != price:
        findings.append(f"deposit {cur} {dep} + balance {cur} {bal} = {cur} {dep + bal}, not the price {cur} {price}")
    if seats is not None and cap is not None and int(seats) > int(cap): findings.append(f"{seats} seats offered but the studio holds {cap}")
    if not off.get("refund_terms"): findings.append("no refund terms on record (a business decision I won't invent)")
    ent = {"registrant": {"replay_access_days": int((ctx.intake.get("resources") or {}).get("replay_days") or 7), "access": "personal token link"},
           "deposit_paid": {"seat": "reserved", "is_full_payment": False, "balance_due": str(bal) if bal is not None else None, "currency": cur},
           "paid_in_full": {"seat": "confirmed", "course_access": True},
           "refunded": {"seat": "released", "future_messages": "suppressed"},
           "seats": seats, "capacity": cap, "price": str(price) if price is not None else None, "currency": cur, "refund_terms": off.get("refund_terms"),
           "rounding": "Decimal to the cent, ROUND_HALF_EVEN"}
    _put(ctx.gid, "entitlements", "artifact", {**ent, "findings": findings})
    if findings:
        q = {"id": "q_offer_terms", "text": "The course terms don't add up: " + "; ".join(findings) + ". What are the correct terms?", "options": [], "why": "invalid calculation in the offer"}
        _set(ctx.gid, questions=[q])
    return {"entitlements": ent, "findings": findings, "note": "Entitlements planned: " + ("amounts add up." if not findings else "; ".join(findings))}

def v_entitlements(ctx, out): return {"ok": not out["findings"], "findings": out["findings"]}

SEQ = [("confirmation", 0, "registered", "at registration"), ("reminder_24h", -24, "registered", "24h before"), ("reminder_1h", -1, "registered", "1h before"),
       ("replay_no_show", 2, "no_show", "2h after"), ("thanks_attended", 1, "attended", "1h after")]

def lifecycle_preview(eid, people, at=None, quiet=QUIET, replay_ready=True):
    """Per-registrant schedule, suppressed (nothing is queued): past-due steps for late registrants are skipped (no burst), quiet hours in
    the person's own time zone move a step to the end of quiet hours, buyers / opt-outs / refunded get no marketing step."""
    from . import webinar_system as W
    ev = W.load(eid); st = ev["when"]["starts"]; at = at or now(); out = []
    for pr in people:
        tz = pr.get("tz") or ev["when"]["tz"]; reg = float(pr.get("registered") or at); rows = []
        for key, off_h, seg, label in SEQ:
            due = reg if key == "confirmation" else st + off_h * 3600
            if key == "replay_no_show" and not replay_ready: rows.append({"step": key, "state": "held", "why": "replay not ready"}); continue
            if pr.get("opted_out"): rows.append({"step": key, "state": "suppressed", "why": "opted out"}); continue
            if pr.get("bought") and key != "confirmation": rows.append({"step": key, "state": "suppressed", "why": "purchased"}); continue
            if key != "confirmation" and due < reg: rows.append({"step": key, "state": "skipped", "why": "already past when they registered"}); continue
            q = _in_quiet(due, tz, quiet)
            rows.append({"step": key, "due": q or due, "state": "prepared_suppressed", "segment": seg, **({"moved_for_quiet_hours": True} if q else {})})
        out.append({"person": pr.get("email_hash") or pr.get("email"), "steps": rows})
    return out

def h_lifecycle(ctx):
    from . import flows as F
    eid = (_item(ctx.gid, "event") or {}).get("eid")
    rp = ctx.prior_status("replay") == "done"
    no_sms = "sms" not in (ctx.plan["binding"].get("channels") or [])
    rules = {"sequence": [{"step": k, "offset_h": o, "segment": s, "when": l} for k, o, s, l in SEQ], "quiet_hours": list(QUIET), "channels": ["email"] if no_sms else ["email", "sms"],
             "suppression": ["opted out", "purchased (no pitch)", "refunded", "event cancelled", "approval expired", "sending account revoked"],
             "late_registration": "past-due steps are skipped, never sent in a burst", "replay": "included" if rp else "held until the replay is ready",
             "state": "prepared, suppressed: nothing is queued or sent until you approve the flow and each message"}
    defn = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "webinar.registered"}},
                      {"id": "confirm", "type": "action", "action": "send_message", "channel": "email", "purpose": "transactional",
                       "text": "You're registered, {first_name}. Your watch link and calendar file are in this email. The replay is for registrants only."},
                      {"id": "end", "type": "end"}],
            "edges": [{"from": "t", "to": "confirm"}, {"from": "confirm", "to": "end"}], "settings": {"quiet_hours": list(QUIET), "currency": ctx.plan["binding"].get("currency") or "GBP"}}
    val = F.validate(defn)
    fid, new = _ensure_flow(ctx, "lifecycle", "Workshop registration lifecycle", defn) if val["ok"] else (None, False)
    if fid: _put(ctx.gid, "flow:lifecycle", "flow", {"flow_id": fid})
    probe = lifecycle_preview(eid, [{"email": "early.demo@example.test", "registered": now()},
                                    {"email": "late.demo@example.test", "registered": _j_ev_start(eid) - 1800},
                                    {"email": "buyer.demo@example.test", "registered": now(), "bought": True}], replay_ready=rp)
    _put(ctx.gid, "lifecycle", "artifact", {"rules": rules, "flow_id": fid, "probe": probe})
    return {"rules": rules, "flow_id": fid, "probe": probe, "validation_ok": val["ok"],
            "note": "Lifecycle prepared and suppressed: confirmation, reminders and replay steps are drafts that wait for your approval; late sign-ups get no past-due burst."}

def _j_ev_start(eid):
    from . import webinar_system as W
    return W.load(eid)["when"]["starts"]

def v_lifecycle(ctx, out):
    f = []
    if not out.get("flow_id"): f.append("lifecycle flow did not validate")
    else:
        from . import flows as F
        if F.get_flow(_user_of(ctx.g), out["flow_id"]).get("state") != "disabled": f.append("lifecycle flow is not disabled")
    late = out["probe"][1]["steps"]
    if any(r["step"] == "reminder_24h" and r["state"] != "skipped" for r in late): f.append("late registrant would get a past-due 24h reminder")
    if any(r["state"] == "prepared_suppressed" and r["step"] != "confirmation" for r in out["probe"][2]["steps"]): f.append("buyer would get a pitch")
    for p in out["probe"]:
        for r in p["steps"]:
            if r.get("due") and _in_quiet(r["due"], "Europe/London"): f.append(f"{r['step']} due inside quiet hours")
    return {"ok": not f, "findings": f}

def h_polish_copy(ctx):   # only reached when every prereq passed; _prereq always blocks in this build (see its last line)
    raise goals.Blocked({"blocked": "not available"}, "paid AI copy is not available from the goal engine")


# ---- evaluation (both)
def _b_counts(g):
    from . import webinar_system as W
    ev = _item(g["id"], "event") or {}
    if not ev.get("eid"): return {"registrants": 0}
    try: ppl = W.people(ev["eid"])
    except Exception: ppl = {}
    return {"registrants": len(ppl), "bought": sum(1 for p in ppl.values() if p.get("bought")), "opted_out": sum(1 for p in ppl.values() if p.get("opted_out"))}

def h_evaluate(ctx):
    rows = db.q("SELECT tool, status, output, error FROM goal_steps WHERE run_id=? ORDER BY idx", (ctx.run["id"],))
    st = {r["tool"][3:]: r["status"] for r in rows}; out_ = {r["tool"][3:]: (_j(r["output"], None) or {}) for r in rows}
    blocked = [{"step": k, "why": (out_[k].get("blocked") or out_[k].get("verification", {}).get("findings") or next((r["error"] for r in rows if r["tool"] == "ge_" + k), ""))}
               for k, v in st.items() if v == "blocked"]
    unknown = [e for e in effects(ctx.gid) if e["state"] in ("unknown", "submitted")]
    res = []
    if ctx.plan["outcome"] == "inbound_qualification":
        c = _a_counts(ctx.g)
        for cr in ctx.plan["success_criteria"]:
            if cr["metric"] == "confirmed_bookings": ok, ev = _cmp(c["booked_confirmed"], cr["op"], cr["target"]), f"{c['booked_confirmed']} provider-confirmed"
            elif cr["metric"] == "enquiries_settled": ok, ev = (c["awaiting"] == 0 and c["enquiries"] > 0), f"{c['enquiries']} consented enquiries, {c['awaiting']} still awaiting an answer"
            elif cr["metric"] == "false_confirmations": ok, ev = c["false_confirmations"] == 0, f"{c['false_confirmations']} counted without the provider"
            else: ok, ev = None, "not machine-checkable: reported as written"
            res.append({"id": cr["id"], "text": cr["text"], "met": ok, "evidence": ev})
        counts = c
    elif ctx.plan["outcome"] in GJ.OUTCOMES:
        res, counts, job_todo = GJ.evaluate(ctx.plan["outcome"], ctx.plan, st, out_)
    else:
        counts = _b_counts(ctx.g)
        def stp(k): return st.get(k) == "done" and out_.get(k, {}).get("verification", {}).get("ok", False)
        for cr in ctx.plan["success_criteria"]:
            m = cr["metric"]
            if m == "artifacts_validated": ok, ev = stp("validate_artifacts") and stp("replay"), f"validation {st.get('validate_artifacts')}, replay {st.get('replay')}"
            elif m == "event_timing_valid": ok, ev = stp("schedule"), f"schedule {st.get('schedule')}"
            elif m == "entitlements_consistent": ok, ev = stp("entitlements"), f"entitlements {st.get('entitlements')}"
            elif m == "lifecycle_prepared_suppressed": ok, ev = stp("lifecycle"), f"lifecycle {st.get('lifecycle')} (nothing queued or sent)"
            elif m == "broadcast_claimed": ok, ev = True, "no broadcast or attendance is claimed: the event has not run"
            else: ok, ev = None, "not machine-checkable: reported as written"
            res.append({"id": cr["id"], "text": cr["text"], "met": ok, "evidence": ev})
    checkable = [r for r in res if r["met"] is not None]
    all_met = bool(checkable) and all(r["met"] for r in checkable)
    obligations = []
    if ctx.plan["outcome"] == "inbound_qualification":
        if out_.get("await_go_live", {}).get("flow_state") != "active": obligations.append("review, publish and switch on the qualification flow in Flows")
        if counts.get("offers_drafted"): obligations.append(f"approve or edit {_pl.n(counts['offers_drafted'], 'slot-offer draft')} in your approval queue")
        if counts.get("owner_callbacks"): obligations.append(f"call back {_pl.n(counts['owner_callbacks'], 'qualified person')} (no calendar connected)")
        if counts.get("person"): obligations.append(f"reply to {_pl.n(counts['person'], 'enquiry')} handed to a person")
        if counts.get("pending_claims"): obligations.append(f"{_pl.n(counts['pending_claims'], 'booking claim')} {_pl.verb(counts['pending_claims'], 'is', 'are')} unconfirmed until the calendar confirms them")
    elif ctx.plan["outcome"] in GJ.OUTCOMES:
        obligations += job_todo
    else:
        obligations += ["review the prepared pages and deck", "approve and switch on the lifecycle flow in Flows when ready", "approve the publish card for these exact pages, or publish them through the site builder (separate approval)"]
        obligations.append("no webinar has run: attendance and sales are unknown until it does")
    if ctx.dec.get("stale_source"): obligations.append(ctx.dec["stale_source"])
    status = "met" if all_met and not blocked and not unknown else ("partial" if blocked or unknown else "not_met")
    ev_ = {"status": status, "criteria": res, "counts": counts, "blocked_branches": blocked, "unknown_effects": [{"key": e["key"], "kind": e["kind"], "target": e["target"]} for e in unknown],
           "remaining_obligations": obligations, "plan_version": ctx.v, "at": now(),
           "not_claimed": ["nothing was sent, published, booked or charged by the agent"] + (["no webinar broadcast or attendance"] if ctx.plan["outcome"] == "webinar_funnel" else [])
                          + (["an ad launch only ever runs on your own approval of its spend card"] if ctx.plan["outcome"] == "ads_launch" else [])
                          + ([] if (ctx.plan.get("knowledge") or {}).get("status") == "ok" else ["not every step of this plan is cited from the method pack: " + str((ctx.plan.get("knowledge") or {}).get("why") or (ctx.plan.get("knowledge") or {}).get("status") or "no pack")])}
    _set(ctx.gid, evaluation=ev_)
    return {"evaluation": ev_}

def v_evaluate(ctx, out): return {"ok": True, "findings": []}


HANDLERS = {"inspect": h_inspect, "qualify_design": h_qualify_design, "crm_mapping": h_crm_mapping, "crm_field": h_crm_field, "build_flow": h_build_flow,
            "validate_flow": h_validate_flow, "prepare_slots": h_prepare_slots, "await_go_live": h_await_go_live, "follow_updates": h_follow_updates,
            "inventory": h_inventory, "schedule": h_schedule, "build_event": h_build_event, "build_pages": h_build_pages, "validate_artifacts": h_validate_artifacts,
            "replay": h_replay, "entitlements": h_entitlements, "lifecycle": h_lifecycle, "polish_copy": h_polish_copy, "evaluate": h_evaluate,
            "browser_fallback": h_browser_fallback, "publish_request": h_publish_request, **GJ.HANDLERS}
VERIFY = {**{k[2:]: v for k, v in globals().items() if k.startswith("v_") and callable(v)}, **GJ.VERIFY}
# what each step does to the world (goals.TOOL_META): internal records are idempotent through the effect ledger + read-back by tag;
# the CRM change is the only external write and is NOT idempotent (an exception after it may have acted -> unknown, never replayed)
META = {"inspect": (False, True), "qualify_design": (False, True), "crm_mapping": (False, True), "crm_field": (True, False), "build_flow": (True, True),
        "validate_flow": (False, True), "prepare_slots": (False, True), "await_go_live": (True, True), "follow_updates": (True, True), "inventory": (False, True),
        "schedule": (False, True), "build_event": (True, True), "build_pages": (False, True), "validate_artifacts": (False, True), "replay": (False, True),
        "entitlements": (False, True), "lifecycle": (True, True), "polish_copy": (False, True), "evaluate": (False, True),
        "browser_fallback": (True, True), "publish_request": (True, True), **GJ.META}

def _reconciler(kind):
    """After a crash/restart a side-effecting step whose claim was taken elsewhere is settled from what it left behind (read-only)."""
    def rec(run, step):
        a = _j(step.get("args")); gid = a.get("gid")
        try: g = _goal(gid)
        except NotFound: _sw.note("goal_engine.rec"); return None
        if kind == "build_flow":
            f = _find_flow(g, "qualification")
            if f:
                key = _ekey(gid, "flow", "qualification", {"what": "qualification"})
                if not _effect(key): _effect_begin(g, key, "flow", "qualification", {"what": "qualification"}, a.get("v") or 0, a.get("sid"))
                _effect_settle(key, "completed", ref=f["id"], evidence={"readback": "flow found by tag after restart"})
                _put(gid, "flow:qualification", "flow", {"flow_id": f["id"], "version": 1})
                return {"flow_id": f["id"], "created": False, "reconciled_from": "flows read-back", "verification": {"ok": True, "findings": []}}
            return None
        if kind == "lifecycle":
            f = _find_flow(g, "lifecycle"); lc = _item(gid, "lifecycle")
            if f and lc: return {**lc, "flow_id": f["id"], "reconciled_from": "flows read-back", "verification": {"ok": True, "findings": []}}
            return None
        if kind == "build_event":
            ev = _find_event(gid)
            if ev:
                _put(gid, "event", "event", {"eid": ev["id"]})
                return {"eid": ev["id"], "reused": True, "reconciled_from": "event read-back", "verification": {"ok": True, "findings": []}}
            return None
        if kind == "crm_field":
            rows = db.q("SELECT * FROM ge_effects WHERE goal_id=? AND kind='crm_field'", (gid,))
            if not rows: return None
            A = GA.get(g["adapter"]); out = {}
            for r in rows:
                fld = r["target"].split(":")[-1]
                if r["state"] in ("completed", "accepted"): out[fld] = "exists"; continue
                if A.crm_field_exists(fld): _effect_settle(r["key"], "completed", evidence={"readback": "field present after restart"}); out[fld] = "exists (read back)"
                else: _effect_settle(r["key"], "unknown", evidence={"readback": "not seen after restart"}); return None
            return {"fields": out, "reconciled_from": "CRM read-back", "verification": {"ok": True, "findings": []}}
        if kind in ("await_go_live", "follow_updates"):
            return {"waiting": True, "reconciled_from": "observer step: re-reads state on its next check"}
        return None
    return rec

def register():
    for k in HANDLERS:
        t = f"ge_{k}"
        goals.TOOLS[t] = _tool(k)
        se, idem = META[k]
        goals.TOOL_META[t] = {"side_effects": se, "idempotent": idem}
        if se: goals.RECONCILERS[t] = _reconciler(k)
    goals.SETTLE_TOOLS.add("ge_evaluate")
register()


# ------------------------------------------------------------------------------------------------------------------- after a run settles
def settle(gid):
    """Map the current plan run's state onto the goal: evaluation -> completed / incomplete / partial; final progress event."""
    g = _goal(gid)
    if g["status"] in FINAL or g["status"] == "paused": return g["status"]
    p = db.q("SELECT * FROM ge_plans WHERE goal_id=? AND version=?", (gid, g["version"]), one=True)
    if not p or not p["run_id"]: return g["status"]
    r = db.q("SELECT status FROM goal_runs WHERE id=?", (p["run_id"],), one=True)
    if not r: return g["status"]
    ev = _j(g["evaluation"], None) or {}
    if r["status"] in ("done", "partial", "failed") and ev.get("plan_version") == int(g["version"]):
        to = {"met": "completed", "partial": "partial", "not_met": "incomplete"}[ev["status"]]
        if r["status"] == "failed": to = "failed"
        _status(gid, to, f"evaluation: {ev['status']}")
        db.x("UPDATE ge_plans SET state='finished' WHERE goal_id=? AND version=? AND state IN ('proposed','approved')", (gid, g["version"]))
        g = _goal(gid)
        met = [c for c in ev["criteria"] if c["met"]]
        if to == "completed":
            _emit(g, "outcome_verified", f"Goal reached: {len(met)} of {len(ev['criteria'])} criteria met with evidence. Still yours to do: " + "; ".join(ev["remaining_obligations"][:3]),
                  f"final:{g['version']}", evidence={"version": g["version"], "criteria_met": len(met), "criteria": len(ev["criteria"])}, final=True)
        else:
            _emit(g, "blocker", ("Goal not complete" if to != "partial" else "Goal partly reached") + f": {len(met)} of {len(ev['criteria'])} criteria met. "
                  + (f"Blocked: {'; '.join(str(b['why'])[:80] for b in ev['blocked_branches'][:2])}. " if ev["blocked_branches"] else "")
                  + "Remaining: " + "; ".join(ev["remaining_obligations"][:3]), f"final:{g['version']}:{to}", final=to == "incomplete")
    elif r["status"] == "waiting_approval" and g["status"] in ("executing", "waiting"):
        # B-06b (system-builder): after the plan was approved, a step that opened an approval card (a CRM write, go-live, an ad spend
        # card) left the goal "waiting" as if it were waiting on the outside world. With a card open it is awaiting YOUR approval.
        cards = _open_cards(p["run_id"])
        to = "awaiting_approval" if cards else "waiting"
        if g["status"] != to: _status(gid, to, f"waiting on your approval of {_pl.n(len(cards), 'card')}" if cards else "waiting on an approval or an update")
    return _goal(gid)["status"]

def _open_cards(run_id):
    """Queue ids of approval cards this plan run opened that are still pending (its own agent name, or listed by a waiting step)."""
    ids = [r["id"] for r in db.q("SELECT id FROM queue WHERE agent=? AND status IN ('pending','blocked_guardrail')", (f"goal:{run_id}",))]
    for r in db.q("SELECT tool, status, output FROM goal_steps WHERE run_id=? AND status IN ('waiting_approval','running')", (run_id,)):
        if r["status"] == "running" and not goals.still_waiting(r): continue
        o = _j(r["output"], None) or {}
        if o.get("action_status") == "awaiting": ids.append(f"{r['tool']}:spend_card")   # an ad spend card waiting on your tap
        for q in o.get("queue") or []:
            row = db.q("SELECT status FROM queue WHERE id=?", (q,), one=True)
            if row and row["status"] in ("pending", "blocked_guardrail") and q not in ids: ids.append(q)
    return ids


# ------------------------------------------------------------------------------------------------------------------- events (authenticated)
def sign(secret, ts, raw: bytes) -> str:
    return hmac.new(secret.encode(), str(ts).encode() + b"." + raw, hashlib.sha256).hexdigest()

def ingest(gid, raw: bytes, headers: dict, source_default="crm"):
    """Signed event for one goal: HMAC-SHA256 over '<ts>.<body>' with the goal's secret (x-goal-timestamp / x-goal-signature), 5-minute
    replay window, event id required and deduplicated. Returns (http code, body). Only records it; the follow-through applies it."""
    init()
    try: g = _goal(gid)
    except NotFound: return 404, {"detail": "Not found"}
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    ts, sig = h.get("x-goal-timestamp"), h.get("x-goal-signature")
    try: tsf = float(ts)
    except (TypeError, ValueError): return 401, {"detail": "unsigned"}
    if abs(now() - tsf) > REPLAY_WINDOW: return 401, {"detail": "outside the replay window"}
    if not sig or not hmac.compare_digest(sign(g["secret"], ts, raw), str(sig)): return 401, {"detail": "bad signature"}
    if g["status"] in ("cancelled", "expired", "failed") or (g["status"] == "completed" and g["outcome"] != "webinar_funnel"):
        return 409, {"detail": f"goal is {g['status']}"}
    try: body = json.loads(raw)
    except ValueError: return 400, {"detail": "body must be JSON"}
    if not isinstance(body, dict) or not re.match(r"^[A-Za-z0-9_.:@/+-]{1,200}$", str(body.get("event_id") or "")): return 400, {"detail": "event_id required"}
    kind = str(body.get("type") or ""); src = str(body.get("source") or source_default)
    if kind not in ("enquiry", "reply", "booking", "registration", "purchase", "opt_out"): return 400, {"detail": "unknown event type"}
    if db.q("SELECT COUNT(*) n FROM ge_events WHERE goal_id=?", (gid,), one=True)["n"] >= int(_j(g["limits"]).get("max_events", 500)): return 429, {"detail": "event limit reached"}
    n = db.xn("INSERT OR IGNORE INTO ge_events(tenant,goal_id,event_id,kind,source,data,received) VALUES(?,?,?,?,?,?,?)",
              (tenant_key(), gid, str(body["event_id"]), kind, src, _dump(body.get("data") or {}), now()))
    if n != 1: return 200, {"status": "duplicate"}
    db.x("INSERT INTO ge_checks(goal_id,tenant,kind,due,what,state,created) VALUES(?,?,?,?,?,?,?)", (gid, tenant_key(), "event", now(), f"{kind} {body['event_id']}", "open", now()))
    _wake(gid)
    return 200, {"status": "accepted"}

def _wake(gid):
    """An event arrived: the waiting observer step becomes due now (no open chat or viewer needed; the ticker runs it)."""
    g = _goal(gid)
    p = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, g["version"]), one=True)
    if p and p["run_id"]:
        goals.wake_run(p["run_id"], "ge_follow_updates")

def _apply_b(g, plan, a, kind, d, e):
    from . import webinar_system as W
    ev = _item(g["id"], "event") or {}
    if not ev.get("eid"): return "ignored: no event yet"
    email = str(d.get("email") or "").strip().lower()
    if kind == "registration":
        if not email: return "ignored: no email"
        r = W.register(ev["eid"], d.get("name") or "", email, source="goal-event", demo=bool(a.controlled))
        pv = lifecycle_preview(ev["eid"], [{"email": email, "registered": now(), "tz": d.get("tz")}], replay_ready=bool(_item(g["id"], "replay")))
        _put(g["id"], "reg:" + _subject(g["id"], email), "registrant", {"schedule": pv[0]["steps"], "at": now()})
        cap = (_item(g["id"], "entitlements") or {}).get("capacity")
        n = len(W.people(ev["eid"]))
        if cap and n > int(cap) * 3:
            _put(g["id"], "adaptation", "proposal", {"suggest": "add a second showing", "why": f"{n} registrations for a {cap}-seat course", "authority": "proposal only: needs your approval"})
        return "registered (lifecycle steps prepared, suppressed)"
    if kind in ("purchase", "opt_out"):
        r = W.people(ev["eid"]).get(email)
        if not r: return "ignored: not a registrant"
        if kind == "purchase": W.mark(ev["eid"], r["token"], bought=True)
        else: W.opt_out(ev["eid"], r["token"], by="registrant")
        return f"{kind}: future marketing steps suppressed"
    return "ignored"


# ------------------------------------------------------------------------------------------------------------------- ticker + driver
def tick(at=None):
    """Per workspace: expiry, approval expiry notices, deferred replans, due checks; settle goals whose run finished. Never replays an effect."""
    init(); t = at or now(); n = 0
    tok = _CLOCK.set(t) if at is not None else None
    try:
        for g in db.q("SELECT * FROM ge_goals WHERE tenant=? AND status NOT IN ('completed','cancelled','expired','failed')", (tenant_key(),)):
            g = dict(g)
            try:
                if g["expires"] and t >= float(g["expires"]):
                    p = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (g["id"], g["version"]), one=True)
                    if p and p["run_id"]:
                        try: goals.control(p["run_id"], "cancel", {"username": "goal_engine", "role": "owner"})
                        except Exception: _sw.note("goal_engine.tick")
                    _status(g["id"], "expired", "time limit reached")
                    _emit(g, "canceled", "Goal reached its time limit and stopped. Changes already made stay recorded; nothing more runs.", "expired", final=True)
                    n += 1; continue
                pr = _j(g["pending_replan"], None)
                if pr and g["status"] not in ("paused",):
                    _new_version(g["id"], pr.get("reason") or "replan"); n += 1; continue
                if g["outcome"] == "webinar_funnel" and g["status"] in ("completed", "partial", "waiting", "executing"):
                    if db.q("SELECT 1 FROM ge_events WHERE goal_id=? AND processed IS NULL LIMIT 1", (g["id"],), one=True): n += process_events(g)
                db.x("UPDATE ge_checks SET state='done' WHERE goal_id=? AND state='open' AND due<=?", (g["id"], t))
                settle(g["id"])
            except Exception:
                import traceback; traceback.print_exc()
        # monitoring after readiness (webinar funnels): registrations / purchases / opt-outs keep being applied; no new authority
        for g in db.q("SELECT * FROM ge_goals WHERE tenant=? AND status='completed' AND outcome='webinar_funnel'", (tenant_key(),)):
            try:
                if db.q("SELECT 1 FROM ge_events WHERE goal_id=? AND processed IS NULL LIMIT 1", (g["id"],), one=True): n += process_events(dict(g))
            except Exception:
                import traceback; traceback.print_exc()
        return n
    finally:
        if tok is not None: _CLOCK.reset(tok)

DRIVE_WAIT_S = 30   # how long one drive() stays with steps another worker is running; after that the ticker carries on alone

def drive(gid, at=None, passes=30):
    """Run a goal's current plan synchronously until it waits or ends (tests, chat kick-off). Same code path as the ticker.
    PR 61: when the ticker (or another worker) had already picked up some of the goal's steps, the passes were used up in milliseconds
    and this returned with the goal still "executing", before its approval card existed. It now waits for those steps to finish."""
    tok = _CLOCK.set(at) if at is not None else None; until = time.monotonic() + DRIVE_WAIT_S
    try:
        for _ in range(passes):
            tick(at)
            g = _goal(gid)
            if g["status"] in FINAL or g["status"] == "paused": break
            p = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, g["version"]), one=True)
            if not p or not p["run_id"]: break
            n = goals.step_run(p["run_id"], at)
            if not goals.wait_idle(p["run_id"], until): break
            goals._finish_if_done(p["run_id"])   # the last step may have been the other worker's
            tick(at)
            g2 = _goal(gid)
            if g2["version"] != g["version"]: continue          # a replan from evidence: carry on with the new version
            if g2["status"] in FINAL or g2["status"] == "paused": break
            r = db.q("SELECT status FROM goal_runs WHERE id=?", (p["run_id"],), one=True)["status"]
            if r in goals.FINAL_RUN and not _j(g2["pending_replan"], None):
                settle(gid); break
            if n == 0 and not _j(g2["pending_replan"], None):
                if not goals.moving(p["run_id"], at): break
                with goals._MOVED: goals._MOVED.wait(0.05)   # every slot is taken by other goals: give them a moment
        return _goal(gid)
    finally:
        if tok is not None: _CLOCK.reset(tok)


# ------------------------------------------------------------------------------------------------------------------- views
def _steps_view(run_id, plan, approved=True):
    rows = {(_j(r["args"]).get("sid")): r for r in db.q("SELECT * FROM goal_steps WHERE run_id=? ORDER BY idx", (run_id,))} if run_id else {}
    out = []
    for s in plan["steps"]:
        r = rows.get(s["id"]) or {}
        o = _j(r.get("output"), None) or {}
        if r and (goals.still_waiting(r) or (r["status"] == "running" and not approved and str(o.get("needs") or "").startswith("plan approval"))): r = {**r, "status": "waiting_approval"}
        out.append({**{k: s[k] for k in ("id", "kind", "agent", "label", "deps", "boundary", "effect", "artifacts", "prereqs", "acceptance", "verify", "risk")}, "cites": s.get("cites") or [],
                    "status": r.get("status") or "planned", "error": r.get("error"), "verification": o.get("verification"),
                    "waiting_for": o.get("needs") if r.get("status") == "waiting_approval" else None})
    return out

def view(user, gid, secret=False):
    init()   # before the snapshot: a table made after it started would not be seen
    with db.snapshot(): return _view(user, gid, secret)

def _view(user, gid, secret=False):
    g = _goal_for(user, gid)
    plans = db.q("SELECT goal_id, version, state, plan_hash, scope_hash, reason, run_id, created FROM ge_plans WHERE goal_id=? AND tenant=? ORDER BY version", (gid, tenant_key()))
    cur = _plan(gid, g["version"]) if g["version"] else None
    ap = _j(g["approval"]) or None
    needs = []; ok = True
    if cur:
        ok, why = _approved(g, cur)
        if not ok and any(s["boundary"] == "plan_approval" for s in cur["plan"]["steps"]):
            needs.append({"kind": "plan", "version": cur["version"], "why": why, "covers": "internal work and prepared drafts for this version only"})
        if cur["run_id"]:
            for r in db.q("SELECT id, kind, subject, status FROM queue WHERE agent=? AND status IN ('pending','blocked_guardrail')", (f"goal:{cur['run_id']}",)):
                needs.append({"kind": "item", "queue_id": r["id"], "subject": r["subject"], "card": r["kind"]})
    try:
        from . import task_events as te
        evs = [e for e in te.events(None, g["member"], task_id=f"goal:{gid}", limit=200)]
    except Exception: evs = []
    qs = _j(g["questions"], []); question = None; draft = None
    if g["status"] == "needs_input" and qs:   # ONE clear, answerable question, and how to answer it; with a draft of the plan it unblocks (never an empty plan)
        q = qs[0]
        question = {**{k: q.get(k) for k in ("id", "text", "options", "why", "example")}, "answer_with": ("choice" if q.get("options") else "text"),
                    "how": {"method": "POST", "path": f"/api/mbang/goals/engine/{gid}/answer",
                            "body": ({"question": q["id"], "choice": q["options"][0]["id"]} if q.get("options") else {"question": q["id"], "text": q.get("example") or "your answer"})}}
        if not cur:
            dp = _item(gid, "plan_draft")
            draft = ({**dp, "version": 0, "steps": [{**{k: s.get(k) for k in ("id", "kind", "agent", "label", "deps", "boundary", "effect", "artifacts", "prereqs", "acceptance", "verify", "risk")},
                                                     "cites": s.get("cites") or [], "status": "planned", "error": None, "verification": None, "waiting_for": None} for s in dp["steps"]]} if dp else
                     {"version": 0, "state": "draft_needs_input", "outcome": None, "steps": [], "blocked_on": {"question": q["id"], "text": q["text"]},
                      "draft_note": "No plan yet: each result has its own plan, so I need your choice first. Nothing runs until then."})
    out = {"id": gid, "title": g["title"], "status": g["status"], "why": g.get("why"), "outcome": g["outcome"], "member": g["member"], "question": question,
           "intake": _j(g["intake"]), "facts": _j(g["facts"], []), "questions": _j(g["questions"], []), "decisions": {k: v for k, v in _j(g["decisions"]).items() if k != "log"},
           "version": g["version"], "approval": ap, "approvals_needed": needs, "deadline": g["deadline"], "expires": g["expires"], "limits": _j(g["limits"]),
           "evaluation": _j(g["evaluation"], None) or None, "adapter": GA.describe(GA.get(g["adapter"])) if g["adapter"] else None,
           "plans": [dict(p) for p in plans], "plan": ({**cur["plan"], "version": cur["version"], "state": cur["state"], "plan_hash": cur["plan_hash"], "scope_hash": cur["scope_hash"],
                                                       "steps": _steps_view(cur["run_id"], cur["plan"], ok)} if cur else draft),
           "effects": [{k: e[k] for k in ("key", "kind", "target", "state", "version", "ref")} for e in effects(gid)],
           "progress": [{k: e.get(k) for k in ("seq", "kind", "phase", "summary", "occurred", "action_id", "effect")} for e in evs],
           "checks": [dict(r) for r in db.q("SELECT kind, due, what, state FROM ge_checks WHERE goal_id=? AND state='open' ORDER BY due LIMIT 5", (gid,))],
           "created": g["created"], "updated": g["updated"]}
    if secret and _is_owner(user): out["event_secret"] = g["secret"]
    return out

def _evaluation_view(user, gid):
    """GET .../{gid}/evaluation. Audit 596beae5 item 19: while a goal waits on an approval there is no evaluation yet, and the route
    answered with no criteria at all. Now every success criterion of the current plan is listed with met false and the reason
    "waiting on approval of <queue id>" (the cards it waits on; "plan v<n>" when it is the plan itself). It is marked provisional and
    is never stored: view() still shows evaluation null until the evaluate step has really run."""
    v = view(user, gid)
    ev = v["evaluation"]
    if (ev and ev.get("criteria")) or v["status"] not in ("executing", "awaiting_approval", "waiting"): return {"status": v["status"], "evaluation": ev}
    qids = [n["queue_id"] for n in v["approvals_needed"] if n.get("kind") == "item"]
    plan_need = next((n for n in v["approvals_needed"] if n.get("kind") == "plan"), None)
    cur = _plan(gid, v["version"]) if v["version"] else None
    if cur and cur["run_id"]:   # cards a waiting step opened under another agent name (e.g. an ad spend card)
        for r in db.q("SELECT status, output FROM goal_steps WHERE run_id=? AND status IN ('waiting_approval','running') ORDER BY idx", (cur["run_id"],)):
            if r["status"] == "running" and not goals.still_waiting(r): continue
            for q in (_j(r["output"], None) or {}).get("queue") or []:
                if q in qids: continue
                row = db.q("SELECT status FROM queue WHERE id=?", (q,), one=True)
                if row and row["status"] in ("pending", "blocked_guardrail"): qids.append(q)
    if not qids and not plan_need: return {"status": v["status"], "evaluation": ev}
    what = ", ".join(str(q) for q in qids)
    if plan_need: what = (what + " and " if what else "") + f"plan v{plan_need['version']}"
    why = f"waiting on approval of {what}"
    crit = [{"id": c.get("id"), "text": c.get("text"), "met": False, "reason": why, "evidence": why} for c in ((v.get("plan") or {}).get("success_criteria") or [])]
    return {"status": v["status"], "evaluation": {"status": "waiting", "provisional": True, "criteria": crit, "plan_version": v["version"],
                                                  "waiting_on": {"queue_ids": qids, "plan_version": plan_need["version"] if plan_need else None},
                                                  "remaining_obligations": [why], "at": now()}}

def evaluation_view(user, gid):
    """B-06c (system-builder): the owner always reads the goal's written success criteria back, at the top level as well as inside
    'evaluation'. Before the evaluate step has run (and with no approval to wait on) each one is listed met false with the goal's own
    status as the reason, marked provisional; a goal with no plan yet lists the criteria it was given at intake.
    PR 61: the status, the cards and the criteria all come from one moment, so the ticker can't change one of them halfway."""
    init()
    with db.snapshot(): return _evaluation_now(user, gid)

def _evaluation_now(user, gid):
    out = _evaluation_view(user, gid)
    ev = out.get("evaluation") or None
    crit = (ev or {}).get("criteria") or []
    if not crit:
        v = view(user, gid)
        plan = v.get("plan") or {}
        src = plan.get("success_criteria") or [{"id": f"intake_{i}", "text": str(t)} for i, t in enumerate((v.get("intake") or {}).get("success_criteria") or [], 1)]
        why = f"not evaluated yet: the goal is {str(v['status']).replace('_', ' ')}" + (f" ({v.get('why')})" if v.get("why") else "")
        crit = [{"id": c.get("id"), "text": c.get("text"), "met": False, "reason": why, "evidence": why} for c in src if isinstance(c, dict)]
        if crit and not ev: out = {**out, "evaluation": {"status": "not_evaluated", "provisional": True, "criteria": crit, "plan_version": v.get("version")}}
    return {**out, "criteria": crit}

def list_goals(user):
    init(); goals._ensure()
    if _is_owner(user): rows = db.q("SELECT id, title, status, outcome, version, member, updated FROM ge_goals WHERE tenant=? AND id NOT IN (SELECT id FROM goal_archive) ORDER BY updated DESC LIMIT 100", (tenant_key(),))
    else: rows = db.q("SELECT id, title, status, outcome, version, member, updated FROM ge_goals WHERE tenant=? AND member=? AND id NOT IN (SELECT id FROM goal_archive) ORDER BY updated DESC LIMIT 100", (tenant_key(), _who(user)))
    return [dict(r) for r in rows]

def plan_version(user, gid, version):
    _goal_for(user, gid); p = _plan(gid, version)
    return {**p["plan"], "version": p["version"], "state": p["state"], "plan_hash": p["plan_hash"], "scope_hash": p["scope_hash"], "reason": p["reason"],
            "steps": _steps_view(p["run_id"], p["plan"])}

def summary(user, gid):
    """Chat milestones + final summary grounded in the durable task events (never in model text)."""
    v = view(user, gid); keep = ("milestone", "approval_requested", "intervention_needed", "blocker", "outcome_verified", "outcome_unknown", "canceled", "observation")
    lines = [e["summary"] for e in v["progress"] if e["kind"] in keep]
    ev = v["evaluation"] or {}
    return {"status": v["status"], "milestones": lines[-12:], "evaluation": ev.get("status"), "remaining": ev.get("remaining_obligations") or [],
            "blocked": ev.get("blocked_branches") or [], "approvals_needed": v["approvals_needed"]}


# ------------------------------------------------------------------------------------------------------------------- chat entry point (A4)
# A plain chat message that is an OUTCOME with a measurable target ("get me 10 qualified booked calls a month for my coaching offer by
# December", "book 4 discovery calls a week from my inbound leads") comes here, to the same intake() the HTTP route uses: it builds the intake
# body from the message (outcome, success criteria, deadline, scope words) and creates the goal record exactly as POST /goals/engine would.
# Precedence: goals.route_chat (hire / find prospects + draft openers / launch) is checked first, so one message never starts two engines;
# questions ("how do I ...") and negations never start anything. A decisive missing fact (the deadline, or the measurable target) is ASKED
# for, never invented: the partial intake waits in ge_chat_intake for the member's next message in that chat (one hour), then is dropped.
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_MON_RX = "|".join(m[:3] + r"\w*" for m in MONTHS)
_NOUN = r"(calls?|bookings?|appointments?|assessments?|consultations?|clients?|customers?|enquir(?:y|ies)|inquir(?:y|ies)|registrations?|registrants?|sign-?ups?|attendees?|students?|members?|sales|deals?)"
R_CHAT_METRIC = re.compile(r"(?<![£$€,\d.])\b(\d{1,4})\s+(?:more\s+)?(?:(?:new|extra|qualified|booked|confirmed|paying|discovery|sales|strategy|consult\w*|assessment|intro|inbound|live|free|paid)\s+){0,3}" + _NOUN
                           + r"(?:\s+(?:a|per|each|every)\s+(?:week|month|quarter|day))?", re.I)
R_CHAT_NOUN = re.compile(r"\b(?:more|new|extra)\s+(?:(?:qualified|booked|confirmed|paying|discovery|sales)\s+){0,2}" + _NOUN + r"\b", re.I)
R_CHAT_WANT = re.compile(r"\b(?:get|book|land|bring|generate|fill|win|close|sign|qualify|convert|deliver|hit|reach|add|enrol|enroll|register|i want|i need|we want|we need|help me get|aim for|target)\b", re.I)
R_CHAT_SCOPE = re.compile(r"\b(?:for|from|using|with|through|via)\s+(?:my|our)\s+([a-z][\w' -]{1,40}?)(?=\s+(?:by|before|until|till|within|in|over|a|per|each|every|and|so|this|next)\b|[.,;!?]|$)", re.I)
R_DL_MONTH = re.compile(r"\b(?:by|before|until|till|no later than)\s+(?:the\s+)?(?:end\s+of\s+(?:the\s+)?)?(?:(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?)?(" + _MON_RX + r")(?:\s+(\d{1,2})(?:st|nd|rd|th)?)?(?:,?\s+(\d{4}))?\b", re.I)
R_DL_ISO = re.compile(r"\b(?:by|before|until|till|no later than)\s+(\d{4})-(\d{2})-(\d{2})\b", re.I)
R_DL_IN = re.compile(r"\b(?:within|in|over|inside)\s+(?:the\s+next\s+)?(\d{1,3})\s+(day|week|month)s?\b", re.I)
R_DL_END = re.compile(r"\b(?:by\s+(?:the\s+)?end\s+of\s+(?:the\s+|this\s+)?|this\s+)(week|month|quarter|year)\b|\bby\s+next\s+(week|month|quarter)\b", re.I)
R_DL_BARE = re.compile(r"^\s*(?:by\s+|before\s+|the\s+)?(?:end\s+of\s+(?:the\s+)?)?(?:(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?)?(" + _MON_RX + r")(?:\s+(\d{1,2})(?:st|nd|rd|th)?)?(?:,?\s+(\d{4}))?\s*[.!]?\s*$", re.I)
CHAT_PENDING_S = 3600
R_OLD_RUNNER = re.compile(r"\b(?:on auto-?pilot|autopilot|swarm|team of agents|agent team|run my agency|goal run|start a goal|goal runner|run (?:this|it) as a goal)\b", re.I)

def _month_end(y, m):
    return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).day

def chat_deadline(text, today=None):
    """The deadline a chat message states, as an ISO local date-time (23:59 Europe/London on that day), or None. A rate ('a month', 'per week')
    is a success criterion, not a deadline. 'by December' is the end of the next December; a date already past rolls to next year."""
    t = str(text or ""); today = today or dt.datetime.fromtimestamp(now(), ZoneInfo("Europe/London")).date()
    def _end(d):
        if d <= today: return None   # same-day or already past: ask for a later date, never record today
        return f"{d.isoformat()}T23:59:00"
    m = R_DL_ISO.search(t)
    if m:
        try: return _end(dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError: _sw.note("goal_engine.chat_deadline"); return None
    m = R_DL_MONTH.search(t) or R_DL_BARE.match(t)
    if m:
        mon = next((i + 1 for i, name in enumerate(MONTHS) if name.startswith(m.group(2)[:3].lower())), None)
        day = int(m.group(1) or m.group(3) or 0); year = int(m.group(4)) if m.group(4) else None
        if mon:
            y = year or today.year
            d = min(day, _month_end(y, mon)) if day else _month_end(y, mon)
            cand = dt.date(y, mon, d)
            if year is None and cand < today: cand = dt.date(y + 1, mon, min(d, _month_end(y + 1, mon)))
            return _end(cand)
    m = R_DL_IN.search(t)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        if n <= 0: return None
        if unit == "day": return _end(today + dt.timedelta(days=n))
        if unit == "week": return _end(today + dt.timedelta(weeks=n))
        mon = today.month - 1 + n; y = today.year + mon // 12; mon = mon % 12 + 1
        return _end(dt.date(y, mon, min(today.day, _month_end(y, mon))))
    m = R_DL_END.search(t)
    if m:
        unit = (m.group(1) or m.group(2)).lower(); nxt = bool(m.group(2))
        if unit == "week": d = today + dt.timedelta(days=6 - today.weekday() + (7 if nxt else 0))
        elif unit == "month":
            mon = today.month + (1 if nxt else 0); y = today.year + (mon > 12); mon = (mon - 1) % 12 + 1; d = dt.date(y, mon, _month_end(y, mon))
        elif unit == "quarter":
            qm = ((today.month - 1) // 3 + 1) * 3 + (3 if nxt else 0); y = today.year + (qm > 12); qm = (qm - 1) % 12 + 1; d = dt.date(y, qm, _month_end(y, qm))
        else: d = dt.date(today.year, 12, 31)
        return _end(d)
    return None

def _outside_quotes(text):
    return re.sub(r"""“[^”]*”|‘[^’]*’|"[^"]*"|(?<!\w)'[^'\n]*'(?!\w)""", " ", text or "")


def parse_chat_goal(text):
    """-> {'outcome', 'criteria', 'deadline', 'scope', 'noun', 'complete'} when the message states an outcome with a measurable target and/or
    a deadline, else None. 'complete' is True only when BOTH the measurable target and the deadline are present."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = _outside_quotes(t)
    if not t or not R_CHAT_WANT.search(t): return None
    crit = [m.group(0).strip() for m in R_CHAT_METRIC.finditer(t)]
    dl = chat_deadline(t)
    nm = R_CHAT_METRIC.search(t) or R_CHAT_NOUN.search(t)
    noun = (nm.group(nm.lastindex) if nm and nm.lastindex else "").lower()
    if not crit and not (dl and noun): return None
    outcome = re.sub(r"^\s*(?:please\s+|can you\s+|could you\s+|would you\s+|i (?:want|need) you to\s+|help me\s+)+", "", t, flags=re.I).strip(" .!")
    return {"outcome": outcome[:500], "criteria": crit[:5], "deadline": dl, "scope": [s.strip() for s in R_CHAT_SCOPE.findall(t)][:5], "noun": noun or "results",
            "complete": bool(crit and dl)}

def _ask_as_outcome(t):
    """'Can you get me more clients?' is recorded as 'get me more clients' (the member's words, without the polite opener)."""
    return re.sub(r"^\s*(?:please\s+|can you\s+|could you\s+|would you\s+|will you\s+|i (?:want|need) you to\s+|help me\s+)+", "", str(t or ""), flags=re.I).strip(" .!?") or str(t or "").strip()

def chat_intake_body(p):
    """The intake() body the HTTP client would have sent for this parsed chat message (nothing invented: only what the member said)."""
    body = {"outcome": p["outcome"], "success_criteria": list(p.get("criteria") or []), "scope": list(p.get("scope") or []), "business_context": {"source": "chat"}}
    if p.get("deadline"): body["deadline"] = p["deadline"]
    return body

def _chat_key(tid, user): return (tenant_key(), str(tid or ""), _who(user))
def chat_pending(tid, user):
    init(); k = _chat_key(tid, user)
    r = db.q("SELECT body, created FROM ge_chat_intake WHERE tenant=? AND thread=? AND member=?", k, one=True)
    if not r: return None
    if now() - float(r["created"] or 0) > CHAT_PENDING_S: chat_pending_clear(tid, user); return None
    return _j(r["body"], None)
def chat_pending_set(tid, user, p):
    init(); k = _chat_key(tid, user)
    db.x("INSERT OR REPLACE INTO ge_chat_intake(tenant, thread, member, body, created) VALUES(?,?,?,?,?)", (*k, _dump(p), now()))
def chat_pending_clear(tid, user):
    init(); db.x("DELETE FROM ge_chat_intake WHERE tenant=? AND thread=? AND member=?", _chat_key(tid, user))

def _chat_merge(pend, text):
    """The member's next message answers the one missing fact: a deadline, or a measurable target (a count, with or without the noun)."""
    p = dict(pend); t = str(text or "").strip()
    if not p.get("deadline"):
        dl = chat_deadline(t)
        if dl: p["deadline"] = dl
    if not p.get("criteria"):
        m = R_CHAT_METRIC.search(t) or re.match(r"^\s*(\d{1,4})(?:\s+(?:a|per|each|every)\s+(?:week|month|quarter|day))?\s*[.!]?\s*$", t, re.I)
        if m:
            c = m.group(0).strip(" .!")
            if not R_CHAT_METRIC.search(t): c = re.sub(r"^(\d{1,4})", lambda g: f"{g.group(1)} {p.get('noun') or 'results'}", c)
            p["criteria"] = [c]
    p["complete"] = bool(p.get("criteria") and p.get("deadline"))
    if (p.get("deadline"), p.get("criteria")) != (pend.get("deadline"), pend.get("criteria")) and t not in (p.get("said") or []):
        p["said"] = [*(p.get("said") or []), t[:600]][-6:]   # the answer that carried the fact: a target given in a reply is the member's own, not invented
    return p

_REVIEW_COPY = re.compile(r"\b(?:rate|review|critique|score|rewrite|feedback on|grade|improve)\b[^.?!\n]{0,40}\b(?:hook|headline|opening|script|copy|vsl|ad|email)\b"
                          r"|\b(?:hook|headline|opening|script|copy)\b.{0,140}?\b(?:score|rewrite|rate|critique|review)\b", re.I | re.S)
_ADVICE_OPEN = re.compile(r"^\s*(?:(?:so|ok(?:ay)?|hey|hi|hiya|quick(?:\s+(?:one|question))?)[,:]?\s+)*(?:what|which|why|when|where|how|should)\b", re.I)
_DO_REQUEST = re.compile(r"\b(?:get|book|land|find|build|make|write|create|draft|set\s+up|launch|hire)\s+(?:me\s+)?(?:\d+\b|an?\b|the\b|my\b|our\b|more\b|some\b|clients?\b|customers?\b|bookings?\b|calls?\b|leads?\b)", re.I)

# 14 Dec (live hunt): "Can you build me a webinar?" was taken as an outcome goal ("By when do you want this?"). Asking for a thing to be
# made (a webinar, a deck, an email, an ad ...) is a build request for the builders, unless it already names a count and a deadline.
_BUILD_THING = re.compile(r"\b(?:give|share|suggest|send|come up with|hand me|build|make|write|create|draft|design|put together|prepare)\s+(?:me\s+|us\s+)?(?:an?\s+|the\s+|my\s+|our\s+|some\s+)?(?:[\w-]+\s+){0,6}?"
                          r"(?:objection(?:[- ]handling)?|rebuttals?|talking points?|frameworks?|plans?|webinars?|workshops?|masterclass(?:es)?|slide\s?decks?|slides|decks?|presentations?|vsls?|video sales letters?|ads?|adverts?|emails?|email sequences?|"
                          r"sequences?|landing pages?|sales pages?|funnels?|scripts?|hooks?|headlines?|posts?|captions?|carousels?|lead magnets?|offers?|proposals?|"
                          r"onboarding (?:plan|pack)|content (?:plan|calendar))\b", re.I)

# 15 Dec round: "I need more sales" got a general three-channel plan and no goal, while "Can you get me more clients?" started goal setup.
# A member who says they need or want more of an outcome (sales, clients, bookings ...) is stating the outcome: goal setup asks for the
# number and the date. A how-to, a question and a build request keep their own routes.
_BARE_WANT = re.compile(r"^\W*(?:(?:hey|hi|hello|ok(?:ay)?|so|right|honestly|basically|urgent)\W+)*(?:i|we)(?:\s+(?:really|just|badly|still|only|desperately))?\s+"
                        r"(?:need|want|would\s+like|'?d\s+like)\s+(?:to\s+(?:get|have|make|win|land|book|see)\s+)?(?:more|new|extra)\s+"
                        r"(?:(?:qualified|booked|confirmed|paying|discovery|sales)\s+){0,2}" + _NOUN + r"\b[^?\n]{0,70}$", re.I)

def bare_want(text):
    """True for "I need more sales" / "we want more bookings for the clinic": an outcome the member wants, with no question and no build in it."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or len(t.split()) > 14 or "?" in t or not _BARE_WANT.search(t): return False
    if re.search(r"\bhow\s+(?:do|can|should|would|to)\b|\b(?:build|write|make|create|draft|design|review|check|fix|show|tell|explain)\b", t, re.I): return False
    return True

def _want_as_outcome(t):
    """'I need more sales' is recorded as 'Get more sales' (the member's words, without 'I need')."""
    s = re.sub(r"^\W*(?:(?:hey|hi|hello|ok(?:ay)?|so|right|honestly|basically|urgent)\W+)*(?:i|we)(?:\s+(?:really|just|badly|still|only|desperately))?\s+"
               r"(?:need|want|would\s+like|'?d\s+like)\s+(?:to\s+(?:get|have|make|win|land|book|see)\s+)?", "", str(t or ""), flags=re.I).strip(" .!")
    return ("Get " + s) if s else str(t or "").strip()

def _new_piece(t):
    """True when the message asks for a piece of work to be made ("Write 3 posts for this week") and is not itself a goal with a
    target and a date ("Get me 10 booked calls a month by March" stays a goal)."""
    if not _BUILD_THING.search(t): return False
    try: return not parse_chat_goal(t)
    except Exception as e:
        from . import swallowed as _sw
        _sw.note("goal_engine._new_piece", e); return True

def build_not_goal(text):
    """True when the member asks for a piece of work to be made, with no target and date of their own in the same message."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or not _BUILD_THING.search(t): return False
    return not (R_CHAT_METRIC.search(t) and chat_deadline(t))

# Sweep 15 Dec: "Could my leads get an email about the new class from you?" asks whether the assistant can send. It opened goal setup
# ("By when do you want this?") because of "get an". Someone else receiving a message is not the member asking for an outcome.
_THEY_RECEIVE = re.compile(r"\b(?:my|our|the|their|these|those|all)\s+(?:[\w'-]+\s+){0,3}?(?:get|receive)\s+(?:an?|the|my|our|some|any)\s+(?:[\w-]+\s+){0,2}?"
                           r"(?:e-?mails?|messages?|texts?|sms|dms?|reminders?|newsletters?|notifications?|repl(?:y|ies)|follow-?ups?)\b", re.I)

def advice_not_goal(text):
    """True for a question or a request for advice. A goal starts only when the member asks for something to be done or built.
    A statement that already names a count and a deadline stays a goal, even if it opens with 'What'."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t: return False
    if t.endswith("?") and _DO_REQUEST.search(_THEY_RECEIVE.sub(" ", t)):
        # 14 Dec (live hunt): "What should I post every day to get more enquiries?" asks what the MEMBER should do. It opened goal
        # setup ("By when do you want this?") because of "get more". A question that opens with what / how / should is advice,
        # unless it already names a count and a deadline. "Can you get me more clients?" still starts a goal.
        if not _ADVICE_OPEN.search(t): return False
        if R_CHAT_METRIC.search(t) and chat_deadline(t): return False
    if t.endswith("?"): return True
    if _ADVICE_OPEN.search(t) and not _DO_REQUEST.search(t):
        if R_CHAT_METRIC.search(t) and chat_deadline(t): return False
        return True
    return False

def _stated_criteria(outcome, criteria):
    """Keep a success line only when every number in it was written by the member. Never invent '1 booking'."""
    blob = str(outcome or "")
    out = []
    for c in criteria or []:
        s = str(c).strip()
        nums = re.findall(r"\d+", s)
        if s and nums and all(n in blob for n in nums): out.append(s)
    return out

def _future_deadline(iso, today=None):
    if not iso: return None
    today = today or dt.datetime.fromtimestamp(now(), ZoneInfo("Europe/London")).date()
    try: d = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        _sw.note("goal_engine._future_deadline")
        return None
    return iso if d > today else None

def route_chat(text, tid, user):
    """agent.plan() hook: (plan, 'fast') when this message is an outcome request for the closed-loop engine, else None (the older task runner
    and every other route keep their phrasings). Checked BEFORE goals.route_chat in agent.py, so it yields to that router's own matches."""
    from . import intent_gate
    text = _outside_quotes(text)
    if intent_gate.inline(text) or _BUILD_THING.search(text): return None
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) > 240 and "\n" not in str(text or "").strip() and "[Attached " not in t:
        # 15 Dec next round: two paragraphs of background, then "Can you get me more clients?": the ask is the last sentence
        last = re.split(r"(?<=[.!?])\s+", t)[-1].strip()
        if last != t and 8 <= len(last) <= 200 and (bare_want(last) or (last.endswith("?") and _DO_REQUEST.search(last)) or parse_chat_goal(last)):
            r = route_chat(last, tid, user)
            if r: return r
    if not t or len(t) > 600 or (user or {}).get("role") not in ("owner", "coach"): return None
    if goals.NOT_ASK.search(t) or goals.NOT_DO.search(t) or "[Attached " in t or goals.route_chat(t, tid, user): return None
    if re.search(r"\bhow\s+(?:do|can|should|would|to)\s+i\b", t, re.I): return None   # t963u: a how-to (even after a preface) is answered, never taken on as a goal
    if advice_not_goal(t): return None   # "What should I change first this week?" is advice, not a goal
    try: _pending_now = chat_pending(tid, user)
    except Exception: _pending_now = None
    if not _pending_now and build_not_goal(t): return None   # "Can you build me a webinar?" goes to the builder, never to goal setup
    # Evening 15 Dec, item 7: goal setup had asked "By when do you want this?" and the member's next message, "Write 3 posts for this
    # week", was taken as the deadline ("this week"). A request to make a piece of work is a new request for the builders, also while
    # a goal question is open. The open question stays open: a later "by 31 March" still answers it.
    if _pending_now and _new_piece(t): return None
    if R_OLD_RUNNER.search(t) or goals.R_GOAL_STATUS.search(t) or goals.R_GOAL_CTRL.search(t): return None   # the swarm runner named by name stays its own
    if _REVIEW_COPY.search(t): return None   # t919u: "Here's my VSL opening: 'Get 30 booked calls...'. Score it and rewrite it." is a review, not a goal
    try: pend = chat_pending(tid, user)
    except Exception: pend = None
    p = parse_chat_goal(t)
    if not p and t.endswith("?") and _DO_REQUEST.search(t):
        nm = R_CHAT_NOUN.search(t)
        noun = (nm.group(nm.lastindex) if nm and nm.lastindex else "results").lower()
        p = {"outcome": _ask_as_outcome(t)[:500], "criteria": [], "deadline": None, "scope": [], "noun": noun, "complete": False}
    if not p and not pend and bare_want(t):   # "I need more sales": the outcome is stated; setup asks for the number and the date
        nm = R_CHAT_NOUN.search(t)
        noun = (nm.group(nm.lastindex) if nm and nm.lastindex else "results").lower()
        p = {"outcome": _want_as_outcome(t)[:500], "criteria": [], "deadline": None, "scope": [s.strip() for s in R_CHAT_SCOPE.findall(t)][:5], "noun": noun, "complete": False}
    if pend and not (p and p.get("complete")):
        merged = _chat_merge(pend, t)
        if merged != pend: return {"action": "tools", "say": "", "calls": [{"tool": "goal_engine_intake", "parsed": merged}]}, "fast"
    if not p:
        # The member repeats the target right after the goal was recorded in this chat ("5 new clients in total by 31 January 2027."):
        # show the goal that exists; never start a second one and never hand the sentence to another builder.
        if not pend and R_CHAT_METRIC.search(t) and chat_deadline(t) and len(t) <= 160:
            gid = _recent_chat_goal(tid, user)
            if gid: return {"action": "tools", "say": "", "calls": [{"tool": "goal_engine_intake", "existing": gid}]}, "fast"
        if not pend and (R_CHAT_METRIC.search(t) or chat_deadline(t)) and len(t) <= 160 and not _new_piece(t):
            # 15 Dec next round: "get me more clients" got the one free question, and the answer "in 6 weeks, 20 new clients." was coached
            # instead of recorded. A number and a date right after a vague goal ask are that goal's target and deadline.
            prev = _vague_ask_before(tid, t)
            if prev:
                nm = R_CHAT_NOUN.search(t) or R_CHAT_NOUN.search(prev)
                noun = (nm.group(nm.lastindex) if nm and nm.lastindex else "results").lower()
                out0 = (_want_as_outcome(prev) if bare_want(prev) else _ask_as_outcome(prev)).strip()
                if len(out0.split()) < 2: out0 = (out0 + " my business").strip()   # "help me grow" -> "grow my business", never a one-word goal
                merged = _chat_merge({"outcome": out0[:500], "criteria": [], "deadline": None, "scope": [], "noun": noun, "complete": False}, t)
                if merged.get("complete") or ((merged.get("deadline") or merged.get("criteria")) and len(t) <= 80):   # one of the two facts: setup asks for the other
                    return {"action": "tools", "say": "", "calls": [{"tool": "goal_engine_intake", "parsed": merged}]}, "fast"
        return None
    if p.get("complete") and not pend:   # 15 Dec next round: the same goal ask sent twice (a double click, a resend) made two goals
        gid = _recent_chat_goal(tid, user, same=p)
        if gid: return {"action": "tools", "say": "", "calls": [{"tool": "goal_engine_intake", "existing": gid}]}, "fast"
    return {"action": "tools", "say": "", "calls": [{"tool": "goal_engine_intake", "parsed": p}]}, "fast"

def _vague_ask_before(tid, current, only_free=False):
    """The member's previous message in this chat when it was a vague goal ask ("get me more clients", "I need more sales"), else None."""
    if tid in (None, ""): return None
    try:
        from . import agent, operator_brain
        hist = [(h.get("role"), str(h.get("text") or "").strip()) for h in agent._hist(tid, 8)]
        while hist and hist[-1][0] != "user" and not hist[-1][1]: hist = hist[:-1]   # the reply being written now is an empty row
        if hist and hist[-1][0] == "user" and re.sub(r"\s+", " ", hist[-1][1]) == re.sub(r"\s+", " ", str(current or "").strip()): hist = hist[:-1]
        if len(hist) < 2 or hist[-1][0] != "assistant" or hist[-2][0] != "user": return None
        asked, prev = hist[-1][1], hist[-2][1]
        free_q = asked.startswith(agent.VAGUE_REPLY[:60]) or str(getattr(operator_brain, "CHAT_GOAL_FREE", "\x00"))[:60] in asked
        if prev and len(prev) <= 200 and "\n" not in prev and (free_q or bare_want(prev)): return prev if not only_free or free_q else None
    except Exception: _sw.note("goal_engine._vague_ask_before")
    return None

def _recent_chat_goal(tid, user, within=CHAT_PENDING_S, same=None):
    """The id of an open goal this member recorded from THIS chat in the last hour, or None. `same`: only a goal with this outcome and
    these success criteria (the same ask sent twice)."""
    if tid in (None, ""): return None
    try:
        init()
        rows = db.q("SELECT id, intake FROM ge_goals WHERE tenant=? AND member=? AND created>? AND status NOT IN ('completed','cancelled','expired','failed') ORDER BY created DESC LIMIT 10",
                    (tenant_key(), _who(user), now() - within))
    except Exception:
        _sw.note("goal_engine._recent_chat_goal"); return None
    for r in rows:
        it = _j(r["intake"])
        if str((it.get("business_context") or {}).get("thread")) != str(tid): continue
        if same is not None:
            n = lambda s: re.sub(r"\W+", " ", str(s or "").lower()).strip()
            if n(it.get("outcome")) != n(same.get("outcome")) or [n(c) for c in it.get("success_criteria") or []] != [n(c) for c in same.get("criteria") or []]: continue
        return r["id"]
    return None

def _chat_card(turn, v):
    """The chat card mirrors what the Goals view (web/src/views/GoalRuns.tsx) reads from GET /goals/engine/{id}: id, title, status, the one
    open question, approvals needed, version and deadline; the view itself is the place to answer, approve and follow."""
    q = (v.get("questions") or [None])[0]
    turn.emit({"t": "card", "kind": "goal_engine", "id": v["id"], "title": v["title"], "status": v["status"], "outcome": v.get("outcome"),
               "version": v.get("version"), "deadline": v.get("deadline"), "question": q, "approvals_needed": v.get("approvals_needed") or [],
               "steps": len(((v.get("plan") or {}).get("steps")) or []), "intake": {k: v["intake"].get(k) for k in ("success_criteria", "scope", "deadline")} if v.get("intake") else {},
               "href": "#/goal-engine"})

def t_goal_engine_intake(turn, sid, c, user):
    """Chat tool: create the goal through intake() (the HTTP path's function), or ask for the one decisive missing fact. Never starts an external
    effect: intake only records the goal and its first plan version; anything that acts for the member still waits for its own approval."""
    tid = getattr(turn, "tid", None)
    if c.get("existing"):
        try: v = view(user, c["existing"])
        except (NotFound, GoalError): v = None
        if v:
            turn.step(sid, label=f"Already recorded: {_preview(v['title'], 80)}", status="done", tool="goal_engine_intake", detail=str(v["status"]).replace("_", " "))
            _chat_card(turn, v)
            turn.say(f"That goal is already recorded: \"{v['title']}\". Open it in Goals to answer its question and follow it. I haven't started a second one.")
            return {"tool": "goal_engine_intake", "goal_id": v["id"], "status": v["status"], "final": True}
    p = dict(c.get("parsed") or {})
    p["criteria"] = _stated_criteria(" ".join([str(p.get("outcome") or ""), *[str(x) for x in (p.get("said") or [])]]), p.get("criteria"))
    p["deadline"] = _future_deadline(p.get("deadline"))
    if not (p.get("criteria") and p.get("deadline")):
        try: chat_pending_set(tid, user, p)
        except Exception: _sw.note("goal_engine.t_goal_engine_intake")
        if not p.get("deadline"):
            q = ("By when do you want this? Give me a date or a window (for example 'by 31 March', 'by the end of June' or 'within 8 weeks'). "
                 "I won't pick a deadline for you.")
            lab = "Need the deadline before I take this on"
        else:
            q = (f"How many {p.get('noun') or 'results'} count as success, and over what period (for example '10 booked calls a month')? "
                 "I won't invent the number.")
            lab = "Need the measurable target before I take this on"
        turn.step(sid, label=lab, status="done", tool="goal_engine_intake", detail="nothing started yet")
        turn.question(q, [])
        return {"tool": "goal_engine_intake", "asked": "deadline" if not p.get("deadline") else "criteria", "final": True}
    turn.step(sid, label="Taking the goal into the goal engine", status="running", tool="goal_engine_intake")
    body = chat_intake_body(p)
    if tid is not None:
        bc = dict(body.get("business_context") or {}); bc["thread"] = tid; body["business_context"] = bc
    try: v = intake(user, body)
    except (PermissionError, OverflowError, GoalError, TransitionError) as e:
        turn.step(sid, label="Couldn't take the goal on", status="blocked", tool="goal_engine_intake"); turn.say(str(e)); return {"tool": "goal_engine_intake", "final": True}
    try: chat_pending_clear(tid, user)
    except Exception: _sw.note("goal_engine.t_goal_engine_intake")
    q = (v.get("questions") or [None])[0]
    turn.step(sid, label=f"Goal recorded: {_preview(v['title'], 80)}", status="done", tool="goal_engine_intake", detail=_PLAIN_STATUS.get(v["status"], v["status"].replace("_", " ").capitalize()))   # v6 P1-16: no plan number or state name in the chat
    _chat_card(turn, v)
    when = dt.datetime.fromtimestamp(float(v["deadline"]), ZoneInfo("Europe/London")).strftime("%d %b %Y") if v.get("deadline") else "no deadline"
    turn.say(f"Taken on as a goal: \"{v['title']}\" (success: {'; '.join(p['criteria'])}; by {when}). "
             + (f"One question before I plan: {q['text']} Answer it in Goals. " if q else "I'm reading your saved context and accounts and preparing the first plan. ")
             + "Nothing is sent, published or spent from this: anything that acts for you waits for your approval in Goals and the approval queue.")
    return {"tool": "goal_engine_intake", "goal_id": v["id"], "status": v["status"], "final": True}

TOOLS_CHAT = {"goal_engine_intake": t_goal_engine_intake}
LABELS_CHAT = {"goal_engine_intake": "Goal engine"}
