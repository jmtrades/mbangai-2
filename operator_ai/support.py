"""attribution-v1 step 3: member support that keeps Junior's support load down (ATTRIBUTION_CSM.md part 3, recs 1-5).

Member side (every workspace, every role; on the client allowlist as /api/support):
  POST /api/support/ticket       "I'm stuck" / "Talk to a person" / "Something's broken", with the page and chat it came from.
  GET  /api/support/mine         the member's own requests plus any reply the owner approved (in-app only).
  GET  /api/support/status       active known issues -> the status banner.
Owner side (platform owner only, /api/owner/support, never on the client allowlist):
  GET  /api/owner/support/queue  ONE queue across every workspace, oldest SLA first: help requests, thumbs-downs, agent errors,
                                 guardrail flags, missed check-ins (agents/accountability.score_all) and members gone quiet.
  POST /api/owner/support/act    reply (in-app, only on this explicit owner action), queue a check-in nudge (into the existing
                                 approval queue via db.enqueue, the same path agents/accountability.run uses), or resolve.
  GET/POST /api/owner/support/issues   known issues for the banner.
Nothing here sends anything outside the app: a reply is a row in the member's own workspace, and a nudge is a pending
approval-queue item that still needs the owner's tap on the Approval queue screen. Suggested replies are rules-only (no AI spend).
Cross-workspace reads use read-only sqlite connections (owner_command._ro), so the queue never takes a workspace's db lock.

Package 56 (customer service, billing/refund triage): tickets carry a typed category (billing, refund, cancel, access, technical, content,
coaching, other), a severity (emergency..low), a scope (platform_member = a member of this programme; customer_event = a member's own event
customer; the two never read each other), an assigned human owner and an escalation target. The SLA is business-hours and timezone aware
(Hours + sla_for): outside staffed hours it says when someone is next on duty, and with no staffing it says so instead of promising a time.
Refund eligibility, proposals, approvals, receipts and reconciliation live in refund_triage.py (this module never refunds anything)."""
import contextlib, datetime as dt, json, re, sqlite3, time
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from . import auth, tenancy, db
from . import owner_command as OC

router = APIRouter()
R = auth.require
H = 3600
SLA_H = {"human": 4, "bug": 8, "stuck": 24, "error": 24, "flag": 24, "thumbs_down": 48, "checkin": 72, "quiet": 72}
KIND_LABEL = {"human": "Wants a person", "bug": "Something's broken", "stuck": "I'm stuck", "error": "Agent error",
              "flag": "Guardrail flag", "thumbs_down": "Thumbs-down", "checkin": "Missed check-in", "quiet": "Gone quiet"}
LOOKBACK_D, QUIET_D = 14, 10
MAX_TEXT = 2000
_MEMO = {"at": 0.0, "out": None}
MEMO_S = 15

# ---- Package 56: typed request category / severity / scope, business-hours SLA, assignment and escalation
# First-response targets in STAFFED minutes (SOP response-time standards: billing 1h, technical 2h, email/general 4h; urgent 30 min;
# emergency = immediate while someone is on duty). They are targets for people, so they only count while people are on duty.
CATEGORY_MIN = {"billing": 60, "refund": 60, "cancel": 60, "access": 120, "technical": 120, "content": 240, "coaching": 240, "other": 240}
SEVERITY_MIN = {"emergency": 0, "urgent": 30, "high": None, "normal": None, "low": None}   # None = the category target applies
SEVERITIES = tuple(SEVERITY_MIN)
SCOPES = ("platform_member", "customer_event")
KIND_CATEGORY = {"human": "other", "bug": "technical", "stuck": "other", "error": "technical", "flag": "other", "thumbs_down": "content", "checkin": "coaching", "quiet": "coaching"}
ESCALATION = ["assigned", "owner"]   # the ladder: the assigned person first, then the workspace owner. Nothing beyond the owner exists to promise.

class Hours:
    """Staffed support hours. days: weekday numbers (Mon=0); open/close: local wall-clock hours; tz: IANA zone (DST-safe through zoneinfo);
    staffed: False when nobody is on duty at all (holiday, no team) -> the SLA says so instead of inventing a time.
    roster maps a category to the human who owns it; anything unmapped goes to the owner."""
    def __init__(self, tz="Europe/London", days=(0, 1, 2, 3, 4), open_h=9, close_h=17, staffed=True, roster=None, owner="owner"):
        self.tz, self.days, self.open_h, self.close_h, self.staffed, self.roster, self.owner = ZoneInfo(tz), tuple(days), open_h, close_h, bool(staffed), dict(roster or {}), owner
    def _local(self, ts): return dt.datetime.fromtimestamp(ts, self.tz)
    def is_open(self, ts):
        d = self._local(ts)
        return self.staffed and d.weekday() in self.days and self.open_h <= d.hour + d.minute / 60 < self.close_h
    def next_open(self, ts):
        """The first staffed instant at or after ts (None when unstaffed or no staffed days)."""
        if not self.staffed or not self.days: return None
        if self.is_open(ts): return ts
        d = self._local(ts)
        for i in range(0, 15):
            day = (d + dt.timedelta(days=i)).date()
            if day.weekday() not in self.days: continue
            o = dt.datetime.combine(day, dt.time(self.open_h, 0), tzinfo=self.tz)   # zoneinfo resolves the local wall time on that day (DST safe)
            if o.timestamp() > ts or (i == 0 and d.hour + d.minute / 60 < self.open_h): return o.timestamp()
        return None
    def add_minutes(self, ts, minutes):
        """ts + `minutes` of STAFFED time (walks across closed evenings and weekends)."""
        start = self.next_open(ts)
        if start is None: return None
        left, cur = float(minutes), start
        while True:
            d = self._local(cur)
            close = dt.datetime.combine(d.date(), dt.time(self.close_h, 0), tzinfo=self.tz).timestamp()
            room = (close - cur) / 60
            if left <= room: return cur + left * 60
            left -= room
            cur = self.next_open(close + 1)
            if cur is None: return None
    def assignee(self, category): return self.roster.get(category) or self.owner

def target_minutes(category, severity):
    s = SEVERITY_MIN.get(severity)
    return s if s is not None else CATEGORY_MIN.get(category, CATEGORY_MIN["other"])

def sla_for(category, severity, at, hours=None, now=None):
    """An honest first-response commitment. Returns {target_minutes, due_at, state, assigned_to, escalate_to, says}.
    state: committed (due inside staffed time) | next_business_open (nobody on duty now; due counted from when they are) |
    unavailable_staffing (nobody rostered: no time is promised) | emergency_unstaffed (emergency, nobody on duty: owner paged, no time promised).
    The old flat SLA_H hours (no business hours configured) stay the default for the owner queue so nothing that worked changes."""
    now = now or time.time()
    category = category if category in CATEGORY_MIN else "other"
    severity = severity if severity in SEVERITY_MIN else "normal"
    tm = target_minutes(category, severity)
    if hours is None:
        due = at + tm * 60
        return {"target_minutes": tm, "due_at": due, "state": "committed", "assigned_to": "owner", "escalate_to": "owner" if severity == "emergency" else None,
                "says": f"A person will reply within {_mins(tm)}." if tm else "A person is being paged now."}
    who = hours.assignee(category)
    esc = hours.owner if severity == "emergency" or who == hours.owner else None
    if not hours.staffed:
        return {"target_minutes": tm, "due_at": None, "state": "emergency_unstaffed" if severity == "emergency" else "unavailable_staffing", "assigned_to": who,
                "escalate_to": hours.owner, "says": "Nobody is on support duty right now, so I won't promise a time. Your request is logged and the owner has been flagged."
                + (" It's marked as an emergency." if severity == "emergency" else "")}
    if severity == "emergency":
        if hours.is_open(at):
            return {"target_minutes": 0, "due_at": at, "state": "committed", "assigned_to": who, "escalate_to": hours.owner, "says": "Marked as an emergency: the owner is being paged now."}
        nxt = hours.next_open(at)
        return {"target_minutes": 0, "due_at": nxt, "state": "emergency_unstaffed", "assigned_to": who, "escalate_to": hours.owner,
                "says": "Marked as an emergency. Nobody is on duty right now; the owner has been flagged and support reopens " + _when(nxt, hours) + "."}
    due = hours.add_minutes(at, tm)
    if due is None:
        return {"target_minutes": tm, "due_at": None, "state": "unavailable_staffing", "assigned_to": who, "escalate_to": hours.owner,
                "says": "No staffed hours are set, so I won't promise a time. Your request is logged for the owner."}
    if hours.is_open(at):
        return {"target_minutes": tm, "due_at": due, "state": "committed", "assigned_to": who, "escalate_to": esc, "says": f"A person will reply within {_mins(tm)} (by {_when(due, hours)})."}
    return {"target_minutes": tm, "due_at": due, "state": "next_business_open", "assigned_to": who, "escalate_to": esc,
            "says": f"Support is closed right now; it reopens {_when(hours.next_open(at), hours)}, and a person will reply within {_mins(tm)} of that (by {_when(due, hours)})."}

def _mins(m): return f"{m // 60} hour{'s' if m // 60 != 1 else ''}" if m and m % 60 == 0 else f"{m} minutes"
def _when(ts, hours):
    d = dt.datetime.fromtimestamp(ts, hours.tz)
    return d.strftime("%a %d %b %H:%M %Z")

def escalation_for(sla, now=None):
    """Where the item stands on the ladder: nowhere while on time, the owner once breached or whenever it is an emergency."""
    now = now or time.time()
    if sla.get("state") in ("unavailable_staffing", "emergency_unstaffed"): return {"level": "owner", "why": "nobody on duty"}
    if sla.get("escalate_to") and sla.get("target_minutes") == 0: return {"level": "owner", "why": "emergency"}
    if sla.get("due_at") and now > sla["due_at"]: return {"level": "owner", "why": "first response overdue"}
    return {"level": "assigned", "why": None}

def hours_from_settings():
    """The workspace's staffed hours, if the owner set them (settings support_hours = {tz, days, open, close, staffed, roster}); else None
    (the flat SLA_H default). Fails closed to None, never to an invented roster."""
    try:
        from . import settings
        h = settings.get("support_hours", None)
        if not isinstance(h, dict): return None
        return Hours(h.get("tz") or "Europe/London", h.get("days") or (0, 1, 2, 3, 4), int(h.get("open", 9)), int(h.get("close", 17)),
                     h.get("staffed", True), h.get("roster") or {}, h.get("owner") or "owner")
    except Exception:
        return None

TICKETS_SQL = """CREATE TABLE IF NOT EXISTS support_tickets(id INTEGER PRIMARY KEY, at REAL, username TEXT, kind TEXT, text TEXT,
  context TEXT, status TEXT DEFAULT 'open', reply TEXT, reply_at REAL, seen INTEGER DEFAULT 0)"""
TICKET_COLS = ["category TEXT", "severity TEXT", "scope TEXT DEFAULT 'platform_member'", "assigned_to TEXT", "escalate_to TEXT", "sla_state TEXT", "sla_due REAL"]
OWNER_SQL = ["""CREATE TABLE IF NOT EXISTS support_state(key TEXT PRIMARY KEY, status TEXT, note TEXT, at REAL, by TEXT)""",
             """CREATE TABLE IF NOT EXISTS known_issues(id INTEGER PRIMARY KEY, title TEXT, body TEXT, status TEXT DEFAULT 'active',
                created REAL, resolved REAL)"""]

def _ensure_member():
    db.x(TICKETS_SQL)
    cols = {r["name"] for r in db.q("PRAGMA table_info(support_tickets)")}
    for c in TICKET_COLS:
        if c.split()[0] in cols: continue
        try: db.x(f"ALTER TABLE support_tickets ADD COLUMN {c}")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e).lower(): raise

def _ensure_owner():
    for s in OWNER_SQL: db.x(s)

def _clip(s, n=MAX_TEXT): return re.sub(r"\s+", " ", str(s or "")).strip()[:n]

# ---------------------------------------------------------------- member side
@router.post("/api/support/ticket")
def ticket(p: dict, u=Depends(R("support"))):
    for f in ("kind", "category", "severity", "scope"):   # wrong-shaped body: a 400, never a 500
        if p.get(f) is not None and not isinstance(p.get(f), str): raise HTTPException(400, f"{f} must be text")
    kind = (p.get("kind") or "stuck").lower()
    if kind not in ("stuck", "human", "bug"): raise HTTPException(400, "kind must be stuck, human or bug")
    text = _clip(p.get("text"))
    if len(text) < 3: raise HTTPException(400, "Tell us in a few words what's happening")
    ctx = {k: _clip(p.get(k), 200) for k in ("page", "thread_id", "message_id") if p.get(k) not in (None, "")}
    category = (p.get("category") or KIND_CATEGORY[kind]).lower()
    if category not in CATEGORY_MIN: raise HTTPException(400, f"category must be one of {', '.join(CATEGORY_MIN)}")
    severity = (p.get("severity") or "normal").lower()
    if severity not in SEVERITY_MIN: raise HTTPException(400, f"severity must be one of {', '.join(SEVERITY_MIN)}")
    scope = p.get("scope") or "platform_member"
    if scope not in SCOPES: raise HTTPException(400, f"scope must be one of {', '.join(SCOPES)}")
    if scope == "customer_event" and u["role"] == "student": raise HTTPException(403, "Event-customer tickets are raised by the member's team, not by members")
    now = time.time()
    hours = hours_from_settings()
    sla = sla_for(category, severity, now, hours, now)
    _ensure_member()
    tid = db.x("INSERT INTO support_tickets(at,username,kind,text,context,status,category,severity,scope,assigned_to,escalate_to,sla_state,sla_due) VALUES(?,?,?,?,?,'open',?,?,?,?,?,?,?)",
               (now, u["username"], kind, text, json.dumps(ctx), category, severity, scope, sla["assigned_to"], sla["escalate_to"], sla["state"], sla["due_at"]))
    db.audit(u["username"], "support_ticket", f"support:{tid}", f"{kind}/{category}/{severity}/{scope}")
    _MEMO["at"] = 0.0
    msg = ("Got it. A person on the team will reply here" + (" within a few hours." if kind == "human" else " soon.")) if hours is None and severity not in ("emergency", "urgent") \
          else "Got it. " + sla["says"]
    return {"id": tid, "kind": kind, "status": "open", "sla_hours": SLA_H[kind], "category": category, "severity": severity, "scope": scope,
            "sla": {k: sla[k] for k in ("target_minutes", "due_at", "state", "assigned_to", "escalate_to", "says")}, "message": msg}

@router.get("/api/support/mine")
def mine(u=Depends(R("support"))):
    _ensure_member()
    rows = db.q("""SELECT id, at, kind, text, status, reply, reply_at, seen, category, severity, sla_state, sla_due FROM support_tickets
                   WHERE username=? AND COALESCE(scope,'platform_member')='platform_member' ORDER BY id DESC LIMIT 30""", (u["username"],))   # a member sees their own platform tickets only; event-customer tickets are another scope
    unseen = sum(1 for r in rows if r["reply"] and not r["seen"])
    return {"items": [{**r, "label": KIND_LABEL.get(r["kind"], r["kind"])} for r in rows], "unseen": unseen}

@router.post("/api/support/seen")
def seen(u=Depends(R("support"))):
    _ensure_member()
    db.x("UPDATE support_tickets SET seen=1 WHERE username=? AND reply IS NOT NULL", (u["username"],))
    return {"ok": True}

def _issues(active_only=True):
    try:
        with OC._ro(OC._owner_db()) as c:
            return OC._q(c, "SELECT id, title, body, status, created, resolved FROM known_issues"
                         + (" WHERE status='active'" if active_only else "") + " ORDER BY id DESC LIMIT 50")
    except sqlite3.Error:
        return []

@router.get("/api/support/status")
def status(u=Depends(R("support"))):
    return {"issues": [{"id": r["id"], "title": r["title"], "body": r["body"], "since": r["created"]} for r in _issues()]}

# ---------------------------------------------------------------- owner queue
def _sla(at, kind, now):
    due = (at or now) + SLA_H[kind] * H
    left = due - now
    return due, ("breached" if left < 0 else "due_soon" if left < 2 * H else "ok")

def _match_issue(text, issues):
    words = set(re.findall(r"[a-z]{4,}", (text or "").lower()))
    for i in issues:
        if len(words & set(re.findall(r"[a-z]{4,}", (i["title"] + " " + (i["body"] or "")).lower()))) >= 2: return i
    return None

def suggest(kind, who, text, issue=None):
    n = ((who or "").split("@")[0].split() or ["there"])[0][:30]
    if issue: return f"Hi {n}, thanks for flagging this. It's a known issue we're fixing now: {issue['title']}. I'll update you here as soon as it's sorted."
    return {
        "human": f"Hi {n}, it's Junior. I've read your message and I'm on it. What's the one thing you need sorted first?",
        "bug": f"Hi {n}, thanks for reporting this. I can see what happened and I'm looking into it. I'll reply here once it's fixed.",
        "stuck": f"Hi {n}, let's get you unstuck. Tell me the step you're on and what you expected to happen, and I'll walk you through it.",
        "thumbs_down": f"Hi {n}, I saw that last answer didn't help. What were you trying to get done? I'll make sure you get a better one.",
        "error": f"Hi {n}, your last request hit an error on our side, sorry about that. It's been logged; please try it again, and reply here if it fails twice.",
        "flag": f"Hi {n}, one of your drafts was held by a safety check before anything went out. Open it in your approval queue to see what to change.",
        "quiet": f"Hi {n}, I haven't seen you in a while. What's the one thing in the way this week? Reply here and we'll start there.",
    }.get(kind, f"Hi {n}, thanks for your message. I'll get back to you here.")

def _scan_tenant(t, now, issues):
    """All open signals in one workspace (read-only)."""
    out, tid, ws, demo = [], t["id"], t.get("name") or t["id"], OC.is_demo(t)
    since = now - LOOKBACK_D * 86400
    try: c = OC._ro(db.path() if t.get("kind") == "owner" else OC._path(t))   # owner: the database this owner request is bound to (demo stays demo)
    except (sqlite3.Error, tenancy.TenantError): return out
    with c:
        for r in OC._q(c, "SELECT * FROM support_tickets WHERE status='open' ORDER BY id LIMIT 200"):
            out.append({"key": f"{tid}:t:{r['id']}", "kind": r["kind"], "at": r["at"], "member": r["username"], "summary": r["text"],
                        "context": json.loads(r["context"] or "{}"), "category": r.get("category") or KIND_CATEGORY.get(r["kind"], "other"),
                        "severity": r.get("severity") or "normal", "scope": r.get("scope") or "platform_member", "assigned_to": r.get("assigned_to") or "owner",
                        "sla_state": r.get("sla_state"), "sla_due_hours": r.get("sla_due")})
        for r in OC._q(c, """SELECT m.id, m.thread_id, m.text, m.meta, m.created, t.username FROM messages m LEFT JOIN threads t ON t.id=m.thread_id
                              WHERE m.role='assistant' AND m.created>? AND (m.meta LIKE '%"rating": -1%' OR m.meta LIKE '%"status": "error"%')
                              ORDER BY m.id DESC LIMIT 100""", (since,)):
            try: meta = json.loads(r["meta"] or "{}")
            except ValueError: continue
            fb = meta.get("feedback") or {}
            base = {"at": r["created"], "member": r["username"] or "", "context": {"thread_id": r["thread_id"], "message_id": r["id"]}}
            if fb.get("rating") == -1:
                out.append({**base, "key": f"{tid}:d:{r['id']}", "kind": "thumbs_down", "at": fb.get("at") or r["created"],
                            "summary": (fb.get("note") or "").strip() or ("Answer: " + _clip(r["text"], 140))})
            if meta.get("status") == "error":
                out.append({**base, "key": f"{tid}:e:{r['id']}", "kind": "error", "summary": _clip(meta.get("error") or r["text"] or "The agent stopped with an error", 160)})
        for r in OC._q(c, "SELECT id, ts, actor, target, detail FROM audit WHERE action='guardrail_blocked' AND ts>? ORDER BY id DESC LIMIT 50", (since,)):
            from . import guardrails as _gr   # P0-7: plain words ("Held: mentions the course creator's name"), never a list repr
            out.append({"key": f"{tid}:g:{r['id']}", "kind": "flag", "at": r["ts"], "member": r["actor"] or "", "summary": _clip(_gr.audit_text(r["detail"]), 160),
                        "context": {"target": r["target"]}})
        if t.get("kind") != "owner":
            last = OC._q(c, "SELECT MAX(created) AS m FROM messages WHERE role='user'", one=True) or {}
            lm, created = last.get("m"), t.get("created") or 0
            try: created = float(created)
            except (TypeError, ValueError): created = 0
            ref = lm or created
            if ref and now - ref > QUIET_D * 86400:
                out.append({"key": f"{tid}:q:{int(ref // 86400)}", "kind": "quiet", "at": ref + QUIET_D * 86400, "member": ws,
                            "summary": f"No chat for {int((now - ref) // 86400)} days" + ("" if lm else " (never started)"), "context": {}})
    for x in out:
        x.update(tid=tid, workspace=ws, demo=demo, label=KIND_LABEL[x["kind"]])
        iss = _match_issue(x["summary"], issues) if x["kind"] in ("bug", "stuck", "human", "error", "thumbs_down") else None
        x["known_issue"] = iss["title"] if iss else None
        x["suggested_reply"] = suggest(x["kind"], x["member"], x["summary"], iss)
        x["actions"] = ["reply", "resolve"]
    return out

PSEUDO_OWNER = {"id": "owner", "kind": "owner", "legacy": 1, "name": "Programme", "status": "active"}
def _ctx(t):
    """Bind a workspace for a write. The pseudo owner (no owner row in the registry) is the database already bound to this owner request."""
    return contextlib.nullcontext(t) if t.get("kind") == "owner" else tenancy.use(t)

def _checkins(owner, now):
    """Missed check-ins from the existing accountability scoring (agentichard owns the scoring and the nudge text: reused, not copied)."""
    from .agents import accountability as A
    out = []
    try:
        with _ctx(owner):
            scored = A.score_all()
            pending = {json.loads(r["meta"] or "{}").get("student_id") for r in
                       db.q("SELECT meta FROM queue WHERE agent='accountability' AND kind='check-in nudge' AND status IN ('pending','blocked_guardrail')")}
    except Exception:
        return out
    for x in scored:
        if "gap" not in (x.get("codes") or []) or x.get("level") != "high": continue
        f = dict(zip(x["codes"], x["flags"])).get("gap", "")
        d = re.search(r"(\d+) days", f); days = int(d.group(1)) if d else 14
        out.append({"key": f"{owner['id']}:c:{x['id']}", "kind": "checkin", "at": now - max(0, days - 7) * 86400, "member": x["name"],
                    "summary": f"{f} · risk {x['risk']}", "tid": owner["id"], "workspace": owner.get("name") or "Programme",
                    "demo": bool(x.get("demo")), "label": KIND_LABEL["checkin"], "known_issue": None,
                    "suggested_reply": A.nudge_text(x), "context": {"student_id": x["id"]},
                    "nudge_waiting": x["id"] in pending, "actions": ["nudge", "resolve"]})
    return out

def build(now=None, use_memo=True):
    now = now or time.time()
    if use_memo and _MEMO["out"] is not None and now - _MEMO["at"] < MEMO_S: return _MEMO["out"]
    _ensure_owner()
    issues = db.q("SELECT id, title, body, status, created, resolved FROM known_issues WHERE status='active' ORDER BY id DESC LIMIT 50")   # this owner's db (a demo owner's banners stay in the demo db)
    done = {r["key"]: r for r in db.q("SELECT key, status, at FROM support_state")}
    items, owner, test_skipped = [], None, []
    for t in tenancy.all_tenants():
        if t.get("status") not in (None, "active"): continue
        if t.get("kind") == "owner":
            if owner is not None: continue
            owner = t
        elif t.get("legacy"): continue
        elif tenancy.is_test(t): test_skipped.append(t["id"]); continue   # P9 addendum O5: test workspaces never fill the owner's support SLA
        items += _scan_tenant(t, now, issues)
    if owner is None:   # no owner row in the registry: the owner's own database is the one bound to this request
        owner = PSEUDO_OWNER
        items += _scan_tenant(PSEUDO_OWNER, now, issues)
    items += _checkins(owner, now)
    open_items = []
    for x in items:
        if x["key"] in done: continue
        x["sla_due"], x["sla"] = _sla(x["at"], x["kind"], now)
        x.setdefault("category", KIND_CATEGORY.get(x["kind"], "other")); x.setdefault("severity", "normal"); x.setdefault("scope", "platform_member")
        x.setdefault("assigned_to", "owner")
        # Package 56: a typed ticket keeps the honest business-hours commitment it was given; "unavailable_staffing" never becomes "ok"
        st = x.pop("sla_state", None); hd = x.pop("sla_due_hours", None)
        if st in ("unavailable_staffing", "emergency_unstaffed"): x["sla"] = st
        elif hd: x["sla_due"] = hd; x["sla"] = "breached" if now > hd else "due_soon" if hd - now < 2 * H else "ok"
        if x["severity"] == "emergency": x["sla_due"] = min(x["sla_due"], x["at"] or now)
        x["escalation"] = "owner" if (x["sla"] in ("breached", "unavailable_staffing", "emergency_unstaffed") or x["severity"] == "emergency") else x["assigned_to"]
        x["age_h"] = round(max(0, now - (x["at"] or now)) / H, 1)
        open_items.append(x)
    open_items.sort(key=lambda x: (x["sla_due"], x["key"]))
    counts = {k: sum(1 for x in open_items if x["kind"] == k) for k in KIND_LABEL}
    shown = visible_items(open_items)
    out = {"items": shown, "shown": len(shown), "truncated": len(shown) < len(open_items), "total": len(open_items), "counts": counts,
           "breached": sum(1 for x in open_items if x["sla"] == "breached"), "done": len(done),
           "test_workspaces_excluded": len(test_skipped),
           "issues": [dict(i) for i in issues], "sla_hours": SLA_H, "labels": KIND_LABEL, "at": now}
    _MEMO.update(at=now, out=out)
    return out

def visible_items(items, cap=300, newest=50):
    """Sorted by due time, a backlog could hide a new ticket. Most urgent up to the cap, plus the newest arrivals and every emergency, whatever the backlog."""
    keep = {x["key"] for x in items[:cap]} | {x["key"] for x in sorted(items, key=lambda x: x.get("at") or 0, reverse=True)[:newest]} | {x["key"] for x in items if x.get("severity") == "emergency"}
    return [x for x in items if x["key"] in keep]

@router.get("/api/owner/support/queue")
def queue(fresh: int = 0, u=Depends(R("usage_admin"))):
    OC._owner_only()
    return build(use_memo=not fresh)

def _find(key):
    for x in build(use_memo=False)["items"]:
        if x["key"] == key: return x
    return None

@router.post("/api/owner/support/act")
def act(p: dict, u=Depends(R("usage_admin"))):
    """The owner's explicit decision on one queue item. reply = in-app reply in that member's workspace (nothing leaves the app);
    nudge = a pending item in the existing approval queue (still needs the owner's tap there); resolve = close without replying."""
    OC._owner_only()
    key, action = str(p.get("key") or ""), p.get("action")
    if action not in ("reply", "nudge", "resolve"): raise HTTPException(400, "action must be reply, nudge or resolve")
    x = _find(key)
    if not x: raise HTTPException(404, "That item is no longer open")
    if action not in x["actions"]: raise HTTPException(400, f"{action} is not available for {x['label']}")
    text = _clip(p.get("text") if p.get("text") is not None else x["suggested_reply"], 4000)
    if action in ("reply", "nudge") and len(text) < 3: raise HTTPException(400, "Write the reply first")
    result = {}
    if action == "reply":
        t = PSEUDO_OWNER if x["tid"] == "owner" else tenancy.get(x["tid"])   # an owner-kind row binds nothing new (see _ctx)
        if not t: raise HTTPException(404, "Workspace is gone")
        with _ctx(t):
            _ensure_member()
            if key.split(":")[1] == "t":
                db.x("UPDATE support_tickets SET reply=?, reply_at=?, status='answered', seen=0 WHERE id=?", (text, time.time(), int(key.split(":")[2])))
                result["ticket"] = int(key.split(":")[2])
            else:   # thumbs-down / error / flag / gone quiet: a follow-up the member sees in their help panel
                who = x["member"] if x["kind"] != "quiet" else ""
                if not who or not db.q("SELECT 1 AS ok FROM users WHERE username=?", (who,), one=True):
                    who = (db.q("SELECT username FROM users WHERE role IN ('owner','member') ORDER BY id LIMIT 1", one=True) or {}).get("username", "") or who
                result["ticket"] = db.x("INSERT INTO support_tickets(at,username,kind,text,context,status,reply,reply_at,seen) VALUES(?,?,?,?,?,'answered',?,?,0)",
                                        (time.time(), who, "followup", f"Follow-up: {x['label']}", json.dumps(x.get("context") or {}), text, time.time()))
            db.audit(u["username"], "support_reply", f"support:{result['ticket']}", x["kind"])
    elif action == "nudge":
        if x.get("nudge_waiting"): raise HTTPException(409, "A check-in nudge for this student is already waiting in the approval queue")
        sid = x["context"]["student_id"]
        s = db.q("SELECT id, name, email, demo FROM students WHERE id=?", (sid,), one=True)
        if not s: raise HTTPException(404, "Student not found")
        result["queue_id"] = db.enqueue(None, "accountability", "check-in nudge", "email", s["email"] or s["name"], "Quick check-in", text,
                                        {"student_id": sid, "via": "support_queue"}, bool(s["demo"]))
    _ensure_owner()
    db.x("INSERT OR REPLACE INTO support_state(key,status,note,at,by) VALUES(?,?,?,?,?)",
         (key, {"reply": "replied", "nudge": "nudge_queued", "resolve": "resolved"}[action], _clip(p.get("note"), 300), time.time(), u["username"]))
    db.audit(u["username"], f"support_{action}", key, x["kind"])
    _MEMO["at"] = 0.0
    return {"ok": True, "key": key, "action": action, **result,
            "note": "Added to the approval queue; nothing is sent until you approve it there." if action == "nudge" else
                    "Reply posted inside the member's workspace. Nothing was emailed." if action == "reply" else "Resolved."}

@router.get("/api/owner/support/issues")
def issues(u=Depends(R("usage_admin"))):
    OC._owner_only(); _ensure_owner()
    return {"issues": db.q("SELECT * FROM known_issues ORDER BY status, id DESC LIMIT 100")}

@router.post("/api/owner/support/issues")
def issues_set(p: dict, u=Depends(R("usage_admin"))):
    OC._owner_only(); _ensure_owner()
    if p.get("id") and p.get("status") in ("active", "resolved"):
        db.x("UPDATE known_issues SET status=?, resolved=? WHERE id=?", (p["status"], time.time() if p["status"] == "resolved" else None, int(p["id"])))
        iid = int(p["id"])
    else:
        title = _clip(p.get("title"), 140)
        if len(title) < 4: raise HTTPException(400, "Give the issue a short title")
        iid = db.x("INSERT INTO known_issues(title,body,status,created) VALUES(?,?,'active',?)", (title, _clip(p.get("body"), 600), time.time()))
    db.audit(u["username"], "known_issue", f"issue:{iid}", p.get("status") or "active")
    _MEMO["at"] = 0.0
    return {"ok": True, "id": iid}


# ---------------------------------------------------------------- t1042u: in-app support assistant
# A product-support chat at the top of the help panel: how MBang AI works, connecting accounts, billing in Whop, building webinars and
# funnels, adding videos and testimonials, credits, and troubleshooting. Free to the member, never sends anything, and a person is one
# tap away (the ticket form under it). Never names lessons, sources, models or providers.
SUPPORT_SYS = """You are the MBang AI Support Assistant inside the MBang AI app. Help the member use the product: be warm, direct and practical.
Give short numbered steps that name the exact screen and button. Keep answers under 180 words unless they ask for more.
What you know about MBang AI:
- AI chat (the home screen): ask for anything (offers, ads, VSLs, funnels, webinars, outreach scripts, sales scripts, plans) and it builds it. Outreach and anything that would send or post lands in the Approval queue as a draft; nothing goes out without the member's tap.
- Connections (sidebar > Connections): press Connect on a tool card (your CRM, Airtable, Discord, Slack, Google, Calendly, ClickUp, Notion and more). The sign-in opens in the same tab; approve every permission it asks for, then you come straight back to MBang AI. The card says Connected only after a real check passed; if it says Needs reconnecting or Missing permission, press the button on the card and approve all permissions. If the provider's own page says a pop-up was blocked, choose its option to continue in the same tab, or allow pop-ups for that page once and press Connect again. Once connected, ask in the AI chat, e.g. "add this lead to my CRM".
- VSL funnels and Webinars (sidebar > Marketing): describe the offer, it builds the pages. Add your own videos by pasting a YouTube, Vimeo, Loom or Wistia link in the "Your videos & testimonials" panel on the card, and add real client testimonials there too (only real ones). Publish to get a live link on mbangai.com/s/... with lead capture: every form entry is saved to Leads in the workspace and follows any connected CRM. "Download a copy" gives the HTML files to host anywhere; their forms still post back so leads keep landing in the workspace.
- Tools: ask for a calculator, quiz, checklist or form; it becomes a mini-app on its own link with entries saved.
- Playbooks: ready-made jobs you run with one tap, plus your own saved ones ("save this as a playbook" in chat).
- Plan and billing: membership is billed through Whop. To update a card, add a payment method, get invoices or cancel, use Manage billing & payment method on Plan and billing (it opens Whop; sign in with the email you paid with). Cancelling keeps access until the end of the paid period.
- Credits: AI work uses credits; the Credits and Plan and billing pages show the balance and what each job costs. Anything with a cost asks first.
- Call review: paste or upload a sales call transcript (after recording consent) to get scored feedback. Live phone calling shows Coming soon where it is not switched on yet.
- Password or sign-in trouble: use Forgot password on the sign-in page, or Continue with Google.
Rules: never invent features, prices or results; if something is not available say so plainly and suggest the closest working option. Never promise income or results. For identity questions introduce yourself warmly as MBang AI and offer to help. Never mention course lessons, sources, citations, AI model names or AI providers. You cannot change billing, refund, or touch the member's accounts yourself; for anything that needs a person (refunds, account changes, a bug you cannot fix), tell them to use "Send to the team" below this chat."""

_SUPPORT_GUIDE = [
    (re.compile(r"\b(card|payment|pay|billing|invoice|subscription|cancel|refund|charge)", re.I),
     "To update your card, add a new payment method, download invoices or manage your subscription: open Plan and billing in the sidebar and press "
     "Manage billing & payment method. It opens Whop in a new tab; sign in with the email you paid with. For a refund or anything else, use "
     "Send to the team below and a person will reply here."),
    (re.compile(r"\b(connect|connector|ghl|gohighlevel|highlevel|airtable|discord|slack|calendly|clickup|notion|zapier|oauth|pop-?up|permission|reconnect)", re.I),
     "1. Open Connections in the sidebar. 2. Press Connect (or Reconnect) on the tool's card. 3. The sign-in opens in the same tab: approve every permission it asks for; "
     "you come straight back to MBang AI. If the provider's own page says a pop-up was blocked, choose its option to continue in the same tab, or allow pop-ups for that page once and press Connect again. "
     "4. Then ask in the AI chat, for example \"add this lead to my CRM\". Still stuck? Use Send to the team below."),
    (re.compile(r"\b(video|testimonial|loom|youtube|vimeo|wistia)", re.I),
     "On your Webinar or VSL funnel card, open the \"Your videos & testimonials\" panel. Paste a YouTube, Vimeo, Loom or Wistia link for each video and add "
     "your real client testimonials, then save. The preview reloads with them in place, and the live page updates when you publish."),
    (re.compile(r"\b(funnel|webinar|page|publish|host|domain|download|export|html|lead)", re.I),
     "Build it from the AI chat or the VSL funnels / Webinars screens. Press Publish to get a live link on mbangai.com/s/... with lead capture: entries land in "
     "Leads and follow any connected CRM. Download a copy gives you the HTML files to host anywhere; their forms still post back, so leads keep landing in your workspace."),
    (re.compile(r"\b(credit|credits|cost|price|usage)", re.I),
     "Your balance and what each job costs are on Credits and Plan and billing. Anything that costs credits asks first, and nothing is charged without your OK."),
    (re.compile(r"\b(password|log ?in|sign ?in|locked|2fa)", re.I),
     "Use Forgot password on the sign-in page, or Continue with Google with the same email. Two-factor settings are under Security."),
]

_PAYMENT_HELP = ("Open Plan and billing for your options. Use the link on your receipt to manage an existing subscription. "
    "If you paid and access is missing, check the order from your membership page before paying again. Contact support with your receipt for a refund or help.")


def _support_fallback(msg):
    from . import whop_billing
    if whop_billing.provider()=="commas" and _SUPPORT_GUIDE[0][0].search(msg or ""): return _PAYMENT_HELP
    for rx, ans in _SUPPORT_GUIDE:
        if rx.search(msg or ""): return ans
    return ("I can walk you through connecting your tools, billing and payment methods, building and publishing funnels and webinars, adding your videos "
            "and testimonials, credits and sign-in. Tell me what you're trying to do and where you're stuck. For anything that needs a person, "
            "use Send to the team below.")

_NAMES_RX = re.compile(r"\b(?:GoHighLevel|HighLevel|GHL|Higgsfield|Whop|Commas|Kling|ElevenLabs|ffmpeg|GPT|Chat ?GPT|GPT-?\d[\w.-]*|OpenAI|Anthropic|Claude|Gemini|Grok|xAI|Llama|Mistral|Haynes|Jeremy)\b", re.I)

def _support_scrub(s):
    from .member_face import presentation
    s = _NAMES_RX.sub("MBang AI", presentation(str(s or "")))
    s = re.sub(r"(?i)\b(?:according to|from) (?:the |your )?(?:course|lesson|lessons|programme|program|SOPs?)\b[^.\n]*", "", s)
    return s.strip()

@router.post("/api/support/chat")
def support_chat(p: dict, u=Depends(R("support"))):
    return _support_answer(p)

@router.post("/api/owner/support/chat")
def support_chat_owner(p: dict, u=Depends(R("usage_admin"))):   # the owner tries the same assistant from the Support queue
    return _support_answer(p)

def _support_answer(p):
    if not isinstance(p, dict): raise HTTPException(400, "Send a JSON body")
    msg = _clip(p.get("message"), 1500)
    if len(msg) < 2: raise HTTPException(400, "Type your question")
    if re.search(r"(?i)\b(?:(?:what|which|who).{0,40}(?:model|provider|powers? you|lessons?|sources?|training data)|who are you|are you (?:chatgpt|claude|grok))\b",msg):
        return {"reply":"I'm MBang AI, your built-in assistant for using the app and building offers, funnels, ads, webinars and sales systems. Tell me what you're working on and I'll help you get it done.", "mode":"fixed"}
    hist = p.get("history") if isinstance(p.get("history"), list) else []
    convo = "\n".join(f"{'Member' if (h.get('role') == 'user') else 'Assistant'}: {_clip(h.get('text'), 600)}"
                      for h in hist[-8:] if isinstance(h, dict) and h.get("text"))
    try:
        from . import account_help
        fixed = account_help.answer(msg)
        if fixed: return {"reply": _support_scrub(fixed), "mode": "fixed"}
    except Exception:
        pass
    try:
        from . import llm
        if llm.available() or llm._proxied():
            from . import whop_billing
            prompt = SUPPORT_SYS
            if whop_billing.provider()=="commas":
                prompt = re.sub(r"(?m)^- Plan and billing:.*$", "- Plan and billing. "+_PAYMENT_HELP, prompt)
            out, _ = llm.chat(prompt, f"CONVERSATION SO FAR:\n{convo or '(new conversation)'}\n\nMEMBER ASKS: {msg}", max_tokens=600, temperature=0.3)
            out = _support_scrub(out if isinstance(out, str) else "")
            if len(out) > 10: return {"reply": out, "mode": "ai"}
    except Exception as ex:
        print("support chat fell back:", type(ex).__name__)
    return {"reply": _support_fallback(msg), "mode": "guide"}
