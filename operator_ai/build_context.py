"""v5 P0-9: which earlier messages of a chat a new build may read. A follow-up reads them all. A new, self-contained request reads only
what the member said about their own offer, never an earlier task or question ("kill the losing campaign today")."""
import re

LABEL = "Earlier in this chat the owner said (use these facts over the saved profile where they differ): "
_BACK = re.compile(
    r"\b(?:it|them|those|these|same|again|above|previous|earlier|last one|instead|the other one|that one|this one)\b"
    r"|\b(?:like|as|for|from|with|on|to|of|about|use|using|change|make|keep|turn|rewrite|redo|fix|shorten|update|do)\s+(?:that|this)\b(?!\s+(?:month|week|year|quarter|new|clean|static|kind))"
    r"|\b(?:shorter|longer|simpler|punchier|warmer|bolder|another|more of|you (?:said|made|wrote|gave|built)|i (?:said|told|gave|mentioned))\b|^\s*(?:ok|okay|yes|yep|yeah|sure|go ahead|no)\b", re.I)
_FACT = re.compile(
    r"\b(?:my|our)\s+(?:\w+\s+){0,3}(?:offer|programme|program|price|package|audience|clients?|customers?|market|niche|business|company|brand|guarantee|service|course|clinic|agency|name|location|website|result|mechanism|method)\b"
    r"[^.?!\n]{0,40}\b(?:is|are|costs?|was|called|now|includes?|runs?|starts?|sells?)\b|\b(?:i|we)(?:'m|\u2019m|'re|\u2019re)?\s+(?:help|sell|coach|charge|offer|teach|run a|run an|work with|serve|am an?|are an?|own)\b", re.I)
_TASK = re.compile(r"\?|\b(?:roas|cpa|cpl|ctr|cpm|campaigns?|ad ?sets?|kill|pause|scale|spent|spend)\b", re.I)


def refers_back(text):
    """The message leans on something said before: 'make it shorter', 'same again', 'for them', or a short answer."""
    t = (text or "").strip()
    return bool(_BACK.search(t)) or len(t.split()) <= 5


def facts(message):
    """The sentences of one earlier message that state something about the member's own offer."""
    return " ".join(s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", message or "") if _FACT.search(s) and not _TASK.search(s))


def earlier(text, said, answering=False):
    """The earlier messages this build may read, oldest first."""
    said = [x for x in said if (x or "").strip()]
    if answering or refers_back(text): return said
    return [f for f in (facts(x) for x in said) if f]
