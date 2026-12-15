"""Counts in plain English: "1 ad set", "2 ad sets", "1 enquiry", "3 enquiries", "1 person", "4 people". Never "ad set(s)".

n(count, noun) -> the count and the right form of the noun; word(count, noun) -> the noun form only; verb(count, one, many) -> "is"/"are".
tidy(text) rewrites a leftover "3 draft(s)" / "1 enquiry(ies)" in finished text (a model reply, an older stored string) the same way.
No imports from the app: safe to import anywhere."""
import re

_IRREGULAR = {"person": "people", "child": "children", "man": "men", "woman": "women", "this": "these", "that": "those"}
_SAME = {"sms", "series", "news", "data", "feedback", "copy", "content", "research", "spend"}


def _num(count):
    try:
        if isinstance(count, bool): return int(count)
        if isinstance(count, (int, float)): return count
        if isinstance(count, (list, tuple, set, dict)): return len(count)
        s = str(count).replace(",", "").strip()
        return float(s) if "." in s else int(s)
    except Exception:
        return 0


def _many(noun):
    noun = str(noun or "")
    head, sp, last = noun.rpartition(" ")
    low = last.lower()
    if low in _SAME: p = last
    elif low in _IRREGULAR: p = _IRREGULAR[low] if last.islower() else _IRREGULAR[low].capitalize()
    elif last.isupper() and len(last) > 1: p = last + "s"   # DM -> DMs, VSL -> VSLs
    elif re.search(r"[^aeiou]y$", low): p = last[:-1] + "ies"
    elif re.search(r"(?:s|x|z|ch|sh)$", low): p = last + "es"
    else: p = last + "s"
    return head + sp + p


def word(count, noun, many=None):
    """The noun in the form the count needs: word(1, "ad set") -> "ad set", word(2, "ad set") -> "ad sets"."""
    return str(noun) if _num(count) == 1 else (many or _many(noun))


def n(count, noun, many=None):
    """The count and the noun together: n(1, "ad set") -> "1 ad set", n(0, "draft") -> "0 drafts", n("3", "enquiry") -> "3 enquiries"."""
    shown = count if isinstance(count, (int, float, str)) and not isinstance(count, bool) else _num(count)
    return f"{shown} {word(count, noun, many)}"


def verb(count, one="is", many="are"):
    return one if _num(count) == 1 else many


_LEFT = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)(\s+(?:[A-Za-z][\w'/-]*\s+){0,4}?)([A-Za-z][\w'/-]*)\((s|es|ies)\)")
_LEFT_BARE = re.compile(r"\b([A-Za-z][\w'/-]*)\((s|es|ies)\)(?![\w(])")


def tidy(text):
    """ "1 ad set(s)" -> "1 ad set", "3 draft(s)" -> "3 drafts", "2 enquiry(ies)" -> "2 enquiries"; a "(s)" with no count reads as the plural.
    Web addresses ("http(s)") and code are left alone."""
    t = text
    if not isinstance(t, str) or "(" not in t: return text
    def one(m):
        num, mid, last = m.group(1), m.group(2), m.group(3)
        if last.lower() in ("http", "https"): return m.group(0)
        return f"{num}{mid}{word(num, last)}"
    t = _LEFT.sub(one, t)
    def bare(m):
        last = m.group(1)
        if last.lower() in ("http", "https") or last in ("counter", "mins", "unhex", "q", "getElementsByTagName", "createElement", "say"): return m.group(0)
        return _many(last)
    return _LEFT_BARE.sub(bare, t)
