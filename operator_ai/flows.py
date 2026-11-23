"""Automation flows (addendum section 11): versioned, typed trigger -> node -> edge definitions with enrolment, branching, delays,
human escalation, pause/resume/cancel, execution history and rollback. Not canned replies: every step is evaluated against the
person's current state at the moment it would act.

Definitions
  A flow has numbered versions. A version is a DRAFT (editable) until it is published; a published version is immutable (every
  write to a version is `WHERE state='draft'`). Editing a published flow creates draft N+1. Each enrolment is PINNED to the version
  it started on; publishing or rolling back changes which version NEW enrolments get, and running ones move only through an
  explicit `migrate=True` rollback (and only when their current node exists, with the same type, in the target version).
  Nodes: trigger, condition, action, delay, branch, human_escalation, end. Edges: {from, to, when}. The graph is a DAG, or has
  bounded loops: every cycle must contain a delay or a waiting branch, `limits.max_loop_iterations` (1-10) must be set, and
  `limits.max_steps` (<= 500) caps one enrolment's total steps. Both are enforced again at run time.

Triggers (trigger_capabilities() reports what is actually available, honestly):
  webhook (signed ingress), inbound_message (the channel handlers' stored inbound messages), comment_keyword (lead-magnet comment
  captures, keyword verified and commenter == recipient; native social comment webhooks are NOT wired and are reported unsupported),
  form_submission (opt-in captures + signed webhook), account_event (lifecycle events: purchased / refunded / cancelled / booked...),
  schedule (member-approved at activation, >= 60 minutes, bounded runs, fixed audience shown on the approval card).

Callback verification before enrolment: HMAC-SHA256 signature over "<timestamp>.<raw body>", a 5-minute replay window, an event id
(plus optional aliases, all deduplicated together), and the account generation: the hook's connection must still pass
exec_hub.conn_block(conn, stamp) and an event that names an account must match the stamped account fingerprint.

Dedupe across retries, aliases and workers: every event key is inserted in ONE `BEGIN IMMEDIATE` transaction (any key already present
-> duplicate of that event); enrolments carry UNIQUE(flow, enroll_key) and UNIQUE(flow, contact, open) so a contact is in a flow
at most once at a time; due enrolments are leased with a conditional UPDATE (one worker wins); each action step is claimed by
UNIQUE(enrolment, node, visit) before anything is created.

Before every action step (never trusted from enrolment time): suppression / opt-out, buyer / cancellation / refund stop events,
channel preference, positive messaging consent (a follow, a comment or an emoji reply is NOT consent; a reply to the person's own
substantive message within 24 hours is allowed), legal requirements (lifecycle.requirements: A2P, WhatsApp templates, jurisdiction),
blocked countries, the connection generation stamped at activation, and quiet hours in the recipient's OWN timezone (unknown
timezone -> held, never guessed). Every outgoing message is a draft in the existing approval queue (db.enqueue, guardrails, the
channel's conn_stamp), never sent from here; there is no standing permission. All text a flow produces passes the lifecycle softener
and meaning_guard.preserve, so a negation, opt-out, condition, number or price is never lost.

CRM effects are explicit proposed changes through the gate: field mapping, contact merge (duplicates found by identifier matching
are proposed, never merged automatically), first-touch source attribution, pipeline stage, assignment, tags, custom fields, tasks and
opportunity amounts (exact Decimal strings with currency; a refused / unknown / question answer proposes no amount). A stage move
with a known CRM opportunity id is proposed through adapters.ghl.propose (owner-only card; applied by ghl.apply on approval);
everything else is one 'flow-crm-proposal' card: approval records the decision, nothing is written to an outside CRM from here.

Publishing or activating a flow that touches an outside account (messages, CRM, a connected hook) is a real external change: it
creates an approval card ('flow-publish' / 'flow-activate') bound to the version hash and the connection stamps; it takes effect
only after the WORKSPACE OWNER approves that card (checked on reconcile: a decision by any other role is refused) and only if the
stamps still match. New and imported flows start disabled and unreviewed.

Everything is scoped to the bound workspace (separate database + a tenant column on every row) and, for non-owners, to the member
who created the flow."""
from __future__ import annotations
import hashlib, hmac, json, os, re, secrets, sqlite3, threading, time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from . import db
from .agents import sales as Q

try: from zoneinfo import ZoneInfo
except Exception: ZoneInfo = None   # pragma: no cover

NODE_TYPES = ("trigger", "condition", "action", "delay", "branch", "human_escalation", "end")
TRIGGER_TYPES = ("webhook", "inbound_message", "comment_keyword", "form_submission", "account_event", "schedule")
ACTION_TYPES = ("send_message", "crm_update", "crm_merge", "notify_team")
MSG_CHANNELS = ("email", "sms", "whatsapp", "telegram", "slack")
NO_TRANSPORT = ("instagram", "facebook", "messenger", "tiktok", "dm", "linkedin", "x", "twitter", "youtube")
CHANNEL_CONN = {"email": "email_send", "sms": "twilio", "whatsapp": "whatsapp", "telegram": "telegram", "slack": "slack"}
CRM_KEYS = ("fields", "tags_add", "tags_remove", "custom_fields", "pipeline_stage", "assign_to", "task", "opportunity", "source")
ACCOUNT_EVENTS = ("purchased", "refunded", "cancelled", "booked", "no_show", "attended", "replied", "cart_abandoned", "consented")
STOP_EVENTS = ("purchased", "refunded", "cancelled", "opted_out", "revoked")
REPLY_OUTCOMES = ("positive", "negative", "uncertain", "question", "reaction", "unanswered")
COND_OPS = ("eq", "neq", "in", "has_tag", "lacks_tag", "exists", "gte", "gt", "lte", "lt", "intent_is", "choice")
PURPOSES = ("marketing", "reply", "transactional")
MAX_NODES, MAX_EDGES, MAX_STEPS_CAP, MAX_LOOP_CAP = 100, 300, 500, 10
DELAY_MIN, DELAY_MAX = 60, 30 * 86400
STEP_BUDGET = 25                  # nodes one worker runs for one enrolment per tick
REPLAY_WINDOW = 300               # seconds either side of the signed timestamp
MAX_BODY = 256 * 1024
LEASE = 120
APPROVAL_TTL = 7 * 86400
REPLY_WINDOW = 24 * 3600          # a reply to the person's own message may go without marketing consent within this window
APPROVAL_POLL = 300
ID_RX = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
EVENT_ID_RX = re.compile(r"^[A-Za-z0-9_.:@/+-]{1,200}$")
NAME_RX = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
OPEN_STATES = ("active", "waiting", "waiting_reply", "awaiting_approval", "held", "paused")
DUE_STATES = ("active", "waiting", "waiting_reply", "awaiting_approval")
FLOW_MOVES = {"disabled": {"activation_pending", "cancelled", "active"}, "activation_pending": {"active", "disabled", "cancelled"},
              "active": {"paused", "cancelled"}, "paused": {"active", "activation_pending", "cancelled"}, "cancelled": set()}

class FlowError(ValueError): """Bad input or an invalid definition (400)."""
class NotFound(LookupError): """No such flow / enrolment for this caller in this workspace (404; never says whether it exists elsewhere)."""
class TransitionError(Exception): """The flow / version / enrolment is not in a state that allows this (409)."""

# ------------------------------------------------------------------ storage
SQL = (
    """CREATE TABLE IF NOT EXISTS fl_flows(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, member TEXT NOT NULL, name TEXT, state TEXT NOT NULL,
       active_version INTEGER, source TEXT, import_ref TEXT, stamps TEXT, pending_queue INTEGER, pending_kind TEXT, pending_version INTEGER,
       pending_stamps TEXT, reason TEXT, activated_at REAL, schedule_runs INTEGER DEFAULT 0, created REAL, updated REAL)""",
    "CREATE INDEX IF NOT EXISTS fl_flows_scope ON fl_flows(tenant, member)",
    """CREATE TABLE IF NOT EXISTS fl_versions(id TEXT PRIMARY KEY, flow_id TEXT NOT NULL, tenant TEXT NOT NULL, version INTEGER NOT NULL,
       state TEXT NOT NULL, definition TEXT NOT NULL, def_hash TEXT, created_by TEXT, created REAL, reviewed_by TEXT, reviewed_at REAL,
       review_hash TEXT, queue_id INTEGER, published_at REAL, published_by TEXT, stamps TEXT, note TEXT, UNIQUE(flow_id, version))""",
    """CREATE TABLE IF NOT EXISTS fl_hooks(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, member TEXT, provider TEXT NOT NULL, conn TEXT,
       stamp TEXT, secret TEXT NOT NULL, created REAL, revoked REAL)""",
    """CREATE TABLE IF NOT EXISTS fl_events(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL, source TEXT, hook_id TEXT,
       event_id TEXT, kind TEXT, type TEXT, status TEXT, reason TEXT, contact TEXT, payload TEXT, body_hash TEXT, enrolled TEXT, received REAL)""",
    """CREATE TABLE IF NOT EXISTS fl_event_keys(tenant TEXT NOT NULL, k TEXT NOT NULL, event_row INTEGER NOT NULL, PRIMARY KEY(tenant, k))""",
    """CREATE TABLE IF NOT EXISTS fl_enrollments(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, flow_id TEXT NOT NULL, version INTEGER NOT NULL,
       member TEXT, contact_key TEXT NOT NULL, contact TEXT, enroll_key TEXT NOT NULL, open INTEGER, state TEXT NOT NULL, node TEXT,
       ctx TEXT, next_due REAL, lease_owner TEXT, lease_until REAL, wait_action TEXT, reason TEXT, steps INTEGER DEFAULT 0, source TEXT,
       created REAL, updated REAL)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS fl_enr_key ON fl_enrollments(tenant, flow_id, enroll_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS fl_enr_open ON fl_enrollments(tenant, flow_id, contact_key, open)",
    "CREATE INDEX IF NOT EXISTS fl_enr_due ON fl_enrollments(tenant, state, next_due)",
    """CREATE TABLE IF NOT EXISTS fl_history(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL, enrollment_id TEXT, flow_id TEXT,
       version INTEGER, node TEXT, kind TEXT, outcome TEXT, detail TEXT, at REAL)""",
    "CREATE INDEX IF NOT EXISTS fl_hist_enr ON fl_history(enrollment_id)",
    """CREATE TABLE IF NOT EXISTS fl_actions(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, enrollment_id TEXT NOT NULL, node TEXT NOT NULL,
       visit INTEGER NOT NULL, kind TEXT, state TEXT, queue_ids TEXT, payload TEXT, reason TEXT, created REAL, updated REAL,
       UNIQUE(enrollment_id, node, visit))""",
    """CREATE TABLE IF NOT EXISTS fl_contacts(tenant TEXT NOT NULL, ident TEXT NOT NULL, contact_id TEXT NOT NULL, created REAL,
       PRIMARY KEY(tenant, ident))""",
    """CREATE TABLE IF NOT EXISTS fl_audit(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL, flow_id TEXT, actor TEXT, action TEXT,
       detail TEXT, at REAL)""",
    """CREATE TABLE IF NOT EXISTS fl_cursors(tenant TEXT NOT NULL, source TEXT NOT NULL, last INTEGER, PRIMARY KEY(tenant, source))""",
)
_INIT = set()
def _init():
    k = str(db.path())
    try: fresh = not db.q("SELECT 1 FROM sqlite_master WHERE name='fl_cursors'", one=True)
    except Exception: fresh = True
    if k in _INIT and not fresh: return
    for s in SQL: db.x(s)
    _INIT.add(k)

def tenant_key():
    try:
        from . import tenancy
        return (tenancy.current() or {}).get("id") or "owner"
    except Exception: return "owner"

def _now(now=None): return float(now) if now is not None else time.time()
def _j(v, default=None):
    if v is None or v == "": return default
    try: return json.loads(v)
    except (TypeError, ValueError): return default
def _dump(v): return json.dumps(v, default=str, sort_keys=True)
def _who(user):
    u = (user or {}).get("username") if isinstance(user, dict) else user
    if not u: raise PermissionError("Sign in first.")
    return str(u)
def _is_owner(user): return isinstance(user, dict) and user.get("role") == "owner"
def _hash(defn): return hashlib.sha256(_dump(defn).encode()).hexdigest()

def _audit(flow_id, actor, action, detail=""):
    db.x("INSERT INTO fl_audit(tenant, flow_id, actor, action, detail, at) VALUES(?,?,?,?,?,?)",
         (tenant_key(), flow_id, str(actor), action, detail if isinstance(detail, str) else _dump(detail)[:2000], time.time()))
    try: db.audit(str(actor), f"flow_{action}", f"flow:{flow_id}", (detail if isinstance(detail, str) else _dump(detail))[:300])
    except Exception: pass

def _hist(e, node, kind, outcome, detail=None, now=None):
    db.x("INSERT INTO fl_history(tenant, enrollment_id, flow_id, version, node, kind, outcome, detail, at) VALUES(?,?,?,?,?,?,?,?,?)",
         (tenant_key(), e["id"], e["flow_id"], e["version"], node, kind, outcome, _dump(detail or {})[:4000], _now(now)))

# ------------------------------------------------------------------ capability (honest)
def _chan_cap(ch):
    try:
        from . import lifecycle
        return lifecycle.capability(ch)
    except Exception as ex: return {"channel": ch, "available": False, "transport": "unavailable", "reasons": [type(ex).__name__]}

def trigger_capabilities():
    """What a flow can actually be triggered by in THIS workspace, and how. Unsupported sources are listed with the reason."""
    return {
        "webhook": {"available": True, "how": "signed webhook ingress: HMAC-SHA256 over '<timestamp>.<body>', 5-minute replay window, event id + aliases deduplicated",
                    "reasons": []},
        "inbound_message": {"available": True, "how": "messages stored by this workspace's channel handlers (telegram, slack, email, sms, whatsapp) or a signed webhook",
                            "reply_delivery": {ch: _chan_cap(ch) for ch in MSG_CHANNELS}, "reasons": [],
                            "unsupported": {ch: "no native transport for this channel in this build" for ch in NO_TRANSPORT}},
        "comment_keyword": {"available": True, "how": "lead-magnet comment captures (keyword verified, the commenter is the recipient) or a signed webhook from a source you control",
                            "reasons": [], "unsupported": {"instagram": "no native comment webhook is wired in this build",
                                                           "facebook": "no native comment webhook is wired in this build",
                                                           "tiktok": "no native comment webhook is wired in this build"},
                            "note": "a comment requests that one resource; it is not consent to other messages"},
        "form_submission": {"available": True, "how": "opt-in form captures (affirmative, not pre-ticked, wording recorded) or a signed webhook", "reasons": []},
        "account_event": {"available": True, "how": "lifecycle events recorded for a person: " + ", ".join(ACCOUNT_EVENTS), "reasons": []},
        "schedule": {"available": True, "how": "member-approved at activation; every 60 minutes or more; bounded runs; the audience is fixed on the approval card",
                     "reasons": []},
    }

# ------------------------------------------------------------------ validation
def _err(errors, node, msg): errors.append({"node": node, "error": msg})

def _node_support(n):
    """None when this node can run here, else the honest reason it cannot (shown as unsupported, blocks publishing)."""
    t = n.get("type")
    if t == "trigger":
        tr = n.get("trigger") or {}
        ch = str(tr.get("channel") or "").lower()
        if ch in NO_TRANSPORT: return f"{ch} {tr.get('type')} triggers are not available: no native connection for {ch} is wired in this build"
        if tr.get("type") in ("comment_keyword",) and str(tr.get("platform") or "").lower() in NO_TRANSPORT:
            return f"native {tr.get('platform')} comment webhooks are not wired in this build"
        cap = trigger_capabilities().get(tr.get("type")) or {}
        if not cap.get("available"): return "; ".join(cap.get("reasons") or ["trigger not available"])
        return None
    if t == "action" and n.get("action") == "send_message":
        ch = str(n.get("channel") or "").lower()
        if ch in NO_TRANSPORT: return f"no {ch} message transport exists in this build: a draft could never be delivered"
        if ch not in MSG_CHANNELS: return f"unknown channel {ch!r}"
    if t == "action" and n.get("action") == "crm_update":
        bad = [k for k in (n.get("changes") or {}) if k not in CRM_KEYS]
        if bad: return f"CRM change type(s) not supported: {', '.join(bad)}"
    return None

def _outgoing(edges):
    out = {}
    for e in edges: out.setdefault(e["from"], []).append(e)
    return out

def _sccs(ids, adj):
    """Tarjan: strongly connected components (iterative)."""
    index, low, on, stack, res, cnt = {}, {}, set(), [], [], [0]
    for root in ids:
        if root in index: continue
        work = [(root, iter(adj.get(root, ())))]
        index[root] = low[root] = cnt[0]; cnt[0] += 1; stack.append(root); on.add(root)
        while work:
            v, it = work[-1]
            nxt = next(it, None)
            if nxt is not None:
                if nxt not in index:
                    index[nxt] = low[nxt] = cnt[0]; cnt[0] += 1; stack.append(nxt); on.add(nxt); work.append((nxt, iter(adj.get(nxt, ()))))
                elif nxt in on: low[v] = min(low[v], index[nxt])
                continue
            work.pop()
            if work: low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop(); on.discard(w); comp.append(w)
                    if w == v: break
                res.append(comp)
    return res

def _custom_intents(defn):
    return [k for k in ((defn.get("definitions") or {}).get("intents") or {}) if isinstance(k, str)]

def validate(defn):
    """-> {ok, errors, warnings, unsupported, external, connections, loops}. ok needs no errors AND no unsupported nodes."""
    errors, warnings, unsupported = [], [], []
    if not isinstance(defn, dict): return {"ok": False, "errors": [{"node": None, "error": "definition must be an object"}], "warnings": [], "unsupported": [], "external": False, "connections": [], "loops": 0}
    nodes, edges = defn.get("nodes"), defn.get("edges", [])
    if not isinstance(nodes, list) or not nodes: _err(errors, None, "nodes must be a non-empty list")
    if not isinstance(edges, list): _err(errors, None, "edges must be a list"); edges = []
    if errors: return {"ok": False, "errors": errors, "warnings": warnings, "unsupported": [], "external": False, "connections": [], "loops": 0}
    if len(nodes) > MAX_NODES: _err(errors, None, f"at most {MAX_NODES} nodes")
    if len(edges) > MAX_EDGES: _err(errors, None, f"at most {MAX_EDGES} edges")
    byid = {}
    for n in nodes:
        if not isinstance(n, dict): _err(errors, None, "each node must be an object"); continue
        nid = n.get("id")
        if not isinstance(nid, str) or not ID_RX.match(nid): _err(errors, str(nid), "node id must be 1-40 letters, digits, '-' or '_'"); continue
        if nid in byid: _err(errors, nid, "duplicate node id"); continue
        if n.get("type") not in NODE_TYPES: _err(errors, nid, f"type must be one of {', '.join(NODE_TYPES)}"); continue
        byid[nid] = n
    triggers = [i for i, n in byid.items() if n["type"] == "trigger"]
    if len(triggers) != 1: _err(errors, None, "exactly one trigger node is required")
    lim = defn.get("limits") or {}
    if not isinstance(lim, dict): _err(errors, None, "limits must be an object"); lim = {}
    ms = lim.get("max_steps", 100)
    if not isinstance(ms, int) or isinstance(ms, bool) or not 1 <= ms <= MAX_STEPS_CAP: _err(errors, None, f"limits.max_steps must be 1-{MAX_STEPS_CAP}")
    st = defn.get("settings") or {}
    if not isinstance(st, dict): _err(errors, None, "settings must be an object"); st = {}
    qh = st.get("quiet_hours", [21, 8])
    if not (isinstance(qh, list) and len(qh) == 2 and all(isinstance(h, int) and not isinstance(h, bool) and 0 <= h <= 23 for h in qh)):
        _err(errors, None, "settings.quiet_hours must be [start_hour, end_hour] (0-23)")
    so = st.get("stop_on", list(STOP_EVENTS))
    if not isinstance(so, list) or any(s not in STOP_EVENTS for s in so): _err(errors, None, f"settings.stop_on must be a list from {', '.join(STOP_EVENTS)}")
    elif not {"opted_out", "revoked"} <= set(so): warnings.append({"node": None, "warning": "opt-out and revoked consent always stop a flow, whatever stop_on says"})
    cur = st.get("currency")
    if cur is not None and cur not in ("GBP", "USD", "EUR"): _err(errors, None, "settings.currency must be GBP, USD or EUR")
    dfs = defn.get("definitions") or {}
    if not isinstance(dfs, dict): _err(errors, None, "definitions must be an object"); dfs = {}
    for k in ("positive", "negative"):
        v = dfs.get(k, [])
        if not isinstance(v, list) or any(not isinstance(p, str) or not p.strip() or len(p) > 80 for p in v): _err(errors, None, f"definitions.{k} must be a list of short phrases")
    ints = dfs.get("intents", {})
    if not isinstance(ints, dict): _err(errors, None, "definitions.intents must be an object")
    else:
        for k, v in ints.items():
            if not NAME_RX.match(str(k)) or k in REPLY_OUTCOMES or k in ("opt_out", "default"): _err(errors, None, f"intent name {k!r} is not allowed")
            if not isinstance(v, list) or not v or any(not isinstance(p, str) or not p.strip() for p in v): _err(errors, None, f"intent {k!r} needs a list of phrases")
    custom = _custom_intents(defn) if isinstance(ints, dict) else []
    connections = set(); external = False
    for nid, n in byid.items():
        t = n["type"]
        if t == "trigger":
            tr = n.get("trigger")
            if not isinstance(tr, dict) or tr.get("type") not in TRIGGER_TYPES: _err(errors, nid, f"trigger.type must be one of {', '.join(TRIGGER_TYPES)}"); continue
            if tr["type"] == "schedule":
                ev = tr.get("every_minutes"); mr = tr.get("max_runs")
                if not isinstance(ev, int) or isinstance(ev, bool) or ev < 60 or ev > 43200: _err(errors, nid, "schedule.every_minutes must be 60-43200")
                if not isinstance(mr, int) or isinstance(mr, bool) or not 1 <= mr <= 1000: _err(errors, nid, "schedule.max_runs must be 1-1000")
                aud = tr.get("audience")
                if not isinstance(aud, list) or not aud or len(aud) > 500 or any(not isinstance(c, dict) for c in aud): _err(errors, nid, "schedule.audience must list 1-500 contacts")
            if tr["type"] == "comment_keyword" and not str(tr.get("keyword") or "").strip(): _err(errors, nid, "comment_keyword needs a keyword")
            if tr["type"] == "account_event":
                evs = tr.get("events")
                if not isinstance(evs, list) or not evs or any(e not in ACCOUNT_EVENTS for e in evs): _err(errors, nid, f"account_event.events must be from {', '.join(ACCOUNT_EVENTS)}")
            if tr["type"] == "webhook" and not str(tr.get("event") or "").strip(): _err(errors, nid, "webhook trigger needs an event name")
            if tr.get("conn"):
                connections.add(str(tr["conn"])); external = True
        elif t == "condition":
            if n.get("op") not in COND_OPS: _err(errors, nid, f"condition op must be one of {', '.join(COND_OPS)}")
            if not isinstance(n.get("field"), str) or not n.get("field"): _err(errors, nid, "condition needs a field")
            if n.get("op") in ("gte", "gt", "lte", "lt"):
                try: Q.money_exact(n.get("value"))
                except Exception: _err(errors, nid, "amount comparisons need an exact numeric value (e.g. \"1500\")")
            if n.get("op") == "choice" and n.get("kind") not in ("capital", "timeline", "decision"): _err(errors, nid, "choice needs kind capital, timeline or decision")
        elif t == "branch":
            if n.get("on") != "reply": _err(errors, nid, "branch.on must be 'reply'")
            w = n.get("wait_seconds", 0)
            if not isinstance(w, int) or isinstance(w, bool) or not 0 <= w <= DELAY_MAX: _err(errors, nid, f"wait_seconds must be 0-{DELAY_MAX}")
        elif t == "delay":
            s = n.get("seconds")
            if not isinstance(s, int) or isinstance(s, bool) or not DELAY_MIN <= s <= DELAY_MAX: _err(errors, nid, f"delay seconds must be {DELAY_MIN}-{DELAY_MAX}")
        elif t == "action":
            a = n.get("action")
            if a not in ACTION_TYPES: _err(errors, nid, f"action must be one of {', '.join(ACTION_TYPES)}"); continue
            if a == "send_message":
                external = True
                if not isinstance(n.get("text"), str) or not n["text"].strip() or len(n["text"]) > 4000: _err(errors, nid, "send_message needs text (1-4000 characters)")
                if n.get("purpose", "marketing") not in PURPOSES: _err(errors, nid, f"purpose must be one of {', '.join(PURPOSES)}")
                ch = str(n.get("channel") or "").lower()
                if ch in CHANNEL_CONN: connections.add(CHANNEL_CONN[ch])
                if ch in MSG_CHANNELS:
                    cap = _chan_cap(ch)
                    if not cap.get("available"): warnings.append({"node": nid, "warning": f"{ch}: approved drafts cannot be delivered yet ({'; '.join(cap.get('reasons') or [])})"})
            elif a == "crm_update":
                external = True; connections.add("ghl")
                ch_ = n.get("changes")
                if not isinstance(ch_, dict) or not ch_: _err(errors, nid, "crm_update needs a changes object"); continue
                opp = ch_.get("opportunity")
                if opp is not None:
                    if not isinstance(opp, dict) or not (opp.get("amount") is not None or opp.get("amount_from")): _err(errors, nid, "opportunity needs amount or amount_from")
                    elif opp.get("amount") is not None:
                        try: Q.money_exact(opp["amount"])
                        except Exception: _err(errors, nid, "opportunity.amount must be an exact number (e.g. \"1500.00\")")
                    if isinstance(opp, dict) and opp.get("currency") not in (None, "GBP", "USD", "EUR"): _err(errors, nid, "opportunity.currency must be GBP, USD or EUR")
                for k in ("tags_add", "tags_remove"):
                    if k in ch_ and (not isinstance(ch_[k], list) or any(not isinstance(x, str) for x in ch_[k])): _err(errors, nid, f"{k} must be a list of tag names")
                for k in ("fields", "custom_fields"):
                    if k in ch_ and not isinstance(ch_[k], dict): _err(errors, nid, f"{k} must be an object")
            elif a == "crm_merge":
                external = True; connections.add("ghl")
            elif a == "notify_team":
                if not isinstance(n.get("text"), str) or not n["text"].strip(): _err(errors, nid, "notify_team needs text")
        why = _node_support(n)
        if why: unsupported.append({"node": nid, "reason": why})
    out = _outgoing([e for e in edges if isinstance(e, dict)])
    incoming = {}
    for e in edges:
        if not isinstance(e, dict) or e.get("from") not in byid or e.get("to") not in byid: _err(errors, None, f"edge {e!r} must join two existing nodes"); continue
        incoming.setdefault(e["to"], []).append(e)
    for nid, n in byid.items():
        es = [e for e in out.get(nid, []) if e.get("from") in byid and e.get("to") in byid]
        whens = [e.get("when") for e in es]
        t = n["type"]
        if t in ("end", "human_escalation"):
            if es: _err(errors, nid, f"{t} nodes end the path: no outgoing edges")
        elif t == "condition":
            if any(w not in ("true", "false", "unknown") for w in whens) or len(set(whens)) != len(whens): _err(errors, nid, "condition edges are labelled true / false / unknown, once each")
            if not {"true", "false"} <= set(whens): _err(errors, nid, "condition needs both a true and a false edge")
            if "unknown" not in whens: warnings.append({"node": nid, "warning": "no 'unknown' edge: an unknown or refused answer goes to a person (human escalation)"})
        elif t == "branch":
            allowed = set(REPLY_OUTCOMES) | set(custom) | {"default"}
            if "opt_out" in whens: _err(errors, nid, "opt-outs are not routable: the person is stopped and suppressed automatically")
            if any(w not in allowed for w in whens if w != "opt_out") or len(set(whens)) != len(whens): _err(errors, nid, f"branch edges use {', '.join(sorted(allowed))}, once each")
            if "default" not in whens and not set(REPLY_OUTCOMES) <= set(whens): _err(errors, nid, "branch needs a 'default' edge or one for every outcome (" + ", ".join(REPLY_OUTCOMES) + ")")
        else:
            if len(es) != 1 or whens[0] not in (None, "", "next"): _err(errors, nid, f"{t} needs exactly one outgoing edge")
        if t == "trigger" and incoming.get(nid): _err(errors, nid, "nothing may point back to the trigger")
    if len(triggers) == 1:
        seen, todo = set(), [triggers[0]]
        while todo:
            v = todo.pop()
            if v in seen: continue
            seen.add(v); todo += [e["to"] for e in out.get(v, []) if e.get("to") in byid]
        for nid in byid:
            if nid not in seen: _err(errors, nid, "not reachable from the trigger")
    adj = {k: [e["to"] for e in v if e.get("to") in byid] for k, v in out.items() if k in byid}
    loops = 0
    for comp in _sccs(list(byid), adj):
        cyc = len(comp) > 1 or comp[0] in adj.get(comp[0], [])
        if not cyc: continue
        loops += 1
        if not any(byid[c]["type"] == "delay" or (byid[c]["type"] == "branch" and (byid[c].get("wait_seconds") or 0) > 0) for c in comp):
            _err(errors, ",".join(sorted(comp)), "a loop must contain a delay or a waiting branch")
    if loops:
        ml = lim.get("max_loop_iterations")
        if not isinstance(ml, int) or isinstance(ml, bool) or not 1 <= ml <= MAX_LOOP_CAP: _err(errors, None, f"a flow with loops needs limits.max_loop_iterations (1-{MAX_LOOP_CAP})")
    return {"ok": not errors and not unsupported, "errors": errors, "warnings": warnings, "unsupported": unsupported,
            "external": external, "connections": sorted(connections), "loops": loops}

def _clean_defn(defn):
    if not isinstance(defn, dict): raise FlowError("definition must be an object")
    raw = json.dumps(defn, default=str)
    if len(raw) > 200_000: raise FlowError("definition is too large")
    return json.loads(raw)

# ------------------------------------------------------------------ flows + versions
def _flow_row(user, fid, write=False):
    _init()
    r = db.q("SELECT * FROM fl_flows WHERE id=? AND tenant=?", (str(fid), tenant_key()), one=True)
    if not r: raise NotFound("Not found")
    if not _is_owner(user) and r["member"] != _who(user): raise NotFound("Not found")
    if r.get("pending_queue"):   # a decided approval card takes effect (or is refused) before anything else reads the flow
        _reconcile_flow(r)
        r = db.q("SELECT * FROM fl_flows WHERE id=? AND tenant=?", (str(fid), tenant_key()), one=True)
    return r

def _version(fid, v):
    r = db.q("SELECT * FROM fl_versions WHERE flow_id=? AND version=? AND tenant=?", (fid, int(v), tenant_key()), one=True)
    if not r: raise NotFound("No such version")
    return r

def _pub_version(r):
    d = _j(r["definition"], {})
    return {"version": r["version"], "state": r["state"], "def_hash": r["def_hash"], "created_by": r["created_by"], "created": r["created"],
            "reviewed_by": r["reviewed_by"], "reviewed": bool(r["reviewed_by"] and r["review_hash"] == r["def_hash"]),
            "published_at": r["published_at"], "published_by": r["published_by"], "queue_id": r["queue_id"], "note": r["note"], "definition": d}

def _pub_flow(r, full=False):
    out = {"id": r["id"], "name": r["name"], "member": r["member"], "state": r["state"], "active_version": r["active_version"],
           "source": r["source"], "import_ref": r["import_ref"], "reason": r["reason"], "created": r["created"], "updated": r["updated"],
           "pending": ({"kind": r["pending_kind"], "queue_id": r["pending_queue"], "version": r["pending_version"]} if r["pending_queue"] else None)}
    if full:
        vs = db.q("SELECT * FROM fl_versions WHERE flow_id=? AND tenant=? ORDER BY version", (r["id"], tenant_key()))
        out["versions"] = [_pub_version(v) for v in vs]
        out["counts"] = {s["state"]: s["n"] for s in db.q("SELECT state, COUNT(*) n FROM fl_enrollments WHERE flow_id=? AND tenant=? GROUP BY state", (r["id"], tenant_key()))}
    return out

def create_flow(user, body):
    """New (or imported) flow: version 1 draft, flow DISABLED and unreviewed. body: {name, definition, imported?: {platform, source_id}}."""
    _init(); who = _who(user)
    if not isinstance(body, dict): raise FlowError("body must be an object")
    name = str(body.get("name") or "").strip()
    if not name or len(name) > 120: raise FlowError("name is required (up to 120 characters)")
    defn = _clean_defn(body.get("definition") or {"nodes": [{"id": "start", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                                                          {"id": "done", "type": "end"}], "edges": [{"from": "start", "to": "done"}]})
    imp = body.get("imported")
    if imp is not None and (not isinstance(imp, dict) or not str(imp.get("platform") or "").strip()): raise FlowError("imported needs a platform")
    fid = "flw_" + secrets.token_hex(6); now = time.time()
    db.x("INSERT INTO fl_flows(id, tenant, member, name, state, active_version, source, import_ref, created, updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (fid, tenant_key(), who, name, "disabled", None, "imported" if imp else "new", _dump(imp) if imp else None, now, now))
    db.x("INSERT INTO fl_versions(id, flow_id, tenant, version, state, definition, def_hash, created_by, created) VALUES(?,?,?,?,?,?,?,?,?)",
         ("flv_" + secrets.token_hex(6), fid, tenant_key(), 1, "draft", _dump(defn), _hash(defn), who, now))
    _audit(fid, who, "created", {"source": "imported" if imp else "new", "state": "disabled", "note": "disabled until reviewed"})
    return get_flow(user, fid)

def list_flows(user):
    _init(); reconcile()
    if _is_owner(user): rows = db.q("SELECT * FROM fl_flows WHERE tenant=? ORDER BY updated DESC", (tenant_key(),))
    else: rows = db.q("SELECT * FROM fl_flows WHERE tenant=? AND member=? ORDER BY updated DESC", (tenant_key(), _who(user)))
    return [_pub_flow(r) for r in rows]

def get_flow(user, fid):
    r = _flow_row(user, fid); _reconcile_flow(r)
    return _pub_flow(_flow_row(user, fid), full=True)

def edit_draft(user, fid, defn):
    """Edit the latest draft, or (when the latest version is published / pending) create draft N+1. Published versions never change."""
    r = _flow_row(user, fid)
    if r["state"] == "cancelled": raise TransitionError("This flow was cancelled; create a new one.")
    defn = _clean_defn(defn); who = _who(user); now = time.time()
    last = db.q("SELECT * FROM fl_versions WHERE flow_id=? AND tenant=? ORDER BY version DESC LIMIT 1", (fid, tenant_key()), one=True)
    if last["state"] == "draft":
        n = db.xn("UPDATE fl_versions SET definition=?, def_hash=?, reviewed_by=NULL, reviewed_at=NULL, review_hash=NULL, note=NULL WHERE id=? AND state='draft'",
                  (_dump(defn), _hash(defn), last["id"]))
        if n == 1:
            _audit(fid, who, "draft_edited", {"version": last["version"]})
            return _pub_version(_version(fid, last["version"]))
    v = int(last["version"]) + 1
    db.x("INSERT INTO fl_versions(id, flow_id, tenant, version, state, definition, def_hash, created_by, created) VALUES(?,?,?,?,?,?,?,?,?)",
         ("flv_" + secrets.token_hex(6), fid, tenant_key(), v, "draft", _dump(defn), _hash(defn), who, now))
    db.x("UPDATE fl_flows SET updated=? WHERE id=?", (now, fid))
    _audit(fid, who, "draft_created", {"version": v, "from": last["version"]})
    return _pub_version(_version(fid, v))

def review(user, fid, version):
    """A person marks a draft as reviewed (after reading it and its dry run). Bound to that exact definition hash."""
    r = _flow_row(user, fid); v = _version(fid, version)
    if v["state"] != "draft": raise TransitionError("Only a draft can be reviewed.")
    val = validate(_j(v["definition"], {}))
    if not val["ok"]: raise FlowError("Fix the definition first: " + "; ".join([e["error"] for e in val["errors"]] + [u["reason"] for u in val["unsupported"]])[:400])
    db.xn("UPDATE fl_versions SET reviewed_by=?, reviewed_at=?, review_hash=? WHERE id=? AND state='draft' AND def_hash=?",
          (_who(user), time.time(), v["def_hash"], v["id"], v["def_hash"]))
    _audit(fid, _who(user), "reviewed", {"version": v["version"], "def_hash": v["def_hash"]})
    return _pub_version(_version(fid, version))

# ------------------------------------------------------------------ approval cards (publish / activate) and reconcile
def _stamps(conns):
    out = {}
    try:
        from . import exec_hub
        for c in conns: out[c] = exec_hub.conn_stamp(c)
    except Exception: pass
    return out

def _stamp_block(stamps):
    """First reason any stamped connection may no longer be used, else None."""
    try:
        from . import exec_hub
        for c, st in (stamps or {}).items():
            why = exec_hub.conn_block(c, st, "live")
            if why: return why
    except Exception as ex: return f"connections could not be checked ({type(ex).__name__})"
    return None

def _describe(defn):
    lines = []
    for n in defn.get("nodes", []):
        t = n.get("type")
        if t == "trigger": tr = n.get("trigger") or {}; lines.append(f"- starts on {tr.get('type')}" + "".join(f" {k}={tr[k]}" for k in ("event", "channel", "keyword", "every_minutes", "max_runs") if tr.get(k)))
        if t == "action" and n.get("action") == "send_message": lines.append(f"- drafts a {n.get('purpose', 'marketing')} {n.get('channel')} message for approval: \"{str(n.get('text'))[:160]}\"")
        if t == "action" and n.get("action") in ("crm_update", "crm_merge"): lines.append(f"- proposes CRM changes for approval: {_dump(n.get('changes') or {'merge': True})[:200]}")
        if t == "human_escalation": lines.append(f"- hands to a person: {n.get('reason') or 'escalation'}")
    tr = next((n.get("trigger") for n in defn.get("nodes", []) if n.get("type") == "trigger"), {}) or {}
    if tr.get("type") == "schedule": lines.append(f"- scheduled audience ({len(tr.get('audience') or [])}): " + ", ".join(str(c.get('email') or c.get('phone') or c.get('handle')) for c in (tr.get('audience') or [])[:20]))
    return "\n".join(lines)

def _card(user, fid, kind, version, defn, stamps, external):
    subj = {"flow-publish": "Publish automation flow", "flow-activate": "Switch on automation flow"}[kind]
    body = (f"{subj} {fid} version {version}.\nWhat it does:\n{_describe(defn)}\nConnections it touches: {', '.join(sorted(stamps)) or 'none'}.\n"
            "Approving changes what happens to real people and accounts; every message and CRM change it makes still waits for its own approval.")
    return db.enqueue(None, "flows", kind, "automation", _who(user), f"{subj} (v{version})", body,
                      {"flow": fid, "flow_version": version, "def_hash": _hash(defn), "stamps": stamps, "external": external,
                       "prospect_facing": False, "opener": False, "tenant": tenant_key()}, False)

def request_publish(user, fid, version):
    r = _flow_row(user, fid); v = _version(fid, version)
    if r["state"] == "cancelled": raise TransitionError("This flow was cancelled.")
    if v["state"] != "draft": raise TransitionError("Only a draft version can be published.")
    if r["pending_queue"]: raise TransitionError("Another approval for this flow is already waiting.")
    defn = _j(v["definition"], {}); val = validate(defn)
    if not val["ok"]: raise FlowError("Not publishable: " + "; ".join([e["error"] for e in val["errors"]] + [u["reason"] for u in val["unsupported"]])[:400])
    if not (v["reviewed_by"] and v["review_hash"] == v["def_hash"]): raise TransitionError("Review this version (read it and its dry run) before publishing.")
    st = _stamps(val["connections"])
    if not val["external"]:
        if not _is_owner(user): raise PermissionError("Only the workspace owner can publish.")
        _apply_publish(fid, int(version), _who(user), st)
        return get_flow(user, fid)
    if db.xn("UPDATE fl_versions SET state='publish_pending' WHERE id=? AND state='draft'", (v["id"],)) != 1: raise TransitionError("The version changed; reload.")
    qid = _card(user, fid, "flow-publish", int(version), defn, st, True)
    db.x("UPDATE fl_versions SET queue_id=? WHERE id=?", (qid, v["id"]))
    db.x("UPDATE fl_flows SET pending_queue=?, pending_kind='publish', pending_version=?, pending_stamps=?, updated=? WHERE id=?", (qid, int(version), _dump(st), time.time(), fid))
    _audit(fid, _who(user), "publish_requested", {"version": int(version), "queue_id": qid})
    return get_flow(user, fid)

def _apply_publish(fid, version, by, stamps):
    now = time.time()
    db.x("UPDATE fl_versions SET state='superseded' WHERE flow_id=? AND tenant=? AND state='published'", (fid, tenant_key()))
    db.x("UPDATE fl_versions SET state='published', published_at=?, published_by=?, stamps=? WHERE flow_id=? AND version=? AND tenant=? AND state IN ('draft','publish_pending')",
         (now, by, _dump(stamps), fid, version, tenant_key()))
    db.x("UPDATE fl_flows SET active_version=?, pending_queue=NULL, pending_kind=NULL, pending_version=NULL, pending_stamps=NULL, updated=? WHERE id=?", (version, now, fid))
    _audit(fid, by, "published", {"version": version, "note": "new enrolments use this version; running ones stay on theirs"})

def request_activate(user, fid):
    r = _flow_row(user, fid)
    if r["state"] not in ("disabled", "paused"): raise TransitionError(f"A flow that is {r['state']} cannot be switched on.")
    if r["pending_queue"]: raise TransitionError("Another approval for this flow is already waiting.")
    if not r["active_version"]: raise TransitionError("Publish a reviewed version first.")
    v = _version(fid, r["active_version"]); defn = _j(v["definition"], {}); val = validate(defn)
    if not val["ok"]: raise FlowError("The published version no longer validates here (a capability changed): " + "; ".join(u["reason"] for u in val["unsupported"])[:300])
    st = _stamps(val["connections"])
    if not val["external"]:
        if not _is_owner(user): raise PermissionError("Only the workspace owner can switch a flow on.")
        _apply_activate(fid, _who(user), st); return get_flow(user, fid)
    qid = _card(user, fid, "flow-activate", int(r["active_version"]), defn, st, True)
    if db.xn("UPDATE fl_flows SET state='activation_pending', pending_queue=?, pending_kind='activate', pending_version=?, pending_stamps=?, updated=? WHERE id=? AND state IN ('disabled','paused')",
             (qid, int(r["active_version"]), _dump(st), time.time(), fid)) != 1: raise TransitionError("The flow changed; reload.")
    _audit(fid, _who(user), "activation_requested", {"version": r["active_version"], "queue_id": qid})
    return get_flow(user, fid)

def _apply_activate(fid, by, stamps):
    now = time.time()
    db.x("UPDATE fl_flows SET state='active', stamps=?, activated_at=COALESCE(activated_at, ?), pending_queue=NULL, pending_kind=NULL, pending_version=NULL, pending_stamps=NULL, reason=NULL, updated=? WHERE id=?",
         (_dump(stamps), now, now, fid))
    _audit(fid, by, "activated", {"stamps": sorted(stamps)})

def _role_of(username):
    try:
        r = db.q("SELECT role FROM users WHERE username=?", (username,), one=True)
        return r["role"] if r else None
    except Exception: return None

def _reconcile_flow(r, now=None):
    """Settle a pending publish / activate card: approved by the OWNER with unchanged stamps -> applied; rejected -> back; stale -> refused."""
    if not r.get("pending_queue"): return
    now = _now(now)
    q = db.q("SELECT id, status, decided_by, decided, created, meta FROM queue WHERE id=?", (r["pending_queue"],), one=True)
    kind, ver, fid = r["pending_kind"], r["pending_version"], r["id"]
    def clear(state_note, flow_state=None):
        db.x("UPDATE fl_flows SET pending_queue=NULL, pending_kind=NULL, pending_version=NULL, pending_stamps=NULL, reason=?, updated=?"
             + (", state=?" if flow_state else "") + " WHERE id=? AND pending_queue=?",
             (state_note, now, *((flow_state,) if flow_state else ()), fid, r["pending_queue"]))
        if kind == "publish": db.x("UPDATE fl_versions SET state='draft', note=? WHERE flow_id=? AND version=? AND state='publish_pending'", (state_note, fid, ver))
    if not q: clear("the approval card is gone; ask again", "disabled" if kind == "activate" else None); return
    if q["status"] in ("pending", "blocked_guardrail"):
        if now - (q["created"] or now) > APPROVAL_TTL: clear("approval expired; ask again", "disabled" if kind == "activate" else None); _audit(fid, "system", "approval_expired", {"queue_id": q["id"]})
        return
    if q["status"] == "rejected":
        clear(f"not approved by {q['decided_by']}", "disabled" if kind == "activate" else None); _audit(fid, q["decided_by"] or "?", f"{kind}_rejected", {"queue_id": q["id"]}); return
    if q["status"] != "approved": return
    if _role_of(q["decided_by"]) != "owner":
        clear(f"approved by {q['decided_by']}, who is not the workspace owner: ask again", "disabled" if kind == "activate" else None)
        _audit(fid, q["decided_by"] or "?", f"{kind}_refused_non_owner", {"queue_id": q["id"]}); return
    meta = _j(q["meta"], {}); stamps = _j(r["pending_stamps"], {})
    v = db.q("SELECT * FROM fl_versions WHERE flow_id=? AND version=? AND tenant=?", (fid, ver, tenant_key()), one=True)
    why = _stamp_block(stamps) or (None if (v and meta.get("def_hash") == v["def_hash"]) else "the version changed after the card was made")
    if why:
        clear(f"approval no longer valid: {why}", "disabled" if kind == "activate" else None); _audit(fid, "system", f"{kind}_stale", why); return
    if kind == "publish": _apply_publish(fid, ver, q["decided_by"], stamps)
    else: _apply_activate(fid, q["decided_by"], stamps)

def reconcile(now=None):
    _init()
    for r in db.q("SELECT * FROM fl_flows WHERE tenant=? AND pending_queue IS NOT NULL", (tenant_key(),)): _reconcile_flow(r, now)

FLOW_CARD_KINDS = ("flow-publish", "flow-activate", "flow-crm-proposal")
def is_flow_card(kind) -> bool:
    """Queue card kinds this module makes: publish / activate / CRM proposal cards and the per-channel '<channel> flow message' drafts."""
    k = kind or ""
    return k in FLOW_CARD_KINDS or k.endswith(" flow message")

def on_queue_decision(item, decision, by=None):
    """db.decide hook (A4): a decision on a flow card reaches this module AT DECISION TIME instead of waiting for the next tick.
    Publish / activate cards settle through _reconcile_flow, so the owner-only, unchanged-stamps and unchanged-version checks are exactly
    the tick's: a non-owner approval is refused there and never applied; a second decision on the same card finds nothing pending and does
    nothing. Action cards (a message draft, a CRM proposal) only mark the waiting enrolment due now: the worker advances it on its next
    pass with every usual re-check. Nothing is sent, written or activated from here beyond what the tick would have done."""
    if not is_flow_card(item.get("kind")): return None
    _init()
    meta = _j(item.get("meta"), {}) if isinstance(item.get("meta"), (str, type(None))) else dict(item.get("meta") or {})
    fid = meta.get("flow")
    if not fid or (meta.get("tenant") and meta.get("tenant") != tenant_key()): return None
    if item.get("kind") in ("flow-publish", "flow-activate"):
        r = db.q("SELECT * FROM fl_flows WHERE id=? AND tenant=? AND pending_queue=?", (fid, tenant_key(), item.get("id")), one=True)
        if not r: return "nothing_pending"
        _reconcile_flow(dict(r)); return "settled"
    if meta.get("enrollment") and meta.get("flow_action"):
        n = db.xn("UPDATE fl_enrollments SET next_due=?, updated=? WHERE id=? AND tenant=? AND state='awaiting_approval' AND wait_action=?",
                  (time.time(), time.time(), str(meta["enrollment"]), tenant_key(), str(meta["flow_action"])))
        return "due_now" if n else "nothing_waiting"
    return None

# ------------------------------------------------------------------ flow control
def _move_flow(fid, to, frm, reason=None):
    if to not in set().union(*[FLOW_MOVES[f] for f in frm]): raise TransitionError("not allowed")
    ph = ",".join("?" * len(frm))
    return db.xn(f"UPDATE fl_flows SET state=?, reason=?, updated=? WHERE id=? AND state IN ({ph})", (to, reason, time.time(), fid, *frm))

def pause(user, fid):
    r = _flow_row(user, fid)
    if _move_flow(fid, "paused", ("active",), "paused by " + _who(user)) != 1: raise TransitionError(f"A flow that is {r['state']} cannot be paused.")
    _audit(fid, _who(user), "paused"); return get_flow(user, fid)

def resume(user, fid):
    """Paused -> active when the connections are exactly as approved; otherwise a new activation approval is needed."""
    r = _flow_row(user, fid)
    if r["state"] != "paused": raise TransitionError(f"A flow that is {r['state']} cannot be resumed.")
    why = _stamp_block(_j(r["stamps"], {}))
    if why:
        out = request_activate(user, fid); out["note"] = f"needs a fresh approval: {why}"; return out
    if _move_flow(fid, "active", ("paused",)) != 1: raise TransitionError("The flow changed; reload.")
    _audit(fid, _who(user), "resumed"); return get_flow(user, fid)

def cancel_flow(user, fid):
    r = _flow_row(user, fid)
    if r["state"] == "cancelled": raise TransitionError("Already cancelled.")
    db.x("UPDATE fl_flows SET state='cancelled', reason=?, pending_queue=NULL, pending_kind=NULL, updated=? WHERE id=?", ("cancelled by " + _who(user), time.time(), fid))
    n = db.xn(f"UPDATE fl_enrollments SET state='cancelled', open=NULL, reason='flow cancelled', updated=? WHERE flow_id=? AND tenant=? AND state IN ({','.join('?' * len(OPEN_STATES))})",
              (time.time(), fid, tenant_key(), *OPEN_STATES))
    _audit(fid, _who(user), "cancelled", {"enrollments_cancelled": n}); return get_flow(user, fid)

def rollback(user, fid, to_version, migrate=False):
    """Point NEW enrolments at an earlier published version. Running enrolments stay pinned unless migrate=True (then only those
    whose current node exists with the same type in the target move; the rest are listed)."""
    if not _is_owner(user): raise PermissionError("Only the workspace owner can roll back a flow.")
    r = _flow_row(user, fid); v = _version(fid, to_version)
    if v["state"] not in ("superseded", "published") or not v["published_at"]: raise TransitionError("Only a previously published version can be rolled back to.")
    if r["pending_queue"]: raise TransitionError("An approval for this flow is waiting.")
    why = _stamp_block(_j(v["stamps"], {}))
    if why: raise TransitionError(f"Connections changed since version {v['version']} was approved ({why}); publish it again as a new version instead.")
    db.x("UPDATE fl_versions SET state='superseded' WHERE flow_id=? AND tenant=? AND state='published'", (fid, tenant_key()))
    db.x("UPDATE fl_versions SET state='published' WHERE id=?", (v["id"],))
    db.x("UPDATE fl_flows SET active_version=?, updated=? WHERE id=?", (int(to_version), time.time(), fid))
    moved, kept = [], []
    if migrate:
        tdef = _j(v["definition"], {}); tnodes = {n["id"]: n["type"] for n in tdef.get("nodes", [])}
        for e in db.q(f"SELECT * FROM fl_enrollments WHERE flow_id=? AND tenant=? AND version!=? AND state IN ({','.join('?' * len(OPEN_STATES))})", (fid, tenant_key(), int(to_version), *OPEN_STATES)):
            cur = _defn(fid, e["version"]); ctype = next((n["type"] for n in cur.get("nodes", []) if n["id"] == e["node"]), None)
            if e["node"] in tnodes and tnodes[e["node"]] == ctype and db.xn("UPDATE fl_enrollments SET version=? WHERE id=? AND version=?", (int(to_version), e["id"], e["version"])) == 1:
                moved.append(e["id"]); _hist(e, e["node"], "migrated", f"v{e['version']}->v{to_version}", {"by": _who(user)})
            else: kept.append({"id": e["id"], "why": f"node {e['node']} is not in version {to_version} with the same type"})
    _audit(fid, _who(user), "rolled_back", {"to": int(to_version), "migrate": bool(migrate), "moved": len(moved), "kept": len(kept)})
    out = get_flow(user, fid); out["migration"] = {"moved": moved, "kept": kept, "requested": bool(migrate)}; return out

def history(user, fid):
    _flow_row(user, fid)
    return [{"actor": a["actor"], "action": a["action"], "detail": _j(a["detail"], a["detail"]), "at": a["at"]}
            for a in db.q("SELECT * FROM fl_audit WHERE flow_id=? AND tenant=? ORDER BY id", (fid, tenant_key()))]

# ------------------------------------------------------------------ contacts (identity resolution, merge candidates)
def _idents(c):
    c = c or {}; out = []
    if c.get("email") and "@" in str(c["email"]): out.append("email:" + str(c["email"]).strip().lower())
    if c.get("phone"):
        d = re.sub(r"[^\d+]", "", str(c["phone"]))
        if len(re.sub(r"\D", "", d)) >= 7: out.append("phone:" + d)
    if c.get("channel") and c.get("handle"): out.append(f"{str(c['channel']).lower()}:{str(c['handle']).strip().lower()}")
    return out

def resolve_contact(contact):
    """One contact id for every identifier the person arrives with. Two existing ids linked by a new event are a MERGE CANDIDATE
    (proposed through the gate by a crm_merge step), never merged silently. -> (contact_id, merge_candidates)."""
    _init(); ids = _idents(contact)
    if not ids: raise FlowError("the event has no contact identifier (email, phone or channel handle)")
    t = tenant_key(); ph = ",".join("?" * len(ids))
    found = db.q(f"SELECT ident, contact_id, created FROM fl_contacts WHERE tenant=? AND ident IN ({ph}) ORDER BY created, contact_id", (t, *ids))
    cid = found[0]["contact_id"] if found else "ct_" + secrets.token_hex(6)
    now = time.time()
    for i in ids: db.x("INSERT OR IGNORE INTO fl_contacts(tenant, ident, contact_id, created) VALUES(?,?,?,?)", (t, i, cid, now))
    rows = db.q(f"SELECT ident, contact_id, created FROM fl_contacts WHERE tenant=? AND ident IN ({ph}) ORDER BY created, contact_id", (t, *ids))
    distinct = list(dict.fromkeys(r["contact_id"] for r in rows))
    return distinct[0], [{"contact_id": d, "idents": [r["ident"] for r in rows if r["contact_id"] == d]} for d in distinct[1:]]

def _addr(contact, channel):
    c = contact or {}
    if channel == "email": return str(c.get("email") or "").strip().lower() or None
    if channel in ("sms", "whatsapp"): return re.sub(r"[^\d+]", "", str(c.get("phone") or "")) or None
    if c.get("channel") == channel and c.get("handle"): return str(c["handle"])
    return None

def _rec(contact):
    c = contact or {}
    return str(c.get("email") or "").strip().lower() or re.sub(r"[^\d+]", "", str(c.get("phone") or "")) or None

# ------------------------------------------------------------------ events: verification, dedupe, enrolment
def create_hook(user, provider, conn=None):
    """A signed webhook source. Owner only. The secret is shown ONCE here and never again."""
    if not _is_owner(user): raise PermissionError("Only the workspace owner can create webhook sources.")
    _init(); provider = str(provider or "").strip().lower()
    if not NAME_RX.match(provider): raise FlowError("provider must be a short lower-case name (letters, digits, '_')")
    if conn is not None:
        from . import connections
        if conn not in connections.CONN: raise FlowError(f"unknown connection {conn!r}")
    hid = "hk_" + secrets.token_hex(8); secret = secrets.token_hex(32)
    db.x("INSERT INTO fl_hooks(id, tenant, member, provider, conn, stamp, secret, created) VALUES(?,?,?,?,?,?,?,?)",
         (hid, tenant_key(), _who(user), provider, conn, _dump(_stamps([conn])[conn]) if conn else None, secret, time.time()))
    _audit(None, _who(user), "hook_created", {"hook": hid, "provider": provider, "conn": conn})
    return {"id": hid, "provider": provider, "conn": conn, "secret": secret, "url": f"/api/flows/webhooks/{tenant_key()}/{hid}",
            "signing": "header X-Flow-Timestamp: unix seconds; X-Flow-Signature: hex HMAC-SHA256(secret, '<timestamp>.' + raw body)",
            "note": "copy the secret now: it is not shown again"}

def list_hooks(user):
    if not _is_owner(user): raise PermissionError("Only the workspace owner can see webhook sources.")
    _init()
    return [{"id": h["id"], "provider": h["provider"], "conn": h["conn"], "created": h["created"], "revoked": h["revoked"],
             "url": f"/api/flows/webhooks/{tenant_key()}/{h['id']}", "secret_hint": "…" + h["secret"][-4:]}
            for h in db.q("SELECT * FROM fl_hooks WHERE tenant=? ORDER BY created", (tenant_key(),))]

def revoke_hook(user, hid):
    if not _is_owner(user): raise PermissionError("Only the workspace owner can revoke webhook sources.")
    _init()
    if db.xn("UPDATE fl_hooks SET revoked=? WHERE id=? AND tenant=? AND revoked IS NULL", (time.time(), hid, tenant_key())) != 1: raise NotFound("Not found")
    _audit(None, _who(user), "hook_revoked", {"hook": hid}); return {"ok": True}

def sign(secret, ts, raw: bytes):
    return hmac.new(str(secret).encode(), str(int(ts)).encode() + b"." + raw, hashlib.sha256).hexdigest()

def _reject(hook_id, reason, raw=b"", now=None):
    db.x("INSERT INTO fl_events(tenant, source, hook_id, status, reason, body_hash, received) VALUES(?,?,?,?,?,?,?)",
         (tenant_key(), "webhook", hook_id, "rejected", reason, hashlib.sha256(raw or b"").hexdigest(), _now(now)))
    return {"status": "rejected", "reason": reason}

def _acct_fp(acct):
    return hashlib.sha256(str(acct).encode()).hexdigest()[:16] if acct else None

KNOWN_KINDS = ("inbound_message", "comment", "form_submission", "account_event")

def ingest(hook_id, raw: bytes, headers, now=None):
    """Verify one signed callback, then record, dedupe and enrol. -> (http_status, body). Nothing about the payload is trusted before
    the signature, the replay window, the event id and the account generation all pass."""
    _init(); now = _now(now); h = {str(k).lower(): v for k, v in (headers or {}).items()}
    hook = db.q("SELECT * FROM fl_hooks WHERE id=? AND tenant=?", (str(hook_id), tenant_key()), one=True)
    if not hook or hook["revoked"]: return 404, {"detail": "Not found"}
    if len(raw or b"") > MAX_BODY: return 413, _reject(hook_id, "body too large", b"", now)
    ts, sig = h.get("x-flow-timestamp"), str(h.get("x-flow-signature") or "")
    if sig.startswith("sha256="): sig = sig[7:]
    try: tsv = int(str(ts))
    except (TypeError, ValueError): return 401, _reject(hook_id, "missing or malformed timestamp", raw, now)
    if not sig or not hmac.compare_digest(sign(hook["secret"], tsv, raw or b""), sig): return 401, _reject(hook_id, "bad signature", raw, now)
    if abs(now - tsv) > REPLAY_WINDOW: return 401, _reject(hook_id, f"outside the {REPLAY_WINDOW}s replay window", raw, now)
    try: ev = json.loads(raw)
    except (ValueError, UnicodeDecodeError): return 400, _reject(hook_id, "body is not JSON", raw, now)
    if not isinstance(ev, dict): return 400, _reject(hook_id, "body must be a JSON object", raw, now)
    eid = ev.get("id")
    if not isinstance(eid, str) or not EVENT_ID_RX.match(eid): return 400, _reject(hook_id, "event id missing or malformed", raw, now)
    aliases = ev.get("aliases") or []
    if not isinstance(aliases, list) or len(aliases) > 10 or any(not isinstance(a, str) or not EVENT_ID_RX.match(a) for a in aliases):
        return 400, _reject(hook_id, "aliases must be up to 10 event ids", raw, now)
    typ = ev.get("type")
    if not isinstance(typ, str) or not typ.strip() or len(typ) > 80: return 400, _reject(hook_id, "event type missing", raw, now)
    if not isinstance(ev.get("contact") or {}, dict) or not isinstance(ev.get("data") or {}, dict): return 400, _reject(hook_id, "contact and data must be objects", raw, now)
    if hook["conn"]:
        stamp = _j(hook["stamp"], {})
        why = _stamp_block({hook["conn"]: stamp})
        if why: return 409, _reject(hook_id, f"account generation check failed: {why}", raw, now)
        if ev.get("account") is not None and stamp.get("account") and _acct_fp(ev.get("account")) != stamp.get("account"):
            return 409, _reject(hook_id, "the event names a different account than the one this source was connected to", raw, now)
    kind = typ if typ in KNOWN_KINDS else "webhook"
    res = accept_event({"source": "webhook", "hook_id": hook["id"], "ns": hook["provider"], "event_id": eid, "aliases": aliases, "kind": kind,
                        "type": typ, "contact": ev.get("contact") or {}, "data": ev.get("data") or {}, "body_hash": hashlib.sha256(raw).hexdigest(),
                        "channel": (ev.get("data") or {}).get("channel"), "text": (ev.get("data") or {}).get("text")}, now)
    return 200, res

def _claim_keys(keys, fields):
    """Insert the event and ALL its keys atomically (BEGIN IMMEDIATE), or report the event it duplicates. Safe across processes."""
    t = tenant_key()
    with db._lock:
        c = db.conn(); c.isolation_level = None
        try:
            for i in range(60):
                try: c.execute("BEGIN IMMEDIATE"); break
                except sqlite3.OperationalError as ex:
                    if i == 59 or not ("locked" in str(ex).lower() or "busy" in str(ex).lower()): raise
                    time.sleep(0.02 * (1 + i % 5))
            ph = ",".join("?" * len(keys))
            hit = c.execute(f"SELECT event_row FROM fl_event_keys WHERE tenant=? AND k IN ({ph}) LIMIT 1", (t, *keys)).fetchone()
            if hit:
                c.execute("COMMIT"); return None, hit[0]
            cur = c.execute("INSERT INTO fl_events(tenant, source, hook_id, event_id, kind, type, status, reason, contact, payload, body_hash, received) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (t, fields["source"], fields.get("hook_id"), fields["event_id"], fields["kind"], fields.get("type"), "accepted", None,
                             _dump(fields.get("contact") or {})[:8000], _dump(fields.get("data") or {})[:20000], fields.get("body_hash"), fields["received"]))
            rid = cur.lastrowid
            c.executemany("INSERT INTO fl_event_keys(tenant, k, event_row) VALUES(?,?,?)", [(t, k, rid) for k in keys])
            c.execute("COMMIT"); return rid, None
        except BaseException:
            try: c.execute("ROLLBACK")
            except Exception: pass
            raise
        finally: c.close()

def _trigger_of(defn):
    return next(((n["id"], n.get("trigger") or {}) for n in defn.get("nodes", []) if n.get("type") == "trigger"), (None, {}))

def _matches(tr, ev):
    t, k = tr.get("type"), ev["kind"]
    if t == "webhook": return k == "webhook" and tr.get("event") in (ev.get("type"), "*") and tr.get("provider") in (None, ev.get("ns"))
    if t == "inbound_message":
        if k != "inbound_message" or tr.get("channel") not in (None, "", ev.get("channel")): return False
        if tr.get("keyword"):
            from . import lead_magnet
            return lead_magnet.keyword_requested(ev.get("text"), tr["keyword"])
        return True
    if t == "comment_keyword":
        if k != "comment": return False
        from . import lead_magnet
        return bool(ev.get("verified_keyword") and str(ev["verified_keyword"]).lower() == str(tr.get("keyword")).lower()) or lead_magnet.keyword_requested(ev.get("text"), tr.get("keyword"))
    if t == "form_submission": return k == "form_submission" and tr.get("form") in (None, "", (ev.get("data") or {}).get("form"))
    if t == "account_event": return k == "account_event" and ev.get("type") in (tr.get("events") or [])
    return False

def accept_event(ev, now=None):
    """Record one verified event (deduplicated across its id and aliases), then enrol it in every ACTIVE flow whose published trigger matches."""
    _init(); now = _now(now)
    ns = ev.get("ns") or ev["source"]
    keys = list(dict.fromkeys([f"{ns}:{ev['event_id']}"] + [f"{ns}:{a}" for a in ev.get("aliases") or []]))
    rid, dup = _claim_keys(keys, {**ev, "received": now})
    if dup: return {"status": "duplicate", "event": dup, "enrolled": []}
    enrolled, skipped = [], []
    if ev["kind"] == "inbound_message": _route_reply(ev, now)
    for f in db.q("SELECT * FROM fl_flows WHERE tenant=? AND state='active' AND active_version IS NOT NULL", (tenant_key(),)):
        defn = _defn(f["id"], f["active_version"]); _tid, tr = _trigger_of(defn)
        if not _matches(tr, ev): continue
        if ev["kind"] == "inbound_message" and Q.classify_reply(ev.get("text"))["intent"] == "opt_out": skipped.append({"flow": f["id"], "why": "opt-out message"}); continue
        try: r = enroll(f, ev.get("contact") or {}, f"evt:{rid}", {"trigger": tr.get("type"), "event": rid, "event_id": ev["event_id"], "source": ns,
                                                                  "utm": (ev.get("data") or {}).get("utm")}, ev, now)
        except FlowError as ex: skipped.append({"flow": f["id"], "why": str(ex)}); continue
        (enrolled if r.get("created") else skipped).append({"flow": f["id"], "enrollment": r["id"], **({} if r.get("created") else {"why": r["why"]})})
    db.x("UPDATE fl_events SET enrolled=? WHERE id=?", (_dump({"enrolled": enrolled, "skipped": skipped}), rid))
    return {"status": "accepted", "event": rid, "enrolled": enrolled, "skipped": skipped}

_DEFN_CACHE: dict = {}
def _defn(fid, version):
    k = (str(db.path()), fid, int(version))
    if k not in _DEFN_CACHE:
        r = db.q("SELECT definition, state FROM fl_versions WHERE flow_id=? AND version=? AND tenant=?", (fid, int(version), tenant_key()), one=True)
        if not r: return {}
        if r["state"] not in ("published", "superseded"): return _j(r["definition"], {})   # drafts are never cached
        _DEFN_CACHE[k] = _j(r["definition"], {})
    return _DEFN_CACHE[k]

def enroll(flow, contact, enroll_key, source, ev=None, now=None):
    """Pin one contact to the flow's CURRENT active version. Dedupe: the same event/enroll key once; one open enrolment per contact."""
    now = _now(now); cid, merges = resolve_contact(contact)
    defn = _defn(flow["id"], flow["active_version"]); tid, _tr = _trigger_of(defn)
    first = next((e["to"] for e in defn.get("edges", []) if e.get("from") == tid), None)
    ctx = {"answers": dict((ev or {}).get("data", {}).get("answers") or {}), "inbound": [], "visits": {}, "entered": {}, "merge_candidates": merges,
           "event": {"type": (ev or {}).get("type"), "kind": (ev or {}).get("kind"), "data": {k: v for k, v in ((ev or {}).get("data") or {}).items() if k != "answers"}}}
    if ev and ev.get("kind") == "inbound_message" and ev.get("text"):
        ctx["inbound"].append({"channel": ev.get("channel"), "text": str(ev["text"])[:2000], "ts": now, "intent": Q.classify_reply(ev["text"])["intent"]})
    eid = "enr_" + secrets.token_hex(6)
    n = db.xn("INSERT OR IGNORE INTO fl_enrollments(id, tenant, flow_id, version, member, contact_key, contact, enroll_key, open, state, node, ctx, next_due, source, created, updated) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (eid, tenant_key(), flow["id"], int(flow["active_version"]), flow["member"], cid, _dump(contact)[:8000], enroll_key, 1, "active", first,
               _dump(ctx), now, _dump(source), now, now))
    if n != 1:
        prev = db.q("SELECT id FROM fl_enrollments WHERE tenant=? AND flow_id=? AND enroll_key=?", (tenant_key(), flow["id"], enroll_key), one=True)
        if prev: return {"id": prev["id"], "created": False, "why": "already enrolled for this event"}
        prev = db.q("SELECT id FROM fl_enrollments WHERE tenant=? AND flow_id=? AND contact_key=? AND open=1", (tenant_key(), flow["id"], cid), one=True)
        return {"id": prev["id"] if prev else None, "created": False, "why": "this person is already in this flow"}
    e = db.q("SELECT * FROM fl_enrollments WHERE id=?", (eid,), one=True)
    _hist(e, tid, "enrolled", "pinned", {"version": int(flow["active_version"]), "source": source, "merge_candidates": merges}, now)
    return {"id": eid, "created": True}

def _route_reply(ev, now):
    """An inbound message from a contact: an opt-out is recorded (lifecycle suppression) and stops every open enrolment for that person;
    any other reply is added to their open enrolments and wakes those waiting for a reply."""
    contact = ev.get("contact") or {}
    try: cid, _m = resolve_contact(contact)
    except FlowError: return
    cls = Q.classify_reply(ev.get("text"))
    ph = ",".join("?" * len(OPEN_STATES))
    rows = db.q(f"SELECT * FROM fl_enrollments WHERE tenant=? AND contact_key=? AND state IN ({ph})", (tenant_key(), cid, *OPEN_STATES))
    if cls["intent"] == "opt_out":
        rec = _rec(contact) or _addr(contact, ev.get("channel"))
        if rec:
            from . import lifecycle
            scope = "all" if re.search(r"contact|leave me alone|never", str(ev.get("text") or ""), re.I) else (ev.get("channel") or "all")
            lifecycle.record_event(rec, "opted_out", channel=scope, detail=f"flow reply: {str(ev.get('text'))[:80]}", ts=now)
        for e in rows:
            if db.xn("UPDATE fl_enrollments SET state='stopped', open=NULL, reason='opted out', updated=? WHERE id=? AND state=?", (now, e["id"], e["state"])) == 1:
                _hist(e, e["node"], "stopped", "opt_out", {"text": str(ev.get("text"))[:200]}, now)
        return
    for e in rows:
        ctx = _j(e["ctx"], {}); ctx.setdefault("inbound", []).append({"channel": ev.get("channel"), "text": str(ev.get("text") or "")[:2000], "ts": now, "intent": cls["intent"]})
        db.x("UPDATE fl_enrollments SET ctx=?, updated=?" + (", state='active', next_due=?" if e["state"] == "waiting_reply" else "") + " WHERE id=?",
             (_dump(ctx), now, *((now,) if e["state"] == "waiting_reply" else ()), e["id"]))
        _hist(e, e["node"], "reply", cls["intent"], {"text": str(ev.get("text"))[:200]}, now)

def on_inbound(channel, sender, text, message_id, contact=None, now=None):
    """Entry point for a channel handler (or the poller) with one inbound message."""
    from . import lead_search; lead_search.on_inbound_reply(channel, (contact or {}).get("email") or (contact or {}).get("phone") or sender, text)   # NEW-07
    c = dict(contact or {}); c.setdefault("channel", channel); c.setdefault("handle", str(sender))
    if channel in ("sms", "whatsapp") and not c.get("phone") and re.sub(r"\D", "", str(sender)): c["phone"] = str(sender)
    if channel == "email" and not c.get("email") and "@" in str(sender): c["email"] = str(sender)
    return accept_event({"source": "channel", "ns": f"msg:{channel}", "event_id": str(message_id), "kind": "inbound_message", "type": "inbound_message",
                         "channel": channel, "text": text, "contact": c, "data": {"channel": channel}}, now)

# ------------------------------------------------------------------ evaluation
def _field(ctx, contact, path):
    parts = str(path).split(".")
    if parts[0] == "reply": return (ctx.get("inbound") or [{}])[-1].get("text")
    if parts[0] == "tags": return list((contact or {}).get("tags") or [])
    root = {"answers": ctx.get("answers") or {}, "contact": contact or {}, "event": (ctx.get("event") or {}).get("data") or {}}.get(parts[0])
    if root is None: root, parts = ctx.get("answers") or {}, ["answers"] + parts
    v = root
    for p in parts[1:]:
        v = v.get(p) if isinstance(v, dict) else None
    return v

def eval_condition(node, ctx, contact, defn):
    """-> (outcome true|false|unknown, reason). Amounts compare exactly; a range that straddles the line, a refusal, a question or a
    different currency / period is UNKNOWN (never guessed)."""
    op, val = node.get("op"), _field(ctx, contact, node.get("field"))
    if op == "exists": return ("true", "present") if val not in (None, "", []) else ("false", "missing")
    if op in ("has_tag", "lacks_tag"):
        tags = {str(t).lower() for t in (val or [])}; has = str(node.get("value") or "").lower() in tags
        return ("true" if has == (op == "has_tag") else "false"), f"tags {sorted(tags)}"
    if op == "intent_is":
        if val in (None, ""): return "unknown", "no reply yet"
        cls = Q.classify_reply(val, defn.get("definitions"))
        if cls["intent"] == "opt_out": return "false", "opt-out"
        return ("true" if cls["intent"] == node.get("value") else "false"), f"reply read as {cls['intent']} ({cls['why']})"
    if op == "choice":
        r = Q.norm_choice(val, node.get("kind"))
        if r["status"] != "answered": return "unknown", r.get("contradiction") or r.get("why") or "not answered"
        want = node.get("value")
        ok = r["value"] in want if isinstance(want, list) else r["value"] == want
        return ("true" if ok else "false"), f"{node.get('kind')}: {r['value']}"
    if op in ("gte", "gt", "lte", "lt"):
        p = Q.parse_amount(val, currency=None)
        if p["status"] not in ("answered", "range"): return "unknown", f"amount {p['status']}: {p['why']}"
        want_cur = node.get("currency") or (defn.get("settings") or {}).get("currency")
        note = ""
        if p["currency"] and want_cur and p["currency"] != want_cur: return "unknown", f"answer is in {p['currency']}, the rule is in {want_cur} (not converted)"
        if not p["currency"] and want_cur: note = f" (no currency stated: read as {want_cur}, the business's currency)"
        if node.get("period") and p["period"] and p["period"] != node["period"]: return "unknown", f"answer is per {p['period']}, the rule is per {node['period']} (not converted)"
        T, lo, hi = Q.money_exact(node["value"]), p["low"], p["high"]
        rng = f"{lo}" if lo == hi else f"{lo}-{hi}"
        if op == "gte": res = "true" if lo >= T else "false" if hi < T else "unknown"
        elif op == "gt": res = "true" if lo > T else "false" if hi <= T else "unknown"
        elif op == "lte": res = "true" if hi <= T else "false" if lo > T else "unknown"
        else: res = "true" if hi < T else "false" if lo >= T else "unknown"
        return res, f"{rng} {op} {T}" + (" (the range straddles the line)" if res == "unknown" else "") + note
    if val in (None, ""): return "unknown", f"{node.get('field')} not answered"
    if op == "eq": return ("true" if str(val).strip().lower() == str(node.get("value")).strip().lower() else "false"), f"{val!r}"
    if op == "neq": return ("true" if str(val).strip().lower() != str(node.get("value")).strip().lower() else "false"), f"{val!r}"
    if op == "in": return ("true" if str(val).strip().lower() in [str(x).lower() for x in (node.get("value") or [])] else "false"), f"{val!r}"
    return "unknown", "unsupported comparison"

def _next(defn, nid, when=None):
    es = [e for e in defn.get("edges", []) if e.get("from") == nid]
    if when is None: return es[0]["to"] if es else None
    for e in es:
        if e.get("when") == when: return e["to"]
    for e in es:
        if e.get("when") == "default": return e["to"]
    return None

def _quiet_until(now, tz, qh):
    """Epoch when quiet hours end in the recipient's zone, or None when not in quiet hours."""
    z = ZoneInfo(tz); d = datetime.fromtimestamp(now, z); s, e = qh; h = d.hour
    inq = (h >= s or h < e) if s > e else (s <= h < e)
    if not inq: return None
    day = d.date() + (timedelta(days=1) if (s > e and h >= s) else timedelta(0))
    return datetime(day.year, day.month, day.day, e, 0, tzinfo=z).timestamp()

def prechecks(defn, node, contact, ctx, e_created, stamps, now, dry=False):
    """The checks run immediately before EVERY action step. -> {"ok", "do": proceed|skip|stop|hold|reschedule, "reason", "until", "checks"}."""
    from . import lifecycle
    st = defn.get("settings") or {}; checks = []
    a = node.get("action")
    def res(do, reason, until=None): return {"ok": do == "proceed", "do": do, "reason": reason, "until": until, "checks": checks}
    if a == "notify_team": checks.append("internal note: no person outside the team is contacted"); return res("proceed", None)
    rec = _rec(contact)
    stop_on = set(st.get("stop_on", STOP_EVENTS)) | {"opted_out", "revoked"}
    if rec:
        hit = [x["type"] for x in lifecycle.events(rec, e_created) if x["type"] in stop_on]
        if hit: return res("stop", f"stop event recorded: {hit[0]}")
    for k in ("buyer", "cancelled", "refunded"):
        if (contact or {}).get(k) and ({"buyer": "purchased"}.get(k, k)) in stop_on: return res("stop", f"contact status: {k}")
    checks.append("no stop event (purchase / cancellation / refund / opt-out)")
    country = str(((contact or {}).get("fields") or {}).get("country") or (contact or {}).get("country") or "").upper()
    if country and country in [str(c).upper() for c in st.get("blocked_countries") or []]: return res("skip", f"legal restriction: {country} is on this flow's blocked list")
    if a in ("crm_update", "crm_merge"):
        why = _stamp_block({"ghl": (stamps or {}).get("ghl")}) if (stamps or {}).get("ghl") else None
        if why: return res("hold", f"connection changed after activation: {why}")
        checks.append("CRM connection unchanged since approval"); return res("proceed", None)
    ch = str(node.get("channel") or "").lower(); purpose = node.get("purpose", "marketing")
    addr = _addr(contact, ch)
    if not addr: return res("skip", f"no {ch} address for this person")
    cs = lifecycle.consent(addr, ch)
    if not cs["ok"]: return res("stop", f"suppressed on {ch}: {', '.join(cs['reasons'])}")
    checks.append(f"not suppressed on {ch}")
    prefs = lifecycle.preferences(addr)
    if purpose != "transactional" and prefs.get("channels") is not None and ch not in prefs["channels"]:
        return res("skip", f"the person accepts {', '.join(prefs['channels']) or 'no channel'} only")
    checks.append("channel preference allows it")
    if purpose == "marketing":
        c = (contact or {}).get("consent") or {}; v = c.get(ch) if isinstance(c, dict) else None
        ok = v is True or (isinstance(v, dict) and v.get("given") is True and not v.get("pre_ticked"))
        if not ok: ok = any(x["type"] == "consented" and x["channel"] == ch for x in lifecycle.events(addr))
        if not ok: return res("skip", f"no recorded {ch} marketing consent (a follow, a comment or an emoji reply is not consent)")
        checks.append(f"{ch} consent recorded")
        if ch in ("sms", "whatsapp"):
            rq = lifecycle.requirements(ch, contact)
            if rq["blocked"]: return res("skip", f"legal requirements not met for {ch}: {', '.join(rq['unmet'])}")
            checks.append(f"{ch} legal requirements met")
    elif purpose == "reply":
        last = [m for m in ctx.get("inbound") or [] if m.get("channel") == ch]
        if not last or now - float(last[-1].get("ts") or 0) > REPLY_WINDOW: return res("skip", f"no message from this person on {ch} in the last 24 hours to reply to")
        if last[-1].get("intent") in ("reaction", "unanswered", "opt_out"): return res("skip", "their last message was only a reaction: not a request and not consent")
        checks.append("replying to the person's own message within 24 hours")
    cid = CHANNEL_CONN.get(ch)
    if cid and (stamps or {}).get(cid):
        why = _stamp_block({cid: stamps[cid]})
        if why: return res("hold", f"connection changed after activation: {why}")
        checks.append(f"{cid} connection unchanged since approval")
    if purpose != "reply":
        tz = lifecycle.recipient_tz(addr, contact)
        if not tz: return res("hold", "the person's timezone is unknown, so quiet hours cannot be checked (record it on the contact)")
        until = _quiet_until(now, tz, st.get("quiet_hours", [21, 8]))
        if until: return res("reschedule", f"quiet hours in {tz}", until)
        checks.append(f"outside quiet hours in {tz}")
    return res("proceed", None)

class _Missing(Exception): pass
def render(text, contact, ctx):
    def sub(m):
        key = m.group(1); dflt = m.group(2)
        v = _field(ctx, contact, key if "." in key else f"contact.{key}")
        if v in (None, ""):
            if dflt is not None: return dflt
            raise _Missing(key)
        return str(v)
    return re.sub(r"\{([a-z_][a-z0-9_.]*)(?:\|([^{}]*))?\}", sub, str(text), flags=re.I)

def guarded_text(template, contact, ctx):
    """Fill the template, soften spam words in place, then meaning_guard.preserve restores any negation, opt-out, condition, number or
    price the softener changed. -> (text, report)."""
    from . import lifecycle, meaning_guard
    filled = render(template, contact, ctx)
    soft, rep = lifecycle.safe_filter(filled)
    final, mg = meaning_guard.preserve(filled, soft, hold=False)
    return final, {"softened": rep.get("softened"), "restored": mg.get("restored", [])}

def crm_changes(node, contact, ctx, source, defn):
    """The explicit change set a crm_update step proposes. Amounts are exact strings with currency; nothing is invented."""
    ch = node.get("changes") or {}; out = []
    for k, v in (ch.get("fields") or {}).items():
        try: out.append({"kind": "field", "field": str(k), "to": render(v, contact, ctx) if isinstance(v, str) else v})
        except _Missing as m: out.append({"kind": "field", "field": str(k), "to": None, "skipped": f"no value for {m}"})
    for k, v in (ch.get("custom_fields") or {}).items():
        try: out.append({"kind": "custom_field", "field": str(k), "to": render(v, contact, ctx) if isinstance(v, str) else v})
        except _Missing as m: out.append({"kind": "custom_field", "field": str(k), "to": None, "skipped": f"no value for {m}"})
    for t in ch.get("tags_add") or []: out.append({"kind": "tag_add", "to": t})
    for t in ch.get("tags_remove") or []: out.append({"kind": "tag_remove", "to": t})
    if ch.get("pipeline_stage"): out.append({"kind": "pipeline_stage", "to": ch["pipeline_stage"]})
    if ch.get("assign_to"): out.append({"kind": "assignment", "to": ch["assign_to"]})
    if ch.get("task"):
        tk = ch["task"] if isinstance(ch["task"], dict) else {"title": str(ch["task"])}
        out.append({"kind": "task", "to": {"title": str(tk.get("title") or "Follow up"), "due_in_hours": tk.get("due_in_hours")}})
    if ch.get("source"): out.append({"kind": "source_attribution", "to": source, "rule": "first touch: an existing source in the CRM is kept"})
    opp = ch.get("opportunity")
    if opp:
        cur = opp.get("currency") or (defn.get("settings") or {}).get("currency")
        if opp.get("amount") is not None:
            out.append({"kind": "opportunity_amount", "to": {"amount": str(Q.money_exact(opp["amount"])), "currency": cur}})
        else:
            p = Q.parse_amount(_field(ctx, contact, opp["amount_from"]))
            if p["status"] in ("answered", "range") and (p["currency"] or cur):
                if p["currency"] and cur and p["currency"] != cur: out.append({"kind": "opportunity_amount", "to": None, "skipped": f"answer in {p['currency']}, pipeline in {cur}: not converted"})
                else: out.append({"kind": "opportunity_amount", "to": {"amount": str(p["low"]), "currency": p["currency"] or cur},
                                  **({"note": f"range {p['low']}-{p['high']}: proposed the low end"} if p["status"] == "range" else {})})
            else: out.append({"kind": "opportunity_amount", "to": None, "skipped": f"no amount proposed: answer {p['status']}" + (f" ({p['why']})" if p.get("why") else "") if p["status"] not in ("answered", "range") else "currency unknown"})
    return out

# ------------------------------------------------------------------ dry run
def dry_run(user, fid, body):
    """Walk the flow for a sample person without any side effect. Each node shows its decision; unsupported nodes are flagged."""
    r = _flow_row(user, fid); body = body if isinstance(body, dict) else {}
    ver = body.get("version") or (r["active_version"] or db.q("SELECT MAX(version) v FROM fl_versions WHERE flow_id=?", (fid,), one=True)["v"])
    v = _version(fid, ver); defn = _j(v["definition"], {})
    return simulate(defn, body.get("sample") or {}, now=body.get("now"))

def simulate(defn, sample, now=None):
    now = _now(now); val = validate(defn); uns = {u["node"]: u["reason"] for u in val["unsupported"]}
    contact = dict(sample.get("contact") or {}); replies = list(sample.get("replies") or [])
    ctx = {"answers": dict(sample.get("answers") or {}), "inbound": [], "visits": {}, "event": {"data": sample.get("data") or {}}}
    if sample.get("inbound"): ctx["inbound"].append({"channel": sample["inbound"].get("channel"), "text": sample["inbound"].get("text"), "ts": now,
                                                     "intent": Q.classify_reply(sample["inbound"].get("text"))["intent"]})
    byid = {n["id"]: n for n in defn.get("nodes", []) if isinstance(n, dict) and n.get("id")}
    tid, tr = _trigger_of(defn); steps = []; nid = tid
    ml = (defn.get("limits") or {}).get("max_loop_iterations") or 1; mx = min((defn.get("limits") or {}).get("max_steps", 100), MAX_STEPS_CAP)
    stamps = _stamps(val["connections"]) if val["connections"] else {}
    while nid and len(steps) < mx:
        n = byid.get(nid)
        if not n: steps.append({"node": nid, "type": "?", "decision": "missing node"}); break
        ctx["visits"][nid] = ctx["visits"].get(nid, 0) + 1
        s = {"node": nid, "type": n["type"], "unsupported": uns.get(nid)}
        if ctx["visits"][nid] > ml + 1: s["decision"] = "loop limit reached: hand to a person"; steps.append(s); break
        t = n["type"]
        if t == "trigger": s["decision"] = f"starts on {tr.get('type')}"; nid = _next(defn, nid)
        elif t == "condition":
            o, why = eval_condition(n, ctx, contact, defn); s.update(decision=f"{o}: {why}", outcome=o)
            nid = _next(defn, nid, o)
            if nid is None: s["decision"] += " -> no edge for this outcome: hand to a person"
        elif t == "branch":
            if replies:
                txt = replies.pop(0); cls = Q.classify_reply(txt, defn.get("definitions"))
                ctx["inbound"].append({"channel": None, "text": txt, "ts": now, "intent": cls["intent"]})
                if cls["intent"] == "opt_out": s.update(decision=f"reply {txt!r} is an opt-out: stopped and suppressed", outcome="opt_out"); steps.append(s); break
                s.update(decision=f"reply {txt!r} read as {cls['intent']} ({cls['why']})", outcome=cls["intent"]); nid = _next(defn, nid, cls["intent"])
            else: s.update(decision=f"no reply within {n.get('wait_seconds', 0)}s: unanswered", outcome="unanswered"); nid = _next(defn, nid, "unanswered")
        elif t == "delay": s["decision"] = f"wait {n.get('seconds')}s"; now += int(n.get("seconds") or 0); nid = _next(defn, nid)
        elif t == "action":
            pc = prechecks(defn, n, contact, ctx, now - 1, stamps, now, dry=True); s["checks"] = pc["checks"]
            if n.get("action") == "send_message" and pc["do"] == "proceed":
                try:
                    txt, rep = guarded_text(n.get("text"), contact, ctx); s["decision"] = f"would draft for approval: {txt[:200]!r}"; s["meaning_guard"] = rep
                except _Missing as m: s["decision"] = f"held: no value for {{{m}}}"; steps.append(s); break
            elif n.get("action") in ("crm_update",) and pc["do"] == "proceed":
                s["decision"] = "would propose CRM changes for approval"; s["changes"] = crm_changes(n, contact, ctx, {"trigger": tr.get("type")}, defn)
            elif n.get("action") == "crm_merge" and pc["do"] == "proceed": s["decision"] = "would propose a contact merge for approval if duplicates are found"
            elif pc["do"] == "proceed": s["decision"] = "internal note to the team"
            else: s["decision"] = f"{pc['do']}: {pc['reason']}"
            if pc["do"] in ("stop", "hold"): steps.append(s); break
            if pc["do"] == "reschedule": s["decision"] += f" (would wait until {datetime.fromtimestamp(pc['until'], timezone.utc).isoformat()})"; now = pc["until"]
            nid = _next(defn, nid)
        elif t == "human_escalation": s["decision"] = f"hand to a person: {n.get('reason') or 'escalation'}"; nid = None
        elif t == "end": s["decision"] = "end"; nid = None
        steps.append(s)
    return {"steps": steps, "validation": val, "unsupported": val["unsupported"], "side_effects": "none (dry run)"}

# ------------------------------------------------------------------ execution
def _set(e, **kw):
    kw["updated"] = time.time()
    cols = ", ".join(f"{k}=?" for k in kw)
    db.x(f"UPDATE fl_enrollments SET {cols} WHERE id=?", (*[v if not isinstance(v, (dict, list)) else _dump(v) for v in kw.values()], e["id"]))

def _close(e, state, reason, now):
    db.x("UPDATE fl_enrollments SET state=?, open=NULL, reason=?, lease_until=NULL, updated=? WHERE id=?", (state, reason, now, e["id"]))

def _claim_action(e, node, visit, kind, payload):
    aid = "fla_" + secrets.token_hex(6)
    n = db.xn("INSERT OR IGNORE INTO fl_actions(id, tenant, enrollment_id, node, visit, kind, state, payload, created, updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
              (aid, tenant_key(), e["id"], node, visit, kind, "claimed", _dump(payload)[:20000], time.time(), time.time()))
    row = db.q("SELECT * FROM fl_actions WHERE enrollment_id=? AND node=? AND visit=?", (e["id"], node, visit), one=True)
    return row, n == 1

def _queue_for_action(aid):
    return [r["id"] for r in db.q("SELECT id, meta FROM queue WHERE agent IN ('flows','ghl','email','sms','whatsapp','telegram','slack') AND meta LIKE ?", (f'%"flow_action": "{aid}"%',))]

def _do_action(e, defn, node, contact, ctx, stamps, now):
    """Run the prechecks, then propose through the gate. -> (do, reason, until, action_id)."""
    pc = prechecks(defn, node, contact, ctx, e["created"], stamps, now)
    visit = ctx["visits"].get(node["id"], 1)
    if pc["do"] != "proceed":
        _hist(e, node["id"], "precheck", pc["do"], {"reason": pc["reason"], "checks": pc["checks"]}, now)
        return pc["do"], pc["reason"], pc.get("until"), None
    a = node.get("action")
    if a == "notify_team":
        try: txt = render(node["text"], contact, ctx)
        except _Missing as m: return "hold", f"no value for {{{m}}}", None, None
        _hist(e, node["id"], "team_note", "recorded", {"text": txt[:500], "internal": True}, now)
        try: db.audit("flows", "flow_team_note", f"enrollment:{e['id']}", txt[:200])
        except Exception: pass
        return "done", None, None, None
    source = _j(e["source"], {})
    if a == "send_message":
        try: text, rep = guarded_text(node["text"], contact, ctx)
        except _Missing as m: return "hold", f"no value for {{{m}}} on this person", None, None
        payload = {"channel": node["channel"], "to": _addr(contact, node["channel"]), "text": text, "purpose": node.get("purpose", "marketing"), "meaning_guard": rep}
    elif a == "crm_update":
        payload = {"changes": crm_changes(node, contact, ctx, source, defn)}
    else:
        payload = {"merge": ctx.get("merge_candidates") or []}
        if not payload["merge"]:
            _hist(e, node["id"], "crm_merge", "skipped", {"reason": "no duplicate contact found"}, now); return "skip", "no duplicates", None, None
    row, won = _claim_action(e, node["id"], visit, a, payload)
    if not won and row["state"] != "claimed": return ("awaiting", None, None, row["id"]) if row["state"] == "proposed" else ("done", None, None, row["id"])
    qids = _queue_for_action(row["id"])            # crash between claim and enqueue: find the card instead of making a second one
    if not qids:
        meta = {"flow": e["flow_id"], "flow_version": e["version"], "enrollment": e["id"], "flow_action": row["id"], "tenant": tenant_key()}
        if a == "send_message":
            ch = node["channel"]; cid = CHANNEL_CONN.get(ch)
            meta.update(chat_id=payload["to"], conn_stamp=(stamps or {}).get(cid) or _stamps([cid]).get(cid), transport="per channel gate",
                        prospect_facing=True, opener=False, prior_contact=bool(ctx.get("inbound")))
            subj = str(node.get("subject") or f"Message from your automation ({ch})")[:150]
            qids = [db.enqueue(None, ch, f"{ch} flow message", f"{ch} (automation)", payload["to"], subj, text, meta, False)]
        else:
            body = "Proposed CRM changes (nothing is written until approved):\n" + "\n".join(
                f"- {c['kind']}{(' ' + c['field']) if c.get('field') else ''}: {_dump(c.get('to'))}" + (f" [{c['skipped']}]" if c.get("skipped") else "") + (f" ({c['note']})" if c.get("note") else "")
                for c in payload.get("changes", [])) if a == "crm_update" else "Proposed contact merge (never merged automatically):\n" + _dump(payload["merge"])
            qids = [db.enqueue(None, "flows", "flow-crm-proposal", "CRM (proposal)", e["contact_key"], f"CRM {'changes' if a == 'crm_update' else 'merge'} from automation", body,
                               {**meta, "crm_proposal": payload, "prospect_facing": False, "opener": False, "native_executor": None}, False)]
            stage = (node.get("changes") or {}).get("pipeline_stage"); opp = (contact.get("crm") or {}).get("opp_id")
            sid = ((defn.get("settings") or {}).get("crm_stage_ids") or {}).get(stage) if stage else None
            if a == "crm_update" and opp and sid:
                try:
                    from .adapters import ghl
                    g = ghl.propose("move_stage", {"opp_id": opp, "stage_id": sid}, "flows", why=f"automation {e['flow_id']} v{e['version']}")
                    db.x("UPDATE queue SET meta=json_set(meta, '$.flow_action', ?) WHERE id=?", (row["id"], g["queue_id"]))
                    qids.append(g["queue_id"])
                except Exception as ex: _hist(e, node["id"], "crm_native", "not proposed", {"reason": type(ex).__name__}, now)
    db.x("UPDATE fl_actions SET state='proposed', queue_ids=?, updated=? WHERE id=?", (_dump(qids), time.time(), row["id"]))
    _hist(e, node["id"], a, "proposed_for_approval", {"queue_ids": qids, **({"to": payload.get("to"), "text": payload.get("text")} if a == "send_message" else {})}, now)
    return "awaiting", None, None, row["id"]

def _check_approval(e, now):
    """-> (state, reason): approved | rejected | pending | expired, from the queue cards of the action the enrolment waits on."""
    row = db.q("SELECT * FROM fl_actions WHERE id=?", (e["wait_action"],), one=True)
    if not row: return "rejected", "action missing"
    qs = [db.q("SELECT id, status, created FROM queue WHERE id=?", (q,), one=True) for q in _j(row["queue_ids"], [])]
    qs = [q for q in qs if q]
    if not qs: return "rejected", "approval card missing"
    if any(q["status"] == "rejected" for q in qs):
        db.x("UPDATE fl_actions SET state='rejected', updated=? WHERE id=?", (now, row["id"])); return "rejected", "not approved by a person"
    if all(q["status"] == "approved" for q in qs):
        db.x("UPDATE fl_actions SET state='approved', updated=? WHERE id=?", (now, row["id"])); return "approved", None
    if any(now - (q["created"] or now) > APPROVAL_TTL for q in qs if q["status"] in ("pending", "blocked_guardrail")):
        db.x("UPDATE fl_actions SET state='expired', updated=? WHERE id=?", (now, row["id"])); return "expired", "approval expired"
    return "pending", None

def run_enrollment(e, now, worker):
    """Advance one leased enrolment as far as it can go now (bounded by STEP_BUDGET and the flow's limits)."""
    flow = db.q("SELECT * FROM fl_flows WHERE id=?", (e["flow_id"],), one=True)
    defn = _defn(e["flow_id"], e["version"]); byid = {n["id"]: n for n in defn.get("nodes", [])}
    contact = _j(e["contact"], {}); ctx = _j(e["ctx"], {}); ctx.setdefault("visits", {}); ctx.setdefault("entered", {})
    stamps = _j(flow["stamps"], {}) if flow else {}
    lim = defn.get("limits") or {}; ml = lim.get("max_loop_iterations") or 1; mx = min(int(lim.get("max_steps", 100)), MAX_STEPS_CAP)
    steps, node = int(e["steps"] or 0), e["node"]
    if e["state"] == "awaiting_approval":
        st, why = _check_approval(e, now)
        if st == "pending": _set(e, next_due=now + APPROVAL_POLL); return "awaiting"
        _hist(e, node, "approval", st, {"reason": why}, now)
        if st == "rejected": _close(e, "escalated", f"{why}: a person takes over", now); return "escalated"
        if st == "expired": _set(e, state="held", reason=why, wait_action=None); return "held"
        node = _next(defn, node); ctx["entered"].pop(e["node"], None)
        _set(e, state="active", node=node, wait_action=None, ctx=ctx)
    for _ in range(STEP_BUDGET):
        if node is None: _close(e, "completed", "path ended", now); _hist(e, None, "end", "completed", None, now); return "completed"
        n = byid.get(node)
        if not n: _close(e, "failed", f"node {node} missing from version {e['version']}", now); return "failed"
        if node not in ctx["entered"]: ctx["visits"][node] = ctx["visits"].get(node, 0) + 1; ctx["entered"][node] = now; steps += 1
        if ctx["visits"][node] > ml + 1 or steps > mx:
            _close(e, "escalated", "loop or step limit reached: a person takes over", now); _hist(e, node, "limit", "escalated", {"visits": ctx["visits"][node], "steps": steps}, now)
            _set(e, ctx=ctx, steps=steps); return "escalated"
        t = n["type"]; nxt = None
        if t == "trigger": nxt = _next(defn, node)
        elif t == "condition":
            o, why = eval_condition(n, ctx, contact, defn); _hist(e, node, "condition", o, {"why": why}, now); nxt = _next(defn, node, o)
            if nxt is None:
                _close(e, "escalated", f"condition {o} ({why}) has no path: a person takes over", now); _set(e, ctx=ctx, steps=steps); return "escalated"
        elif t == "branch":
            since = ctx["entered"][node]
            replies = [m for m in ctx.get("inbound") or [] if float(m.get("ts") or 0) > since]
            if replies:
                cls = Q.classify_reply(replies[-1]["text"], defn.get("definitions")); _hist(e, node, "branch", cls["intent"], {"why": cls["why"]}, now)
                nxt = _next(defn, node, cls["intent"])
            elif now < since + int(n.get("wait_seconds") or 0):
                _set(e, state="waiting_reply", node=node, next_due=since + int(n["wait_seconds"]), ctx=ctx, steps=steps); return "waiting_reply"
            else:
                _hist(e, node, "branch", "unanswered", {"waited": n.get("wait_seconds", 0)}, now); nxt = _next(defn, node, "unanswered")
            if nxt is None:
                _close(e, "escalated", "no path for that reply: a person takes over", now); _set(e, ctx=ctx, steps=steps); return "escalated"
        elif t == "delay":
            until = ctx["entered"][node] + int(n["seconds"])
            if now < until: _set(e, state="waiting", node=node, next_due=until, ctx=ctx, steps=steps); return "waiting"
            _hist(e, node, "delay", "elapsed", {"seconds": n["seconds"]}, now); nxt = _next(defn, node)
        elif t == "action":
            do, why, until, aid = _do_action(e, defn, n, contact, ctx, stamps, now)
            if do == "awaiting": _set(e, state="awaiting_approval", node=node, wait_action=aid, next_due=now + 1, ctx=ctx, steps=steps); return "awaiting_approval"
            if do == "reschedule":
                ctx["entered"].pop(node, None); ctx["visits"][node] -= 1; steps -= 1
                _set(e, state="active", node=node, next_due=until, ctx=ctx, steps=steps, reason=why); return "rescheduled"
            if do == "hold":
                ctx["entered"].pop(node, None); ctx["visits"][node] -= 1; steps -= 1
                _set(e, state="held", node=node, reason=why, ctx=ctx, steps=steps)
                if why and why.startswith("connection changed") and flow and flow["state"] == "active":
                    _move_flow(flow["id"], "paused", ("active",), why); _audit(flow["id"], "system", "paused", why)
                return "held"
            if do == "stop": _close(e, "stopped", why, now); _set(e, ctx=ctx, steps=steps); return "stopped"
            nxt = _next(defn, node)   # done / skip
        elif t == "human_escalation":
            _hist(e, node, "escalation", "handed_to_person", {"reason": n.get("reason"), "assign_to": n.get("assign_to")}, now)
            _close(e, "escalated", n.get("reason") or "handed to a person", now); _set(e, ctx=ctx, steps=steps); return "escalated"
        elif t == "end":
            _hist(e, node, "end", "completed", None, now); _close(e, "completed", "end", now); _set(e, ctx=ctx, steps=steps); return "completed"
        ctx["entered"].pop(node, None); node = nxt
        _set(e, node=node, ctx=ctx, steps=steps, state="active")
    _set(e, next_due=now, ctx=ctx, steps=steps); return "budget"

def run_due(now=None, worker=None, limit=50):
    """Lease and advance due enrolments of ACTIVE flows. One worker wins each lease (conditional UPDATE)."""
    _init(); now = _now(now); worker = worker or f"{os.getpid()}:{threading.get_ident()}"; out = []
    ph = ",".join("?" * len(DUE_STATES))
    rows = db.q(f"SELECT e.id FROM fl_enrollments e JOIN fl_flows f ON f.id=e.flow_id WHERE e.tenant=? AND f.state='active' AND e.state IN ({ph}) "
                "AND e.next_due<=? AND (e.lease_until IS NULL OR e.lease_until<?) ORDER BY e.next_due LIMIT ?", (tenant_key(), *DUE_STATES, now, now, int(limit)))
    for r in rows:
        if db.xn(f"UPDATE fl_enrollments SET lease_owner=?, lease_until=? WHERE id=? AND state IN ({ph}) AND next_due<=? AND (lease_until IS NULL OR lease_until<?)",
                 (worker, now + LEASE, r["id"], *DUE_STATES, now, now)) != 1: continue
        e = db.q("SELECT * FROM fl_enrollments WHERE id=?", (r["id"],), one=True)
        try: out.append({"id": e["id"], "result": run_enrollment(e, now, worker)})
        except Exception as ex: out.append({"id": e["id"], "result": "error", "error": type(ex).__name__}); _set(e, state="held", reason=f"error: {type(ex).__name__}")
        finally: db.x("UPDATE fl_enrollments SET lease_owner=NULL, lease_until=NULL WHERE id=? AND lease_owner=?", (r["id"], worker))
    return out

# ------------------------------------------------------------------ internal sources (polled) and schedules
def _cursor(src, table):
    try: mx = (db.q(f"SELECT MAX(id) m FROM {table}", one=True) or {}).get("m") or 0
    except Exception: return None, None
    row = db.q("SELECT last FROM fl_cursors WHERE tenant=? AND source=?", (tenant_key(), src), one=True)
    if not row:   # first sight: start from now, never replay history
        db.x("INSERT OR IGNORE INTO fl_cursors(tenant, source, last) VALUES(?,?,?)", (tenant_key(), src, mx)); return mx, mx
    return row["last"], mx

def _advance_cursor(src, last, new):
    db.xn("UPDATE fl_cursors SET last=? WHERE tenant=? AND source=? AND last=?", (new, tenant_key(), src, last))

def poll_sources(now=None):
    """Turn new inbound messages, lifecycle events and opt-in / comment captures into events (each deduplicated by its row id)."""
    _init(); now = _now(now); n = 0
    last, mx = _cursor("channel_messages", "channel_messages")
    if last is not None and mx > last:
        for m in db.q("SELECT id, channel, chat_id, external_user, text FROM channel_messages WHERE direction='in' AND id>? AND id<=? ORDER BY id", (last, mx)):
            on_inbound(m["channel"], m["chat_id"] or m["external_user"], re.sub(r"^/ask\s+", "", m["text"] or ""), f"row{m['id']}", now=now); n += 1   # the channel adapters log a plain message as "/ask ..."; a STOP must read as a STOP
        _advance_cursor("channel_messages", last, mx)
    last, mx = _cursor("lc_events", "lc_events")
    if last is not None and mx > last:
        for x in db.q("SELECT id, recipient, channel, type, detail FROM lc_events WHERE id>? AND id<=? ORDER BY id", (last, mx)):
            if x["type"] in ACCOUNT_EVENTS:
                c = {"email": x["recipient"]} if "@" in x["recipient"] else {"phone": x["recipient"]}
                accept_event({"source": "lifecycle", "ns": "lc", "event_id": f"row{x['id']}", "kind": "account_event", "type": x["type"], "contact": c,
                              "data": {"detail": x["detail"], "channel": x["channel"]}}, now); n += 1
        _advance_cursor("lc_events", last, mx)
    last, mx = _cursor("lm_captures", "lm_captures")
    if last is not None and mx > last:
        for x in db.q("SELECT * FROM lm_captures WHERE id>? AND id<=? AND status='captured' ORDER BY id", (last, mx)):
            cons = _j(x["consent"], {})
            if x["source"] == "opt_in_form":
                c = {"email": x["recipient"], "consent": {x["channel"]: {"given": True, "text": cons.get("text")}}} if "@" in x["recipient"] else {"phone": x["recipient"]}
                accept_event({"source": "lead_magnet", "ns": "lm", "event_id": f"row{x['id']}", "kind": "form_submission", "type": "form_submission", "contact": c,
                              "data": {"form": x["magnet"]}}, now)
            else:   # a comment requests that resource on the platform; it is not consent to anything else
                accept_event({"source": "lead_magnet", "ns": "lm", "event_id": f"row{x['id']}", "kind": "comment", "type": "comment", "verified_keyword": x["keyword"],
                              "contact": {"channel": "dm", "handle": x["recipient"]}, "data": {"magnet": x["magnet"]}}, now)
            n += 1
        _advance_cursor("lm_captures", last, mx)
    return n

def run_schedules(now=None):
    _init(); now = _now(now); n = 0
    for f in db.q("SELECT * FROM fl_flows WHERE tenant=? AND state='active' AND active_version IS NOT NULL", (tenant_key(),)):
        _tid, tr = _trigger_of(_defn(f["id"], f["active_version"]))
        if tr.get("type") != "schedule" or not f["activated_at"]: continue
        slot = int((now - f["activated_at"]) // (int(tr["every_minutes"]) * 60))
        if slot >= int(tr["max_runs"]): continue
        rid, dup = _claim_keys([f"sched:{f['id']}:v{f['active_version']}:{slot}"], {"source": "schedule", "event_id": f"{f['id']}:{slot}", "kind": "schedule",
                                                                                     "type": "schedule", "received": now})
        if dup: continue
        for c in tr.get("audience") or []:
            try: enroll(f, c, f"sched:{slot}:{'|'.join(_idents(c))}", {"trigger": "schedule", "slot": slot}, None, now); n += 1
            except FlowError: pass
        db.x("UPDATE fl_flows SET schedule_runs=? WHERE id=?", (slot + 1, f["id"]))
    return n

def tick(now=None, worker=None):
    """One workspace: settle approvals, poll internal sources, run schedules, advance due enrolments."""
    _init(); now = _now(now)
    reconcile(now)
    return {"polled": poll_sources(now), "scheduled": run_schedules(now), "ran": run_due(now, worker)}

def tick_all(now=None):
    from . import agent_schedules, tenancy
    res = {}
    for kind, c in agent_schedules._contexts():
        try:
            with (db.use(c) if kind == "db" else tenancy.use(c)): res[str(c if kind == "db" else c["id"])] = tick(now)
        except Exception as ex: res[str(c if kind == "db" else c.get("id"))] = {"error": type(ex).__name__}
    return res

# ------------------------------------------------------------------ reads for routes
def _pub_enr(e):
    return {"id": e["id"], "flow_id": e["flow_id"], "version": e["version"], "contact_key": e["contact_key"], "state": e["state"], "node": e["node"],
            "next_due": e["next_due"], "reason": e["reason"], "steps": e["steps"], "created": e["created"], "updated": e["updated"],
            "source": _j(e["source"], {})}

def enrollments(user, fid):
    _flow_row(user, fid)
    return [_pub_enr(e) for e in db.q("SELECT * FROM fl_enrollments WHERE flow_id=? AND tenant=? ORDER BY created DESC LIMIT 500", (fid, tenant_key()))]

def _enr_row(user, eid):
    _init()
    e = db.q("SELECT * FROM fl_enrollments WHERE id=? AND tenant=?", (str(eid), tenant_key()), one=True)
    if not e: raise NotFound("Not found")
    _flow_row(user, e["flow_id"]); return e

def enrollment(user, eid):
    e = _enr_row(user, eid)
    return {**_pub_enr(e), "history": [{"node": h["node"], "kind": h["kind"], "outcome": h["outcome"], "detail": _j(h["detail"], {}), "at": h["at"]}
                                       for h in db.q("SELECT * FROM fl_history WHERE enrollment_id=? ORDER BY id", (e["id"],))],
            "actions": [{"id": a["id"], "node": a["node"], "kind": a["kind"], "state": a["state"], "queue_ids": _j(a["queue_ids"], [])}
                        for a in db.q("SELECT * FROM fl_actions WHERE enrollment_id=? ORDER BY created", (e["id"],))]}

def control_enrollment(user, eid, action):
    e = _enr_row(user, eid); now = time.time()
    if action == "pause":
        if db.xn(f"UPDATE fl_enrollments SET state='paused', reason=?, updated=? WHERE id=? AND state IN ({','.join('?' * len(DUE_STATES + ('held',)))})",
                 (f"paused by {_who(user)}|{e['state']}", now, e["id"], *DUE_STATES, "held")) != 1: raise TransitionError(f"An enrolment that is {e['state']} cannot be paused.")
    elif action == "resume":
        prev = (e["reason"] or "").split("|")[-1] if e["state"] == "paused" else None
        back = prev if prev in DUE_STATES else "active"
        if db.xn("UPDATE fl_enrollments SET state=?, reason=NULL, next_due=?, updated=? WHERE id=? AND state IN ('paused','held')", (back, now, now, e["id"])) != 1:
            raise TransitionError(f"An enrolment that is {e['state']} cannot be resumed.")
    elif action == "cancel":
        if db.xn(f"UPDATE fl_enrollments SET state='cancelled', open=NULL, reason=?, updated=? WHERE id=? AND state IN ({','.join('?' * len(OPEN_STATES))})",
                 (f"cancelled by {_who(user)}", now, e["id"], *OPEN_STATES)) != 1: raise TransitionError(f"An enrolment that is {e['state']} cannot be cancelled.")
    else: raise FlowError("action must be pause, resume or cancel")
    _hist(e, e["node"], "control", action, {"by": _who(user)}, now)
    return enrollment(user, eid)

def events(user, limit=200):
    if not _is_owner(user): raise PermissionError("Only the workspace owner can see raw events.")
    _init()
    return [{"id": r["id"], "source": r["source"], "hook_id": r["hook_id"], "event_id": r["event_id"], "kind": r["kind"], "type": r["type"], "status": r["status"],
             "reason": r["reason"], "enrolled": _j(r["enrolled"], None), "received": r["received"]}
            for r in db.q("SELECT * FROM fl_events WHERE tenant=? ORDER BY id DESC LIMIT ?", (tenant_key(), int(limit)))]
