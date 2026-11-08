"""Cohort economics (Package 54): one consistent cohort / currency / attribution-window model behind every scaling reading.

Deterministic, no AI, no network, no file writes. Teaching basis: the Ad Scaling SOP (sops/ad_scaling.txt): scale only when the
campaign is profitable, the operation can absorb the volume and the cash flow can carry the spend; pick growth OR margin mode
explicitly; a collected-cash / cost-per-call ratio is a trigger, not a permission. A ratio alone never authorises scaling here.

Source fidelity != copying source errors: the SOP's minimum-ROAS worked example (100k non-ad expenses + 50k ads at 25% net
margin -> "133,333 / 2.67x") leaves the ad spend out of the cost base. minimum_roas() computes it correctly (200,000 / 4.0x) and
flag_source_inconsistency() reports the discrepancy as a labelled note. Nothing in the corpus is rewritten.

Every number here is the member's own input for one bounded cohort. Source examples are context, never member facts or
spend permission. No credit application, bank/account access or purchase is implied by any output.

Exact money (addendum section 15): every amount is held as a Decimal in the cohort's currency and every sum/ratio is computed
exactly (operator_ai/money.py); results are rounded ROUND_HALF_EVEN once, at the output (money to the currency's minor unit,
ratios to 2 dp, percentages to 1 dp) and emitted as JSON numbers for existing consumers."""
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from typing import Optional
from . import money as MN

UNKNOWN = "unknown"
BASIS = "rules"   # every result is rule arithmetic, never live AI judgment

SOURCE_FILE = "sops/ad_scaling.txt"
SOURCE_LINES = (294, 310)   # "Minimum ROAS Calculations" (294) ... "$133,333 ÷ $50,000 = 2.67x ROAS" (310) in the current knowledge-store view

MODES = ("growth", "margin")
TOL = 1e-9   # kept for importers; exact Decimal comparisons need no tolerance
MONEY_FIELDS = ("ad_cost", "settled_cash", "receivables", "refunds", "cogs", "fees", "fixed_opex")


@dataclass
class CohortModel:
    """One cohort, one currency, one attribution window. Amounts are in `currency` for the whole window.

    settled_cash   cash actually received in the window (not booked, not contracted)
    receivables    booked/contracted but not yet received (instalments, net-30, pending settlements)
    refunds        cash returned in the window
    cogs           cost of goods / delivery cost attributable to the cohort
    fees           processor, platform, affiliate fees
    fixed_opex     fixed operating expenses for the window (salaries, rent, software; excludes ads)
    ad_cost        ad spend for the window
    cash_cycle_days  days from ad spend to settled cash (None = unknown)
    cash_on_hand / credit_limit  working capital available to carry spend (None = unknown)
    team_capacity  {"max": units the team can handle in the window, "current": units handled now} (None = unknown)
    intent         "growth" or "margin" (the member's stated mode; None = not stated)"""
    cohort_id: str
    currency: str
    window_days: int
    ad_cost: float = 0.0
    settled_cash: float = 0.0
    receivables: float = 0.0
    refunds: float = 0.0
    cogs: float = 0.0
    fees: float = 0.0
    fixed_opex: float = 0.0
    cash_cycle_days: Optional[float] = None
    cash_on_hand: Optional[float] = None
    credit_limit: Optional[float] = None
    team_capacity: Optional[dict] = None
    intent: Optional[str] = None
    booked_calls: Optional[float] = None
    notes: list = field(default_factory=list)

    def __post_init__(self):
        if not self.currency or not str(self.currency).strip():
            raise ValueError("currency is required (ISO code such as USD, GBP, EUR)")
        self.currency = str(self.currency).upper().strip()
        if int(self.window_days) <= 0:
            raise ValueError("window_days must be a positive number of days")
        self.window_days = int(self.window_days)
        for k in MONEY_FIELDS:
            v = getattr(self, k)
            if v is None: setattr(self, k, Decimal(0)); continue
            try: d = MN.D(v)
            except MN.MoneyError as e: raise ValueError(f"{k}: {e}") from None
            if d < 0: raise ValueError(f"{k} cannot be negative (got {v}); enter refunds as a positive amount")
            setattr(self, k, d)
        for k in ("cash_on_hand", "credit_limit"):
            v = getattr(self, k)
            if v is not None: setattr(self, k, MN.D(v))
        if self.intent is not None and self.intent not in MODES:
            raise ValueError(f"intent must be one of {MODES} or None")

    def as_dict(self): return {k: (MN.num(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()}


def _div(n, d):
    """Exact division that returns UNKNOWN instead of raising or inventing a number on a zero/None denominator."""
    return MN.div(n, d)


def _r(x, nd=2):
    """Round a ratio/percentage once at the output (ROUND_HALF_EVEN) and emit a JSON number; UNKNOWN passes through."""
    if x == UNKNOWN or x is None: return x
    return MN.num(MN.qd(x, nd))


def _m(x, cur):
    """Money at the output: the cohort currency's minor unit, ROUND_HALF_EVEN, as a JSON number."""
    return MN.num(MN.q(x, cur if cur and cur != "UNSPECIFIED" else "GBP"))


def cohort_metrics(m: CohortModel):
    """Settled-cash economics for one cohort. Receivables are reported, never counted as cash. Refunds reduce cash."""
    c = m.currency
    empty = all(v == 0 for v in (m.ad_cost, m.settled_cash, m.receivables, m.refunds, m.cogs, m.fees, m.fixed_opex))
    net_cash = m.settled_cash - m.refunds
    total_costs = m.cogs + m.fees + m.fixed_opex + m.ad_cost
    net_margin = net_cash - total_costs
    nm_ratio, rf_ratio = _div(net_margin, net_cash), _div(m.refunds, m.settled_cash)
    out = {
        "basis": BASIS, "cohort_id": m.cohort_id, "currency": m.currency, "window_days": m.window_days,
        "empty_cohort": empty,
        "settled_cash": _m(m.settled_cash, c), "receivables": _m(m.receivables, c), "refunds": _m(m.refunds, c),
        "net_cash": _m(net_cash, c), "contracted_value": _m(m.settled_cash + m.receivables, c),
        "cogs": _m(m.cogs, c), "fees": _m(m.fees, c), "fixed_opex": _m(m.fixed_opex, c), "ad_cost": _m(m.ad_cost, c), "total_costs": _m(total_costs, c),
        "net_margin": _m(net_margin, c),
        "net_margin_pct": _r(nm_ratio * 100 if nm_ratio != UNKNOWN else UNKNOWN, 1),
        "roas_settled": _r(_div(net_cash, m.ad_cost)),              # settled cash net of refunds / ad cost
        "roas_contracted": _r(_div(m.settled_cash + m.receivables - m.refunds, m.ad_cost)),   # includes receivables: not cash yet
        "refund_rate_pct": _r(rf_ratio * 100 if rf_ratio != UNKNOWN else UNKNOWN, 1),
        "cash_cycle_days": m.cash_cycle_days if m.cash_cycle_days is not None else UNKNOWN,
        "per_day": {"net_cash": _m(net_cash / m.window_days, c), "ad_cost": _m(m.ad_cost / m.window_days, c), "total_costs": _m(total_costs / m.window_days, c)},
        "exact": {"net_cash": str(net_cash), "total_costs": str(total_costs), "net_margin": str(net_margin), "rounding": MN.ROUNDING_NOTE},
        "flags": [],
    }
    if empty: out["flags"].append("empty cohort: no money moved in this window; nothing can be judged")
    if net_margin < 0: out["flags"].append("negative net margin: costs exceed settled cash net of refunds")
    if m.receivables > m.settled_cash: out["flags"].append("more is owed than has settled: receivables are not cash and may not arrive")
    if m.refunds > 0 and out["refund_rate_pct"] != UNKNOWN and out["refund_rate_pct"] >= 10: out["flags"].append("refund rate at or above 10% of settled cash")
    if out["roas_settled"] == UNKNOWN: out["flags"].append("ROAS unknown: no ad cost in this window (zero denominator)")
    return out


def minimum_roas(expenses, ad_spend, target_margin):
    """Required revenue and minimum ROAS so that ALL costs (non-ad expenses + ad spend) leave `target_margin` of revenue as net profit.

    required_revenue = (expenses + ad_spend) / (1 - target_margin);  minimum_roas = required_revenue / ad_spend.
    Example: 100,000 non-ad expenses + 50,000 ads at 25% -> 150,000 / 0.75 = 200,000 revenue -> 4.0x ROAS. Exact Decimal arithmetic."""
    expenses, ad_spend, target_margin = MN.D(expenses), MN.D(ad_spend), MN.D(target_margin)
    if expenses < 0 or ad_spend < 0: raise ValueError("expenses and ad_spend cannot be negative")
    if target_margin > 1: target_margin = target_margin / 100   # 25 -> 0.25
    if not (0 <= target_margin < 1): raise ValueError("target_margin must be a fraction in [0, 1) (or a percent below 100)")
    total_costs = expenses + ad_spend
    required_revenue = total_costs / (1 - target_margin)
    roas = _div(required_revenue, ad_spend)
    profit = required_revenue - total_costs
    out = {"basis": BASIS, "expenses": MN.num(expenses), "ad_spend": MN.num(ad_spend), "target_margin": MN.num(target_margin), "total_costs": MN.num(total_costs),
           "required_revenue": _m(required_revenue, "USD"), "minimum_roas": _r(roas),
           "check": {"profit_at_required_revenue": _m(profit, "USD"),
                     "profit_pct_of_revenue": _r(profit * 100 / required_revenue, 1) if required_revenue > 0 else UNKNOWN},
           "rounding": MN.ROUNDING_NOTE}
    if roas == UNKNOWN: out["note"] = "no ad spend planned: a minimum ROAS is undefined (zero denominator); the revenue requirement still stands"
    return out


def flag_source_inconsistency():
    """The Ad Scaling SOP's worked example states 133,333 revenue / 2.67x ROAS for 100k expenses + 50k ads at 25% margin.
    That figure covers the non-ad expenses only: at 133,333 revenue the business would lose 16,667 once the 50,000 ad spend is
    paid, not make 25%. The correct requirement is 200,000 / 4.0x. Reported as a labelled note; the corpus file is not changed
    and the correction is Operator AI's, not the author's."""
    stated = {"required_revenue": 133_333, "minimum_roas": 2.67}
    correct = minimum_roas(100_000, 50_000, 0.25)
    at_stated = stated["required_revenue"] - 100_000 - 50_000
    return {
        "basis": BASIS, "kind": "source_arithmetic_discrepancy", "source": {"file": SOURCE_FILE, "lines": list(SOURCE_LINES),
                   "section": "Minimum ROAS Calculations", "stated": stated,
                   "stated_method": "100,000 non-ad expenses / (1 - 0.25) = 133,333, then 133,333 / 50,000 = 2.67x"},
        "correction": {"required_revenue": correct["required_revenue"], "minimum_roas": correct["minimum_roas"],
                       "method": "(100,000 non-ad expenses + 50,000 ad spend) / (1 - 0.25) = 200,000, then 200,000 / 50,000 = 4.0x"},
        "why": f"the stated figure omits the ad spend from the cost base: at 133,333 revenue, profit = 133,333 - 100,000 - 50,000 = {at_stated:,} "
               "(a loss), not a 25% margin",
        "label": "Operator AI correction of the source's arithmetic; the source text is unchanged and the correction is not attributed to its author",
        "corpus_modified": False,
    }


def scale_readiness(m: CohortModel, ratio=None):
    """Cash / settlement / capacity / margin prerequisites before ANY 'scale' recommendation, and the growth-vs-margin mode made explicit.

    Returns decision in {"scale", "hold", "prerequisites_unknown"}. A missing prerequisite is `unknown` and blocks "scale";
    it never defaults to met. `ratio` (collected per call / cost per call) is reported as the SOP trigger band only."""
    met = cohort_metrics(m)
    pre = {}
    # 1. margin: scaling a loss-making cohort just loses faster (SOP: "campaigns that are already profitable")
    if met["empty_cohort"]: pre["margin"] = {"status": UNKNOWN, "detail": "empty cohort: nothing settled or spent in this window"}
    elif MN.D(met["exact"]["net_margin"]) < 0: pre["margin"] = {"status": "unmet", "detail": f"net margin {met['net_margin']:.2f} {m.currency} is negative after COGS, fees, fixed opex and ads"}
    else: pre["margin"] = {"status": "met", "detail": f"net margin {met['net_margin']:.2f} {m.currency} ({met['net_margin_pct']}% of net cash)"}
    # 2. settlement: how long spend is out before cash lands, and how much of the 'revenue' is still receivable
    if m.cash_cycle_days is None: pre["settlement"] = {"status": UNKNOWN, "detail": "cash cycle (days from spend to settled cash) not given"}
    else:
        slow = m.cash_cycle_days > m.window_days
        owed = m.receivables > m.settled_cash
        if slow or owed:
            pre["settlement"] = {"status": "unmet", "detail": ("settlement takes longer than the window: spend is carried before cash lands" if slow else "")
                                 + ("; " if slow and owed else "") + ("receivables exceed settled cash: most of the 'revenue' has not arrived" if owed else "")}
        else: pre["settlement"] = {"status": "met", "detail": f"cash settles in {m.cash_cycle_days:g} days within a {m.window_days}-day window"}
    # 3. cash: working capital must carry costs through the cash cycle (SOP: credit that handles 30-60 days of spend; 90-120 days opex when aggressive)
    capital = (m.cash_on_hand or Decimal(0)) + (m.credit_limit or Decimal(0))
    if m.cash_on_hand is None and m.credit_limit is None: pre["cash"] = {"status": UNKNOWN, "detail": "cash on hand / credit limit not given"}
    elif m.cash_cycle_days is None: pre["cash"] = {"status": UNKNOWN, "detail": "cannot size the cash need without the cash cycle"}
    else:
        need = MN.D(met["exact"]["total_costs"]) / m.window_days * max(MN.D(m.cash_cycle_days), Decimal(1))   # exact daily costs x cash cycle
        ok = capital >= need
        pre["cash"] = {"status": "met" if ok else "unmet", "need": _m(need, m.currency), "available": _m(capital, m.currency),
                       "detail": f"{'covers' if ok else 'does not cover'} {max(m.cash_cycle_days, 1.0):g} days of total costs ({MN.q(need, 'GBP'):,} {m.currency}) with {MN.q(capital, 'GBP'):,} {m.currency} available"}
    # 4. team capacity: closers / fulfilment / support headroom
    tc = m.team_capacity if isinstance(m.team_capacity, dict) else None
    if not tc or tc.get("max") is None: pre["capacity"] = {"status": UNKNOWN, "detail": "team capacity (max units per window) not given"}
    else:
        mx, cur = float(tc["max"]), float(tc.get("current") or 0.0)
        if mx <= 0: pre["capacity"] = {"status": "unmet", "detail": "team capacity is zero: nobody to take the extra volume"}
        else:
            headroom = (mx - cur) / mx
            pre["capacity"] = {"status": "met" if headroom >= 0.2 else "unmet", "headroom_pct": round(100 * headroom, 1),
                               "detail": f"{cur:g} of {mx:g} units used ({round(100 * headroom, 1)}% headroom; 20% is the house minimum before adding volume)"}
    statuses = [p["status"] for p in pre.values()]
    if any(s == UNKNOWN for s in statuses): decision = "prerequisites_unknown"
    elif all(s == "met" for s in statuses): decision = "scale"
    else: decision = "hold"
    mode = m.intent or UNKNOWN
    mode_note = {"growth": "growth mode: accept a lower margin for volume, knowing the margin target is deliberately relaxed",
                 "margin": "margin mode: hold spend and tighten metrics; a higher minimum ROAS applies and scaling is not the goal",
                 UNKNOWN: "mode not stated: pick growth or margin before changing spend; you cannot optimise for both at once"}[mode]
    band = None
    if ratio is not None:
        band = "scale (SOP trigger band)" if ratio >= 3 else "optimise while scaling, if still profitable (SOP trigger band)"
    if mode == "margin" and decision == "scale": decision = "hold"   # margin mode: the stated goal is profit, not volume
    return {"basis": BASIS, "cohort_id": m.cohort_id, "currency": m.currency, "window_days": m.window_days,
            "ready": decision == "scale", "decision": decision, "mode": mode, "mode_note": mode_note,
            "prerequisites": pre, "unknown": [k for k, p in pre.items() if p["status"] == UNKNOWN],
            "unmet": [k for k, p in pre.items() if p["status"] == "unmet"],
            "ratio_band": band, "metrics": met,
            "rule": "a cash/spend ratio is a trigger, not a permission: cash, settlement, capacity and margin must all be known and met before 'scale'",
            "implies_no_action": "no credit application, bank/account access, purchase or spend change is implied by this reading"}


def portfolio_allocation(allocations: dict):
    """Validate a spend split across cohorts/channels in percent. Rejects totals above 100% (or negative shares) with an explanation."""
    if not isinstance(allocations, dict) or not allocations:
        return {"basis": BASIS, "accepted": False, "total_pct": 0.0, "explanation": "no allocations given"}
    bad = {k: v for k, v in allocations.items() if isinstance(v, bool) or not isinstance(v, (int, float, Decimal)) or MN.D(v) < 0}
    if bad: return {"basis": BASIS, "accepted": False, "total_pct": None, "explanation": f"allocations must be non-negative numbers (percent); invalid: {sorted(bad)}"}
    total = sum((MN.D(v) for v in allocations.values()), Decimal(0))   # exact: 33.3 + 33.3 + 33.4 is exactly 100
    if total > 100:
        return {"basis": BASIS, "accepted": False, "total_pct": MN.num(total),
                "explanation": f"allocations sum to {total.normalize():f}%: more than 100% of the budget cannot be allocated; reduce by {(total - 100).normalize():f} points"}
    out = {"basis": BASIS, "accepted": True, "total_pct": MN.num(total), "allocations": {k: float(v) for k, v in allocations.items()}}
    if total < 100: out["note"] = f"{(100 - total).normalize():f}% of the budget is unallocated (kept as reserve)"
    return out


def compare_cohorts(a: CohortModel, b: CohortModel):
    """Side-by-side cohort metrics. Different currencies are never summed or converted (no FX rate is assumed); different windows are
    compared per day only. Each difference is labelled so nobody reads two incomparable totals as one."""
    ma, mb = cohort_metrics(a), cohort_metrics(b)
    notes = []
    comparable = True
    if a.currency != b.currency:
        comparable = False; notes.append(f"currencies differ ({a.currency} vs {b.currency}): totals are not comparable and are not converted")
    if a.window_days != b.window_days:
        notes.append(f"attribution windows differ ({a.window_days} vs {b.window_days} days): compare per-day figures and ratios only, not totals")
    return {"basis": BASIS, "cohorts": {a.cohort_id: ma, b.cohort_id: mb}, "totals_comparable": comparable and a.window_days == b.window_days,
            "ratios_comparable": True, "per_day_comparable": comparable, "notes": notes}


ECON_KEYS = ("currency", "window_days", "settled_cash", "receivables", "refunds", "cogs", "fees", "fixed_opex", "cash_cycle_days",
             "cash_on_hand", "credit_limit", "team_capacity_max", "team_capacity_current", "intent")

def from_ads_input(ads: dict, econ: dict = None, cohort_id="member"):
    """Build a CohortModel from the diagnostic's ads dict plus optional economics fields (flat in `ads` or in a nested dict).
    Returns None when no economics field at all was given: the prerequisites are then unknown and must be said so."""
    econ = dict(econ or {})
    for k in ECON_KEYS:
        if k not in econ and k in (ads or {}): econ[k] = ads[k]
    if not econ: return None
    def f(k, default=None):
        v = econ.get(k, default)
        try: return None if v in (None, "") else MN.D(v)
        except (TypeError, ValueError, MN.MoneyError): return None
    tc = None
    if f("team_capacity_max") is not None: tc = {"max": float(f("team_capacity_max")), "current": float(f("team_capacity_current") or 0)}
    settled = f("settled_cash")
    if settled is None:
        try: settled = MN.D(ads.get("cash_collected")) if ads.get("cash_collected") not in (None, "") else Decimal(0)
        except MN.MoneyError: settled = Decimal(0)
    try: spend = MN.D(ads.get("spend")) if ads.get("spend") not in (None, "") else Decimal(0)
    except MN.MoneyError: spend = Decimal(0)
    intent = econ.get("intent"); intent = intent if intent in MODES else None
    ccd = f("cash_cycle_days")
    return CohortModel(cohort_id=cohort_id, currency=str(econ.get("currency") or "UNSPECIFIED"), window_days=int(f("window_days") or 30),
                       ad_cost=spend, settled_cash=settled, receivables=f("receivables") or 0, refunds=f("refunds") or 0,
                       cogs=f("cogs") or 0, fees=f("fees") or 0, fixed_opex=f("fixed_opex") or 0,
                       cash_cycle_days=None if ccd is None else float(ccd), cash_on_hand=f("cash_on_hand"), credit_limit=f("credit_limit"),
                       team_capacity=tc, intent=intent)
