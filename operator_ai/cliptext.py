"""Word-boundary previews for status cards and goal lines.

A character slice (`text[:140]`) was landing mid-word on the Goal received / Needs you
cards ("call t"). Cuts end on a word and carry an ellipsis when anything was removed.
"""
import re

_TRAIL = " ,;:–—-\"'“”"


def preview(text, n, ellipsis="…"):
    """One line, collapsed whitespace, at most `n` characters including the ellipsis."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) <= n:
        return t
    room = max(1, n - len(ellipsis))
    head = t[: room + 1]
    sp = head.rfind(" ")
    cut = (head[:sp] if sp > 0 else t[:room]).rstrip(_TRAIL)
    if not cut:
        cut = t[:room].rstrip()
    return cut + ellipsis


def cut(text, n, ellipsis="…"):
    """A longer excerpt that keeps line breaks. Still never ends mid-word."""
    t = str(text or "")
    if len(t) <= n:
        return t
    room = max(1, n - len(ellipsis))
    head = t[: room + 1]
    sp = max(head.rfind(" "), head.rfind("\n"))
    cut_at = head[:sp] if sp > room // 3 else t[:room]
    return cut_at.rstrip() + ellipsis
