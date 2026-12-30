"""Facts shared by webinar drafts, registration pages and reminders."""
import re

_VARIANT = re.compile(r"\b(?:live|recorded|pre[- ]?recorded|automated|evergreen|on[- ]demand)\b", re.I)
_AMOUNT = r"(?:[£$€]|GBP|USD|EUR)\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:/\s*|per\s+|a\s+)(?:months?|mo|years?|weeks?|days?|yr)\b)?"
_PRICE = re.compile(r"\b(?:price|cost|charge|charging|priced|fee|investment)\b\s*(?:(?:is|was|now|at|of|to|:|=)\s*)*(" + _AMOUNT + ")", re.I)
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_DATE = re.compile(rf"\b(?:(?:{_DAY}\s+(?:of\s+)?{_MONTH}|{_MONTH}\s+{_DAY})(?:,?\s+\d{{4}})?|\d{{1,4}}[-/]\d{{1,2}}[-/]\d{{2,4}})\b", re.I)
_EVENT_TIME = re.compile(
    r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?(" + _DATE.pattern +
    r")(?:\s*,?\s*(?:at\s+)?\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\.?|GMT|BST|UTC)(?:\s+(?:UK|GMT|BST|UTC|EST|ET|PT))?)?", re.I)
_RATE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:%|per\s*cent\b)", re.I)
_SLOT = re.compile(r"_\(add [^)\n]+\)_|\[(?:insert\b|real deadline|price\b|your proof|booking link|bonus\b|client result)[^\]\n]*\]|(?:real (?:figure|deadline)|price) goes here\.?", re.I)


def variant(ask):
    text = re.sub(r"\b(?:go|going|take it|publish|make it) live\b|\b(?:not|no) (?:a )?(?:live|recorded)\b", "", ask or "", flags=re.I)
    match = _VARIANT.search(text)
    if match:
        return "live" if match[0].lower() == "live" else "recorded"


def supplied(ask, profile, user=None):
    from . import chat_capture, member_context
    profile = profile or {}
    history = list(member_context.THREAD_SAID.get())
    saved = ""
    if user and not member_context.FOR_CLIENT.get() and not re.search(r"(?i)\bfor (?:my |our |a )?client\b", ask or ""):
        saved = chat_capture.current(user["username"]).get("price", "")
    sources = [*history, ask or ""]
    prices = _PRICE.findall("\n".join(sources))
    if not prices:
        offer = re.search(r"\b(?:offer|coaching|membership|package)\s+(?:for|at|is)\s+(" + _AMOUNT + ")", ask or "", re.I)
        if offer:
            prices = [offer[1]]
    fallback = re.search(_AMOUNT, saved or str(profile.get("price") or ""), re.I)
    price = prices[-1] if prices else fallback[0] if fallback else ""
    return price, "\n".join([str(profile), saved, *sources])


def clean(value, evidence, price="", mode=None):
    """Never treat generated titles, bullet points or deck slides as evidence."""
    if isinstance(value, dict):
        return {k: clean(v, evidence, price, mode) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, evidence, price, mode) for v in value]
    if not isinstance(value, str) or value.startswith(("https://", "http://")):
        return value
    def known(m):
        return re.search(r"(?<!\w)" + re.escape(m[0]) + r"(?!\w)", evidence, re.I)
    if price:
        value = re.sub(r"\[price\]", lambda _: price, value, flags=re.I)
    if mode == "live":
        value = re.sub(r"\b(?:pre[- ]?)?recorded (?=training|webinar|session)", "live ", value, flags=re.I)
    elif mode == "recorded":
        value = re.sub(r"\blive (?=training|webinar|session)", "recorded ", value, flags=re.I)
    def date_label(m):
        if not re.search(r"(?<!\w)" + re.escape(m[1]) + r"(?!\w)", evidence, re.I):
            return "date to be confirmed"
        return m[0] if known(m) else m[1]
    value = _EVENT_TIME.sub(date_label, value)
    value = re.sub(r"(?im)^.*\bwho (?:want|need|would like)s?\s+(?:date\s*:\s*)?date to be confirmed[.]?", "Date to be confirmed.", value)
    value = re.sub(r"(?i)\bdate\s*:\s*date to be confirmed", "Date to be confirmed", value)
    def line(text):
        parts = re.split(r"(?<=[.!?])\s+", text)
        return " ".join(s for s in parts if not _SLOT.search(s) and all(known(m) for m in _RATE.finditer(s)))
    return "\n".join(line(s) for s in value.split("\n"))


def page(copy, ask, profile, user=None):
    price, evidence = supplied(ask, profile, user)
    copy = clean(copy, evidence, price, variant(ask))
    rows = [r for r in copy.get("faq", []) if r.get("q") and r.get("a")]
    if price:
        rows = [r for r in rows if not re.search(r"\b(?:cost|price|pricing|how much|investment)\b", r["q"], re.I)]
        rows.append({"q": "What is the price of the offer?", "a": f"The price is {price}."})
    copy["faq"] = rows
    return copy


def finish_plan(plan, ask, profile, user):
    """Move template prompts out of the linked event's presentation."""
    price, evidence = supplied(ask, profile, user)
    missing = []
    for slide in plan["slides"]:
        bullets = []
        for bullet in slide["bullets"]:
            slot = re.fullmatch(r"\[PLACEHOLDER: add your real (.*?) — never invent one\]", bullet)
            if slot:
                if slot[1] == "price" and price:
                    bullets.append(price)
                else:
                    missing.append(slot[1])
            else:
                bullets.append(bullet)
        slide["bullets"] = bullets
    for key in ("title", "hook", "promise", "shifts", "slides", "sequence"):
        plan[key] = clean(plan[key], evidence, price, plan["variant"])
    plan["offer_stack"] = [s for s in plan["slides"] if s["segment"] == "offer"]
    plan["needs_input"] = list(dict.fromkeys(missing))
    plan["disclosure"] = "Review before presenting. Only use proof you have permission to share."
