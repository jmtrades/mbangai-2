"""Exact fee scenarios and grounded inline arithmetic, never evaluated as code."""
import re
from decimal import Decimal

_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?(?:[kKmM]\b)?"
_AMOUNT = rf"[£€$]\s*{_NUMBER}"
_TERM = rf"(?:[£€$]\s*)?{_NUMBER}%?"
_EQUATION = re.compile(rf"(?<![\w.,£€$])({_TERM})\s*(of|[+×*−-])\s*({_TERM})\s*=\s*({_TERM})(?![\w%]|\.\d)", re.I)


def _value(term):
    number = term.strip("£€$ %").replace(",", "").lower()
    return Decimal(number.rstrip("km")) * {"k": 1000, "m": 1000000}.get(number[-1], 1)


def _unit(term):
    return term[0] if term[0] in "£€$" else "%" if term.endswith("%") else ""


def verified(text, evidence):
    """Return only computed results. Avoid promoting surrounding generated claims to evidence."""
    if "=" not in text:
        return ""
    known = {(_unit(t), _value(t)) for t in re.findall(rf"(?<![\w.]){_TERM}", evidence)}
    results = []
    for match in _EQUATION.finditer(text):
        left, op, right, result = match.groups()
        a, b = _value(left), _value(right)
        u, v = _unit(left), _unit(right)
        if (u, a) not in known or ((v, b) not in known and not (op in "*×" and right == "12")):
            continue
        if op in "+-−" and u == v:
            total, unit = (a + b if op == "+" else a - b), u
        elif u == "%" and op.lower() in ("of", "×", "*") and v != "%":
            total, unit = a * b / 100, v
        elif op in "*×" and not v:
            total, unit = a * b, u
        else:
            continue
        if total == _value(result) and _unit(result) == unit:
            known.add((unit, total))
            results.append(result)
    return " ".join(results)


def compare(text):
    if not re.search(r"(?i)\b(?:retainer|flat fee)\b", text) or re.search(
            r"(?i)\b(?:write|draft|script|build|email|create|rewrite)\b", text):
        return ""
    flat = re.search(rf"({_AMOUNT})(?:\s*(?:/|per |a )mo(?:nth)?)?\s+(?:flat )?(?:retainer|flat fee)\b", text, re.I)
    setup = re.search(rf"({_AMOUNT})\s+(?:one[- ]time )?set[- ]?up\b", text, re.I)
    share = re.search(r"(\d+(?:\.\d+)?)%\s+(?:of |on )?(?:the )?(?:added|extra|additional|incremental|new) revenue", text, re.I)
    extra = re.search(rf"\b(?:add|generate|increase (?:it|revenue) by)\s+({_AMOUNT})", text, re.I)
    base = re.search(rf"\b(?:doing|making|currently at|turning over|revenue (?:of|is))\s+({_AMOUNT})", text, re.I)
    if not (flat and setup and share and extra) or len(set(re.findall(r"[£€$]", text))) != 1:
        return ""
    fixed, once, added = (_value(x[1]) for x in (flat, setup, extra))
    percent = Decimal(share[1])
    if not 0 < percent <= 100:
        return ""
    fee = added * percent / 100
    def money(x):
        return flat[1][0] + f"{x:,.2f}".removesuffix(".00")
    def difference(x):
        if x == fixed:
            return "the same as the retainer"
        return money(abs(x - fixed)) + (" more than" if x > fixed else " less than") + " the retainer"
    baseline = f" Monthly revenue would be {money(_value(base[1]) + added)}." if base else ""
    return (
        f"Assuming {money(added)} in added revenue each month and a one-time setup fee.{baseline}\n\n"
        f"**Flat retainer** — {money(fixed)} per month, or {money(12 * fixed)} over a year. "
        "You can forecast income and invoice easily, but you get no share of further growth.\n\n"
        f"**Setup and revenue share** — {percent}% of {money(added)} = {money(fee)}. "
        f"Month one is {money(once)} + {money(fee)} = {money(once + fee)} ({difference(once + fee)}). "
        f"After that, {money(fee)} per month is {difference(fee)}. "
        f"At the same pace, year one totals {money(once + 12 * fee)}. "
        "You share in growth, but income varies and attribution can be disputed.\n\n"
        "Choose the retainer unless you can agree on the starting revenue, refunds and which sales count. "
        "With reliable tracking, the hybrid pays more each month above "
        f"{money(fixed * 100 / percent)} in additional revenue."
    )
