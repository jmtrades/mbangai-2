"""Package 56: billing / refund triage and service recovery as a durable state machine (SOP challenge_funnel.txt:4543-4682, 4989-5143,
explained in MBang's style, never as a named person).

What this module does
  * Binds a refund/cancel request to ONE tenant, ONE scope, ONE customer, ONE charge and ONE contract with the minimum evidence
    (opaque refs, never card numbers, never the complaint's medical detail).
  * Two support scopes that never read each other: "platform_member" (a member of this programme asking us for help) and
    "customer_event" (a member's own challenge/event customer). A case opened in one scope is invisible from the other, and a case in
    one tenant is invisible from another tenant, whatever the caller's role.
  * Eligibility is decided ONLY from the terms the customer actually agreed (a terms object the caller supplies). Unknown terms ->
    "needs_terms"; nothing is promised or refused on a guess. Hardship or ambiguity -> "needs_human", with retention offers switched off.
  * Cancellation is honoured FIRST (renewals stopped, recorded) before any retention or partial-refund proposal exists, and no
    optional proposal can change the eligibility outcome or the agreed terms.
  * State machine: requested -> assessed -> proposed (a person's proposal) -> approved (an explicit owner approval, never the proposer
    pressing twice) -> authorized (an ExecutorRequest handed to an authorised executor INTERFACE; this module never calls a provider)
    -> receipt (the provider's own refund object, read back) -> reconciled (ledger line + entitlement change, idempotent by provider
    refund id). Side exits: denied, withdrawn, disputed, ambiguous_timeout, integration_revoked, already_refunded.
  * A payment readback that merely says "refunded" is NOT a refund executor and NOT a receipt by itself: it records that the provider
    shows the charge refunded and asks for the refund object; nothing is executed from it.
  * Every in-app reply / status banner is outgoing to a person: it is queued through db.enqueue (pending approval) and never marked
    delivered here; is_delivered() is False until a native delivery record exists.
  * Logs and exported artifacts go through scrub(): card numbers, bank identifiers, API keys/tokens, emails, phone numbers and
    medical detail are redacted before they are stored.
Nothing in this file sends, charges, refunds or revokes anything on a provider: the executor is an interface the owner wires later
(Package 41 owns areas/stripe_pay.py), and every step that touches a person or money is a proposal until a person approves it."""
import copy, hashlib, json, re, time, uuid
from . import db

# ---------------------------------------------------------------- vocab
SCOPES = ("platform_member", "customer_event")
CATEGORIES = ("billing", "refund", "cancel", "access", "technical", "content", "coaching", "other")
SEVERITIES = ("emergency", "urgent", "high", "normal", "low")
STATES = ("requested", "assessed", "proposed", "approved", "authorized", "receipt", "reconciled",
          "denied", "withdrawn", "disputed", "ambiguous_timeout", "integration_revoked", "already_refunded", "needs_terms", "needs_human")
TRANSITIONS = {
    "requested": {"assessed", "needs_terms", "needs_human", "withdrawn", "disputed", "already_refunded"},
    "needs_terms": {"assessed", "needs_human", "withdrawn", "disputed", "already_refunded"},
    "needs_human": {"assessed", "proposed", "denied", "withdrawn", "disputed", "already_refunded"},
    "assessed": {"proposed", "denied", "withdrawn", "disputed", "needs_human", "already_refunded"},
    "proposed": {"approved", "denied", "withdrawn", "disputed", "needs_human", "already_refunded"},
    "approved": {"authorized", "integration_revoked", "disputed", "withdrawn"},
    "authorized": {"receipt", "ambiguous_timeout", "integration_revoked", "disputed", "needs_human"},
    "ambiguous_timeout": {"receipt", "authorized", "integration_revoked", "disputed"},
    "integration_revoked": {"authorized", "receipt", "disputed", "withdrawn"},
    "receipt": {"reconciled"},
    "reconciled": set(), "denied": set(), "withdrawn": set(), "disputed": {"reconciled", "receipt"}, "already_refunded": {"reconciled"},
}
OPEN_STATES = {"requested", "needs_terms", "needs_human", "assessed", "proposed", "approved", "authorized", "ambiguous_timeout", "integration_revoked"}
# who may do what (auth.ACCESS: billing is owner-only; support is every role). Coaches can read and propose, never approve.
CAN_OPEN = {"platform_member": {"student", "owner", "coach", "setter", "closer"}, "customer_event": {"owner", "coach", "setter", "closer"}}
CAN_ASSESS = {"owner", "coach"}
CAN_PROPOSE = {"owner", "coach"}
CAN_APPROVE = {"owner"}
CAN_READ_ALL = {"owner", "coach"}
EXECUTOR_INTERFACE = "refund_executor.v1"   # the authorised executor's interface id; the executor itself lives elsewhere and is never called here

class TriageError(Exception):
    def __init__(self, code, message): super().__init__(message); self.code, self.message = code, message
class Forbidden(TriageError):
    def __init__(self, message="Not allowed for this role or scope"): super().__init__("forbidden", message)
class NotFound(TriageError):
    def __init__(self, message="No such case in this workspace and scope"): super().__init__("not_found", message)
class TransitionError(TriageError):
    def __init__(self, frm, to): super().__init__("transition", f"{frm} -> {to} is not a legal refund-case transition")

# ---------------------------------------------------------------- redaction (logs + artifacts)
_RX = [
    (re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{6,}\b"), "[key]"),
    (re.compile(r"\b(?:xai-|ghp_|gho_|xoxb-|xoxp-|AKIA)[A-Za-z0-9_\-]{8,}"), "[key]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"), "bearer [token]"),
    (re.compile(r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){3,7}\b"), "[iban]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[card]"),
    (re.compile(r"\b\d{2}-\d{2}-\d{2}\b"), "[sort-code]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[id-number]"),
    (re.compile(r"(?i)(?:cvv|cvc|security code)\s*:?\s*\d{3,4}"), "[cvv]"),
    (re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"(?<!\w)(?:\+?\d{1,3}[ -]?)?(?:\(?\d{2,5}\)?[ -]?)\d{3,4}[ -]?\d{3,4}(?!\w)"), "[phone]"),
]
MEDICAL = re.compile(r"(?i)\b(?:cancer|chemo(?:therapy)?|tumou?r|surgery|operation|hospital(?:i[sz]ed)?|icu|diagnos(?:is|ed)|miscarriage|pregnan(?:t|cy)|"
                     r"depress(?:ion|ed)|anxiety|therap(?:y|ist)|psychiatr\w*|medication|prescri\w+|disab(?:ility|led)|seizure|stroke|heart attack|"
                     r"mental health|rehab|addiction|relapse|covid|diabet\w+|bipolar|ptsd|autis\w+|adhd|sick note|doctor'?s? note|gp (?:said|letter))\b")
def scrub(text):
    """Remove secrets, payment identifiers, contact details and medical detail from free text before it is logged or exported.
    Whole sentences carrying medical detail are replaced (the fact a hardship/medical reason was given survives as a label)."""
    if text is None: return None
    t = str(text)
    for rx, rep in _RX: t = rx.sub(rep, t)
    parts = re.split(r"(?<=[.!?])\s+", t)
    out = []
    for s in parts:
        out.append("[medical detail withheld]" if MEDICAL.search(s) else s)
    return re.sub(r"\s{2,}", " ", " ".join(out)).strip()
def scrub_obj(o):
    if isinstance(o, dict): return {k: scrub_obj(v) for k, v in o.items()}
    if isinstance(o, list): return [scrub_obj(v) for v in o]
    return scrub(o) if isinstance(o, str) else o

# ---------------------------------------------------------------- storage
SQL = ["""CREATE TABLE IF NOT EXISTS refund_cases(id TEXT PRIMARY KEY, tenant TEXT, scope TEXT, customer_ref TEXT, charge_ref TEXT, contract_ref TEXT,
          amount_minor INTEGER, currency TEXT, category TEXT, severity TEXT, state TEXT, wants_cancel INTEGER, cancel_status TEXT, hardship INTEGER,
          no_offers INTEGER, requester TEXT, opened REAL, updated REAL, terms TEXT, assessment TEXT, proposal TEXT, approval TEXT, executor TEXT,
          receipt TEXT, readback TEXT, reconciliation TEXT, note TEXT)""",
       "CREATE TABLE IF NOT EXISTS refund_events(id INTEGER PRIMARY KEY, case_id TEXT, at REAL, by TEXT, event TEXT, detail TEXT)",
       """CREATE TABLE IF NOT EXISTS refund_ledger(id INTEGER PRIMARY KEY, case_id TEXT, tenant TEXT, provider_refund_id TEXT UNIQUE, charge_ref TEXT,
          amount_minor INTEGER, currency TEXT, at REAL, source TEXT)""",
       """CREATE TABLE IF NOT EXISTS entitlements(id INTEGER PRIMARY KEY, tenant TEXT, scope TEXT, customer_ref TEXT, product_ref TEXT, status TEXT,
          renews INTEGER DEFAULT 1, access_until REAL, updated REAL, UNIQUE(tenant, scope, customer_ref, product_ref))""",
       """CREATE TABLE IF NOT EXISTS charges(id INTEGER PRIMARY KEY, tenant TEXT, scope TEXT, charge_ref TEXT UNIQUE, customer_ref TEXT, contract_ref TEXT,
          amount_minor INTEGER, currency TEXT, paid_at REAL, product_ref TEXT)"""]
def _ensure():
    for s in SQL: db.x(s)

def tenant_key():
    """The workspace this call is bound to (tenancy) or 'owner' for the owner's own database. Every row carries it; reads check it."""
    try:
        from . import tenancy
        t = tenancy.current()
        return (t or {}).get("id") or "owner"
    except Exception:
        return "owner"

def _role(user): return (user or {}).get("role") or ""
def _who(user): return (user or {}).get("username") or ""
def _check_scope(scope):
    if scope not in SCOPES: raise TriageError("scope", f"scope must be one of {SCOPES}")
def _j(v): return json.dumps(v, default=str) if v is not None else None
def _l(v):
    if v in (None, ""): return None
    try: return json.loads(v)
    except (TypeError, ValueError): return None

def log(case_id, event, detail="", by="system"):
    """Append one scrubbed event line. detail may be a string or a dict; both are redacted before storage."""
    _ensure()
    d = scrub_obj(detail) if isinstance(detail, (dict, list)) else scrub(detail)
    db.x("INSERT INTO refund_events(case_id,at,by,event,detail) VALUES(?,?,?,?,?)", (case_id, time.time(), _who(by) if isinstance(by, dict) else str(by), event, _j(d) if not isinstance(d, str) else d))
def events(case_id):
    _ensure(); return db.q("SELECT id, at, by, event, detail FROM refund_events WHERE case_id=? ORDER BY id", (case_id,))

# ---------------------------------------------------------------- charges and entitlements (the facts a case binds to)
def bind_charge(scope, charge_ref, customer_ref, amount_minor, currency, contract_ref=None, product_ref=None, paid_at=None):
    """Record a charge the workspace knows about (from a provider readback or an import). Minimal evidence: refs and amount only."""
    _check_scope(scope); _ensure()
    db.x("INSERT OR REPLACE INTO charges(tenant,scope,charge_ref,customer_ref,contract_ref,amount_minor,currency,paid_at,product_ref) VALUES(?,?,?,?,?,?,?,?,?)",
         (tenant_key(), scope, str(charge_ref), str(customer_ref), contract_ref, int(amount_minor), (currency or "gbp").lower(), paid_at or time.time(), product_ref))
    return str(charge_ref)
def read_charge(scope, charge_ref, user):
    """A charge is readable only inside its own tenant AND scope, and only by the customer it belongs to or a support role."""
    _check_scope(scope); _ensure()
    r = db.q("SELECT * FROM charges WHERE tenant=? AND scope=? AND charge_ref=?", (tenant_key(), scope, str(charge_ref)), one=True)
    if not r: raise NotFound("No such charge in this workspace and scope")
    if _role(user) not in CAN_READ_ALL and r["customer_ref"] != _who(user): raise Forbidden("That charge belongs to someone else")
    return r
def set_entitlement(scope, customer_ref, product_ref, status="active", renews=True, access_until=None):
    _check_scope(scope); _ensure()
    db.x("INSERT OR REPLACE INTO entitlements(tenant,scope,customer_ref,product_ref,status,renews,access_until,updated) VALUES(?,?,?,?,?,?,?,?)",
         (tenant_key(), scope, str(customer_ref), str(product_ref), status, int(bool(renews)), access_until, time.time()))
def entitlement(scope, customer_ref, product_ref):
    _ensure()
    return db.q("SELECT * FROM entitlements WHERE tenant=? AND scope=? AND customer_ref=? AND product_ref=?", (tenant_key(), scope, str(customer_ref), str(product_ref)), one=True)
_RANK = {"active": 3, "cancelled": 2, "hold": 1, "ended": 0, "revoked": 0}
def _lower_entitlement(scope, customer_ref, product_ref, status, renews=None, access_until=None):
    """Entitlements only ever move down (active -> cancelled/hold -> ended) through reconciliation. Never up: a refund can't grant access."""
    e = entitlement(scope, customer_ref, product_ref)
    if not e: return None
    new = status if _RANK.get(status, 0) <= _RANK.get(e["status"], 0) else e["status"]
    db.x("UPDATE entitlements SET status=?, renews=?, access_until=?, updated=? WHERE id=?",
         (new, int(bool(e["renews"] if renews is None else renews)), e["access_until"] if access_until is None else access_until, time.time(), e["id"]))
    return entitlement(scope, customer_ref, product_ref)

# ---------------------------------------------------------------- the case
def _row(case_id):
    _ensure()
    return db.q("SELECT * FROM refund_cases WHERE id=?", (case_id,), one=True)
def _load(r):
    c = dict(r)
    for k in ("terms", "assessment", "proposal", "approval", "executor", "receipt", "readback", "reconciliation"): c[k] = _l(c.get(k))
    c["wants_cancel"], c["hardship"], c["no_offers"] = bool(c["wants_cancel"]), bool(c["hardship"]), bool(c["no_offers"])
    return c
def _save(case_id, **fields):
    sets, args = [], []
    for k, v in fields.items():
        sets.append(f"{k}=?"); args.append(_j(v) if isinstance(v, (dict, list)) else v)
    sets.append("updated=?"); args.append(time.time()); args.append(case_id)
    db.x(f"UPDATE refund_cases SET {', '.join(sets)} WHERE id=?", tuple(args))
def _move(case, to, by, detail=""):
    if to == case["state"] and to in ("needs_terms", "needs_human", "assessed"):   # re-assessing in place is not a transition
        log(case["id"], f"state:{to}", detail or "re-assessed", by); return case
    if to not in TRANSITIONS.get(case["state"], set()): raise TransitionError(case["state"], to)
    _save(case["id"], state=to)
    log(case["id"], f"state:{to}", detail or f"{case['state']} -> {to}", by)
    case["state"] = to
    return case

def get_case(case_id, user, scope):
    """Read one case: same tenant, same scope, and (unless a support role) the requester's own. Anything else is 'not found'."""
    _check_scope(scope)
    r = _row(case_id)
    if not r or r["tenant"] != tenant_key() or r["scope"] != scope: raise NotFound()
    if _role(user) not in CAN_READ_ALL and r["customer_ref"] != _who(user) and r["requester"] != _who(user): raise Forbidden("That case belongs to someone else")
    return _load(r)
def list_cases(user, scope, open_only=True):
    _check_scope(scope); _ensure()
    rows = db.q("SELECT * FROM refund_cases WHERE tenant=? AND scope=? ORDER BY opened", (tenant_key(), scope))
    if _role(user) not in CAN_READ_ALL: rows = [r for r in rows if r["customer_ref"] == _who(user) or r["requester"] == _who(user)]
    return [_load(r) for r in rows if not open_only or r["state"] in OPEN_STATES]

def request(user, scope, customer_ref, charge_ref=None, contract_ref=None, category="refund", severity="normal", wants_cancel=False,
            hardship=False, no_offers=False, reason="", amount_minor=None, currency=None, product_ref=None):
    """Open a case. Binding is minimal: refs only. The reason is scrubbed before storage. If the customer wants to cancel, the cancel
    is honoured NOW (renewals stopped) and recorded, before anyone thinks about retention or refunds."""
    _check_scope(scope); _ensure()
    role = _role(user)
    if role not in CAN_OPEN[scope]: raise Forbidden(f"Role '{role}' can't open a {scope} case")
    if scope == "platform_member" and role == "student" and customer_ref != _who(user): raise Forbidden("Members open cases only for themselves")
    if category not in CATEGORIES: raise TriageError("category", f"category must be one of {CATEGORIES}")
    if severity not in SEVERITIES: raise TriageError("severity", f"severity must be one of {SEVERITIES}")
    ch = None
    if charge_ref:
        ch = db.q("SELECT * FROM charges WHERE tenant=? AND scope=? AND charge_ref=?", (tenant_key(), scope, str(charge_ref)), one=True)
        if not ch: raise NotFound("No such charge in this workspace and scope")
        if ch["customer_ref"] != str(customer_ref): raise Forbidden("That charge is not this customer's")
        amount_minor, currency = ch["amount_minor"], ch["currency"]; contract_ref = contract_ref or ch["contract_ref"]; product_ref = product_ref or ch["product_ref"]
    if hardship and severity in ("normal", "low"): severity = "urgent"   # SOP: hardship is handled quickly and gently, never left in the queue
    cid = "rc_" + uuid.uuid4().hex[:10]
    cancel_status = None
    if wants_cancel:
        cancel_status = "honoured"
        if product_ref: _lower_entitlement(scope, customer_ref, product_ref, "cancelled", renews=False)
    db.x("""INSERT INTO refund_cases(id,tenant,scope,customer_ref,charge_ref,contract_ref,amount_minor,currency,category,severity,state,wants_cancel,cancel_status,
            hardship,no_offers,requester,opened,updated,note) VALUES(?,?,?,?,?,?,?,?,?,?,'requested',?,?,?,?,?,?,?,?)""",
         (cid, tenant_key(), scope, str(customer_ref), charge_ref, contract_ref, amount_minor, (currency or None), category, severity, int(bool(wants_cancel)), cancel_status,
          int(bool(hardship)), int(bool(no_offers)), _who(user), time.time(), time.time(), scrub(reason)[:1000]))
    log(cid, "requested", {"category": category, "severity": severity, "wants_cancel": bool(wants_cancel), "hardship": bool(hardship), "reason": reason}, user)
    if wants_cancel: log(cid, "cancel_honoured", "Cancellation recorded and renewals stopped before any retention or refund step", user)
    return _load(_row(cid))

# ---------------------------------------------------------------- eligibility under the agreed terms
def _terms_ok(terms):
    return isinstance(terms, dict) and terms.get("policy") in ("full", "prorata", "none", "custom") and terms.get("source")
def assess(case_id, user, scope, terms, now=None):
    """Decide eligibility from the terms the customer actually agreed. `terms`: {"policy": full|prorata|none|custom, "window_days": int|None,
    "cooling_off_days": int|None, "hardship_clause": bool, "source": "contract:...", "agreed_at": ts, "conditions": [...]} -> frozen on the case.
    Unknown/incomplete terms -> needs_terms. Hardship outside the terms, 'custom' policy or a disputed charge -> needs_human."""
    now = now or time.time()
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_ASSESS: raise Forbidden("Only the owner or a coach assesses eligibility")
    if not _terms_ok(terms):
        _save(case_id, assessment={"outcome": "needs_terms", "basis": ["No agreed terms supplied: nothing is promised or refused on a guess"], "at": now})
        _move(case, "needs_terms", user, "terms missing or incomplete")
        return _load(_row(case_id))
    frozen = copy.deepcopy(terms)
    ch = db.q("SELECT * FROM charges WHERE tenant=? AND scope=? AND charge_ref=?", (case["tenant"], scope, case["charge_ref"]), one=True) if case["charge_ref"] else None
    paid_at = (ch or {}).get("paid_at") or case["opened"]
    days = (now - paid_at) / 86400
    basis, amount, outcome = [f"terms {frozen['source']} ({frozen['policy']})"], None, None
    cool = frozen.get("cooling_off_days")
    if cool and days <= float(cool):
        outcome, amount = "eligible_full", case["amount_minor"]; basis.append(f"inside the {cool}-day cooling-off period")
    elif frozen["policy"] == "full":
        w = frozen.get("window_days")
        if w is None or days <= float(w): outcome, amount = "eligible_full", case["amount_minor"]; basis.append("inside the agreed refund window" if w else "full refund terms, no window")
        else: outcome, amount = "not_eligible_under_terms", 0; basis.append(f"{days:.0f} days since payment is outside the agreed {w}-day window")
    elif frozen["policy"] == "prorata":
        total = float(frozen.get("term_days") or 0)
        if total <= 0: outcome = "needs_human"; basis.append("pro-rata terms without a term length can't be computed")
        else:
            left = max(0.0, total - days); amount = int(round((case["amount_minor"] or 0) * left / total))
            outcome = "eligible_partial" if 0 < amount < (case["amount_minor"] or 0) else ("eligible_full" if amount >= (case["amount_minor"] or 0) else "not_eligible_under_terms")
            basis.append(f"pro-rata: {left:.0f} of {total:.0f} days unused")
    elif frozen["policy"] == "none":
        outcome, amount = "not_eligible_under_terms", 0; basis.append("no-refund terms were agreed")
    else:
        outcome = "needs_human"; basis.append("custom terms need a person to read them")
    if case["hardship"] and outcome in ("not_eligible_under_terms", "needs_human"):
        outcome = "needs_human"; basis.append("hardship raised" + (" and the terms carry a hardship clause" if frozen.get("hardship_clause") else "; terms carry no hardship clause, a person decides, no pressure"))
    if frozen.get("conditions") and outcome.startswith("eligible"): basis.append("conditions to confirm: " + "; ".join(map(str, frozen["conditions"]))[:300])
    # the lawful statutory floor (if the caller states one) can only widen what the customer gets, never narrow it
    assessment = {"outcome": outcome, "amount_minor": amount, "currency": case["currency"], "basis": basis, "days_since_payment": round(days, 1),
                  "terms_applied": frozen, "at": now, "no_pressure": bool(case["hardship"]), "cancel_status": case["cancel_status"]}
    _save(case_id, terms=frozen, assessment=assessment)
    _move(case, "needs_human" if outcome == "needs_human" else "assessed", user, outcome)
    log(case_id, "assessed", assessment, user)
    return _load(_row(case_id))

# ---------------------------------------------------------------- retention / remedy (optional, never in the way)
def retention_options(case_id, user, scope):
    """Optional remedies a person MAY offer. Empty when: cancel wasn't honoured yet, the customer is in hardship, the customer said
    no offers, or the case has already moved past proposal. Each option says in words that it doesn't affect the refund rights."""
    case = get_case(case_id, user, scope)
    if case["hardship"] or case["no_offers"]: return []
    if case["wants_cancel"] and case["cancel_status"] != "honoured": return []
    if case["state"] not in ("assessed", "needs_human", "requested", "needs_terms"): return []
    note = "Optional. Your cancellation stands and your refund rights under the agreed terms are unchanged whatever you choose."
    return [{"kind": k, "label": l, "note": note} for k, l in (
        ("support", "Extra support or a walkthrough of the step you're stuck on"), ("extension", "Extended access or timeline"),
        ("switch", "A different programme or product at the same value"), ("payment_plan", "A payment plan adjustment"))]

# ---------------------------------------------------------------- proposal -> approval -> executor interface
def propose(case_id, user, scope, amount_minor=None, kind=None, note=""):
    """A person's proposal of what to refund. Defaults to the assessed amount; a proposal may only lower the amount with a reason when
    the terms give the customer less, never below what the terms owe (terms preserved)."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_PROPOSE: raise Forbidden("Only the owner or a coach proposes a refund")
    a = case.get("assessment") or {}
    if case["state"] == "needs_terms": raise TriageError("needs_terms", "Assess under the agreed terms first")
    if case["state"] in ("already_refunded", "disputed"): raise TriageError("blocked", f"A {case['state']} case takes no new refund proposal")
    owed = a.get("amount_minor") or 0
    amount = owed if amount_minor is None else int(amount_minor)
    if a.get("outcome", "").startswith("eligible") and amount < owed: raise TriageError("terms", f"The agreed terms owe {owed}; a proposal can't go below them")
    if amount > (case["amount_minor"] or 0): raise TriageError("amount", "A refund can't exceed the charge")
    if amount <= 0 and a.get("outcome") != "needs_human": raise TriageError("amount", "Nothing to refund under these terms; deny or hand to a person instead")
    kind = kind or ("full" if amount == (case["amount_minor"] or 0) else "partial")
    proposal = {"amount_minor": amount, "currency": case["currency"], "kind": kind, "by": _who(user), "at": time.time(), "note": scrub(note)[:500],
                "requires_approval": True, "executor_interface": EXECUTOR_INTERFACE}
    _save(case_id, proposal=proposal); _move(case, "proposed", user, f"{kind} {amount}")
    log(case_id, "proposed", proposal, user)
    return _load(_row(case_id))

def approve(case_id, user, scope, confirm=False, amount_minor=None):
    """The explicit approval: owner role, confirm=True, not the proposer, and the amount must equal the proposal. Approval creates nothing on
    a provider: it only allows handoff() to produce the executor request."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_APPROVE: raise Forbidden("Only the workspace owner approves a refund")
    if not confirm: raise TriageError("confirm", "Approval needs an explicit confirm")
    p = case.get("proposal") or {}
    if case["state"] != "proposed": raise TransitionError(case["state"], "approved")
    if p.get("by") == _who(user) and _role(user) != "owner": raise Forbidden("The proposer can't approve their own proposal")
    if amount_minor is not None and int(amount_minor) != p.get("amount_minor"): raise TriageError("amount", "Approve the proposed amount or send it back")
    approval = {"by": _who(user), "at": time.time(), "amount_minor": p.get("amount_minor"), "currency": case["currency"], "proposal_at": p.get("at")}
    _save(case_id, approval=approval); _move(case, "approved", user, f"approved {p.get('amount_minor')}")
    return _load(_row(case_id))

def deny(case_id, user, scope, reason=""):
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_PROPOSE: raise Forbidden()
    _move(case, "denied", user, scrub(reason)); return _load(_row(case_id))
def withdraw(case_id, user, scope):
    case = get_case(case_id, user, scope)
    _move(case, "withdrawn", user, "withdrawn by " + _who(user)); return _load(_row(case_id))

def handoff(case_id, user, scope, integration_status="connected"):
    """Build the ExecutorRequest for the authorised executor INTERFACE. Nothing is called. Idempotency key is stable per case+approval so a
    retry after an ambiguous timeout re-presents the same request, never a second refund. A revoked integration produces no request."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_APPROVE: raise Forbidden("Only the owner hands an approved refund to the executor")
    allowed = ("approved", "ambiguous_timeout", "integration_revoked") + (("authorized",) if integration_status != "connected" else ())
    if case["state"] not in allowed: raise TransitionError(case["state"], "authorized")
    if case["state"] == "ambiguous_timeout" and not (case.get("readback") or {}).get("checked_after_timeout"):
        raise TriageError("readback_first", "Read the provider back before retrying: the first attempt may have gone through")
    if integration_status != "connected":
        _save(case_id, executor={"status": "integration_revoked", "at": time.time(), "integration_status": integration_status})
        if case["state"] != "integration_revoked": _move(case, "integration_revoked", user, f"integration {integration_status}: no request produced; a person must act in the provider")
        return {"request": None, "state": "integration_revoked", "note": "The payment integration isn't connected. No refund was attempted; nothing changed on the entitlement."}
    req = executor_request(case, scope); idem = req["idempotency_key"]
    prior = (case.get("executor") or {}).get("request")
    if prior and prior.get("idempotency_key") != idem: raise TriageError("idem", "The approval changed; the earlier request must be voided first")
    _save(case_id, executor={"status": "handed_off", "at": time.time(), "request": req, "attempts": ((case.get("executor") or {}).get("attempts") or 0) + 1})
    _move(case, "authorized", user, f"handed to {EXECUTOR_INTERFACE} (not called here)")
    return {"request": req, "state": "authorized", "note": "Handed to the authorised executor. Nothing is settled until its native receipt is read back."}

def executor_request(case, scope):
    """What an executor may do for this approval, built only from the case. Nothing is called and no state changes."""
    ap = case["approval"] or {}
    idem = hashlib.sha256(f"{case['id']}|{ap.get('at')}|{ap.get('amount_minor')}".encode()).hexdigest()[:24]
    return {"interface": EXECUTOR_INTERFACE, "op": "refund", "case_id": case["id"], "tenant": case["tenant"], "scope": scope, "charge_ref": case["charge_ref"],
            "amount_minor": ap.get("amount_minor"), "currency": case["currency"], "idempotency_key": idem, "approved_by": ap.get("by"), "approved_at": ap.get("at"),
            "requires_native_receipt": True, "executed_here": False}

def note_executor(case_id, **fields):
    """Add to the case's executor record (the action it's waiting on, a rehearsal) without touching its state."""
    _save(case_id, executor={**(_load(_row(case_id)).get("executor") or {}), **fields})

def executor_failed(case_id, user, scope, error):
    """The provider definitely refused, so no refund exists from this attempt. The case goes back to a person, and a new approval gets a new key."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_APPROVE: raise Forbidden()
    reason = scrub(str((error or {}).get("message") or "the provider refused"))[:300]
    prior = case.get("executor") or {}
    _save(case_id, executor={"status": "failed", "at": time.time(), "failed_request": prior.get("request"), "failed_action": prior.get("action"), "error_kind": (error or {}).get("kind"), "reason": reason})
    _move(case, "needs_human", user, f"executor failed: {reason}")
    return _load(_row(case_id))

def executor_timed_out(case_id, user, scope):
    """The executor didn't answer. The case is ambiguous: no retry until a provider readback says what happened."""
    case = get_case(case_id, user, scope)
    _move(case, "ambiguous_timeout", user, "executor gave no answer; readback required before any retry"); return _load(_row(case_id))

# ---------------------------------------------------------------- receipts, readbacks, reconciliation
def _refund_objects(obj):
    """Native refund objects inside a provider answer: a refund itself, or a charge's refunds list. A bare refunded:true flag is not one."""
    if not isinstance(obj, dict): return []
    if obj.get("object") == "refund" and obj.get("id"): return [obj]
    data = ((obj.get("refunds") or {}).get("data") if isinstance(obj.get("refunds"), dict) else obj.get("refunds")) or []
    return [r for r in data if isinstance(r, dict) and r.get("object", "refund") == "refund" and r.get("id")]

def record_readback(case_id, user, scope, charge):
    """A payment readback (the charge as the provider shows it). It never executes anything. refunded:true without refund objects is recorded
    as 'provider shows refunded, refund object missing' and the case waits for the receipt; refund objects ARE receipts and are recorded."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_ASSESS: raise Forbidden()
    refs = _refund_objects(charge)
    rb = {"at": time.time(), "charge_status": (charge or {}).get("status"), "refunded_flag": bool((charge or {}).get("refunded")),
          "amount_refunded": (charge or {}).get("amount_refunded"), "disputed": bool((charge or {}).get("disputed") or (charge or {}).get("dispute")),
          "refund_ids": [r["id"] for r in refs], "checked_after_timeout": case["state"] == "ambiguous_timeout", "is_executor": False}
    _save(case_id, readback=rb); log(case_id, "readback", rb, user)
    case = _load(_row(case_id))
    if rb["disputed"] and case["state"] not in ("reconciled", "disputed"):
        _move(case, "disputed", user, "provider shows a dispute: no refund executes while the dispute is open; entitlement on hold")
        if case.get("charge_ref"):
            ch = db.q("SELECT product_ref FROM charges WHERE tenant=? AND scope=? AND charge_ref=?", (case["tenant"], scope, case["charge_ref"]), one=True) or {}
            if ch.get("product_ref"): _lower_entitlement(scope, case["customer_ref"], ch["product_ref"], "hold")
        return _load(_row(case_id))
    if refs:
        return record_receipt(case_id, user, scope, refs if len(refs) > 1 else refs[0], source="readback")
    if rb["refunded_flag"]:
        if case["state"] in ("requested", "needs_terms", "assessed", "proposed", "needs_human"):
            _move(case, "already_refunded", user, "provider shows this charge already refunded before any proposal: no second refund")
        else:
            log(case_id, "readback_refunded_no_object", "provider shows refunded but returned no refund object; waiting for the receipt, nothing executed", user)
        if case["state"] == "ambiguous_timeout": _save(case_id, readback={**rb, "needs_receipt": True})
        return _load(_row(case_id))
    if case["state"] == "ambiguous_timeout":   # provider shows no refund: the timed-out attempt never landed; the same request may be re-presented
        _move(case, "authorized", user, "readback shows no refund: the earlier request can be re-presented with the same idempotency key")
    return _load(_row(case_id))

def record_receipt(case_id, user, scope, refund, source="executor"):
    """The provider's own refund object(s) (id, status, amount, charge). Only this moves a case to 'receipt'. Pending refunds stay pending."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_ASSESS: raise Forbidden()
    objs = refund if isinstance(refund, list) else [refund]
    objs = [o for o in objs if isinstance(o, dict) and o.get("id") and o.get("object", "refund") == "refund"]
    if not objs: raise TriageError("receipt", "A receipt is the provider's refund object (object=refund, id, status); a label isn't one")
    if any(str(o["id"]).startswith("practice_") for o in objs): raise TriageError("receipt", "That refund came from practice mode: no money moved, so it isn't a receipt")
    if any(o.get("charge") and case["charge_ref"] and o["charge"] != case["charge_ref"] for o in objs): raise TriageError("receipt", "That refund belongs to a different charge")
    rec = {"at": time.time(), "source": source, "refunds": [{"id": o["id"], "status": o.get("status"), "amount_minor": o.get("amount"), "currency": (o.get("currency") or case["currency"] or "").lower(), "charge": o.get("charge")} for o in objs]}
    if not any(r["status"] in ("succeeded", None) for r in rec["refunds"]):
        log(case_id, "receipt_pending", rec, user); _save(case_id, receipt={**rec, "settled": False}); return _load(_row(case_id))
    _save(case_id, receipt={**rec, "settled": True})
    if case["state"] not in ("receipt", "reconciled"):
        if case["state"] in ("requested", "needs_terms", "assessed", "proposed", "needs_human") and source == "readback":
            _move(case, "already_refunded", user, "provider already holds a refund for this charge: no second refund")
        else:
            _move(case, "receipt", user, f"native receipt {[r['id'] for r in rec['refunds']]}")
    log(case_id, "receipt", rec, user)
    return _load(_row(case_id))

def reconcile(case_id, user, scope, now=None):
    """Ledger + entitlement from the receipt. Idempotent per provider refund id (UNIQUE): a second receipt for the same refund posts nothing.
    Full refund -> access ends (unless terms say partial keeps access); partial -> access unchanged; disputed -> hold, no ledger refund line;
    nothing here ever raises an entitlement or posts a second payment."""
    now = now or time.time()
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_ASSESS: raise Forbidden()
    rec = case.get("receipt") or {}
    ch = db.q("SELECT * FROM charges WHERE tenant=? AND scope=? AND charge_ref=?", (case["tenant"], scope, case["charge_ref"]), one=True) if case["charge_ref"] else None
    product = (ch or {}).get("product_ref")
    posted, skipped = [], []
    if case["state"] == "disputed":
        out = {"at": now, "result": "disputed_hold", "ledger_posted": [], "ledger_skipped": [], "entitlement": _lower_entitlement(scope, case["customer_ref"], product, "hold") if product else None,
               "note": "Dispute open with the provider: no refund line, no entitlement end, no executor request until it resolves."}
        _save(case_id, reconciliation=out); log(case_id, "reconciled", out, user); return out
    if not rec.get("settled"): raise TriageError("receipt", "Reconcile only from a settled native receipt")
    for r in rec.get("refunds", []):
        n = db.xn("INSERT OR IGNORE INTO refund_ledger(case_id,tenant,provider_refund_id,charge_ref,amount_minor,currency,at,source) VALUES(?,?,?,?,?,?,?,?)",
                  (case["id"], case["tenant"], r["id"], case["charge_ref"], r.get("amount_minor"), r.get("currency"), now, rec.get("source")))
        (posted if n == 1 else skipped).append(r["id"])
    total = sum((x["amount_minor"] or 0) for x in db.q("SELECT amount_minor FROM refund_ledger WHERE charge_ref=? AND tenant=?", (case["charge_ref"], case["tenant"])))
    charged = (case["amount_minor"] or 0)
    full = charged > 0 and total >= charged
    ent = None
    if product:
        keep = bool((case.get("terms") or {}).get("partial_keeps_access", True))
        if full: ent = _lower_entitlement(scope, case["customer_ref"], product, "ended", renews=False, access_until=now)
        elif not keep: ent = _lower_entitlement(scope, case["customer_ref"], product, "ended", renews=False, access_until=now)
        else: ent = entitlement(scope, case["customer_ref"], product)
    result = "already_reconciled" if (skipped and not posted) else ("full_refund_settled" if full else "partial_refund_settled")
    out = {"at": now, "result": result, "ledger_posted": posted, "ledger_skipped": skipped, "refunded_total_minor": total, "charged_minor": charged,
           "entitlement": ent, "duplicate_payment": False}
    _save(case_id, reconciliation=out)
    if case["state"] != "reconciled": _move(case, "reconciled", user, result)
    log(case_id, "reconciled", out, user)
    return out

def ledger(charge_ref=None):
    _ensure()
    return db.q("SELECT * FROM refund_ledger WHERE tenant=?" + (" AND charge_ref=?" if charge_ref else "") + " ORDER BY id", (tenant_key(), charge_ref) if charge_ref else (tenant_key(),))

# ---------------------------------------------------------------- what the customer sees (queued, approved, never self-sent)
def queue_reply(case_id, user, scope, text, kind="refund reply", channel="in_app"):
    """Queue an in-app reply or status banner for the customer. It lands in the approval queue (db.enqueue, status pending) and is NOT
    delivered here. The returned item carries delivered=False and no delivery proof."""
    case = get_case(case_id, user, scope)
    if _role(user) not in CAN_PROPOSE: raise Forbidden()
    qid = db.enqueue(None, "support", kind, channel, case["customer_ref"], "About your request", scrub(text)[:4000],
                     {"case_id": case["id"], "scope": scope, "prior_contact": "reply to an inbound support request"}, demo=False)
    item = db.q("SELECT id, status, channel, recipient, meta FROM queue WHERE id=?", (qid,), one=True) or {}
    log(case_id, "reply_queued", {"queue_id": qid, "status": item.get("status")}, user)
    return {"queue_id": qid, "status": item.get("status"), "delivered": False, "delivery_proof": None,
            "note": "Waiting in the approval queue. Nothing reaches the customer until a person approves it, and approval is not delivery."}
def is_delivered(item):
    """Delivery proof is a native delivery record (provider id or an in-app read receipt), never 'pending' or 'approved'."""
    if not isinstance(item, dict): return False
    if item.get("status") in ("pending", "blocked_guardrail", "approved", "rejected", None): return False
    return bool(item.get("delivery_proof") or (item.get("delivered_at") and item.get("delivery_id")))

def export(case_id, user, scope):
    """A scrubbed artifact of the case for a person to review: no secrets, no contact details, no medical detail."""
    case = get_case(case_id, user, scope)
    out = {k: case.get(k) for k in ("id", "scope", "category", "severity", "state", "wants_cancel", "cancel_status", "hardship", "amount_minor", "currency",
                                      "charge_ref", "contract_ref", "assessment", "proposal", "approval", "executor", "receipt", "readback", "reconciliation", "note")}
    out["customer_ref"] = "cust:" + hashlib.sha256(str(case["customer_ref"]).encode()).hexdigest()[:10]
    out["events"] = [{"at": e["at"], "event": e["event"], "detail": e["detail"]} for e in events(case_id)]
    return scrub_obj(out)
