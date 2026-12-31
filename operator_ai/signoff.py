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


_NAME = r"(?:(?:your |the )?(?:first |last |full )?name(?:\s*/\s*company)?|[^\]\n]{1,40}['’]s (?:first |last )?name)"
_PLACE = r"(?:(?:your |the )?(?:company|business|agency|city|location|town|area)(?: name)?)"


def _slot(label):
    return rf"(?:\[\s*{label}\s*\](?!\()|_\(add {label}(?:;[^)\n]*)?\)_)"


def clean_slots(text, *, editable=False):
    """Remove missing details together with the words introducing them."""
    name, place = _slot(_NAME), _slot(_PLACE)
    # A recipient merge field in an editable email is intentional. An
    # incomplete sender introduction, including its salutation, never is.
    recipient = name
    if editable and not re.search(r"(?i)\b(?:it['’]s|this is|i['’]m)[ \t]+" + name, text):
        recipient = r"(?!\[first name\])" + name
    t = re.sub(r"(?i)\b(?:hi|hello|hey)[ \t]+" + recipient + r"[ \t]*[,!.]?[ \t]*", "", text)
    t = re.sub(r"(?i)[ \t]*\b(?:based in|from|in|around|at|near|across)[ \t]+" + place, "", t)
    intro = r"(?im)\b(?:it['’]s|this is|i['’]m)[ \t]+"
    t = re.sub(intro + rf"(?:{name}[ \t]*)?(?:from[ \t]*)?(?:[.,!;]|$)[ \t]*", "", t)
    return t.strip() if t != text else text


def fix(text, user):
    if text: text = clean_slots(text)
    if not text or not re.search(r"your\s+name|tu\s+nombre|votre\s+nom|dein\s+name|ihr\s+name|seu\s+nome|il\s+tuo\s+nome|\[\s*name\s*\]", text, re.I): return text
    fn = first_name(user)
    t = _LINE.sub(lambda m: fn or "\x00", text)
    t = clean_slots(_INLINE.sub(fn or "", t))
    if "\x00" in t:
        t = re.sub(r"\n?[ \t]*\x00[ \t]*(?=\n|$)", "", t)
        t = t.replace("\x00", "")
    return re.sub(r"[ \t]+\n", "\n", t)
