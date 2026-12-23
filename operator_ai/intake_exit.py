"""An open intake card (webinar, VSL funnel) asks a few short things: what it is about, who it is for, the price. While the card is
open, a free-text reply is read as the answer. That is only right when the reply IS an answer.

pivot(text) is True when the message is clearly a different piece of work: a link to look at, a sales situation or quoted speech to
coach on, a named deliverable to write, or an instruction to audit, send, launch or calculate something. The caller then closes the
card and lets the normal chat take the message, so one webinar card never captures the rest of the thread. No model call."""
import re

_URL = re.compile(r"https?://[^\s<>\"')]+|\bwww\.[^\s<>\"')]+", re.I)
# A described sales situation, quoted speech, or an explicit "what do I say" is a coaching ask.
_SCENE = re.compile(
    r"\b(?:a|my|the|this|one)\s+(?:prospect|lead|client|customer|buyer|caller|closer|setter)\b[^.\n]{0,160}?"
    r"\b(?:said|says|told|asked|replied|objected|ghosted|pushed\s+back|went\s+quiet|keeps?)\b"
    r"|[\"\u201c][^\"\u201d\n]{12,}[\"\u201d]|(?<!\w)['\u2018][^'\u2019\n]{12,}['\u2019](?!\w)"
    r"|\b(?:objections?|rebuttals?)\b|\bwhat\s+(?:should|do|would|can)\s+i\s+say\b"
    r"|\bhow\s+(?:do|should|would|can)\s+i\s+(?:respond|reply|handle|answer|overcome)\b", re.I)
# An instruction that is never an answer to "what will people learn / who is it for / what does it cost".
# A webinar topic can open with a verb too ("Audit your funnel in 20 minutes"), and it speaks to "you". An instruction names the member's
# own thing ("audit my page", "review this link") or a person to contact, so the object decides.
_TASK = re.compile(
    r"^\W*(?:please\s+|can\s+you\s+|could\s+you\s+|would\s+you\s+|i\s+(?:need|want)\s+you\s+to\s+|i(?:'d|\s+would)\s+like\s+you\s+to\s+)?(?:"
    r"(?:audit|analy[sz]e|review|critique|score|grade|research|look\s+(?:at|up|into)|check(?:\s+out)?|calculate|work\s+out|compare|summari[sz]e|"
    r"translate|debug|diagnose)\s+(?:my|our|this|that|these|those|the|it|me|https?:|www\.)"
    r"|(?:send|e-?mail|text|dm|message)\s+(?:(?:an?|the|this|that)\s+(?:e-?mail|text|dm|message|reply|invoice|proposal)|him|her|them|it\b|\S+@\S+)"
    r"|launch\s+(?:an?|my|the|this)\s+(?:\S+\s+){0,5}?(?:ads?|campaigns?)\b)", re.I)
_OWN_LINK = re.compile(r"zoom\.us|youtu\.?be|youtube\.com|vimeo\.com|loom\.com|wistia|calendly\.com|cal\.com|tidycal|savvycal|oncehub|acuity", re.I)


def pivot(text, links_ok=False):
    """True when the message is a different request, not an answer to the open card. links_ok: the card's own parser read a link in
    the message as one of its answers (a stream, video or booking link)."""
    t = str(text or "").strip()
    if not t: return False
    links = _URL.findall(t)
    if links and not links_ok and not all(_OWN_LINK.search(u) for u in links): return True   # their own stream or booking link is an answer; any other link is something to open
    if _SCENE.search(t) or _TASK.match(t): return True
    try:
        from . import ask_answer
        if ask_answer._NEW.match(t): return True   # a build verb with a named deliverable ("write me a cold email")
    except Exception:
        pass
    return False


_LEAD_IN = re.compile(r"^\s*(?:it(?:'s|\u2019s| is)\s+(?:for|aimed at|about)|they(?:'re|\u2019re| are)|this is for|that(?:'s|\u2019s| is) for|(?:mostly|mainly)(?:\s+for)?|"
                      r"my (?:ideal client|audience|avatar|niche|target(?: market)?)s? (?:is|are)|for|people will learn(?: how)?|they(?:'ll|\u2019ll| will) learn(?: how)?|"
                      r"(?:it(?:'s|\u2019s| is)|i(?:'ll|\u2019ll| will)|let(?:'s|\u2019s)|we(?:'ll|\u2019ll| will))?\s*(?:called|call it|titled|named|name it)|the (?:title|name|topic) is|"
                      r"it(?:'s|\u2019s| is))\s+", re.I)


def slot_value(text, limit=160):
    """A plain reply as the value of the one open question: the lead-in ("It's for ...") and the full stop go, one sentence stays.
    The member's words are otherwise kept as they wrote them."""
    t = " ".join(str(text or "").split())
    t = _LEAD_IN.sub("", t, count=1)
    first = re.split(r"(?<=[.!?])\s+", t, maxsplit=1)[0] if len(t) > 80 else t
    return first.strip(" .!").strip()[:limit]
