"""t980u (live hunt): a content calendar hook said "predictable 85% retention rates inside our coaching programme": a result figure the member never gave.
A percentage for a business result (retention, show rate, close rate, conversion, success, completion, satisfaction) is kept only when the member typed that number
in the request; otherwise it becomes a fill-in the member completes with their real figure. Nothing is invented, nothing else changes."""
import re

RESULT_PCT = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s?%(\s+(?:client\s+|member\s+|customer\s+)?(?:retention|renewal|show[- ]?up|show\s+rate|close\s+rate|conversion|success|completion|satisfaction|attendance)(?:\s+rates?)?)", re.I)


def fix(md, request=""):
    req = str(request or "")
    def one(m):
        if re.search(r"(?<![\d.])" + re.escape(m.group(1)) + r"\s?%", req): return m.group(0)
        w = re.sub(r"\s+rates?$", "", m.group(2).strip(), flags=re.I)
        return f"[your real {w} rate]"
    return RESULT_PCT.sub(one, str(md or ""))


_SLOT_LINE = re.compile(r"(?m)^([ \t]*_\(add [^)\n]{1,80}\)_)[ \t]*\n(?=[^\n])")


def slot_spacing(md):
    """A fill-in slot that sits alone on its line gets a blank line after it, so it never renders glued to the sentence below
    ("(add name) If you're a gym owner…")."""
    return _SLOT_LINE.sub(r"\1\n\n", str(md or ""))


_STRAY = re.compile(r"(?m)^([^_\n]*[A-Za-z0-9.!?)])_[ \t]*$")


def stray_marks(md):
    """A single italic mark left dangling at the end of a plain line ("Walkthrough Test Co_") is removed."""
    return _STRAY.sub(r"\1", str(md or ""))


_OPEN_SLOT = re.compile(r"(?m)^(_\((?:add|your|a real)[^\n_]*\))[ \t]*$")


def close_slots(md):
    """A fill-in slot line opened with "_(" but missing its closing "_" (a model retyping a draft drops it) gets the mark back,
    so it never shows as a literal underscore."""
    return _OPEN_SLOT.sub(r"\1_", str(md or ""))
