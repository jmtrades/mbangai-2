"""t980u: a drafted email or message never ends with a placeholder like "Your Name". The sign-off line uses the account's first name,
or the line is dropped when no real first name is on file."""
import re

_LINE = re.compile(r"^[ \t>*_\-\u2014]*\[?\s*(?:your\s+name|name|tu\s+nombre|votre\s+nom|dein\s+name|ihr\s+name|seu\s+nome|il\s+tuo\s+nome)\s*\]?[ \t*_.,]*$", re.I | re.M)
_INLINE = re.compile(r"\[\s*(?:your\s+(?:first\s+)?name|first\s+name\s+of\s+sender)\s*\](?!\()", re.I)


def first_name(user):
    """A clean first name from the account's display name, or '' (an email, a number or a blank gives nothing)."""
    d = str((user or {}).get("display") or "").strip() if isinstance(user, dict) else ""
    if not d or "@" in d or re.search(r"\d", d): return ""
    w = re.sub(r"[^\w'\-]", "", d.split()[0], flags=re.U)[:30]
    return w if len(w) >= 2 and w.lower() not in ("member", "user", "guest", "demo", "test", "admin", "owner", "coach") else ""


_NAME = r"(?:(?:your |the )?(?:first |last |full |prospect |client |owner |contact )?name(?:\s*/\s*company)?|[^\]\n]{1,40}['’]s (?:first |last )?name)"
_PLACE = r"(?:(?:your |the )?(?:company|business|agency|clinic|practice|brand|studio|firm|city|location|town|area)(?: name)?)"


def _slot(label):
    return rf"(?:\[\s*{label}\s*\](?!\()|_\(add {label}(?:;[^)\n]*)?\)_)"


def clean_slots(text, *, editable=False):
    """Remove missing details together with the words introducing them."""
    name, place = _slot(_NAME), _slot(_PLACE)
    link = r"(?:your |the )?(?:booking|calendar|clinic|practice|reschedule|calendly|scheduling|call|cta|schedule|application|website) link"
    offer = r"(?:your |the )?offer(?: name)?"
    proof = r"(?:proof placeholder|case study|testimonial|a result you can prove)"
    from .guardrails import progress_phrase
    text = progress_phrase(text)
    text = re.sub(rf"(?i)<({_NAME}|{_PLACE}|{link}|{offer}|{proof})>", r"[\1]", text)
    t = re.sub(r"(?i)\{\{\s*[\w .-]+\s*\}\}", lambda m: "[First Name]" if "name" in m[0].lower() and "company" not in m[0].lower() else "[Company Name]", text)
    intro = r"\b(?:it['’]s|this is|i['’]m)[ \t]+"
    greeting = r"\b(?:hi|hello|hey|dear),?[ \t]+"
    separator = r"[ \t]*[,!.;—–-]?[ \t]*"
    t = re.sub(r"(?i)" + intro + "(?:" + name + r",?[ \t]+)?here (?:from|in|at|with)[ \t]+", "reaching out from ", t)
    sender = intro + name + rf"(?:[ \t]*,?[ \t]*(?:from|at|with)[ \t]+{place})?"
    t = re.sub(r"(?im)(?:" + greeting + name + separator + r")?" + sender +
               r"(?=[ \t]*(?:[,!.;—–-]|and\b|$))" + separator + r"(?:and[ \t]+)?", "", t)
    t = re.sub(r"(?i)" + intro + r"(?:from|at) " + place + separator, "", t)
    # A real location can follow a missing sender. Keep the location.
    t = re.sub(r"(?i)" + intro + name + r"[ \t]*,?[ \t]+(?=(?:from|at|with)\s+\w)", "reaching out ", t)
    recipient = r"(?!\[first name\])" + name if editable and "{{" not in text else name
    t = re.sub(r"(?i)" + greeting + recipient + separator, "", t)
    t = re.sub(r"(?i)[ \t]*\b(?:based in|from|in|around|at|near|across|for)[ \t]+" + place, "", t)
    t = re.sub(r"(?im)(?:^|(?<=[.!?])\s+)(?:(?:hi|hello|hey),?\s+)?" + intro + r"(?:from|at|with)[ \t]*[.,!?][ \t]*", "", t)
    t = re.sub(r"(?i)" + _slot(proof), "a verified client example", t)
    t = re.sub(r"(?i)\b(?:here\s*:|at|via)\s*" + _slot(link), "on the booking page", t)
    if not editable:
        for slot, phrase in (("new times?", "another time"), ("time", "the agreed time"), ("date|day", "the agreed day"),
                             ("expert", "the team"), ("specific result", "the outcome you want")):
            t = re.sub(r"(?i)\[(?:" + slot + r")\](?!\()", phrase, t)
    t = re.sub(r"(?i)" + _slot(link), "the booking page", t)
    t = re.sub(r"(?i)" + _slot(offer), "your offer", t)
    t = re.sub(r"(?i)\[phone(?: number)?\](?!\()", "us", t)
    t = re.sub(r"(?i)\[client name\](?!\()\s+case study", "a verified case study", t)
    t = re.sub(r"(?i)\[client name\](?!\()", "the client", t)
    t = re.sub(r"(?i)\[insert ([^\]\n]+)\](?!\()", lambda m: "Add " + re.sub(r" here$", "", m[1]), t)
    t = re.sub(r"(?i)[ \t]+(?:from|by|with)[ \t]+" + name, "", t)
    if t != text:
        t = re.sub(r"(?m)^(Hi|Hey|Hello),[ \t]+(?=[A-Z])", r"\1. ", t)
    t = re.sub(r"(?i)\bwhat (?:I|we) need from you (?:is|are) (?-i:X)(?:[.!?]|$)",
               "Can we agree on what you’ll provide?", t)
    t = re.sub(r"\b(is|are) X(?=[.!?]|$)", r"\1 still to be agreed", t)
    t = re.sub(r"\bX (days|weeks|months|patients|clients|leads)\b", r"a number of \1", t)
    t = re.sub(r"(?i)" + place, "your business", t)
    if not editable:
        t = re.sub(r"(?i)" + name, "", t)
    if t != text:
        t = re.sub(r"(?m)^([ \t]*)([a-z])", lambda m: m[0].upper(), t)
        t = re.sub(r"(?m)^[ \t]*[.,;—–][ \t]+(?=\w)", "", t)
    return t.strip() if t != text else text


def fix(text, user):
    if text: text = clean_slots(text, editable=True)
    if not text or not re.search(r"your\s+name|tu\s+nombre|votre\s+nom|dein\s+name|ihr\s+name|seu\s+nome|il\s+tuo\s+nome|\[\s*name\s*\]", text, re.I): return text
    fn = first_name(user)
    t = _LINE.sub(lambda m: fn or "\x00", text)
    t = clean_slots(_INLINE.sub(fn or "", t))
    if "\x00" in t:
        t = re.sub(r"\n?[ \t]*\x00[ \t]*(?=\n|$)", "", t)
        t = t.replace("\x00", "")
    return re.sub(r"[ \t]+\n", "\n", t)
