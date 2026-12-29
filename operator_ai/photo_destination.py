"""Resolve the same single slide for a chat edit and its confirmation."""
import re

_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "cover": 1, "title": 1}
_WORD = "|".join(_ORDINAL)
_SLIDE = re.compile(
    rf"\b(?:slide\s*(?:number\s*)?#?\s*(\d{{1,3}})|({_WORD})\s+slide)\b", re.I
)
# A single "slide" may introduce or follow a list, e.g. "slide 2 and #4"
# or "first and third slide". Never pick just the first parseable position.
_CARDINAL = (r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
             r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty")
_ORDINAL_WORDS = rf"{_WORD}|sixth|seventh|eighth|ninth|tenth|last|final"
_POSITION = rf"(?:#?\s*\d+(?:st|nd|rd|th)?|{_ORDINAL_WORDS}|{_CARDINAL})\b"
_JOIN = r"(?:[,;+&(/–—-]|\b(?:and|or|to|through|plus|then|also|(?:together |along )?with|including)\b)"
_STEP = r"(?:checkout|upsell|downsell|order[- ]bump|confirmation|thank[- ]you|registration|opt[- ]?in|sales page|booking page)\b"
# Look on either side of the slide. A coordinated target can be a number,
# a relative position or another step even when 'slide' isn't repeated.
_LIST = re.compile(
    rf"(?:\b(?:{_POSITION}|{_STEP})\s*{_JOIN}\s*(?:the\s+)?$|"
    rf"{_JOIN}\s*(?:\(\s*)?(?:(?:and|also|then|from|to|on|in|into|the|my|our|slide|number|no)\b\.?\s*)*"
    rf"(?:{_POSITION}|{_STEP}))", re.I)
_COLLECTIVE = re.compile(
    rf"\b(?:all|every|each|both|rest|remaining|others?|multiple|several|as\s+well\s+as|closing|ending|"
    rf"(?:next|previous)\s+one|neighbou?r(?:ing|s)?|one (?:after|before)|following|onwards?|upwards?|"
    rf"and up|beyond|{_ORDINAL_WORDS})\b|#\s*\d+", re.I)


def single_slide(text):
    """Return a positive slide number, or None for an ambiguous or missing destination."""
    if re.search(r"\b(?:slides|funnel|pages?|hero)\b", text, re.I):
        return None
    if len(re.findall(r"\bslide\b(?!\s+deck\b)", text, re.I)) != 1:
        return None
    target = _SLIDE.search(text)
    if not target:
        return None
    before = text[:target.start()]
    after = re.sub(r"^\s+of\s+\d{1,3}\b", "", text[target.end():], flags=re.I)
    if _LIST.search(before) or _LIST.search(after) or _COLLECTIVE.search(before + " " + after):
        return None
    number, ordinal = target.groups()
    return (int(number) or None) if number else _ORDINAL[ordinal.lower()]
