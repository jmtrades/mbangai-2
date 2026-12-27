"""Shared checks for actual and projected funnel amounts."""
import re


def normalize(text):
    return re.sub(r"(?<=\d) (?=\d{3}\b)", "", " ".join(text.split()))


def mixed(text):
    return len(set(re.findall(r"[£$€](?=\s*\d)", text))) > 1


EXCHANGE = "These figures use different currencies. What exchange rate should I use?"
_REFUND = re.compile(r"(?<![\w.,])([£$€]?)\s*(\d+(?:,\d{3})*(?:\.\d+)?)([kK%]?)\s+(?:full\s+)?refund(?:s|ed)?\b", re.I)


def adjustment(text, gross, price, money):
    if not re.search(r"\brefund(?:s|ed)?\b", text, re.I):
        return ""
    matches = _REFUND.findall(normalize(text))
    clarify = "What was the total refunded, or the percentage of gross revenue refunded?"
    if len(matches) != 1:
        return clarify
    cur, amount, unit = matches[0]
    n = float(amount.replace(",", ""))
    if cur and unit != "%":
        value = n * (1000 if unit else 1)
    elif unit == "%" and not cur:
        value = gross * n / 100
    elif not unit and n.is_integer():
        value = price * n
    else:
        return clarify
    if value > gross:
        return clarify
    return f"Refunds: {money(value)}. Net revenue: **{money(gross - value)}**."
