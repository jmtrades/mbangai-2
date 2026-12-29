"""Resolve the same single slide for a chat edit and its confirmation."""
import re

_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "cover": 1, "title": 1}
_WORD = "|".join(_ORDINAL)
_SLIDE = re.compile(
    rf"\b(?:slide\s*(?:number\s*)?#?\s*(\d{{1,3}})|({_WORD})\s+slide)\b", re.I
)
# A single "slide" may introduce or follow a list, e.g. "slide 2 and #4"
# or "first and third slide". Never pick just the first parseable position.
_POS = rf"(?:#?\s*\d+(?:st|nd|rd|th)?|{_WORD}|sixth|seventh|eighth|ninth|tenth|last|final)"
_LIST = re.compile(
    rf"\b{_POS}\s*(?:,|and|or|&|to|through|plus|[-–—/])\s*"
    rf"(?:(?:also|the|slide|number)\s+)*{_POS}\b", re.I
)


def single_slide(text):
    """Return a positive slide number, or None for an ambiguous or missing destination."""
    if re.search(r"\b(?:slides|funnel|pages?|hero)\b", text, re.I):
        return None
    if len(re.findall(r"\bslide\b(?!\s+deck\b)", text, re.I)) != 1:
        return None
    matches = _SLIDE.findall(text)
    if len(matches) != 1 or _LIST.search(text):
        return None
    rest = _SLIDE.sub(" ", re.sub(r"(?i)\bof\s+\d{1,3}\b", "", text))
    if re.search(
        rf"\b(?:all|every|each|both|rest|remaining|others?|multiple|several|as\s+well\s+as|closing|ending|"
        rf"(?:next|previous)\s+one|{_WORD}|sixth|seventh|eighth|ninth|tenth|last|final)\b|#\s*\d+|"
        r"(?:[,;+&(/–—-]|\b(?:and|or|to|through|plus|then|also)\b)\s*(?:\(\s*)?"
        r"(?:(?:(?:and|also|then|from|to|on|in|into|the|slide|number|no)\b\.?|#)\s*)*\d{1,3}(?:st|nd|rd|th)?\b",
        rest, re.I,
    ):
        return None
    number, ordinal = matches[0]
    return (int(number) or None) if number else _ORDINAL[ordinal.lower()]
