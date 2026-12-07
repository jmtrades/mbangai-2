"""A14 / A18 (CLAUDE_MASTER_FINAL, 20 Nov): deterministic, zero-model routes for member chat and the coach.

- STOP / unsubscribe / "stop messaging me" typed by the member: the chat stops, nothing is charged, no conversational reply
  (one status line, STOPPED). Never "one final message".
- Off-topic questions (trivia, weather, maths homework, recipes, travel...): a short polite redirect, 0 credits, no citations and never
  a "Your move today" step. Classified BEFORE any model call, so nothing is spent.
"""
import re

STOPPED = "Stopped."
REDIRECT = ("That's outside what I can help with here. I'm here for your coaching business: ask me about your offer, ads, funnels, "
            "sales calls or your next client.")

_TRIVIA = re.compile(
    r"\b(?:capital (?:city )?of|population of|who (?:won|invented|wrote|painted|discovered)|when (?:was|did) (?!my|our|i\b)|how (?:far|tall|old|deep|big) is (?!my|our)|"
    r"weather|temperature (?:in|today)|recipes?|how (?:do|to) (?:i )?(?:cook|bake)|poems?|haikus?|limericks?|jokes?|riddles?|song lyrics|"
    r"trip to|holiday (?:in|to)|itinerary|things to do in|where to eat|football|premier league|world cup|lottery|horoscope|"
    r"square root|what(?:'s| is) \d[\d.,]*\s*[x*/+-]\s*\d|solve (?:for )?x|homework|translate (?!my|our|it\b|that\b|them\b|these\b|those\b|the (?:above|last|email|ad|page|script|post)|this (?:ad|page|email|script|post)))", re.I)
_BIZ = re.compile(r"\b(?:business|offer|clients?|customers?|leads?|funnel|ads?|advert|marketing|sales?|selling|webinar|vsl|price|pricing|coaching|programme|"
                  r"course|niche|audience|followers|content|post|instagram|tiktok|facebook|youtube|linkedin|email|dm|outreach|call|closing|objection|"
                  r"revenue|profit|money|cash|brand|launch|website|landing page|copy|hook|headline|testimonial|offer|cpl|cpa|roas|ctr|cpm|bookings?|"
                  r"my (?:team|staff|students?|members?|programme|work|job))\b", re.I)


def is_off_topic(text):
    t = (text or "").strip()
    if not t or len(t) > 600 or "[Attached " in t: return False
    if explicit_web_ask(t): return False   # t946u: "use my browser" / "go to/open/look up <site>" / "check BBC weather" run as web tasks
    return bool(_TRIVIA.search(t)) and not _BIZ.search(t)


# A request to act on or open a named site (or "use my browser"). These are never the coaching-only redirect; harmful/illegal
# asks are still stopped by the existing safety layers, not this trivia filter.
_EXPLICIT = re.compile(
    r"\b(?:use|control|drive|open)\s+(?:my|a|the|your)\s+browser\b"
    # t966u: a bare address in a message is NOT a browser task. "Review my sales call <Fathom link>", "summarise this <page>" and
    # "https://docs.google.com/..." are read by the link reader (free, no browser minutes); only an ask to go to / open / visit a site is.
    r"|\b(?:go\s+(?:to|on|into)|open|visit|head\s+to|look\s+(?:up|at|on)|check(?:\s+out)?|read|browse)\b"
    r".{0,80}?(?:https?://|\b[\w-]+\.(?:com|co\.uk|org\.uk|gov\.uk|uk|io|net|org|ai|app|co)\b|\b(?:the\s+)?BBC\b|\bgov\.uk\b)",
    re.I)
# building or writing something stays with the builders (same idea as web_agent.NOT_A_WEB_TASK)
_BUILD = re.compile(r"\b(?:build|make|create|write|design|draft|generate|clone|copy|redo|rewrite)\b(?:\s+(?:me|us))?\s+(?:an?\s+|the\s+|my\s+|our\s+)?"
                    r"(?:\w+\s+){0,3}(?:funnel|landing page|sales page|page|website|site|ad|ads|email|post|copy|vsl|webinar|script|sequence)\b", re.I)


def explicit_web_ask(text) -> bool:
    t = (text or "").strip()
    if not t or len(t) > 2000 or "[Attached " in t: return False
    if _BUILD.search(t): return False
    if (_REVIEW.search(t) or _OWN_ASSET.search(t)) and not _SITE_ACT.search(t): return False   # t976u: "check out / look at my funnel <link> and tell me what to fix" is a link review
    return bool(_EXPLICIT.search(t))
# t976u: "check out my funnel <link> and tell me what to fix", "look at my VSL <link> and give feedback" started a paid browser task
# (up to 560 credits, a live browser pane) instead of the free link review. Feedback asks go to the reviewer, which reads the link itself.
_REVIEW = re.compile(r"\b(?:review|feedback|critique|tear\s*(?:it\s+)?down|teardown|audit|score|rate|grade|roast|thoughts?|what\s+(?:do\s+you\s+think|to\s+(?:fix|change|improve))|"
                     r"how\s+(?:can\s+i|to|do\s+i|could\s+i)\s+improve|improve(?:ments?)?|what'?s\s+wrong|fix(?:es)?)\b", re.I)
# t978u: a bare "look at my funnel <link>" / "check out my landing page <link>" names the member's own asset: the free link review, not a paid browser task
_OWN_ASSET = re.compile(r"\b(?:look\s+at|have\s+a\s+look\s+at|take\s+a\s+look\s+at|check(?:\s+out)?)\s+(?:my|our)\s+(?:\w+\s+){0,2}(?:funnel|vsl|landing\s+page|sales\s+page|opt-?in(?:\s+page)?|ads?|webinar|offer\s+page|page|sales\s+letter)\b", re.I)
_SITE_ACT = re.compile(r"\b(?:fill\s+(?:in|out)|submit|sign\s*(?:me\s+)?up|log\s*in|sign\s+in|buy|order|purchase|pay|book\s+(?:me|a|an|the)|reserve|click|"
                       r"download|post|publish|send|message|contact|subscribe|register|apply|cancel|find|research|search|look\s+up|weather|price|prices)\b", re.I)
