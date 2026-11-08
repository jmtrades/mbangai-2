"""Exact money for every finance / ads / ledger calculation (addendum section 15; Packages 06, 16, 31, 49, 54).

Representation
- Amounts are decimal.Decimal (or integer minor units at a provider boundary), never accumulated in binary floats.
- Every Money carries an explicit ISO currency; adding / comparing two currencies raises CurrencyMismatch (no FX rate is ever
  assumed). Periods (one-time, daily, weekly, monthly, annual) are explicit where an amount is a rate.
- Rounding is ROUND_HALF_EVEN ("banker's rounding") to the currency's minor unit, applied ONCE at the edge (display, provider
  minor units, a statement line), not after every intermediate step. Integer targets (people, calls, sales, leads) are
  CEILING-rounded: you cannot hold 9.3 calls, and 9 would miss the goal.
- Unknown inputs stay UNKNOWN (the string "unknown", shared with the existing modules): any arithmetic touching an unknown is
  unknown, never silently 0.
- JSON boundary: `num()` turns an already-quantized Decimal into an int/float for existing JSON consumers (presentation only;
  no further arithmetic on it). `exact()` gives the exact string when a consumer needs it.

Source corrections (tested in tests/test_exact_money.py; the corpus is never edited and the correction is labelled as the product's own):
  minimum_roas_correction()  100,000 non-ad costs + 50,000 ads at 25% net margin needs 200,000 revenue / 4x ROAS (not 133,333 / 2.67x)
  relative_uplift(10, 15)     is +5 percentage points = 50% relative uplift, NOT double the cash
  annual_rate_amount(7, 1e6)  is 70,000 a year (5,833.33 a month equivalent), NOT 7,000 a month
  deposit_settlement(2000, 10000) is 2,000 collected + 8,000 receivable, NOT 10,000 settled
Projections are wrapped by projection() and are never presented as achieved results."""
from __future__ import annotations
import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_CEILING, ROUND_FLOOR, InvalidOperation, localcontext

UNKNOWN = "unknown"
ROUNDING = ROUND_HALF_EVEN
ROUNDING_NOTE = "ROUND_HALF_EVEN to the currency's minor unit, applied once at the edge; integer targets are ceiling-rounded"
MINOR_EXPONENT = {"JPY": 0, "KRW": 0, "VND": 0, "CLP": 0, "ISK": 0, "HUF": 2, "BHD": 3, "KWD": 3, "OMR": 3, "JOD": 3, "TND": 3}
PERIODS = ("one_time", "daily", "weekly", "monthly", "quarterly", "annual")
# explicit, labelled conversion factors between recurring periods (simple, no compounding)
PER_YEAR = {"daily": Decimal(365), "weekly": Decimal(52), "monthly": Decimal(12), "quarterly": Decimal(4), "annual": Decimal(1)}


class MoneyError(ValueError):
    """A money input that cannot be represented honestly (NaN, infinity, bool, unparseable text, missing currency)."""


class CurrencyMismatch(MoneyError):
    """Two different currencies met in one sum / comparison / ratio. Never converted: no FX rate is assumed."""


class PeriodMismatch(MoneyError):
    """Two different periods (e.g. monthly vs annual) met in one sum without an explicit conversion."""


class DimensionError(MoneyError):
    """A dimensionally inconsistent expression (e.g. adding money to a count, or cash/call divided by calls/spend)."""


def is_unknown(x) -> bool:
    return x is None or (isinstance(x, str) and x.strip().lower() in ("unknown", "", "n/a", "?"))


def D(x, *, allow_unknown=False):
    """Parse to Decimal exactly. Floats go through repr() (their shortest round-trip text), so 0.1 -> Decimal('0.1'), not the binary
    expansion. Strings may carry thousands separators / a leading currency symbol. bool, NaN and infinity are refused."""
    if isinstance(x, Decimal):
        if not x.is_finite(): raise MoneyError(f"not a finite amount: {x}")
        return x
    if is_unknown(x):
        if allow_unknown: return UNKNOWN
        raise MoneyError("amount is unknown")
    if isinstance(x, bool): raise MoneyError("a boolean is not an amount")
    if isinstance(x, int): return Decimal(x)
    if isinstance(x, float):
        if not math.isfinite(x): raise MoneyError(f"not a finite amount: {x}")
        return Decimal(repr(x))
    if isinstance(x, str):
        s = x.strip().replace(",", "").replace("_", "")
        for sym in ("£", "$", "€", "¥"): s = s.replace(sym, "")
        try: d = Decimal(s.strip())
        except InvalidOperation: raise MoneyError(f"not an amount: {x!r}") from None
        if not d.is_finite(): raise MoneyError(f"not a finite amount: {x!r}")
        return d
    raise MoneyError(f"not an amount: {type(x).__name__}")


def Du(x):
    """D() that keeps unknowns as UNKNOWN."""
    return D(x, allow_unknown=True)


def minor_exponent(currency) -> int:
    return MINOR_EXPONENT.get(_cur(currency), 2)


def _cur(currency) -> str:
    c = str(currency or "").strip().upper()
    if not c: raise MoneyError("currency is required (ISO code such as GBP, USD, EUR)")
    return c


def quantum(currency) -> Decimal:
    return Decimal(1).scaleb(-minor_exponent(currency))


def q(amount, currency="GBP", rounding=ROUNDING):
    """Round an exact amount to the currency's minor unit (default ROUND_HALF_EVEN). UNKNOWN stays UNKNOWN."""
    a = Du(amount)
    if a == UNKNOWN: return UNKNOWN
    return a.quantize(quantum(currency), rounding=rounding)


def qd(x, places=2, rounding=ROUNDING):
    """Round a non-money ratio / percentage to `places` decimals (ROUND_HALF_EVEN). UNKNOWN stays UNKNOWN."""
    a = Du(x)
    if a == UNKNOWN: return UNKNOWN
    return a.quantize(Decimal(1).scaleb(-places), rounding=rounding)


def to_minor(amount, currency) -> int:
    """Exact integer minor units for a provider boundary (pence, cents). 12.345 GBP -> 1234 (half-even), never via float*100."""
    a = q(amount, currency)
    if a == UNKNOWN: raise MoneyError("cannot send an unknown amount to a provider")
    return int(a.scaleb(minor_exponent(currency)))


def from_minor(minor, currency) -> Decimal:
    if isinstance(minor, bool) or not isinstance(minor, int):
        try: minor = int(D(minor))
        except Exception: raise MoneyError(f"minor units must be an integer, got {minor!r}") from None
    return Decimal(minor).scaleb(-minor_exponent(currency))


def ceil_int(x) -> int:
    """Ceiling to a whole number, exactly (Decimal), for target counts. 7 / 0.7 is exactly 10, not 11."""
    a = D(x)
    return int(a.to_integral_value(rounding=ROUND_CEILING))


def floor_int(x) -> int:
    return int(D(x).to_integral_value(rounding=ROUND_FLOOR))


def div(n, d):
    """Exact ratio; UNKNOWN for a zero / unknown denominator or an unknown numerator (never an invented number)."""
    n, d = Du(n), Du(d)
    if n == UNKNOWN or d == UNKNOWN or d == 0: return UNKNOWN
    with localcontext() as ctx:
        ctx.prec = 34
        return n / d


def pct(value):
    """A percentage given as 25 or 0.25 -> the fraction Decimal('0.25'). Values above 1 are read as percent."""
    v = D(value)
    return v / 100 if v > 1 else v


def num(x):
    """JSON presentation of an already-rounded Decimal: int when integral, else float. Presentation only, never re-summed."""
    if isinstance(x, Decimal):
        return int(x) if x == x.to_integral_value() else float(x)
    return x


def exact(x):
    return str(x) if isinstance(x, Decimal) else x


@dataclass(frozen=True)
class Money:
    """An exact amount in one currency over one period ("one_time" unless stated)."""
    amount: Decimal
    currency: str
    period: str = "one_time"

    def __post_init__(self):
        object.__setattr__(self, "amount", D(self.amount))
        object.__setattr__(self, "currency", _cur(self.currency))
        if self.period not in PERIODS: raise MoneyError(f"period must be one of {PERIODS}")

    def _same(self, other, op):
        if not isinstance(other, Money): raise DimensionError(f"cannot {op} money and a plain number ({other!r}); multiply/divide instead")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"cannot {op} {self.currency} and {other.currency}: no FX rate is assumed; convert explicitly with a sourced rate")
        if other.period != self.period:
            raise PeriodMismatch(f"cannot {op} a {self.period} amount and a {other.period} amount; convert one with per_period() first")

    def __add__(self, other):
        if other == 0: return self
        self._same(other, "add"); return Money(self.amount + other.amount, self.currency, self.period)
    __radd__ = __add__

    def __sub__(self, other):
        self._same(other, "subtract"); return Money(self.amount - other.amount, self.currency, self.period)

    def __neg__(self): return Money(-self.amount, self.currency, self.period)

    def __mul__(self, k):
        if isinstance(k, Money): raise DimensionError("money x money has no meaning")
        return Money(self.amount * D(k), self.currency, self.period)
    __rmul__ = __mul__

    def __truediv__(self, other):
        if isinstance(other, Money):
            self._same(other, "divide")
            return div(self.amount, other.amount)            # dimensionless ratio (e.g. ROAS)
        r = div(self.amount, other)
        if r == UNKNOWN: return UNKNOWN
        return Money(r, self.currency, self.period)

    def _cmp(self, other):
        self._same(other, "compare"); return self.amount, other.amount
    def __lt__(self, o): a, b = self._cmp(o); return a < b
    def __le__(self, o): a, b = self._cmp(o); return a <= b
    def __gt__(self, o): a, b = self._cmp(o); return a > b
    def __ge__(self, o): a, b = self._cmp(o); return a >= b

    def rounded(self, rounding=ROUNDING): return Money(q(self.amount, self.currency, rounding), self.currency, self.period)
    def minor(self) -> int: return to_minor(self.amount, self.currency)
    def to_json(self): return {"amount": str(q(self.amount, self.currency)), "currency": self.currency, "period": self.period}
    def __str__(self): return f"{q(self.amount, self.currency):,} {self.currency}" + ("" if self.period == "one_time" else f"/{self.period}")

    def per_period(self, period):
        """Simple (non-compounding) conversion between recurring periods with the explicit PER_YEAR factors. One-time amounts don't convert."""
        if self.period == "one_time" or period == "one_time": raise PeriodMismatch("a one-time amount has no per-period equivalent")
        if period == self.period: return self
        return Money(self.amount * PER_YEAR[self.period] / PER_YEAR[period], self.currency, period)


def M(amount, currency, period="one_time"):
    return Money(D(amount), currency, period)


def total(items, currency, period="one_time"):
    """Exact sum of Money / numbers in ONE currency. Any UNKNOWN item makes the total UNKNOWN; a foreign currency raises."""
    acc = Money(Decimal(0), currency, period)
    for it in items:
        if isinstance(it, Money): acc = acc + it
        else:
            v = Du(it)
            if v == UNKNOWN: return UNKNOWN
            acc = acc + Money(v, currency, period)
    return acc


def allocate(amount, parts, currency):
    """Split `amount` into len(parts) shares (parts = int count or a list of weights) that sum EXACTLY to the rounded amount:
    each share is floored to the minor unit and the leftover minor units go one by one to the largest remainders (ties: first).
    50.00 / 3 -> 16.67, 16.67, 16.66 (never 16.67 x 3 = 50.01)."""
    weights = [Decimal(1)] * int(parts) if isinstance(parts, int) else [D(w) for w in parts]
    if not weights: return []
    if any(w < 0 for w in weights): raise MoneyError("allocation weights cannot be negative")
    tw = sum(weights)
    if tw == 0: raise MoneyError("allocation weights sum to zero")
    total_minor = to_minor(amount, currency)
    raw = [Decimal(total_minor) * w / tw for w in weights]
    base = [int(r.to_integral_value(rounding=ROUND_FLOOR)) for r in raw]
    left = total_minor - sum(base)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - base[i]), i))
    for i in order[:left]: base[i] += 1
    return [from_minor(b, currency) for b in base]


def projection(value, assumptions, *, label="projection"):
    """A scenario number. Always says it is a projection from stated assumptions, never an achieved member result."""
    return {"kind": "projection", "value": value, "achieved": False, "assumptions": list(assumptions or []), "label": label,
            "note": "scenario arithmetic from the stated assumptions; not a result anyone has achieved"}


# ------------------------------------------------------------------ dimensional checks
@dataclass(frozen=True)
class Qty:
    """A value with units, e.g. Qty(5000, {"GBP": 1}) or cash per call Qty(500, {"GBP": 1, "call": -1})."""
    value: Decimal
    units: tuple = ()

    @staticmethod
    def of(value, **units):
        return Qty(D(value), tuple(sorted((k, v) for k, v in units.items() if v)))

    def _u(self): return dict(self.units)

    def __add__(self, o):
        if self.units != o.units: raise DimensionError(f"cannot add {self.units} to {o.units}")
        return Qty(self.value + o.value, self.units)

    def __sub__(self, o):
        if self.units != o.units: raise DimensionError(f"cannot subtract {o.units} from {self.units}")
        return Qty(self.value - o.value, self.units)

    def __mul__(self, o):
        u = self._u()
        for k, v in o._u().items(): u[k] = u.get(k, 0) + v
        return Qty(self.value * o.value, tuple(sorted((k, v) for k, v in u.items() if v)))

    def __truediv__(self, o):
        u = self._u()
        for k, v in o._u().items(): u[k] = u.get(k, 0) - v
        r = div(self.value, o.value)
        if r == UNKNOWN: raise DimensionError("division by zero / unknown quantity")
        return Qty(r, tuple(sorted((k, v) for k, v in u.items() if v)))

    def dimensionless(self): return not self.units


def ratio_check(numerator: Qty, denominator: Qty):
    """A ratio that is supposed to be dimensionless (ROAS, collected-per-call / cost-per-call). Raises DimensionError if not."""
    r = numerator / denominator
    if not r.dimensionless(): raise DimensionError(f"ratio is not dimensionless: units {dict(r.units)}")
    return r.value


# ------------------------------------------------------------------ the four source corrections
def _brand():
    try:
        from .config import brand
        return brand()
    except Exception:
        return "MBang AI"   # config.PRODUCT_BRAND (addendum s.1); literal only because the import itself failed


CORRECTION_LABEL = f"{_brand()} arithmetic correction; the source text is unchanged and the correction is not attributed to its author"


def minimum_roas_correction(non_ad_costs=100_000, ad_spend=50_000, net_margin=0.25, currency="USD"):
    """Revenue needed so that ALL costs (non-ad + ads) leave `net_margin` of revenue as profit: (costs + ads) / (1 - margin).
    The source's 133,333 / 2.67x divides only the non-ad costs and so ignores the ad spend (a loss at that revenue)."""
    c, a, m = D(non_ad_costs), D(ad_spend), pct(net_margin)
    if c < 0 or a < 0: raise MoneyError("costs cannot be negative")
    if not (0 <= m < 1): raise MoneyError("net margin must be in [0, 100%)")
    required = (c + a) / (1 - m)
    roas = div(required, a)
    stated_rev = (c / (1 - m)).quantize(Decimal(1), rounding=ROUNDING)
    stated_roas = qd(div(stated_rev, a), 2) if a else UNKNOWN
    return {"kind": "correction", "label": CORRECTION_LABEL, "currency": _cur(currency),
            "required_revenue": q(required, currency), "minimum_roas": qd(roas, 2) if roas != UNKNOWN else UNKNOWN,
            "profit_at_required": q(required - c - a, currency), "profit_pct": qd(div(required - c - a, required) * 100, 1) if required else UNKNOWN,
            "source_claim": {"required_revenue": stated_rev, "minimum_roas": stated_roas,
                             "profit_at_claim": q(stated_rev - c - a, currency)},
            "explanation": (f"({c:,} non-ad costs + {a:,} ad spend) / (1 - {m}) = {q(required, currency):,} revenue; "
                            f"{q(required, currency):,} / {a:,} = {qd(roas, 2) if roas != UNKNOWN else 'undefined'}x ROAS. "
                            f"The source figure {stated_rev:,} only covers the non-ad costs: at that revenue profit is "
                            f"{q(stated_rev - c - a, currency):,} (a loss), not a {(m * 100).normalize():f}% margin.")}


def relative_uplift(from_pct, to_pct, base_cash=None, currency="GBP"):
    """10% -> 15% is +5 percentage points and +50% relative. Holding everything else equal, cash scales by to/from (1.5x), not 2x."""
    a, b = D(from_pct), D(to_pct)
    pts = b - a
    rel = div(pts * 100, a) if a else UNKNOWN
    mult = div(b, a) if a else UNKNOWN
    out = {"kind": "correction", "label": CORRECTION_LABEL, "points": pts, "relative_pct": qd(rel, 2) if rel != UNKNOWN else UNKNOWN,
           "cash_multiplier_all_else_equal": qd(mult, 4) if mult != UNKNOWN else UNKNOWN, "doubles_cash": mult != UNKNOWN and mult == 2,
           "explanation": (f"from {a}% to {b}% is {pts:+} percentage points" +
                           (f", a {qd(rel, 0)}% relative uplift; with every other number unchanged cash becomes {qd(mult, 2)}x, not double"
                            if rel != UNKNOWN else "; a relative change from 0% is undefined"))}
    if base_cash is not None and mult != UNKNOWN:
        bc = D(base_cash)
        out["base_cash"] = q(bc, currency); out["cash_after"] = q(bc * mult, currency); out["currency"] = _cur(currency)
        out["is_projection"] = True
    return out


def annual_rate_amount(rate_pct, principal, currency="USD", compounding=False, source_monthly_claim=None):
    """A stated ANNUAL rate on a principal: 7% of 1,000,000 is 70,000 a year; the simple monthly equivalent is 70,000 / 12 =
    5,833.33 (not 7,000). Compounding, payout frequency, tax, fees and risk are separate assumptions and are listed, not invented."""
    r, p = D(rate_pct) / 100, D(principal)          # rate_pct is a percent: 7 means 7% a year
    annual = Money(p * r, currency, "annual")
    monthly = annual.per_period("monthly")
    return {"kind": "correction", "label": CORRECTION_LABEL, "currency": _cur(currency), "annual": q(annual.amount, currency),
            "monthly_equivalent": q(monthly.amount, currency), "rounding": ROUNDING_NOTE, "compounding_assumed": bool(compounding),
            "not_included": ["compounding", "payout frequency", "tax", "fees", "risk / variability of returns"],
            "explanation": (f"{D(rate_pct)}% a year of {p:,} is {q(annual.amount, currency):,} a year; spread over 12 months that is "
                            f"{q(monthly.amount, currency):,} a month (simple, before tax/fees)"
                            + (f", not {q(D(source_monthly_claim), currency):,} a month (that would be "
                               f"{q(D(source_monthly_claim) * 12, currency):,} a year)." if source_monthly_claim is not None else ".")),
            "source_claim": ({"monthly": q(D(source_monthly_claim), currency)} if source_monthly_claim is not None else None),
            "is_projection": True}


def deposit_settlement(deposit, offer_price, currency="GBP", refunded=0):
    """A deposit is collected cash; the rest is a receivable that may never arrive. 2,000 on a 10,000 offer = 2,000 collected,
    8,000 receivable, 10,000 contract value, NOT 10,000 settled."""
    d, p, rf = D(deposit), D(offer_price), D(refunded)
    if d < 0 or p < 0 or rf < 0: raise MoneyError("amounts cannot be negative")
    if d > p: raise MoneyError("deposit larger than the offer price")
    collected = d - rf
    return {"kind": "correction", "label": CORRECTION_LABEL, "currency": _cur(currency), "contract_value": q(p, currency),
            "collected": q(collected, currency), "settled": q(collected, currency), "receivable": q(p - d, currency),
            "refunded": q(rf, currency), "fully_settled": d == p and rf == 0,
            "explanation": (f"{q(d, currency):,} deposit on a {q(p, currency):,} offer: {q(collected, currency):,} is collected cash, "
                            f"{q(p - d, currency):,} is still owed (a receivable, not cash). Only {q(collected, currency):,} is settled.")}
