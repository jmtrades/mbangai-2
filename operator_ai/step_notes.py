"""v5 P0-10: which working notes may show on a step card. A run writes notes for its own trace (retrieval layers, citation checks, model
fallbacks). Only the ones listed here are for a person to read, in every workspace; a new kind of note stays private until it is added."""
import re

_SHOW = re.compile(
    r"^(?:Using your business profile for context\.|Member rules: \d+ standing rules? from your memory|Member memory: \d+ saved items? of yours|Angle picked: |"
    r"Audience: |First person: |Business fit: |Claim check: |Took out \d+ |Written: |Follow-up: read with the earlier question|Reply length: |"
    r"Your (?:VSL funnel|webinar|funnel|script|pages?) (?:is|are) |Built \d+ real pages? |The pages didn't build this time|Slide deck could not be saved|"
    r"That change touches the whole piece|AI is unavailable right now, so nothing was changed|AI writing is paused|Paused: |You(?:'re|\u2019re| are) out of credits|Out of credits)", re.I)
_PRIVATE = re.compile(r"\blayers?:|\bpassages?\b|\blessons?\b|\bSOPs?\b|\bcitations?\b|\bprovenance\b|\bmethod notes?\b|\bframework\b|\b[a-z]+_[a-z_]+\b|\bspend blocked\b|/api/|\bjson\b|\brun #", re.I)
_CODE_NAME = re.compile(r"\s*\((?:[A-Z][a-z]+)+(?:Error|Exception|Timeout|Refused|Blocked)?\)(?=[.;])")


def visible(notes):
    """The notes a person may see, in order."""
    return [_CODE_NAME.sub("", n) for n in (notes or []) if isinstance(n, str) and _SHOW.search(n.strip()) and not _PRIVATE.search(n)]
