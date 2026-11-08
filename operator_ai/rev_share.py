"""Package 16: rev-share terms, attribution and settlement (reviewed model; nothing is ever charged or paid here).

What this module is: a pure data model + reconciliation that turns agreed terms and one period's receipts into an
owner-reviewable STATEMENT. Every statement carries owner_approval_required=True and executed=False; there is no
network, no DB, no Stripe call. Invoices / payment links stay in areas/stripe_pay.py (Packages 17/41) and must be
proposed separately from an approved statement by a person.

Teaching basis (internal provenance S14, transcript as6456f843 260-295 / 822-862): cash from a rev share usually lags
60-120 days; the monthly retainer is CREDITED against the percentage in the same period (the client pays
max(retainer, pct x agreed base), never retainer + full percentage); terms stay flexible and are validated with the
client ("does that sound fair"); lower-ticket offers with a strong audience, offer and case studies are a legitimate
fit (not a rich-only rule); in regulated sectors (e.g. raising capital) paying a rev share can be illegal, so the
commission is BLOCKED and is not relabelled as a "bonus" to get around it. An undefined "net" base is a contract
question, never a guess.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

TEACHING_BASIS = "S14"
STATUSES = ("draft", "owner_approved")
BASES = ("gross", "net")
CREDIT_RULE = "same_period_credit"            # the only supported rule: fee = max(retainer, pct x base)
REFUSED_CREDIT_RULES = ("additive", "retainer_plus_percentage", "stack")
REGULATED_BLOCK = "commission_blocked_regulated_sector"
CONTRACT_QUESTION = "contract_question"


def _d(x: Any) -> Decimal:
    if isinstance(x, Decimal):
        return x
    return Decimal(str(x))


def _money(x: Decimal) -> Decimal:
    return _d(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _date(s: Any) -> Optional[date]:
    if s in (None, ""):
        return None
    if isinstance(s, date):
        return s
    return date.fromisoformat(str(s)[:10])


class TermsError(ValueError):
    """Terms that cannot be modelled honestly (additive credit rule, bad basis, mutation of a version)."""


# --------------------------------------------------------------------------------------------------------------------
# Terms (one immutable version)
# --------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Terms:
    client: str
    version: int = 1
    status: str = "draft"                       # draft | owner_approved  (legal/financial terms stay explicit drafts)
    basis: str = "gross"                        # gross | net
    net_definition: Optional[str] = None        # REQUIRED when basis == "net": exactly which deductions define net
    percentage: Decimal = Decimal("10")         # percent of the agreed base
    retainer: Decimal = Decimal("0")            # monthly flat fee, credited against the percentage in the same period
    credit_rule: str = CREDIT_RULE
    attribution_window_days: int = 30
    attributable_revenue: str = ""              # agreed definition of which receipts count (channel, campaign, cohort)
    milestones: tuple = ()                      # ({"name", "amount", "evidence"}) separate agreed items, evidence-gated
    refund_rule: str = "deduct_in_period"       # refunds/chargebacks reduce the base in the period they land
    deposit_conditions: tuple = ()              # all must be evidenced before a deposit is eligible
    guarantee_conditions: tuple = ()            # all must be evidenced before a guarantee claim is eligible
    regulated_sector: bool = False              # True -> percentage commission blocked, retainer-only, no relabel
    regulated_note: str = ""
    lower_ticket_exception: Optional[str] = None   # audience-fit note: why a lower ticket still fits (S14 822-835)
    currency: str = "USD"
    supersedes: Optional[int] = None
    notes: tuple = ()
    cash_lag_note: str = "Rev-share cash typically lags 60-120 days; retainer carries the early months."

    def __post_init__(self):
        if self.status not in STATUSES:
            raise TermsError(f"status must be one of {STATUSES}")
        if self.basis not in BASES:
            raise TermsError(f"basis must be one of {BASES}")
        if self.credit_rule in REFUSED_CREDIT_RULES or self.credit_rule != CREDIT_RULE:
            raise TermsError("retainer is credited against the percentage in the same period (max(retainer, pct x base)); "
                             "an additive retainer + full percentage is refused")
        object.__setattr__(self, "percentage", _d(self.percentage))
        object.__setattr__(self, "retainer", _d(self.retainer))
        object.__setattr__(self, "milestones", tuple(dict(m) for m in self.milestones))
        if self.percentage < 0 or self.retainer < 0:
            raise TermsError("percentage and retainer must be >= 0")
        if self.attribution_window_days <= 0:
            raise TermsError("attribution window must be positive")

    # -- derived ------------------------------------------------------------------------------------------------------
    @property
    def net_base_defined(self) -> bool:
        return self.basis == "gross" or bool(self.net_definition and self.net_definition.strip())

    def contract_questions(self) -> list[str]:
        q = []
        if not self.net_base_defined:
            q.append("Net base is undefined: which costs (ad spend, processor fees, refunds, taxes, COGS) are deducted "
                     "before the percentage applies? Agree this in the contract; it is not guessed.")
        if not self.attributable_revenue.strip():
            q.append("Attributable revenue is undefined: which receipts (channel, campaign, cohort, time window) count?")
        if self.regulated_sector and not self.regulated_note:
            q.append("Regulated sector flagged: record the legal basis for a flat fee and the restriction on commission.")
        return q

    def to_dict(self) -> dict:
        d = asdict(self)
        d["percentage"] = str(self.percentage)
        d["retainer"] = str(self.retainer)
        d["contract_questions"] = self.contract_questions()
        d["teaching_basis"] = TEACHING_BASIS
        return d


def new_terms(client: str, **kw) -> Terms:
    """Create version 1 of a draft. Validates the credit rule and basis; an undefined net base is kept as a question."""
    kw.setdefault("version", 1)
    kw.setdefault("status", "draft")
    return Terms(client=client, **kw)


def approve(terms: Terms, by: str) -> Terms:
    """Owner approval produces a NEW object (versions never mutate). `by` is recorded in notes; it is not an execution."""
    if not by:
        raise TermsError("approval needs the approving owner's name")
    return replace(terms, status="owner_approved", notes=tuple(terms.notes) + (f"owner_approved by {by}",))


def supersede(old: Terms, **changes) -> Terms:
    """A changed term is a new version (version+1, supersedes=old.version, back to draft). The old version is untouched."""
    for k in ("version", "supersedes"):
        changes.pop(k, None)
    changes["status"] = "draft"
    return replace(old, version=old.version + 1, supersedes=old.version, **changes)


class Versions:
    """Append-only history of one client's terms. Versions are immutable; the current one is the highest number."""

    def __init__(self, first: Terms):
        self._items: tuple[Terms, ...] = (first,)

    def add(self, t: Terms) -> "Versions":
        cur = self.current()
        if t.version != cur.version + 1 or t.supersedes != cur.version or t.client != cur.client:
            raise TermsError("a new version must be version+1 and supersede the current version of the same client")
        self._items = self._items + (t,)
        return self

    def current(self) -> Terms:
        return self._items[-1]

    def get(self, version: int) -> Terms:
        for t in self._items:
            if t.version == version:
                return t
        raise KeyError(version)

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def history(self) -> list[dict]:
        return [{"version": t.version, "status": t.status, "supersedes": t.supersedes} for t in self._items]


# --------------------------------------------------------------------------------------------------------------------
# Settlement: one period -> one statement (draft, owner approval required, never executed)
# --------------------------------------------------------------------------------------------------------------------
def _within_window(terms: Terms, r: dict) -> Optional[bool]:
    first = _date(r.get("attributed_at"))
    sold = _date(r.get("date"))
    if not first or not sold:
        return None
    return 0 <= (sold - first).days <= terms.attribution_window_days


def settle(terms: Terms, period_data: dict) -> dict:
    """Reconcile a period's receipts, refunds, retainer credit and payments into a statement.

    period_data keys (all optional):
      period: "YYYY-MM" label; receipts: [{id, amount, date, attributed_at, attribution: "yes"|"no"|"disputed",
      received: "YYYY-MM-DD"}]; refunds: [{receipt_id, amount, kind: "refund"|"chargeback"}];
      net_deductions: {label: amount} (needed when basis == "net"); payments_received: [amount] (toward this period's fee);
      milestones_achieved: {name: evidence}; deposit_evidence / guarantee_evidence: [condition...];
      bonus_in_lieu_of_commission: amount (REFUSED in regulated sector).
    """
    cur = terms.currency
    period = str(period_data.get("period") or "")
    items: list[dict] = []
    held: list[dict] = []
    late: list[dict] = []
    questions = list(terms.contract_questions())
    refusals: list[str] = []

    def line(code, label, amount, **extra):
        row = {"code": code, "label": label, "amount": str(_money(amount)), "currency": cur}
        row.update(extra)
        items.append(row)

    # 1. receipts -> attributed base (disputed held; outside window held; late receipts flagged but counted if attributed)
    gross = Decimal("0")
    receipts = {str(r.get("id")): dict(r) for r in period_data.get("receipts", [])}
    for rid, r in receipts.items():
        amt = _d(r.get("amount", 0))
        attr = str(r.get("attribution", "yes")).lower()
        win = _within_window(terms, r)
        if attr == "disputed":
            held.append({"receipt_id": rid, "amount": str(_money(amt)), "reason": "attribution disputed; held until resolved"})
            continue
        if attr in ("no", "false", "0"):
            continue
        if win is False:
            held.append({"receipt_id": rid, "amount": str(_money(amt)),
                         "reason": f"first touch outside the {terms.attribution_window_days}-day attribution window"})
            continue
        if r.get("cleared") is False or str(r.get("funds_status", "")).lower() in ("pending", "processing", "on_hold", "disputed"):
            held.append({"receipt_id": rid, "amount": str(_money(amt)),
                         "reason": "funds not cleared yet: only cleared funds are eligible for the percentage (re-checked next period)"})
            continue
        rec = str(r.get("received") or "")
        sold_period = str(r.get("date") or "")[:7]
        if period and sold_period and sold_period != period:    # sold in an earlier period, cash landed in this one
            late.append({"receipt_id": rid, "amount": str(_money(amt)), "sold": str(r.get("date")), "received": rec,
                         "note": "late receipt from an earlier period; included now, not re-billed for that period"})
        gross += amt
        line("receipt", f"attributed receipt {rid}", amt, receipt_id=rid)

    # 2. refunds / chargebacks reduce the base in this period (reversal, never silently ignored)
    reversed_total = Decimal("0")
    for f in period_data.get("refunds", []):
        amt = _d(f.get("amount", 0))
        rid = str(f.get("receipt_id"))
        kind = str(f.get("kind", "refund"))
        if rid in receipts and amt > _d(receipts[rid].get("amount", 0)):
            questions.append(f"{kind} on {rid} exceeds the original receipt; check with the client before settling")
        reversed_total += amt
        line(kind, f"{kind} reversal on {rid}", -amt, receipt_id=rid)

    base = gross - reversed_total

    # 3. basis: net needs the agreed deductions; undefined -> contract question, no guess
    net_unknown = False
    if terms.basis == "net":
        if not terms.net_base_defined:
            net_unknown = True
        else:
            ded = period_data.get("net_deductions")
            if ded is None:
                net_unknown = True
                questions.append("Net basis agreed but this period's deductions were not supplied; cannot compute net base")
            else:
                for label, amt in dict(ded).items():
                    line("deduction", f"net deduction: {label}", -_d(amt))
                    base -= _d(amt)
    if base < 0:
        base = Decimal("0")

    # 4. fee: retainer credited against percentage in the SAME period -> max(retainer, pct x base), never additive
    retainer = terms.retainer
    pct_fee = (terms.percentage / Decimal("100")) * base
    commission_blocked = bool(terms.regulated_sector)
    if commission_blocked:
        pct_fee = Decimal("0")
        if period_data.get("bonus_in_lieu_of_commission") is not None:
            refusals.append("A 'bonus' sized to revenue in a regulated sector is the commission relabelled; refused. "
                            "Only the flat retainer applies until a lawyer confirms a compliant structure.")
    if retainer > 0:
        line("retainer", "monthly retainer", retainer)
    fee_total: Optional[Decimal]
    if net_unknown and not commission_blocked:
        fee_total = None
        top_up = None
        credit = None
    else:
        fee_total = max(retainer, pct_fee)
        credit = min(retainer, pct_fee)              # the part of the percentage covered by the retainer already billed
        top_up = fee_total - retainer                # percentage above the retainer, if any
        if pct_fee > 0:
            line("percentage", f"{terms.percentage}% of attributed base", pct_fee, base=str(_money(base)))
            line("retainer_credit", "retainer credited against percentage (same period)", -credit)
    # 5. milestones: separate agreed items, only when evidence is supplied
    achieved = dict(period_data.get("milestones_achieved") or {})
    milestone_total = Decimal("0")
    pending_milestones = []
    for m in terms.milestones:
        name = str(m.get("name"))
        if name in achieved and achieved[name]:
            milestone_total += _d(m.get("amount", 0))
            line("milestone", f"milestone: {name}", _d(m.get("amount", 0)), evidence=str(achieved[name]))
        else:
            pending_milestones.append({"name": name, "amount": str(_money(_d(m.get("amount", 0)))),
                                       "needs": m.get("evidence", "evidence")})

    # 6. payments already received toward this period (partial payments). Terms precede payment: a payment dated before the
    #    terms version was accepted is not settled under these terms (it is listed for the owner, never silently absorbed).
    accepted_on = _date(period_data.get("terms_accepted_on"))
    pays = []
    for pmt in period_data.get("payments_received", []):
        amt_, when = (_d(pmt.get("amount", 0)), _date(pmt.get("date"))) if isinstance(pmt, dict) else (_d(pmt), None)
        if accepted_on and when and when < accepted_on:
            refusals.append(f"payment of {_money(amt_)} {cur} on {when} predates the accepted terms ({accepted_on}): terms and refund conditions "
                            "must be agreed before payment; not settled under this version")
            continue
        pays.append(amt_)
    if period_data.get("terms_accepted_on") is None and terms.status == "owner_approved" and pays:
        questions.append("No record of when the client accepted these terms; confirm terms preceded payment.")
    paid = sum(pays, Decimal("0"))
    if paid:
        line("payment", "payment received (partial or full)", -paid)

    # 7. deposit / guarantee eligibility: all conditions evidenced, otherwise not eligible (listed, not assumed)
    def elig(conds, evidence):
        conds = list(conds)
        ev = set(str(e) for e in (evidence or []))
        missing = [c for c in conds if str(c) not in ev]
        return {"eligible": bool(conds) and not missing, "conditions": conds, "missing": missing}

    deposit = elig(terms.deposit_conditions, period_data.get("deposit_evidence"))
    guarantee = elig(terms.guarantee_conditions, period_data.get("guarantee_evidence"))

    total_due = None if fee_total is None else _money(fee_total + milestone_total)
    balance = None if total_due is None else _money(total_due - paid)
    status = "draft_statement"
    if net_unknown and not commission_blocked:
        status = CONTRACT_QUESTION
    elif commission_blocked:
        status = REGULATED_BLOCK
    if terms.status != "owner_approved":
        questions.append("Terms are still a draft (not owner_approved); this statement is illustrative until approved.")

    return {
        "client": terms.client,
        "terms_version": terms.version,
        "terms_status": terms.status,
        "period": period,
        "currency": cur,
        "status": status,
        "owner_approval_required": True,
        "executed": False,
        "no_payment_or_fee_executed": True,
        "credit_rule": CREDIT_RULE,
        "attributed_gross": str(_money(gross)),
        "reversed": str(_money(reversed_total)),
        "base": None if net_unknown and not commission_blocked else str(_money(base)),
        "retainer": str(_money(retainer)),
        "percentage_fee": None if net_unknown and not commission_blocked else str(_money(pct_fee)),
        "retainer_credit": None if credit is None else str(_money(credit)),
        "percentage_top_up": None if top_up is None else str(_money(top_up)),
        "fee_total": None if fee_total is None else str(_money(fee_total)),
        "milestones_total": str(_money(milestone_total)),
        "pending_milestones": pending_milestones,
        "total_due": None if total_due is None else str(total_due),
        "paid": str(_money(paid)),
        "balance_due": None if balance is None else str(balance),
        "balance_note": ("credit carried forward to next statement (no refund executed here)"
                         if balance is not None and balance < 0 else ""),
        "held": held,
        "late_receipts": late,
        "deposit": deposit,
        "guarantee": guarantee,
        "commission_blocked": commission_blocked,
        "regulated_note": terms.regulated_note if commission_blocked else "",
        "lower_ticket_exception": terms.lower_ticket_exception,
        "contract_questions": questions,
        "refusals": refusals,
        "line_items": items,
        "cash_lag_note": terms.cash_lag_note,
        "teaching_basis": TEACHING_BASIS,
    }


def audience_fit(ticket: Any, audience_relationship: str, case_studies: int, offer_quality: str,
                 high_ticket_floor: Any = 10000) -> dict:
    """Lower-ticket offers with a strong audience relationship, a stack of case studies and a great offer are a fit
    (S14 822-835); 'rich clients only' is not the rule. Returns the fit and the reason; no decision is executed."""
    t = _d(ticket)
    strong = str(audience_relationship).lower() in ("strong", "great", "high") and int(case_studies) >= 3 \
        and str(offer_quality).lower() in ("strong", "great", "high")
    if t >= _d(high_ticket_floor):
        return {"fit": True, "reason": "high ticket"}
    if strong:
        return {"fit": True, "reason": "lower_ticket_exception: strong audience relationship, case studies and offer "
                                       "make volume (webinars/challenges) viable"}
    return {"fit": False, "reason": "lower ticket without the audience/case-study/offer evidence that makes volume work"}


# --------------------------------------------------------------------------------------------------------------------
# Affiliate-style program binding (data only; eligibility computed only when evidence is present)
# --------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AffiliateBinding:
    program: str
    program_version: str                   # the exact published terms version these payouts are read from
    eligible_plan: str                     # plan/account tier that earns a commission
    payout: Decimal                        # per-qualified-lead payout stated in the program terms (not a claim)
    currency: str = "USD"
    recipient_consent: bool = False        # the referred person consented to the referral/disclosure
    activation_required: tuple = ("account_created", "plan_activated")
    retention_days: int = 30               # cancel within this window reverses the commission
    tax_rule: str = ""
    fees_rule: str = ""
    reversal_rule: str = "cancel_within_retention_reverses"
    terms_verified_at: Optional[str] = None  # when the program terms were last checked; None -> unverified

    def __post_init__(self):
        object.__setattr__(self, "payout", _d(self.payout))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["payout"] = str(self.payout)
        return d


def _person_key(lead: dict) -> str:
    email = str(lead.get("email", "")).strip().lower()
    if email:
        return "email:" + email
    phone = "".join(ch for ch in str(lead.get("phone", "")) if ch.isdigit())
    if phone:
        return "phone:" + phone
    return "id:" + str(lead.get("id", ""))


def prohibited_program(binding: AffiliateBinding):
    """The existing prohibited-vendor exclusions (content_policy.BASE44 and its payout figures) apply to affiliate settlement too:
    renaming the program, plan or terms text does not create a bypass."""
    from . import content_policy as CP
    text = " ".join(str(x) for x in (binding.program, binding.program_version, binding.eligible_plan, binding.tax_rule, binding.fees_rule))
    hit = CP.BASE44.search(text) or CP.BASE44.search(text.replace("-", " ").replace("_", " "))
    return f"prohibited vendor/program ({hit.group(0)}): no affiliate settlement is modelled for it" if hit else None


def affiliate_eligible(binding: AffiliateBinding, lead: dict) -> dict:
    """`eligible` is True only when every piece of evidence is present; otherwise None (unknown) with what is missing.
    lead: {id, email, plan, consent, activation: {step: evidence}, signed_up, cancelled (date|None), as_of (date)}."""
    bad = prohibited_program(binding)
    if bad: return {"eligible": False, "reversed": False, "reason": bad, "missing": [], "prohibited": True}
    missing = []
    if binding.terms_verified_at is None:
        missing.append("program terms not verified against the current published version")
    if not (binding.recipient_consent or lead.get("consent")):
        missing.append("recipient consent/disclosure")
    if str(lead.get("plan", "")) != binding.eligible_plan:
        missing.append(f"plan is not the eligible plan ({binding.eligible_plan})")
    act = dict(lead.get("activation") or {})
    for step in binding.activation_required:
        if not act.get(step):
            missing.append(f"activation evidence: {step}")
    signed = _date(lead.get("signed_up"))
    as_of = _date(lead.get("as_of"))
    cancelled = _date(lead.get("cancelled"))
    reversed_ = False
    if cancelled and signed and (cancelled - signed).days <= binding.retention_days:
        reversed_ = True
    elif not signed or not as_of or (as_of - signed).days < binding.retention_days:
        missing.append(f"retention evidence: {binding.retention_days} days without cancellation")
    if reversed_:
        return {"eligible": False, "reversed": True, "reason": "cancelled within the retention window; commission reversed",
                "missing": missing}
    plan_mismatch = any(m.startswith("plan is not") for m in missing)
    if plan_mismatch:
        return {"eligible": False, "reversed": False, "reason": "not on an eligible plan", "missing": missing}
    if missing:
        return {"eligible": None, "reversed": False, "reason": "evidence incomplete; eligibility not computed", "missing": missing}
    return {"eligible": True, "reversed": False, "reason": "all evidence present", "missing": []}


def affiliate_ledger(binding: AffiliateBinding, leads: list[dict], claimed_payout: Any = None,
                     current_program_version: Optional[str] = None) -> dict:
    """De-duplicate registrations to unique people, compute eligibility per lead, and reject any claimed payout that
    exceeds the program's stated payout without evidence. Nothing is paid; statement is owner-reviewed."""
    questions = []
    refusals = []
    if current_program_version and current_program_version != binding.program_version:
        questions.append(f"program terms changed ({binding.program_version} -> {current_program_version}); "
                         "re-read the current terms before counting payouts")
    payout = binding.payout
    if claimed_payout is not None and _d(claimed_payout) != payout:
        refusals.append(f"claimed payout {claimed_payout} differs from the program's stated {payout}; "
                        "rejected without evidence from the program terms")
    seen: dict[str, dict] = {}
    duplicates = []
    for ld in leads:
        k = _person_key(ld)
        if k in seen:
            duplicates.append({"id": ld.get("id"), "duplicate_of": seen[k].get("id"), "key": k})
            continue
        seen[k] = ld
    rows = []
    eligible_total = Decimal("0")
    for k, ld in seen.items():
        e = affiliate_eligible(binding, ld)
        amt = payout if e["eligible"] else Decimal("0")
        eligible_total += amt
        rows.append({"id": ld.get("id"), "key": k, **e, "amount": str(_money(amt)), "currency": binding.currency})
    return {
        "program": binding.program,
        "program_version": binding.program_version,
        "unique_leads": len(seen),
        "duplicates": duplicates,
        "rows": rows,
        "eligible_count": sum(1 for r in rows if r["eligible"] is True),
        "unknown_count": sum(1 for r in rows if r["eligible"] is None),
        "reversed_count": sum(1 for r in rows if r.get("reversed")),
        "eligible_total": str(_money(eligible_total)),
        "currency": binding.currency,
        "tax_rule": binding.tax_rule or "unknown: confirm in program terms",
        "fees_rule": binding.fees_rule or "unknown: confirm in program terms",
        "owner_approval_required": True,
        "executed": False,
        "contract_questions": questions,
        "refusals": refusals,
    }
