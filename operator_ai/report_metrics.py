"""Bind reported figures to their metrics. A spend is not evidence of a sale."""
import re
from decimal import Decimal

_VALUE = re.compile(r"(?<![\w.])([£$€]?)\s*(\d+(?:,\d{3})*(?:\.\d+)?)([kKmM]?)([x×%]?)(?!\w)")
_LABELS = {
    "spend": r"(?:ad )?spen[dt]",
    "revenue": r"revenue|sales revenue|collected",
    "cpl": r"CPL|cost per lead",
    "leads": r"(?:new |qualified )?leads?",
    "booked": r"booked(?: calls?)?|calls? booked|calls?|bookings?",
    "show": r"shows?|showed(?: up)?|attended",
    "closed": r"closed|sales?|deals?",
    "price": r"each|per (?:deal|sale|client)",
    "roas": r"ROAS",
    "roi": r"ROI",
}
_LABEL = "|".join(f"(?P<{key}>{pattern})" for key, pattern in _LABELS.items())
_AFTER = re.compile(r"\s*(?:in )?(?:" + _LABEL + r")\b", re.I)
_BEFORE = re.compile(r"\b(?:" + _LABEL + r")\s*(?:(?:was|of|is|at|:|=)\s*)?$", re.I)
_FORECAST = re.compile(r"\b(?:will|would|could|promise\w*|guarantee\w*|target|forecast|expect\w*|aim|goal|should|if|hypothetical|next (?:week|month))\b", re.I)


def forecast(text):
    return bool(_FORECAST.search(text))


def facts(text):
    for m in _VALUE.finditer(text):
        right = _AFTER.match(text, m.end())
        left = _BEFORE.search(text[:m.start()])
        label = (right or left).lastgroup if right or left else ""
        if left and left.lastgroup == "closed" and not m[1]:
            label = "closed"
        amount = Decimal(m[2].replace(",", "")) * {"k": 1000, "m": 1000000}.get(m[3].lower(), 1)
        yield label, m[1] or m[4].replace("×", "x").lower(), amount


def evidence(text):
    return {fact for line in re.split(r"[.!?](?:\s+|$)|\n", text)
            if not _FORECAST.search(line) for fact in facts(line) if fact[0]}


def reported(span, source):
    if not source or _FORECAST.search(span) or re.search(
            r"\b(?:helped|took|for (?:a|one|our)|case study|went from|our clients?|testimonial)\b", span, re.I):
        return False
    values = set(facts(span))
    known = evidence(source)
    return bool(values) and all(
        fact in known or (fact[:2] == ("roas", "x") and calculated_roas(fact[2], source))
        for fact in values
    )


def calculated_roas(value, source):
    values = evidence(source)
    spend = [(unit, n) for label, unit, n in values if label == "spend" and n]
    revenue = [(unit, n) for label, unit, n in values if label == "revenue"]
    if len(spend) != 1 or len(revenue) != 1 or spend[0][0] != revenue[0][0]:
        return False
    ratio = Decimal(value)
    return round(revenue[0][1] / spend[0][1], max(2, -ratio.as_tuple().exponent)) == ratio
