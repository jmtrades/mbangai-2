"""t980u: a drafted email or message never ends with a placeholder like "Your Name". The sign-off line uses the account's first name,
or the line is dropped when no real first name is on file."""
import re

_LINE = re.compile(r"^[ \t>*_\-\u2014]*\[?\s*(?:your\s+name|name|tu\s+nombre|votre\s+nom|dein\s+name|ihr\s+name|seu\s+nome|il\s+tuo\s+nome)\s*\]?[ \t*_.,]*$", re.I | re.M)
_INLINE = re.compile(r"\[\s*(?:your\s+(?:first\s+)?name|first\s+name\s+of\s+sender)\s*\]", re.I)


def first_name(user):
    """A clean first name from the account's display name, or '' (an email, a number or a blank gives nothing)."""
    d = str((user or {}).get("display") or "").strip() if isinstance(user, dict) else ""
    if not d or "@" in d or re.search(r"\d", d): return ""
    w = re.sub(r"[^\w'\-]", "", d.split()[0], flags=re.U)[:30]
    return w if len(w) >= 2 and w.lower() not in ("member", "user", "guest", "demo", "test", "admin", "owner", "coach") else ""


def fix(text, user):
    if not text or not re.search(r"your\s+name|tu\s+nombre|votre\s+nom|dein\s+name|ihr\s+name|seu\s+nome|il\s+tuo\s+nome|\[\s*name\s*\]", text, re.I): return text
    fn = first_name(user)
    t = _LINE.sub(lambda m: fn or "\x00", text)
    t = _INLINE.sub(fn or "", t)
    if "\x00" in t:
        t = re.sub(r"\n?[ \t]*\x00[ \t]*(?=\n|$)", "", t)
        t = t.replace("\x00", "")
    return re.sub(r"[ \t]+\n", "\n", t)
